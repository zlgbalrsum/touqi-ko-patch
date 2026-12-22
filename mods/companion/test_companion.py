#!/usr/bin/env python3
"""두칠괴담 로컬 웹 컴패니언 데이터 무결성 + HTTP 서버 통합 검증 스위트."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import re
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

COMPANION_DIR = Path(__file__).resolve().parent
DATA_DIR = COMPANION_DIR / "data"
WEB_DIR = COMPANION_DIR / "web"

sys.path.insert(0, str(COMPANION_DIR))
import build_data
import server

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
CTRL_LEAK_RE = re.compile(r"\\(?:c\[\d|t\[\d|v\[\d)")
CDN_URL_RE = re.compile(r"https?://", re.I)


def http_get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, hdrs, resp.read()
    except urllib.error.HTTPError as e:
        hdrs = {k.lower(): v for k, v in e.headers.items()}
        return e.code, hdrs, e.read()


def verify_no_copied_game_media() -> None:
    forbidden_exts = {".png", ".jpg", ".jpeg", ".mp3", ".ogg", ".wav", ".webp", ".gif"}
    found = [
        str(p.relative_to(COMPANION_DIR))
        for p in COMPANION_DIR.rglob("*")
        if p.is_file() and p.suffix.lower() in forbidden_exts
    ]
    assert not found, f"저작권 게임 미디어가 companion 폴더에 복제됨: {found[:5]}"
    print("[PASS] 0. 저작권 원본 이미지/오디오 복제 0건 확인")


def verify_data_integrity() -> None:
    # 1) forum.json
    forum = json.loads((DATA_DIR / "forum.json").read_text(encoding="utf-8"))
    f_stories = forum["stories"]
    assert len(f_stories) == 150, f"포럼 전체 스토리 수 불일치: {len(f_stories)}"
    bk = forum["meta"]["by_kind"]
    assert bk.get("forum") == 80, f"포럼 게시글 수 불일치: {bk}"
    assert bk.get("dm") == 57, f"개인 DM 수 불일치: {bk}"
    assert bk.get("special") == 10, f"특수채팅 수 불일치: {bk}"
    assert bk.get("letter") == 3, f"편지 수 불일치: {bk}"

    missing_post_key = [s["story_id"] for s in f_stories if s["kind"] == "forum" and not s["post_key"]]
    assert not missing_post_key, f"POST_TRANSLATIONS 미매칭 포럼 스토리: {missing_post_key}"

    missing_mode = []
    leaked_ctrl = []
    for s in f_stories:
        if not s["title_hanja"] or not s["title_pinyin"]:
            missing_mode.append(("title", s["story_id"]))
        for m in s["messages"]:
            if m["type"] == "text":
                if not m["text_hanja"] and not m["text_pinyin"]:
                    continue
                if bool(m["text_hanja"]) != bool(m["text_pinyin"]):
                    missing_mode.append(("msg", s["story_id"], m["ei"]))
                if CTRL_LEAK_RE.search(m["text_hanja"]) or CTRL_LEAK_RE.search(m["text_pinyin"]):
                    leaked_ctrl.append((s["story_id"], m["ei"], m["text_hanja"][:40]))
            if m["sender_zh"] and (not m["sender_hanja"] or not m["sender_pinyin"]):
                missing_mode.append(("sender", s["story_id"], m["sender_zh"]))
    assert not missing_mode, f"포럼 양 이름 모드 누락: {missing_mode[:5]}"
    assert not leaked_ctrl, f"제어코드 미정리 잔존: {leaked_ctrl[:5]}"
    print(f"[PASS] 1. forum.json 무결성 통과 (150스토리 = 80/57/10/3, 메시지 {forum['meta']['total_messages']}건, 누락 0건)")

    # 2) graph.json
    graph = json.loads((DATA_DIR / "graph.json").read_text(encoding="utf-8"))
    g_stories = graph["stories"]
    assert len(g_stories) == 512, f"스토리 수 불일치: {len(g_stories)}"
    assert graph["meta"]["story_bin_entries"] == 394, "Story.bin 엔트리 수 불일치"
    assert graph["meta"]["project_bin_verified"] is True, "Project.bin 검증 실패"
    g_ids = {s["story_id"] for s in g_stories}
    missing_ch = []
    for s in g_stories:
        assert s["name_hanja"] and s["name_pinyin"], f"스토리 이름 누락: {s['story_id']}"
        for j in s["jumps_to"]:
            assert j["story_id"] in g_ids, f"잘못된 점프 대상: {j}"
        for c in s["calls_to"]:
            assert c["story_id"] in g_ids, f"잘못된 호출 대상: {c}"
        for cb in s["choices"]:
            for o in cb["options"]:
                if not o["hanja"] or not o["pinyin"] or CJK_RE.search(o["hanja"]) or CJK_RE.search(o["pinyin"]):
                    missing_ch.append((s["story_id"], o))
    assert not missing_ch, f"선택지 번역 누락: {missing_ch[:5]}"
    print(f"[PASS] 2. graph.json 무결성 통과 (512스토리, 챕터 {len(graph['chapters'])}개, 선택지 번역 누락 0건)")

    # 3) endings_codex.json
    ec = json.loads((DATA_DIR / "endings_codex.json").read_text(encoding="utf-8"))
    endings = ec["endings"]
    cgs = ec["cgs"]
    assert len(endings) == 19, f"엔딩 수 불일치: {len(endings)}"
    assert [e["ex_id"] for e in endings] == list(range(25, 44)), "엔딩 EX[25..43] 범위 불일치"
    for e in endings:
        assert e["name_hanja"] and e["name_pinyin"] and e["card_path"], f"엔딩 누락: {e}"
        assert e["hint_hanja"] and e["hint_pinyin"], f"엔딩 힌트 누락: {e}"
    assert len(cgs) == 125, f"CG 수 불일치: {len(cgs)}"
    for c in cgs:
        assert 50 <= c["ex_id"] <= 273, f"CG EX 범위 초과: {c['ex_id']}"
        assert c["name_hanja"] and c["name_pinyin"] and c["full_path"] and c["thumb_path"], f"CG 누락: {c}"
    print("[PASS] 3. endings_codex.json 무결성 통과 (엔딩 19/19, CG 도감 125/125, 카드·이미지 100% 매핑)")

    # 4) glossary.json
    gl = json.loads((DATA_DIR / "glossary.json").read_text(encoding="utf-8"))
    speakers = gl["speakers"]
    terms = gl["terms"]
    assert len(speakers) == 404, f"화자 수 불일치: {len(speakers)}"
    assert len(terms) == 148, f"용어 수 불일치: {len(terms)}"
    for sp in speakers:
        assert sp["ko_hanja"] and sp["ko_pinyin"], f"화자 양 모드 누락: {sp}"
    for tm in terms:
        assert tm["ko_hanja"] and tm["ko_pinyin"], f"용어 양 모드 누락: {tm}"
    with_sp = sum(1 for sp in speakers if sp["sprite"])
    assert with_sp >= 80, f"스탠딩 매칭 화자 수 부족: {with_sp}"
    print(f"[PASS] 4. glossary.json 무결성 통과 (화자 404명 중 스탠딩 {with_sp}명 매칭, 용어 148개, 누락 0건)")

    # 5) audio.json
    au = json.loads((DATA_DIR / "audio.json").read_text(encoding="utf-8"))
    assert len(au["bgm"]) == 71, f"BGM 수 불일치: {len(au['bgm'])}"
    assert len(au["bgs"]) == 12, f"BGS 수 불일치: {len(au['bgs'])}"
    assert len(au["voice"]) == 11, f"Voice 수 불일치: {len(au['voice'])}"
    indexed_bgm = sum(1 for t in au["bgm"] if t["story_count"] > 0)
    assert indexed_bgm >= 70, f"BGM 역인덱스 부족: {indexed_bgm}"
    print(f"[PASS] 5. audio.json 무결성 통과 (BGM 71곡 중 {indexed_bgm}곡 역인덱스, BGS 12, Voice 11)")


def verify_http_server() -> None:
    srv = server.create_server(port=0, auto_fallback_port=False)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        # 1) 정적 웹 UI (오프라인 CDN 0건 검증 포함)
        for route, expected_ct in (("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "application/javascript")):
            st, hdrs, body = http_get(base + route)
            assert st == 200, f"{route} 상태 코드 오류: {st}"
            assert expected_ct in hdrs.get("content-type", ""), f"{route} Content-Type 오류: {hdrs}"
            txt = body.decode("utf-8")
            assert not CDN_URL_RE.search(txt), f"{route}에 외부 URL/CDN 참조 발견!"
        html = http_get(base + "/")[2].decode("utf-8")
        for marker in ("로얄 공주풍", "햇살 잡지사", "파스텔 민트", "원작 다크", "한자 독음", "중국어 발음", "스포일러 가림"):
            assert marker in html, f"index.html 필수 컨트롤 누락: {marker}"
        print(f"[PASS] 6. HTTP 정적 UI 서빙 통과 ({base}, 외부 CDN 0건)")

        # 2) /api/health
        st, _, body = http_get(base + "/api/health")
        assert st == 200
        health = json.loads(body.decode("utf-8"))
        assert health["ok"] is True
        assert health["counts"]["forum_stories"] == 150
        assert health["counts"]["graph_stories"] == 512
        assert health["counts"]["endings"] == 19
        assert health["counts"]["cgs"] == 125
        assert health["counts"]["speakers"] == 404
        assert health["counts"]["bgm"] == 71
        assert health["patch_images_count"] > 500
        assert health["map_entries"] == 5617
        print(
            f"[PASS] 7. /api/health 통과 (steam_connected={health['steam_connected']}, "
            f"packs={len(health['available_packs'])}, patch_imgs={health['patch_images_count']})"
        )

        # 3) /data/forum.json
        st, _, body = http_get(base + "/data/forum.json")
        assert st == 200
        f_http = json.loads(body.decode("utf-8"))
        assert len(f_http["stories"]) == 150
        print("[PASS] 8. /data/forum.json HTTP 서빙 통과")

        # 4) /api/asset 한패 한글 식자 엔딩 카드 이미지 우선 서빙
        q_end = urllib.parse.urlencode({"path": "Graphics/Other/结局/1-1.png"})
        st, hdrs, body = http_get(f"{base}/api/asset?{q_end}")
        assert st == 200, f"엔딩 카드 서빙 실패: {st}"
        assert body[:8] == b"\x89PNG\r\n\x1a\n", "PNG 시그니처 불일치"
        assert hdrs.get("x-asset-source") == "patch-korean", f"한패 우선 서빙 실패: {hdrs}"
        print(f"[PASS] 9. 한패 이미지 우선 서빙 통과 (结局/1-1.png, {len(body):,}B, source=patch-korean)")

        # 5) /api/asset 스팀 팩 원본 스탠딩 PNG + 실제 리본 캐시(?ribbon=1) 확인
        q_sp = urllib.parse.urlencode({"path": "Graphics/Other/立绘/1/子车正常.png"})
        st, hdrs, body = http_get(f"{base}/api/asset?{q_sp}")
        assert st == 200, f"스탠딩 서빙 실패: {st}"
        assert body[:8] == b"\x89PNG\r\n\x1a\n"
        assert hdrs.get("x-asset-source") == "steam-pack"
        if health["ribbon_cache_available"]:
            q_rb = urllib.parse.urlencode({"path": "Graphics/Other/立绘/1/子车正常.png", "ribbon": "1"})
            st_r, hdrs_r, body_r = http_get(f"{base}/api/asset?{q_rb}")
            assert st_r == 200 and body_r[:8] == b"\x89PNG\r\n\x1a\n"
            assert hdrs_r.get("x-asset-source") == "ribbon-cache", f"실제 리본 캐시 서빙 실패: {hdrs_r}"
            assert body_r != body, "리본판 바이트가 원본과 동일합니다!"
            print(
                f"[PASS] 10. 스팀 팩 스탠딩({len(body):,}B) + 실제 리본 캐시({len(body_r):,}B, "
                f"총 {health['ribbon_cache_count']}장) 스트리밍 통과"
            )
        else:
            print(f"[PASS] 10. 스팀 팩 스탠딩 스트리밍 통과 (子车正常.png, {len(body):,}B)")

        # 6) /api/asset 스팀 팩 BGM MP3 + HTTP Range 시크(206 Partial Content)
        q_bgm = urllib.parse.urlencode({"path": "Audio/BGM/幽灵的八音盒.mp3"})
        st, hdrs, body = http_get(f"{base}/api/asset?{q_bgm}", headers={"Range": "bytes=0-1023"})
        assert st == 206, f"Range 206 응답 실패: {st}"
        assert len(body) == 1024, f"Range 바이트 길이 불일치: {len(body)}"
        assert hdrs.get("content-type") == "audio/mpeg"
        assert hdrs.get("content-range", "").startswith("bytes 0-1023/")
        print(f"[PASS] 11. 스팀 팩 BGM Range(206) 시크 스트리밍 통과 ({hdrs.get('content-range')})")

        # 7) 경로 탐색 및 비허용 경로 차단 검증 (403/400)
        bad_cases = [
            ("?path=../../etc/passwd", {403, 400}),
            ("?path=Graphics/../../../Windows/win.ini", {403, 400}),
            ("?path=/etc/passwd", {403, 400}),
            ("?path=C:/Windows/win.ini", {403, 400}),
            ("?path=Data/Game.bin", {403}),
            ("?path=", {400}),
        ]
        for qs, allowed_codes in bad_cases:
            st, _, _ = http_get(f"{base}/api/asset{qs}")
            assert st in allowed_codes, f"보안 차단 실패 ({qs}): got {st}, expected {allowed_codes}"
        st_data_esc, _, _ = http_get(f"{base}/data/../server.py")
        assert st_data_esc in {403, 404}, f"/data/ 탈출 차단 실패: {st_data_esc}"
        print(f"[PASS] 12. 경로 탐색 및 비허용 경로 차단 통과 ({len(bad_cases) + 1}건 전부 403/400)")
    finally:
        srv.shutdown()
        srv.server_close()

    # 8) 격리된 임시 디렉터리로 ?ribbon=1 우선 서빙 동작 검증
    with tempfile.TemporaryDirectory(prefix="touqi_ribbon_test_") as tmp:
        rdir = Path(tmp)
        fake_png = b"\x89PNG\r\n\x1a\nFAKE_RIBBON_PNG_TEST"
        (rdir / "子车正常.png").write_bytes(fake_png)
        srv2 = server.create_server(port=0, ribbon_dir=rdir, auto_fallback_port=False)
        p2 = srv2.server_address[1]
        th2 = threading.Thread(target=srv2.serve_forever, daemon=True)
        th2.start()
        try:
            q_rib = urllib.parse.urlencode({"path": "Graphics/Other/立绘/1/子车正常.png", "ribbon": "1"})
            st, hdrs, body = http_get(f"http://127.0.0.1:{p2}/api/asset?{q_rib}")
            assert st == 200 and hdrs.get("x-asset-source") == "ribbon-cache" and body == fake_png
            q_ori = urllib.parse.urlencode({"path": "Graphics/Other/立绘/1/子车正常.png", "orig": "1"})
            st2, hdrs2, body2 = http_get(f"http://127.0.0.1:{p2}/api/asset?{q_ori}")
            assert st2 == 200 and hdrs2.get("x-asset-source") == "steam-pack" and body2 != fake_png
            print("[PASS] 13. ?ribbon=1 리본 캐시 우선 서빙 및 ?orig=1 원본 비교 전환 통과")
        finally:
            srv2.shutdown()
            srv2.server_close()


def main() -> int:
    # cp949 콘솔·파이프에서 간체자 경로를 찍다 죽지 않게 해요(시험 결과와 무관한 출력 오류 방지).
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    print("=== 두칠괴담 컴패니언 통합 검증 시작 ===")
    # 데이터 최신화 확인 (없으면 자동 빌드)
    if not (DATA_DIR / "forum.json").is_file():
        build_data.build_all(build_data.DEFAULT_TOUQI_DIR, DATA_DIR)
    verify_no_copied_game_media()
    verify_data_integrity()
    verify_http_server()
    print("=== 모든 검증 항목 13/13 통과! ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
