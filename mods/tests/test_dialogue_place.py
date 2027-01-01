"""대사가 인물 그림에 묻히지 않는지, 대사 기록에서 띄어쓰기가 남는지, 이름표 글자가 칸 안에 있는지 시험해요. 게임 폴더는 건드리지 않아요.

    python -B mods/tests/test_dialogue_place.py

`TOUQI_KO_DIR` 에 원본 백업이 있으면 게임의 모든 대사로도 돌려요.
"""

from __future__ import annotations

import json
import os
import re
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
TR_DIR = MODS_DIR.parent / "translations"
sys.path[:0] = [str(MODS_DIR / "tests"), str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import apply_translations as at  # noqa: E402
from materials import material, use_main_checkout  # noqa: E402

use_main_checkout()

PORTRAIT = "立绘/시험.png"
RIGHT_TAG = "0,0|1,80,395|0,0,0|0,1,0|0,|1,550,365"  # 이름표는 오른쪽, 글은 왼쪽 인물 옆(x=340)에서 시작


def _pic(slot: str, path: str, x: int, alpha: str = "255") -> list[str]:
    return [slot, path, "0", str(x), "0", "100", "100", alpha, "0", "20", "2", "0", "0", "0", "", "", ""]


def _wide(line: str) -> int:
    return at._op100_line_width(line.rstrip())


def _place(stage: at.PortraitStage, text: str, a16: str) -> tuple[int, int, list[str]]:
    body, out, *_ = at._layout_op100("화자", text, a16, stage.free(), stage.round_frame())
    on, tx, ty = out.split("|")[1].split(",") if out else ("0", "0", "0")
    return (260 + int(tx), 55 + int(ty), body.split("\\n")) if on == "1" else (260, 450, body.split("\\n"))


def test_text_stays_between_portraits() -> None:
    stage = at.PortraitStage({at.portrait_id(PORTRAIT): [360, 620]})
    long = "에이, 멀쩡하던 애가 큰 병을 앓고 제때 치료를 못 받아서 바보가 되는 일, 흔하잖아."
    stage.feed(400, _pic("15", PORTRAIT, -280))
    x, y, lines = _place(stage, long, RIGHT_TAG)
    assert x == 340, f"왼쪽 인물 위로 글이 당겨졌어요: x={x}"
    assert max(map(_wide, lines)) + x <= 806 and y + (len(lines) - 1) * 39 + 26 <= 540

    stage.feed(400, _pic("11", "Half\\对话头像框.png", 700))  # 오른쪽에 초상화 틀까지 있으면 그 앞에서 끊어요
    x, y, lines = _place(stage, long, RIGHT_TAG)
    assert x == 340 and max(map(_wide, lines)) + x <= 700 and y + (len(lines) - 1) * 39 + 26 <= 540

    # 네 줄이 될 말은 틀을 비켜 가요. 동그라미가 가리는 첫 줄만 짧게, 나머지는 창 끝까지 써요
    wordy = "어젯밤에도 저한테 글쎄 이 미치광이 얘기를 물으셨잖아요……\\n혹시 아는 사이신가요?"
    x, y, lines = _place(stage, wordy, RIGHT_TAG)
    widths = [at._op100_line_width(ln.rstrip()) for ln in lines]
    assert stage.round_frame() == 700 and len(lines) == 3 and x + widths[0] <= 708 and x + max(widths) <= 806, (x, y, lines)

    stage.feed(400, _pic("16", PORTRAIT, 350))  # 틀 뒤에 인물도 서 있으면 다음 줄도 넓히지 않아요
    assert stage.free() == (340, 700) and stage.round_frame() is None

    stage = at.PortraitStage(stage.edges)  # 오른쪽 인물 앞에서 「나」 가 말할 때. 그림 경로는 변수로 와요
    stage.feed(215, ["46", PORTRAIT])
    stage.feed(400, _pic("15", "", 320, "0")[:11] + ["1", "46", "0", "", "", ""])
    assert stage.free() == (None, None), "아직 안 보이는 그림이에요"
    stage.feed(402, ["15", "46", "0", "280", "0", "100", "100", "255"])
    for text, count in (("「그러고 보니…… 자거보소는 어디 갔지?」", 2), (long, 3)):
        x, y, lines = _place(stage, text, "")
        assert len(lines) == count and x + max(map(_wide, lines)) <= 640 and y + (count - 1) * 39 + 26 <= 540, (x, y, lines)
    stage.feed(401, ["15", "", ""])
    assert stage.free() == (None, None)


def test_every_branch_is_remembered() -> None:
    """남자 · 여자 주인공처럼 갈래마다 다른 그림이 서면, 둘 다 비켜 가요."""
    man, woman = "立绘/남.png", "立绘/여.png"
    stage = at.PortraitStage({at.portrait_id(man): [340, 600], at.portrait_id(woman): [380, 600]})
    stage.feed(200, [])
    stage.feed(400, _pic("15", man, 280))
    stage.feed(211, [])
    assert stage.free() == (None, None), "앞쪽 갈래의 그림은 뒤쪽 갈래에 없어요"
    stage.feed(400, _pic("15", woman, 280))
    stage.feed(201, [])
    assert stage.free() == (None, 620)
    stage.feed(101, ["가", "나"])  # 선택지 하나에서만 지우면, 지나온 뒤에는 서 있을 수도 있어요
    stage.feed(108, ["0"])
    stage.feed(401, ["15"])
    stage.feed(108, ["1"])
    assert stage.free() == (None, 620)
    stage.feed(102, [])
    assert stage.free() == (None, 620) and not stage.forks


def test_backlog_keeps_spaces() -> None:
    stage = at.PortraitStage({})
    for text in ("제때\\n치료를 못 받아서", "한 줄로는 다 안 들어가는 아주 긴 말이라서 도중에 줄을 바꿔야 하는 대사예요. 그렇지요?", "하나.\\n\\n둘"):
        body = at._layout_op100("화자", text, RIGHT_TAG, stage.free())[0]
        # 엔진의 대사 기록은 줄바꿈 표시를 그냥 지워요
        assert " ".join(body.replace("\\n", "").split()) == " ".join(text.replace("\\n", " ").split()), body
    assert at._op100_keep_spaces(["가나", "다라"], "가나다라") == "가나\\n다라", "낱말 안에서 끊긴 자리에는 빈칸을 넣지 않아요"


def test_widths_are_the_ones_the_game_draws() -> None:
    """엔진은 글꼴 표($26.xfi)의 폭만큼 다음 글자를 밀어요. 빈칸도 표의 값(13)이에요."""
    for folder in ("built-size24", "built-size26"):
        raw = (material("fonts") / folder / "Fusion Pixel monospaced$26.xfi").read_bytes()
        table = {}
        for n in range(struct.unpack_from("<i", raw, 16)[0]):
            _, width, high = struct.unpack_from("<iii", raw, 20 + 14 * n)
            table[raw[32 + 14 * n : 34 + 14 * n].decode("utf-16-le", "replace")] = width if width > 0 else high
        said = {ch for part in at.load_all_done(TR_DIR / "done")[:3] for text in part.values() for ch in text} | set("".join(_hanja().values()))
        wrong = {ch: (at._op100_char_width(ch), table[ch]) for ch in said if ch in table and at._op100_char_width(ch) != table[ch]}
        assert table[" "] == 13 and len(said) > 1000 and not wrong, wrong


def test_every_line_of_the_game() -> None:
    originals = Path(os.environ.get("TOUQI_KO_DIR") or MODS_DIR.parent) / "backups" / "original"
    if not (originals / "filemap.bin").is_file():
        print("[SKIP] 원본 백업이 없어 전체 대사는 건너뛰었어요")
        return
    for mode in ("pinyin", "hanja"):
        _every_line(originals, mode)


CHOICE_ROOM = 380  # 원작 선택지 그림(选项框A.png)의 붉은 칸 안쪽. 가운데에 놓아서 양 끝이 함께 넘어요


def _hanja() -> dict[str, str]:
    return json.loads((TR_DIR / "translations-hanja-delta.json").read_text(encoding="utf-8"))["items"]


def test_choices_stay_inside_the_original_box() -> None:
    choices = {i["id"]: i["ko"] for f in (TR_DIR / "done").glob("*.json") for i in json.loads(f.read_text(encoding="utf-8")).get("items", []) if i["id"].startswith("c_")}
    both = [*choices.values(), *(v for k, v in _hanja().items() if k.startswith("c_"))]
    wide = {t: w for t in both if (w := at._op100_line_width(t)) > CHOICE_ROOM}
    assert len(choices) == 294 and not wide, wide

    # 편의에서 [신중] 표시를 켜면 글이 길어져요. 표시가 붙은 뒤에도 칸 안이어야 해요
    originals = Path(os.environ.get("TOUQI_KO_DIR") or MODS_DIR.parent) / "backups" / "original"
    if not (originals / "filemap.bin").is_file():
        return
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file
    from qol import patch_qol

    doc = OrgDat.from_bytes(extract_logical_file(GAME_BIN_PATH, originals)[0])
    for table in (choices, {**choices, **_hanja()}):
        for story in (doc.get_story_by_id(sid) for sid, _ in patch_qol.CAUTION_TARGETS):
            for ev in story.events:
                if ev.opcode in (101, 1010, 1011):
                    ev.args[:] = [table.get(at.choice_id(a), a) if a else a for a in ev.args]
    patch_qol._apply_caution_hints(doc)
    marked = {t for sid, ei in patch_qol.CAUTION_TARGETS for t in doc.get_story_by_id(sid).events[ei].args if "[신중]" in t or "[주의" in t}
    wide = {t: w for t in marked if (w := at._op100_line_width(t)) > CHOICE_ROOM}
    assert len(marked) > 15 and not wide, (len(marked), wide)


def _every_line(originals: Path, mode: str) -> None:
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file

    ko: dict[str, str] = {}
    for f in (TR_DIR / "done").glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        ko |= {i["id"]: i["ko"] for i in (data if isinstance(data, list) else data["items"]) if i.get("ko")}
    if mode == "hanja":
        ko |= _hanja()
    doc = OrgDat.from_bytes(extract_logical_file(GAME_BIN_PATH, originals)[0])
    edges = at.load_portrait_edges(TR_DIR)
    count, bad = 0, []
    for story in doc.stories:
        stage = at.PortraitStage(edges)
        for ev in story.events:
            a = ev.args
            stage.feed(ev.opcode, a)
            if ev.opcode != 100 or len(a) < 3 or at.dialogue_id(100, a[0], a[2]) not in ko:
                continue
            count += 1
            text = ko[at.dialogue_id(100, a[0], a[2])]
            body, out, *_ = at._layout_op100(a[0], text, a[16] if len(a) > 16 else "", stage.free(), stage.round_frame())
            if re.sub(r"\s+", " ", body.replace("\\n", "")).strip() != re.sub(r"\s+", " ", text.replace("\\n", " ")).strip():
                bad.append(("붙은 말", body))
            t = out.split("|")[1].split(",") if out else ["0"]
            x, y = (260 + int(t[1]), 55 + int(t[2])) if t[0] == "1" else (260, 450)
            lines = re.sub(r"(?:\\n|\s)+$", "", body).split("\\n")
            widths = [_wide(ln) for ln in lines]
            if x < 0 or x + max(widths) > 945:
                bad.append(("화면 옆", body))
            if y < 540 and y + (len(lines) - 1) * 39 + 26 > 540:
                bad.append(("화면 아래", body))
            if not a[0].strip():
                continue
            left, right = stage.free()
            if left is not None and x < left - 8:
                bad.append(("왼쪽 인물", body))
            # 동그란 틀은 첫 줄 높이에만 걸려요. 서 있는 인물은 모든 줄이 비켜 가요
            reach = widths[:1] if stage.round_frame() else widths
            if right is not None and y >= 395 and x < 540 and x + max(reach) > right + 8:
                bad.append(("오른쪽 인물", body))
            if stage.round_frame() and 395 <= y <= 430 and x < 540 and x + widths[0] > right + 8:
                bad.append(("초상화 틀을 지나간 첫 줄", body))
            if y >= 395 and x < 540 and len(lines) > 3:
                bad.append(("이름표를 덮는 네 줄", body))
            if y >= 395 and x < 540 and x + max(widths) > 806:
                bad.append(("창 오른쪽", body))
    assert count > 50000 and not bad, (count, len(bad), bad[:5])


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
