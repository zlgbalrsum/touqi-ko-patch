"""두칠 백업과 설정의 경계 시험이에요. 기존 모의 폴더만 사용해요."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_restore_guard as s
import test_repair_state as m
from test_restore_guard import backup, doc, link, put, restore, safe_io
from test_repair_state import mm, menu


class Safeguards(unittest.TestCase):
    setUp = s.RestoreGuard.setUp

    def test_shader_both_version_fields(self):
        from skins import patch_shaders

        backup(self.bak, "Asset/data/data02.bin")
        backup(self.mod, self.shader, b"earlier")
        self.enterContext(patch.dict(patch_shaders.OLD_NORMAL_SHA256, {patch_shaders.sha256_bytes(b"old-skin"): "princess"}))
        file = put(self.game / self.shader, b"old-skin")
        first = self.bak / "manifest.json"
        second = self.mod / "manifest.json"
        main = json.loads(first.read_bytes())
        sub = json.loads(second.read_bytes())
        for v, u, selected in (("20", "10", False), ("20", "", False), ("", "10", False), (" 20 ", "20", True)):
            with self.subTest(main=v, mod=u):
                doc(first, {"steam_buildid": v, "files": main["files"]})
                doc(second, {"buildid": u, "files": sub["files"]})
                self.assertEqual(selected, self.shader in link.leftovers(self.mod, self.game))
        self.assertTrue(file.is_file())

    def test_build_disappears_before_write(self):
        backup(self.bak, self.rel, build="10")
        file = put(self.game / self.rel, b"current")
        value = ["10"]

        def change():
            value[0] = None

        with patch.object(restore, "read_steam_buildid", side_effect=lambda *_: value[0]), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True, before_write=change)
        self.assertEqual(b"current", file.read_bytes())

    def test_build_changes_during_copy(self):
        backup(self.bak, self.rel, build="10")
        file = put(self.game / self.rel, b"current")
        value = ["10"]
        original = restore.SwapTxn.swap_in

        def change(txn, src, dst):
            original(txn, src, dst)
            value[0] = "20"

        with patch.object(restore, "read_steam_buildid", side_effect=lambda *_: value[0]), \
                patch.object(restore.SwapTxn, "swap_in", change), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True)
        self.assertEqual(b"current", file.read_bytes())

    def test_new_game_replacement_survives_rollback(self):
        backup(self.bak, self.rel, build="10")
        file = put(self.game / self.rel, b"earlier")
        value = ["10"]
        original = restore.SwapTxn.swap_in

        def change(txn, src, dst):
            original(txn, src, dst)
            link.write_atomic(dst, b"new-game")
            value[0] = "20"

        with patch.object(restore, "read_steam_buildid", side_effect=lambda *_: value[0]), \
                patch.object(restore.SwapTxn, "swap_in", change), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True)
        self.assertEqual(b"new-game", file.read_bytes())

    def test_same_backup_using_dotdot(self):
        put(self.mod / ".write.lock")
        other = self.bak / "other"
        other.mkdir()
        with link.write_lock(self.mod):
            alias = other / ".." / "mods"
            link.release_old_locks(alias)
            link.refresh_old_locks(alias)
            with (self.mod / ".write.lock").open("a+b") as fh, self.assertRaises(OSError):
                link._lock_byte(fh, on=True)

    def test_relock_preserves_previous_error(self):
        src = put(self.root / "source/current")
        put(self.mod / "active-mods.json")
        with patch.object(link, "refresh_old_locks", side_effect=RuntimeError("재잠금 실패")):
            with self.assertRaisesRegex(OSError, "먼저 확인한 오류"):
                link.copy_tree_atomically(src.parent, self.mod, lambda *_: (_ for _ in ()).throw(OSError("먼저 확인한 오류")))

    def test_old_lock_kept_without_module(self):
        other = self.root / "other"
        other.mkdir()
        with link.write_lock(self.game), patch.dict(sys.modules, {"mods_link": None}), \
                patch.object(tempfile, "gettempdir", return_value=str(other)), self.assertRaises(RuntimeError):
            with safe_io.lock_folders(self.game):
                pass

    def test_recover_previous_temp(self):
        original = backup(self.bak, self.rel)
        dst = put(self.game / self.rel, original.read_bytes())
        pending = put(dst.with_name(f".{dst.name}.touqi-prev.tmp.12.35"), b"left")
        retained = put(dst.with_name(f".{dst.name}.touqi-prev.tmp.mine"), b"mine")
        link.begin(self.bak, "restore")
        args = SimpleNamespace(game_dir=self.game, backup_dir=self.bak, apply=True, force_version=False)
        self.assertEqual(0, restore._execute(args))
        self.assertFalse(pending.exists())
        self.assertTrue(retained.exists())

    def test_legacy_edit_not_owned(self):
        folder = self.root / "source"
        put(folder / "assets/audio/silence.mp3", b"silence")
        doc(self.assets / "mod-index.json", {"v": 2, "have": ["audio"]})
        mine = put(self.assets / "audio/silence.mp3", b"my-file")
        with self.assertRaises(FileExistsError):
            menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        self.assertEqual(b"my-file", mine.read_bytes())
        link.remove_assets(self.game, settings=False)
        self.assertEqual(b"my-file", mine.read_bytes())

    def test_valid_legacy_copy_is_confirmed_before_migration(self):
        folder = self.root / "source"
        put(folder / "assets/audio/silence.mp3", b"old-silence")
        original = put(self.assets / "audio/silence.mp3", b"old-silence")
        doc(self.assets / "mod-index.json", {"v": 2, "have": ["audio"]})
        menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        self.assertEqual(2, link.remove_assets(self.game, settings=False))
        self.assertFalse(original.exists())

    def test_legacy_skin_user_content_untouched(self):
        folder = self.root / "source"
        name = "123456789abc_12345678.png"
        doc(self.assets / "mod-index.json", {"v": 2, "eyes": {"a": name}, "skin": {"a": name}})
        mine = [put(self.assets / d / name, b"user") for d in ("skin_princess", "eyes_pastel")]
        menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        link.remove_assets(self.game, settings=False)
        self.assertEqual([b"user", b"user"], [fp.read_bytes() for fp in mine])

    def test_broken_index_never_authorizes_cleanup(self):
        for data in (b"{}", b"{", b""):
            with self.subTest(data=data):
                put(self.assets / "mod-index.json", data)
                files = [put(self.assets / rel, b"user") for rel in ("audio/silence.mp3", "eyes_pastel/123456789abc_12345678.png", "cute/cursor_heart.png")]
                with self.assertRaisesRegex(OSError, "설치 목록"):
                    link.remove_assets(self.game, settings=False)
                self.assertTrue(all(fp.is_file() for fp in files))

    def test_copy_changed_before_replace_keeps_existing_file(self):
        folder = self.root / "source"
        src = put(folder / "assets/preview/first.png", b"first")
        dst = self.assets / "preview/first.png"
        menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        src.write_bytes(b"second")

        def changed(fp):
            if fp == dst:
                src.write_bytes(b"unexpected")

        with self.assertRaises(OSError):
            menu.deploy_loose_assets(self.root, self.game, folder, skins=False, before_replace=changed)
        self.assertEqual(b"first", dst.read_bytes())
        src.write_bytes(b"second")
        menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        self.assertEqual(b"second", dst.read_bytes())

    def test_multiple_sources_do_not_hide_late_user_edits(self):
        folder = self.root / "source"
        src = put(folder / "assets/preview/new.png", b"alpha")
        dst = self.assets / "preview/new.png"
        menu.deploy_loose_assets(self.root, self.game, folder, skins=False)
        src.write_bytes(b"beta")

        def changed(fp):
            if fp == dst:
                dst.write_bytes(b"revision")

        with self.assertRaises(OSError):
            menu.deploy_loose_assets(self.root, self.game, folder, skins=False, before_replace=changed)
        self.assertEqual(b"revision", dst.read_bytes())


class Recovery(unittest.TestCase):
    setUp = m.RepairState.setUp
    _link_folder = m.RepairState._link_folder

    def test_active_profile_preserved_after_reinstall(self):
        doc(self.active, {"mode": "original", "last_options": self.old["options"]})
        doc(self.bak / "installed-version.json", {"version": "1.4.3", "name_mode": "pinyin"})
        before = self.cfg.read_bytes()
        link.begin(self.bak, "apply")
        with patch.object(mm, "_collect_originals", return_value=({}, [], None)):
            result = mm.repair_mods(**self.common)
        self.assertEqual("ko_vanilla", result["mode"])
        self.assertEqual(before, self.cfg.read_bytes())
        self.assertEqual(self.old["options"], result["last_options"])

    def test_ko_repair_preserves_game_choices(self):
        doc(self.active, {"mode": "ko_vanilla", "last_options": self.old["options"]})
        before = self.cfg.read_bytes()
        link.begin(self.bak, "apply")
        result = mm.repair_mods(**self.common)
        self.assertEqual(before, self.cfg.read_bytes())
        self.assertEqual(self.old["options"], result["last_options"])

    def test_repair_after_second_interruption_preserves_choices(self):
        doc(self.active, {"mode": "ko_vanilla", "last_options": self.old["options"]})
        before = self.cfg.read_bytes()
        link.begin(self.bak, "apply")
        with patch.object(mm, "_apply_vanilla_bitmap_outline", side_effect=OSError("중단")):
            with self.assertRaises(OSError):
                mm.repair_mods(**self.common)
        recovered = mm.repair_mods(**self.common)
        self.assertTrue(recovered["repaired"])
        self.assertEqual(before, self.cfg.read_bytes())

    def test_user_requested_removal_resets_settings(self):
        doc(self.active, {"mode": "ko_vanilla", "last_options": self.old["options"]})
        link.begin(self.bak, "restore-ko")
        result = mm.repair_mods(**self.common)
        self.assertFalse(self.cfg.exists())
        self.assertEqual(self.old["options"], result["last_options"])

    def test_menu_failure_reverts_every_written_file(self):
        engine = put(self.game / "Asset/script/engine.cg", b"old-engine")
        bitmap = put(self.game / "Asset/shader/bitmap.cmgl", b"old-shader")
        extra = self.game / "Asset/mod/preview/added.png"
        stamp = put(self.mod / "ingame/install-state.json", b"stamp")
        original = {p: p.read_bytes() for p in (engine, bitmap, self.index, self.pic, stamp)}

        def fail(*args, before_replace=None, **kwargs):
            for path in (self.index, self.pic, extra, stamp):
                if before_replace is not None:
                    before_replace(path)
                link.write_atomic(path, b"new")
            link.write_atomic(engine, b"new")
            link.write_atomic(bitmap, b"new")
            raise OSError("기록 쓰기 실패")

        self.assertFalse(mm._keep_game_menu(self.game, self.app, self.mod, SimpleNamespace(install_ingame_runtime=fail), self.logs.append))
        self.assertEqual(original, {fp: fp.read_bytes() for fp in original})
        self.assertFalse(extra.exists())

    def test_orphan_when_current_is_modified_must_not_be_promoted(self):
        rel = "Asset/shader/normal.cmgl"
        doc(self.bak / "manifest.json", {"buildid": "10", "files": [m.file_info(self.bak, "Asset/data/data02.bin")]})
        put(self.game / rel, b"mod")
        orphan = put(self.mod / "original" / rel, b"unknown")
        mod = SimpleNamespace(old_normal_theme=lambda data: "night" if data == b"mod" else None)
        with patch.object(mm, "_optional_import", return_value=mod), self.assertRaises(RuntimeError):
            m._ensure_real(self.game, self.app, self.mod)
        self.assertFalse((self.mod / "manifest.json").exists())
        self.assertEqual(b"unknown", orphan.read_bytes())

    def test_current_game_build_newer_than_backup(self):
        doc(self.bak / "manifest.json", {"buildid": "10", "files": [m.file_info(self.bak, "Asset/data/data02.bin")]})
        put(self.game / "Asset/shader/demo.cmgl", b"new")
        with patch.object(mm, "check_steam_build", return_value=(False, "10", "11")), \
                patch.object(mm, "read_steam_buildid", return_value="11"), self.assertRaises(RuntimeError):
            m._ensure_real(self.game, self.app, self.mod)
        self.assertFalse((self.mod / "manifest.json").exists())

    def test_unversioned_mod_backup_not_used_for_newer_game(self):
        doc(self.bak / "manifest.json", {"buildid": "11", "files": [m.file_info(self.bak, "Asset/data/data02.bin")]})
        doc(self.mod / "manifest.json", {"steam_buildid": "", "files": [m.file_info(self.mod, "Asset/data/data00.bin")]})
        with self.assertRaisesRegex(RuntimeError, "판"):
            mm._verify_mod_manifest(self.mod)


if __name__ == "__main__":
    unittest.main()
