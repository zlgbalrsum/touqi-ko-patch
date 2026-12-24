"""꼴 스킨의 틀을 시험해요. 게임은 켜지 않고, 게임 폴더와 세이브도 건드리지 않아요.

    python -B mods/tests/test_shapes.py

원본 백업(`TOUQI_KO_DIR` 또는 저장소의 `backups/original`)이 있으면 진짜 엔진 대본과 게임의 모든 대사로도 돌려요.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
os.environ["TOUQI_SHAPE_SAMPLES"] = "1"  # 설정 창에는 안 나오는 본보기까지 켜서 시험해요
HERE = Path(__file__).resolve().parent
MODS_DIR = HERE.parent
TR_DIR = MODS_DIR.parent / "translations"
sys.path[:0] = [str(HERE), str(MODS_DIR), str(MODS_DIR.parent / "tools")]
from materials import use_main_checkout  # noqa: E402

use_main_checkout()

from ingame import settings, xor_codec  # noqa: E402
from skins import shapes  # noqa: E402

ORIGINALS = Path(os.environ.get("TOUQI_KO_DIR") or MODS_DIR.parent) / "backups" / "original"
PALETTES = json.loads((MODS_DIR / "ingame" / "palettes.json").read_text(encoding="utf-8"))


def _run(script: str, more: dict[str, str] | None = None) -> dict | None:
    if not (ORIGINALS / "engine.cg").is_file():
        print("[SKIP] 원본 백업이 없어 진짜 엔진으로는 못 돌렸어요")
        return None
    with tempfile.TemporaryDirectory(prefix="touqi_shape_") as tmp:
        engine, runtime = Path(tmp) / "engine.js", Path(tmp) / "runtime.js"
        engine.write_text(xor_codec.decrypt_engine_cg((ORIGINALS / "engine.cg").read_bytes())[0], encoding="utf-8", newline="")
        runtime.write_text(settings.load_runtime_js(), encoding="utf-8")
        env = os.environ | {
            "REAL_ENGINE": str(engine), "ENGINE_HARNESS_RUNTIME": str(runtime), "FONT_ROOT": str(MODS_DIR / "assets" / "fonts"),
            "SHAPES": json.dumps(shapes.runtime_source(), ensure_ascii=False),
        } | (more or {})
        proc = subprocess.run(
            ["node", str(HERE / script)], capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=1800, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    assert proc.returncode == 0, f"{script} 실패:\n{proc.stdout[-2000:]}\n{proc.stderr[-6000:]}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_runtime_on_the_real_engine() -> None:
    got = _run("shape_suites.js")
    assert got is None or got["tests"] >= 18


def _all_lines() -> dict:
    import apply_translations as at
    from check_batches import load_speaker_glossary
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file

    ko: dict[str, str] = {}
    for f in (TR_DIR / "done").glob("*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        ko |= {i["id"]: i["ko"] for i in (data if isinstance(data, list) else data["items"]) if i.get("ko")}
    doc = OrgDat.from_bytes(extract_logical_file(GAME_BIN_PATH, ORIGINALS)[0])
    edges = at.load_portrait_edges(TR_DIR)
    lines: dict = {}
    names: set = set()
    for story in doc.stories:
        stage = at.PortraitStage(edges)
        for ev in story.events:
            a = ev.args
            stage.feed(ev.opcode, a)
            if ev.opcode != 100 or len(a) < 3 or at.dialogue_id(100, a[0], a[2]) not in ko:
                continue
            left, right = stage.free()
            body, out, *_ = at._layout_op100(a[0], ko[at.dialogue_id(100, a[0], a[2])], a[16] if len(a) > 16 else "", (left, right))
            t = out.split("|")[1].split(",") if out else ["0"]
            x, y = (260 + int(t[1]), 55 + int(t[2])) if t[0] == "1" else (260, 450)
            line = (body, x, y, 960 if right is None else right)
            lines[line] = max(lines.get(line, 0), left or 0)  # 왼쪽에 선 인물의 오른쪽 끝. 없으면 0
            names.add(a[0].strip())
    # 이름은 한자 원문이 아니라 화면에 보이는 한글로 봐요. 이름표가 저장소에 없으면 번역 폴더 원본에서 읽어요
    table = next((p for p in (TR_DIR / "glossary.json", ORIGINALS.parent.parent / "translations" / "glossary.json") if p.is_file()), None)
    if table:
        shown = load_speaker_glossary(table)
        names = {shown.get(n, n) for n in names}
    choices = {v for v in at.load_all_done(TR_DIR / "done")[1].values() if v.strip()}
    return {"lines": sorted((*line, left) for line, left in lines.items()), "names": sorted(n for n in names if n), "choices": sorted(choices)}


def test_every_line_of_the_game() -> None:
    """모든 대사를 자간 · 줄 간격 · 글자 폭을 바꿔 가며 놓아 봐요. 창을 넘거나 빠지는 글자가 없고, 원작 자리보다 왼쪽이나 왼쪽 인물 안으로 안 들어가야 해요."""
    if not (ORIGINALS / "filemap.bin").is_file():
        print("[SKIP] 원본 백업이 없어 전체 대사는 건너뛰었어요")
        return
    with tempfile.TemporaryDirectory(prefix="touqi_lines_") as tmp:
        path = Path(tmp) / "lines.json"
        path.write_text(json.dumps(_all_lines(), ensure_ascii=False), encoding="utf-8")
        got = _run("shape_suites.js", {"ALL_LINES": str(path)})
    print(f"  서로 다른 대사 {got['lines']:,}줄 × {got['runs']}가지 · 이름 {got['names']}개 · 선택지 {got['choices']}개 · 저절로 줄인 것 {got['squeezed']:,}번")
    assert got["lines"] > 40000 and got["runs"] == 9 + 6 * len(got["shapes"])
    print(f"  줄 사이가 글자보다 {got['air']} 넘게 안 벌어진 대사(글꼴을 따로 고름) {got['tight']} · 원작부터 왼쪽 인물 위에 놓인 해설 {got['over_person']}줄")
    # 원작 이야기가 인물 위에 겹쳐 놓은 해설만 인물 안에서 시작해요. 줄이 붙는 대사는 여기 적은 수보다 늘지 않아야 해요
    assert got["over_person"] == 11, got["over_person"]
    assert all(got["tight"][k] <= most for k, most in {"realga": 47, "realna": 0, "realda": 28}.items()), got["tight"]


def test_every_timed_choice_of_the_game() -> None:
    """원작 이야기의 제한 시간 선택지를 전부 원래 인자로 열어, 남은 시간 막대의 자리와 겹침을 봐요."""
    if not (ORIGINALS / "filemap.bin").is_file():
        print("[SKIP] 원본 백업이 없어 제한 시간 선택지는 건너뛰었어요")
        return
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file

    doc = OrgDat.from_bytes(extract_logical_file(GAME_BIN_PATH, ORIGINALS)[0])
    events = [
        (ev.opcode, list(ev.args)) for story in doc.stories for ev in story.events
        if ev.opcode in (1010, 1011) and len(ev.args) > 8 and (ev.args[5] or ev.args[6]) and ev.args[4] not in ("", "0")
    ]
    with tempfile.TemporaryDirectory(prefix="touqi_timed_") as tmp:
        path = Path(tmp) / "timed.json"
        path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
        got = _run("shape_suites.js", {"ALL_TIMED": str(path)})
    print(f"  제한 시간 선택지 {got['events']}건(이야기가 자리를 정한 것 {got['fixed']} · 스킨이 놓는 것 {got['free']}) × 꼴 {len(got['shapes'])}가지")
    assert (got["events"], got["fixed"], got["free"]) == (196, 190, 6), got


def test_original_is_the_default_and_samples_stay_hidden() -> None:
    options = {o["key"]: o for o in settings.schema()["options"]}
    assert options["shape"]["default"] == "original" and options["shape"]["values"][0]["value"] == "original"
    code = "import sys; sys.path.insert(0, sys.argv[1]); from skins import shapes; from ingame import settings; o = [x for x in settings.schema()['options'] if x['key'] == 'shape'][0]; print([v['value'] for v in o['values']], o.get('ready'), [s for s in shapes.usable()])"
    env = {k: v for k, v in os.environ.items() if k != "TOUQI_SHAPE_SAMPLES"}
    out = subprocess.run([sys.executable, "-B", "-c", code, str(MODS_DIR)], capture_output=True, text=True, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert "sample" not in out.stdout and "original" in out.stdout, out.stdout + out.stderr


def test_every_color_skin_fits_every_shape() -> None:
    """색 스킨을 하나 더하면 모든 꼴에 저절로 쓰여요. 그림을 다 굽고, 글자는 바탕에서 읽혀야 해요."""
    from PIL import Image

    src = shapes.runtime_source()
    assert src["shapes"]
    with tempfile.TemporaryDirectory(prefix="touqi_shape_") as tmp:
        shapes.build(Path(tmp))
        for sid, shape in src["shapes"].items():
            for pid in src["colors"]:
                for norm, file in shape["files"].items():
                    with Image.open(Path(tmp) / f"shape_{sid}" / pid / file["file"]) as im:
                        assert im.size == (file["w"] * shape["density"], file["h"] * shape["density"]), (sid, pid, norm)
    for pid, c in src["colors"].items():
        for ground in ("paper", "soft"):
            assert shapes.contrast(c["text"], c[ground]) >= 4.5, (pid, ground)


def test_deploy_only_what_can_be_picked() -> None:
    """임시 폴더에 깔아 봐요. 고를 수 있는 꼴의 그림과 2배 글꼴만 들어가고, 고를 꼴이 없으면 하나도 안 들어가요."""
    import shutil

    from ingame import patch_ingame_menu as pim

    with tempfile.TemporaryDirectory(prefix="touqi_shape_") as tmp:
        root = Path(tmp)
        mods, game = root / "mods", root / "game"
        (game / "Asset").mkdir(parents=True)
        shutil.copytree(MODS_DIR / "assets" / "fonts", mods / "assets" / "fonts")
        shapes.build(mods / "skins" / "cache")
        pim.deploy_loose_assets(root, game, mods)
        files = {f["file"] for f in shapes.runtime_source()["shapes"]["sample"]["files"].values()}
        for pid in shapes.runtime_source()["colors"]:
            assert {p.name for p in (game / "Asset" / "mod" / "shape_sample" / pid).glob("*")} == files, pid
        assert (game / "Asset" / "mod" / "fonts" / "notosanshd" / "52.xfi").is_file()
        os.environ.pop("TOUQI_SHAPE_SAMPLES")
        try:
            empty = root / "empty"
            (empty / "Asset").mkdir(parents=True)
            pim.deploy_loose_assets(root, empty, mods)
            if not shapes.usable():
                assert not list((empty / "Asset").rglob("shape_*")) and not list((empty / "Asset").rglob("notosanshd"))
        finally:
            os.environ["TOUQI_SHAPE_SAMPLES"] = "1"
        shutil.rmtree(mods / "skins" / "cache")  # 꼴 그림을 만든 적이 없는 PC(한패만 깐 사람)
        for name, sharp in (("plain", False), ("game", True)):  # 이미 꼴이 깔린 게임에 한패를 덮어 깔면 글꼴도 이어져요
            (root / name / "Asset").mkdir(parents=True, exist_ok=True)
            have = pim.deploy_loose_assets(root, root / name, mods)["compact_index"]["have"]
            assert (root / name / "Asset" / "mod" / "fonts" / "notosanshd").is_dir() == ("fonts/notosanshd" in have) == sharp, (name, have)


def test_wrong_skin_json_is_told_in_words() -> None:
    good = json.loads((MODS_DIR / "skins" / "sample" / "skin.json").read_text(encoding="utf-8"))
    shapes.check("sample", good)

    def broken(fn) -> None:
        data = copy.deepcopy(good)
        fn(data)
        try:
            shapes.check("sample", data)
        except ValueError as err:
            assert any("가" <= c <= "힣" for c in str(err)), err
        else:
            raise AssertionError("틀린 값을 그냥 지나쳤어요")

    broken(lambda d: d["text"].update(face="없는글꼴"))
    broken(lambda d: d.update(density=9))
    broken(lambda d: d["images"]["Graphics/Half/对话框0.png"].update(art="없는그림"))
    broken(lambda d: d["art"]["window"]["layers"][0].update(role="없는색"))
    broken(lambda d: d["dialog"].update(rihgt=800))


def test_same_art_at_two_places_gets_two_files() -> None:
    one = {"art": "a", "part": "menu", "at": [0, 0]}
    assert len({shapes._file_of(one), shapes._file_of(one | {"at": [3, 0]}), shapes._file_of(one | {"roles": {"paper": "soft"}})}) == 3


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
