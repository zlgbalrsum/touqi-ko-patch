"""《두칠(頭七)》 QoL · 폰트 프리셋 · 모드 매니저 · GUI 전수 검증 테스트.

실제 원본 백업(`touqi/backups/original`)의 `Data/Game.bin`을 읽기 전용으로 메모리에 로드해
검증하며, 원본 파일·`touqi/`·스팀 실제 게임 폴더는 단 1바이트도 수정하지 않습니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import struct
import threading
import urllib.request
from pathlib import Path

from PIL import Image

MODS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODS_DIR))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
ORIG_DIR = TOUQI_DIR / "backups" / "original"

for p in (str(MODS_DIR), str(TOUQI_DIR / "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import apply_translations as at  # type: ignore
import build_font as bf  # type: ignore
import mod_gui
import mod_manager
from check_batches import load_speaker_glossary  # type: ignore
from orgdat import OrgDat  # type: ignore
from pack import GAME_BIN_PATH, extract_logical_file  # type: ignore
from qol.font_preset import BITMAP_FONT_FILES, build_font_preset
from qol.patch_qol import (
    CAUTION_SUFFIX,
    CAUTION_TARGETS,
    FLASH_RGB_SOFT_DEFAULT,
    FLASH_RGB_SOFT_PRINCESS,
    FLASH_RGB_ZERO,
    PUZZLE_SLOT_ID,
    QTE_BAR_IMAGE,
    REVERSED_QTE_CAUTION_SUFFIX,
    REVERSED_QTE_TARGET,
    _PUZZLE_CHECK_NEW,
    _PUZZLE_CHECK_OLD,
    _PUZZLE_INIT_NEW,
    _PUZZLE_INIT_OLD,
    apply_qol_to_orgdat,
)


def _extract_custom_ui_slots(doc: OrgDat) -> list[bytes]:
    cu = doc.system.get_custom_ui_slice()
    slots: list[bytes] = []
    pos = 0
    while pos < len(cu):
        (clen,) = struct.unpack_from("<I", cu, pos)
        slots.append(cu[pos + 4 : pos + 4 + clen])
        pos += 4 + clen
    assert pos == len(cu)
    return slots


def _snapshot_dlc_events(doc: OrgDat) -> list[tuple[int, int, list[str]]]:
    out: list[tuple[int, int, list[str]]] = []
    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode == 107 and any("dlc@@" in a for a in ev.args):
                out.append((st.story_id, ei, list(ev.args)))
    return out


def _snapshot_non_qte_choices(doc: OrgDat) -> dict[tuple[int, int], tuple[int, str, str]]:
    snap: dict[tuple[int, int], tuple[int, str, str]] = {}
    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode in (1010, 1011) and len(ev.args) > 5 and ev.args[5] == "":
                snap[(st.story_id, ei)] = (ev.opcode, ev.args[4], ev.args[5])
    return snap


def _load_translated_doc(orig_game_raw: bytes, maps: tuple) -> OrgDat:
    speaker_map, dlg_map, ch_map, dyn_map = maps
    doc = OrgDat.from_bytes(orig_game_raw, verify_crc=True)
    at.apply_maps_to_orgdat(
        doc,
        speaker_map,
        dlg_map,
        ch_map,
        dyn_map,
        story_title=at.HEADER_TITLE_KO,
        name_mode="hanja",
    )
    return doc


def test_qte_timeout(orig_game_raw: bytes, maps: tuple) -> None:
    doc = _load_translated_doc(orig_game_raw, maps)
    non_qte_before = _snapshot_non_qte_choices(doc)
    forum_autoplay_before = {
        k: v for k, v in non_qte_before.items() if v[0] == 1011 and v[1] in ("1", "4")
    }
    assert len(forum_autoplay_before) == 626, f"포럼 자동재생 기준 건수 불일치: {len(forum_autoplay_before)}"

    rev_st, rev_ei = REVERSED_QTE_TARGET
    rev_before = list(doc.get_story_by_id(rev_st).events[rev_ei].args)
    assert rev_before[4] == "1" and rev_before[5] == QTE_BAR_IMAGE

    # timeout_mult=1.0이면 0건 변경
    rep_noop = apply_qol_to_orgdat(doc, {"timeout_mult": 1.0})
    assert rep_noop["qte_changed"] == 0
    assert rep_noop["qte_excluded"] == 1

    # timeout_mult=2.0: 정확히 195건만 변경, 포럼 626건 불변, 반전 QTE 불변
    rep = apply_qol_to_orgdat(doc, {"timeout_mult": 2.0})
    assert rep["qte_changed"] == 195, f"QTE 변경 건수 불일치: {rep['qte_changed']} != 195"
    assert rep["qte_excluded"] == 1, f"반전 QTE 제외 건수 불일치: {rep['qte_excluded']} != 1"

    changed_qte_actual = 0
    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode in (1010, 1011) and len(ev.args) > 5 and ev.args[5] == QTE_BAR_IMAGE:
                if (st.story_id, ei) == REVERSED_QTE_TARGET:
                    assert ev.args[4] == "1", f"반전 QTE가 수정되었습니다: {ev.args}"
                else:
                    assert ev.args[4] == "2", f"QTE 연장 결과 불일치: st={st.story_id} ev={ei} arg4={ev.args[4]}"
                    changed_qte_actual += 1
    assert changed_qte_actual == 195

    non_qte_after = _snapshot_non_qte_choices(doc)
    assert non_qte_after == non_qte_before, "포럼 자동재생 등 비-QTE 이벤트가 변경되었습니다!"
    print("[PASS] 1/7 QTE timeout_mult=2.0: 정확히 195건 변경, 포럼 자동재생 626건 불변, 반전 QTE(st=510 ev=5906) 불변")


def test_calm_events(orig_game_raw: bytes, maps: tuple) -> None:
    # 1) soft + princess
    doc_p = _load_translated_doc(orig_game_raw, maps)
    rep_p = apply_qol_to_orgdat(doc_p, {"calm_events": "soft", "theme": "princess"})
    assert rep_p["shake_processed"] == 588, rep_p
    assert rep_p["flash_processed"] == 100, rep_p
    for st in doc_p.stories:
        for ev in st.events:
            if ev.opcode == 302:
                assert int(ev.args[0]) <= 1, f"soft 흔들기 강도 초과: {ev.args}"
                assert int(ev.args[3]) <= 60, f"soft 흔들기 프레임 초과: {ev.args}"
                exp_sum = f"{ev.args[0]},{ev.args[1]},循环" if ev.args[2] == "1" else f"{ev.args[0]},{ev.args[1]},@{ev.args[3]}"
                assert ev.args[4] == exp_sum, f"op=302 요약 불일치: {ev.args}"
            elif ev.opcode == 303:
                assert ev.args[0] == FLASH_RGB_SOFT_PRINCESS, ev.args
                assert int(ev.args[1]) <= 10, ev.args
                assert ev.args[2] == f"({ev.args[0]}),@{ev.args[1]}", ev.args

    # 2) soft + dark
    doc_d = _load_translated_doc(orig_game_raw, maps)
    rep_d = apply_qol_to_orgdat(doc_d, {"calm_events": "soft", "theme": "dark"})
    assert rep_d["shake_processed"] == 588 and rep_d["flash_processed"] == 100
    for st in doc_d.stories:
        for ev in st.events:
            if ev.opcode == 303:
                assert ev.args[0] == FLASH_RGB_SOFT_DEFAULT, ev.args

    # 3) zero
    doc_z = _load_translated_doc(orig_game_raw, maps)
    rep_z = apply_qol_to_orgdat(doc_z, {"calm_events": "zero", "theme": "princess"})
    assert rep_z["shake_processed"] == 588 and rep_z["flash_processed"] == 100
    for st in doc_z.stories:
        for ev in st.events:
            if ev.opcode == 302:
                assert ev.args[0] == "0" and ev.args[2] == "0" and ev.args[3] == "0", ev.args
                assert ev.args[4] == f"0,{ev.args[1]},@0", ev.args
            elif ev.opcode == 303:
                assert ev.args[0] == FLASH_RGB_ZERO and ev.args[1] == "1", ev.args
                assert ev.args[2] == f"({FLASH_RGB_ZERO}),@1", ev.args
    print("[PASS] 2/7 calm_events(soft/zero): op=302 588건, op=303 100건(princess/dark/zero) 정상 변환")


def test_caution_hints(orig_game_raw: bytes, maps: tuple) -> None:
    doc = _load_translated_doc(orig_game_raw, maps)
    rep1 = apply_qol_to_orgdat(doc, {"caution_hints": True})
    assert rep1["caution_events_checked"] == 10
    assert rep1["caution_events_tagged"] == 10
    assert rep1["caution_choices_tagged"] >= 10

    for sid, ei in CAUTION_TARGETS:
        ev = doc.get_story_by_id(sid).events[ei]
        if (sid, ei) == REVERSED_QTE_TARGET:
            assert ev.args[9].endswith(REVERSED_QTE_CAUTION_SUFFIX), ev.args
            assert ev.args[11] == "ORGTIMEOVER|结束项"
        elif ev.opcode == 101:
            for a in ev.args:
                assert a.endswith(CAUTION_SUFFIX), f"st={sid} ev={ei} 누락: {a!r}"
                assert a.count("[신중]") == 1
        elif ev.opcode == 1010:
            for ai in range(9, len(ev.args), 2):
                a = ev.args[ai]
                if a == "ORGTIMEOVER|结束项":
                    continue
                assert a.endswith(CAUTION_SUFFIX), f"st={sid} ev={ei} arg[{ai}] 누락: {a!r}"
                assert a.count("[신중]") == 1

    # 재호출 시 중복 추가 0건 검증
    rep2 = apply_qol_to_orgdat(doc, {"caution_hints": True})
    assert rep2["caution_events_tagged"] == 0 and rep2["caution_choices_tagged"] == 0, rep2
    print(f"[PASS] 3/7 caution_hints: 10개 대상 선택지({rep1['caution_choices_tagged']}개 분기) 표식 추가 및 중복 0건 확인")


def test_puzzle_moves(orig_game_raw: bytes, maps: tuple) -> None:
    doc = _load_translated_doc(orig_game_raw, maps)
    orig_cu = doc.system.get_custom_ui_slice()
    orig_slots = _extract_custom_ui_slots(doc)
    orig_s31 = orig_slots[PUZZLE_SLOT_ID]
    assert orig_s31.count(_PUZZLE_INIT_OLD) == 1
    assert orig_s31.count(_PUZZLE_CHECK_OLD) == 1

    rep = apply_qol_to_orgdat(doc, {"puzzle_moves": True})
    assert rep["puzzle_moves_replaced"] == 2
    assert rep["puzzle_slot31_delta"] == 0

    new_cu = doc.system.get_custom_ui_slice()
    assert len(new_cu) == len(orig_cu), "CustomUI 전체 길이 변경됨!"
    new_slots = _extract_custom_ui_slots(doc)
    new_s31 = new_slots[PUZZLE_SLOT_ID]
    assert len(new_s31) == len(orig_s31), "슬롯 31 길이 Δ != 0!"
    assert new_s31.count(_PUZZLE_INIT_OLD) == 0 and new_s31.count(_PUZZLE_INIT_NEW) == 1
    assert new_s31.count(_PUZZLE_CHECK_OLD) == 0 and new_s31.count(_PUZZLE_CHECK_NEW) == 1

    # 정확히 4바이트만 '5' -> '9'로 바뀌었는지 확인 (초기화 값·요약 2B + 체크 값·요약 2B)
    diffs = [(i, orig_s31[i], new_s31[i]) for i in range(len(orig_s31)) if orig_s31[i] != new_s31[i]]
    assert len(diffs) == 4 and all(a == ord("5") and b == ord("9") for _, a, b in diffs), diffs

    # 다른 슬롯들은 100% 불변
    for i, (a, b) in enumerate(zip(orig_slots, new_slots)):
        if i != PUZZLE_SLOT_ID:
            assert a == b, f"비대상 CustomUI 슬롯 {i} 변경됨!"

    # 이미 치환된 문서에 다시 실행 시 예외 발생 (2곳 정확 매치 안전 가드)
    raised = False
    try:
        apply_qol_to_orgdat(doc, {"puzzle_moves": True})
    except ValueError:
        raised = True
    assert raised, "시그니처 미매치 시 예외가 발생하지 않았습니다!"
    print(f"[PASS] 4/7 puzzle_moves: CustomUI 슬롯 31 정확 2곳 '5'->'9' (Δ=0, len={len(new_s31)}, 4B 변경 + 가드 통과)")


def test_combined_dlc_and_roundtrip(orig_game_raw: bytes, maps: tuple) -> None:
    doc = _load_translated_doc(orig_game_raw, maps)
    dlc_before = _snapshot_dlc_events(doc)
    assert len(dlc_before) == 36, f"op=107 dlc@@ 개수 예상(36) 불일치: {len(dlc_before)}"

    apply_qol_to_orgdat(
        doc,
        {
            "timeout_mult": 2.0,
            "calm_events": "soft",
            "caution_hints": True,
            "puzzle_moves": True,
            "theme": "princess",
        },
    )

    dlc_after = _snapshot_dlc_events(doc)
    assert dlc_after == dlc_before, "op=107 dlc@@ 이벤트가 변경되었습니다!"

    rebuilt = doc.to_bytes()
    reparsed = OrgDat.from_bytes(rebuilt, verify_crc=True)
    crc_at_4c = struct.unpack_from("<I", rebuilt, 0x4C)[0]
    assert crc_at_4c == doc.stored_crc32 == reparsed.stored_crc32
    assert len(reparsed.stories) == 512 and reparsed.total_events() == 462425
    assert _snapshot_dlc_events(reparsed) == dlc_before
    # 재직렬화 멱등성까지 확인
    assert reparsed.to_bytes() == rebuilt
    print(
        f"[PASS] 5/7 통합 왕복 & DLC 보호: op=107 dlc@@ {len(dlc_before)}건 100% 불변, "
        f"OrgDat.from_bytes 왕복 + CRC32=0x{reparsed.stored_crc32:08x} 일치"
    )


def test_font_presets() -> None:
    used_cps, _ = bf.load_chars_file(str(TOUQI_DIR / "build" / "used-chars.txt"))
    ksx_cps = bf.get_ksx1001_hangul()
    required_cps = set(used_cps) | set(ksx_cps)

    cache_root = MODS_DIR / "cache" / "fonts"
    for preset in ("gothic", "serif", "phone"):
        out_dir, meta = build_font_preset(
            preset,
            TOUQI_DIR,
            cache_root=cache_root,
            force_rebuild=True,
        )
        assert meta["verified"] is True and meta["cached"] is False
        for fn in BITMAP_FONT_FILES:
            assert (out_dir / fn).is_file(), f"생성 파일 누락: {fn}"

        # $26 검증: 너비 1014, 높이 26 배수, ASCII w==13, 누락 0자
        atlas_26 = bf.load_built_atlas(str(out_dir), 26)
        by_cp_26 = {r.codepoint: r for r in atlas_26.records}
        missing_26 = [cp for cp in required_cps if cp not in by_cp_26]
        assert len(missing_26) == 0, f"{preset} $26 누락 글리프: {len(missing_26)}"
        bad_ascii_26 = [r for r in atlas_26.records if r.codepoint <= 0x7F and r.w != 13]
        assert len(bad_ascii_26) == 0, f"{preset} $26 ASCII 폭 오류: {bad_ascii_26[:5]}"
        for pi in range(1, len(atlas_26.pages) + 1):
            png_path = out_dir / f"Fusion Pixel monospaced$26${pi}.png"
            with Image.open(png_path) as im:
                pw, ph = im.size
                assert pw == 1014, f"{preset} $26 page{pi} width={pw} != 1014"
                assert ph >= 26 and ph % 26 == 0, f"{preset} $26 page{pi} height={ph} not multiple of 26"

        # $18 검증: ASCII w==9, 누락 0자
        atlas_18 = bf.load_built_atlas(str(out_dir), 18)
        by_cp_18 = {r.codepoint: r for r in atlas_18.records}
        missing_18 = [cp for cp in required_cps if cp not in by_cp_18]
        assert len(missing_18) == 0, f"{preset} $18 누락 글리프: {len(missing_18)}"
        bad_ascii_18 = [r for r in atlas_18.records if r.codepoint <= 0x7F and r.w != 9]
        assert len(bad_ascii_18) == 0, f"{preset} $18 ASCII 폭 오류: {bad_ascii_18[:5]}"

        # 두 번째 호출 시 캐시 히트 검증
        out_dir2, meta2 = build_font_preset(preset, TOUQI_DIR, cache_root=cache_root, force_rebuild=False)
        assert out_dir2 == out_dir and meta2["cached"] is True

        print(
            f"[PASS] 6/7 font_preset('{preset}', {meta['ttf_name']}): "
            f"$26={len(atlas_26.records)}자(1014x{atlas_26.pages[0].shape[0]}), "
            f"$18={len(atlas_18.records)}자, ASCII 반각 100% 일치, 누락 0자, 캐시 히트 확인"
        )


def test_manager_dry_run_and_gui() -> None:
    st = mod_manager.get_status()
    assert st["touqi_backup_ok"] is True
    assert st["modules"]["ingame"] is True

    # Steam 게임 폴더를 전혀 건드리지 않는 V1 정적 베이킹 드라이런(ingame_menu=False)
    # skins/ribbon 사전 캐시가 이미 존재하므로 실제 계층 합성(한패 -> 스킨 -> 리본)까지 통합 검증!
    if st["game_found"]:
        res = mod_manager.apply_mods(
            theme="princess",
            ribbon_style="auto",
            replace_eyes=True,
            horror_calm="soft",
            calm_events="soft",
            timeout_mult=2.0,
            caution_hints=True,
            puzzle_moves=True,
            font_preset="serif",
            name_mode="hanja",
            text_outline="standard",
            ingame_menu=False,
            dry_run=True,
            log=lambda _m: None,
        )
        assert res["dry_run"] is True
        assert res["ingame_menu"] is False
        assert res["qol_report"]["qte_changed"] == 195
        assert res["qol_report"]["puzzle_moves_replaced"] == 2
        assert res["layer_counts"]["skins"] == 216
        assert res["layer_counts"]["ribbon"] == 718
        assert "data04.bin" in res["repack"]["written_files"]
        assert "data05.bin" in res["repack"]["written_files"]
        # 테마 별칭(sunshine->daylight, mint->pastel, dark->original) 정규화도 확인
        assert mod_manager.normalize_theme("sunshine") == "daylight"
        assert mod_manager.normalize_theme("mint") == "pastel"
        assert mod_manager.normalize_theme("dark") == "original"
        assert mod_manager.normalize_text_outline(True) == "standard"
        assert mod_manager.normalize_text_outline(False) == "off"
        assert mod_manager.normalize_text_outline("strong") == "strong"

    # 로컬 웹 GUI 서버 스모크 테스트 (임시 자유 포트)
    server, url = mod_gui.create_server(port=0)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        with urllib.request.urlopen(url + "favicon.ico", timeout=5) as resp:
            assert resp.status == 204
        with urllib.request.urlopen(url, timeout=5) as resp:
            assert resp.status == 200
            html_text = resp.read().decode("utf-8")
            assert "로얄 공주풍" in html_text
            assert "햇살 잡지사" in html_text
            assert "파스텔 민트" in html_text
            assert "원작 다크" in html_text
            assert "인게임 [모드 설정] 메뉴" in html_text
            assert "캐해 맞춤 26종" in html_text
            assert "파스텔 4종 (V1)" in html_text
            assert "귀염 꾸미기 5종" in html_text
            assert "귀염 5종 한 번에 켜기" in html_text
            assert "스탠딩 표정 스티커" in html_text
            assert "귀여운 낙서 스티커를 붙여줘요." in html_text
            assert "볼터치" not in html_text and "홍조" not in html_text
            assert "깜냥이" in html_text
            assert "공포음 무음" in html_text
        with urllib.request.urlopen(url + "api/status", timeout=5) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert "touqi_backup_ok" in data and "modules" in data
            assert data["modules"]["ingame"] is True
            assert data["modules"]["cute"] is True
            assert "ingame_menu" in data
    finally:
        server.shutdown()
        server.server_close()
        th.join(timeout=2)

    print("[PASS] 7/8 V1 정적 베이킹 드라이런 & mod_gui 로컬 HTTP 서버 스모크 테스트 통과")


def test_ingame_menu_dry_run() -> None:
    """인게임 [모드 설정] 메뉴 모드(기본 ingame_menu=True) 드라이런 검증.

    - 팩(data00~05.bin)에는 순수 한패 v1.1.2 + 폰트만 구워 이중 적용/원복 불가 방지
    - Game.bin QoL 미베이킹 + skins/ribbon 정적 미베이킹 확인
    - deploy_loose_assets + install_ingame_runtime(default_cfg, JS 구문, 동적 셰이더) 검증
    """
    st = mod_manager.get_status()
    assert st["modules"]["ingame"] is True
    assert st["modules"]["cute"] is True
    assert "touqi" in mod_manager.VALID_RIBBON_STYLES
    assert "pastel" in mod_manager.VALID_RIBBON_STYLES

    # CLI 별칭(--emotion-stickers / --cheek-blush) 하위 호환 파싱 확인
    import argparse
    p_cli = argparse.ArgumentParser()
    mod_manager._add_apply_options(p_cli)
    assert p_cli.parse_args(["--emotion-stickers"]).cheek_blush is True
    assert p_cli.parse_args(["--cheek-blush"]).cheek_blush is True
    assert p_cli.parse_args([]).cheek_blush is False

    # default_cfg qteMult 경계값 + 귀염 5종 매핑 검증
    cfg0 = mod_manager.build_ingame_default_cfg(
        theme="princess", ribbon_style="auto", replace_eyes=True,
        horror_calm="soft", timeout_mult=0.0, caution_hints=True,
        puzzle_moves=True, text_outline_mode="strong",
        cute_particles="sparkle", cheek_blush=True, mini_mascot="cat",
        speaker_symbol=True, cute_audio="mute_horror",
    )
    assert cfg0["qteMult"] == 0 and cfg0["ribbon"] is True and cfg0["textOutline"] == "strong"
    assert cfg0["cuteParticles"] == "sparkle" and cfg0["cheekBlush"] is True
    assert cfg0["miniMascot"] == "cat" and cfg0["speakerSymbol"] is True and cfg0["cuteAudio"] == "mute_horror"

    cfg3 = mod_manager.build_ingame_default_cfg(
        theme="original", ribbon_style="off", replace_eyes=False,
        horror_calm="zero", timeout_mult=5.0, caution_hints=False,
        puzzle_moves=False, text_outline_mode="off",
    )
    assert cfg3["qteMult"] == 3 and cfg3["ribbon"] is False and cfg3["textOutline"] == "off"
    assert cfg3["cuteParticles"] == "off" and cfg3["cheekBlush"] is False
    assert cfg3["miniMascot"] == "off" and cfg3["speakerSymbol"] is False and cfg3["cuteAudio"] == "off"

    if st["game_found"]:
        res = mod_manager.apply_mods(
            theme="princess",
            ribbon_style="auto",
            replace_eyes=True,
            horror_calm="soft",
            calm_events="soft",
            timeout_mult=2.0,
            caution_hints=True,
            puzzle_moves=True,
            font_preset="serif",
            name_mode="hanja",
            text_outline="standard",
            cute_particles="sparkle",
            cheek_blush=True,
            mini_mascot="fox",
            speaker_symbol=True,
            cute_audio="cute",
            ingame_menu=True,
            dry_run=True,
            log=lambda _m: None,
        )
        assert res["dry_run"] is True
        assert res["ingame_menu"] is True
        # 1) 이중 적용 방지: 팩에 스킨·리본·정적 QoL 미베이킹 검증
        assert res["layer_counts"]["skins"] == 0, res["layer_counts"]
        assert res["layer_counts"]["ribbon"] == 0, res["layer_counts"]
        assert res["skin_status"] == "ingame_loose"
        assert res["ribbon_status"] == "ingame_loose"
        assert res["qol_report"]["baked_into_game_bin"] is False
        assert res["qol_report"]["qte_changed"] == 0
        assert res["qol_report"]["shake_modified"] == 0
        assert res["qol_report"]["flash_modified"] == 0
        assert res["qol_report"]["caution_events_tagged"] == 0
        assert res["qol_report"]["puzzle_moves_replaced"] == 0
        assert "data00.bin" not in res["repack"]["written_files"], res["repack"]["written_files"]

        # 2) default_cfg 13개 키(기본 8종 + 귀염 5종) 매핑 확인
        assert res["default_cfg"] == {
            "theme": "princess",
            "ribbon": True,
            "replaceEyes": True,
            "horrorCalm": "soft",
            "qteMult": 2,
            "cautionHints": True,
            "puzzleMoves": True,
            "textOutline": "standard",
            "cuteParticles": "sparkle",
            "cheekBlush": True,
            "miniMascot": "fox",
            "speakerSymbol": True,
            "cuteAudio": "cute",
        }, res["default_cfg"]

        # 3) 느슨한 에셋(귀염 5종 포함) & 인게임 런타임 & touqi_mod_cfg 포맷 검증
        la = res["loose_assets"]
        assert la is not None and la["dry_run"] is True
        assert la["ribbon_count"] == 718, la
        assert la["blush_count"] == 718, la
        assert la["ribbon_blush_count"] == 718, la
        assert la["skin_count"] == 496, la
        assert la["eyes_count"] == 44, la
        assert la["cute_sprites_count"] >= 25, la
        assert la["symbols_count"] >= 25, la
        assert la["audio_count"] >= 6, la
        assert set(la["skin_themes"]) == {"eyeease", "night", "princess", "daylight", "pastel"}, la

        rt = res["ingame_runtime"]
        assert rt is not None and rt["dry_run"] is True
        assert rt["js_syntax_ok"] is True
        from ingame import settings

        assert rt["default_cfg"] == settings.normalize(res["default_cfg"])
        if rt.get("shader_verify") is not None:
            assert rt["shader_verify"]["ok"] is True, rt["shader_verify"]

        sc = res["save_cfg_sync"]
        assert sc is not None and sc["status"] == "dry_run" and sc["format_verified"] is True, sc

    print(
        "[PASS] 8/8 인게임 메뉴 + 귀염 5종(ingame_menu=True) 드라이런: "
        "팩 미베이킹 + default_cfg 13키 + 느슨한 에셋(표정 스티커/스프라이트/심볼/오디오) + touqi_mod_cfg/JS/셰이더 검증 통과"
    )


def main() -> int:
    orig_game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, ORIG_DIR)
    speaker_map, dlg_map, ch_map, dyn_map = mod_manager._load_ko_translations(TOUQI_DIR, "hanja")
    maps = (speaker_map, dlg_map, ch_map, dyn_map)

    test_qte_timeout(orig_game_raw, maps)
    test_calm_events(orig_game_raw, maps)
    test_caution_hints(orig_game_raw, maps)
    test_puzzle_moves(orig_game_raw, maps)
    test_combined_dlc_and_roundtrip(orig_game_raw, maps)
    test_font_presets()
    test_manager_dry_run_and_gui()
    test_ingame_menu_dry_run()
    print("\n=== ALL QoL / FONT / MANAGER / INGAME / GUI TESTS PASSED (8/8) ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
