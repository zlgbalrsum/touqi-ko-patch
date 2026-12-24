"""대사가 인물 그림에 묻히지 않는지, 대사 기록에서 띄어쓰기가 남는지, 이름표 글자가 칸 안에 있는지 시험해요. 게임 폴더는 건드리지 않아요.

    python -B mods/tests/test_dialogue_place.py

`TOUQI_KO_DIR` 에 원본 백업이 있으면 게임의 모든 대사로도 돌려요.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
MODS_DIR = Path(__file__).resolve().parent.parent
TR_DIR = MODS_DIR.parent / "translations"
sys.path[:0] = [str(MODS_DIR / "tests"), str(MODS_DIR), str(MODS_DIR.parent / "tools")]

import apply_translations as at  # noqa: E402
from materials import use_main_checkout  # noqa: E402

use_main_checkout()

PORTRAIT = "立绘/시험.png"
RIGHT_TAG = "0,0|1,80,395|0,0,0|0,1,0|0,|1,550,365"  # 이름표는 오른쪽, 글은 왼쪽 인물 옆(x=340)에서 시작


def _pic(slot: str, path: str, x: int, alpha: str = "255") -> list[str]:
    return [slot, path, "0", str(x), "0", "100", "100", alpha, "0", "20", "2", "0", "0", "0", "", "", ""]


def _place(stage: at.PortraitStage, text: str, a16: str) -> tuple[int, int, list[str]]:
    body, out, *_ = at._layout_op100("화자", text, a16, stage.free())
    on, tx, ty = out.split("|")[1].split(",") if out else ("0", "0", "0")
    return (260 + int(tx), 55 + int(ty), body.split("\\n")) if on == "1" else (260, 450, body.split("\\n"))


def test_text_stays_between_portraits() -> None:
    stage = at.PortraitStage({at.portrait_id(PORTRAIT): [360, 620]})
    long = "에이, 멀쩡하던 애가 큰 병을 앓고 제때 치료를 못 받아서 바보가 되는 일, 흔하잖아."
    stage.feed(400, _pic("15", PORTRAIT, -280))
    x, y, lines = _place(stage, long, RIGHT_TAG)
    assert x == 340, f"왼쪽 인물 위로 글이 당겨졌어요: x={x}"
    assert max(map(at._op100_line_width, lines)) + x <= 806 and y + (len(lines) - 1) * 39 + 26 <= 540

    stage.feed(400, _pic("11", "Half\\对话头像框.png", 700))  # 오른쪽에 초상화 틀까지 있으면 그 앞에서 끊어요
    x, y, lines = _place(stage, long, RIGHT_TAG)
    assert x == 340 and max(map(at._op100_line_width, lines)) + x <= 700 and y + (len(lines) - 1) * 39 + 26 <= 540

    stage = at.PortraitStage(stage.edges)  # 오른쪽 인물 앞에서 「나」 가 말할 때. 그림 경로는 변수로 와요
    stage.feed(215, ["46", PORTRAIT])
    stage.feed(400, _pic("15", "", 320, "0")[:11] + ["1", "46", "0", "", "", ""])
    assert stage.free() == (None, None), "아직 안 보이는 그림이에요"
    stage.feed(402, ["15", "46", "0", "280", "0", "100", "100", "255"])
    for text, count in (("「그러고 보니…… 자거보소는 어디 갔지?」", 2), (long, 3)):
        x, y, lines = _place(stage, text, "")
        assert len(lines) == count and x + max(map(at._op100_line_width, lines)) <= 640 and y + (count - 1) * 39 + 26 <= 540, (x, y, lines)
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


def test_every_line_of_the_game() -> None:
    originals = Path(os.environ.get("TOUQI_KO_DIR") or MODS_DIR.parent) / "backups" / "original"
    if not (originals / "filemap.bin").is_file():
        print("[SKIP] 원본 백업이 없어 전체 대사는 건너뛰었어요")
        return
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file

    ko: dict[str, str] = {}
    for f in (TR_DIR / "done").glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        ko |= {i["id"]: i["ko"] for i in (data if isinstance(data, list) else data["items"]) if i.get("ko")}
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
            body, out, *_ = at._layout_op100(a[0], text, a[16] if len(a) > 16 else "", stage.free())
            if re.sub(r"\s+", " ", body.replace("\\n", "")).strip() != re.sub(r"\s+", " ", text.replace("\\n", " ")).strip():
                bad.append(("붙은 말", body))
            if not a[0].strip():
                continue
            t = out.split("|")[1].split(",") if out else ["0"]
            x, y = (260 + int(t[1]), 55 + int(t[2])) if t[0] == "1" else (260, 450)
            lines = body.rstrip().split("\\n")
            left, right = stage.free()
            if left is not None and x < left - 8:
                bad.append(("왼쪽 인물", body))
            if right is not None and x + max(at._op100_line_width(ln.rstrip()) for ln in lines) > right + 96:
                bad.append(("오른쪽 인물", body))
            if y + (len(lines) - 1) * 39 + 26 > 540:
                bad.append(("화면 아래", body))
    assert count > 50000 and not bad, (count, len(bad), bad[:5])


def test_name_fits_in_its_tab() -> None:
    from PIL import Image
    from skins import build_skins

    class Seen(Exception):
        pass

    keep = build_skins._render_dialog_box
    # 이름은 이름표 자리에서 15px 아래에 26px 높이로 그려져요. 이름표 자리는 창 그림에서 y=5(전체 화면 그림은 365)예요
    for n, top in ((1, 5), (2, 5), (3, 365)):
        got: dict = {}

        def spy(*a: object, **kw: object) -> None:
            got.update(kw)
            raise Seen

        build_skins._render_dialog_box = spy
        try:
            build_skins._render_single_asset(f"Graphics/Half/对话框{n}.png", Image.new("RGBA", (960, 180)), "princess", {})
        except Seen:
            pass
        finally:
            build_skins._render_dialog_box = keep
        _, y0, _, y1 = got["tab_rect"]
        above, below = top + 15 - y0, y1 - (top + 15 + 26)
        assert below >= 8 and abs(above - below) <= 8, f"对话框{n}: 이름 위 {above}px, 아래 {below}px"


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
