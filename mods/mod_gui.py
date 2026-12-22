"""《두칠(頭七)》 모드 매니저 로컬 웹 UI (Python 표준 라이브러리 전용).

`http://127.0.0.1:<빈 포트>`에서 실행되며 브라우저를 자동으로 엽니다.
4개 테마 실시간 미리보기 카드, 리본, 공포 눈알→반짝이, 공포 완화, QoL 4종,
폰트 3종, 인물 이름 표기, 실시간 진행 로그, 스킨/리본 미리보기 바로가기,
순정 한패 복구 및 중국어 원작 복구를 지원합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import html
import json
import mimetypes
import os
import threading
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

MODS_DIR = Path(__file__).resolve().parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

import mod_manager  # noqa: E402

ALLOWED_STATIC_ROOTS = ("skins", "ribbon", "assets")
# 미리보기에 필요한 종류만 내보내요(.py · 캐시 색인 · 원화 폴더의 다른 파일은 열지 않아요).
ALLOWED_STATIC_SUFFIXES = frozenset({".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".mp3"})
STATUS_CACHE_SEC = 3.0


class JobCancelled(BaseException):
    """창에서 Ctrl+C 를 눌러 작업을 멈춰요. `BaseException`이라 중간의 `except Exception`에 먹히지 않아요."""

    def __str__(self) -> str:
        return "Ctrl+C 로 작업을 멈췄어요."


class _JobState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running: bool = False
        self.kind: str = ""
        self.status: str = "idle"  # idle | running | done | error
        self.logs: list[str] = []
        self.result: dict[str, Any] | None = None
        self.error: str = ""
        self.started_at: float = 0.0
        self.finished_at: float = 0.0
        self._status_stale: bool = False
        self._cancel: bool = False

    def start(self, kind: str) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.kind = kind
            self.status = "running"
            self.logs = [f"[시작] {kind} 작업을 준비하고 있어요..."]
            self.result = None
            self.error = ""
            self.started_at = time.time()
            self.finished_at = 0.0
            self._cancel = False
            return True

    def append_log(self, msg: str) -> None:
        with self._lock:
            self.logs.append(str(msg))
            # 한 번만 던져요 — 되돌리는 동안의 기록까지 막으면 롤백이 끊겨요. 이미 「완료」면 멈출 것이 없어요
            cancel = self._cancel and not str(msg).startswith("[완료]")
            self._cancel = False
        if cancel:
            raise JobCancelled()

    def request_cancel(self) -> bool:
        """도는 작업이 다음 진행 기록에서 멈추고 롤백하게 합니다. 도는 작업이 없으면 False."""
        with self._lock:
            self._cancel = self.running
            return self.running

    def finish_ok(self, result: dict[str, Any]) -> None:
        with self._lock:
            self.running = False
            self.status = "done"
            self.result = result
            self._status_stale = True
            self.finished_at = time.time()

    def finish_err(self, err: str) -> None:
        with self._lock:
            self.running = False
            self.status = "error"
            self.error = err
            self._status_stale = True
            self.logs.append(f"[오류] {err}")
            self.finished_at = time.time()

    def just_finished(self) -> bool:
        """작업이 끝난 뒤 첫 상태 조회 한 번은 캐시를 건너뛰게 해요."""
        with self._lock:
            if self._status_stale:
                self._status_stale = False
                return True
            return False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "kind": self.kind,
                "status": self.status,
                "logs": list(self.logs),
                "result": self.result,
                "error": self.error,
                "elapsed_sec": round(
                    ((self.finished_at or time.time()) - self.started_at), 2
                )
                if self.started_at
                else 0.0,
            }


def _render_html() -> str:
    return r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>《두칠(頭七)》 모드 설정 매니저</title>
<style>
  :root {
    --bg: #fdf6fa;
    --surface: #ffffff;
    --surface-soft: #faf1f6;
    --border: #eed7e5;
    --text: #342430;
    --muted: #7a6273;
    --accent: #d86c9a;
    --accent-deep: #b94f7d;
    --ok: #2e8b57;
    --warn: #c77b24;
    --danger: #c7435a;
    --shadow: 0 10px 30px rgba(145, 72, 112, 0.09);
    --radius: 18px;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;
    background: radial-gradient(circle at top left, #fff2f8 0%, #f7f4fb 55%, #f3f7fa 100%);
    color: var(--text);
    line-height: 1.55;
  }
  .wrap {
    max-width: 1120px;
    margin: 0 auto;
    padding: 24px 20px 60px;
  }
  header {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 22px;
    padding: 20px 24px;
    box-shadow: var(--shadow);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    margin-bottom: 22px;
  }
  .title-block h1 {
    margin: 0;
    font-size: 22px;
    letter-spacing: -0.02em;
  }
  .title-block p {
    margin: 4px 0 0;
    font-size: 13px;
    color: var(--muted);
  }
  .status-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    font-weight: 700;
    padding: 6px 12px;
    border-radius: 999px;
    background: var(--surface-soft);
    border: 1px solid var(--border);
    color: var(--text);
    text-decoration: none;
  }
  .pill.ok { background: #eaf7f0; border-color: #bfe4ce; color: #206b42; }
  .pill.warn { background: #fff5e6; border-color: #f3d2a2; color: #9c5b0e; }
  .pill.danger { background: #fdecee; border-color: #f4bcc6; color: #9e263b; }
  .pill.link {
    background: #fff;
    border-color: #e4bfd4;
    color: var(--accent-deep);
    transition: transform .12s, background .12s;
  }
  .pill.link:hover { background: #fff1f7; transform: translateY(-1px); }

  .section {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 20px 22px;
    box-shadow: var(--shadow);
    margin-bottom: 18px;
  }
  .section-title {
    margin: 0 0 14px;
    font-size: 16px;
    font-weight: 800;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .btn-mini {
    border: 1px solid #e6b4ce;
    background: linear-gradient(135deg, #fff0f7, #f8ecff);
    color: var(--accent-deep);
    font-family: inherit;
    font-size: 12px;
    font-weight: 800;
    padding: 6px 12px;
    border-radius: 999px;
    cursor: pointer;
    white-space: nowrap;
    transition: transform .12s, background .12s;
  }
  .btn-mini:hover { transform: translateY(-1px); background: linear-gradient(135deg, #ffe4f1, #f2e0ff); }
  .section-sub {
    font-size: 12px;
    font-weight: 400;
    color: var(--muted);
  }

  /* 테마 4종 미리보기 카드 */
  .theme-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 16px 14px;
  }
  @media (max-width: 920px) {
    .theme-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 520px) {
    .theme-grid { grid-template-columns: 1fr; }
  }
  .theme-card {
    border: 2px solid var(--border);
    border-radius: 16px;
    padding: 12px;
    cursor: pointer;
    background: #fff;
    transition: border-color .15s, transform .15s, box-shadow .15s;
    position: relative;
  }
  .theme-card:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(0,0,0,.07); }
  .theme-card.active {
    border-color: var(--accent);
    box-shadow: 0 0 0 4px rgba(216, 108, 154, 0.16);
  }
  .theme-card .check-badge {
    position: absolute;
    top: -10px;
    right: 12px;
    z-index: 5;
    font-size: 11px;
    font-weight: 800;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--accent);
    color: #fff;
    box-shadow: 0 2px 6px rgba(185, 79, 125, 0.28);
    display: none;
  }
  .theme-card.active .check-badge { display: inline-block; }

  .mini-screen {
    height: 112px;
    border-radius: 11px;
    padding: 10px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    position: relative;
    overflow: hidden;
    margin-bottom: 10px;
  }
  .mini-ribbon {
    position: absolute;
    top: 6px;
    right: 8px;
    font-size: 14px;
    opacity: 0;
    transition: opacity .2s;
    filter: drop-shadow(0 1px 2px rgba(0,0,0,.2));
  }
  body.ribbon-on .mini-ribbon { opacity: 1; }
  .mini-sparkle {
    position: absolute;
    top: 8px;
    left: 10px;
    font-size: 12px;
    opacity: .85;
  }
  .mini-box {
    border-radius: 8px;
    padding: 7px 9px;
    font-size: 11px;
    line-height: 1.35;
    margin-top: auto;
  }
  .mini-speaker {
    font-size: 10px;
    font-weight: 800;
    margin-bottom: 2px;
    opacity: .9;
  }
  .mini-princess {
    background: linear-gradient(135deg, #ffe3ef 0%, #fff6fa 52%, #f7e4ff 100%);
    border: 1px solid #f2b7d1;
  }
  .mini-princess .mini-box {
    background: rgba(255, 250, 253, 0.92);
    border: 1.5px solid #e79bc0;
    color: #5b2b45;
  }
  .mini-sunshine {
    background: linear-gradient(135deg, #fff1cf 0%, #fff9eb 55%, #ffe3c4 100%);
    border: 1px solid #f0cb8d;
  }
  .mini-sunshine .mini-box {
    background: rgba(255, 252, 244, 0.93);
    border: 1.5px solid #e3a755;
    color: #51381c;
  }
  .mini-mint {
    background: linear-gradient(135deg, #dcf7ef 0%, #f1fcf9 55%, #e8e6ff 100%);
    border: 1px solid #a8dfd0;
  }
  .mini-mint .mini-box {
    background: rgba(248, 255, 253, 0.93);
    border: 1.5px solid #7ec7b7;
    color: #214a44;
  }
  .mini-dark {
    background: linear-gradient(135deg, #1b1720 0%, #2a212a 60%, #151218 100%);
    border: 1px solid #493b4b;
  }
  .mini-dark .mini-box {
    background: rgba(20, 17, 24, 0.88);
    border: 1.5px solid #6b586e;
    color: #ece3ee;
  }
  .theme-name { font-weight: 800; font-size: 14px; }
  .theme-desc { font-size: 12px; color: var(--muted); margin-top: 2px; }

  /* 2열 설정 그리드 */
  .two-col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 18px;
  }
  @media (max-width: 820px) {
    .two-col { grid-template-columns: 1fr; }
  }

  .option-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 11px 0;
    border-bottom: 1px dashed #efe1ea;
  }
  .option-row > div:first-child {
    flex: 1;
    min-width: 0;
  }
  .option-row:last-child { border-bottom: none; padding-bottom: 2px; }
  .opt-label { font-weight: 700; font-size: 14px; }
  .opt-hint { font-size: 12px; color: var(--muted); margin-top: 2px; }
  @media (max-width: 520px) {
    .option-row.has-seg {
      flex-direction: column;
      align-items: flex-start;
      gap: 8px;
    }
    .option-row.has-seg .seg {
      max-width: 100%;
    }
  }

  /* 토글 스위치 */
  .switch {
    position: relative;
    display: inline-block;
    width: 48px;
    height: 26px;
    flex-shrink: 0;
  }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute;
    inset: 0;
    cursor: pointer;
    background: #dcd0d8;
    border-radius: 999px;
    transition: background .18s;
  }
  .slider:before {
    content: "";
    position: absolute;
    width: 20px;
    height: 20px;
    left: 3px;
    top: 3px;
    background: #fff;
    border-radius: 50%;
    transition: transform .18s;
    box-shadow: 0 2px 4px rgba(0,0,0,.18);
  }
  .switch input:checked + .slider { background: var(--accent); }
  .switch input:checked + .slider:before { transform: translateX(22px); }

  /* 세그먼트 버튼 */
  .seg {
    display: inline-flex;
    background: var(--surface-soft);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 3px;
    gap: 3px;
    flex-wrap: nowrap;
    flex-shrink: 0;
  }
  .seg button {
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 12px;
    font-weight: 700;
    padding: 5px 9px;
    border-radius: 8px;
    cursor: pointer;
    white-space: nowrap;
    transition: background .15s, color .15s;
  }
  .seg button.active {
    background: #fff;
    color: var(--accent-deep);
    box-shadow: 0 2px 6px rgba(130, 58, 96, 0.14);
  }
  .seg button:disabled { opacity: .45; cursor: not-allowed; }

  /* 폰트 카드 */
  .font-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    margin-top: 8px;
  }
  @media (max-width: 620px) {
    .font-grid { grid-template-columns: 1fr; }
  }
  .font-card {
    border: 2px solid var(--border);
    border-radius: 13px;
    padding: 11px 12px;
    cursor: pointer;
    background: #fff;
    transition: border-color .15s, background .15s;
  }
  .font-card.active {
    border-color: var(--accent);
    background: #fff8fb;
  }
  .font-sample {
    font-size: 15px;
    margin-bottom: 4px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .font-pixel .font-sample { font-family: "Courier New", monospace; letter-spacing: 0.04em; }
  .font-gothic .font-sample { font-family: "Malgun Gothic", sans-serif; }
  .font-serif .font-sample { font-family: "HANBatang", "Batang", Georgia, serif; }
  .font-phone .font-sample img { display: block; max-width: 100%; background: #3a0a0d; border-radius: 4px; padding: 2px 6px; box-sizing: border-box; }
  .font-meta { font-size: 12px; color: var(--muted); }

  /* 실행 바 & 로그 */
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }
  .btn {
    border: none;
    border-radius: 12px;
    padding: 12px 18px;
    font-family: inherit;
    font-size: 14px;
    font-weight: 800;
    cursor: pointer;
    transition: transform .12s, filter .12s, opacity .12s;
  }
  .btn:hover:not(:disabled) { transform: translateY(-1px); filter: brightness(1.03); }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn-primary {
    background: linear-gradient(135deg, #e278a6, #c65386);
    color: #fff;
    box-shadow: 0 6px 16px rgba(198, 83, 134, 0.28);
  }
  .btn-soft {
    background: #f6e9f1;
    color: #6b3854;
    border: 1px solid #e4c6d8;
  }
  .btn-ko {
    background: #edf5ff;
    color: #26548a;
    border: 1px solid #c3daf7;
  }
  .btn-danger {
    background: #fff0f2;
    color: #a8283f;
    border: 1px solid #f0bec8;
  }

  .log-box {
    margin-top: 14px;
    background: #221b22;
    color: #f4e9f2;
    border-radius: 12px;
    padding: 14px 16px;
    font-family: Consolas, "D2Coding", monospace;
    font-size: 12.5px;
    min-height: 130px;
    max-height: 290px;
    overflow-y: auto;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .notice-bar {
    display: none;
    padding: 12px 15px;
    border-radius: 12px;
    font-size: 13px;
    font-weight: 700;
    margin-bottom: 14px;
  }
  .notice-bar.show { display: block; }
  .notice-bar.warn { background: #fff5e6; border: 1px solid #f0cb8d; color: #8c4f09; }
  .notice-bar.danger { background: #fdecee; border: 1px solid #f1b6c1; color: #962238; }

  .sub-indent {
    margin-top: 8px;
    padding: 10px 12px;
    background: var(--surface-soft);
    border-radius: 11px;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }
  #seg-ribbon-style {
    flex-wrap: wrap;
    max-width: 100%;
  }
  .ingame-card {
    background: linear-gradient(135deg, #fff5fa 0%, #f6f3ff 100%);
    border: 1.5px solid #e7bed6;
  }
  .ingame-badge {
    display: inline-block;
    margin-top: 6px;
    font-size: 11.5px;
    font-weight: 700;
    color: var(--accent-deep);
    background: #fff;
    border: 1px solid #ebd0e1;
    border-radius: 8px;
    padding: 4px 9px;
  }
  .font-preview-pixel .mini-box { font-family: "Courier New", monospace; }
  .font-preview-gothic .mini-box { font-family: "Malgun Gothic", sans-serif; }
  .font-preview-phone .mini-box { font-family: "Malgun Gothic", sans-serif; font-weight: 700; }
  .font-preview-serif .mini-box { font-family: "HANBatang", "Batang", Georgia, serif; }
</style>
</head>
<body class="font-preview-pixel">
<div class="wrap">
  <header>
    <div class="title-block">
      <h1>👑 《두칠(頭七)》 모드 설정 매니저</h1>
      <p>한국어 패치 v__PACK_VERSION__ 위에 테마 · 리본 · 공포 완화 · 편의 기능 · 폰트를 원하는 대로 조합해요.</p>
    </div>
    <div class="status-pills">
      <span id="pill-game" class="pill">게임 폴더 확인 중...</span>
      <span id="pill-running" class="pill">실행 상태 확인 중...</span>
      <span id="pill-mode" class="pill">현재 상태 확인 중...</span>
      <a id="link-skins" style="display:none" class="pill link" href="/preview/skins" target="_blank" rel="noopener">🎨 스킨 미리보기</a>
      <a id="link-ribbon" style="display:none" class="pill link" href="/preview/ribbon" target="_blank" rel="noopener">🎀 리본 미리보기</a>
    </div>
  </header>

  <div id="warn-banner" class="notice-bar"></div>

  <!-- 0. 인게임 [모드 설정] 실시간 메뉴 토글 카드 -->
  <section class="section ingame-card">
    <div class="option-row" style="padding:2px 0; border-bottom:none;">
      <div>
        <div class="opt-label">🎮 인게임 [모드 설정] 메뉴 (추천 · 기본 켜짐)</div>
        <div class="opt-hint">게임 안 [설정] 화면 아래에 [모드 설정] 버튼을 넣어 테마·리본·공포 완화·QTE·외곽선을 게임 종료 없이 실시간 변경합니다. (글꼴·이름 표기는 여기서 적용)</div>
        <div id="ingame-mode-badge" class="ingame-badge">✨ 아래 테마·리본·공포 완화·QoL 선택값이 게임 초기 설정으로 들어가며, 게임 안에서도 언제든 실시간 전환돼요.</div>
      </div>
      <label class="switch">
        <input type="checkbox" id="opt-ingame-menu" checked />
        <span class="slider"></span>
      </label>
    </div>
  </section>

  <!-- 폰(원격 플레이)으로 할 때 쓰는 묶음 -->
  <section class="section">
    <div class="option-row" style="padding:2px 0; border-bottom:none;">
      <div>
        <div class="opt-label">📱 폰으로 누워서 할 때</div>
        <div class="opt-hint">Steam Link 처럼 폰 화면으로 볼 때 편한 값으로 바꿔요: 굵고 큰 글꼴 · QTE 2배 · [신중] 표시 · 퍼즐 9회. 테마와 꾸미기는 그대로예요. 누른 뒤 맨 아래 [적용하기]를 눌러 주세요.</div>
      </div>
      <button type="button" class="btn-mini" id="btn-phone-set">폰용으로 맞추기</button>
    </div>
  </section>

  <!-- 1. 상단 4개 테마 실시간 미리보기 카드 -->
  <section class="section">
    <div class="section-title">
      <span>1. 화면 테마 고르기</span>
      <span class="section-sub">카드를 눌러 분위기를 바로 비교해 보세요</span>
    </div>
    <div class="theme-grid" id="theme-grid">
      <div class="theme-card active" data-theme="princess">
        <span class="check-badge">선택됨</span>
        <div class="mini-screen mini-princess">
          <span class="mini-sparkle">✨🌸</span>
          <span class="mini-ribbon">🎀</span>
          <div class="mini-box">
            <div class="mini-speaker">이우정</div>
            <div class="mini-line">부드러운 로즈 크림 톤으로 편하게 읽어요.</div>
          </div>
        </div>
        <div class="theme-name">👑 로얄 공주풍</div>
        <div class="theme-desc">로즈 핑크 · 크림 · 부드러운 빛감</div>
      </div>

      <div class="theme-card" data-theme="daylight">
        <span class="check-badge">선택됨</span>
        <div class="mini-screen mini-sunshine">
          <span class="mini-sparkle">☀️🌼</span>
          <span class="mini-ribbon">🎀</span>
          <div class="mini-box">
            <div class="mini-speaker">이우정</div>
            <div class="mini-line">따스한 햇살 잡지사 분위기로 밝아져요.</div>
          </div>
        </div>
        <div class="theme-name">☀️ 햇살 잡지사</div>
        <div class="theme-desc">따뜻한 햇살 크림 · 에디토리얼 톤</div>
      </div>

      <div class="theme-card" data-theme="pastel">
        <span class="check-badge">선택됨</span>
        <div class="mini-screen mini-mint">
          <span class="mini-sparkle">🌿🫧</span>
          <span class="mini-ribbon">🎀</span>
          <div class="mini-box">
            <div class="mini-speaker">이우정</div>
            <div class="mini-line">산뜻한 파스텔 민트와 라벤더 색감이에요.</div>
          </div>
        </div>
        <div class="theme-name">🌿 파스텔 민트</div>
        <div class="theme-desc">청량한 민트 · 라벤더 파스텔 무드</div>
      </div>

      <div class="theme-card" data-theme="original">
        <span class="check-badge">선택됨</span>
        <div class="mini-screen mini-dark">
          <span class="mini-sparkle">🕯️</span>
          <span class="mini-ribbon">🎀</span>
          <div class="mini-box">
            <div class="mini-speaker">이우정</div>
            <div class="mini-line">원작 특유의 어두운 괴담 분위기를 유지해요.</div>
          </div>
        </div>
        <div class="theme-name">🕯️ 원작 다크</div>
        <div class="theme-desc">스킨 없이 원작 색감 그대로 유지</div>
      </div>
    </div>
  </section>

  <div class="two-col">
    <!-- 2. 꾸미기 & 공포 완화 -->
    <section class="section">
      <div class="section-title">
        <span>2. 꾸미기 · 공포 완화</span>
        <span class="section-sub">비주얼 &amp; 연출 조절</span>
      </div>

      <div class="option-row">
        <div>
          <div class="opt-label">🎀 리본 장식 (V2 캐해 26종)</div>
          <div class="opt-hint">전 캐릭터 스탠딩(718장) 머리에 귀여운 일러스트 리본을 싹 다 달아줘요.</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="opt-ribbon-on" checked />
          <span class="slider"></span>
        </label>
      </div>
      <div class="sub-indent" id="ribbon-style-row">
        <span class="opt-hint" style="margin:0;">리본 스타일 선택</span>
        <div class="seg" id="seg-ribbon-style">
          <button type="button" data-val="auto" class="active">✨ 캐해 맞춤 26종 (V2 · 두칠 화풍 추천)</button>
          <button type="button" data-val="pastel">🎀 파스텔 4종 (V1)</button>
          <button type="button" data-val="off">끄기</button>
        </div>
      </div>

      <div class="option-row">
        <div>
          <div class="opt-label">✨ 공포 눈알 → 반짝이 교체</div>
          <div class="opt-hint">불쾌한 눈알 그래픽을 아기자기한 반짝이 장식으로 바꿔요.</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="opt-replace-eyes" />
          <span class="slider"></span>
        </label>
      </div>

      <div class="option-row has-seg">
        <div>
          <div class="opt-label">🫧 공포 연출·셰이더 완화</div>
          <div class="opt-hint">글리치·흔들림 셰이더와 화면 공포 효과를 부드럽게 낮춰요.</div>
        </div>
        <div class="seg" id="seg-horror-calm">
          <button type="button" data-val="off" class="active">끄기</button>
          <button type="button" data-val="soft">부드럽게</button>
          <button type="button" data-val="zero">최소화</button>
        </div>
      </div>

      <div class="option-row has-seg">
        <div>
          <div class="opt-label">🖋️ 밝은 글자 외곽선 강도</div>
          <div class="opt-hint">밝은 테마 배경에서도 흰 글자가 또렷하게 보이게 해요(표준/진하게 권장).</div>
        </div>
        <div class="seg" id="seg-text-outline">
          <button type="button" data-val="off">끄기</button>
          <button type="button" data-val="standard" class="active">표준</button>
          <button type="button" data-val="strong">진하게</button>
        </div>
      </div>
    </section>

    <!-- 3. 편의 기능 (QoL 4종) -->
    <section class="section">
      <div class="section-title">
        <span>3. 플레이 편의 기능 (QoL 4종)</span>
        <span class="section-sub">DLC·업적은 건드리지 않아요</span>
      </div>

      <div class="option-row">
        <div>
          <div class="opt-label">⏱️ QTE 제한시간 2배 연장</div>
          <div class="opt-hint">진짜 QTE 195곳만 2배로 늘려요. 포럼 댓글과 반전 QTE(버티기)는 자동 보호돼요.</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="opt-qte" checked />
          <span class="slider"></span>
        </label>
      </div>

      <div class="option-row">
        <div>
          <div class="opt-label">🛡️ 죽음(BE) 선택지 [신중] 경고</div>
          <div class="opt-hint">원작에 표시가 없는 즉사·분기 선택지 10곳에 깔끔하게 경고 표식을 붙여요.</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="opt-caution" checked />
          <span class="slider"></span>
        </label>
      </div>

      <div class="option-row">
        <div>
          <div class="opt-label">🧩 오장 퍼즐 이동 횟수 5회 → 9회</div>
          <div class="opt-hint">퍼즐 미니게임 남은 행동 횟수를 9회로 넉넉하게 늘려줘요.</div>
        </div>
        <label class="switch">
          <input type="checkbox" id="opt-puzzle" checked />
          <span class="slider"></span>
        </label>
      </div>

      <div class="option-row has-seg">
        <div>
          <div class="opt-label">🌙 화면 흔들림·번쩍임 이벤트 완화</div>
          <div class="opt-hint">흔들기 588회 · 강렬한 플래시 100회의 자극을 줄여요.</div>
        </div>
        <div class="seg" id="seg-calm-events">
          <button type="button" data-val="off">원본</button>
          <button type="button" data-val="soft" class="active">부드럽게</button>
          <button type="button" data-val="zero">끄기(최소)</button>
        </div>
      </div>
    </section>
  </div>

  <!-- 4. 귀염 꾸미기 5종 -->
  <section class="section">
    <div class="section-title">
      <span>4. ✨ 귀염 꾸미기 5종 <span class="section-sub">(인게임 2탭에서 실시간 전환 가능)</span></span>
      <button type="button" class="btn-mini" id="btn-cute-all-on">✨ 귀염 5종 한 번에 켜기</button>
    </div>

    <div class="option-row has-seg">
      <div>
        <div class="opt-label">🌸 벚꽃·반짝이 + 클릭 하트</div>
        <div class="opt-hint">화면에 흩날리는 벚꽃·반짝이 파티클과 클릭 하트 효과를 켜요.</div>
      </div>
      <div class="seg" id="seg-cute-particles">
        <button type="button" data-val="off" class="active">꺼짐</button>
        <button type="button" data-val="soft">은은하게</button>
        <button type="button" data-val="sparkle">화려하게</button>
      </div>
    </div>

    <div class="option-row">
      <div>
        <div class="opt-label">✨ 스탠딩 표정 스티커</div>
        <div class="opt-hint">웃음·긴장·화남·고민·울음·부끄 표정 스탠딩 머리 옆에 귀여운 낙서 스티커를 붙여줘요.</div>
      </div>
      <label class="switch">
        <input type="checkbox" id="opt-cheek-blush" />
        <span class="slider"></span>
      </label>
    </div>

    <div class="option-row has-seg">
      <div>
        <div class="opt-label">🦊 대화창 카오모지 마스코트</div>
        <div class="opt-hint">대화창 구석에 표정이 바뀌는 귀여운 꼬마 마스코트를 띄워요.</div>
      </div>
      <div class="seg" id="seg-mini-mascot">
        <button type="button" data-val="off" class="active">꺼짐</button>
        <button type="button" data-val="fox">여우</button>
        <button type="button" data-val="bunny">토끼</button>
        <button type="button" data-val="cat">깜냥이</button>
      </div>
    </div>

    <div class="option-row">
      <div>
        <div class="opt-label">💫 화자 미니 심볼 + 하트 넘김 커서</div>
        <div class="opt-hint">인물별 미니 심볼(25종)과 대사 끝 반짝이는 하트 커서를 표시해요.</div>
      </div>
      <label class="switch">
        <input type="checkbox" id="opt-speaker-symbol" />
        <span class="slider"></span>
      </label>
    </div>

    <div class="option-row has-seg">
      <div>
        <div class="opt-label">🔔 공포 효과음 순화 + 귀여운 버튼음</div>
        <div class="opt-hint">깜짝 공포 효과음을 부드러운 차임/무음으로 바꾸고 버튼음을 귀엽게 바꿔요.</div>
      </div>
      <div class="seg" id="seg-cute-audio">
        <button type="button" data-val="off" class="active">원작</button>
        <button type="button" data-val="cute">귀엽게</button>
        <button type="button" data-val="mute_horror">공포음 무음</button>
      </div>
    </div>
  </section>

  <!-- 5. 폰트 & 이름 표기 -->
  <section class="section">
    <div class="section-title">
      <span>5. 폰트 · 인물 이름 표기</span>
      <span class="section-sub">한패 v__PACK_VERSION__ 줄바꿈 폭과 100% 호환돼요</span>
    </div>

    <div class="font-grid" id="font-grid">
      <div class="font-card font-pixel active" data-font="pixel">
        <div class="font-sample">두칠괴담 — 다정하게 읽어 봐요</div>
        <div class="font-meta"><strong>도트 픽셀</strong> · 한패 기본 (즉시 적용)</div>
      </div>
      <div class="font-card font-gothic" data-font="gothic">
        <div class="font-sample">두칠괴담 — 다정하게 읽어 봐요</div>
        <div class="font-meta"><strong>깔끔 고딕</strong> · 맑은 고딕 기반</div>
      </div>
      <div class="font-card font-serif" data-font="serif">
        <div class="font-sample">두칠괴담 — 다정하게 읽어 봐요</div>
        <div class="font-meta"><strong>우아한 명조</strong> · 함초롬바탕 기반 (공주풍 추천)</div>
      </div>
      <div class="font-card font-phone" data-font="phone">
        <div class="font-sample"><img src="/files/assets/preview/font-notosans-bold-large.png" alt="게임에 들어가는 글자 그대로예요" /></div>
        <div class="font-meta"><strong>굵고 큰 고딕</strong> · Noto Sans KR · 폰처럼 작은 화면용</div>
      </div>
    </div>

    <div class="option-row has-seg" style="margin-top:12px;">
      <div>
        <div class="opt-label">🏷️ 인물 이름 표기</div>
        <div class="opt-hint">한국 한자 독음(예: 이우정·자거보소) 또는 중국어 발음(예: 리위팅·즈처 푸자오)을 골라요.</div>
      </div>
      <div class="seg" id="seg-name-mode">
        <button type="button" data-val="hanja" class="active">한자 독음 (기본)</button>
        <button type="button" data-val="pinyin">중국어 발음</button>
      </div>
    </div>
  </section>

  <!-- 6. 적용 / 복구 실행 & 실시간 로그 -->
  <section class="section">
    <div class="section-title">
      <span>6. 적용 및 복구</span>
      <span class="section-sub" id="job-status-text">대기 중이에요</span>
    </div>
    <div class="actions">
      <button type="button" class="btn btn-primary" id="btn-apply">✨ 선택한 모드 적용하기</button>
      <button type="button" class="btn btn-soft" id="btn-preview">🔍 미리보기 검증 (파일 무수정)</button>
      <button type="button" class="btn btn-ko" id="btn-restore-ko">🔄 순정 한국어 패치 복구</button>
      <button type="button" class="btn btn-danger" id="btn-restore-orig">📦 중국어 원작 완전 복구</button>
    </div>
    <div class="log-box" id="log-box">준비가 완료되었어요. 원하시는 옵션을 고른 뒤 [선택한 모드 적용하기]를 눌러 주세요.</div>
  </section>
</div>

<script>
const state = {
  ingame_menu: true,
  theme: "princess",
  ribbon_on: true,
  ribbon_style: "auto",
  replace_eyes: true,
  horror_calm: "soft",
  calm_events: "soft",
  timeout_mult: 2.0,
  caution_hints: true,
  puzzle_moves: true,
  font_preset: "pixel",
  name_mode: "hanja",
  text_outline: "standard",
  cute_particles: "off",
  cheek_blush: false,
  mini_mascot: "off",
  speaker_symbol: false,
  cute_audio: "off",
};

// 게임 안에서 고른 값 가운데 이 화면이 못 보여 주는 것. 여기서 새로 고르기 전에는 건드리지 않아요
const keepIngame = new Set();

// 게임 안에서 바꾼 값이 있으면 지난번 적용값보다 그것을 먼저 보여 줘요
function useIngameCfg(c) {
  const known = [...document.querySelectorAll(".theme-card")].map(el => el.dataset.theme);
  if (known.includes(c.theme)) state.theme = c.theme; else keepIngame.add("theme");
  if (c.flashCalm === c.shakeCalm && c.shakeCalm === c.effectCalm) state.horror_calm = c.flashCalm;
  else keepIngame.add("horrorCalm");
  if (c.ribbon !== state.ribbon_on) {
    state.ribbon_on = c.ribbon;
    state.ribbon_style = c.ribbon ? "auto" : "off";
  }
  state.replace_eyes = c.replaceEyes;
  state.timeout_mult = c.qteMult;
  state.caution_hints = c.cautionHints;
  state.puzzle_moves = c.puzzleMoves;
  state.text_outline = c.textOutline;
  state.cute_particles = c.cuteParticles;
  state.cheek_blush = c.cheekBlush;
  state.mini_mascot = c.miniMascot;
  state.speaker_symbol = c.speakerSymbol;
  state.cute_audio = c.cuteAudio;
}

let pollTimer = null;

function setSegValue(segId, val) {
  const seg = document.getElementById(segId);
  if (!seg) return;
  seg.querySelectorAll("button").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.val === val);
  });
}

function syncUI() {
  document.querySelectorAll(".theme-card").forEach(c => {
    c.classList.toggle("active", c.dataset.theme === state.theme);
  });
  document.querySelectorAll(".font-card").forEach(c => {
    c.classList.toggle("active", c.dataset.font === state.font_preset);
  });
  document.body.classList.toggle("ribbon-on", state.ribbon_on);
  document.body.classList.remove("font-preview-pixel", "font-preview-gothic", "font-preview-serif", "font-preview-phone");
  document.body.classList.add("font-preview-" + state.font_preset);

  document.getElementById("opt-ingame-menu").checked = state.ingame_menu;
  const igBadge = document.getElementById("ingame-mode-badge");
  if (igBadge) {
    igBadge.textContent = state.ingame_menu
      ? "✨ 아래 테마·리본·공포 완화·QoL 선택값이 게임 초기 설정으로 들어가며, 게임 안에서도 언제든 실시간 전환돼요."
      : "📦 정적 팩 베이킹 모드(V1): 선택한 테마·리본·QoL을 게임 팩(data00~05.bin)에 직접 구워 적용해요.";
  }

  document.getElementById("opt-ribbon-on").checked = state.ribbon_on;
  document.getElementById("opt-replace-eyes").checked = state.replace_eyes;
  document.getElementById("opt-qte").checked = state.timeout_mult > 1.0;
  document.getElementById("opt-caution").checked = state.caution_hints;
  document.getElementById("opt-puzzle").checked = state.puzzle_moves;
  document.getElementById("opt-cheek-blush").checked = state.cheek_blush;
  document.getElementById("opt-speaker-symbol").checked = state.speaker_symbol;

  const effRibbonSeg = state.ribbon_on
    ? (state.ribbon_style === "pastel" ? "pastel" : "auto")
    : "off";
  setSegValue("seg-ribbon-style", effRibbonSeg);
  setSegValue("seg-horror-calm", state.horror_calm);
  setSegValue("seg-calm-events", state.calm_events);
  setSegValue("seg-name-mode", state.name_mode);
  setSegValue("seg-text-outline", state.text_outline);
  setSegValue("seg-cute-particles", state.cute_particles);
  setSegValue("seg-mini-mascot", state.mini_mascot);
  setSegValue("seg-cute-audio", state.cute_audio);

  const spk = state.name_mode === "hanja" ? "이우정" : "리위팅";
  const cautionTag = state.caution_hints ? " [신중]" : "";
  document.querySelectorAll(".mini-speaker").forEach(el => { el.textContent = spk; });
  document.querySelector(".mini-princess .mini-line").textContent = "부드러운 로즈 크림 톤으로 편하게 읽어요." + cautionTag;
  document.querySelector(".mini-sunshine .mini-line").textContent = "따스한 햇살 잡지사 분위기로 밝아져요." + cautionTag;
  document.querySelector(".mini-mint .mini-line").textContent = "산뜻한 파스텔 민트와 라벤더 색감이에요." + cautionTag;
  document.querySelector(".mini-dark .mini-line").textContent = "원작 특유의 어두운 괴담 분위기를 유지해요." + cautionTag;
}

function setButtonsDisabled(disabled) {
  ["btn-apply", "btn-preview", "btn-restore-ko", "btn-restore-orig"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.disabled = disabled;
  });
}

async function refreshStatus() {
  try {
    const res = await fetch("/api/status");
    const st = await res.json();
    for (const k of ["skins", "ribbon"]) {  // 배포본에는 미리보기 그림이 없어요. 없는 것은 단추도 안 보여요
      document.getElementById("link-" + k).style.display = (st.previews || {})[k] ? "" : "none";
    }

    const pGame = document.getElementById("pill-game");
    if (st.game_found) {
      pGame.textContent = "✅ 게임 폴더 찾음";
      pGame.className = "pill ok";
      pGame.title = st.game_dir;
    } else {
      pGame.textContent = "⚠️ 게임 폴더 미발견";
      pGame.className = "pill danger";
    }

    const pRun = document.getElementById("pill-running");
    const banner = document.getElementById("warn-banner");
    if (st.touqi_running) {
      pRun.textContent = "⛔ Touqi.exe 실행 중";
      pRun.className = "pill danger";
      banner.textContent = "지금 《두칠(頭七)》 게임이 실행 중이에요. 게임을 완전히 종료한 뒤 적용하거나 복구해 주세요.";
      banner.className = "notice-bar show danger";
    } else {
      pRun.textContent = "🟢 게임 종료됨";
      pRun.className = "pill ok";
      if (st.missing_packages_help) {
        banner.textContent = "모드 기능에 필요한 부품이 아직 없어요. 까만 창을 닫고 「모드-설정.bat」을 다시 열면 받을 수 있어요.";
        banner.className = "notice-bar show warn";
        if (!window._shownPackagesHelp) {
          window._shownPackagesHelp = true;
          document.getElementById("log-box").textContent = st.missing_packages_help;
        }
      } else if (!st.touqi_backup_ok) {
        banner.textContent = "한국어 패치의 원본 백업을 찾지 못했어요. 이 창을 닫고 install.bat 으로 한국어 패치를 먼저 설치해 주세요. 이미 설치했다면 설치했던 폴더의 모드-설정.bat 을 열어 주세요.";
        banner.className = "notice-bar show warn";
      } else {
        banner.className = "notice-bar";
      }
    }

    const pMode = document.getElementById("pill-mode");
    const act = st.active_mods;
    if (!act) {
      pMode.textContent = "📌 상태: 기록 없음";
      pMode.className = "pill";
    } else if (act.mode === "modded") {
      const opt = act.options || {};
      pMode.textContent = "✨ 적용됨: " + (opt.theme || "custom");
      pMode.className = "pill ok";
    } else if (act.mode === "ko_vanilla") {
      pMode.textContent = "🔄 순정 한패 v__PACK_VERSION__";
      pMode.className = "pill ok";
    } else if (act.mode === "original") {
      pMode.textContent = "📦 중국어 원작";
      pMode.className = "pill warn";
    }

    if (act && act.options && !window._loadedInitialState) {
      window._loadedInitialState = true;
      const o = act.options;
      if (typeof o.ingame_menu === "boolean") state.ingame_menu = o.ingame_menu;
      if (o.theme) state.theme = o.theme;
      if (o.ribbon_style) {
        state.ribbon_on = o.ribbon_style !== "off";
        state.ribbon_style = o.ribbon_style === "pastel" ? "pastel" : (o.ribbon_style === "off" ? "off" : "auto");
      }
      if (typeof o.replace_eyes === "boolean") state.replace_eyes = o.replace_eyes;
      if (o.horror_calm) state.horror_calm = o.horror_calm;
      if (o.calm_events) state.calm_events = o.calm_events;
      if (typeof o.timeout_mult === "number") state.timeout_mult = o.timeout_mult;
      if (typeof o.caution_hints === "boolean") state.caution_hints = o.caution_hints;
      if (typeof o.puzzle_moves === "boolean") state.puzzle_moves = o.puzzle_moves;
      if (o.font_preset) state.font_preset = o.font_preset;
      if (o.name_mode) state.name_mode = o.name_mode;
      if (typeof o.text_outline === "string") state.text_outline = o.text_outline;
      else if (typeof o.text_outline === "boolean") state.text_outline = o.text_outline ? "standard" : "off";
      if (o.cute_particles) state.cute_particles = o.cute_particles;
      if (typeof o.cheek_blush === "boolean") state.cheek_blush = o.cheek_blush;
      if (o.mini_mascot) state.mini_mascot = o.mini_mascot;
      if (typeof o.speaker_symbol === "boolean") state.speaker_symbol = o.speaker_symbol;
      if (o.cute_audio) state.cute_audio = o.cute_audio;
      syncUI();
    } else if (!window._loadedInitialState && st.default_name_mode) {
      window._loadedInitialState = true;
      state.name_mode = st.default_name_mode;
      syncUI();
    }
    if (st.ingame_cfg && !window._loadedIngame) {
      window._loadedIngame = true;
      useIngameCfg(st.ingame_cfg);
      syncUI();
    }
  } catch (e) {
    console.error(e);
  }
}

let pollMisses = 0;
function showLost() {
  document.getElementById("log-box").textContent =
    "이 화면과 이어진 까만 창이 닫힌 것 같아요.\n" +
    "「모드-설정.bat」을 다시 더블클릭하고, 새로 열린 화면에서 이어서 해 주세요.\n" +
    "적용하는 도중에 닫혔다면 다시 적용하면 돼요. 끊긴 작업은 알아서 정리해요.";
  document.getElementById("job-status-text").textContent = "❌ 연결이 끊겼어요";
  setButtonsDisabled(false);
}

async function pollJob() {
  try {
    const res = await fetch("/api/job");
    const job = await res.json();
    pollMisses = 0;
    const box = document.getElementById("log-box");
    const txt = document.getElementById("job-status-text");
    if (job.logs && job.logs.length > 0) {
      box.textContent = job.logs.join("\n");
      box.scrollTop = box.scrollHeight;
    }
    if (job.running) {
      txt.textContent = "진행 중이에요... (" + job.elapsed_sec + "초)";
      setButtonsDisabled(true);
    } else {
      setButtonsDisabled(false);
      if (job.status === "done") {
        txt.textContent = "✅ 완료되었어요! (" + job.elapsed_sec + "초)";
      } else if (job.status === "error") {
        txt.textContent = "❌ 오류가 발생했어요";
      } else {
        txt.textContent = "대기 중이에요";
      }
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      refreshStatus();
    }
  } catch (e) {
    console.error(e);
    if (++pollMisses >= 5) {
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = null;
      pollMisses = 0;
      showLost();
    }
  }
}

async function startRequest(url, payload) {
  setButtonsDisabled(true);
  document.getElementById("job-status-text").textContent = "요청을 보내고 있어요...";
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      document.getElementById("log-box").textContent = "[오류] " + (data.error || res.statusText);
      document.getElementById("job-status-text").textContent = "❌ 시작하지 못했어요";
      setButtonsDisabled(false);
      return;
    }
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollJob, 350);
    pollJob();
  } catch (e) {
    console.error(e);
    showLost();
  }
}

function buildPayload(dryRun) {
  return {
    ingame_menu: state.ingame_menu,
    theme: state.theme,
    ribbon_style: state.ribbon_on ? (state.ribbon_style === "off" ? "auto" : state.ribbon_style) : "off",
    replace_eyes: state.replace_eyes,
    horror_calm: state.horror_calm,
    calm_events: state.calm_events,
    timeout_mult: state.timeout_mult,
    caution_hints: state.caution_hints,
    puzzle_moves: state.puzzle_moves,
    font_preset: state.font_preset,
    name_mode: state.name_mode,
    text_outline: state.text_outline,
    cute_particles: state.cute_particles,
    cheek_blush: state.cheek_blush,
    mini_mascot: state.mini_mascot,
    speaker_symbol: state.speaker_symbol,
    cute_audio: state.cute_audio,
    keep_ingame: [...keepIngame],
    dry_run: !!dryRun,
  };
}

// 이벤트 바인딩
document.querySelectorAll(".theme-card").forEach(card => {
  card.addEventListener("click", () => {
    state.theme = card.dataset.theme;
    keepIngame.delete("theme");
    syncUI();
  });
});
document.querySelectorAll(".font-card").forEach(card => {
  card.addEventListener("click", () => {
    state.font_preset = card.dataset.font;
    syncUI();
  });
});
document.getElementById("opt-ingame-menu").addEventListener("change", e => {
  state.ingame_menu = e.target.checked;
  syncUI();
});
document.getElementById("opt-ribbon-on").addEventListener("change", e => {
  state.ribbon_on = e.target.checked;
  if (state.ribbon_on && state.ribbon_style === "off") state.ribbon_style = "auto";
  syncUI();
});
document.getElementById("opt-replace-eyes").addEventListener("change", e => {
  state.replace_eyes = e.target.checked;
});
document.getElementById("opt-qte").addEventListener("change", e => {
  state.timeout_mult = e.target.checked ? 2.0 : 1.0;
});
document.getElementById("opt-caution").addEventListener("change", e => {
  state.caution_hints = e.target.checked;
  syncUI();
});
document.getElementById("opt-puzzle").addEventListener("change", e => {
  state.puzzle_moves = e.target.checked;
});
document.getElementById("opt-cheek-blush").addEventListener("change", e => {
  state.cheek_blush = e.target.checked;
});
document.getElementById("opt-speaker-symbol").addEventListener("change", e => {
  state.speaker_symbol = e.target.checked;
});
document.getElementById("btn-phone-set").addEventListener("click", () => {
  state.font_preset = "phone";
  if (state.timeout_mult > 0 && state.timeout_mult < 2) state.timeout_mult = 2.0;  // 0 은 무제한이라 그대로 둬요
  state.caution_hints = true;
  state.puzzle_moves = true;
  syncUI();
});
document.getElementById("btn-cute-all-on").addEventListener("click", () => {
  state.cute_particles = "soft";
  state.cheek_blush = true;
  state.mini_mascot = "fox";
  state.speaker_symbol = true;
  state.cute_audio = "cute";
  syncUI();
});

function bindSeg(id, onPick) {
  document.getElementById(id).querySelectorAll("button").forEach(btn => {
    btn.addEventListener("click", () => {
      onPick(btn.dataset.val);
      syncUI();
    });
  });
}
bindSeg("seg-ribbon-style", v => {
  if (v === "off") {
    state.ribbon_on = false;
    state.ribbon_style = "off";
  } else {
    state.ribbon_on = true;
    state.ribbon_style = v;
  }
});
bindSeg("seg-horror-calm", v => { state.horror_calm = v; keepIngame.delete("horrorCalm"); });
bindSeg("seg-calm-events", v => { state.calm_events = v; });
bindSeg("seg-name-mode", v => { state.name_mode = v; });
bindSeg("seg-text-outline", v => { state.text_outline = v; });
bindSeg("seg-cute-particles", v => { state.cute_particles = v; });
bindSeg("seg-mini-mascot", v => { state.mini_mascot = v; });
bindSeg("seg-cute-audio", v => { state.cute_audio = v; });

document.getElementById("btn-apply").addEventListener("click", () => {
  startRequest("/api/apply", buildPayload(false));
});
document.getElementById("btn-preview").addEventListener("click", () => {
  startRequest("/api/preview", buildPayload(true));
});
document.getElementById("btn-restore-ko").addEventListener("click", () => {
  if (!confirm("모드·스킨·리본·QoL을 모두 빼고 순정 한국어 패치(v__PACK_VERSION__)로 되돌릴까요?")) return;
  startRequest("/api/restore", { target: "ko", name_mode: state.name_mode });
});
document.getElementById("btn-restore-orig").addEventListener("click", () => {
  if (!confirm("한국어 패치와 모드를 모두 제거하고 중국어 원작으로 완전히 복구할까요?")) return;
  startRequest("/api/restore", { target: "original" });
});

syncUI();
refreshStatus();
</script>
</body>
</html>
"""


def _describe_error(exc: BaseException) -> str:
    """`KeyError('x')` · `AssertionError()` 처럼 글이 비는 예외도 무엇이 났는지 보이게 해요."""
    text = str(exc).strip()
    name = type(exc).__name__
    if not text:
        return name
    if isinstance(exc, (RuntimeError, ValueError, OSError, JobCancelled)):
        return text
    return f"{name}: {text}"


def _is_local_request(headers: Any, port: int) -> bool:
    """이 PC 의 이 화면에서 온 요청만 받아요.

    브라우저로 연 다른 웹페이지가 `fetch` 로 적용·원작 복구를 걸지 못하게
    `Host`(DNS 리바인딩) 와 `Origin`(교차 출처) 을 확인해요.
    """
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed_hosts |= {"127.0.0.1", "localhost"}  # 브라우저는 80 포트를 Host 에 안 적어요
    host = str(headers.get("Host") or "").strip().lower()
    if host not in allowed_hosts:
        return False
    origin = str(headers.get("Origin") or "").strip().lower()
    if origin and origin not in {f"http://{h}" for h in allowed_hosts}:
        return False
    return True


class _GuiServer(ThreadingHTTPServer):
    # Windows 에서 SO_REUSEADDR 는 이미 쓰이는 포트에 겹쳐 열리게 해요 — 꺼 둬요.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True
    job: _JobState


def _render_missing_preview_html(label: str, rel_path: str) -> bytes:
    safe_label = html.escape(label)
    safe_path = html.escape(rel_path)
    body = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>{safe_label} 준비 중</title>
<style>body{{font-family:"Malgun Gothic",sans-serif;background:#fdf6fa;color:#342430;padding:48px;text-align:center;}}
.card{{max-width:520px;margin:0 auto;background:#fff;border:1px solid #eed7e5;border-radius:18px;padding:28px;}}</style>
</head><body><div class="card">
<h2>{safe_label} 파일이 아직 준비되지 않았어요</h2>
<p><code>{safe_path}</code> 파일이 생성되면 이곳에서 바로 미리 볼 수 있어요.</p>
<p><a href="/">← 모드 설정 화면으로 돌아가기</a></p>
</div></body></html>"""
    return body.encode("utf-8")


def _safe_resolve_static(rel_path: str) -> Path | None:
    cleaned = urllib.parse.unquote(rel_path).lstrip("/")
    if not cleaned or ".." in cleaned.split("/") or "\\" in cleaned:
        return None
    first = cleaned.split("/", 1)[0]
    if first not in ALLOWED_STATIC_ROOTS:
        return None
    root = MODS_DIR.resolve()
    try:
        cand = (root / cleaned).resolve()
        cand.relative_to(root)
    except (OSError, ValueError):  # 널 문자가 든 경로 · 폴더 밖
        return None
    if cand.suffix.lower() not in ALLOWED_STATIC_SUFFIXES:
        return None
    if cand.is_file():
        return cand
    return None


class _StatusCache:
    """`get_status` 는 백업 수백 MB 를 SHA-256 으로 다시 읽어요 — 몇 초 동안은 같은 답을 돌려줘요."""

    def __init__(self, game_dir: Path | None) -> None:
        self._game_dir = game_dir
        self._lock = threading.Lock()
        self._value: dict[str, Any] | None = None
        self._at = 0.0

    def get(self, fresh: bool = False) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            if fresh or self._value is None or now - self._at > STATUS_CACHE_SEC:
                self._value = mod_manager.get_status(game_dir=self._game_dir)
                self._at = time.monotonic()
            return self._value


def make_handler(job: _JobState, default_game_dir: Path | None) -> type[BaseHTTPRequestHandler]:
    status_cache = _StatusCache(default_game_dir)

    class ModGuiHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # 터미널 소음 최소화
            pass

        def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # 브라우저가 먼저 끊은 것 — 할 일이 없어요.
                pass

        def _send_json(self, status: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 1024 * 1024:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not _is_local_request(self.headers, int(self.server.server_address[1])):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "이 PC 의 모드 설정 화면에서 보낸 요청만 받아요."})
                return

            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path == "/" or path == "/index.html":
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", _render_html().replace("__PACK_VERSION__", mod_manager.ko_patch.pack_version()).encode("utf-8"))
                return

            if path == "/api/status":
                self._send_json(HTTPStatus.OK, status_cache.get(fresh=not job.running and job.just_finished()))
                return

            if path == "/api/job":
                self._send_json(HTTPStatus.OK, job.snapshot())
                return

            if path == "/preview/skins":
                if (MODS_DIR / "skins" / "preview.html").is_file():
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/files/skins/preview.html")
                    self.end_headers()
                else:
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/html; charset=utf-8",
                        _render_missing_preview_html("스킨 미리보기", "skins/preview.html"),
                    )
                return

            if path == "/preview/ribbon":
                if (MODS_DIR / "ribbon" / "preview.html").is_file():
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/files/ribbon/preview.html")
                    self.end_headers()
                else:
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/html; charset=utf-8",
                        _render_missing_preview_html("리본 미리보기", "ribbon/preview.html"),
                    )
                return

            if path.startswith("/files/"):
                fp = _safe_resolve_static(path[len("/files/") :])
                if fp is None:
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", "파일을 찾지 못했어요.".encode("utf-8"))
                    return
                ctype, _ = mimetypes.guess_type(str(fp))
                if not ctype:
                    ctype = "application/octet-stream"
                if ctype.startswith("text/") or ctype == "application/javascript":
                    ctype += "; charset=utf-8"
                self._send_bytes(HTTPStatus.OK, ctype, fp.read_bytes())
                return

            self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", "페이지를 찾지 못했어요.".encode("utf-8"))

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not _is_local_request(self.headers, int(self.server.server_address[1])):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "이 PC 의 모드 설정 화면에서 보낸 요청만 받아요."})
                return
            ctype = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "요청 형식이 올바르지 않아요."})
                return
            try:
                body = self._read_json_body()
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"요청 형식이 올바르지 않아요: {exc}"})
                return

            if path in ("/api/apply", "/api/preview"):
                dry_run = (path == "/api/preview") or bool(body.get("dry_run", False))
                ingame_menu = bool(body.get("ingame_menu", True))
                label = "미리보기 검증" if dry_run else "모드 적용"
                if not job.start(label):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "이미 다른 작업이 진행 중이에요. 잠시만 기다려 주세요."})
                    return

                def worker() -> None:
                    try:
                        res = mod_manager.apply_mods(
                            game_dir=default_game_dir,
                            theme=str(body.get("theme") or "princess"),
                            ribbon_style=str(body.get("ribbon_style") or "auto"),
                            replace_eyes=bool(body.get("replace_eyes", False)),
                            horror_calm=str(body.get("horror_calm") or "off"),
                            calm_events=str(body.get("calm_events") or "off"),
                            timeout_mult=float(body.get("timeout_mult", 1.0)),
                            caution_hints=bool(body.get("caution_hints", False)),
                            puzzle_moves=bool(body.get("puzzle_moves", False)),
                            font_preset=str(body.get("font_preset") or "pixel"),
                            name_mode=str(body.get("name_mode") or "hanja"),
                            text_outline=body.get("text_outline", "standard"),
                            cute_particles=str(body.get("cute_particles") or "off"),
                            cheek_blush=bool(body.get("cheek_blush", False)),
                            mini_mascot=str(body.get("mini_mascot") or "off"),
                            speaker_symbol=bool(body.get("speaker_symbol", False)),
                            cute_audio=str(body.get("cute_audio") or "off"),
                            ingame_menu=ingame_menu,
                            keep_ingame=tuple(str(k) for k in body.get("keep_ingame") or ()),
                            dry_run=dry_run,
                            log=job.append_log,
                        )
                        job.finish_ok(res)
                    except BaseException as exc:
                        job.finish_err(_describe_error(exc))

                threading.Thread(target=worker, daemon=True).start()
                self._send_json(HTTPStatus.ACCEPTED, {"started": True, "kind": label})
                return

            if path == "/api/restore":
                target = str(body.get("target") or "").strip().lower()
                if target not in ("ko", "original"):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "복구 대상은 ko 또는 original이어야 해요."})
                    return
                label = "순정 한국어 패치 복구" if target == "ko" else "중국어 원작 완전 복구"
                if not job.start(label):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "이미 다른 작업이 진행 중이에요. 잠시만 기다려 주세요."})
                    return

                def worker() -> None:
                    try:
                        res = mod_manager.restore_mods(
                            target=target,
                            game_dir=default_game_dir,
                            name_mode=body.get("name_mode"),
                            dry_run=bool(body.get("dry_run", False)),
                            log=job.append_log,
                        )
                        job.finish_ok(res)
                    except BaseException as exc:
                        job.finish_err(_describe_error(exc))

                threading.Thread(target=worker, daemon=True).start()
                self._send_json(HTTPStatus.ACCEPTED, {"started": True, "kind": label})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "알 수 없는 요청 경로예요."})

    return ModGuiHandler


def create_server(port: int = 0, game_dir: Path | None = None) -> tuple[_GuiServer, str]:
    job = _JobState()
    handler = make_handler(job, game_dir)
    server = _GuiServer(("127.0.0.1", port), handler)
    server.job = job
    actual_port = int(server.server_address[1])
    url = f"http://127.0.0.1:{actual_port}/"
    return server, url


def _finish_running_job(job: _JobState) -> None:
    """도는 작업을 멈추게 하고 되돌리기까지 끝난 뒤 돌아옵니다(그냥 닫으면 파일이 반만 바뀐 채 남아요)."""
    if not job.request_cancel():
        return
    print("\n[안내] 작업을 멈추고 이전 상태로 되돌리고 있어요. 끝나면 저절로 닫히니 창을 닫지 말아 주세요.")
    while job.running:
        try:
            time.sleep(0.1)
        except KeyboardInterrupt:
            print("[안내] 아직 되돌리는 중이에요. 잠시만 기다려 주세요.")
    logs = job.snapshot()["logs"]
    start = next((i for i, line in enumerate(logs) if line.startswith("[경고]")), len(logs) - 1)
    print("\n".join(logs[start:]))  # 무엇을 되돌렸는지 · 못 되돌렸는지 그대로 보여 줘요


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="《두칠(頭七)》 모드 설정 로컬 웹 UI")
    parser.add_argument("--port", type=int, default=0, help="바인딩 포트 (기본 0 = 빈 포트 자동 배정)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 끄기")
    parser.add_argument("--game-dir", type=Path, default=None, help="Steam 게임 폴더 직접 지정")
    args = parser.parse_args(argv)

    mod_manager.adopt_old_state(game_dir=args.game_dir)
    server, url = create_server(port=args.port, game_dir=args.game_dir)
    print(f"[모드 설정] 로컬 서버가 열렸어요: {url}")
    print("[안내] 설정을 마치면 이 창을 닫거나 Ctrl+C를 눌러 종료할 수 있어요.")
    if not args.no_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _finish_running_job(server.job)
        print("\n[안내] 모드 설정 서버를 종료해요.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
