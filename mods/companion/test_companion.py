#!/usr/bin/env python3
"""두칠 로컬 웹 컴패니언 데이터 무결성 + HTTP 서버 통합 검증 스위트."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import contextlib
import io
import re
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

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


def test_generated_files_stay_together() -> None:
    """가짜 자료를 만들다가 멈춰도 앞의 자료가 남고, 한 장이라도 손상됐으면 다시 만들어요."""
    with tempfile.TemporaryDirectory(prefix="touqi_index_") as tmp:
        root, data = Path(tmp), Path(tmp) / "data"
        stamp = "한패 기본판"

        def make(_src, stage, steam_dir=None):
            for filename, lists in server.DATA_LISTS.items():
                obj = {"meta": {"source_sha256": stamp}, **{k: [] for k in lists}}
                (stage / filename).write_text(json.dumps(obj), encoding="utf-8")

        def fail(_src, stage, steam_dir=None):
            (stage / "forum.json").write_text("{}", encoding="utf-8")
            raise OSError("모의 중단")

        with (patch.object(server.ko_patch, "companion_source_sha", side_effect=lambda _: stamp),
              patch.object(build_data, "build_all", side_effect=make) as builder,
              contextlib.redirect_stdout(io.StringIO())):
            assert server.ensure_companion_data(root, data)
            assert not server.ensure_companion_data(root, data)
            for bad in (b"", b"{}"):
                (data / "audio.json").write_bytes(bad)
                assert server.ensure_companion_data(root, data)
            old = {f: f.read_bytes() for f in data.iterdir()}
            stamp = "한패 다음판"
            builder.side_effect = fail
            try:
                server.ensure_companion_data(root, data)
                raise AssertionError("중단을 성공으로 처리했어요")
            except OSError:
                pass
            assert old == {f: f.read_bytes() for f in data.iterdir()}
            builder.side_effect = make
            replace = Path.replace

            def locked(src, dest):
                if dest == data / "graph.json":
                    raise PermissionError("두 번째 자료 교체 중단")
                return replace(src, dest)

            with patch.object(Path, "replace", locked):
                try:
                    server.ensure_companion_data(root, data)
                    raise AssertionError("교체 실패를 놓쳤어요")
                except PermissionError:
                    pass
            assert old == {f: f.read_bytes() for f in data.iterdir()}
            assert server.ensure_companion_data(root, data)


def test_no_browser_after_shutdown() -> None:
    app = Mock()
    app.server_address = ("127.0.0.1", 50000)
    app.resolver.get_health_info.return_value = {"steam_connected": False, "available_packs": [], "map_entries": 0, "patch_images_count": 0}
    app.serve_forever.side_effect = KeyboardInterrupt
    with (patch.object(sys, "argv", ["server.py", "--open"]), patch.object(server, "_touqi_dir_problem", return_value=None),
          patch.object(server, "_harden_stdio"), patch.object(server, "ensure_companion_data"),
          patch.object(server, "create_server", return_value=app), patch.object(server.threading, "Timer") as timer,
          patch.object(server.webbrowser, "open") as browser, contextlib.redirect_stdout(io.StringIO())):
        assert server.main() == 0
        timer.return_value.start.assert_called_once()
        timer.return_value.cancel.assert_called_once()
        app.server_close.assert_called_once()
        browser.assert_not_called()


def verify_release_speakers(archive: Path) -> None:
    """--release-zip 묶음.zip 으로 게임 실행 없이 실제 배포 자료의 인물 목록만 확인해요."""
    with zipfile.ZipFile(archive) as bundle, tempfile.TemporaryDirectory() as tmp:
        # ZIP 안의 코드를 실행하지 않고 지금 검사하는 도구·화면과 같은지 먼저 살펴요.
        for name in ("ko_patch.py", "companion/build_data.py", "companion/web/app.js"):
            current = (COMPANION_DIR.parent / name).read_bytes()
            assert bundle.read("mods/" + name).splitlines() == current.splitlines(), f"배포 코드가 달라요: {name}"
        root = Path(tmp)
        (root / "patch-data").mkdir()
        for name in ("glossary.json", "companion-notes.json"):
            (root / "patch-data" / name).write_bytes(bundle.read("patch-data/" + name))
        notes = build_data.ko_patch.load_companion_notes(root)
        speakers = build_data.companion_speakers(root, notes)
        assert len(speakers) == 404 and set(speakers) == set(notes["speakers"]) | {r"\t[1]"}
        assert not {"Sphenoid", "hitomi", "sister"}.difference(speakers)
        assert sum(bool(row["note"]) for row in notes["speakers"].values()) == 323
        assert len(notes["terms"]) == 148
        print("[PASS] 배포판 인물 404명, 설명 323개, 용어 148개")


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
    rows = {row["zh"]: row for row in speakers}
    player = rows[r"\t[1]"]
    assert player["ko_hanja"] == player["ko_pinyin"] == "주인공" and player["sprite"]
    for zh in ("Sphenoid", "hitomi", "sister"):
        assert rows[zh]["ko_hanja"] == rows[zh]["ko_pinyin"] == zh
        assert rows[zh]["note_hanja"] and rows[zh]["note_pinyin"]
    assert len(terms) == 148, f"용어 수 불일치: {len(terms)}"
    for sp in speakers:
        assert sp["ko_hanja"] and sp["ko_pinyin"], f"화자 양 모드 누락: {sp}"
    for tm in terms:
        assert tm["ko_hanja"] and tm["ko_pinyin"], f"용어 양 모드 누락: {tm}"
    for row in speakers + terms:
        assert "note" not in row and "count" not in row, f"번역 메모가 그대로 실렸어요: {row}"
        assert row["note_hanja"].count("{") == row["note_pinyin"].count("{") == 0, f"설명에 이름 자리가 남았어요: {row}"
    assert all(tm["note_hanja"] and tm["note_pinyin"] for tm in terms), "용어 풀이가 비었어요"
    noted = sum(bool(sp["note_hanja"]) for sp in speakers)
    assert noted == gl["meta"]["note_count"] >= 300, f"인물 설명 수가 달라요: {noted}"
    di = next(sp for sp in speakers if sp["zh"] == "狄姐")
    assert "적홍하" in di["note_hanja"] and "디훙샤" in di["note_pinyin"], f"설명 속 이름이 고른 표기를 안 따라요: {di}"
    # 처음에는 꺼져 있고, 화면은 noteOf 하나로만 설명을 꺼내요
    app = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    lost = app.split("async function loadHealth()", 1)[1].split("} catch (err) {", 1)[1].split("\n}\n", 1)[0]
    assert "state.notesOn = false" in lost and "localStorage" not in lost, "서버와 못 이어지면 끌 스위치가 없으니 설명도 숨기고, 고른 값은 남겨야 해요"
    assert 'readChoice(STORAGE_KEYS.notes) === "1"' in app and app.count("note_hanja") == 1, "설명이 처음부터 보일 수 있어요"
    assert app.count("localStorage.") == 2, "브라우저 저장소는 읽기와 쓰기 실패를 견디는 공용 함수로만 다뤄요"
    assert "state.revealedSpoilers.clear()" in app, "가림을 다시 켜면 개별로 본 카드도 가려야 해요"
    with_sp = sum(1 for sp in speakers if sp["sprite"])
    assert with_sp >= 80, f"스탠딩 매칭 화자 수 부족: {with_sp}"
    print(f"[PASS] 4. glossary.json 무결성 통과 (화자 404명 중 스탠딩 {with_sp}명 매칭, 용어 148개, 설명 있는 인물 {noted}명, 누락 0건)")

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
        for marker in ("두칠 컴패니언", "보기 설정", "뒤쪽 이야기 가리기", "글 목록", "스포일러가 있어서 꺼 뒀어요"):
            assert marker in html, f"index.html 필수 컨트롤 누락: {marker}"
        styles = http_get(base + "/paper.css")[2].decode("utf-8")
        assert styles.count("--sk-") == 8 and styles.count(":polygon(") == 6
        assert "var(--strip" not in styles and "--leaves:polygon" in styles and "--rag:polygon" in styles
        with patch.object(server, "MODS_ROOT", WEB_DIR):
            assert b"--sk-ground:var(--strip)" in server.paper_style()
        for url, file in server.PAPER_ART.items():
            st, hdrs, raw = http_get(base + url)
            assert st == 200 and hdrs.get("content-type") == server.PAPER_TYPES[file.suffix]
            assert raw == file.read_bytes()
        for path in ("strips.svg", "extra.svg", "ink-4.webp", "mark.svg/../mark.svg", "%2e%2e/ko_patch.py"):
            assert http_get(f"{base}/files/assets/{path}")[0] == 404
        for tab in ("forum", "graph", "codex", "glossary", "audio"):
            assert f'aria-controls="tab-{tab}"' in html and f'id="tab-{tab}"' in html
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

        # 5) /api/asset 스팀 팩 원본 스탠딩 PNG 확인
        q_sp = urllib.parse.urlencode({"path": "Graphics/Other/立绘/1/子车正常.png"})
        st, hdrs, body = http_get(f"{base}/api/asset?{q_sp}")
        assert st == 200, f"스탠딩 서빙 실패: {st}"
        assert body[:8] == b"\x89PNG\r\n\x1a\n"
        assert hdrs.get("x-asset-source") == "steam-pack"
        print(f"[PASS] 10. 스팀 팩 스탠딩 스트리밍 통과 ({len(body):,}B)")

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


def main() -> int:
    # cp949 콘솔·파이프에서 간체자 경로를 찍다 죽지 않게 해요(시험 결과와 무관한 출력 오류 방지).
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    if not __debug__:
        raise SystemExit("검사문이 동작하도록 -O 없이 실행해 주세요.")
    if sys.argv[1:2] == ["--release-zip"]:
        if len(sys.argv) != 3 or not Path(sys.argv[2]).is_file():
            raise SystemExit("--release-zip 뒤에 검사할 배포 ZIP 파일을 지정해 주세요.")
        verify_release_speakers(Path(sys.argv[2]))
        return 0
    print("=== 두칠 컴패니언 통합 검증 시작 ===")
    test_generated_files_stay_together()
    test_no_browser_after_shutdown()
    # 데이터 최신화 확인 (없으면 자동 빌드)
    server.ensure_companion_data(build_data.DEFAULT_TOUQI_DIR)
    glossary = DATA_DIR / "glossary.json"
    fresh = glossary.read_text(encoding="utf-8")
    old = json.loads(fresh)
    old["meta"].pop("source_sha256")
    glossary.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    assert server.ensure_companion_data(build_data.DEFAULT_TOUQI_DIR), "옛 한패로 만든 자료를 새로 만들지 않아요"
    assert not server.ensure_companion_data(build_data.DEFAULT_TOUQI_DIR), "이미 새 자료인데 또 만들어요"
    verify_no_copied_game_media()
    verify_data_integrity()
    verify_http_server()
    print("=== 컴패니언 통합 시험을 통과했어요. ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
