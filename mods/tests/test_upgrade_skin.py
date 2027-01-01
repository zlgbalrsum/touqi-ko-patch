"""빈 게임에 가짜 재료만 두고 자동 갱신 뒤에 메뉴를 열어 봐요."""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / "tools")]

import install
import mods_link
from ingame import patch_ingame_menu as menu, settings
from node_suite import run_node_suite


def _put(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _old_assets(game: Path, themes: list[str]) -> None:
    root = game / "Asset" / "mod"
    parts = json.loads((HERE.parent / "skins/maedan/skin.json").read_text(encoding="utf-8"))["art"]
    files = ["skin_dotstrong/frame.png", "skin_meok/frame.png", "skin_dotsoft/frame.png",
             "eyes_meok/eye.png", *(f"shape_maedan/meok/{n}.png" for n in parts)]
    marks = {}
    for rel in files:
        file = root / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        raw = rel.encode()
        file.write_bytes(raw)
        marks[rel] = hashlib.sha256(raw).hexdigest()
    _put(root / "mod-index.json", {
        "v": 2, "skin_themes": themes, "skin_art": {k: mods_link.SKIN_ART_NOW for k in menu.SKIN_THEMES},
        "skin": {"graphics/ui/frame.png": "frame.png"}, "eyes": {"graphics/oafs/eye.png": "eye.png"},
        "installed_files": marks,
    })


def test_upgrade_recovers_skin_list_from_assets() -> None:
    expected = ["meok", "dotsoft", "dotstrong"]
    for previous in [expected, []]:
        with tempfile.TemporaryDirectory(prefix="touqi_index_") as folder:
            box = Path(folder)
            game, mods = box / "game", box / "mods"
            mods.mkdir()
            _old_assets(game, previous)
            root = game / "Asset/mod"
            for wanted in [expected, expected[:2]]:
                # 이전 판에 그림이 사라져 빈 폴더만 있으면 목록에서 빼요.
                if wanted != expected:
                    (root / "skin_dotstrong/frame.png").unlink()
                menu.deploy_loose_assets(box, game, mods)
                info = json.loads((root / "mod-index.json").read_text(encoding="utf-8"))
                assert info["skin_themes"] == wanted, (previous, wanted, info["skin_themes"])


def test_upgrade_keeps_skin_and_game_choices() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_skin_") as folder:
        box = Path(folder)
        game, state, mods = box / "game", box / "backup/mods", box / "mods"
        mods.mkdir()
        _old_assets(game, [])
        # 새 설치기에 스킨 캐시가 없어도 이미 깔린 그림을 읽어야 해요.
        index = menu.deploy_loose_assets(box, game, mods)["compact_index"]
        assert {"shape_maedan", "skin_meok", "eyes_meok"} <= set(index["have"])
        disk = [p.relative_to(game).as_posix() for p in game.rglob("*.png")]
        skin = {"theme": "meok", "shape": "maedan", "replaceEyes": True, "qteMult": 3,
                "cautionHints": True, "puzzleMoves": True}
        active = {"mode": "modded", "ingame_menu": True}
        raw = b"sample"
        _put(state / "manifest.json", {"files": [{
            "game_rel_path": "Asset/shader/bitmap.cmgl", "backup_rel_path": "sample",
            "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
        }]})
        (state / "sample").write_bytes(raw)
        # 직접 고른 원작, 초기화된 설치 기록, 옛 장부, 모드를 뺀 경우를 나눠 봐요.
        for record, installed, enabled in [
            (active | {"default_cfg": settings.default_cfg()}, skin, False),
            (active | {"default_cfg": skin}, settings.default_cfg(), True),
            (active, skin, True),
            (active | {"mode": "ko_vanilla", "last_options": {}, "default_cfg": skin}, skin, False),
        ]:
            _put(state / "active-mods.json", record | {"options": {"theme": "meok" if enabled else "original"}})
            _put(state / "ingame/install-state.json", {"default_cfg": installed})
            # 게임 파일을 실제로 바꾸는 지점만 가로채 설치기가 넘긴 값으로 모의 엔진을 띄워요.
            with (patch.object(install, "_ApplyTxn"), patch.object(menu, "install_ingame_runtime") as inject,
                  redirect_stdout(io.StringIO())):
                ok = install._add_mod_menu(
                    SimpleNamespace(backup_dir=state.parent), game,
                    {"status": "ready", "engine_path": game / "engine"},
                    {"status": "ready", "shader_path": game / "shader"},
                    keep_mods=mods_link.mods_alive(state, game),
                )
                assert ok == (True, "malgun")
                defaults = inject.call_args.kwargs["default_cfg"]
            assert (defaults is None) == (record["mode"] == "ko_vanilla")
            runtime = menu.inject_mod_runtime("", mod_index=index, default_cfg=defaults)
            with patch.object(settings, "load_runtime_js", return_value=runtime), \
                    patch.dict(os.environ, UPGRADE_SKIN_DISK=json.dumps(disk), UPGRADE_SKIN_ON=str(int(enabled))):
                result = run_node_suite(HERE / "upgrade_skin_suites.js")
                assert result["ok"] and result["tests"] >= 8


if __name__ == "__main__":
    test_upgrade_recovers_skin_list_from_assets()
    test_upgrade_keeps_skin_and_game_choices()
    print("[PASS] 자동 갱신 뒤 모의 게임의 스킨 목록과 저장 전후 설정을 확인했어요.")
