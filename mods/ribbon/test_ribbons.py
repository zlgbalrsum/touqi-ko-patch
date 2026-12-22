"""頭七(두칠) V2 두칠 캐해 26종 + V1 파스텔 하위 호환 종합 자동 검증 테스트.

검증 항목:
1. V2 26종 크로마키 누끼 무결성 (잔여 네온그린 0px, 경계 초록 할로 0px, 내부 구멍 0, qa_cutouts_v2.png)
2. V1 4종 누끼 하위 호환 무결성
3. 전 캐릭터 718장 / 26종 캐해 매핑 100% 정확성 (fallback 0건, 26종 전원 사용, 오매칭 방지 규칙)
4. build_ribbon_overrides(style="auto"/"touqi") 계약 인터페이스, 캐시 즉시 재사용, 对话框.png 제외
5. 顺子正常 본체 머리 좌표 보정, 砂砂 여우귀 사이 좌표, 718장 상단 잘림 0건
6. 718장 전수 960x540 RGBA, 투명 배경 유지(리본 바깥 0px 무오염), 실제 리본 픽셀 변경, 포즈 클러스터 일관성
7. style="pastel" 하위 호환 동작 검증
8. qa_contact_sheet_v2.png 및 preview.html (60종 이상) 유효성 검증
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import io
import json
import math
import re
import time
import unittest
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODS_ROOT = Path(__file__).resolve().parent.parent
if str(MODS_ROOT) not in sys.path:
    sys.path.insert(0, str(MODS_ROOT))

from ribbon.build_ribbons import (
    DEFAULT_CACHE_DIR,
    DEFAULT_CONTACT_SHEET_V2_PATH,
    DEFAULT_PREVIEW_HTML_PATH,
    DEFAULT_STEAM_DIR,
    DEFAULT_TOUQI_DIR,
    V1_RIBBON_TYPE_TO_FILE,
    _is_v2_style,
    _load_pack_module,
    _normalize_style_key,
    _resolve_steam_data_dir,
    build_ribbon_overrides,
    composite_ribbons_on_sprite,
    estimate_placements,
)
from ribbon.config import RIBBON_V2_SPECS, resolve_v2_ribbon_id
from ribbon.cutout import (
    DEFAULT_CUTOUT_DIR,
    DEFAULT_CUTOUT_V2_DIR,
    DEFAULT_QA_PATH,
    DEFAULT_QA_V2_PATH,
    RIBBON_NAMES,
    RIBBON_V2_NAMES,
    ensure_cutouts,
)


class TestRibbonCutoutsV2AndV1(unittest.TestCase):
    def test_v2_26_cutouts_clean_no_holes_and_white_border_preserved(self) -> None:
        self.assertEqual(len(RIBBON_V2_NAMES), 26)
        self.assertTrue(DEFAULT_QA_V2_PATH.is_file(), f"qa_cutouts_v2.png 없음: {DEFAULT_QA_V2_PATH}")

        for name in RIBBON_V2_NAMES:
            p = DEFAULT_CUTOUT_V2_DIR / f"{name}.png"
            self.assertTrue(p.is_file(), f"V2 누끼 파일 없음: {p}")
            with Image.open(p) as im:
                self.assertEqual(im.mode, "RGBA", f"{name} RGBA 아님")
                arr = np.array(im)
            h, w, _ = arr.shape
            self.assertGreater(w, 250)
            self.assertGreater(h, 250)

            a = arr[:, :, 3]
            r = arr[:, :, 0].astype(np.int16)
            g = arr[:, :, 1].astype(np.int16)
            b = arr[:, :, 2].astype(np.int16)
            vis = a > 20

            # 1) 잔여 순수 네온 그린 0px
            neon_rem = int(np.sum(vis & (g > 140) & ((g - np.maximum(r, b)) > 45)))
            self.assertEqual(neon_rem, 0, f"V2 {name}에 잔여 네온 그린 {neon_rem}px")

            # 2) 외곽 경계 3.5px 초록 할로 0px
            dist = cv2.distanceTransform(vis.astype(np.uint8), cv2.DIST_L2, 5)
            edge_green = int(np.sum(vis & (dist <= 3.5) & (g > 130) & ((g - np.maximum(r, b)) > 35)))
            self.assertEqual(edge_green, 0, f"V2 {name} 경계 초록 할로 {edge_green}px")

            # 3) 내부에 뚫린 구멍이 없어야 함 (연두/올리브/청록/이끼색 100% 보존 검증)
            transparent = (a <= 20).astype(np.uint8)
            n_comp, labels = cv2.connectedComponents(transparent, connectivity=4)
            border_labels = (
                set(np.unique(labels[0, :]).tolist())
                | set(np.unique(labels[-1, :]).tolist())
                | set(np.unique(labels[:, 0]).tolist())
                | set(np.unique(labels[:, -1]).tolist())
            )
            border_labels.discard(0)
            internal_holes = (transparent > 0) & (~np.isin(labels, list(border_labels)))
            self.assertEqual(
                int(internal_holes.sum()),
                0,
                f"V2 {name} 내부에 구멍이 뚫림: {int(internal_holes.sum())}px",
            )

            # 4) 외곽 2~6px 구간에 미색/순백 스티커 외곽선이 선명히 보존됨 확인 (평균 밝기 높음)
            sticker_ring = (dist >= 2.0) & (dist <= 6.0) & (a > 220)
            self.assertTrue(np.any(sticker_ring), f"V2 {name} 스티커 외곽 링 없음")
            ring_luma = float(np.mean((r[sticker_ring] + g[sticker_ring] + b[sticker_ring]) / 3.0))
            self.assertGreater(ring_luma, 195.0, f"V2 {name} 흰 스티커 외곽선 훼손 의심 (평균 밝기={ring_luma:.1f})")

    def test_v1_4_cutouts_preserved(self) -> None:
        self.assertTrue(DEFAULT_QA_PATH.is_file())
        for name in RIBBON_NAMES:
            p = DEFAULT_CUTOUT_DIR / f"{name}.png"
            self.assertTrue(p.is_file(), f"V1 누끼 파일 없음: {p}")


class TestRibbonMappingV2(unittest.TestCase):
    def test_character_mapping_rules(self) -> None:
        cases = [
            # 糖豆 -> nohwe, 老怀保安 -> nohwe (安 오매칭 금지)
            ("Graphics/Other/立绘/1/糖豆正常.png", "nohwe"),
            ("Graphics/Other/立绘/1/老怀民国正常.png", "nohwe"),
            ("Graphics/Other/立绘/1/老怀正常保安.png", "nohwe"),
            # 莫医生/小莫/中学莫/小小莫/蘑菇 -> somo
            ("Graphics/Other/立绘/1/莫医生正常.png", "somo"),
            ("Graphics/Other/立绘/1/小莫正常.png", "somo"),
            ("Graphics/Other/立绘/1/中学莫正常.png", "somo"),
            ("Graphics/Other/立绘/1/小小莫正常.png", "somo"),
            ("Graphics/Other/立绘/1/蘑菇先生.png", "somo"),
            # 小小/少年 접두어 혼선 방지
            ("Graphics/Other/立绘/1/小小小朱正常.png", "soju"),
            ("Graphics/Other/立绘/1/小小朱正常.png", "soju"),
            ("Graphics/Other/立绘/1/少年朱正常.png", "soju"),
            ("Graphics/Other/立绘/1/假朱正常.png", "soju"),
            ("Graphics/Other/立绘/1/小小青城正常.png", "cheongseong"),
            ("Graphics/Other/立绘/1/小青城正常.png", "cheongseong"),
            ("Graphics/Other/立绘/1/少年安正常.png", "an_sister"),
            ("Graphics/Other/立绘/1/安正常原.png", "an_sister"),
            ("Graphics/Other/立绘/1/少年桉正常.png", "ahn_brother"),
            ("Graphics/Other/立绘/1/桉正常原.png", "ahn_brother"),
            ("Graphics/Other/立绘/1/少年缨正常.png", "aengaeng"),
            ("Graphics/Other/立绘/1/嘤嘤子车正常.png", "aengaeng"),
            # 子车 우선 / 刘井娘 우선 / 冲天辫 우선 / 保安 비오매칭
            ("Graphics/Other/立绘/1/子车男主紧张.png", "jache"),
            ("Graphics/Other/立绘/1/子车女主紧张.png", "jache"),
            ("Graphics/Other/立绘/1/主角用刘井娘正常.png", "jache"),
            ("Graphics/Other/立绘/1/刘井娘害怕.png", "jache"),
            ("Graphics/Other/立绘/1/袖袖正常保安.png", "jache"),
            ("Graphics/Other/立绘/1/主角用刘井正常.png", "yujeong"),
            ("Graphics/Other/立绘/1/刘井正常.png", "yujeong"),
            ("Graphics/Other/立绘/1/冲天辫小女孩子车版正常.png", "doll_lace_a5"),
            ("Graphics/Other/立绘/1/快快兔正常.png", "doll_lace_a5"),
            ("Graphics/Other/立绘/1/尖刺小丑.png", "doll_lace_a5"),
            # 기타 핵심 캐릭터 & A1~A5
            ("Graphics/Half/鬼王立绘/白无常正常.png", "bai_wuchang"),
            ("Graphics/Half/鬼王立绘/黑无常正常.png", "hei_wuchang"),
            ("Graphics/Other/立绘/1/男主正常.png", "protagonist"),
            ("Graphics/Other/立绘/1/女主正常.png", "protagonist"),
            ("Graphics/Other/立绘/1/顺子正常.png", "shunzi"),
            ("Graphics/Other/立绘/1/主编正常.png", "jubyeon"),
            ("Graphics/Other/立绘/1/狄姐正常.png", "di_senior"),
            ("Graphics/Other/立绘/1/砂砂正常.png", "sasa"),
            ("Graphics/Other/立绘/1/贝贝正常.png", "beibei"),
            ("Graphics/Other/立绘/1/毋颂正常.png", "wusong"),
            ("Graphics/Other/立绘/1/小芝正常.png", "xiaozhi"),
            ("Graphics/Other/立绘/1/戴米正常.png", "daimi"),
            ("Graphics/Other/立绘/1/木镜理正常.png", "fang_suying"),
            ("Graphics/Other/立绘/1/钟梦正常.png", "an_sister"),
            ("Graphics/Other/立绘/1/金姐正常.png", "office_a1"),
            ("Graphics/Other/资料/立绘/九九/1.png", "gugu"),
            ("Graphics/Other/资料/立绘/青城/3.png", "cheongseong"),
        ]
        for lpath, expected_rid in cases:
            rid, _, is_fb = resolve_v2_ribbon_id(lpath)
            self.assertEqual(rid, expected_rid, f"매핑 불일치: {lpath} -> {rid} (expected {expected_rid})")
            self.assertFalse(is_fb, f"예상치 못한 fallback: {lpath}")


class TestRibbonBuildV2AndCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.touqi_dir = DEFAULT_TOUQI_DIR
        cls.steam_dir = DEFAULT_STEAM_DIR
        cls.cache_dir = DEFAULT_CACHE_DIR
        cls.result_map = build_ribbon_overrides(
            cls.touqi_dir, cls.steam_dir, cls.cache_dir, style="auto"
        )
        cls.manifest = json.loads((cls.cache_dir / "manifest.json").read_text(encoding="utf-8"))

        pack = _load_pack_module(cls.touqi_dir)
        cls.pack = pack
        cls.primary = cls.touqi_dir / "backups" / "original"
        cls.fallback = _resolve_steam_data_dir(cls.steam_dir)
        fm_entries, _, map_entries = pack.load_index_and_map(cls.primary, cls.fallback)
        cls.by_url = {e.url: e for e in fm_entries}
        cls.map_by_path = {me.path: me for me in map_entries}

        cls.v2_aspects = {}
        for name in RIBBON_V2_NAMES:
            with Image.open(DEFAULT_CUTOUT_V2_DIR / f"{name}.png") as im:
                cls.v2_aspects[name] = im.height / im.width

    def test_v2_coverage_exclusions_and_zero_fallback(self) -> None:
        self.assertEqual(self.manifest["version"], "v2")
        self.assertEqual(len(self.result_map), 718)
        self.assertEqual(self.manifest["fallback_count"], 0, f"미분류 fallback 존재: {self.manifest['fallback_paths']}")
        self.assertEqual(set(self.manifest["ribbon_id_counts"].keys()), set(RIBBON_V2_SPECS.keys()))
        self.assertNotIn("Graphics/Half/鬼王立绘/对话框.png", self.result_map)

        cats = Counter()
        for p in self.result_map:
            if p.startswith("Graphics/Other/资料/立绘/"):
                cats["资料/立绘"] += 1
            elif p.startswith("Graphics/Other/立绘/"):
                cats["立绘"] += 1
            elif p.startswith("Graphics/Half/鬼王立绘/"):
                cats["鬼王立绘"] += 1
            elif p.startswith("Graphics/Half/Q版/"):
                cats["Q版"] += 1
        self.assertEqual(cats, Counter({"立绘": 618, "资料/立绘": 37, "鬼王立绘": 31, "Q版": 32}))

    def test_cache_fast_reuse_and_touqi_alias(self) -> None:
        t0 = time.perf_counter()
        again = build_ribbon_overrides(self.touqi_dir, self.steam_dir, self.cache_dir, style="touqi")
        elapsed = time.perf_counter() - t0
        self.assertEqual(set(again.keys()), set(self.result_map.keys()))
        self.assertLess(elapsed, 2.0, f"캐시 재사용 느림: {elapsed:.2f}s")

    def test_shunzi_head_override_and_special_placements(self) -> None:
        recs = self.manifest["records"]
        # 顺子正常/坏笑/威胁: 복화술 인형 머리(x~565)가 아니라 순자 본인 머리(x~464, y~122)
        for p in (
            "Graphics/Other/立绘/1/顺子正常.png",
            "Graphics/Other/立绘/1/顺子坏笑.png",
            "Graphics/Other/立绘/1/顺子威胁.png",
        ):
            r = recs[p]
            self.assertEqual(r["ribbon_id"], "shunzi")
            pl = r["placements"][0]
            self.assertGreaterEqual(pl["cx"], 400.0)
            self.assertLessEqual(pl["cx"], 490.0, f"순자 인형 머리에 올라감 의심: {p} cx={pl['cx']}")
            self.assertGreaterEqual(pl["cy"], 100.0)
            self.assertLessEqual(pl["cy"], 145.0)

        # 糖豆 -> nohwe, 莫医生 -> somo
        self.assertEqual(recs["Graphics/Other/立绘/1/糖豆正常.png"]["ribbon_id"], "nohwe")
        self.assertEqual(recs["Graphics/Other/立绘/1/莫医生正常.png"]["ribbon_id"], "somo")

        # 砂砂 -> 여우귀 사이 정수리
        sasa_pl = recs["Graphics/Other/立绘/1/砂砂正常.png"]["placements"][0]
        self.assertEqual(recs["Graphics/Other/立绘/1/砂砂正常.png"]["ribbon_id"], "sasa")
        self.assertGreaterEqual(sasa_pl["cx"], 450.0)
        self.assertLessEqual(sasa_pl["cx"], 495.0)

    def test_pose_cluster_consistency_and_no_top_clip(self) -> None:
        recs = self.manifest["records"]
        by_cluster: dict[str, list[tuple[str, list[dict]]]] = defaultdict(list)
        for lpath, rec in recs.items():
            by_cluster[rec["cluster_id"]].append((lpath, rec["placements"]))
            # 상단 잘림 0건 검증
            for pl in rec["placements"]:
                rw = pl["width"]
                rh = rw * self.v2_aspects[pl["ribbon_type"]]
                rad = math.radians(abs(pl["angle"]))
                rot_h = rw * math.sin(rad) + rh * math.cos(rad)
                self.assertGreaterEqual(pl["cy"] - rot_h * 0.5, -1.0, f"상단 잘림 감지: {lpath} {pl}")

        for cid, items in by_cluster.items():
            if len(items) < 2:
                continue
            ref_path, ref_pl = items[0]
            for other_path, other_pl in items[1:]:
                self.assertEqual(ref_pl, other_pl, f"포즈 클러스터 {cid} 불일치: {ref_path} vs {other_path}")

    def test_all_718_images_integrity_transparency_and_changes(self) -> None:
        records = self.manifest["records"]
        for lpath, out_path in self.result_map.items():
            self.assertTrue(out_path.is_file(), f"출력 PNG 없음: {out_path}")
            with Image.open(out_path) as mod_im:
                self.assertEqual(mod_im.size, (960, 540))
                self.assertEqual(mod_im.mode, "RGBA")
                mod_arr = np.array(mod_im)

            me = self.map_by_path[lpath]
            orig_bytes = self.pack.read_entry_bytes(
                self.by_url[self.pack.shareres_url(me.hash_str)], self.primary, self.fallback
            )
            with Image.open(io.BytesIO(orig_bytes)) as raw_o:
                orig_arr = np.array(raw_o.convert("RGBA"))

            diff_mask = np.any(orig_arr != mod_arr, axis=-1)
            changed_px = int(diff_mask.sum())
            self.assertGreater(changed_px, 250, f"리본 픽셀 변경 부족({changed_px}px): {lpath}")

            rec = records[lpath]
            allowed_mask = np.zeros((540, 960), dtype=bool)
            for pl in rec["placements"]:
                pad = int(pl["width"] * 1.15) + 20
                x0 = max(0, int(round(pl["cx"])) - pad)
                x1 = min(960, int(round(pl["cx"])) + pad)
                y0 = max(0, int(round(pl["cy"])) - pad)
                y1 = min(540, int(round(pl["cy"])) + pad)
                allowed_mask[y0:y1, x0:x1] = True

            outside_diff = int(np.sum(diff_mask & (~allowed_mask)))
            self.assertEqual(outside_diff, 0, f"리본 영역 바깥 픽셀 오염({outside_diff}px): {lpath}")

    def test_pastel_style_backward_compatibility(self) -> None:
        self.assertTrue(_is_v2_style("auto"))
        self.assertTrue(_is_v2_style("touqi"))
        self.assertEqual(_normalize_style_key("touqi"), "auto")
        self.assertFalse(_is_v2_style("pastel"))

        cut_v1 = ensure_cutouts(force=False)
        cut_imgs = {}
        aspects = {}
        for sk, fn in V1_RIBBON_TYPE_TO_FILE.items():
            with Image.open(cut_v1[fn]) as im:
                rgba = im.convert("RGBA")
            cut_imgs[sk] = rgba
            aspects[sk] = rgba.height / rgba.width

        me = self.map_by_path["Graphics/Other/立绘/1/女主正常.png"]
        orig_bytes = self.pack.read_entry_bytes(
            self.by_url[self.pack.shareres_url(me.hash_str)], self.primary, self.fallback
        )
        with Image.open(io.BytesIO(orig_bytes)) as raw_o:
            orig_im = raw_o.convert("RGBA")
        alpha = np.array(orig_im)[:, :, 3]
        pls = estimate_placements(alpha, False, "女主", "protagonist", "pastel", use_v2=False, cutout_aspects=aspects)
        self.assertEqual(pls[0].ribbon_type, "pink")
        out_im = composite_ribbons_on_sprite(orig_im, pls, cut_imgs, use_v2=False)
        self.assertEqual(out_im.size, (960, 540))
        self.assertGreater(int(np.any(np.array(orig_im) != np.array(out_im), axis=-1).sum()), 250)

    def test_qa_v2_artifacts_exist_and_valid(self) -> None:
        self.assertTrue(DEFAULT_CONTACT_SHEET_V2_PATH.is_file(), "qa_contact_sheet_v2.png 없음")
        with Image.open(DEFAULT_CONTACT_SHEET_V2_PATH) as qa_im:
            self.assertGreater(qa_im.width, 1000)
            self.assertGreater(qa_im.height, 2000)

        self.assertTrue(DEFAULT_PREVIEW_HTML_PATH.is_file(), "preview.html 없음")
        html_text = DEFAULT_PREVIEW_HTML_PATH.read_text(encoding="utf-8")
        m = re.search(r"const ITEMS = (\[.*?\]);", html_text, flags=re.S)
        self.assertIsNotNone(m)
        items = json.loads(m.group(1))
        self.assertGreaterEqual(len(items), 60)
        # V2 리본 ID가 미리보기에 들어있는지 확인
        rids = {it["ribbon"] for it in items}
        self.assertIn("soju", rids)
        self.assertIn("shunzi", rids)
        self.assertIn("nohwe", rids)


if __name__ == "__main__":
    unittest.main(verbosity=2)
