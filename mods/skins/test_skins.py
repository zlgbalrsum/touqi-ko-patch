"""《두칠(頭七)》 멀티 스킨 3종 & 셰이더 패처 자동 검증 테스트 스위트.

중요: 실제 Steam 게임 폴더(`C:/Program Files (x86)/Steam/steamapps/common/頭七`)는
읽기 전용으로만 참조하며, 셰이더 적용/원복 왕복 테스트는 임시 디렉터리에서만 수행합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import io
import json
import shutil
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODS_ROOT = Path(__file__).resolve().parent.parent
if str(MODS_ROOT) not in sys.path:
    sys.path.insert(0, str(MODS_ROOT))

from skins import calm_skins
from skins.build_skins import (
    CUTE_THEMES,
    THEMES,
    DM_FRAME_PATH,
    PAGE_ARROW_PATHS,
    SAVE_SLOT_PATH,
    _load_index_and_map_multi,
    _read_entry_bytes_multi,
    _red_mask,
    _resolve_pack_search_dirs,
    _stretch_dm_bubble_engine_sim,
    _wcag_contrast,
    _wcag_luminance,
    build_skin_overrides,
    AVATAR_FRAME_PATHS,
    eye_colors,
    extract_all_ornaments,
)
from skins.patch_shaders import (
    BITMAP_ORIGINAL_SHA256,
    BITMAP_V112_SHA256,
    HORROR_CALM_LEVELS,
    MANAGED_SHADERS,
    apply_shaders,
    restore_shaders,
    sha256_file,
    verify_all_shader_variants,
)

sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
STEAM_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")
CACHE_DIR = MODS_ROOT / "skins" / "cache"


def _load_pack_index():
    tools_dir = str((TOUQI_DIR / "tools").resolve())
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import pack  # type: ignore

    search_dirs = _resolve_pack_search_dirs(TOUQI_DIR, STEAM_DIR, MODS_ROOT)
    fm, _, me = _load_index_and_map_multi(pack, search_dirs)
    return pack, search_dirs, {e.url: e for e in fm}, {m.path: m for m in me}


def test_cutouts() -> None:
    orn = extract_all_ornaments(MODS_ROOT, force=False)
    assert set(orn) == {"corner", "floral"}, f"장식은 코너와 장미 둘뿐이에요(리본은 12-23 에 뺐어요): {sorted(orn)}"
    for key, p in orn.items():
        fname = p.name
        assert p.is_file(), f"누끼 파일 없음: {p}"
        arr = np.array(Image.open(p).convert("RGBA"), dtype=np.int16)
        r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
        # 투명 배경이 정상 분리되었는지 확인
        assert (a < 10).mean() > 0.15, f"{fname}: 투명 배경 비율 부족"
        # 불투명 영역에 순수 네온 #00FF00 잔여 픽셀 0개 확인
        neon_left = ((g - np.maximum(r, b)) > 110) & (g > 170) & (a > 128)
        assert int(neon_left.sum()) == 0, f"{fname}: 네온 그린 잔여 픽셀 {int(neon_left.sum())}개 발견!"
        leaf_px = (a > 200) & (g > r + 5) & (g > b + 15) & (r > 65) & ((g - np.maximum(r, b)) < 70)
        assert int(leaf_px.sum()) > 1500, f"{fname}: 장미 잎사귀 픽셀 부족 ({int(leaf_px.sum())})"
    # 장미 그림에는 장미 한 덩어리만 있어요. 하트 · 꽃잎 · 떨어진 조각이 다시 들어오면 여기서 걸려요
    alpha = np.array(Image.open(orn["floral"]).convert("RGBA"))[:, :, 3]
    n, _, st, _ = cv2.connectedComponentsWithStats((alpha > 60).astype(np.uint8), connectivity=8)
    assert n == 2, f"장미 말고 다른 조각이 {n - 2}개 있어요: {sorted(int(v) for v in st[1:, 4])}"
    print("[PASS] 누끼 2종(ornament_corner/floral) 크로마키 무잔여 & 장미 잎사귀 보존 & 리본·하트·꽃잎 없음")


def _symmetry_gap(img: np.ndarray, x0: int, x1: int, y0: int, y1: int) -> float:
    """창 위 테두리가 가로로 고른지 봐요. 가운데에 무언가 얹히면 열마다 색이 달라져요."""
    band = img[y0:y1, x0:x1, :3].astype(np.float32)
    return float(np.abs(band - np.median(band, axis=1, keepdims=True)).max(axis=(0, 2)).mean())


def _end_gap(img: np.ndarray, box: tuple[int, int, int, int]) -> float:
    """마우스를 올린 선택지의 양 끝(예전 리본 자리)이 카드 안쪽과 같은 색인지 봐요. 작은 진주 자리는 빼요."""
    x0, y0, x1, y1 = box
    cy = (y0 + y1) // 2
    band = img[cy - 3:cy + 4, :, :3].astype(np.float32)
    plain = np.median(band[:, x0 + 40:x1 - 40], axis=1, keepdims=True)  # 카드 안쪽은 줄마다 색이 하나예요
    return max(float(np.abs(band[:, a:b] - plain).max(axis=2).mean()) for a, b in ((x0 + 14, x0 + 19), (x1 - 18, x1 - 13)))


def test_no_ribbon_on_dialogs() -> None:
    """대화 창 · 생방송 창 위 가운데와 고른 선택지 양 끝에 리본이 없어요(2026-12-23 사용자 결정)."""
    # (그림, 예전 리본 자리: x0, x1, y0, y1) — 창 안쪽 판의 가로줄만 봐요
    spots = {
        "Graphics/Half/对话框0.png": (440, 520, 40, 60),
        "Graphics/Half/对话框1.png": (440, 520, 40, 60),
        "Graphics/Half/对话框3.png": (440, 520, 400, 420),
        "Graphics/UI/对话框.png": (440, 520, 6, 26),
        **{f"Graphics/Half/直播对话框{i}.png": (460, 500, 6, 36) for i in range(3)},
    }
    # 마우스를 올린 선택지: 카드 자리(x0, y0, x1, y1). None 이면 그림 테두리에서 4 · 3px 안쪽이에요
    choices = {
        "Graphics/Button/选项框B.png": (10, 4, 444, 57),
        "Graphics/Button/短选项框B.png": (7, 3, 223, 56),
        "Graphics/Button/选项框2B.png": None,
        "Graphics/Button/直播选择框B.png": None,
    }
    for theme in CUTE_THEMES:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)
        for lp, (x0, x1, y0, y1) in spots.items():
            gap = _symmetry_gap(np.array(Image.open(ov[lp]).convert("RGBA")), x0, x1, y0, y1)
            assert gap < 14.0, f"{theme} {lp}: 창 위 가운데에 장식이 얹혀 있어요(고르지 않은 정도 {gap:.1f})"
        for lp, box in choices.items():
            img = np.array(Image.open(ov[lp]).convert("RGBA"))
            gap = _end_gap(img, box or (4, 3, img.shape[1] - 4, img.shape[0] - 3))
            assert gap < 14.0, f"{theme} {lp}: 선택지 끝에 장식이 얹혀 있어요(다른 정도 {gap:.1f})"
    print(f"[PASS] 창 {len(spots)}종 위 가운데 · 고른 선택지 {len(choices)}종 양 끝에 리본 없음(스킨 3종)")


def test_avatar_discs() -> None:
    """머리 그림의 귀 · 눈 · 코 · 입은 검은 선이라, 뒤의 원판이 어두우면 안 보여요. 모든 판이 강조 색이어야 해요."""
    for theme in THEMES:
        folder = CACHE_DIR / theme
        overrides = json.loads((folder / "cache_manifest.json").read_text(encoding="utf-8"))["overrides"]
        accent = eye_colors(theme)["accent"].astype(int)
        for lp in ("Graphics/Half/我的头像遮挡.png", *AVATAR_FRAME_PATHS):
            px = np.array(Image.open(folder / overrides[lp]).convert("RGBA")).astype(int)
            mid = px[63:103:10, 43:123:10].reshape(-1, 4)
            assert np.abs(mid[:, :3] - accent).max() <= 1 and (mid[:, 3] == 255).all(), f"{theme}: 머리 그림 원판이 강조 색이 아니에요: {lp}"
    print("[PASS] 머리 그림 원판: 모든 판이 강조 색(검은 선이 보여요)")


def test_skins_all_themes() -> None:
    pack, search_dirs, by_url, me_by_path = _load_pack_index()
    ko_img_dir = TOUQI_DIR / "images" / "all"
    ko_manifest: dict[str, str] = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))

    # original 테마는 빈 dict 반환
    assert build_skin_overrides("original", TOUQI_DIR, STEAM_DIR, CACHE_DIR) == {}

    eye_groups = ("对话框眼睛", "背景眼", "直播眼", "番外眼")
    required_ko_paths = [
        "Graphics/Background/论坛主页.jpg",
        "Graphics/Other/菜单.png",
        "Graphics/UI/档案.png",
        "Graphics/UI/设置.png",
        "Graphics/UI/回顾.png",
        "Graphics/UI/取名.png",
        "Graphics/UI/商城.png",
        "Graphics/Button/菜单存档A.png",
        "Graphics/Other/帖子/0/1/1-1.png",
    ]

    for theme in CUTE_THEMES:
        t0 = time.perf_counter()
        overrides = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)
        elapsed = time.perf_counter() - t0
        assert len(overrides) >= 160, f"{theme}: 오버라이드 수가 너무 적습니다 ({len(overrides)})"

        # 캐시 재사용 확인 (두 번째 호출이 매우 빨라야 함)
        t1 = time.perf_counter()
        overrides2 = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)
        elapsed2 = time.perf_counter() - t1
        assert overrides == overrides2, f"{theme}: 캐시 재호출 결과 불일치"
        assert elapsed2 < 0.5, f"{theme}: 캐시 재사용이 너무 느립니다 ({elapsed2:.2f}s)"

        # 필수 한글 경로 포함 확인
        for kp in required_ko_paths:
            assert kp in overrides, f"{theme}: 필수 한글 UI 경로 누락: {kp}"

        # 눈알 4그룹이 모두 들어 있는지 확인
        for eg in eye_groups:
            matched = [lp for lp in overrides if f"Graphics/Oafs/{eg}" in lp]
            assert len(matched) >= 4, f"{theme}: 공포 눈알 그룹 누락: {eg} ({matched})"

        # 공유 해시 무충돌 & 모든 출력 PNG/JPG 원본 크기·포맷 100% 일치 확인
        hash_to_file_sha: dict[str, str] = {}
        size_checked = 0
        for lp, out_path in overrides.items():
            assert out_path.is_file(), f"{theme}: 출력 파일 누락: {out_path}"
            assert lp in me_by_path, f"{theme}: Map.bin에 없는 경로: {lp}"

            h_str = me_by_path[lp].hash_str
            fsha = sha256_file(out_path)
            if h_str in hash_to_file_sha:
                assert hash_to_file_sha[h_str] == fsha, f"{theme}: 공유 해시 충돌 감지: {lp} ({h_str})"
            else:
                hash_to_file_sha[h_str] = fsha

            # 원본(한패 우선) 크기·포맷과 비교
            if lp in ko_manifest and (ko_img_dir / ko_manifest[lp]).is_file():
                orig_im = Image.open(ko_img_dir / ko_manifest[lp])
            else:
                raw = _read_entry_bytes_multi(pack, by_url[pack.shareres_url(h_str)], search_dirs)
                orig_im = Image.open(io.BytesIO(raw))
            out_im = Image.open(out_path)

            assert out_im.size == orig_im.size, (
                f"{theme}: 크기 불일치 {lp}: out={out_im.size} != orig={orig_im.size}"
            )
            expected_fmt = "JPEG" if Path(lp).suffix.lower() in (".jpg", ".jpeg") else "PNG"
            assert out_im.format == expected_fmt, (
                f"{theme}: 포맷 불일치 {lp}: out={out_im.format} != expected={expected_fmt}"
            )
            size_checked += 1

        # 눈알은 원작 모양(투명도) 그대로이고 색만 스킨 색인지 확인
        col = eye_colors(theme)
        for lp in ("Graphics/Oafs/对话框眼睛/3.png", "Graphics/Oafs/番外眼/1.png", "Graphics/Oafs/背景眼/图鉴眼1.png"):
            raw = _read_entry_bytes_multi(pack, by_url[pack.shareres_url(me_by_path[lp].hash_str)], search_dirs)
            src = np.array(Image.open(io.BytesIO(raw)).convert("RGBA"))
            got = np.array(Image.open(overrides[lp]).convert("RGBA"))
            assert (src[:, :, 3] == got[:, :, 3]).all(), f"{theme}: 눈알 모양이 달라졌어요: {lp}"
            gap = np.abs(got[got[:, :, 3] > 0][:, :3].astype(int) - col["accent"].astype(int)).max()
            assert gap <= 1, f"{theme}: 눈알이 강조 색이 아니에요: {lp} ({gap})"

        # 주력 대화창이 시뻘건 색(meanRGB=(118,5,0))을 완전히 벗어났는지 확인
        dlg_arr = np.array(Image.open(overrides["Graphics/Half/对话框1.png"]).convert("RGBA"))
        dlg_vis = dlg_arr[dlg_arr[:, :, 3] > 40][:, :3]
        blood_dlg = (dlg_vis[:, 0] > 90) & (dlg_vis[:, 1] < 15) & (dlg_vis[:, 2] < 15)
        assert blood_dlg.mean() < 0.005, f"{theme}: 대화창에 시뻘건 색 잔존!"

        print(
            f"[PASS] 테마 '{theme}': {size_checked}개 파일 크기·포맷 100% 일치, "
            f"공유 해시 충돌 0건, 눈알은 모양 그대로 스킨 색 (캐시 {elapsed2*1000:.1f}ms)"
        )

    # replace_eyes=False 시 Oafs 눈알 제외 확인 (임시 캐시 사용)
    with tempfile.TemporaryDirectory() as tmp:
        no_eyes = build_skin_overrides("princess", TOUQI_DIR, STEAM_DIR, Path(tmp), replace_eyes=False, force=True)
        oafs_left = [lp for lp in no_eyes if lp.startswith("Graphics/Oafs/") and not lp.endswith(("/对话头像框.png", "/我的头像遮挡.png"))]
        assert not oafs_left, f"replace_eyes=False인데 Oafs 항목이 포함됨: {oafs_left}"
    print("[PASS] replace_eyes=False 옵션 분기 정상 동작 확인")


def test_shaders_compile_and_roundtrip() -> None:
    # 1) 실제 Steam shaderc_shared.dll로 모든 조합 GLSL 330 컴파일 검증 (읽기 전용!)
    v = verify_all_shader_variants(STEAM_DIR)
    assert v["ok"], f"셰이더 GLSL 330 컴파일 오류 발생: {v['errors']}"
    assert v["failed"] == 0 and v["passed"] == v["total"] and v["total"] >= 30
    print(f"[PASS] shaderc_shared.dll GLSL 330 컴파일 검증: {v['passed']}/{v['total']} 통과 (오류 0건)")

    # 2) 임시 복사본에서 apply_shaders / restore_shaders 전체 왕복 검증 (실제 Steam 폴더 무변경!)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        fake_steam = tmp_root / "fake_steam"
        fake_backup = tmp_root / "fake_backup"
        shutil.copytree(STEAM_DIR / "Asset" / "shader", fake_steam / "Asset" / "shader")

        # 원본 non-bitmap 셰이더 SHA-256 기록
        orig_hashes = {
            rel: sha256_file(fake_steam / "Asset" / "shader" / rel)
            for rel in MANAGED_SHADERS
            if rel != "bitmap.cmgl"
        }

        # 모든 테마 × 공포 완화 적용 테스트
        for theme in ("princess", "daylight", "pastel"):
            for calm in HORROR_CALM_LEVELS:
                res = apply_shaders(fake_steam, fake_backup, theme=theme, horror_calm=calm, text_outline="strong")
                assert res["theme"] == theme and res["horror_calm"] == calm
                assert (fake_backup / "original" / "shader" / "manifest.json").is_file()
                assert res["shaders"]["normal.cmgl"]["modified"] is True
                assert res["shaders"]["bitmap.cmgl"]["modified"] is True
                if calm != "off":
                    assert res["shaders"]["effect/glitch.cmgl"]["modified"] is True
                    assert res["shaders"]["effect/gray.cmgl"]["modified"] is True

        # 2a) 순정 원본 완전 원복 검증
        r_orig = restore_shaders(fake_steam, fake_backup, keep_v112_bitmap=False)
        assert r_orig["restored_count"] == len(MANAGED_SHADERS)
        assert sha256_file(fake_steam / "Asset" / "shader" / "bitmap.cmgl") == BITMAP_ORIGINAL_SHA256
        for rel, osha in orig_hashes.items():
            assert sha256_file(fake_steam / "Asset" / "shader" / rel) == osha, f"원복 SHA 불일치: {rel}"

        # 2b) 한패 v1.1.2 외곽선 유지 원복 검증
        r_v112 = restore_shaders(fake_steam, fake_backup, keep_v112_bitmap=True)
        assert r_v112["shaders"]["bitmap.cmgl"]["mode"] == "v1.1.2"
        assert sha256_file(fake_steam / "Asset" / "shader" / "bitmap.cmgl") == BITMAP_V112_SHA256
        for rel, osha in orig_hashes.items():
            assert sha256_file(fake_steam / "Asset" / "shader" / rel) == osha

    print("[PASS] 셰이더 백업·적용·원복(순정 & v1.1.2 유지) 임시 폴더 왕복 검증 통과")


def test_cache_follows_ko_patch_images() -> None:
    """한패 식자 그림이 바뀌면 스킨 캐시를 다시 만들어야 해요(묵은 그림이 새 번역을 덮지 않게)."""
    import build_skins as bs

    with tempfile.TemporaryDirectory() as td:
        ko = Path(td) / "images" / "all"
        ko.mkdir(parents=True)
        (ko / "a.png").write_bytes(b"one")
        (ko / "manifest.json").write_text(json.dumps({"Graphics/A.png": "a.png"}), encoding="utf-8")
        fp1 = bs._ko_source_fingerprint(ko)
        assert fp1 == bs._ko_source_fingerprint(ko), "같은 내용이면 지문이 같아야 해요"
        (ko / "a.png").write_bytes(b"three")
        fp2 = bs._ko_source_fingerprint(ko)
        assert fp1 != fp2, "그림이 바뀌었는데 지문이 그대로예요"
        (ko / "manifest.json").write_text(json.dumps({"Graphics/A.png": "a.png", "Graphics/B.png": "b.png"}), encoding="utf-8")
        assert bs._ko_source_fingerprint(ko) != fp2, "목록이 바뀌었는데 지문이 그대로예요"
        assert bs._ko_source_fingerprint(Path(td) / "없는폴더") == "none"

    for theme in CUTE_THEMES:
        meta = json.loads((CACHE_DIR / theme / "cache_manifest.json").read_text(encoding="utf-8"))
        assert meta.get("src_fp") == bs._ko_source_fingerprint(bs._resolve_ko_img_dir(TOUQI_DIR)), f"{theme}: 캐시 지문이 지금 한패 그림과 달라요"
    print("[PASS] 한패 식자 그림 지문: 그림·목록 변경 감지, 캐시 3종이 지금 그림과 일치")


def test_contrast_and_dm_stretch() -> None:
    """실기 QA 결함 1·2·3 회귀 방지 검증:
    1) `贴心提示.png` + `我知道了.png` 밝은 종이 배경 & 본문/강조 명암비 ≥ 7.0:1
    2) `气泡.png` 3배 세로 스트레치 및 상단 슬라이스 스트레치 전 구간 흰/연회색 글자 명암비 ≥ 7.0:1
    3) Steam `data00.bin`이 수정/손상돼 있어도 `touqi-mods/backups/original/` 최우선 폴백으로 정상 빌드
    """
    ko_img_dir = TOUQI_DIR / "images" / "all"
    orig_tip = np.array(Image.open(ko_img_dir / "half-friendly-tip.png").convert("RGBA"))
    orig_got = np.array(Image.open(ko_img_dir / "half-got-it.png").convert("RGBA"))

    # 원본 贴心提示 마스크: 종이 바탕(RGB 44,48,59) vs 한국어 본문 회색(RGB 128,128,128)
    page_mask = (
        (orig_tip[:, :, 3] == 255)
        & (np.abs(orig_tip[:, :, 0].astype(int) - 44) <= 4)
        & (np.abs(orig_tip[:, :, 1].astype(int) - 48) <= 4)
        & (np.abs(orig_tip[:, :, 2].astype(int) - 59) <= 4)
    )
    text_mask = (
        (orig_tip[:, :, 3] == 255)
        & (orig_tip[:, :, 0] == 128)
        & (orig_tip[:, :, 1] == 128)
        & (orig_tip[:, :, 2] == 128)
    )
    got_black_mask = (orig_got[:, :, 3] > 200) & (orig_got[:, :, 0] < 30)
    got_red_mask = (orig_got[:, :, 3] > 200) & (orig_got[:, :, 0] > 150)

    for theme in CUTE_THEMES:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)

        # 1) 조작 안내 노트(贴心提示 + 我知道了) 명암비 ≥ 7.0:1 확인
        tip_arr = np.array(Image.open(ov["Graphics/Half/贴心提示.png"]).convert("RGBA"))
        got_arr = np.array(Image.open(ov["Graphics/Half/我知道了.png"]).convert("RGBA"))

        paper_rgb = tuple(float(v) for v in tip_arr[page_mask][:, :3].mean(axis=0))
        ink_rgb = tuple(float(v) for v in tip_arr[text_mask][:, :3].mean(axis=0))
        got_blk_rgb = tuple(float(v) for v in got_arr[got_black_mask][:, :3].mean(axis=0))
        got_red_rgb = tuple(float(v) for v in got_arr[got_red_mask][:, :3].mean(axis=0))

        assert _wcag_luminance(paper_rgb) >= 0.78, f"{theme}: 贴心提示 종이 배경이 너무 어둡습니다: {paper_rgb}"
        cr_tip = _wcag_contrast(paper_rgb, ink_rgb)
        cr_got_blk = _wcag_contrast(paper_rgb, got_blk_rgb)
        cr_got_red = _wcag_contrast(paper_rgb, got_red_rgb)
        assert cr_tip >= 7.0, f"{theme}: 贴心提示 본문 명암비 미달: {cr_tip:.2f}:1"
        assert cr_got_blk >= 7.0, f"{theme}: '알/요' 명암비 미달: {cr_got_blk:.2f}:1"
        assert cr_got_red >= 7.0, f"{theme}: '겠/어' 명암비 미달: {cr_got_red:.2f}:1"

        # 2) 개인 DM 말풍선(气泡.png) 균일성 + 3배 세로 스트레치 & 상단 슬라이스 스트레치 가독성 확인
        bub_im = Image.open(ov["Graphics/UI/气泡.png"]).convert("RGBA")
        bub_arr = np.array(bub_im)
        interior = bub_arr[2 : bub_im.height - 2, 3 : bub_im.width - 3, :3]
        spatial_std = float(interior.std(axis=(0, 1)).max())
        assert spatial_std < 1.0, f"{theme}: 气泡.png 내부에 밝은 띠/불균일 그라데이션 존재(spatial_std={spatial_std:.2f})"

        for mode_name, stretched in (
            ("full-3x", bub_im.resize((bub_im.width, bub_im.height * 3), Image.BILINEAR)),
            ("top-slice-3x", _stretch_dm_bubble_engine_sim(bub_im, bub_im.height * 3)),
        ):
            sarr = np.array(stretched)
            sh, sw = sarr.shape[:2]
            for frac in (0.12, 0.30, 0.50, 0.70, 0.88):
                ry = int(sh * frac)
                row_rgb = tuple(float(v) for v in sarr[ry, 12 : sw - 12, :3].mean(axis=0))
                cr_white = _wcag_contrast(row_rgb, (255.0, 255.0, 255.0))
                cr_gray = _wcag_contrast(row_rgb, (192.0, 192.0, 192.0))
                assert cr_white >= 7.0, f"{theme} 气泡({mode_name}, y={ry}): 흰 글자 명암비 미달 ({cr_white:.2f}:1)"
                assert cr_gray >= 7.0, f"{theme} 气泡({mode_name}, y={ry}): 연회색(192) 명암비 미달 ({cr_gray:.2f}:1)"

        print(
            f"[PASS] 테마 '{theme}' 명암비 검증: 贴心提示 본문 {cr_tip:.1f}:1, 알겠어요 {cr_got_blk:.1f}/{cr_got_red:.1f}:1, "
            f"气泡 3x 스트레치 전 구간 ≥ 7.0:1 (내부 공간 std={spatial_std:.2f})"
        )

    # 3) 폴백 경로 우선순위 및 손상된 Steam data00.bin 방어 검증
    sdirs = _resolve_pack_search_dirs(TOUQI_DIR, STEAM_DIR, MODS_ROOT)
    assert sdirs[1] == ko_patch.mod_state_dir(TOUQI_DIR) / "original" and sdirs[2] == STEAM_DIR / "Asset" / "data"
    if (MODS_ROOT / "backups" / "original" / "data00.bin").is_file():
        with tempfile.TemporaryDirectory() as tmp:
            fake_steam = Path(tmp) / "modded_steam"
            (fake_steam / "Asset" / "data").mkdir(parents=True, exist_ok=True)
            # Steam 쪽 data00.bin/data01.bin이 임의로 변조·잘려 있는 상황 시뮬레이션
            (fake_steam / "Asset" / "data" / "data00.bin").write_bytes(b"CORRUPTED_STEAM_PACK")
            (fake_steam / "Asset" / "data" / "data01.bin").write_bytes(b"CORRUPTED_STEAM_PACK")
            tmp_cache = Path(tmp) / "cache"
            ov_safe = build_skin_overrides("princess", TOUQI_DIR, fake_steam, tmp_cache, replace_eyes=False, force=True)
            assert len(ov_safe) >= 150 and ov_safe["Graphics/UI/气泡.png"].is_file()
        print("[PASS] 원본 팩 폴백 검증: 변조된 Steam data00/01.bin을 건너뛰고 touqi-mods/backups/original/ 정상 사용")


def test_recolor_legibility() -> None:
    """2026-12-22 개편 회귀 방지: 리컬러 뒤에도 '원본에서 읽히던 글자·표식'이 읽혀야 합니다.

    1) 포럼 홈 탭 4개(홈·인기·생방송·내 정보)의 글자 대 탭 채움 명암비 ≥ 4.5:1 (개편 전 1.0:1 — 글자 소실)
    2) 메뉴 호버 버튼의 화살표 표식 대 패널 명암비 ≥ 4.5:1 (개편 전 1.0:1)
    3) 얇은 막대 버튼(일괄 수령) 글자 평균색 대 채움 명암비 ≥ 4.5:1 (개편 전 3.0:1)
    4) 호버 선택지 글로우가 캔버스 끝에서 알파 32 이하로 사그라듦 (개편 전 105 에서 잘림)
    """
    ko_img_dir = TOUQI_DIR / "images" / "all"
    ko_manifest = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))

    def _orig(lp: str) -> np.ndarray:
        return np.array(Image.open(ko_img_dir / ko_manifest[lp]).convert("RGBA")).astype(np.float32)

    def _cr(c1, c2) -> float:
        return _wcag_contrast(tuple(float(x) for x in c1), tuple(float(x) for x in c2))

    forum_lp = "Graphics/Background/论坛主页.jpg"
    menu_b_lp = "Graphics/Button/菜单存档B.png"
    bar_lp = "Graphics/Button/一键领取.png"
    tabs = {"홈": (157, 209, 94, 25), "인기": (287, 210, 94, 24), "생방송": (425, 210, 94, 24), "내 정보": (556, 210, 94, 24)}

    for theme in CUTE_THEMES:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)

        # 1) 포럼 탭
        o = _orig(forum_lp)
        n = np.array(Image.open(ov[forum_lp]).convert("RGB")).astype(np.float32)
        worst_tab = 99.0
        for name, (x, y, w, h) in tabs.items():
            box = np.zeros(o.shape[:2], dtype=bool)
            box[y + 3 : y + h - 3, x + 3 : x + w - 3] = True
            text = box & (o[:, :, 0] > 190)
            fill = box & (o[:, :, 0] > 85) & (o[:, :, 0] < 125)
            assert text.sum() > 20 and fill.sum() > 100, f"포럼 탭 원본 마스크 추출 실패: {name}"
            c = _cr(np.median(n[text], axis=0), np.median(n[fill], axis=0))
            worst_tab = min(worst_tab, c)
            assert c >= 4.5, f"[{theme}] 포럼 탭 '{name}' 글자 명암비 부족: {c:.2f}:1"

        # 2) 메뉴 호버 화살표
        o = _orig(menu_b_lp)
        n = np.array(Image.open(ov[menu_b_lp]).convert("RGB")).astype(np.float32)
        white = (o[:, :, :3].min(axis=-1) > 200) & (o[:, :, 3] > 200)
        red = (o[:, :, 0] > 60) & (o[:, :, 1] < 40) & (o[:, :, 3] > 200)
        assert white.sum() > 50, "메뉴 호버 화살표 원본 마스크 추출 실패"
        c_arrow = _cr(np.median(n[white], axis=0), np.median(n[red], axis=0))
        assert c_arrow >= 4.5, f"[{theme}] 메뉴 호버 화살표 명암비 부족: {c_arrow:.2f}:1"

        # 3) 얇은 막대 버튼 글자(안티에일리어싱 화소까지 포함한 평균색)
        o = _orig(bar_lp)
        n = np.array(Image.open(ov[bar_lp]).convert("RGB")).astype(np.float32)
        fill_r = float(np.median(o[:, :, 0][(o[:, :, 0] > 90) & (o[:, :, 1] < 60)]))
        text = (o[:, :, 0] < 0.70 * fill_r) & (o[:, :, 3] > 200)
        fill = (o[:, :, 0] > 0.90 * fill_r) & (o[:, :, 3] > 200)
        c_bar = _cr(n[text].mean(axis=0), np.median(n[fill], axis=0))
        assert c_bar >= 4.5, f"[{theme}] 일괄 수령 글자 명암비 부족: {c_bar:.2f}:1"

        # 저장 화면과 쪽지 화면에 원작의 붉은 조각이 남지 않아요
        for lp in (SAVE_SLOT_PATH, *PAGE_ARROW_PATHS, DM_FRAME_PATH):
            assert not _red_mask(np.array(Image.open(ov[lp]).convert("RGBA"))).any(), f"[{theme}] 붉은색이 남았어요: {lp}"

        # 4) 호버 글로우 가장자리
        edge_max = 0
        for lp in ("Graphics/Button/选项框B.png", "Graphics/Button/短选项框B.png", "Graphics/Button/选项框2B.png"):
            al = np.array(Image.open(ov[lp]).convert("RGBA"))[:, :, 3]
            edge_max = max(edge_max, int(al[0].max()), int(al[-1].max()), int(al[:, 0].max()), int(al[:, -1].max()))
        assert edge_max <= 32, f"[{theme}] 호버 글로우가 캔버스 끝에서 잘림: 끝 알파 {edge_max}"

        print(
            f"[PASS] 테마 '{theme}' 리컬러 가독성: 포럼 탭 최저 {worst_tab:.1f}:1, 호버 화살표 {c_arrow:.1f}:1, "
            f"막대 버튼 글자 {c_bar:.1f}:1, 호버 글로우 끝 알파 {edge_max}"
        )


def test_look_skins_on_real_art() -> None:
    """주사 · 지전 금빛 · 이끼 초록: 원작 그림을 칠한 결과에서 글자가 읽히고, 12-24 에 고친 흠이 다시 안 나와요."""
    ko_img_dir = TOUQI_DIR / "images" / "all"
    ko_manifest = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))
    pack, search_dirs, by_url, me_by_path = _load_pack_index()

    def orig(lp: str) -> np.ndarray:
        if lp in ko_manifest and (ko_img_dir / ko_manifest[lp]).is_file():
            return np.array(Image.open(ko_img_dir / ko_manifest[lp]).convert("RGBA")).astype(int)
        raw = _read_entry_bytes_multi(pack, by_url[pack.shareres_url(me_by_path[lp].hash_str)], search_dirs)
        return np.array(Image.open(io.BytesIO(raw)).convert("RGBA")).astype(int)

    for theme in [p["id"] for p in calm_skins.settings.palettes()["palettes"] if "look" in p]:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)
        col = calm_skins.calm_colors(theme)
        assert not [lp for lp in ov if lp.startswith(calm_skins.DOT_PREFIXES)], f"{theme}: 배경 사본을 만들었어요"

        def new(lp: str) -> np.ndarray:
            return np.array(Image.open(ov[lp]).convert("RGBA")).astype(int)

        def ratio(img: np.ndarray, fg: np.ndarray, bg: np.ndarray) -> float:
            assert fg.sum() > 20 and bg.sum() > 100, f"{theme}: 잴 자리를 못 찾았어요"
            return _wcag_contrast(tuple(np.median(img[fg][:, :3], axis=0)), tuple(np.median(img[bg][:, :3], axis=0)))

        got: dict[str, float] = {}
        # 붉은 단추 위 검은 글자였던 것 전부
        buttons = [lp for lp in ov if lp.startswith("Graphics/Button/菜单") and lp.endswith("A.png") and "小花" not in lp]
        for lp in [*buttons, "Graphics/Button/退出1.png", "Graphics/Button/操作说明A.png", "Graphics/Button/一键领取.png", "Graphics/Button/商场购买.png"]:
            o = orig(lp)
            fill = float(np.median(o[..., 0][(o[..., 0] > 60) & (o[..., 3] > 200)]))
            got[lp[16:]] = ratio(new(lp), (o[..., 0] < fill * 0.2) & (o[..., 3] > 200), (o[..., 0] > fill * 0.95) & (o[..., 3] > 200))
        # 마우스를 올린 표시(화살표)
        o, n = orig("Graphics/Button/菜单存档B.png"), new("Graphics/Button/菜单存档B.png")
        got["화살표"] = ratio(n, (o[..., :3].min(axis=2) > 200) & (o[..., 3] > 200), (o[..., 0] > 60) & (o[..., 1] < 40) & (o[..., 3] > 200))
        # 저장 제목: 획이 전부 같은 색이에요
        o, n = orig("Graphics/UI/档案.png"), new("Graphics/UI/档案.png")
        x0, y0, x1, y1 = calm_skins.TITLE_RECTS["Graphics/UI/档案.png"]
        box = np.zeros(o.shape[:2], bool)
        box[y0 + 3 : y1 - 3, x0 + 12 : x1 - 12] = True
        word = box & (o[..., 0] > 115)
        assert word.sum() > 100 and np.abs(n[word][:, :3] - col["accentText"]).max() <= 24, f"{theme}: 저장 제목의 획 색이 달라요"
        got["저장 제목"] = ratio(n, word, box & (o[..., 0] < 10))
        # 설정: 음량 점과 꽃 단추는 원작의 검정 대신 본문 색이에요. 판 위에서 보여야 해요
        for name in ("UI/滚动条A", "UI/滚动条B", "Button/设置选中A", "Button/设置选中B", "Button/设置返回", "Button/返回标题"):
            n = new(f"Graphics/{name}.png")
            ink = n[n[..., 3] >= n[..., 3].max() * 0.9]
            seen = ink[:, :3].mean(axis=0) + (col["paperBg"] - ink[:, :3].mean(axis=0)) * (1 - ink[:, 3].mean() / 255)  # 비치는 그림은 판에 얹힌 색으로
            ink = ink[:, :3]
            assert np.abs(np.median(ink, axis=0) - col["dialogText"]).max() <= 12, f"{theme}: {name} 이 본문 색이 아니에요"
            got[name] = _wcag_contrast(tuple(seen), tuple(col["paperBg"]))
        # 쪽지: 아래 띠의 쪽 번호와 말풍선 속 글은 게임이 본문 색으로 적어요(56-skin-text.js)
        n, o = new(DM_FRAME_PATH), orig(DM_FRAME_PATH)
        band = np.zeros(o.shape[:2], bool)
        band[495:525, 130:230] = o[495:525, 130:230, 0] > 60
        got["쪽 번호"] = _wcag_contrast(tuple(col["dialogText"]), tuple(np.median(n[band][:, :3], axis=0)))
        got["말풍선"] = _wcag_contrast(tuple(col["dialogText"]), tuple(new("Graphics/UI/气泡.png")[10, 10, :3]))
        # 포럼 탭
        o, n = orig("Graphics/Background/论坛主页.jpg"), new("Graphics/Background/论坛主页.jpg")
        for name, (x, y, w, h) in {"홈": (157, 209, 94, 25), "인기": (287, 210, 94, 24), "생방송": (425, 210, 94, 24), "내 정보": (556, 210, 94, 24)}.items():
            box = np.zeros(o.shape[:2], bool)
            box[y + 3 : y + h - 3, x + 3 : x + w - 3] = True
            got[f"포럼 {name}"] = ratio(n, box & (o[..., 0] > 190), box & (o[..., 0] > 85) & (o[..., 0] < 125))
        # 꽃 얼굴 · 눈은 한 그림 안에서 한 색이에요(반쪽만 단추 색으로 칠해지던 자리)
        accent = calm_skins.eye_colors(theme)["accent"]
        for lp, (x0, y0, x1, y1) in {"Graphics/UI/回顾.png": (180, 240, 236, 380), "Graphics/Other/登录.png": (402, 297, 552, 358)}.items():
            o, n = orig(lp)[y0:y1, x0:x1], new(lp)[y0:y1, x0:x1]
            face = (o[..., 0] > 100) & (o[..., 1] < 20) & (o[..., 3] > 200)
            off = np.abs(n[face][:, :3] - accent).max(axis=1) > 40
            assert face.sum() > 200 and off.mean() < 0.05, f"{theme}: {lp} 의 그림 색이 갈라졌어요: {off.mean():.0%}"
        low = min(got, key=got.get)
        assert got[low] >= 4.5, f"{theme}: 글자가 덜 읽혀요: {low} {got[low]:.2f}:1"
        # 이름표 · 대사 자리에 가는 줄이 안 지나가요. 이름은 칸 위에서 20px 부터 26px, 세 줄 대사의 첫 줄은 63px 부터예요
        rule = next(p for p in calm_skins.settings.palettes()["palettes"] if p["id"] == theme)["rule"]
        for i, top in ((1, 0), (2, 0), (3, 360)) if rule else ():
            lp = f"Graphics/Half/对话框{i}.png"
            o = orig(lp)
            plain = np.array(calm_skins._render(lp, Image.fromarray(o.astype(np.uint8)), theme)).astype(int)
            line = np.abs(new(lp) - plain).max(axis=2) > 6
            tab = np.nonzero((o[top + 28, :, 0] > 60) & (o[top + 28, :, 3] > 200))[0]
            tab = tab[np.r_[0, np.nonzero(np.diff(tab) > 3)[0] + 1][-1] :]  # 머리 그림 원판 말고 오른쪽의 이름표만
            assert line.any() and len(tab) > 60, (theme, lp)
            assert not line[top + 20 : top + 46, tab.min() + 16 : tab.max() - 14].any(), f"{theme}: 이름에 줄이 닿아요: {lp}"
            assert not line[top + 63 : top + 180, 260:806].any(), f"{theme}: 대사에 줄이 닿아요: {lp}"
        print(f"[PASS] 스킨 '{theme}': 글자 {len(got)}곳, 가장 낮은 곳 {low} {got[low]:.1f}:1 · 저장 제목 한 색 · 음량 점 · 쪽 번호")


def test_qa_outputs() -> None:
    sheet = MODS_ROOT / "skins" / "qa_skins_sheet.png"
    fix_sheet = MODS_ROOT / "skins" / "qa_fix_contrast.png"
    html = MODS_ROOT / "skins" / "preview.html"
    assert sheet.is_file() and sheet.stat().st_size > 100_000, f"QA 시트 누락 또는 손상: {sheet}"
    im = Image.open(sheet)
    assert im.width >= 1800 and im.height >= 1600, f"QA 시트 해상도 부족: {im.size}"
    assert fix_sheet.is_file() and fix_sheet.stat().st_size > 50_000, f"명암비 검수 시트 누락: {fix_sheet}"
    fim = Image.open(fix_sheet)
    assert fim.width >= 1500 and fim.height >= 700, f"명암비 검수 시트 해상도 부족: {fim.size}"
    assert html.is_file() and html.stat().st_size > 2000, f"preview.html 누락: {html}"
    txt = html.read_text(encoding="utf-8")
    for kw in ("로얄 공주풍", "햇살 잡지사", "파스텔 민트", "qa_skins_sheet.png"):
        assert kw in txt, f"preview.html 필수 문구 누락: {kw}"
    print(f"[PASS] QA 시트({im.size[0]}x{im.size[1]}), 명암비 검수 시트({fim.size[0]}x{fim.size[1]}) 및 preview.html 검증 통과")


def main() -> int:
    # cp949 콘솔에서 간체자 파일 이름을 찍다 죽지 않게 해요.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    test_cutouts()
    test_skins_all_themes()
    test_avatar_discs()
    test_no_ribbon_on_dialogs()
    test_contrast_and_dm_stretch()
    test_cache_follows_ko_patch_images()
    test_recolor_legibility()
    test_look_skins_on_real_art()
    test_shaders_compile_and_roundtrip()
    test_qa_outputs()
    print("\n[ALL PASS] 멀티 UI/UX 스킨 3종 + 셰이더 보정 전체 검증을 통과했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
