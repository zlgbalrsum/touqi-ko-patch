"""한 사람의 이름이 두 가지로 나오지 않아요. 한자 독음판의 글과 그림에 중국어 발음이 남지 않았는지 봐요.

  python -B mods/tests/test_one_name.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import re
from pathlib import Path
from unittest import SkipTest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(ROOT / "tools")]
import build_hanja_delta as names  # noqa: E402
from apply_translations import CUSTOM_UI_FIXED_SAME_LEN_HANJA, load_all_done  # noqa: E402
from materials import material, use_main_checkout  # noqa: E402

use_main_checkout()
MARK = re.compile(r"\\[a-zA-Z]+\[[^\]]*\]|\\n|\n")
CTRL = re.compile(r"\\[a-zA-Z]+\[[^\]]*\]|\\n")
# 이름과 글자가 같을 뿐인 말, 원문이 소리만 적은 이름(蒋cheng → 장청)과 별명은 빼요
COMMON = {"위안", "판이", "위중", "장청", "아디", "리안", "수수", "디디", "베이", "우화", "청얼"}
# 귀로는 같은데 적는 법만 갈리는 소리(쯔 · 즈, 쥬 · 주, 챠 · 차). 첫소리의 된소리와 ㅈ · ㅊ 뒤의 겹홀소리를 하나로 봐요
PLAIN = {1: 0, 4: 3, 8: 7, 10: 9, 13: 12}
SHORT = {2: 0, 3: 1, 6: 4, 7: 5, 12: 8, 17: 13}


def _hanja() -> dict[str, str]:
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    delta = json.loads((ROOT / "translations" / "translations-hanja-delta.json").read_text(encoding="utf-8"))["items"]
    return {**d, **c, **v, **delta}


def _ear(word: str) -> str:
    out = ""
    for ch in word:
        first, rest = divmod(ord(ch) - 0xAC00, 588)
        first = PLAIN.get(first, first)
        vowel, last = divmod(rest, 28)
        out += chr(0xAC00 + (first * 21 + (SHORT.get(vowel, vowel) if first in (12, 14) else vowel)) * 28 + last)
    return out


def _known() -> list[str]:
    return sorted({r.ko_pinyin for r in names.RAW_RULES if len(r.ko_pinyin) > 1 and r.ko_pinyin != r.ko_hanja and r.ko_pinyin not in COMMON
                   and r.kind in ("full_name", "given", "affix") and re.fullmatch("[가-힣]+", r.ko_pinyin)}, key=len, reverse=True)


def _by_ear() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for word in _known():
        out.setdefault(_ear(word), set()).add(word)
    return out


def _odd_spelling(text: str, by_ear: dict[str, set[str]]) -> str:
    """이름과 소리는 같은데 달리 적은 말. 없으면 빈 글이에요."""
    for word in re.findall("[가-힣]+", MARK.sub(" ", text)):
        for size in range(2, len(word) + 1):
            if word[:size] not in by_ear.get(_ear(word[:size]), {word[:size]}):
                return word[:size]
    return ""


def _pictures() -> list[tuple[str, str, str]]:
    """그림마다의 (이름, 중국어 발음판 글, 한자 독음판 글). 명세 없이 그린 그림은 render_name_images 의 글이에요."""
    import render_images
    import render_name_images as art

    out = []
    for name, spec in json.loads((ROOT / "translations" / "image-text.json").read_text(encoding="utf-8"))["images"].items():
        for text in spec["paras"] if spec["style"] == "pixel" else [b["text"] for b in spec["blocks"]]:
            out.append((name, text, render_images.to_hanja(text, spec.get("zh", ""))))
    out += [(row[0], row[1], row[2]) for row in art.PIXEL_NAMES]
    return out + [(name, row[4], row[5]) for row in art.LINES for name in row[0]]


def test_sign_up_form_fills_in_the_story_name() -> None:
    """가입 화면의 기본 이름은 그림이라 글과 따로 놀았어요. 독음판 그림이 있어야 해요."""
    assert {new for _, _, old, new, _ in CUSTOM_UI_FIXED_SAME_LEN_HANJA if old in ("离宇亭", "离雨婷", "阿宇", "阿雨")} == {"이우정", "아우"}
    import render_name_images as art

    made = {row[0]: row[2] for row in art.PIXEL_NAMES}
    assert {made[f"reg-preset-{who}-full.png"] for who in "mf"} == {"이우정"}
    assert {made[f"reg-preset-{who}-short.png"] for who in "mf"} == {"아우"}
    folder = ROOT / "images" / "hanja"
    if folder.is_dir():  # 그림은 저장소에 없어요. 묶음을 만드는 폴더에서는 꼭 있어야 해요
        wanted = set(made) | {name for row in art.LINES for name in row[0]} | {row[0] for row in art.REPAINT}
        assert not [n for n in sorted(wanted) if not (folder / n).is_file()], "tools/render_name_images.py 를 돌려 주세요"


def test_mokdamgyo_is_spelled_with_its_own_letters() -> None:
    assert _hanja()["d_9b447e4db8fa0926"].endswith("「목, 담, 교」")


def test_no_person_is_spelled_two_ways() -> None:
    left = re.compile("(?<![가-힣])(?:" + "|".join(_known()) + ")(?![가-힣]{3})")
    bad = {}
    for key, text in _hanja().items():
        hit = left.search(CTRL.sub(" ", text))
        if hit:
            bad[key] = hit.group()
    assert not bad, bad


def _source() -> dict[str, str]:
    src = material("translations/input")
    if not src.is_dir():
        raise SkipTest("원문 묶음이 없어요")
    return {i["id"]: i["text"] for f in src.glob("batch_*.json") for i in json.loads(f.read_text(encoding="utf-8"))["items"]}


def test_pictures_spell_names_like_the_talk() -> None:
    """그림에 쓴 이름도 규칙표와 같아요. 표기가 조금 다른 이름(단쯔 · 단즈)과 독음판에 남은 중국어 발음을 찾아요."""
    by_ear, bad = _by_ear(), {}
    left = re.compile("(?<![가-힣])(?:" + "|".join(_known()) + ")(?![가-힣]{3})")
    for name, sound, hanja in _pictures():
        if odd := _odd_spelling(sound, by_ear):
            bad[f"{name} 중국어 발음판"] = odd
        kept = left.search(MARK.sub(" ", hanja))
        if odd := kept.group() if kept else _odd_spelling(hanja, by_ear):
            bad[f"{name} 한자 독음판"] = odd
    assert not bad, bad


def test_talk_has_no_near_spelling() -> None:
    by_ear = _by_ear()
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    said = {**d, **c, **v}
    bad = {key: odd for texts in (said, _hanja()) for key, text in texts.items() if (odd := _odd_spelling(text, by_ear))}
    assert not bad, bad


def test_every_changed_picture_has_a_hanja_copy() -> None:
    folder = ROOT / "images" / "hanja"
    if not folder.is_dir():
        raise SkipTest("그림이 없는 작업 사본이에요")
    lost = sorted({name for name, sound, hanja in _pictures() if sound != hanja and not (folder / name).is_file()})
    assert not lost, f"tools/render_images.py 를 돌려 주세요: {lost}"


def test_single_letters_of_a_name_follow_the_edition() -> None:
    """【晓】 · “萍” 처럼 한 글자만 묶어 적은 이름은 위의 두 글자 검사가 못 봐요."""
    book = json.loads((HERE / "name_sounds.json").read_text(encoding="utf-8"))
    text = _hanja()
    left: dict[str, list[str]] = {}
    for key, zh in _source().items():
        said = set(re.findall("[【“\"'‘「]([가-힣]{1,2})[】”\"'’」]", text.get(key, "")))
        for ch in re.findall("[【“‘「]([\u4e00-\u9fff])[】”’」]", MARK.sub("", zh)):
            for word in said:
                if ch in book["sounds"].get(word, "") and f"{ch} {word}" not in book["same"]:
                    left.setdefault(f"{ch} {word}", []).append(key)
    assert not left, left


def test_no_name_keeps_its_chinese_sound() -> None:
    """규칙표에 없는 이름도 잡아요. 원문 글자를 그대로 소리 낸 말이 한자 독음판에 있으면 이름이 빠진 거예요."""
    book = json.loads((HERE / "name_sounds.json").read_text(encoding="utf-8"))
    sounds: dict[str, list[str]] = {}
    for sound, letters in book["sounds"].items():
        for ch in letters:
            sounds.setdefault(ch, []).append(sound)
    known, text, left = set(book["stay"]) | set(book["same"]), _hanja(), {}
    for key, zh in _source().items():
        starts = {w[:n] for w in re.findall("[가-힣]+", MARK.sub("", text.get(key, ""))) for n in range(1, len(w) + 1)}
        for run in re.findall("[\u4e00-\u9fff]+", MARK.sub("", zh)):
            for at in range(len(run)):
                said = [""]
                for size, ch in enumerate(run[at:at + 4], 1):
                    said = [w for a in said for b in sounds.get(ch, ()) if (w := a + b) in starts]
                    for w in said:
                        if size > 1 and f"{run[at:at + size]} {w}" not in known:
                            left[f"{run[at:at + size]} {w}"] = key
    assert not left, left


def test_place_names_follow_the_edition() -> None:
    """저장 칸의 장소 이름에 든 사람 이름도 한자 독음판에서 바뀌어요."""
    said = {r.ko_pinyin for r in names.RAW_RULES if r.kind != "homophone" and len(r.ko_pinyin) > 1 and r.ko_pinyin != r.ko_hanja and r.ko_pinyin not in COMMON}
    rows = json.loads((ROOT / "translations" / "story-names.json").read_text(encoding="utf-8"))["names"]
    left = [r["ko"] for r in rows if any(re.search("(?<![가-힣])" + re.escape(w), r.get("ko_hanja", r["ko"])) for w in said)]
    assert not left, left


def test_both_editions_use_one_sound() -> None:
    """중국어 발음판에 한자 독음이 섞이지 않아요(원링 · 문령처럼)."""
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    said, bad = {**d, **c, **v}, {}
    rules = [(r, re.compile("(?<![가-힣])" + r.ko_hanja + "(?!》|부|산하|유기|문화|미디어)")) for r in names.RAW_RULES if r.kind in ("full_name", "given", "affix")
             and r.ko_hanja != r.ko_pinyin and re.fullmatch("[가-힣]{2,}", r.ko_hanja)]
    for key, zh in _source().items():
        for r, pat in rules:
            if any(g in zh for g in r.zh_gates) and not any(x in zh for x in r.zh_exclude):
                for m in pat.finditer(MARK.sub("", said.get(key, ""))):
                    if not MARK.sub("", said[key]).startswith(r.ko_pinyin, m.start()):
                        bad[key] = m.group()
    assert not bad, bad


def test_calling_people_and_showing_the_staff_card() -> None:
    """한자가 없는 이름은 두 판 모두 발음대로 읽고, 물건은 그림과 같은 이름으로 불러요."""
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    pinyin, hanja = {**d, **c, **v}, _hanja()
    for data in (pinyin, hanja):
        text = "\n".join(data.values())
        assert "왕교명" not in text and text.count("왕차오밍") == 3
        assert "신분패" not in text and "사원증 꺼내기" in text
        for key in ("d_1f7f21222914d730", "d_b26f4cd8a8565a7e"):
            assert data[key].startswith(r"\t[46]\t[31] 씨,") and "사원증" in data[key]
    assert "저 「기기」는요," in hanja["d_30ff3c64ca8ebc46"]
    assert "저, 치치는요." in pinyin["d_30ff3c64ca8ebc46"]
    assert any("패패 형" in t for t in hanja.values())
    assert any("진사라는 강시몰이꾼" in t for t in hanja.values())
    notes = json.loads((ROOT / "translations" / "companion-notes.json").read_text(encoding="utf-8"))
    badge = next(t for t in notes["terms"] if t["zh"] == "身份牌")
    assert badge["ko"] == badge["ko_hanja"] == "사원증"


def test_family_names_follow_the_person() -> None:
    """백령의 집안은 「백 가문」, 방숙영의 집안은 「방 가문」 이에요."""
    text = "\n".join(_hanja().values())
    for old in ("바이 가문", "팡 가문", "바이웨광", "롄 선배", "류 선생", "화이 아우", "잉잉", "미위안산"):
        assert old not in text, old


def test_delta_is_what_the_rules_make() -> None:
    zh = _source()
    d, c, v, _ = load_all_done(ROOT / "translations" / "done")
    rules = names._sorted_rules(names._apply_no_zh_flags(names.RAW_RULES))
    want = {}
    for key, ko in {**d, **c, **v}.items():
        if key in zh:
            new = names.convert_text(zh[key] + names.IMPLIED_ZH.get(key, ""), ko, rules)[0]
            if new != ko:
                want[key] = new
    assert want == json.loads((ROOT / "translations" / "translations-hanja-delta.json").read_text(encoding="utf-8"))["items"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("[PASS]", name)
            except SkipTest as e:
                print("[SKIP]", name, e)
