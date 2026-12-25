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


def test_load_handles_bom_and_isolates_broken_json() -> None:
    """T3: UTF-8 BOM skin.json 은 정상으로 읽고, 깨진 skin.json 하나는 경고만 남기고 건너뛰어 전체 불러오기를 깨지 않아요."""
    import contextlib
    import io

    # 실제 저장소의 skin.json 은 엄격 검사를 모두 통과해야 해요
    assert shapes.load(strict=True)
    good = json.loads((MODS_DIR / "skins" / "sample" / "skin.json").read_text(encoding="utf-8"))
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

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            loaded = shapes.load(root)
        assert list(loaded) == ["goodbom"], loaded
        warn = err.getvalue()
        for bad in ("brokenjson", "badschema", "nondict", "badbytes", "badorder", "nullorder", "boolorder"):
            assert bad in warn, (bad, warn)
        try:
            shapes.load(root, strict=True)
            raise AssertionError("strict=True 는 깨진 skin.json 에서 멈춰야 해요")
        except (OSError, ValueError, TypeError):
            pass


def test_build_is_atomic_and_isolates_corrupt_shape() -> None:
    """깨진 PNG 가 있는 꼴은 반쯤 찬 폴더를 남기지 않고 건너뛰며, 뒤 순서의 멀쩡한 꼴은 정상으로 구워요."""
    import contextlib
    import io
    import shutil

    good = json.loads((MODS_DIR / "skins" / "sample" / "skin.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="touqi_shape_atomic_") as tmp:
        root = Path(tmp) / "skins"
        cache = Path(tmp) / "cache"
        shutil.copytree(MODS_DIR / "skins" / "sample", root / "aaabad")
        shutil.copytree(MODS_DIR / "skins" / "sample", root / "zzzgood")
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
        assert (cache / "shape_zzzgood" / "original" / "made.txt").is_file()

        # 기존 멀쩡한 캐시가 있는 상태에서 뒤늦게 art PNG 가 깨져도 기존 캐시와 새 파일이 섞이지 않아요
        ok_png = next((root / "zzzgood" / "art").glob("*.png"))
        old_stamp = (cache / "shape_zzzgood" / "original" / "made.txt").read_text(encoding="ascii")
        ok_png.write_bytes(b"CORRUPTED_LATER")
        err2 = io.StringIO()
        with contextlib.redirect_stderr(err2):
            made2 = shapes.build(cache, root=root)
        assert "zzzgood" not in made2 and "zzzgood" in err2.getvalue()
        assert (cache / "shape_zzzgood" / "original" / "made.txt").read_text(encoding="ascii") == old_stamp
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
                def build(_cache_dir, _err=exc_obj):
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

    must_fail({"skins/realga/skin.json"}, expected=ready)
    must_fail({f"skins/{sid}/skin.json" for sid in ready})
    mask_png = next(n for n in avail if n.startswith("skins/realga/art/") and not Path(n).name.startswith("text-"))
    text_png = next(n for n in avail if n.startswith("skins/realga/art/text-"))
    must_fail({mask_png})
    must_fail({text_png})
    must_fail({"assets/fonts/notosanshd/52.xfi"})
    must_fail({"assets/fonts/notosanshd/LICENSE.txt"})
    must_fail({"assets/fonts/notosanshd/52-2.png"})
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


def test_realda_pixel_negative_spacing_distinct_and_no_overlap() -> None:
    """realda + 도트(notosanshd)에서 -2 / -3 / -4 의 실제 출력 폭이 서로 다르고, 실제 구운 글꼴 잉크가 0건 겹쳐요."""
    got = _run("shape_suites.js", {"REALDA_OVERLAP": "1"})
    if got is None:
        return
    import numpy as np
    from PIL import Image
    import build_font as bf

    hd_dir = MODS_DIR / "assets" / "fonts" / "notosanshd"
    cols, _rows, cell, _ch, recs = bf.parse_xfi_bytes((hd_dir / "52.xfi").read_bytes())
    pages = sorted(hd_dir.glob("52-*.png"), key=lambda p: int(p.stem.split("-")[1]))
    alpha = np.vstack([np.asarray(Image.open(p).convert("RGBA"))[:, :, 3] for p in pages])
    glyphs = {
        chr(r.codepoint): alpha[r.idx // cols * cell : (r.idx // cols + 1) * cell, r.idx % cols * cell : (r.idx % cols + 1) * cell] >= 200
        for r in recs
    }
    n_sentences = len(got["-2"])
    for idx in range(n_sentences):
        widths = {}
        for sp in ("-2", "-3", "-4"):
            row = got[sp][idx]
            widths[sp] = row[-1][1] - row[0][1]
            for (ch_a, xa, ya, sxa), (ch_b, xb, yb, _sxb) in zip(row, row[1:]):
                if ya != yb or ch_a == " " or ch_b == " " or ch_a not in glyphs or ch_b not in glyphs:
                    continue
                step = round((xb - xa) / sxa)
                if 0 < step < cell:
                    ov = bool((glyphs[ch_a][:, step:] & glyphs[ch_b][:, : cell - step]).any())
                    assert not ov, f"realda pixel sp={sp}에서 {ch_a}{ch_b} 잉크가 겹쳐요 (step={step})"
        assert widths["-2"] > widths["-3"] > widths["-4"], (idx, widths)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"[PASS] {name}")
