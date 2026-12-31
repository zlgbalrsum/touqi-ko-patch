"""꼴 스킨의 틀을 시험해요. 게임은 켜지 않고, 게임 폴더와 세이브도 건드리지 않아요.

    python -B mods/tests/test_shapes.py
    python -B mods/tests/test_shapes.py --require-originals  # 실제 엔진이 필요한 시험을 건너뛰면 끝값 2예요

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
from unittest import SkipTest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MODS_DIR = HERE.parent
sys.path[:0] = [str(HERE), str(MODS_DIR), str(MODS_DIR.parent / "tools")]
from materials import material, use_main_checkout  # noqa: E402

use_main_checkout()

from ingame import settings, xor_codec  # noqa: E402
from skins import shapes  # noqa: E402

MATERIAL_ROOT = Path(os.environ.get("TOUQI_KO_DIR") or MODS_DIR.parent)
ORIGINALS = MATERIAL_ROOT / "backups" / "original"
TR_DIR = material("translations")  # 사본에서 고친 번역으로 줄바꿈을 검증해요.
PALETTES = json.loads((MODS_DIR / "ingame" / "palettes.json").read_text(encoding="utf-8"))


def _require_originals(*files: str) -> None:
    missing = [name for name in ("engine.cg", *files) if not (ORIGINALS / name).is_file()]
    if missing:
        raise SkipTest(f"원본 백업에서 {', '.join(missing)} 자료를 찾지 못했어요")


def _run(script: str, more: dict[str, str] | None = None) -> dict:
    _require_originals()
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


def test_dialog_plan_without_game() -> None:
    from node_suite import run_node_suite

    assert run_node_suite(HERE / "dialog_plan_suites.js")["ok"]


def test_preview_keeps_thumbnail_scale_and_skips_empty_parts() -> None:
    import numpy as np
    from PIL import Image
    from unittest.mock import patch

    import preview_shapes as preview

    painter = object.__new__(preview.Painter)
    painter.k = 1
    item = {"k": "sprite", "url": "__shot", "x": 3, "y": 4, "sx": 0.5, "sy": 0.25, "a": 0.3}
    painter.data = {"test": {"save": {"parts": [item, {**item, "clip": [0, 5, 0, 0]}]}}}
    canvas = np.zeros((8, 8, 3), dtype=np.float32)
    painter.put(canvas, Image.new("RGBA", (2, 2), "white"), 1, 1, 0, 1)
    assert not canvas.any()
    with patch.object(painter, "put") as put:
        painter.draw("test", "save")
        assert put.call_count == 1 and put.call_args.args[2:] == (3, 4, 0.5, 0.25, 0.3)


def test_materials_use_the_checkout_not_the_current_directory() -> None:
    """다른 폴더에서 시험해도 작업 사본 옆의 상대 경로를 따라가고 잘못된 표시는 무시해요."""
    from types import SimpleNamespace
    from unittest.mock import patch

    import materials

    with tempfile.TemporaryDirectory(prefix="touqi_material_") as tmp:
        main, work = Path(tmp) / "main", Path(tmp) / "work"
        info = main / ".git" / "worktrees" / "one"
        work.mkdir()
        info.mkdir(parents=True)
        (main / "backups").mkdir()
        (main / "backups" / "manifest.json").write_text("{}", encoding="utf-8")
        for marker, expected in ((f"gitdir: {info}", str(main)), (f"gitdir: {os.path.relpath(info, work)}", str(main)),
                                 ("gitdir: 짧음", None), ("잘못된 표시", None)):
            (work / ".git").write_text(marker, encoding="utf-8")
            # 윈도우에서 환경 전체를 되쓰면 값이 빈 Git 설정이 사라져요. 이 도구가 보는 환경만 흉내 내요.
            fake = SimpleNamespace(environ={})
            with patch.object(materials, "ROOT", work), patch.object(materials, "os", fake):
                materials.use_main_checkout()
                assert fake.environ.get("TOUQI_KO_DIR") == expected
                fake.environ["TOUQI_KO_DIR"] = "직접 지정"
                materials.use_main_checkout()
                assert fake.environ["TOUQI_KO_DIR"] == "직접 지정"


def test_runtime_on_the_real_engine() -> None:
    got = _run("shape_suites.js")
    assert got["tests"] >= 18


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
            body, out, *_ = at._layout_op100(a[0], ko[at.dialogue_id(100, a[0], a[2])], a[16] if len(a) > 16 else "", (left, right), stage.round_frame())
            t = out.split("|")[1].split(",") if out else ["0"]
            x, y = (260 + int(t[1]), 55 + int(t[2])) if t[0] == "1" else (260, 450)
            line = (body, x, y, 960 if right is None else right)
            lines[line] = max(lines.get(line, 0), left or 0)  # 왼쪽에 선 인물의 오른쪽 끝. 없으면 0
            names.add(a[0].strip())
    # 한글 이름표와 이야기 본문은 같은 작업 폴더의 자료를 써요.
    shown_names = set()
    for filename in ("glossary.json", "glossary-hanja.json"):
        table = material("translations/" + filename)
        if not table.is_file():
            raise SkipTest(f"{filename} 자료가 없어 두 가지 이름 표기를 함께 볼 수 없어요")
        shown = load_speaker_glossary(table)
        shown_names.update(shown.get(n, n) for n in names)
    choices = {v for v in at.load_all_done(TR_DIR / "done")[1].values() if v.strip()}
    return {"lines": sorted((*line, left) for line, left in lines.items()), "names": sorted(n for n in shown_names if n), "choices": sorted(choices)}


def test_every_line_of_the_game() -> None:
    """모든 대사를 자간 · 줄 간격 · 글자 폭을 바꿔 가며 놓아 봐요. 창을 넘거나 빠지는 글자가 없고, 원작 자리보다 왼쪽이나 왼쪽 인물 안으로 안 들어가야 해요."""
    _require_originals("filemap.bin")
    with tempfile.TemporaryDirectory(prefix="touqi_lines_") as tmp:
        path = Path(tmp) / "lines.json"
        path.write_text(json.dumps(_all_lines(), ensure_ascii=False), encoding="utf-8")
        got = _run("shape_suites.js", {"ALL_LINES": str(path)})
    print(f"  서로 다른 대사 {got['lines']:,}줄 × {got['runs']}가지 · 이름 {got['names']}개 · 선택지 {got['choices']}개 · 저절로 줄인 것 {got['squeezed']:,}번")
    assert got["lines"] > 40000 and got["runs"] == 9 + 6 * len(got["shapes"]) and got["shapes"] == ["maedan"]
    print(f"  줄 사이가 글자보다 {got['air']} 넘게 안 벌어진 대사(글꼴을 따로 고름) {got['tight']} · 원작부터 왼쪽 인물 위에 놓인 해설 {got['over_person']}줄")
    # 원작 이야기가 인물 위에 겹쳐 놓은 해설만 인물 안에서 시작해요. 줄이 붙는 대사는 여기 적은 수보다 늘지 않아야 해요
    assert got["over_person"] == 11, got["over_person"]
    assert all(got["tight"][k] <= most for k, most in {"maedan": 27}.items()), got["tight"]


def _face_file(folder: Path) -> tuple[Path, list[str]]:
    """글꼴 모음의 표에 글자마다의 폭을 더한 파일. 화면 글꼴로 넘어가는 글자의 폭은 조선굴림에서 읽어요."""
    from fontTools.ttLib import TTFont
    from ingame import screen_font as sf

    info = sf.faces_table()
    wide: dict[str, float] = {}
    for path in (sf.CHOSUNGU, sf.FACES / "faces.ttf"):
        font = TTFont(path)
        metrics, per = font["hmtx"], font["head"].unitsPerEm
        wide |= {chr(c): metrics[g][0] / per for c, g in font.getBestCmap().items() if c <= 0xFFFF}
    lacks = "".join(chr(c) for c in sorted(sf._drawable() - sf.characters(sf.CHOSUNGU.read_bytes())) if c > 32)
    out = folder / "faces.json"
    out.write_text(json.dumps({"info": {**info, "lacks": lacks}, "wide": wide}, ensure_ascii=False), encoding="utf-8")
    return out, list(info["map"])


def test_every_line_in_every_collected_face() -> None:
    """모음 글꼴 아홉으로 모든 대사 · 이름 · 선택지를 스킨과 원작에 놓아 봐요. 칸을 넘거나 줄이 겹치면 안 돼요."""
    _require_originals("filemap.bin")
    with tempfile.TemporaryDirectory(prefix="touqi_faces_") as tmp:
        path = Path(tmp) / "lines.json"
        path.write_text(json.dumps(_all_lines(), ensure_ascii=False), encoding="utf-8")
        table, ids = _face_file(Path(tmp))
        for font in ids:
            got = _run("shape_suites.js", {"ALL_LINES": str(path), "FACES": str(table), "FACE_IDS": font})
            print(f"  {font}: 대사 {got['lines']:,}줄 × 4가지 · 저절로 줄인 것 {got['faces'][font]['shrunk']:,} · 도트로 메운 글자 {got['faces'][font]['dots']:,}")
            assert got["lines"] > 40000


def test_every_timed_choice_of_the_game() -> None:
    """한패의 선택지 번역을 적용한 뒤 시간 막대와 단추의 자리와 겹침을 봐요."""
    _require_originals("filemap.bin")
    import apply_translations as at
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file

    doc = OrgDat.from_bytes(extract_logical_file(GAME_BIN_PATH, ORIGINALS)[0])
    choices = at.load_all_done(TR_DIR / "done")[1]
    if not choices:
        raise SkipTest("한글 선택지 자료를 찾지 못했어요")
    at.apply_maps_to_orgdat(doc, {}, {}, choices, {})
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


def test_original_is_the_default() -> None:
    options = {o["key"]: o for o in settings.schema()["options"]}
    assert options["shape"]["default"] == "original" and options["shape"]["values"][0]["value"] == "original"
    assert [v["value"] for v in options["shape"]["values"]] == ["original", "maedan"] and list(shapes.usable()) == ["maedan"]


def test_menu_hit_areas_do_not_overlap() -> None:
    """쪽지·띠·돌아가기의 투명한 가장자리까지 확인해요. 조작 설명을 가리켜도 저장 위로 내려오면 안 돼요."""
    from skins import screens

    shape = shapes.load(strict=True)["maedan"]
    x, y, *_ = screens.MENU_BACK
    names = (*screens.MENU, ("菜单返回", "菜单返回", "돌아가기", x, y))
    boxes = {}
    for plain, hover, label, x, y in names:
        for name in (plain, hover):
            info = shape["images"][f"Graphics/Button/{name}.png"]
            dx, dy = info.get("at", (0, 0))
            w, h = shape["art"][info["art"]]["size"]
            a, b = x + dx, y + dy
            box = (a, b, a + w, b + h)
            assert 0 <= a < a + w <= 960 and 0 <= b < b + h <= 540, (label, box)
            assert boxes.setdefault(label, box) == box, (label, "가리키면 누르는 자리가 바뀌어요")
    assert len(boxes) == 10
    for label, (a, b, c, d) in boxes.items():
        for other, (e, f, g, h) in boxes.items():
            if other != label:
                assert c <= e or g <= a or d <= f or h <= b, (label, other, "누르는 자리가 겹쳐요")


def test_every_color_skin_fits_every_shape() -> None:
    """색 스킨을 하나 더하면 모든 꼴에 저절로 쓰여요. 그림을 다 굽고, 글자는 바탕에서 읽혀야 해요."""
    from PIL import Image

    src = shapes.runtime_source()
    assert src["shapes"]
    with tempfile.TemporaryDirectory(prefix="touqi_shape_") as tmp:
        shapes.build(Path(tmp))
        for sid, shape in src["shapes"].items():
            for pid in (c for c in src["colors"] if c != "original"):  # 원작 색으로는 꼴을 안 써요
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
        files = {f["file"] for f in shapes.runtime_source()["shapes"]["maedan"]["files"].values()}
        for pid in (c for c in shapes.runtime_source()["colors"] if c != "original"):
            assert {p.name for p in (game / "Asset" / "mod" / "shape_maedan" / pid).glob("*")} == files, pid
        assert (game / "Asset" / "mod" / "fonts" / "notoserifhd" / "52.xfi").is_file()
        empty = root / "empty"
        (empty / "Asset").mkdir(parents=True)
        assert "shape_maedan" in pim.deploy_loose_assets(root, empty, mods)["compact_index"]["have"]
        before = {p: p.stat().st_size for p in (empty / "Asset" / "mod").glob("shape_*/*/*.png")}
        assert before
        font = empty / "Asset" / "mod" / "fonts" / "notoserifhd" / "52.xfi"
        font.rename(root / "saved.xfi")
        (mods / "skins" / "cache").rename(root / "cache")
        pim.deploy_loose_assets(root, empty, mods)
        assert font.read_bytes() == (root / "saved.xfi").read_bytes()
        assert all(p.stat().st_size == size for p, size in before.items())
        if (mods / "skins" / "cache").exists():
            (mods / "skins" / "cache").rename(root / "cache")  # 꼴 그림을 만든 적이 없는 PC(한패만 깐 사람)
        for name, sharp in (("plain", False), ("game", True)):  # 이미 꼴이 깔린 게임에 한패를 덮어 깔면 글꼴도 이어져요
            (root / name / "Asset").mkdir(parents=True, exist_ok=True)
            have = pim.deploy_loose_assets(root, root / name, mods)["compact_index"]["have"]
            assert (root / name / "Asset" / "mod" / "fonts" / "notoserifhd").is_dir() == ("fonts/notoserifhd" in have) == sharp, (name, have)


def test_wrong_skin_json_is_told_in_words() -> None:
    good = json.loads((MODS_DIR / "skins" / "maedan" / "skin.json").read_text(encoding="utf-8"))
    shapes.check("maedan", good)

    def broken(fn) -> None:
        data = copy.deepcopy(good)
        fn(data)
        try:
            shapes.check("maedan", data)
        except ValueError as err:
            assert any("가" <= c <= "힣" for c in str(err)), err
        else:
            raise AssertionError("틀린 값을 그냥 지나쳤어요")

    broken(lambda d: d["text"].update(face="없는글꼴"))
    broken(lambda d: d.update(density=9))
    broken(lambda d: d.update(density=True))
    broken(lambda d: d.update(name=["잘못된 이름"]))
    broken(lambda d: d.update(order=10**400))
    broken(lambda d: d["text"].update(spacing="2"))
    broken(lambda d: d["dialog"].update(shift=[float("inf"), 0]))
    broken(lambda d: d["choice"].update(gap=False))
    broken(lambda d: d["art"]["band"]["layers"].append(
        {"draw": "gradient", "role": "paper", "rect": [0, 0, 2, 2], "dir": "top"}))
    broken(lambda d: d["art"]["band"]["layers"].append(
        {"draw": "gradient", "role": "paper", "rect": [0, 0, 2, 2], "to": [1]}))
    broken(lambda d: d["images"]["Graphics/Half/对话框0.png"].update(art="없는그림"))
    broken(lambda d: d["art"]["band"]["layers"][0].update(role="없는색"))
    broken(lambda d: d["dialog"].update(rihgt=800))


def test_same_art_at_two_places_gets_two_files() -> None:
    one = {"art": "a", "part": "menu", "at": [0, 0]}
    assert len({shapes._file_of(one), shapes._file_of(one | {"at": [3, 0]}), shapes._file_of(one | {"roles": {"paper": "soft"}})}) == 3


def test_load_handles_bom_and_isolates_broken_json() -> None:
    """T3: UTF-8 BOM skin.json 은 정상으로 읽고, 깨진 skin.json 하나는 경고만 남기고 건너뛰어 전체 불러오기를 깨지 않아요."""
    import contextlib
    import io

    # 실제 저장소의 skin.json 은 엄격 검사를 모두 통과해야 해요
    assert shapes.load(strict=True)
    good = json.loads((MODS_DIR / "skins" / "maedan" / "skin.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="touqi_shape_bom_") as tmp:
        root = Path(tmp)
        (root / "goodbom").mkdir()
        (root / "goodbom" / "skin.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(good, ensure_ascii=False).encode("utf-8"))
        (root / "brokenjson").mkdir()
        (root / "brokenjson" / "skin.json").write_text("{ broken", encoding="utf-8")
        (root / "badschema").mkdir()
        (root / "badschema" / "skin.json").write_text(json.dumps({"name": "틀림", "status": "ready", "density": 9}), encoding="utf-8")
        (root / "nondict").mkdir()
        (root / "nondict" / "skin.json").write_text("[1, 2, 3]", encoding="utf-8")
        (root / "badbytes").mkdir()
        (root / "badbytes" / "skin.json").write_bytes(b"\xff\xfe\x00")
        (root / "badorder").mkdir()
        (root / "badorder" / "skin.json").write_text(json.dumps({**good, "order": "3"}, ensure_ascii=False), encoding="utf-8")
        (root / "nullorder").mkdir()
        (root / "nullorder" / "skin.json").write_text(json.dumps({**good, "order": None}, ensure_ascii=False), encoding="utf-8")
        (root / "boolorder").mkdir()
        (root / "boolorder" / "skin.json").write_text(json.dumps({**good, "order": True}, ensure_ascii=False), encoding="utf-8")
        (root / "hugeorder").mkdir()
        (root / "hugeorder" / "skin.json").write_text(json.dumps({**good, "order": 10**400}), encoding="utf-8")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            loaded = shapes.load(root)
        assert list(loaded) == ["goodbom"], loaded
        warn = err.getvalue()
        for bad in ("brokenjson", "badschema", "nondict", "badbytes", "badorder", "nullorder", "boolorder", "hugeorder"):
            assert bad in warn, (bad, warn)
        try:
            shapes.load(root, strict=True)
            raise AssertionError("strict=True 는 깨진 skin.json 에서 멈춰야 해요")
        except (OSError, ValueError, TypeError):
            pass


def _small_skin(root: Path, name: str, role: str = "text") -> None:
    data = {"name": "시험", "status": "ready", "density": 1,
            "art": {"box": {"size": [8, 8], "layers": [{"draw": "box", "role": role, "rect": [0, 0, 8, 8]}]}},
            "images": {"Graphics/Test.png": {"art": "box", "part": "dialog"}}}
    (root / name).mkdir(parents=True, exist_ok=True)
    (root / name / "skin.json").write_text(json.dumps(data), encoding="utf-8")


def test_rebuilds_empty_images_and_broken_stamps() -> None:
    """그림이나 완성 표시가 비어 있거나 깨졌으면 그 색을 다시 만들어요."""
    with tempfile.TemporaryDirectory(prefix="touqi_shape_stamp_") as tmp:
        root, cache = Path(tmp) / "skins", Path(tmp) / "cache"
        _small_skin(root, "good")
        image = next(iter(shapes.build(cache, root=root)["good"].values()))
        stamp = image.with_name("made.txt")
        before = image.read_bytes(), stamp.read_bytes()
        assert all(before)
        corrupt = bytearray(before[0])
        corrupt[len(corrupt) // 2] ^= 1
        for path, bad in ((image, b""), (image, b"BAD PNG"), (image, corrupt), (stamp, b"\xff")):
            path.write_bytes(bad)
            assert not shapes.verified_cache(cache, root)
            assert path.read_bytes() == bad, "확인만 할 때는 그림을 새로 만들지 않아요"
            assert "good" in shapes.build(cache, root=root)
            assert (image.read_bytes(), stamp.read_bytes()) == before
        stamp.rename(Path(tmp) / "saved-marker")
        stamp.mkdir()
        assert "good" in shapes.build(cache, root=root) and stamp.is_file()


def _two_palettes() -> list[dict]:
    """지금 색은 하나뿐이라, 색 묶음 시험에서는 같은 색을 이름만 바꿔 둘로 써요."""
    one = shapes._palettes()[0]
    return [one, {**one, "id": "second"}]


def test_only_current_complete_colors_can_be_installed() -> None:
    """더 이상 쓰지 않는 색과 그리는 동안 재료가 바뀐 꼴은 설치에 섞지 않아요."""
    import contextlib
    import io
    from unittest.mock import patch

    with tempfile.TemporaryDirectory(prefix="touqi_shape_late_") as tmp:
        root, cache = Path(tmp) / "skins", Path(tmp) / "cache"
        _small_skin(root, "good")
        palettes = _two_palettes()
        with patch.object(shapes, "_palettes", return_value=palettes):
            shapes.build(cache, root)
            assert len(shapes.verified_cache(cache, root)["good"]) == 2
        with patch.object(shapes, "_palettes", return_value=palettes[:1]):
            kept = shapes.verified_cache(cache, root)["good"]
            assert len(kept) == 1 and next(iter(kept.values())).parent.name == palettes[0]["id"]
        real = shapes.mix

        def changed(*args, **kwargs):
            result = real(*args, **kwargs)
            _small_skin(root, "good", "muted")
            return result

        _small_skin(root, "good", "paper")
        with patch.object(shapes, "mix", changed), contextlib.redirect_stderr(io.StringIO()):
            assert not shapes.build(cache, root)
        assert not shapes.verified_cache(cache, root)
        assert shapes.build(cache, root) == shapes.verified_cache(cache, root)


def test_palette_swap_failure_keeps_every_previous_color() -> None:
    """처음 설치 실패 시 일부 색만 남지 않고, 갱신 실패 시 이전 색 묶음을 지켜요."""
    import contextlib
    import io
    from unittest.mock import patch

    with tempfile.TemporaryDirectory(prefix="touqi_shape_swap_") as tmp, patch.object(shapes, "_palettes", return_value=_two_palettes()):
        root, cache = Path(tmp) / "skins", Path(tmp) / "cache"
        _small_skin(root, "aaa")
        _small_skin(root, "zzz")
        target = cache / "shape_aaa"
        rename = Path.rename

        def snapshot():
            return {p.relative_to(target): p.read_bytes() for p in target.rglob("*") if p.is_file()}

        def blocked(src, dst):
            if ".tmp." in str(src.relative_to(cache)) and Path(dst) == failed_at:
                raise PermissionError("이 색은 잠겨 있어요")
            return rename(src, dst)

        for fresh in (True, False):
            if not fresh:
                shapes.build(cache, root=root)
                _small_skin(root, "aaa", "paper")
            before = snapshot()
            failed_at = target if fresh else target / shapes._palettes()[1]["id"]
            with patch.object(Path, "rename", blocked), contextlib.redirect_stderr(io.StringIO()):
                made = shapes.build(cache, root=root)
            assert list(made) == ["zzz"]
            assert target.exists() != fresh
            assert snapshot() == before
            assert not list(cache.glob(".shape_*"))
        assert "aaa" in shapes.build(cache, root=root) and snapshot() != before


def _cover_png() -> bytes:
    """게임 표지 자리에 넣을 시험 그림. 진짜 게임 그림은 시험 자료에 넣지 않아요."""
    import io

    import numpy as np
    from PIL import Image

    y, x = np.mgrid[0:540, 0:960]
    px = np.zeros((540, 960, 3), np.uint8)
    px[..., 0] = np.where((x // 20 + y // 20) % 2, 230, 10)
    out = io.BytesIO()
    Image.fromarray(px).save(out, "PNG")
    return out.getvalue()


def test_game_pictures_are_read_from_the_game_and_have_a_stand_in() -> None:
    """게임 그림 겹: 읽히면 그 그림, 못 읽으면 else. 게임 그림이 바뀌면 다시 굽고, 게임을 못 보는 자리에서는 만들어 둔 것을 믿어요."""
    from PIL import Image

    with tempfile.TemporaryDirectory(prefix="touqi_shape_game_") as tmp:
        root, cache = Path(tmp) / "skins", Path(tmp) / "cache"
        _small_skin(root, "good")
        skin = root / "good" / "skin.json"
        data = json.loads(skin.read_text(encoding="utf-8"))
        layer = {"draw": "game", "pic": "incense", "file": "hole.png", "rect": [0, 0, 8, 8], "at": [0, 0, 8, 10],
                 "else": [{"draw": "box", "role": "accent", "rect": [0, 0, 8, 8]}]}
        data["art"]["box"]["layers"].append(layer)
        skin.write_text(json.dumps(data), encoding="utf-8")
        (root / "good" / "art").mkdir()
        Image.new("L", (8, 8), 255).save(root / "good" / "art" / "hole.png")

        def middle() -> tuple[int, ...]:
            return Image.open(next(iter(shapes.verified_cache(cache, root)["good"].values()))).getpixel((4, 4))

        accent = shapes._rgb(shapes.colors(shapes._palettes()[0])["accent"])
        shapes.build(cache, root)
        assert middle()[:3] == accent
        shapes.build(cache, root, game=lambda _path: None)
        assert middle()[:3] == accent
        shapes.build(cache, root, game=lambda _path: _cover_png())
        drawn = middle()
        assert drawn[:3] != accent, drawn
        shapes.build(cache, root)  # 게임을 못 보는 자리
        assert middle() == drawn
        shapes.build(cache, root, game=lambda _path: None)  # 게임 그림을 못 읽게 됐으면 대신 그릴 것으로
        assert middle()[:3] == accent
        for bad in ({"pic": "없는그림"}, {"at": [0, 0]}, {"else": [layer]}):
            data["art"]["box"]["layers"][-1] = {**layer, **bad}
            try:
                shapes.check("good", data)
            except ValueError:
                continue
            raise AssertionError(f"틀린 게임 그림 겹을 받았어요: {bad}")


def test_no_game_picture_is_stored() -> None:
    """저장소에는 가림판(회색)만 있어요. 게임 그림은 이름으로만 적혀요."""
    from PIL import Image

    folder = MODS_DIR / "skins" / "maedan"
    for fp in [*folder.glob("art/*.png"), *folder.glob("theme/*.png")]:
        with Image.open(fp) as im:
            assert im.mode == "L", fp.name
    shape = shapes.load(strict=True)["maedan"]
    games = [layer for art in shape["art"].values() for layer in art["layers"] if layer["draw"] == "game"]
    assert games and all(name == "title" or any("else" in one for one in games) for name in {g["pic"] for g in games})


def test_build_is_atomic_and_isolates_corrupt_shape() -> None:
    """깨진 PNG 가 있는 꼴은 반쯤 찬 폴더를 남기지 않고 건너뛰며, 뒤 순서의 멀쩡한 꼴은 정상으로 구워요."""
    import contextlib
    import io
    import shutil
    import zlib
    from unittest.mock import patch

    from PIL import Image

    good = json.loads((MODS_DIR / "skins" / "maedan" / "skin.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="touqi_shape_atomic_") as tmp:
        root = Path(tmp) / "skins"
        cache = Path(tmp) / "cache"
        shutil.copytree(MODS_DIR / "skins" / "maedan", root / "aaabad")
        shutil.copytree(MODS_DIR / "skins" / "maedan", root / "zzzgood")
        for sid, order in (("aaabad", 1), ("zzzgood", 2)):
            (root / sid / "skin.json").write_text(json.dumps({**good, "status": "ready", "order": order}, ensure_ascii=False), encoding="utf-8")
        # aaabad 의 art PNG 를 실제로 깨뜨려 UnidentifiedImageError(OSError) 를 유발해요
        png = next((root / "aaabad" / "art").glob("*.png"))
        png.write_bytes(b"NOT_A_VALID_PNG_IMAGE")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            made = shapes.build(cache, root=root)
        assert "aaabad" not in made and "zzzgood" in made, list(made)
        assert "aaabad" in err.getvalue(), err.getvalue()
        assert not (cache / "shape_aaabad").exists(), "실패한 꼴의 반쯤 찬 폴더가 남으면 안 돼요"
        assert not list(cache.glob(".shape_*")), f"임시 폴더가 남았어요: {list(cache.glob('.shape_*'))}"
        assert (cache / "shape_zzzgood" / "meok" / "made.txt").is_file()

        # 읽다가 멈춘 PNG 도 손상된 그림 한 장으로만 처리해요.
        for error in (SyntaxError(), EOFError(), zlib.error(), Image.DecompressionBombError()):
            with patch.object(Image, "open", side_effect=error), contextlib.redirect_stderr(io.StringIO()):
                assert list(shapes.build(cache, root=root)) == ["zzzgood"]

        # 기존 멀쩡한 캐시가 있는 상태에서 뒤늦게 art PNG 가 깨져도 기존 캐시와 새 파일이 섞이지 않아요
        ok_png = next((root / "zzzgood" / "art").glob("*.png"))
        old_stamp = (cache / "shape_zzzgood" / "meok" / "made.txt").read_text(encoding="ascii")
        ok_png.write_bytes(b"CORRUPTED_LATER")
        err2 = io.StringIO()
        with contextlib.redirect_stderr(err2):
            made2 = shapes.build(cache, root=root)
        assert "zzzgood" not in made2 and "zzzgood" in err2.getvalue()
        assert (cache / "shape_zzzgood" / "meok" / "made.txt").read_text(encoding="ascii") == old_stamp
        assert not list(cache.glob(".shape_*"))


def test_loose_cache_survives_missing_pil_or_value_error() -> None:
    """T4: skin_* 캐시가 이미 있어 continue 로 넘어온 뒤에도 PIL/numpy 부재 · ValueError 로 적용이 멈추지 않아요."""
    import mod_manager

    with tempfile.TemporaryDirectory(prefix="touqi_shape_nopil_") as tmp:
        root = Path(tmp)
        skins = root / "skins" / "cache"
        for theme in mod_manager.VALID_THEMES[1:]:
            (skins / theme).mkdir(parents=True, exist_ok=True)
            (skins / theme / "cache_manifest.json").write_text('{"schema_version": 9, "overrides": {}}', encoding="utf-8")

        # 1) PIL/numpy 가 아예 없는 환경에서 _ensure_ingame_loose_caches 실행: 예외 없이 안내 로그 + 빈 폴더 미생성
        code = (
            "import sys\n"
            "from pathlib import Path\n"
            "for m in ('PIL', 'numpy'): sys.modules[m] = None\n"
            f"sys.path[:0] = [{str(MODS_DIR)!r}, {str(MODS_DIR.parent / 'tools')!r}]\n"
            "import mod_manager as mm\n"
            "logs = []\n"
            f"mm._ensure_ingame_loose_caches(touqi_dir=Path({str(root)!r}), resolved_game=Path({str(root)!r}), skins_cache_dir=Path({str(skins)!r}), log=logs.append)\n"
            "assert any('그림 부품' in m and '건너뛰어요' in m for m in logs), logs\n"
            f"assert not list(Path({str(skins)!r}).glob('shape_*')), list(Path({str(skins)!r}).glob('shape_*'))\n"
        )
        proc = subprocess.run(
            [sys.executable, "-B", "-c", code], capture_output=True, text=True, encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr

        # 2) shapes.build() 에서 ValueError / OSError(깨진 PNG · 권한 오류) 가 나도 꼴만 건너뛰고 로그를 남겨요
        for exc_obj in (ValueError("그림이 없어요: missing.png"), OSError("깨진 그림 파일")):
            logs: list[str] = []
            saved_import = mod_manager._optional_import

            class BrokenShapes:
                @staticmethod
                def usable():
                    return {"fake": {"name": "가짜"}}

                @staticmethod
                def build(_cache_dir, _err=exc_obj, **_more):
                    raise _err

            mod_manager._optional_import = lambda name: BrokenShapes if name == "skins.shapes" else None  # type: ignore[assignment]
            try:
                mod_manager._ensure_ingame_loose_caches(touqi_dir=root, resolved_game=root, skins_cache_dir=skins, log=logs.append)
            finally:
                mod_manager._optional_import = saved_import  # type: ignore[assignment]
            assert any("건너뛰어요" in m and str(exc_obj) in m for m in logs), logs


def test_build_release_checks_shape_assets_and_zip_edges() -> None:
    """T2: 릴리스 검사가 skins/*/skin.json · art/*.png · hd 글꼴 누락을 잡고, ZIP 배치(patch-data)에서도 인물 표를 읽어요."""
    import build_release

    repo = MODS_DIR.parent
    files = build_release._mod_files(repo)
    avail = set(files)
    read_bytes = lambda rel: files[rel].read_bytes()  # noqa: E731
    ready = {sid for sid, s in shapes.load(MODS_DIR / "skins", strict=True).items() if s["status"] == "ready"}
    build_release._check_shape_bundle(avail, read_bytes, expected_ready=ready)

    def must_fail(drop: set[str], *, expected: set[str] | None = None) -> None:
        try:
            build_release._check_shape_bundle(avail - drop, read_bytes, expected_ready=expected)
        except ValueError:
            return
        raise AssertionError(f"누락을 못 잡았어요: {sorted(drop)[:4]}")

    must_fail({"skins/maedan/skin.json"}, expected=ready)
    must_fail({f"skins/{sid}/skin.json" for sid in ready})
    mask_png = next(n for n in avail if n.startswith("skins/maedan/art/") and not Path(n).name.startswith("text-"))
    text_png = next(n for n in avail if n.startswith("skins/maedan/art/text-"))
    must_fail({mask_png})
    must_fail({text_png})
    must_fail({"assets/fonts/notoserifhd/52.xfi"})
    must_fail({"assets/fonts/notoserifhd/LICENSE.txt"})
    must_fail({"assets/fonts/notoserifhd/52-2.png"})
    must_fail({"assets/fonts/notoserifhd/52-3.png"})

    # 배포 ZIP 배치(patch-data/portrait-edges.json)에서도 runtime_source() 가 인물 표를 읽어요
    edges_src = (repo / "translations" / "portrait-edges.json").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="touqi_zip_edges_") as tmp:
        fake_root = Path(tmp)
        (fake_root / "patch-data").mkdir()
        (fake_root / "patch-data" / "portrait-edges.json").write_text(edges_src, encoding="utf-8")
        fake_here = fake_root / "mods" / "skins"
        fake_here.mkdir(parents=True)
        saved_here = shapes.HERE
        saved_usable = shapes.usable
        shapes.HERE = fake_here
        shapes.usable = lambda root=saved_here: saved_usable(saved_here)  # type: ignore[assignment]
        try:
            src = shapes.runtime_source()
        finally:
            shapes.HERE = saved_here
            shapes.usable = saved_usable
        assert len(src["edges"]) > 10, len(src["edges"])


if __name__ == "__main__":
    passed = skipped = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except SkipTest as exc:
                skipped += 1
                print(f"[SKIP] {name} · {exc}")
            else:
                passed += 1
                print(f"[PASS] {name}")
    print(f"꼴 스킨 시험 통과 {passed}개 · 건너뜀 {skipped}개")
    if skipped and "--require-originals" in sys.argv:
        raise SystemExit(2)
