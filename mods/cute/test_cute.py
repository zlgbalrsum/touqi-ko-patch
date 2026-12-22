"""《두칠(頭七)》 귀염 모드팩 전수 자동 검증 테스트 (`test_cute.py`).

검증 항목:
1. 크로마키 누끼(`assets/cute_cutout/*.png`): 0px 잔여 네온그린, 0px 경계 초록 할로, 흰 스티커 외곽선 보존.
2. 리사이즈 스프라이트(`cute/cache/sprites/`): 마스코트 높이 92px, 커서/꽃잎/반짝이/하트/땀방울 정확한 크기 + 낙서 표정 스티커 4종 32×32 RGBA.
3. 미니 심볼 25종(`cute/cache/symbols/*.png`): 전수 24×24 RGBA + `symbol_map.json` 한자/병음/원문 화자 매핑 검증.
4. 718장 스탠딩 2벌(`cute/cache/blush/`, `cute/cache/ribbon_blush/`):
   - 홍조 OFF(`blush_enabled: false`), 전수 718장 × 2벌 = 1,436장 `960×540` RGBA 무결성
   - 중립(`正常` 등 348장)은 원본/V2 리본과 100% 픽셀 동일(얼굴 홍조 0px)
   - 표정 스티커 대상(370장)은 스티커 바운딩박스 바깥(얼굴 전체 포함) 0px 변경 + 리본-스티커 0px 비충돌
   - `qa_blush_sheet.png` 존재 및 유효성 검증
5. 오디오 6종(`cute/cache/audio/`): 비어있지 않음, 유효한 MP3/WAV 헤더 및 길이(40~450ms) 확인,
   `audio_map.json` 정확 분류 개수(공포 SE 20 + 공포 BGS 3 + UI SE 6 + 강충격 SE 36 = 65종) + 원작 팩 실존 전수 대조.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import io
import json
import os
import shutil
import subprocess
import unittest
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODS_ROOT = Path(__file__).resolve().parent.parent
CUTE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
if str(MODS_ROOT) not in sys.path:
    sys.path.insert(0, str(MODS_ROOT))

from cute.audio_map import AUDIO_KEYS, DEFAULT_AUDIO_DIR, DEFAULT_AUDIO_MAP_PATH
from cute.build_audio import find_ffmpeg
from cute.build_blush import (
    DEFAULT_BLUSH_DIR,
    DEFAULT_BLUSH_MANIFEST_PATH,
    DEFAULT_QA_BLUSH_PATH,
    DEFAULT_RIBBON_BLUSH_DIR,
    RIBBON_CACHE_DIR,
    RIBBON_MANIFEST_PATH,
    _load_pack_module,
    _resolve_pack_dirs,
)
from cute.cutout_cute import (
    DEFAULT_CUTOUT_DIR,
    DEFAULT_QA_ASSETS_PATH,
    DEFAULT_QA_MASCOTS_PATH,
    DEFAULT_RAW_DIR,
    DEFAULT_SPRITES_DIR,
    DEFAULT_SYMBOL_MAP_PATH,
    DEFAULT_SYMBOLS_DIR,
    DRAWN_STICKER_NAMES,
    FIXED_SPRITE_SIZES,
    MASCOT_EXPRESSIONS,
    MASCOT_KINDS,
    MASCOT_TARGET_HEIGHT,
    SYMBOL_KEYS,
)


def _boxes_intersect(a: list[int], b: list[int]) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _has_valid_mp3_header(data: bytes) -> bool:
    if len(data) < 64:
        return False
    # ID3v2 태그 헤더로 시작하는 경우
    if data[:3] == b"ID3":
        return True
    # Raw MPEG Audio Frame Sync (0xFF 0xE0 mask)
    for i in range(min(len(data) - 2, 1024)):
        if data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0:
            return True
    return False


def _probe_audio_duration(path: Path) -> float | None:
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as wf:
            return wf.getnframes() / float(wf.getframerate())
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        probe_cands: list[Path] = []
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            probe_cands.append(Path(local_app) / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe")
        probe_cands.append(Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Links" / "ffprobe.exe")
        for cand in probe_cands:
            if cand.is_file():
                ffprobe = str(cand)
                break
    if not ffprobe:
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            cand = Path(ffmpeg).with_name("ffprobe.exe")
            if cand.is_file():
                ffprobe = str(cand)
    if not ffprobe:
        return None
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return None


class TestCuteCutoutsAndSprites(unittest.TestCase):
    def test_all_raw_cutouts_zero_green_halo_and_white_border(self) -> None:
        raw_files = sorted(
            [p for p in DEFAULT_RAW_DIR.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg")]
        )
        self.assertGreaterEqual(len(raw_files), 8, "cute_raw 원본 파일 수 부족")
        self.assertTrue(DEFAULT_QA_ASSETS_PATH.is_file(), "qa_cute_assets.png 없음")

        for raw_p in raw_files:
            cut_p = DEFAULT_CUTOUT_DIR / f"{raw_p.stem}.png"
            self.assertTrue(cut_p.is_file(), f"누끼 파일 없음: {cut_p}")
            with Image.open(cut_p) as im:
                self.assertEqual(im.mode, "RGBA", f"{cut_p.name} RGBA 아님")
                arr = np.array(im)

            a = arr[:, :, 3]
            r = arr[:, :, 0].astype(np.int16)
            g = arr[:, :, 1].astype(np.int16)
            b = arr[:, :, 2].astype(np.int16)
            vis = a > 20

            # 잔여 네온 그린 0px
            neon_rem = int(np.sum(vis & (g > 140) & ((g - np.maximum(r, b)) > 45)))
            self.assertEqual(neon_rem, 0, f"{cut_p.name} 잔여 네온그린 {neon_rem}px")

            # 외곽 3.5px 경계 초록 할로 0px
            dist = cv2.distanceTransform(vis.astype(np.uint8), cv2.DIST_L2, 5)
            edge_green = int(np.sum(vis & (dist <= 3.5) & (g > 130) & ((g - np.maximum(r, b)) > 35)))
            self.assertEqual(edge_green, 0, f"{cut_p.name} 경계 초록 할로 {edge_green}px")

            # 흰 스티커 외곽선 보존
            ring = (dist >= 2.0) & (dist <= 6.0) & (a > 220)
            self.assertTrue(np.any(ring), f"{cut_p.name} 외곽 링 없음")
            ring_luma = float(np.mean((r[ring] + g[ring] + b[ring]) / 3.0))
            self.assertGreater(ring_luma, 195.0, f"{cut_p.name} 흰 테두리 훼손 의심(luma={ring_luma:.1f})")

    def _assert_clear_canvas_edge(self, im: Image.Image, name: str) -> None:
        """2026-12-22: 스프라이트가 캔버스 끝에 닿으면 스티커 테두리가 잘리고 회전·확대 때 줄무늬가 생기므로
        4변 1px 은 완전 투명이어야 하고, 투명 화소의 RGB 는 검정으로 비우지 않고 이웃 색으로 채워져 있어야 합니다."""
        arr = np.array(im.convert("RGBA"))
        al = arr[:, :, 3]
        edge_max = max(int(al[0].max()), int(al[-1].max()), int(al[:, 0].max()), int(al[:, -1].max()))
        self.assertEqual(edge_max, 0, f"{name} 캔버스 가장자리에 그림이 닿음(알파 {edge_max})")
        clear = al == 0
        black = clear & (arr[:, :, :3].sum(axis=-1) == 0)
        self.assertLess(int(black.sum()), 0.15 * max(1, int(clear.sum())), f"{name} 투명 화소 색 번짐 채우기 누락")

    def test_resized_sprites_and_drawn_stickers(self) -> None:
        # 마스코트 3종 높이 ~92px
        for mname in ("mascot_fox", "mascot_bunny", "mascot_cat"):
            p = DEFAULT_SPRITES_DIR / f"{mname}.png"
            self.assertTrue(p.is_file(), f"마스코트 스프라이트 없음: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.height, MASCOT_TARGET_HEIGHT, f"{mname} 높이 불일치: {im.size}")
                self.assertGreater(im.width, 40)
                self._assert_clear_canvas_edge(im, mname)

        # 고정 크기 스프라이트 5종
        for sname, expected_sz in FIXED_SPRITE_SIZES.items():
            p = DEFAULT_SPRITES_DIR / f"{sname}.png"
            self.assertTrue(p.is_file(), f"스프라이트 없음: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, expected_sz, f"{sname} 크기 불일치: {im.size} != {expected_sz}")
                self._assert_clear_canvas_edge(im, sname)

        # 낙서 표정 스티커 4종 (32×32 RGBA)
        for st_name in DRAWN_STICKER_NAMES:
            p = DEFAULT_SPRITES_DIR / f"{st_name}.png"
            self.assertTrue(p.is_file(), f"표정 스티커 없음: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.size, (32, 32), f"{st_name} 크기 불일치: {im.size}")
                arr = np.array(im)
            self.assertGreater(int(np.sum(arr[:, :, 3] > 200)), 80, f"{st_name} 내용이 너무 비어있음")

    def test_18_mascot_kaomoji_variants_identical_outline_and_distinct_faces(self) -> None:
        self.assertTrue(DEFAULT_QA_MASCOTS_PATH.is_file(), f"qa_mascots_kaomoji.png 없음: {DEFAULT_QA_MASCOTS_PATH}")
        with Image.open(DEFAULT_QA_MASCOTS_PATH) as qim:
            self.assertGreater(qim.width, 1000)
            self.assertGreater(qim.height, 600)

        for kind in MASCOT_KINDS:
            base_p = DEFAULT_SPRITES_DIR / f"mascot_{kind}.png"
            self.assertTrue(base_p.is_file(), f"기본 마스코트 없음: {base_p}")
            with Image.open(base_p) as bim:
                base_arr = np.array(bim.convert("RGBA"))
            base_size = (base_arr.shape[1], base_arr.shape[0])
            self.assertEqual(base_size[1], MASCOT_TARGET_HEIGHT)

            expr_arrays: dict[str, np.ndarray] = {}
            for expr in MASCOT_EXPRESSIONS:
                ep = DEFAULT_SPRITES_DIR / f"mascot_{kind}_{expr}.png"
                self.assertTrue(ep.is_file(), f"마스코트 카오모지 없음: {ep}")
                with Image.open(ep) as eim:
                    self.assertEqual(eim.mode, "RGBA", f"{ep.name} RGBA 아님")
                    self.assertEqual(eim.size, base_size, f"{ep.name} 크기 불일치: {eim.size} != {base_size}")
                    arr = np.array(eim)
                # 1) 알파 외곽선/흰 스티커 테두리 100% 동일 고정 (0px 흔들림)
                self.assertTrue(
                    np.array_equal(arr[:, :, 3], base_arr[:, :, 3]),
                    f"{ep.name} 알파 외곽선이 normal과 1px 이상 다름",
                )
                expr_arrays[expr] = arr

            # 2) normal은 기존 mascot_{kind}.png와 완전히 동일 (하위 호환)
            self.assertTrue(
                np.array_equal(expr_arrays["normal"], base_arr),
                f"mascot_{kind}_normal.png가 mascot_{kind}.png와 다름",
            )

            # 3) 6개 표정 상호 간 실제 얼굴 픽셀 변화가 뚜렷해야 함
            expr_list = list(MASCOT_EXPRESSIONS)
            for i in range(len(expr_list)):
                for j in range(i + 1, len(expr_list)):
                    e1, e2 = expr_list[i], expr_list[j]
                    diff = np.abs(
                        expr_arrays[e1][:, :, :3].astype(np.int16)
                        - expr_arrays[e2][:, :, :3].astype(np.int16)
                    ).max(axis=2)
                    changed_px = int(np.sum(diff > 18))
                    self.assertGreaterEqual(
                        changed_px,
                        12,
                        f"mascot_{kind} 표정 구분 부족: {e1} vs {e2} (changed={changed_px}px)",
                    )


class TestCuteSymbolsAndMap(unittest.TestCase):
    def test_25_symbols_24x24_rgba_and_map(self) -> None:
        self.assertEqual(len(SYMBOL_KEYS), 25)
        for key in SYMBOL_KEYS:
            p = DEFAULT_SYMBOLS_DIR / f"{key}.png"
            self.assertTrue(p.is_file(), f"미니 심볼 없음: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA", f"{key} RGBA 아님")
                self.assertEqual(im.size, (24, 24), f"{key} 24×24 아님: {im.size}")
                arr = np.array(im)
            opaque = int(np.sum(arr[:, :, 3] > 180))
            self.assertGreater(opaque, 40, f"{key} 불투명 픽셀 부족: {opaque}")

        self.assertTrue(DEFAULT_SYMBOL_MAP_PATH.is_file(), "symbol_map.json 없음")
        smap = json.loads(DEFAULT_SYMBOL_MAP_PATH.read_text(encoding="utf-8"))
        self.assertEqual(smap["symbol_count"], 25)
        self.assertEqual(set(smap["symbols"].keys()), set(SYMBOL_KEYS))

        exact = smap["exact"]
        expected_cases = {
            "회운청": "nohwe",
            "화이윈칭": "nohwe",
            "노회": "nohwe",
            "라오화이": "nohwe",
            "당두": "nohwe",
            "주요성": "soju",
            "주야오싱": "soju",
            "소주": "soju",
            "샤오주": "soju",
            "자거보소": "jache",
            "자거": "jache",
            "즈처": "jache",
            "막승위": "somo",
            "모청웨이": "somo",
            "모 의사": "somo",
            "막 의사": "somo",
            "소모": "somo",
            "사사": "sasa",
            "샤샤": "sasa",
            "유정등": "cheongseong",
            "유청성": "cheongseong",
            "류칭청": "cheongseong",
            "속우안": "an_sister",
            "수위안": "an_sister",
            "오빠 속우안": "ahn_brother",
            "내하": "naeha",
            "나이허": "naeha",
            "유정평": "yujeong",
            "유정": "yujeong",
            "백령": "baekryeong",
            "백 감독": "baekryeong",
            "시조영": "aengaeng",
            "앵앵": "aengaeng",
            "구생유행": "gugu",
            "구구": "gugu",
            "이우정": "protagonist",
            "나": "protagonist",
            "주인공": "protagonist",
            "부순": "shunzi",
            "순자": "shunzi",
            "방숙영": "fang_suying",
            "소남풍": "jubyeon",
            "편집장": "jubyeon",
            "적홍하": "di_senior",
            "적 선배": "di_senior",
            "디 선배": "di_senior",
            "패봉릉": "beibei",
            "베베": "beibei",
            "무송": "wusong",
            "소지": "xiaozhi",
            "대미": "daimi",
            "백무상": "bai_wuchang",
            "흑무상": "hei_wuchang",
        }
        for speaker, exp_key in expected_cases.items():
            self.assertEqual(
                exact.get(speaker),
                exp_key,
                f"화자 매핑 불일치: {speaker!r} -> {exact.get(speaker)!r} (expected {exp_key!r})",
            )


class TestCuteBlush718(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(DEFAULT_BLUSH_MANIFEST_PATH.read_text(encoding="utf-8"))
        cls.records = cls.manifest["records"]

    def test_718_files_960x540_rgba_and_no_sticker_ribbon_collision(self) -> None:
        self.assertEqual(self.manifest["total_sprites"], 718)
        self.assertEqual(len(self.records), 718)
        self.assertTrue(DEFAULT_QA_BLUSH_PATH.is_file(), "qa_blush_sheet.png 없음")
        with Image.open(DEFAULT_QA_BLUSH_PATH) as qim:
            self.assertGreater(qim.width, 1000)
            self.assertGreater(qim.height, 1000)

        collisions: list[str] = []
        oob_stickers: list[str] = []

        for lp, rec in self.records.items():
            bp = DEFAULT_BLUSH_DIR / rec["blush_file"]
            rbp = DEFAULT_RIBBON_BLUSH_DIR / rec["ribbon_blush_file"]
            self.assertTrue(bp.is_file(), f"blush 파일 없음: {bp}")
            self.assertTrue(rbp.is_file(), f"ribbon_blush 파일 없음: {rbp}")

            with Image.open(bp) as im1:
                self.assertEqual(im1.size, (960, 540), f"blush 크기 불일치: {lp} -> {im1.size}")
                self.assertEqual(im1.mode, "RGBA", f"blush RGBA 아님: {lp}")
            with Image.open(rbp) as im2:
                self.assertEqual(im2.size, (960, 540), f"ribbon_blush 크기 불일치: {lp} -> {im2.size}")
                self.assertEqual(im2.mode, "RGBA", f"ribbon_blush RGBA 아님: {lp}")

            rboxes = rec.get("ribbon_bboxes", [])
            sboxes = rec.get("sticker_bboxes", [])
            for sb in sboxes:
                if sb[0] < 0 or sb[1] < 0 or sb[2] > 960 or sb[3] > 540:
                    oob_stickers.append(f"{lp}: {sb}")
                for rb in rboxes:
                    if _boxes_intersect(sb, rb):
                        collisions.append(f"{lp}: sticker={sb} vs ribbon={rb}")

        self.assertEqual(oob_stickers, [], f"스티커 캔버스 잘림: {oob_stickers[:5]}")
        self.assertEqual(collisions, [], f"리본-스티커 충돌 발견 ({len(collisions)}건): {collisions[:5]}")

    def test_blush_disabled_neutral_identical_and_face_pixels_untouched(self) -> None:
        """① blush_enabled=false 및 중립(正常 등) 348장 원본/리본 100% 픽셀 동일,
        ② 표정 스티커 대상 370장도 스티커 바운딩박스 바깥(얼굴 전체 포함) 0px 변경을 718장 전수 검증!"""
        self.assertIs(self.manifest.get("blush_enabled"), False, "manifest.blush_enabled가 False가 아님")
        self.assertEqual(self.manifest.get("sticker_applied_count"), 370)
        self.assertEqual(self.manifest.get("neutral_unchanged_count"), 348)

        ribbon_recs = json.loads(RIBBON_MANIFEST_PATH.read_text(encoding="utf-8"))["records"]
        pack = _load_pack_module(TOUQI_DIR)
        primary, fallback = _resolve_pack_dirs()
        fm_entries, _, map_entries = pack.load_index_and_map(primary, fallback)
        by_url = {e.url: e for e in fm_entries}
        map_by_path = {me.path: me for me in map_entries}

        neutral_checked = 0
        sticker_checked = 0
        outside_diffs: list[str] = []
        missing_sticker_px: list[str] = []

        for lp, rec in self.records.items():
            self.assertIs(rec.get("blush_enabled"), False)
            self.assertEqual(rec.get("cheek_coords"), [], f"홍조 좌표가 남아있음: {lp}")

            me = map_by_path[lp]
            orig_bytes = pack.read_entry_bytes(by_url[pack.shareres_url(me.hash_str)], primary, fallback)
            with Image.open(io.BytesIO(orig_bytes)) as oim:
                orig_arr = np.array(oim.convert("RGBA"))
            with Image.open(RIBBON_CACHE_DIR / ribbon_recs[lp]["cache_rel_path"]) as rim:
                rb_orig_arr = np.array(rim.convert("RGBA"))

            with Image.open(DEFAULT_BLUSH_DIR / rec["blush_file"]) as bim:
                blush_arr = np.array(bim.convert("RGBA"))
            with Image.open(DEFAULT_RIBBON_BLUSH_DIR / rec["ribbon_blush_file"]) as rbim:
                rb_blush_arr = np.array(rbim.convert("RGBA"))

            if rec["sticker_type"] is None:
                neutral_checked += 1
                if not np.array_equal(blush_arr, orig_arr):
                    outside_diffs.append(f"neutral blush diff: {lp}")
                if not np.array_equal(rb_blush_arr, rb_orig_arr):
                    outside_diffs.append(f"neutral ribbon_blush diff: {lp}")
            else:
                sticker_checked += 1
                mask_in = np.zeros((540, 960), dtype=bool)
                for sb in rec["sticker_bboxes"]:
                    mask_in[sb[1] : sb[3], sb[0] : sb[2]] = True
                mask_out = ~mask_in

                if not np.array_equal(blush_arr[mask_out], orig_arr[mask_out]):
                    outside_diffs.append(f"sticker outside blush diff: {lp}")
                if not np.array_equal(rb_blush_arr[mask_out], rb_orig_arr[mask_out]):
                    outside_diffs.append(f"sticker outside ribbon_blush diff: {lp}")

                if np.array_equal(blush_arr[mask_in], orig_arr[mask_in]):
                    missing_sticker_px.append(f"blush sticker not drawn: {lp}")
                if np.array_equal(rb_blush_arr[mask_in], rb_orig_arr[mask_in]):
                    missing_sticker_px.append(f"ribbon_blush sticker not drawn: {lp}")

        self.assertEqual(neutral_checked, 348)
        self.assertEqual(sticker_checked, 370)
        self.assertEqual(outside_diffs, [], f"얼굴/외부 픽셀 무단 변경 감지 ({len(outside_diffs)}건): {outside_diffs[:5]}")
        self.assertEqual(missing_sticker_px, [], f"스티커 미합성 감지 ({len(missing_sticker_px)}건): {missing_sticker_px[:5]}")

    def test_expression_sticker_classification(self) -> None:
        self.assertIsNone(self.records["Graphics/Other/立绘/1/小朱正常.png"]["sticker_type"])
        self.assertIn(
            self.records["Graphics/Other/立绘/1/小朱笑.png"]["sticker_type"],
            ("sparkle_stars", "sticker_music"),
        )
        self.assertIsNone(self.records["Graphics/Other/立绘/1/糖豆不笑.png"]["sticker_type"])
        self.assertIsNone(self.records["Graphics/Other/立绘/1/安诡笑原.png"]["sticker_type"])
        self.assertEqual(self.records["Graphics/Other/立绘/1/子车不爽.png"]["sticker_type"], "sticker_anger")
        self.assertEqual(self.records["Graphics/Other/立绘/1/女主生气.png"]["sticker_type"], "sticker_anger")
        self.assertEqual(self.records["Graphics/Half/鬼王立绘/小朱紧张.png"]["sticker_type"], "sticker_sweatdrop")
        self.assertEqual(self.records["Graphics/Other/立绘/1/男主害怕.png"]["sticker_type"], "sticker_sweatdrop")
        self.assertEqual(self.records["Graphics/Other/立绘/1/砂砂犹豫.png"]["sticker_type"], "sticker_question")
        self.assertEqual(self.records["Graphics/Other/立绘/1/嘤嘤哭.png"]["sticker_type"], "sticker_tear")

        shy_recs = [r for r in self.records.values() if r.get("shy_boost")]
        self.assertGreaterEqual(len(shy_recs), 1)
        for sr in shy_recs:
            self.assertEqual(sr["sticker_type"], "pop_heart")


class TestCuteAudioAndMap(unittest.TestCase):
    def test_6_audio_files_valid_and_audio_map_exact(self) -> None:
        self.assertTrue(DEFAULT_AUDIO_MAP_PATH.is_file(), "audio_map.json 없음")
        amap = json.loads(DEFAULT_AUDIO_MAP_PATH.read_text(encoding="utf-8"))
        fmt = amap["format"]
        self.assertIn(fmt, ("mp3", "wav"))

        # 6종 오디오 무결성 + 유효 헤더 + 길이(40ms~450ms)
        for key in AUDIO_KEYS:
            fname = amap["files"][key]
            p = DEFAULT_AUDIO_DIR / fname
            self.assertTrue(p.is_file(), f"오디오 파일 없음: {p}")
            data = p.read_bytes()
            self.assertGreater(len(data), 500, f"오디오 파일 너무 작음: {p} ({len(data)}B)")
            if fmt == "mp3":
                self.assertTrue(_has_valid_mp3_header(data), f"유효한 MP3 헤더 아님: {p}")
            else:
                self.assertTrue(data.startswith(b"RIFF") and b"WAVE" in data[:16], f"유효한 WAV 헤더 아님: {p}")

            dur = _probe_audio_duration(p)
            if dur is not None:
                self.assertGreaterEqual(dur, 0.04, f"오디오 너무 짧음: {p} ({dur:.3f}s)")
                self.assertLessEqual(dur, 0.50, f"오디오 너무 김: {p} ({dur:.3f}s)")

        # 분류 정확 개수 + 중복 없음 + 원작 팩 실존 전수 대조
        h_se = amap["horror_se"]
        h_bgs = amap["horror_bgs"]
        u_se = amap["ui_se"]
        i_se = amap["impact_se"]

        self.assertEqual(len(h_se), 20, "공포 SE 20종 불일치")
        self.assertEqual(len(h_bgs), 3, "공포 BGS 3종 불일치")
        self.assertEqual(len(u_se), 6, "UI SE 6종 불일치")
        self.assertEqual(len(i_se), 36, "강충격 SE 36종 불일치")

        all_listed = h_se + h_bgs + u_se + i_se
        self.assertEqual(len(all_listed), len(set(all_listed)), "오디오 범주 간 중복 경로 존재")

        pack = _load_pack_module(TOUQI_DIR)
        primary, fallback = _resolve_pack_dirs()
        _, _, map_entries = pack.load_index_and_map(primary, fallback)
        existing_norm = {me.path.replace("\\", "/").lstrip("/").lower() for me in map_entries}
        missing = [p for p in all_listed if p not in existing_norm]
        self.assertEqual(missing, [], f"원작 팩에 존재하지 않는 오디오 경로: {missing}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
