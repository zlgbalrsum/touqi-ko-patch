"""설정값 원본 · 옛 설정 옮기기 · `[모드 설정]` 창 · 까는 폴더 목록 시험.

  python -B mods/tests/test_settings.py

게임 폴더도 외부 부품도 안 써요(node 만 있으면 돼요).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import hashlib
import os
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

MODS_DIR = Path(__file__).resolve().parent.parent
REPO = MODS_DIR.parent
sys.path[:0] = [str(MODS_DIR), str(REPO / "tools")]

import mods_link  # noqa: E402
from ingame import patch_ingame_menu as pim  # noqa: E402
from ingame import settings  # noqa: E402
from tests.node_suite import run_node_suite  # noqa: E402

OLD_KEYS = {
    "theme": "original", "replaceEyes": False, "horrorCalm": "off", "qteMult": 1, "cautionHints": False,
    "puzzleMoves": False, "textOutline": "standard", "cuteAudio": "off",
}
WEIRD = [
    None, True, False, 0, 1, 2, 3, -1, 0.5, 1.5, 2.0, 41.4, 41.5, -2.5, 1e2, 1e21, -0.0, 39, 44, 45, 100, 97.5, 10**400,
    "", " ", "off", "SOFT ", "zero", "dark", "mint", "true", "False", "1", "0", "2", "16px", "041", "-3", "1e2", "NaN", "３",
    "princess", "night", "mine2", "auto", [], {}, [1], {"dialog": "night", "x": 1}, {"dialog": 3, "name": "없는판"},
]


def _lum(hex_color: str) -> float:
    vals = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in vals)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_defaults_are_original() -> None:
    cfg = settings.default_cfg()
    assert {k: cfg[k] for k in OLD_KEYS} == OLD_KEYS, "처음 값은 원작 그대로여야 해요"
    assert cfg["v"] == settings.CFG_VERSION and settings.normalize(cfg) == cfg


def test_merge_keeps_ingame_choices() -> None:
    saved = {"font": "jua", "flashCalm": "zero", "shakeCalm": "off", "effectCalm": "soft", "새항목": 1}
    got = settings.merge(saved, {"theme": "meok", "replaceEyes": True})
    assert (got["font"], got["flashCalm"], got["새항목"], got["theme"], got["replaceEyes"]) == ("jua", "zero", 1, "meok", True)
    assert got["shape"] == "maedan", "모양과 색은 한 벌이에요"
    got = settings.merge(saved, {"horrorCalm": "soft"})
    assert {got[k] for k in (*settings.CALM_KEYS, "horrorCalm")} == {"soft"}
    assert settings.merge("망가짐", {"qteMult": 2})["qteMult"] == 2


def test_python_and_js_agree_and_window_works() -> None:
    rnd = random.Random(1222)
    info = settings.schema()
    names = [n for o in info["options"] for n in (o["key"], *o.get("from", []))] + info["retired"] + ["v", "모르는이름"]
    cases: list = [{n: w} for n in names for w in WEIRD]
    cases += [{n: rnd.choice(WEIRD) for n in rnd.sample(names, rnd.randint(2, len(names)))} for _ in range(400)]
    cases += [None, [], "글", 3]
    with tempfile.TemporaryDirectory(prefix="touqi_settings_") as tmp:
        fp = Path(tmp) / "cases.json"
        fp.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
        os.environ["SETTINGS_CASES"] = str(fp)
        try:
            res = run_node_suite(MODS_DIR / "tests" / "settings_suites.js")
        finally:
            del os.environ["SETTINGS_CASES"]
        from_js = json.loads(Path(str(fp) + ".js.json").read_text(encoding="utf-8"))
    skip = {"모르는이름"}  # 우리가 안 읽는 값은 JSON 이 표현하는 꼴(1e400 등)만 달라요
    for case, js in zip(cases, from_js, strict=True):
        py = settings.normalize(case)
        a, b = ({k: v for k, v in d.items() if k not in skip} for d in (py, js))
        assert not py.keys() & set(info["retired"]), py
        assert a == b and [type(v) is bool for v in a.values()] == [type(b[k]) is bool for k in a], (case, a, b)
    print(f"  창 시험 {res['tests']}가지 · 파이썬과 JS 비교 {len(cases):,}가지")


def test_no_option_is_hidden_unannounced() -> None:
    """준비 중(ready:false)인 항목은 창에 안 보여요. 색은 스킨 켜고 끄기와 한 벌이라 따로 안 보여요."""
    assert [o["key"] for o in settings.schema()["options"] if o.get("ready") is False and o["key"] != "shape"] == ["theme"]


def test_storage_names_match() -> None:
    js = settings.load_runtime_js()
    for name in (settings.STORAGE_KEY, settings.BOOT_KEY):
        assert f'"{name}"' in js and name in mods_link.SETTING_FILES
    assert "/*__TOUQI_MOD_SCHEMA__*/" not in js and "/*__TOUQI_MOD_PALETTES__*/" not in js


def test_runtime_files_fit_together() -> None:
    """파일들이 함수 하나로 이어지니, 이름이 겹치면 뒤 파일이 앞 파일의 값을 말없이 덮어요."""
    seen: dict[str, str] = {}
    for fp in settings.runtime_files():
        text = fp.read_text(encoding="utf-8")
        assert "`" not in re.sub(r"(?m)^\s*//.*$", "", text), f"{fp.name}: 백틱 글은 줄이 줄어들 때 망가져요"
        for name in re.findall(r"(?m)^  (?:var|function) ([\w$]+)", text):
            assert name not in seen, f"{name}: {seen[name]} 과 {fp.name} 이 같은 이름을 써요"
            seen[name] = fp.name


def test_palette_contrast() -> None:
    pal = {p["id"]: p for p in settings.palettes()["palettes"]}
    assert set(pal) == {"original", "meok"}
    for pid in ("meok",):
        c, m = pal[pid]["colors"], pal[pid]["modal"]
        assert contrast(c["dialogText"], c["dialogBg"]) >= 7, pid
        assert contrast(c["accentText"], c.get("inkBg", c["dialogBg"])) >= 4.5, pid
        for fg, bg in (("text", "panelBg"), ("text", "headerBg"), ("text", "pillBg"), ("muted", "panelBg"), ("muted", "pillBg"),
                       ("btnText", "btnBg"), ("pillActiveText", "pillActiveBg"), ("primaryText", "primaryBg")):
            assert contrast(m[fg], m[bg]) >= 4.5, (pid, fg, bg, round(contrast(m[fg], m[bg]), 2))
    # 만드는 중이거나 빈 판은 고를 수 없어요
    theme = next(o for o in settings.schema()["options"] if o["key"] == "theme")
    shown = [v["value"] for v in theme["values"] if v.get("ready", True)]
    assert shown == [p["id"] for p in pal.values() if p["status"] == "ready"]


def _make_mods(root: Path) -> Path:
    mods = root / "mods"
    font = mods / "assets" / "fonts" / "jua"
    (font / "font").mkdir(parents=True)
    (font / "font" / "a.xfi").write_bytes(b"x")
    (font / "LICENSE.txt").write_text("OFL", encoding="utf-8")
    (mods / "assets" / "preview").mkdir()
    (mods / "assets" / "preview" / "jua.png").write_bytes(b"png")
    return mods


def test_assets_deploy_carry_over_and_remove() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_assets_") as tmp:
        root = Path(tmp)
        mods, game = _make_mods(root), root / "game"
        res = pim.deploy_loose_assets(root, game, mods)
        mod_root = game / "Asset" / "mod"
        assert res["compact_index"]["have"] == ["preview"] and not (mod_root / "fonts").exists(), "구운 글꼴은 게임 폴더에 안 풀어요"
        # 전에 깔아 둔 그림은 재료가 없는 PC 에서 다시 깔아도 이어 써요
        (mod_root / "skin_meok").mkdir()
        (mod_root / "skin_meok" / "a.png").write_bytes(b"a")
        idx = json.loads((mod_root / "mod-index.json").read_text(encoding="utf-8"))
        idx["installed_files"]["skin_meok/a.png"] = hashlib.sha256(b"a").hexdigest()
        (mod_root / "mod-index.json").write_text(json.dumps(idx | {"skin": {"graphics/ui/a.png": "a.png"}}), encoding="utf-8")
        res = pim.deploy_loose_assets(root, game, mods)
        assert res["compact_index"]["skin"] == {"graphics/ui/a.png": "a.png"} and "skin_meok" in res["compact_index"]["have"]
        # 옛 판의 그림이 남아 있는지는 목록에 스킨마다 적은 그림 판(skin_art)으로 알아봐요
        assert mods_link.has_old_skin_art(game)
        cache = mods / "skins" / "cache" / "meok"
        cache.mkdir(parents=True)
        (cache / "a.png").write_bytes(b"new")
        current = {"schema_version": mods_link.SKIN_ART_NOW, "overrides": {}}
        (cache / "cache_manifest.json").write_text(json.dumps(
            current | {"theme": "meok", "overrides": {"Graphics/ui/a.png": "a.png"}}), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert not mods_link.has_old_skin_art(game)
        (mod_root / "skin_dotsoft").mkdir()  # 하나라도 옛 그림이 섞이면 알려 줘요
        old = mods / "skins" / "cache" / "dotsoft"
        old.mkdir()
        (old / "cache_manifest.json").write_text('{"schema_version": 8, "overrides": {}}', encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert mods_link.has_old_skin_art(game)
        (old / "cache_manifest.json").write_text(json.dumps(current), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert not mods_link.has_old_skin_art(game)
        # 한 번에 하나씩만 깔아도 스킨마다 따로 기억해요
        (mod_root / "skin_dotstrong").mkdir()
        assert mods_link.has_old_skin_art(game)
        shutil.rmtree(old)
        shutil.rmtree(cache)
        day = mods / "skins" / "cache" / "dotstrong"
        day.mkdir()
        (day / "cache_manifest.json").write_text(json.dumps(current), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert not mods_link.has_old_skin_art(game)
        (day / "cache_manifest.json").write_text(json.dumps(
            current | {"overrides": {"Graphics/ui/b.png": "no-file.png"}}), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert mods_link.has_old_skin_art(game)  # 새 판이라고 적혀 있어도 그림이 빠졌으면 옛 그림이 남은 것으로 봐요
        (day / "cache_manifest.json").write_text(json.dumps(current), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        index = mod_root / "mod-index.json"
        good = index.read_text(encoding="utf-8")
        ver = mods_link.SKIN_ART_NOW
        for broken in ("아홉", ver, None, [ver], {"meok": str(ver), "dotstrong": ver, "dotsoft": ver}):  # 망가진 목록도 멈추지 않아요
            index.write_text(json.dumps(json.loads(good) | {"skin_art": broken}), encoding="utf-8")
            assert mods_link.has_old_skin_art(game), broken
            pim.deploy_loose_assets(root, game, mods)
        index.write_text(good, encoding="utf-8")
        shutil.rmtree(mods / "skins")
        pim.deploy_loose_assets(root, game, mods)
        assert not mods_link.has_old_skin_art(game)  # 재료 없이 다시 깔아도 표시는 이어져요
        # 원복은 우리 폴더만 지우고, 사용자 폴더 · 세이브 · 바로 가기 너머는 안 건드려요
        saves = game / "Asset" / "save"
        saves.mkdir(parents=True)
        for name in ("save-user", *mods_link.SETTING_FILES):
            (saves / name).write_bytes(b"s")
        (mod_root / "내-사진").mkdir()
        (mod_root / "내-사진" / "a.png").write_bytes(b"mine")
        outside = root / "outside"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep", encoding="utf-8")
        if sys.platform == "win32":
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(mod_root / "cute"), str(outside)], check=True, capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        mods_link.remove_assets(game, settings=True)
        left = sorted(p.name for p in mod_root.iterdir())
        assert left == (["cute", "내-사진"] if sys.platform == "win32" else ["내-사진"]), left
        assert [p.name for p in saves.iterdir()] == ["save-user"] and (outside / "keep.txt").is_file()
        if (mod_root / "cute").exists():
            os.rmdir(mod_root / "cute")


def test_update_from_143_keeps_tinted_eyes_and_offers_new_art() -> None:
    """1.4.3의 그림은 다시 적용해야 해요. 그때 고른 눈은 이미 장미가 아니므로 그대로 둬요."""
    with tempfile.TemporaryDirectory(prefix="touqi_art_143_") as tmp:
        game = Path(tmp)
        root = game / "Asset" / "mod"
        eyes = root / "eyes_meok"
        eyes.mkdir(parents=True)
        (root / "skin_meok").mkdir()
        eye = eyes / "6556146e0623_0123abcd.png"
        eye.write_bytes(b"tinted")
        index = root / "mod-index.json"
        installed = {eye.relative_to(root).as_posix(): hashlib.sha256(eye.read_bytes()).hexdigest()}
        for version in (10, 9):
            old = {"skin_art": {"meok": version}, "installed_files": installed}
            index.write_text(json.dumps(old), encoding="utf-8")
            assert mods_link.has_old_skin_art(game), version
            assert not mods_link.is_old_eye_dir(eyes.name, old)
            assert mods_link.remove_retired(game) == 0
            assert eye.read_bytes() == b"tinted" and json.loads(index.read_bytes()) == old
        index.write_text(json.dumps({"skin_art": {"meok": mods_link.SKIN_ART_NOW}}), encoding="utf-8")
        assert not mods_link.has_old_skin_art(game)


def test_old_rose_eyes_are_swept_and_new_eyes_stay() -> None:
    """v1.2.5 까지의 눈알 폴더에는 장미 그림이 들어 있어요. 새 판은 그것만 지우고 새로 깐 눈알은 둬요."""
    eye = "Graphics/Oafs/眼-90%/1.png"
    name = "6556146e0623_0123abcd.png"
    with tempfile.TemporaryDirectory(prefix="touqi_eyes_") as tmp:
        root = Path(tmp)
        mods, game = _make_mods(root), root / "game"
        mod_root = game / "Asset" / "mod"
        for theme, art in (("meok", 8), ("dotsoft", None)):
            (mod_root / f"eyes_{theme}").mkdir(parents=True)
            (mod_root / f"eyes_{theme}" / name).write_bytes(b"rose")
            (mod_root / f"skin_{theme}").mkdir()
        (mod_root / "eyes_dotsoft" / "내 눈.png").write_bytes(b"mine")
        known = {f"eyes_{theme}/{name}": hashlib.sha256(b"rose").hexdigest() for theme in ("meok", "dotsoft")}
        (mod_root / "mod-index.json").write_text(json.dumps({"skin_art": {"meok": 8}, "installed_files": known}), encoding="utf-8")
        # 한패만 새로 깔 때: 고를 수 없는 것으로 보이고(적용을 눌러야 켜져요), 장미 그림은 지워져요
        res = pim.deploy_loose_assets(root, game, mods)
        assert not [d for d in res["compact_index"]["have"] if d.startswith("eyes_")]
        assert mods_link.remove_retired(game) == 2
        assert _files(mod_root) >= {"eyes_dotsoft/내 눈.png"} and not (mod_root / "eyes_meok").exists()
        # 옛 판이 만들어 둔 캐시가 남아 있어도 장미 그림을 다시 깔지 않아요
        cache = mods / "skins" / "cache" / "meok"
        cache.mkdir(parents=True)
        (cache / name).write_bytes(b"rose")
        manifest = {"schema_version": 8, "overrides": {eye: name}}
        (cache / "cache_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        pim.deploy_loose_assets(root, game, mods)
        assert not (mod_root / "eyes_meok").exists() and mods_link.has_old_skin_art(game)
        # 스킨 그림이 한 장 빠진 새 캐시도 설치기가 지울 폴더를 있다고 적지 않아요
        now = {"schema_version": mods_link.SKIN_ART_NOW, "overrides": {eye: name, "Graphics/UI/x.png": "0123456789ab_89abcdef.png"}}
        (cache / "cache_manifest.json").write_text(json.dumps(now), encoding="utf-8")
        res = pim.deploy_loose_assets(root, game, mods)
        assert "eyes_meok" not in res["compact_index"]["have"] and res["compact_index"]["eyes"] == {} and not (mod_root / "eyes_meok").exists()
        # 새 그림을 깔면 그대로 남아요
        (cache / name).write_bytes(b"tinted")
        (cache / "cache_manifest.json").write_text(json.dumps(manifest | {"schema_version": mods_link.SKIN_ART_NOW}), encoding="utf-8")
        res = pim.deploy_loose_assets(root, game, mods)
        assert "eyes_meok" in res["compact_index"]["have"]
        odd = mod_root / "eyes_dotsoft" / "6556146e0623_.0123abcd.png.tmp.1.2"  # 우리 임시 이름 꼴이 아니에요
        odd.write_bytes(b"mine")
        assert mods_link.remove_retired(game) == 0 and (mod_root / "eyes_meok" / name).read_bytes() == b"tinted" and odd.is_file()
        for name_ in ("skin_dotsoft", "eyes_dotsoft"):
            shutil.rmtree(mod_root / name_)
        (mod_root / "skin_meok").mkdir(exist_ok=True)
        (mod_root / "skin_내것 backup").mkdir()
        assert not mods_link.has_old_skin_art(game)


def test_asset_guards() -> None:
    for good in (*mods_link.RETIRED_DIRS, "audio", "fonts", "preview", "skin_meok", "eyes_dotsoft"):
        assert mods_link.is_asset_dir(good)
    for bad in ("", ".", "..", "skin_", "skin_Night", "skin_a/b", "script", "fonts2", "skin_meok\n"):
        assert not mods_link.is_asset_dir(bad), bad
    for bad in ("모르는폴더", *mods_link.RETIRED_DIRS):  # 없앤 꾸미기 폴더는 지우기만 하고 다시 깔지 않아요
        try:
            pim._check_asset_dir(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad}: 여기에는 못 써야 해요")
    with tempfile.TemporaryDirectory(prefix="touqi_assets_") as tmp:
        mods = _make_mods(Path(tmp))
        (mods / "assets/fonts/jua/LICENSE.txt").unlink()
        try:
            pim.deploy_loose_assets(Path(tmp), Path(tmp) / "game", mods)
            raise AssertionError("라이선스 전문이 없는 글꼴은 못 깔아야 해요")
        except ValueError:
            pass


def _old_decor(game: Path) -> tuple[Path, list[str]]:
    """v1.2.4 까지의 꾸미기를 켜 둔 게임 폴더. (모드 폴더, 우리가 깐 파일)"""
    mod_root = game / "Asset" / "mod"
    ours = ["ribbon/0000.png", "ribbon/0717.png", "ribbon/0123456789ab.png", "ribbon/.0003.png.tmp.12.345", "blush/0001.png",
            "ribbon_blush/0002.png", "cute/cursor_heart.png", "cute/mascot_fox_wink.png", "cute/sticker_tear.png", "symbols/default.png",
            "symbols/protagonist.png", "audio/ui_click.mp3", "audio/horror_soft_chime.mp3"]
    for rel in (*ours, "audio/silence.mp3", "skin_meok/a.png", "eyes_dotsoft/a.png"):
        fp = mod_root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_bytes(b"{}")
    known = {rel: hashlib.sha256(b"{}").hexdigest() for rel in _files(mod_root)}
    (mod_root / "mod-index.json").write_text(json.dumps({"installed_files": known}), encoding="utf-8")
    return mod_root, ours


def _files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_retired_decor_is_swept_but_other_files_stay() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_retired_") as tmp:
        root = Path(tmp)
        mod_root, ours = _old_decor(root / "game")
        kept = _files(mod_root) - set(ours)
        (mod_root / "blush/0001.png").chmod(0o444)  # 읽기 전용이어도 지워요
        mine = {"ribbon/내 그림.png", "ribbon/00001.png", "cute/mascot_dog.png", "symbols/mine.png", "audio/ui_click.wav"}
        for rel in mine:
            (mod_root / rel).write_bytes(b"mine")
        assert mods_link.remove_retired(root / "game") == len(ours)
        assert _files(mod_root) == kept | mine
        assert sorted(p.name for p in mod_root.iterdir() if p.is_dir()) == ["audio", "cute", "eyes_dotsoft", "ribbon", "skin_meok", "symbols"]
        assert mods_link.remove_retired(root / "game") == 0, "두 번 해도 같아요"
        # 원복도 같은 규칙이에요: 우리 것은 다 걷고, 없앤 폴더에 직접 넣은 파일은 남겨요
        mods_link.remove_assets(root / "game", settings=True)
        assert _files(mod_root) == mine
        whole, _ = _old_decor(root / "whole")
        mods_link.remove_assets(root / "whole", settings=True)
        assert not whole.exists(), "우리 것뿐이면 폴더째 사라져요"
        # 우리 표시가 없는 폴더는 이름이 같아도 안 건드려요
        other, names = _old_decor(root / "other")
        (other / "mod-index.json").unlink()
        assert mods_link.remove_retired(root / "other") == 0 and set(names) <= _files(other)
        assert mods_link.remove_retired(root / "없는 폴더") == 0


def test_retired_sweep_survives_locks_and_links() -> None:
    if sys.platform != "win32":
        return
    with tempfile.TemporaryDirectory(prefix="touqi_retired_") as tmp:
        root = Path(tmp)
        mod_root, ours = _old_decor(root / "game")
        outside = root / "outside"
        outside.mkdir()
        (outside / "0000.png").write_bytes(b"mine")
        (mod_root / "blush/0001.png").unlink()
        (mod_root / "blush").rmdir()
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(mod_root / "blush"), str(outside)], check=True, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        with (mod_root / "cute/cursor_heart.png").open("rb"):  # 다른 프로그램이 쥐고 있으면 그 파일만 남겨요
            assert mods_link.remove_retired(root / "game") == len(ours) - 2
            try:
                mods_link.remove_assets(root / "game", settings=True)
                raise AssertionError("원복은 남는 파일이 있으면 알려야 해요")
            except OSError:
                assert _files(mod_root) - {"blush/0000.png"} == {"cute/cursor_heart.png", "mod-index.json"}, "막힌 하나만 남고, 표시가 있어야 다시 눌렀을 때 지워요"
                assert mods_link.has_leftovers(root / "game")
        assert (outside / "0000.png").is_file() and (mod_root / "cute/cursor_heart.png").is_file()
        assert mods_link.remove_retired(root / "game") == 1 and not (mod_root / "cute").exists(), "다음에 다시 지워요"
        os.rmdir(mod_root / "blush")
        # 개인 바로 가기는 건드리지 않아요. 잠긴 파일이 남으면 다음에 다시 처리해요.
        inner = mod_root / "skin_meok" / "sub"
        inner.parent.mkdir(exist_ok=True)
        (inner.parent / "b.png").write_bytes(b"x")
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(inner), str(outside)], check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        known = {"skin_meok/b.png": hashlib.sha256(b"x").hexdigest()}
        (mod_root / "mod-index.json").write_text(json.dumps({"installed_files": known}), encoding="utf-8")
        with (inner.parent / "b.png").open("rb"):
            try:
                mods_link.remove_assets(root / "game", settings=True)
                raise AssertionError("설치 파일이 남으면 알려야 해요")
            except OSError:
                assert mods_link.has_leftovers(root / "game") and inner.is_dir() and (outside / "0000.png").is_file()
        mods_link.remove_assets(root / "game", settings=True)
        assert inner.is_dir() and not (inner.parent / "b.png").exists() and (outside / "0000.png").is_file()
        assert not mods_link.has_leftovers(root / "game")


def test_menu_needs_no_extra_packages() -> None:
    """한패만 깐 PC(그림 부품 없음)에서도 설정 화면을 얹을 수 있어야 해요."""
    code = (
        "import sys\n"
        "for m in ('PIL', 'numpy', 'fontTools', 'freetype'): sys.modules[m] = None\n"
        f"sys.path[:0] = [{str(MODS_DIR)!r}, {str(REPO / 'tools')!r}]\n"
        "from ingame import patch_ingame_menu as p\n"
        "p._patch_shaders().build_v112_bitmap_shader; p.inject_mod_runtime('var a=1;')\n"
        "assert 'skins.build_skins' not in sys.modules\n"
    )
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, encoding="utf-8",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr


if __name__ == "__main__":
    tests = [(n, f) for n, f in list(globals().items()) if n.startswith("test_")]
    for name, fn in tests:
        fn()
        print(f"[PASS] {name}")
    print(f"[ALL PASS] 설정 시험 {len(tests)}가지를 통과했어요.")
