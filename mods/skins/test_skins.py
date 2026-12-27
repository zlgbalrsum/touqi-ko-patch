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

from skins import calm_skins, eye_tint, shapes
from skins.build_skins import (
    DM_FRAME_PATH,
    _load_index_and_map_multi,
    _read_entry_bytes_multi,
    _resolve_pack_search_dirs,
    build_skin_overrides,
    AVATAR_FRAME_PATHS,
    FACE_LINES,
    FORUM_FACE_PATHS,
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
SKINS = ("meok",)  # 두칠 테마 스킨의 색
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
STEAM_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")
CACHE_DIR = MODS_ROOT / "skins" / "cache"


def _wcag_luminance(rgb: tuple[float, float, float]) -> float:
    def _lin(v: float) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(rgb[0]) + 0.7152 * _lin(rgb[1]) + 0.0722 * _lin(rgb[2])


def _wcag_contrast(c1: tuple[float, float, float], c2: tuple[float, float, float]) -> float:
    l1, l2 = _wcag_luminance(c1), _wcag_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _stretch_dm_bubble_engine_sim(bubble: Image.Image, target_h: int) -> Image.Image:
    """실제 Touqi.exe 다중 줄 DM처럼 상단 슬라이스를 크게 늘린 9-slice/상단 스트레치 시뮬레이션."""
    b = bubble.convert("RGBA")
    w, h = b.size
    top_cap = 2
    stretch_end = 14
    bot_keep = h - stretch_end
    mid_target = max(1, target_h - top_cap - bot_keep)
    out = Image.new("RGBA", (w, target_h), (0, 0, 0, 0))
    out.paste(b.crop((0, 0, w, top_cap)), (0, 0))
    stretched = b.crop((0, top_cap, w, stretch_end)).resize((w, mid_target), Image.BILINEAR)
    out.paste(stretched, (0, top_cap))
    out.paste(b.crop((0, stretch_end, w, h)), (0, top_cap + mid_target))
    return out


def _load_pack_index():
    tools_dir = str((TOUQI_DIR / "tools").resolve())
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import pack  # type: ignore

    search_dirs = _resolve_pack_search_dirs(TOUQI_DIR, STEAM_DIR, MODS_ROOT)
    fm, _, me = _load_index_and_map_multi(pack, search_dirs)
    return pack, search_dirs, {e.url: e for e in fm}, {m.path: m for m in me}


def test_avatar_discs() -> None:
    """머리 그림의 귀 · 눈 · 코 · 입은 검은 선이라, 뒤의 원판이 어두우면 안 보여요. 모든 판이 강조 색이어야 해요."""
    for theme in SKINS:
        folder = CACHE_DIR / theme
        overrides = json.loads((folder / "cache_manifest.json").read_text(encoding="utf-8"))["overrides"]
        accent = calm_skins.eye_colors(theme)["accent"].astype(int)
        for lp in ("Graphics/Half/我的头像遮挡.png", *AVATAR_FRAME_PATHS):
            px = np.array(Image.open(folder / overrides[lp]).convert("RGBA")).astype(int)
            mid = px[63:103:10, 43:123:10].reshape(-1, 4)
            assert np.abs(mid[:, :3] - accent).max() <= 1 and (mid[:, 3] == 255).all(), f"{theme}: 머리 그림 원판이 강조 색이 아니에요: {lp}"
        for lp in FORUM_FACE_PATHS:
            forum = np.asarray(Image.open(folder / overrides[lp]).convert("RGB")).astype(int)
            mid = forum[100:206:15, 720:826:15]
            assert np.abs(mid - accent).max() <= 6, f"{theme}: 포럼 홈의 머리 그림 자리가 강조 색이 아니에요: {lp}"
            # 배경의 옛 회색 테가 위쪽으로 두 칸 삐져나오던 자리예요. JPEG 압축 오차는 허용해요.
            assert np.abs(forum[68:70, 765:781] - accent).max() <= 16, f"{theme}: 포럼 얼굴 위에 옛 테가 남아요: {lp}"
    print("[PASS] 머리 그림 원판: 모든 판이 강조 색(검은 선이 보여요)")


def test_split_moon_frame() -> None:
    """두칠 테마 스킨의 머리 그림 틀은 네 조각으로 잘린 달이에요. 원작 크기로 줄인 그림도 같은 자리에서 잘려 있고, 얼굴 선도 틈에서 같이 끊겨요."""
    shape = shapes.load(strict=True)["maedan"]
    assert not [lp for lp in shape["images"] if lp.startswith("Graphics/Oafs/")], "움직이는 머리 그림은 2배 그림을 못 써요(1/4 만 커다랗게 나와요)"
    _, alpha = shapes.mix(shapes.HERE / "maedan", shape, "face")
    row = alpha[alpha.shape[0] // 2] > 0.5
    assert int((np.diff(row.astype(int)) == 1).sum()) == 4, "머리 그림 틀이 네 조각이 아니에요"
    folder = CACHE_DIR / "meok"
    overrides = json.loads((folder / "cache_manifest.json").read_text(encoding="utf-8"))["overrides"]
    full = alpha.reshape(alpha.shape[0] // 2, 2, alpha.shape[1] // 2, 2).mean(axis=(1, 3))
    y_grid, x_grid = np.indices(full.shape)
    middle = (y_grid >= 60) & (y_grid < 120)
    outer = middle & (x_grid < 30) & (full > 0.05) & (full < 0.95)
    gap = middle & (x_grid >= 30) & (x_grid < 140) & (full < 0.05)
    assert outer.any() and gap.any(), "테두리와 틈을 비교할 자리가 없어요"
    for lp in AVATAR_FRAME_PATHS:
        with Image.open(folder / overrides[lp]) as im:
            small = np.asarray(im.convert("RGBA"))[:, :, 3]
        assert small.shape == (166, 167) and small.shape == full.shape, f"원작 크기와 달라요: {lp}"
        assert small[full >= 0.995].min() >= 251 and small[full <= 0.005].max() <= 3, f"틀의 모양이 달라요: {lp}"
        assert np.abs(small[outer] - full[outer] * 255).max() <= 2, f"바깥 곡선이 계단져요: {lp}"
        assert small[gap].max() == 0, f"틀을 겹치면 안쪽 틈이 좁아져요: {lp}"
    assert len(FACE_LINES) == 20, "정지 4장, 말하기 12장, 예비 4장을 모두 확인해야 해요"
    for lp, (x, y) in FACE_LINES.items():
        with Image.open(folder / overrides[lp]) as im:
            a = np.asarray(im.convert("RGBA"))[:, :, 3]
        assert a.max() > 200 and a[gap[y:y + a.shape[0], x:x + a.shape[1]]].max() <= 13, f"얼굴 그림이 틀의 틈을 메워요: {lp}"
    print("[PASS] 머리 그림 틀: 원작 크기 · 2배가 같은 네 조각 달, 얼굴 그림이 틈을 안 메워요")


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

    for theme in SKINS:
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
            if lp in FACE_LINES:
                src = np.asarray(orig_im.convert("RGBA"))[..., 3]
                got = np.asarray(out_im.convert("RGBA"))[..., 3]
                assert (got <= src).all() and got.sum() >= 0.8 * src.sum(), f"{theme}: 얼굴 선이 달라졌어요: {lp}"
            if lp in eye_tint.AVATAR_EYE_PATHS and "-80%" in lp:
                assert orig_im.convert("RGBA").getchannel("A").tobytes() == out_im.convert("RGBA").getchannel("A").tobytes(), (
                    f"{theme}: 사원증의 눈 뒤에 별도 바탕이 생겼어요: {lp}"
                )
            size_checked += 1

        # 눈알은 원작 모양(투명도) 그대로이고 색만 스킨 색인지 확인
        col = calm_skins.eye_colors(theme)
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

    # 기본 눈 색과 스킨 눈 색의 모양은 같아요. 실행 중 바꿀 수 있도록 두 장을 각각 연결해요.
    from ingame.patch_ingame_menu import deploy_loose_assets

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        cache = stage / "mods" / "skins" / "cache"
        plain = build_skin_overrides("meok", TOUQI_DIR, STEAM_DIR, cache, replace_eyes=False, force=True)
        assert FACE_LINES.keys() <= plain.keys(), "눈 색을 꺼도 네 얼굴의 틈은 남아야 해요"
        assert not any(eye_tint.is_eye(lp) and lp not in FACE_LINES for lp in plain), "다른 눈알까지 덮었어요"
        plain_idx = deploy_loose_assets(TOUQI_DIR, stage / "game", stage / "mods", dry_run=True)["compact_index"]
        assert not plain_idx["eyes"], "눈을 칠하지 않은 캐시인데 색 선택용 그림이 들어갔어요"
        idx = deploy_loose_assets(TOUQI_DIR, stage / "game", MODS_ROOT, dry_run=True)["compact_index"]
        eyes = [lp for lp in FACE_LINES if eye_tint.is_eye(lp)]
        assert len(eyes) == 6
        for lp in eyes:
            key = lp.lower()
            assert key in plain_idx["skin"] and key in idx["skin"] and key in idx["eyes"], lp
            raw_fp = CACHE_DIR / "meok" / idx["skin"][key]
            color_fp = CACHE_DIR / "meok" / idx["eyes"][key]
            assert raw_fp.read_bytes() == plain[lp].read_bytes(), f"정적 적용과 게임 안의 원래 눈 색이 달라요: {lp}"
            with Image.open(raw_fp) as a, Image.open(color_fp) as b:
                assert a.getchannel("A").tobytes() == b.getchannel("A").tobytes(), f"눈 색을 바꾸면 틈이 달라져요: {lp}"
                assert a.convert("RGB").tobytes() != b.convert("RGB").tobytes(), f"눈 색을 바꿀 수 없어요: {lp}"
    print("[PASS] 원래 눈 색과 스킨 눈 색 모두 달의 틈을 지켜요")


def test_shaders_compile_and_roundtrip() -> None:
    # 1) 실제 Steam shaderc_shared.dll로 모든 조합 GLSL 330 컴파일 검증 (읽기 전용!)
    v = verify_all_shader_variants(STEAM_DIR)
    assert v["ok"], f"셰이더 GLSL 330 컴파일 오류 발생: {v['errors']}"
    assert v["failed"] == 0 and v["passed"] == v["total"] and v["total"] >= 20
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

        # 모든 공포 완화 적용 테스트
        for calm in HORROR_CALM_LEVELS:
            res = apply_shaders(fake_steam, fake_backup, horror_calm=calm, text_outline="strong")
            assert res["horror_calm"] == calm
            assert (fake_backup / "original" / "shader" / "manifest.json").is_file()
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

    for theme in SKINS:
        meta = json.loads((CACHE_DIR / theme / "cache_manifest.json").read_text(encoding="utf-8"))
        assert meta.get("src_fp") == bs._ko_source_fingerprint(bs._resolve_ko_img_dir(TOUQI_DIR)), f"{theme}: 캐시 지문이 지금 한패 그림과 달라요"
    print("[PASS] 한패 식자 그림 지문: 그림·목록 변경 감지, 캐시가 지금 그림과 일치")


def test_contrast_and_dm_stretch() -> None:
    """실기 QA 결함 1·2·3 회귀 방지 검증:
    2) `气泡.png` 3배 세로 스트레치 및 상단 슬라이스 스트레치 전 구간 흰/연회색 글자 명암비 ≥ 7.0:1
    3) Steam `data00.bin`이 수정/손상돼 있어도 `touqi-mods/backups/original/` 최우선 폴백으로 정상 빌드
    """
    for theme in SKINS:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)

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
            f"[PASS] 테마 '{theme}' 명암비 검증: 气泡 3x 스트레치 전 구간 ≥ 7.0:1 (내부 공간 std={spatial_std:.2f})"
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
            ov_safe = build_skin_overrides("meok", TOUQI_DIR, fake_steam, tmp_cache, replace_eyes=False, force=True)
            assert len(ov_safe) >= 150 and ov_safe["Graphics/UI/气泡.png"].is_file()
        print("[PASS] 원본 팩 폴백 검증: 변조된 Steam data00/01.bin을 건너뛰고 touqi-mods/backups/original/ 정상 사용")


def test_look_skins_on_real_art() -> None:
    """두칠 테마 스킨: 원작 그림을 칠한 결과에서 글자가 읽히고, 12-24 에 고친 흠이 다시 안 나와요."""
    ko_img_dir = TOUQI_DIR / "images" / "all"
    ko_manifest = json.loads((ko_img_dir / "manifest.json").read_text(encoding="utf-8"))
    pack, search_dirs, by_url, me_by_path = _load_pack_index()

    def orig(lp: str) -> np.ndarray:
        if lp in ko_manifest and (ko_img_dir / ko_manifest[lp]).is_file():
            return np.array(Image.open(ko_img_dir / ko_manifest[lp]).convert("RGBA")).astype(int)
        raw = _read_entry_bytes_multi(pack, by_url[pack.shareres_url(me_by_path[lp].hash_str)], search_dirs)
        return np.array(Image.open(io.BytesIO(raw)).convert("RGBA")).astype(int)

    for theme in SKINS:
        ov = build_skin_overrides(theme, TOUQI_DIR, STEAM_DIR, CACHE_DIR, replace_eyes=True, force=False)
        col = calm_skins.calm_colors(theme)
        drawn = set(json.loads((MODS_ROOT / "skins" / "maedan" / "skin.json").read_text(encoding="utf-8"))["images"])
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
        for lp, (x0, y0, x1, y1) in {"Graphics/UI/回顾.png": (180, 240, 236, 380), "Graphics/Other/登录.png": (402, 297, 552, 358)}.items():
            if lp in drawn:
                continue
            o, n = orig(lp)[y0:y1, x0:x1], new(lp)[y0:y1, x0:x1]
            face = (o[..., 0] > 100) & (o[..., 1] < 20) & (o[..., 3] > 200)
            off = np.abs(n[face][:, :3] - np.median(n[face][:, :3], axis=0)).max(axis=1) > 40
            assert face.sum() > 200 and off.mean() < 0.05, f"{theme}: {lp} 의 그림 색이 갈라졌어요: {off.mean():.0%}"
        for name in [n for n in got if any(n in lp for lp in drawn)] + ["말풍선"]:
            got.pop(name, None)  # 스킨이 통째로 새로 그리는 그림은 이 칠이 화면에 안 나와요
        low = min(got, key=got.get)
        assert got[low] >= 4.5, f"{theme}: 글자가 덜 읽혀요: {low} {got[low]:.2f}:1"
        print(f"[PASS] 스킨 '{theme}': 글자 {len(got)}곳, 가장 낮은 곳 {low} {got[low]:.1f}:1")


def main() -> int:
    # cp949 콘솔에서 간체자 파일 이름을 찍다 죽지 않게 해요.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    test_skins_all_themes()
    test_avatar_discs()
    test_split_moon_frame()
    test_contrast_and_dm_stretch()
    test_cache_follows_ko_patch_images()
    test_look_skins_on_real_art()
    test_shaders_compile_and_roundtrip()
    print("\n[ALL PASS] 멀티 UI/UX 스킨 + 셰이더 보정 전체 검증을 통과했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
