"""설정 적용과 원복이 겹치거나 끊길 때의 모의 시험이에요. 게임 원본을 쓰지 않아요.

python -B mods/tests/test_repair_state.py
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

MODS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(MODS), str(MODS.parent / "tools")]

import mod_manager as mm
import mods_link as link
import pack
from ingame import patch_ingame_menu as menu

_ensure_real = mm.ensure_mod_backups
_check_real = mm.check_steam_build


def put(path: Path, data: bytes = b"sample") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def record(path: Path, obj: dict) -> None:
    put(path, json.dumps(obj).encode())


def file_info(folder: Path, rel: str) -> dict:
    src = put(folder / "original" / Path(rel).name)
    return {"game_rel_path": rel, "backup_rel_path": src.relative_to(folder).as_posix(),
            "size": src.stat().st_size, "sha256": hashlib.sha256(src.read_bytes()).hexdigest()}


class RepairState(unittest.TestCase):
    def setUp(self) -> None:
        context = contextlib.ExitStack()
        self.addCleanup(context.close)
        self.root = Path(context.enter_context(tempfile.TemporaryDirectory(prefix="touqi-repair-")))
        self.game = self.root / "game"
        self.app = self.root / "patch"
        self.bak = self.app / "backups"
        self.mod = self.bak / "mods"
        self.src = self.root / "material"
        self.active = self.mod / "active-mods.json"
        self.old = {"mode": "modded", "options": {"theme": "meok", "name_mode": "pinyin", "ingame_menu": True}}
        record(self.active, self.old)
        put(self.app / "tools/pack.py", b"")
        self.before = pack.serialize_filemap([pack.FileMapEntry("before", "", 0, 0, 1, 0)])
        self.after = pack.serialize_filemap([pack.FileMapEntry("after", "", 0, 0, 1, 0)])
        self.filemap = put(self.game / "Asset/data/filemap.bin", self.before)
        self.original_index = json.dumps({"v": 2, "installed_files": {"preview/icon.png": hashlib.sha256(b"old").hexdigest()}}).encode()
        self.index = put(self.game / "Asset/mod/mod-index.json", self.original_index)
        self.pic = put(self.game / "Asset/mod/preview/icon.png", b"old")
        put(self.src / "assets/preview/icon.png", b"new-image")
        put(self.src / "assets/preview/second.png", b"new-second")
        self.cfg = put(self.game / "Asset/save/touqi_mod_cfg", b'{"theme":"daylight","my":1}')
        self.logs: list[str] = []
        self.common = dict(game_dir=self.game, touqi_dir=self.app, mod_backups_dir=self.mod, log=self.logs.append)
        self.context = context
        stop = context.enter_context
        stop(patch.object(tempfile, "gettempdir", return_value=str(self.root)))
        stop(patch.object(link, "work_dir", side_effect=lambda _: tempfile.TemporaryDirectory(dir=self.root)))
        stop(patch.object(mm, "_ensure_import_paths"))
        stop(patch.object(mm, "_require_packages"))
        stop(patch.object(mm, "check_touqi_running", return_value=False))
        stop(patch.object(mm, "check_steam_build", return_value=(True, "10", "10")))
        stop(patch.object(mm, "ensure_mod_backups", return_value={"added": []}))
        stop(patch.object(mm, "_load_ko_translations", return_value=({}, {}, {}, {})))
        stop(patch.object(mm, "_ensure_ingame_loose_caches"))
        stop(patch.object(mm, "merge_layered_overrides", return_value=({}, {}, {})))
        stop(patch.object(mm, "_prepare_and_apply_engine_and_msyh"))
        stop(patch.object(mm, "_restore_all_mod_shaders_to_original"))
        stop(patch.object(mm.ko_patch, "hanja_image_manifest", return_value={}))
        stop(patch.object(mm, "_apply_vanilla_bitmap_outline", return_value={}))
        stop(patch.object(mm, "_read_ingame_save_cfg", return_value={}))
        stop(patch.object(mm, "new_skins", return_value=[]))
        stop(patch.object(mm, "detect_available_modules", return_value={"ingame": True}))
        stop(patch.object(mm, "missing_packages_help", return_value=None))
        stop(patch.object(pack, "extract_logical_file", return_value=(b"", None, None)))

        def repack(*, out_dir: Path, **_kw):
            put(out_dir / "filemap.bin", self.after)
            return {"written_files": ["filemap.bin"]}

        stop(patch.object(pack, "repack_entries", side_effect=repack))
        empty = lambda *a, **kw: {}
        translation = SimpleNamespace(HEADER_TITLE_KO="", load_story_names=empty, load_portrait_edges=empty,
                                      apply_maps_to_orgdat=empty, collect_image_overrides=lambda *_: ({}, {}),
                                      build_mall_bin_overrides=lambda *a, **kw: ({}, 0))
        doc = SimpleNamespace(to_bytes=lambda: bytes(80), stored_crc32=0)
        stop(patch.dict(sys.modules, {
            "apply_translations": translation,
            "orgdat": SimpleNamespace(OrgDat=SimpleNamespace(from_bytes=lambda *a, **kw: doc)),
            "qol.font_preset": SimpleNamespace(get_font_overrides=lambda *a, **kw: ({}, {})),
            "qol.patch_qol": SimpleNamespace(apply_qol_to_orgdat=lambda *a, **kw: dict.fromkeys(
                ("qte_changed", "qte_excluded", "shake_modified", "shake_processed", "flash_modified",
                 "flash_processed", "caution_events_tagged", "caution_events_checked", "puzzle_moves_replaced"), 0)),
        }))

        self.menu_calls = []

        def install(*args, **kwargs):
            self.menu_calls.append(kwargs)
            params = {"before_replace": kwargs["before_replace"]} if "before_replace" in kwargs else {}
            info = menu.deploy_loose_assets(self.app, self.game, self.src, skins=False, **params)
            return {"assets": info, "bitmap_size": 1, "bitmap_sha256": "", "preserved_v112_ko_ui": True,
                    "js_syntax_ok": True}

        fake = SimpleNamespace(install_ingame_runtime=install)
        codec = SimpleNamespace(derive_key_from_paths=lambda **kw: None, pingpong_xor=lambda data, _: data)
        shade = SimpleNamespace(apply_shaders=empty, old_normal_theme=lambda _: None)
        modules = {"ingame.patch_ingame_menu": fake, "ingame.xor_codec": codec, "skins.patch_shaders": shade}
        stop(patch.object(mm, "_optional_import", side_effect=modules.get))

    def _link_folder(self, folder: Path) -> Path:
        self.assertTrue(folder.resolve().is_relative_to(self.root))
        folder.rename(self.root / "saved-original")
        outside = self.root / "outside"
        outside.mkdir()
        if sys.platform == "win32":
            subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(folder), str(outside)], check=True,
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            folder.symlink_to(outside, target_is_directory=True)
        self.assertTrue(link._is_link(folder))
        return outside

    def test_linked_settings_are_not_rewritten(self) -> None:
        outside = self._link_folder(self.cfg.parent)
        out = put(outside / self.cfg.name, b'{"theme":"jusa"}')
        with self.assertRaisesRegex(ValueError, "바로 가기"):
            mm.apply_mods(theme="daylight", **self.common)
        self.assertEqual(b'{"theme":"jusa"}', out.read_bytes())
        self.assertEqual(self.before, self.filemap.read_bytes())
        link.remove_assets(self.game, settings=True)
        self.assertTrue(out.is_file())

    def test_linked_preview_cannot_write_outside(self) -> None:
        outside = self._link_folder(self.pic.parent)
        out = put(outside / self.pic.name, b"mine")
        with self.assertRaisesRegex(ValueError, "바로 가기"):
            mm.apply_mods(theme="daylight", **self.common)
        self.assertEqual(b"mine", out.read_bytes())
        self.assertFalse((outside / "second.png").exists())
        self.assertEqual(self.before, self.filemap.read_bytes())

    def test_ko_failure_preserves_previous_options_for_retry(self) -> None:
        with patch.object(mm, "_apply_vanilla_bitmap_outline", side_effect=OSError("잠김")):
            with self.assertRaises(OSError):
                mm.restore_mods(target="ko", **self.common)
        self.assertEqual(self.old, mm._read_active_mods(self.mod))
        self.assertEqual("restore-ko", link.interrupted(self.bak, self.game))
        self.assertFalse(any("[완료]" in line for line in self.logs))
        result = mm.repair_mods(**self.common)
        self.assertEqual(self.old["options"], result["last_options"])

    def test_repair_preserves_choices_made_in_game(self) -> None:
        link.begin(self.bak, "apply")
        result = mm.repair_mods(**self.common)
        self.assertTrue(result["repaired"])
        saved = json.loads(self.cfg.read_bytes())
        self.assertEqual(("meok", "maedan", 1), (saved["theme"], saved["shape"], saved["my"]), "없앤 색 스킨은 두칠 테마 스킨으로 읽어요")

    def test_incomplete_install_stops_apply_and_ko_restore_before_any_swap(self) -> None:
        link.begin(self.bak, "install")
        before = [p.read_bytes() for p in (self.active, self.cfg, self.filemap)]
        for action in (mm.apply_mods, lambda **kw: mm.restore_mods(target="ko", **kw)):
            with self.subTest(action=action.__name__), patch.object(mm, "recover_interrupted_swap") as swap:
                with self.assertRaisesRegex(RuntimeError, "install.bat"):
                    action(**self.common)
                swap.assert_not_called()
                self.assertEqual(link.interrupted(self.bak, self.game), "install")
                self.assertEqual([p.read_bytes() for p in (self.active, self.cfg, self.filemap)], before)
        mm._prepare_and_apply_engine_and_msyh.assert_not_called()

    def test_reapplying_after_restore_records_the_running_patch(self) -> None:
        state = self.bak / "installed-version.json"
        record(self.app / "patch-data/meta.json", {"patch_version": "1.5.0"})
        for partial, action in ((False, mm.apply_mods), (True, lambda **kw: mm.restore_mods(target="ko", **kw))):
            with self.subTest(partial=partial):
                record(state, {"mod_menu": False, "name_mode": "pinyin"})
                link.mark_restored(self.bak, ["Asset/font/msyh.ttc"] if partial else None)
                action(name_mode="pinyin", **self.common)
                actual = json.loads(state.read_bytes())
                self.assertEqual(actual["version"], "1.5.0")
                self.assertEqual(actual["steam_buildid"], "10")
                self.assertFalse(actual["mod_menu"])
                self.assertEqual(actual["name_mode"], "pinyin")
                self.assertFalse({"restored", "partial_restore", "restored_at_utc", "missing_backups"} & actual.keys())
                self.assertFalse(link.is_restored(self.bak))

    def test_locked_version_after_reapply_leaves_a_repair_path(self) -> None:
        link.mark_restored(self.bak)
        save = mm._atomic_write_json

        def locked(path, obj):
            if path == self.bak / "installed-version.json":
                raise PermissionError("잠김")
            return save(path, obj)

        with patch.object(mm, "_atomic_write_json", side_effect=locked), self.assertRaisesRegex(RuntimeError, "install.bat"):
            mm.apply_mods(**self.common)
        self.assertTrue(link.is_restored(self.bak))
        self.assertEqual(link.interrupted(self.bak, self.game), "apply")

    def test_separate_mod_folder_cannot_skip_a_pending_patch(self) -> None:
        link.begin(self.bak, "install")
        elsewhere = self.root / "other/mods"
        with patch.object(mm, "recover_interrupted_swap") as swap, self.assertRaisesRegex(RuntimeError, "install.bat"):
            mm.apply_mods(**(self.common | {"mod_backups_dir": elsewhere}))
        swap.assert_not_called()
        self.assertEqual(link.interrupted(self.bak, self.game), "install")

    def test_reapply_keeps_known_build_when_older_backup_has_no_number(self) -> None:
        state = self.bak / "installed-version.json"
        record(state, {"restored": True, "version": "0.0.0", "steam_buildid": "10"})
        mm._save_ko_name_mode(self.app, "pinyin", self.logs.append)
        actual = json.loads(state.read_bytes())
        self.assertEqual("10", actual["steam_buildid"])
        self.assertEqual(mm.ko_patch.pack_version(), actual["version"])

    def test_ko_restore_locked_record_can_be_repaired(self) -> None:
        link.mark_restored(self.bak)
        save = mm._atomic_write_json

        def locked(path, obj):
            if path == self.bak / "installed-version.json":
                raise PermissionError("잠김")
            return save(path, obj)

        with patch.object(mm, "_atomic_write_json", side_effect=locked), self.assertRaisesRegex(RuntimeError, "install.bat"):
            mm.restore_mods(target="ko", **self.common)
        self.assertEqual("restore-ko", link.interrupted(self.bak, self.game))
        self.assertTrue(mm._read_active_mods(self.mod)["leftovers"])
        self.assertTrue(mm.repair_mods(**self.common)["repaired"])
        self.assertFalse(mm._read_active_mods(self.mod)["leftovers"])
        self.assertFalse(link.interrupted(self.bak, self.game))
        self.assertFalse(link.is_restored(self.bak))

    def test_invalid_state_cannot_turn_into_removal(self) -> None:
        link.begin(self.bak, "apply")
        self.active.write_bytes(b"{")
        with self.assertRaisesRegex(RuntimeError, "기록"):
            mm.repair_mods(**self.common)
        self.assertTrue(self.cfg.is_file())
        self.assertEqual(self.before, self.filemap.read_bytes())
        self.assertEqual(b"{", self.active.read_bytes())

    def test_old_record_cannot_override_the_repair_target(self) -> None:
        self.old["options"].update({"game_dir": str(self.root / "other"), "log": False, "dry_run": True})
        record(self.active, self.old)
        link.begin(self.bak, "apply")
        self.assertTrue(mm.repair_mods(**self.common)["repaired"])
        self.assertEqual(self.after, self.filemap.read_bytes())

    def test_missing_tool_reports_itself(self) -> None:
        with patch.object(mm, "_mods_link", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "도구"):
                mm.repair_mods(**self.common)

    def test_cleanup_failure_preserves_applied_state(self) -> None:
        with patch.object(link, "remove_retired", side_effect=PermissionError("잠김")):
            result = mm.apply_mods(theme="daylight", **self.common)
        self.assertEqual(result, mm._read_active_mods(self.mod))
        self.assertTrue(any("경고" in line for line in self.logs))

    def test_sync_failure_reverts_index_and_assets(self) -> None:
        with patch.object(mm, "_sync_ingame_save_cfg", side_effect=OSError("잠김")):
            with self.assertRaises(OSError):
                mm.apply_mods(**self.common)
        self.assertEqual(self.before, self.filemap.read_bytes())
        self.assertEqual(b"old", self.pic.read_bytes())
        self.assertFalse((self.pic.parent / "second.png").exists())
        self.assertEqual(self.original_index, self.index.read_bytes())
        self.assertEqual(self.old, mm._read_active_mods(self.mod))

    def test_record_failure_rolls_back_changed_files(self) -> None:
        write = mm._atomic_write_json

        def locked(path, obj):
            if path == self.active:
                raise PermissionError("잠김")
            write(path, obj)

        old = self.cfg.read_bytes()
        with patch.object(mm, "_atomic_write_json", side_effect=locked), self.assertRaises(OSError):
            mm.apply_mods(**self.common)
        self.assertEqual(self.before, self.filemap.read_bytes())
        self.assertEqual(b"old", self.pic.read_bytes())
        self.assertEqual(old, self.cfg.read_bytes())
        self.assertEqual(self.old, mm._read_active_mods(self.mod))

    def test_ko_locked_assets_do_not_enable_the_menu(self) -> None:
        with patch.object(link, "remove_assets", side_effect=OSError("잠김")):
            with self.assertRaisesRegex(RuntimeError, "다시|마저"):
                mm.restore_mods(target="ko", **self.common)
        self.assertEqual([], self.menu_calls)
        state = mm._read_active_mods(self.mod)
        self.assertTrue(state["leftovers"])
        self.assertFalse(state["ingame_menu"])
        self.assertEqual("restore-ko", link.interrupted(self.bak, self.game))
        self.assertTrue(mm.get_status(self.game, self.app, self.mod)["leftovers"])
        result = mm.repair_mods(**self.common)
        self.assertEqual(self.old["options"], result["last_options"])
        self.assertFalse(result["leftovers"])
        self.assertEqual(1, len(self.menu_calls))

    def test_original_marker_failure_keeps_repair_route(self) -> None:
        with patch.object(mm, "_collect_originals", return_value=({}, [], None)):
            with patch.object(link, "mark_restored", side_effect=OSError("잠김")):
                with self.assertRaisesRegex(RuntimeError, "기록"):
                    mm.restore_mods(target="original", **self.common)
            self.assertEqual("restore", link.interrupted(self.bak, self.game))
            self.assertFalse(any("[완료]" in line for line in self.logs))
            result = mm.repair_mods(**self.common)
        self.assertEqual("original", result["mode"])
        self.assertTrue(link.is_restored(self.bak))

    def test_unknown_build_warns(self) -> None:
        with patch.object(mm, "check_steam_build", return_value=(None, "100", None)):
            mm.apply_mods(**self.common)
        self.assertTrue(any("확인할 수 없" in m for m in self.logs))

    def test_build_or_index_change_during_apply_blocks_swap(self) -> None:
        for change in ("build", "filemap"):
            self.filemap.write_bytes(self.before)
            state = [(True, "10", "10")]
            count = []

            def update(_):
                count.append(1)
                if len(count) == 2:
                    if change == "build":
                        state[0] = (False, "10", "20")
                    else:
                        self.filemap.write_bytes(b"new-version")

            with self.subTest(change=change), patch.object(mm, "_stop_if_running", side_effect=update), \
                    patch.object(mm, "check_steam_build", side_effect=lambda *_: state[0]), \
                    self.assertRaisesRegex(RuntimeError, "준비"):
                mm.apply_mods(**self.common)
            self.assertEqual(self.before if change == "build" else b"new-version", self.filemap.read_bytes())
            self.assertEqual(self.old, mm._read_active_mods(self.mod))

    def test_restore_checks_again_after_staging(self) -> None:
        def change_during_stage(plan, files):
            original_stage(plan, files)
            self.filemap.write_bytes(b"new-version")

        original_stage = mm._PackSwap.stage
        src = put(self.root / "backup-copy", b"old-version")
        restore_map = {"Asset/data/filemap.bin": (src, mm._sha256_file(src))}
        with patch.object(mm, "_collect_originals", return_value=(restore_map, [], None)), \
                patch.object(mm._PackSwap, "stage", change_during_stage), self.assertRaisesRegex(RuntimeError, "준비"):
            mm.restore_mods(target="original", **self.common)
        self.assertEqual(b"new-version", self.filemap.read_bytes())
        self.assertEqual(self.old, mm._read_active_mods(self.mod))

    def test_known_game_requires_a_verified_backup_build(self) -> None:
        with patch.object(mm, "check_steam_build", return_value=(None, None, "20")):
            for action in (mm.apply_mods, lambda **k: mm.restore_mods(target="ko", **k)):
                with self.subTest(action=action.__name__), self.assertRaisesRegex(RuntimeError, "판"):
                    action(**self.common)
        self.assertEqual(self.before, self.filemap.read_bytes())

    def test_foreign_id_cannot_select_another_game_manifest(self) -> None:
        game = self.root / "library" / "common" / "toy"
        game.mkdir(parents=True)
        put(game.parent.parent / f"appmanifest_{mm.STEAM_APPID}.acf", b'"buildid" "20"')
        put(game.parent.parent / "appmanifest_1.acf", b'"buildid" "10"')
        for value in (1, True, "1", "broken", None):
            with self.subTest(app=value):
                record(self.bak / "manifest.json", {"steam_appid": value, "buildid": "10"})
                self.assertEqual((False, "10", "20"), _check_real(game, self.app))

    def test_bad_backup_gives_recovery_guidance(self) -> None:
        put(self.bak / "manifest.json", b"{")
        with self.assertRaisesRegex(RuntimeError, "무결성 검사"):
            mm.restore_mods(target="original", **self.common)
        self.assertEqual(self.before, self.filemap.read_bytes())

    def test_duplicate_or_invalid_backup_rejected_in_preview(self) -> None:
        first = file_info(self.mod, "Asset/data/data00.bin")
        for items in ([], [first, first], [{**first, "game_rel_path": "Asset/save/other"}]):
            with self.subTest(items=len(items)):
                record(self.mod / "manifest.json", {"files": items})
                with self.assertRaisesRegex(RuntimeError, "manifest.json"):
                    mm._verify_mod_manifest(self.mod)

    def test_nested_lock_cannot_claim_another_folder(self) -> None:
        with mm._game_write_lock(self.mod, self.game):
            with mm._game_write_lock(self.mod, self.game):
                self.assertEqual(2, mm._WRITE_LOCK_STATE["depth"])
            with self.assertRaises(RuntimeError):
                with mm._game_write_lock(self.mod, self.root / "other"):
                    self.fail("같은 작업 안에서도 다른 설치 폴더에는 잠금이 필요해요.")

    def test_swap_stops_on_duplicate_before_staging(self) -> None:
        swap = mm._PackSwap(self.game)
        src = put(self.root / "one")
        with self.assertRaises(ValueError):
            swap.stage([(src, self.filemap), (src, self.filemap)])
        self.assertFalse(swap._staged)
        self.assertEqual(self.before, self.filemap.read_bytes())

    def test_broken_journal_cannot_change_user_files(self) -> None:
        old = self.cfg.read_bytes()
        journal = self.filemap.parent / ".touqi-swap.1.2.json"
        entry = {"path": self.cfg.relative_to(self.game).as_posix(), "existed": False,
                 "size": self.cfg.stat().st_size, "mtime_ns": self.cfg.stat().st_mtime_ns}
        record(journal, {"schema_version": 1, "files": [entry]})
        with self.assertRaisesRegex(RuntimeError, "기록"):
            mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertEqual(old, self.cfg.read_bytes())
        self.assertTrue(journal.exists())

    def test_new_untouched_files_protected_when_repairing(self) -> None:
        unrelated = put(self.filemap.parent / ".notes.txt.prev.4.5")
        mine = put(self.filemap.parent / ".notes.txt.new.4.5")
        mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertTrue(unrelated.exists() and mine.exists())

    def test_user_original_before_failed_apply(self) -> None:
        record(self.active, {"mode": "original"})
        link.begin(self.bak, "apply")
        with patch.object(mm, "_collect_originals", return_value=({}, [], None)):
            result = mm.repair_mods(**self.common)
        self.assertEqual("original", result["mode"])
        self.assertFalse(self.menu_calls)

    def test_manifest_version_disagreement_cannot_pass(self) -> None:
        first = file_info(self.mod, "Asset/data/data00.bin")
        record(self.mod / "manifest.json", {"steam_buildid": "12", "files": [first]})
        record(self.bak / "manifest.json", {"buildid": "13"})
        with self.assertRaisesRegex(RuntimeError, "판"):
            mm._verify_mod_manifest(self.mod)

    def test_inconsistent_preferred_backups_are_not_silently_skipped(self) -> None:
        font = "Asset/font/msyh.ttc"
        engine = "Asset/script/engine.cg"
        aliases = {font: put(self.bak / "original" / "saved-font"), engine: put(self.bak / "original" / "saved-engine")}
        saved = {name: {"abs_backup": fp, "sha256": mm._sha256_file(fp)} for name, fp in aliases.items()}
        put(self.bak / "original" / "engine.cg", b"old")
        put(self.bak / "msyh.ttc", b"old")
        with patch.object(mm, "_verify_touqi_backups", return_value=saved), \
                patch.object(mm, "_verify_mod_manifest", return_value={}), \
                patch.object(mm, "EXPECTED_MSYH_SHA256", saved[font]["sha256"]):
            originals, _, font_error = mm._collect_originals(self.game, self.app, self.mod)
        self.assertIsNone(font_error)
        self.assertEqual(aliases[font], originals[font][0])
        self.assertEqual(aliases[engine], originals[engine][0])

    def test_bom_preserves_saved_name_and_backup(self) -> None:
        meta = put(self.bak / "installed-version.json", b'\xef\xbb\xbf{"name_mode":"pinyin"}')
        first = file_info(self.bak, "Asset/data/data00.bin")
        put(self.bak / "manifest.json", b"\xef\xbb\xbf" + json.dumps({"files": [first]}).encode())
        self.assertEqual("pinyin", mm._read_installed_ko_name_mode(self.app))
        self.assertEqual(1, len(mm._verify_touqi_backups(self.app)))
        self.assertTrue(meta.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_broken_name_mode_save_warns_without_overwriting(self) -> None:
        fp = put(self.bak / "installed-version.json", b"{")
        mm._save_ko_name_mode(self.app, "pinyin", self.logs.append)
        self.assertEqual(b"{", fp.read_bytes())
        self.assertTrue(any("경고" in text for text in self.logs))

    def test_update_folder_relative_name_finds_outer_backup(self) -> None:
        release = self.app / "updates" / "v1.0.0"
        release.mkdir(parents=True)
        doc = self.bak / "manifest.json"
        record(doc, {"buildid": "10"})
        with contextlib.chdir(release):
            self.assertEqual(self.app, mm.ko_patch.install_root(Path(".")))
            self.assertEqual(self.bak, mm.ko_patch.backups_dir(Path(".")))
        game = self.root / "library" / "common" / "toy"
        game.mkdir(parents=True)
        put(game.parent.parent / f"appmanifest_{mm.STEAM_APPID}.acf", b'"buildid" "11"')
        with contextlib.chdir(game):
            self.assertEqual("11", mm.read_steam_buildid("."))

    def test_unknown_shader_reader_never_marks_known_files_clean(self) -> None:
        for broken in (None, SimpleNamespace(old_normal_theme=lambda _: 1 / 0)):
            with self.subTest(missing=broken is None), patch.object(mm, "_optional_import", return_value=broken):
                with self.assertRaisesRegex(RuntimeError, "셰이더"):
                    mm._known_mod_shader_variant("normal.cmgl", b"unknown")

    def test_locked_new_file_does_not_lose_the_journal(self) -> None:
        dst = self.game / "Asset/data/data05.bin"
        swap = mm._PackSwap(self.game)
        swap.stage([(put(self.root / "src"), dst)])
        swap.swap()
        remove = mm.remove_file
        with patch.object(mm, "remove_file", side_effect=lambda fp: False if fp == dst else remove(fp)):
            with self.assertRaisesRegex(RuntimeError, "기록"):
                mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertTrue(swap._journal.is_file())
        mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertFalse(dst.exists())
        self.assertFalse(swap._journal.exists())

    def test_commit_survives_blocked_journal_and_backup_cleanup(self) -> None:
        dst = put(self.game / "Asset/data/data05.bin", b"before")
        swap = mm._PackSwap(self.game)
        swap.stage([(put(self.root / "src", b"after"), dst)])
        swap.swap()
        with patch.object(mm, "remove_file", return_value=False), \
                patch.object(mm, "_atomic_write_json", side_effect=OSError("잠김")):
            swap.commit()
        mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertEqual(b"after", dst.read_bytes())
        self.assertFalse(list(dst.parent.glob(".touqi-swap.*")))

    def test_broken_journal_explains_recovery(self) -> None:
        pending = put(self.game / "Asset/data/.touqi-swap.12.34.json", b"{")
        with self.assertRaisesRegex(RuntimeError, "무결성 검사"):
            mm.recover_interrupted_swap(self.game, self.logs.append)
        self.assertEqual(b"{", pending.read_bytes())

    def _orphan(self):
        import patch_bitmap_shader as shader
        rel = "Asset/shader/bitmap.cmgl"
        current = put(self.game / rel, b"clean")
        orphan = put(self.mod / "original" / rel, b"broken")
        backup = file_info(self.bak, rel)
        put(self.bak / backup["backup_rel_path"], b"clean")
        backup.update(size=5, sha256=mm._sha256_file(current))
        record(self.bak / "manifest.json", {"buildid": "10", "files": [backup]})
        self.context.enter_context(patch.object(shader, "ORIGINAL_SHA256", backup["sha256"]))
        return rel, orphan

    def test_orphan_bitmap_is_not_registered_as_the_original(self) -> None:
        rel, orphan = self._orphan()
        _ensure_real(self.game, self.app, self.mod)
        self.assertEqual(b"clean", orphan.read_bytes())
        self.assertEqual(b"clean", mm._verify_mod_manifest(self.mod)[rel]["abs_backup"].read_bytes())
        self.assertTrue(any(fp.is_file() and fp.read_bytes() == b"broken" for fp in (self.mod / "unlisted").rglob("*")))

    def test_reseed_manifest_failure_preserves_previous_file(self) -> None:
        _, orphan = self._orphan()
        with patch.object(mm, "_atomic_write_json", side_effect=OSError("목록 잠김")):
            with self.assertRaises(OSError):
                _ensure_real(self.game, self.app, self.mod)
        self.assertEqual(b"broken", orphan.read_bytes())
        self.assertFalse((self.mod / "manifest.json").exists())

    def test_unlisted_old_shader_requires_a_clean_source(self) -> None:
        first = file_info(self.bak, "Asset/data/data02.bin")
        record(self.bak / "manifest.json", {"buildid": "10", "files": [first]})
        rel = "Asset/shader/normal.cmgl"
        put(self.game / rel, b"clean")
        orphan = put(self.mod / "original" / rel, b"mod")
        shader = SimpleNamespace(old_normal_theme=lambda data: "night" if data == b"mod" else None)
        with patch.object(mm, "_optional_import", return_value=shader):
            _ensure_real(self.game, self.app, self.mod)
        self.assertEqual(b"clean", orphan.read_bytes())


if __name__ == "__main__":
    unittest.main()
