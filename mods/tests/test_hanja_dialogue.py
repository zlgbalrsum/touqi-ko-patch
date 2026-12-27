"""두 이름 표기에서 대사 단서와 색상·줄바꿈이 남는지 확인해요."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build_hanja_delta as hanja
from apply_translations import _layout_op100
from make_batches import CTRL_RE


class DialogueReadings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = hanja._sorted_rules(hanja._apply_no_zh_flags(hanja.RAW_RULES))

    def test_named_relatives_and_titles(self):
        examples = [
            ("宋老头和卞丫头", "쑹 영감과 볜 씨네", "송 영감과 변 씨네"),
            ("木家姐妹", "무 씨 자매", "목 씨 자매"),
            ("陈家", "천 씨네", "진 씨네"),
            ("刘老七", "류 씨네 일곱째", "유 씨네 일곱째"),
            ("束兄妹", "수씨 남매", "속씨 남매"),
            ("姓白", "바이씨", "백씨"),
            ("姓孟", "멍씨", "맹씨"),
            ("姓莫", "모씨", "막씨"),
            ("姓梅", "메이씨", "매씨"),
            ("姓陈", "천씨", "진씨"),
            ("姓昊", "하오 씨", "호 씨"),
            ("苹花，蘋儿，芳蘋儿", "핑화, 핑얼, 팡핑얼", "평화, 빈아, 방빈아"),
            ("苹儿，蘋儿", "핑얼…… 핑얼", "평아…… 빈아"),
            ("“漠”字", '"모" 자', '"막" 자'),
            ("“莫”字", '"모" 자', '"막" 자'),
            ("哪个“feng”", '"펑"은', '"봉"은'),
            ("褚先生，褚毓君", "추 선생, 추위쥔", "저 선생, 저육군"),
            ("祝家瑜，祝家枰", "주자위와 주자핑", "축가유와 축가평"),
        ]
        for source, before, expected in examples:
            with self.subTest(source=source):
                self.assertEqual(hanja.convert_text(source, before, self.rules)[0], expected)

    def test_names_do_not_replace_unrelated_words(self):
        for text in ["위중하다", "멍이 들었다", "춤추어", "인류 씨앗", "추어탕", "장청"]:
            with self.subTest(text=text):
                self.assertEqual(hanja.convert_text("别的事", text, self.rules)[0], text)
        # 이름만 같고 한자가 다른 장 씨들은 서로 갈라요.
        for source, expected in [("蒋乘", "장승"), ("蒋呈", "장정"), ("蒋诚", "장성")]:
            with self.subTest(source=source):
                self.assertEqual(hanja.convert_text(source, "장청", self.rules)[0], expected)

    def test_surname_inside_a_colour_span(self):
        source = r"姓\c[255,0,0]严\c[192,192,192]\n"
        text = r"성이 \c[255,0,0]옌\c[192,192,192]씨인\n"
        actual = hanja.convert_text(source, text, self.rules)[0]
        self.assertEqual(actual, text.replace("옌", "엄"))
        self.assertEqual(CTRL_RE.findall(actual), CTRL_RE.findall(text))

    def test_installer_delta_has_clues_in_both_readings(self):
        # 실제 설치에 쓰는 사전에서도 같은 단서가 남아야 해요.
        delta = json.loads((ROOT / "translations/translations-hanja-delta.json").read_bytes())["items"]
        diary = delta["d_b2ae9d96977c5f49"]
        self.assertIn("'종'", diary)
        self.assertEqual(diary.count("'몽'"), 2)
        self.assertIn(r"\c[255,0,0]엄\c[192,192,192]", delta["d_03026b596af59978"])
        self.assertIn("목 씨 자매", delta["d_b978eb31934c5bdc"])
        self.assertIn("저육군", delta["d_ada1db9a860bacb2"])
        self.assertIn("축가유", delta["d_323851b7b2bac6cb"])
        self.assertIn("축가평", delta["d_b36f68a3aec9b67e"])
        self.assertIn("약초 향여", delta["d_5f095519fb4f7baf"])
        self.assertIn("평화", delta["d_a479ad652f016d06"])
        self.assertIn("평과), 평화, 평아…… 빈아…… 방빈아", delta["d_d9cb6ed60d9c5039"])
        # 두 글자 모두 '막'으로 읽지만 한쪽에만 삼수변이 붙어요.
        for key in ("d_0c9e121c6db72203", "d_bd75815f20ebd4ed"):
            self.assertIn('"막"', delta[key])
        self.assertIn("삼수변", delta["d_3b12626104dd143b"])
        for key in ("d_3b2b8b377cb61ca0", "d_031706e8372637a3", "d_2fbc9f5ea23cee15", "d_781c05bfb43bd50d"):
            with self.subTest(key=key):
                self.assertIn("추아", delta[key])
        record = delta["d_42e04ad33d9f8e1d"]
        self.assertIn(r"\n\n", record)
        self.assertTrue(record.endswith(r"\n"))

    def test_lines_fit_their_portrait_and_narration_positions(self):
        translations = ROOT / "translations"
        delta = json.loads((translations / "translations-hanja-delta.json").read_bytes())["items"]
        # 초상화 옆에 남은 칸과 중앙 해설은 기본 폭보다 좁아요.
        scenes = [
            ("0044", "d_1c7f87177836d3d9", "老二", "140,395", "1,550,365", (398, None)),
            ("0121", "d_241942f256bc1a2c", "", "-120,180", "0,0,0", (None, None)),
        ]
        for batch, key, speaker, pos, name_pos, space in scenes:
            path = translations / "done" / f"batch_{batch}.json"
            text = next(row["ko"] for row in json.loads(path.read_bytes())["items"] if row["id"] == key)
            position = f"0,0|1,{pos}|0,0,0|0,1,0|0,|{name_pos}"
            for body in {text, delta.get(key, text)}:
                with self.subTest(key=key):
                    laid_out = _layout_op100(speaker, body, position, space)[0]
                    self.assertLessEqual(len(laid_out.split(r"\n")), 3)
                    self.assertEqual(laid_out.replace(r"\n", "").replace(" ", ""),
                                     body.replace(r"\n", "").replace(" ", ""))


if __name__ == "__main__":
    unittest.main()
