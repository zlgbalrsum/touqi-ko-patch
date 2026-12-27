"""가짜 게임 폴더에서 원복 전후의 원본·사용자 자료를 대조해요.

python -B mods/tests/test_restore_guard.py
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

MODS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(MODS), str(MODS.parent / "tools")]

import mods_link as link
import restore
import safe_io


def put(fp: Path, data: bytes = b"sample") -> Path:
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(data)
    return fp


def doc(fp: Path, obj: dict) -> Path:
    return put(fp, json.dumps(obj).encode())


def backup(root: Path, rel: str, data: bytes = b"original", build: str = "123") -> Path:
    name = Path(rel).name
    src = put(root / "original" / name, data)
    entry = {"name": name, "game_rel_path": rel, "backup_rel_path": "original/" + name,
             "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    doc(root / "manifest.json", {"buildid": build, "steam_buildid": build, "files": [entry]})
    return src


class RestoreGuard(unittest.TestCase):
    def setUp(self) -> None:
        work = tempfile.TemporaryDirectory(prefix="touqi-restore-")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.game = self.root / "game"
        self.bak = self.root / "patch" / "backup"
        self.mod = self.bak / "mods"
        self.assets = self.game / "Asset" / "mod"
        self.game.mkdir()
        self.rel = "Asset/data/data00.bin"
        self.shader = "Asset/shader/normal.cmgl"
        scope = contextlib.ExitStack()
        self.addCleanup(scope.close)
        scope.enter_context(patch.object(restore, "is_touqi_running", return_value=False))
        scope.enter_context(patch.object(tempfile, "gettempdir", return_value=str(self.root)))
        scope.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.errors = scope.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def test_user_files_survive(self) -> None:
        doc(self.assets / "mod-index.json", {"skin": {"x": "placed.png"}, "eyes": {"y": "blink.png"}})
        mine = ["audio/ui_click.wav", "audio/sound.mp3", "fonts/jua/mine.png", "preview/mine.png",
                "eyes_pastel/mine.png", "skin_princess/my.png", "shape_night/dark/mine.png"]
        ours = ["audio/silence.mp3", "audio/ui_click.mp3", "skin_princess/placed.png", "eyes_pastel/blink.png"]
        doc(self.assets / "mod-index.json", {"installed_files": {p: hashlib.sha256(b"sample").hexdigest() for p in ours}})
        for rel in mine + ours:
            put(self.assets / rel)
        link.remove_assets(self.game, settings=True)
        self.assertEqual(sorted(mine), sorted(p.relative_to(self.assets).as_posix()
                                             for p in self.assets.rglob("*") if p.is_file()))

    def test_install_manifest_keeps_user_edits(self) -> None:
        from ingame import patch_ingame_menu as menu

        source = self.root / "mods"
        for rel in ("audio/silence.mp3", "preview/test.png", "preview/custom.png"):
            put(source / "assets" / rel)
        cache = source / "skins/cache/meok"
        put(cache / "placed.png")
        doc(cache / "cache_manifest.json", {"schema_version": 9, "overrides": {"Graphics/UI/a.png": "placed.png"}})
        result = menu.deploy_loose_assets(self.root, self.game, source)
        self.assertNotIn("installed_files", result["compact_index"])
        index = json.loads((self.assets / "mod-index.json").read_text(encoding="utf-8"))
        self.assertEqual(4, len(index["installed_files"]))
        menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        ours = self.assets / "skin_meok/placed.png"
        for fp in (ours, self.assets / "audio/silence.mp3", self.assets / "preview/test.png"):
            fp.write_bytes(b"edited")
        unknown = put(self.assets / "preview/note.md")
        self.assertEqual(2, link.remove_assets(self.game, settings=False))
        self.assertEqual(b"edited", ours.read_bytes())
        self.assertEqual(b"edited", (self.assets / "preview/test.png").read_bytes())
        self.assertEqual(b"edited", (self.assets / "audio/silence.mp3").read_bytes())
        self.assertEqual(b"sample", unknown.read_bytes())
        self.assertEqual(0, link.remove_assets(self.game, settings=False))

    def test_no_mod_backup_needed_for_first_menu(self) -> None:
        doc(self.assets / "mod-index.json", {"v": 2})
        self.assertEqual({}, link.leftovers(self.mod, self.game))
        self.assertEqual([], link.stuck_shaders(self.mod, self.game))

    def test_new_index_cannot_claim_unregistered_names(self) -> None:
        doc(self.assets / "mod-index.json", {"installed_files": {}, "skin": {"a": "placed.png"}})
        mine = ["skin_night/placed.png", "eyes_pastel/123456789abc_12345678.png", "audio/silence.mp3"]
        for rel in mine:
            put(self.assets / rel, b"mine")
        link.remove_assets(self.game, settings=False)
        self.assertTrue(all((self.assets / rel).read_bytes() == b"mine" for rel in mine))

    def test_interrupted_first_copy_known_before_final_index(self) -> None:
        from ingame import patch_ingame_menu as menu

        source = self.root / "mods"
        put(source / "assets/preview/test.png", b"picture")
        original = menu._atomic_copy2

        def cut(src, dst, **kwargs):
            original(src, dst, **kwargs)
            raise OSError("쓰기 도중 중단")

        with patch.object(menu, "_atomic_copy2", side_effect=cut), self.assertRaises(OSError):
            menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        self.assertTrue(link.has_leftovers(self.game))
        self.assertTrue(link.unfinished(self.bak, self.game))
        self.assertTrue((self.assets / "preview/test.png").is_file())
        link.remove_assets(self.game, settings=False)
        self.assertFalse(self.assets.exists())

    def test_reinstall_does_not_replace_a_local_edit(self) -> None:
        from ingame import patch_ingame_menu as menu

        source = self.root / "mods"
        put(source / "assets/preview/test.png", b"picture")
        menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        local = put(self.assets / "preview/test.png", b"my-edit")
        with self.assertRaisesRegex(FileExistsError, "보존"):
            menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        self.assertEqual(b"my-edit", local.read_bytes())

    def test_no_changes_do_not_rewrite_the_index(self) -> None:
        from ingame import patch_ingame_menu as menu

        source = self.root / "mods"
        put(source / "assets/preview/test.png", b"same")
        menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        protected: list[Path] = []
        with patch.object(menu, "_atomic_write_bytes", side_effect=AssertionError("같은 목록을 다시 썼어요.")):
            info = menu.deploy_loose_assets(self.root, self.game, source, skins=False, before_replace=protected.append)
        self.assertEqual(([], 0, 1), (protected, info["copied_files"], info["skipped_files"]))

    def test_adopted_interruption_in_child_folder(self) -> None:
        link.begin(self.mod, "apply")
        self.assertEqual("apply", link.interrupted(self.bak, self.game))
        link.finish(self.bak)
        self.assertFalse(link.unfinished(self.bak, self.game))

    def test_interruption_outside_data_and_bad_index(self) -> None:
        for folder in ["script", "font", "shader", "shader/effect"]:
            with self.subTest(folder=folder):
                marker = doc(self.game / "Asset" / folder / ".touqi-swap.123.456.json", {"done": False})
                self.assertTrue(link.unfinished(self.bak, self.game))
                link.clear_interrupted(self.game)
                self.assertFalse(marker.exists())
        put(self.game / "Asset/data/filemap.bin", b"broken")
        self.assertTrue(link.unfinished(self.bak, self.game))

    def test_last_unsafe_shader_is_not_an_empty_adoption(self) -> None:
        backup(self.bak, "Asset/data/data03.bin")
        old = self.root / "touqi-mods" / "backups"
        put(old.parent / "mod_manager.py")
        src = backup(old, self.shader, data=b"mod-shader")
        put(self.game / self.shader, b"normal")
        with patch.object(link, "is_mod_shader", side_effect=lambda rel, fp: fp.read_bytes() == b"mod-shader"):
            self.assertFalse(link.adopt_old_state(self.mod, self.game))
        self.assertFalse((self.mod / "manifest.json").exists())
        self.assertEqual(b"mod-shader", src.read_bytes())

    def test_different_temporary_folders_still_conflict(self) -> None:
        other = self.root / "temporary"
        other.mkdir()
        with link.write_lock(self.game), patch.object(tempfile, "gettempdir", return_value=str(other)):
            with self.assertRaises(RuntimeError):
                with link.write_lock(self.game):
                    self.fail("임시 폴더가 달라도 같은 대상은 먼저 잠가야 해요.")

    def test_second_process_cannot_enter_using_another_temp(self) -> None:
        other = self.root / "other"
        other.mkdir()
        code = (
            "from pathlib import Path\nimport sys, tempfile\n"
            "sys.path.insert(0,sys.argv[1]);tempfile.tempdir=sys.argv[3]\n"
            "import mods_link as link\n"
            "try:\n    with link.write_lock(Path(sys.argv[2])): print('entered')\n"
            "except RuntimeError: print('busy')"
        )

        def run() -> str:
            return subprocess.run([sys.executable, "-B", "-c", code, str(MODS.parent / "tools"),
                                   str(self.game), str(other)], capture_output=True, text=True, check=True,
                                  timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()

        with link.write_lock(self.game):
            self.assertEqual("busy", run())
        self.assertEqual("entered", run())

    def test_old_state_gets_the_legacy_lock_first(self) -> None:
        doc(self.mod / "active-mods.json", {"mode": "modded"})
        with link.write_lock(self.mod, self.game):
            self.assertEqual([(self.mod / ".write.lock").resolve()], [Path(f.name).resolve() for f in link._OLD_LOCKS])
        self.assertFalse((self.game / ".write.lock").exists())

    def test_unrelated_temporary_files_remain(self) -> None:
        mine = put(self.game / "Asset/data/.notes.txt.prev.1.2")
        ours = put(self.game / "Asset/shader/effect/.shake.cmgl.prev.1.2")
        link.clear_interrupted(self.game)
        self.assertTrue(mine.exists())
        self.assertFalse(ours.exists())

    def test_existing_temp_remains_on_name_collision(self) -> None:
        fp = put(self.root / "data")
        other = put(self.root / f".data.tmp.{os.getpid()}.9", b"held")
        with patch.object(link.time, "time_ns", return_value=9), self.assertRaises(FileExistsError):
            link.write_atomic(fp, b"new")
        self.assertEqual(b"held", other.read_bytes())
        self.assertEqual(b"sample", fp.read_bytes())

    def test_unlisted_target_rejected(self) -> None:
        backup(self.bak, "Asset/mod/personal.txt")
        dst = put(self.game / "Asset/mod/personal.txt", b"user")
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True)
        self.assertEqual(b"user", dst.read_bytes())

    def test_partial_install_can_resume_after_a_changed_file(self) -> None:
        from ingame import patch_ingame_menu as menu

        source = self.root / "mods"
        src = put(source / "assets/preview/test.png", b"old")
        menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        src.write_bytes(b"updated")
        put(source / "assets/preview/other.png", b"two")
        original = menu._atomic_copy2

        def fail_after_copy(src, dst, **kwargs):
            original(src, dst, **kwargs)
            if dst.name == "test.png":
                raise PermissionError("중단")

        with patch.object(menu, "_atomic_copy2", side_effect=fail_after_copy), self.assertRaises(OSError):
            menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        self.assertTrue(link.unfinished(self.bak, self.game))
        menu.deploy_loose_assets(self.root, self.game, source, skins=False)
        self.assertFalse(link.unfinished(self.bak, self.game))
        self.assertEqual(b"updated", (self.assets / "preview/test.png").read_bytes())
        link.remove_assets(self.game, settings=False)
        self.assertFalse(self.assets.exists())

    def test_write_is_flushed_before_replacement(self) -> None:
        fp = put(self.root / "state")
        with patch.object(os, "fsync", side_effect=OSError("저장 공간 부족")), self.assertRaises(OSError):
            link.write_atomic(fp, b"updated")
        self.assertEqual(b"sample", fp.read_bytes())

    def test_legacy_assets_without_index_are_untouched(self) -> None:
        item = put(self.assets / "audio/silence.mp3")
        self.assertEqual(0, link.remove_assets(self.game, settings=False))
        self.assertEqual(b"sample", item.read_bytes())

    def test_never_restore_a_save(self) -> None:
        rel = "Asset/save/user"
        src = backup(self.bak, rel)
        before = put(self.game / rel, b"user")
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True)
        self.assertEqual((b"original", b"user"), (src.read_bytes(), before.read_bytes()))

    def test_skip_link_without_changing_permissions(self) -> None:
        item = put(self.game / "Asset/save/touqi_mod_cfg")
        # 이 PC에 링크 만들기 권한이 없어도 링크에 쓰려는 시도를 잡아요.
        original = link._is_link
        with patch.object(link, "_is_link", side_effect=lambda fp: fp == item or original(fp)), \
                patch.object(Path, "chmod", side_effect=AssertionError("바깥 파일에 쓰면 안 돼요.")):
            link.remove_assets(self.game, settings=True)
        self.assertTrue(item.exists())

    def test_unreadable_shader_tool_preserves_adopted_backup(self) -> None:
        original = backup(self.mod, self.shader)
        put(self.game / self.shader, b"new-shader")
        with patch.dict(sys.modules, {"skins": None, "skins.patch_shaders": None}):
            link._drop_stale_shaders(self.mod, self.game)
            self.assertTrue(original.is_file())
            self.assertIsNotNone(link._entries(self.mod))
            self.assertIn(self.shader, link.stuck_shaders(self.mod, self.game))

    def test_pack_without_index_or_known_build_stops(self) -> None:
        backup(self.mod, self.rel, build="")
        put(self.game / self.rel, b"changed")
        with self.assertRaises(RuntimeError):
            link.leftovers(self.mod, self.game)

    def test_only_confirmed_pack_is_restored(self) -> None:
        backup(self.bak, "Asset/data/data02.bin")
        src = backup(self.mod, self.rel)
        put(self.game / self.rel, b"changed")
        self.assertEqual({self.rel: src}, link.leftovers(self.mod, self.game))
        backup(self.mod, self.rel, build="older")
        self.assertEqual({}, link.leftovers(self.mod, self.game))

    def test_old_standard_shader_is_not_proof_for_another_build(self) -> None:
        from skins import patch_shaders

        backup(self.bak, "Asset/data/data02.bin", build="20")
        self.enterContext(patch.dict(patch_shaders.OLD_NORMAL_SHA256, {patch_shaders.sha256_bytes(b"old-skin"): "princess"}))
        current = put(self.game / self.shader, b"old-skin")
        previous = backup(self.mod, self.shader, data=b"old-version", build="10")
        before = current.read_bytes()
        self.assertTrue(link.is_mod_shader(self.shader, current))
        self.assertEqual({}, link.leftovers(self.mod, self.game))
        self.assertIn(self.shader, link.stuck_shaders(self.mod, self.game))
        self.assertEqual(b"old-version", previous.read_bytes())
        self.assertEqual(before, current.read_bytes())
        matching = backup(self.mod, self.shader, data=b"confirmed", build="20")
        self.assertEqual({self.shader: matching}, link.leftovers(self.mod, self.game))

    def test_backup_switch_reacquires_legacy_lock_once(self) -> None:
        put(self.mod / ".write.lock")
        with link.write_lock(self.mod):
            link.release_old_locks(self.bak)
            self.bak.rename(self.bak.with_name("backup-10"))
            doc(self.bak / "installed-version.json", {"version": "0.0.0"})
            link.refresh_old_locks(self.bak)
            link.refresh_old_locks(self.bak)
            self.assertEqual(1, len(link._OLD_LOCKS))
            with (self.mod / ".write.lock").open("a+b") as other, self.assertRaises(OSError):
                link._lock_byte(other, on=True)
        self.assertFalse(link._OLD_TARGETS)

    def test_unlocked_backup_refresh_cannot_create_legacy_folder(self) -> None:
        self.bak.mkdir(parents=True)
        link.refresh_old_locks(self.bak)
        self.assertFalse(self.mod.exists())
        with link.write_lock(self.mod):
            link.refresh_old_locks(self.bak)
            self.assertFalse(self.mod.exists())

    def test_unrecognised_old_shader_preserves_clean_copy(self) -> None:
        src = backup(self.mod, self.shader)
        put(self.game / self.shader, b"old")
        with patch.object(link, "is_mod_shader", return_value=False):
            link._drop_stale_shaders(self.mod, self.game)
        self.assertEqual(b"original", src.read_bytes())

    def test_main_manifest_wins(self) -> None:
        backup(self.bak, self.rel)
        backup(self.mod, self.rel, data=b"obsolete")
        self.assertEqual({}, link.leftovers(self.mod, self.game))

    def test_duplicate_target_stops_before_write(self) -> None:
        backup(self.bak, self.rel)
        dst = put(self.game / self.rel, b"before")
        other = put(self.bak / "other.bin", b"obsolete")
        called = []
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True, extra={self.rel.replace("/", "\\"): other},
                            before_write=lambda: called.append(True))
        self.assertEqual((b"before", []), (dst.read_bytes(), called))

    def test_extra_cannot_restore_onto_itself(self) -> None:
        backup(self.bak, self.rel)
        dst = put(self.game / self.shader, b"before")
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True, extra={self.shader: dst})
        self.assertFalse((self.game / self.rel).exists())

    def test_empty_manifests(self) -> None:
        doc(self.mod / "manifest.json", {"files": []})
        doc(self.bak / "manifest.json", {"files": []})
        self.assertIsNone(link._entries(self.mod))
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True)

    def test_font_fallback_does_not_overwrite_manifest(self) -> None:
        rel = "Asset/font/msyh.ttc"
        backup(self.bak, rel)
        put(self.bak / "msyh.ttc", b"obsolete")
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        txn = restore.SwapTxn()
        self.assertEqual(0, restore._restore_all(args, txn))
        txn.commit()
        self.assertEqual(b"original", (self.game / rel).read_bytes())

    def test_copy_failure_restores_previous_directory(self) -> None:
        old = put(self.mod / "active-mods.json", b"previous")
        source = self.root / "source"
        put(source / "next")
        move = os.replace

        def locked(src, dst):
            if Path(dst) == self.mod and ".tmp." in Path(src).name:
                raise PermissionError("잠김")
            return move(src, dst)

        with patch.object(os, "replace", side_effect=locked), patch.object(link.time, "sleep"):
            with self.assertRaises(PermissionError):
                link.copy_tree_atomically(source, self.mod)
        self.assertEqual(b"previous", old.read_bytes())
        self.assertEqual(["mods"], [p.name for p in self.bak.iterdir()])

    def test_copy_is_writable_but_source_untouched(self) -> None:
        fp = put(self.root / "source" / "state")
        fp.chmod(0o444)
        link.copy_tree_atomically(fp.parent, self.mod)
        self.assertFalse(fp.stat().st_mode & stat.S_IWRITE)
        self.assertTrue((self.mod / fp.name).stat().st_mode & stat.S_IWRITE)

    def test_transient_lock_is_retried(self) -> None:
        original = put(self.mod / "active-mods.json", b"first")
        src = put(self.root / "source" / "state")
        move, calls = os.replace, []

        def locked_once(new, dst):
            if Path(dst) == self.mod and not calls:
                calls.append(1)
                raise PermissionError("잠김")
            return move(new, dst)

        with patch.object(os, "replace", side_effect=locked_once), patch.object(link.time, "sleep"):
            link.copy_tree_atomically(src.parent, self.mod)
        self.assertEqual(1, len(calls))
        self.assertEqual(b"sample", (self.mod / "state").read_bytes())
        self.assertEqual([b"first"], [fp.read_bytes() for fp in self.bak.glob("mods.old-*/" + original.name)])

    def test_copy_rejects_nested_or_linked_source_before_replacing(self) -> None:
        src = put(self.root / "source" / "nested" / "content")
        old = put(self.mod / "active-mods.json", b"first")
        original = link._is_link
        with patch.object(link, "_is_link", side_effect=lambda fp: fp == src.parent or original(fp)):
            with self.assertRaises(ValueError):
                link.copy_tree_atomically(src.parent.parent, self.mod)
        with self.assertRaises(ValueError):
            link.copy_tree_atomically(self.bak, self.mod)
        self.assertEqual(b"first", old.read_bytes())

    def test_previous_copy_missing_is_not_success(self) -> None:
        dst = put(self.game / self.rel)
        txn = restore.SwapTxn()
        txn.swap_in(put(self.root / "next", b"next"), dst)
        dst.with_name(dst.name + txn.SUFFIX).rename(self.root / "held")
        self.assertEqual([dst.name], txn.rollback())

    def test_mixed_relative_and_absolute_preserves_first(self) -> None:
        dst = put(self.game / self.rel)
        txn = restore.SwapTxn()
        with contextlib.chdir(self.game):
            txn.swap_in(put(self.root / "next", b"next"), Path(self.rel))
            txn.swap_in(put(self.root / "last", b"last"), dst)
        self.assertEqual([], txn.rollback())
        self.assertEqual(b"sample", dst.read_bytes())

    def test_readonly_next_and_previous(self) -> None:
        dst = put(self.game / self.rel)
        txn = restore.SwapTxn()
        put(dst.with_name(dst.name + txn.SUFFIX)).chmod(0o444)
        txn.protect(dst)
        dst.write_bytes(b"changed")
        dst.chmod(0o444)
        self.assertEqual([], txn.rollback())
        self.assertEqual(b"sample", dst.read_bytes())

    def test_readonly_write_and_cleanup(self) -> None:
        fp = put(self.game / "Asset/data/.data00.bin.prev.3.4")
        fp.chmod(0o444)
        link.write_atomic(fp, b"new")
        self.assertEqual(b"new", fp.read_bytes())
        fp.chmod(0o444)
        link.clear_interrupted(self.game)
        self.assertFalse(fp.exists())

    def test_same_old_lock_is_only_held_once(self) -> None:
        put(self.mod / ".write.lock")
        with link.write_lock(self.mod, self.mod):
            self.assertEqual(1, len(link._OLD_LOCKS))
        self.assertEqual([], link._OLD_LOCKS)

    def test_direct_restore_respects_lock(self) -> None:
        backup(self.bak, self.rel)
        argv = ["restore.py", "--backup-dir", str(self.bak), "--game-dir", str(self.game), "--apply"]
        with patch.object(sys, "argv", argv), patch.object(restore, "default_work_dir", return_value=self.root), \
                link.write_lock(self.game):
            self.assertEqual(1, restore.main())
        self.assertFalse((self.game / self.rel).exists())

    def test_direct_restore_dry_run_and_success(self) -> None:
        backup(self.bak, self.rel)
        font = put(self.bak / "msyh.ttc", b"fallback")
        self.enterContext(patch.object(link, "EXPECTED_MSYH_SHA256", hashlib.sha256(font.read_bytes()).hexdigest()))
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=False, force_version=False)
        self.assertEqual(0, restore._execute(args))
        self.assertEqual([], list(self.game.iterdir()))
        self.assertFalse((self.bak / "in-progress.json").exists())
        args.apply = True
        self.assertEqual(0, restore._execute(args))
        self.assertEqual(b"original", (self.game / self.rel).read_bytes())
        self.assertEqual(font.read_bytes(), (self.game / "Asset/font/msyh.ttc").read_bytes())
        self.assertFalse((self.bak / "in-progress.json").exists())
        link.begin(self.bak, "apply")
        self.assertEqual(0, restore._execute(args))
        self.assertEqual("apply", link.interrupted(self.bak, self.game))

    def test_interrupted_restore_rolls_back_all(self) -> None:
        backup(self.bak, self.rel)
        dst = put(self.game / self.rel, b"first")
        put(self.bak / "msyh.ttc")
        self.enterContext(patch.object(link, "EXPECTED_MSYH_SHA256", hashlib.sha256(b"sample").hexdigest()))
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        original = restore.SwapTxn.swap_in

        def interrupted(txn, src, target):
            if target.name == "msyh.ttc":
                raise PermissionError("잠김")
            return original(txn, src, target)

        with patch.object(restore.SwapTxn, "swap_in", interrupted):
            self.assertEqual(1, restore._execute(args))
        self.assertEqual(b"first", dst.read_bytes())
        self.assertFalse((self.bak / "in-progress.json").exists())
        self.assertEqual([], list(self.game.rglob("*.touqi-prev")))

    def test_direct_rerun_after_a_partial_restore(self) -> None:
        original = backup(self.bak, self.rel)
        dst = put(self.game / self.rel, original.read_bytes())
        prev = put(dst.with_name(dst.name + restore.SwapTxn.SUFFIX), b"previous")
        pending = put(dst.with_name(f".{dst.name}.tmp.12.34"), b"partial")
        keep = put(dst.with_name(f".{dst.name}.tmp.saved"), b"mine")
        link.begin(self.bak, "restore")
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        self.assertEqual(0, restore._execute(args))
        self.assertFalse((self.bak / "in-progress.json").exists())
        self.assertFalse(prev.exists() or pending.exists())
        self.assertEqual(b"mine", keep.read_bytes())
        self.assertEqual(original.read_bytes(), dst.read_bytes())

    def test_retry_does_not_claim_a_clean_start_when_it_failed(self) -> None:
        backup(self.bak, self.rel)
        put(self.game / self.rel, b"changed")
        link.begin(self.bak, "restore")
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        with patch.object(restore.SwapTxn, "swap_in", side_effect=OSError("잠김")):
            self.assertEqual(1, restore._execute(args))
        self.assertIn("이전", self.errors.getvalue())
        self.assertEqual("restore", link.interrupted(self.bak, self.game))

    def test_apply_api_has_its_own_lock(self) -> None:
        backup(self.bak, self.rel)
        with link.write_lock(self.game), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True)
        self.assertFalse((self.game / self.rel).exists())

    def test_old_manifest_uses_game_app_id(self) -> None:
        game = self.root / "library" / "common" / "toy"
        game.mkdir(parents=True)
        put(game.parent.parent / f"appmanifest_{link.STEAM_APPID}.acf", b'"buildid" "2"')
        for missing in (None, "", 0, "bad"):
            with self.subTest(value=missing):
                self.assertTrue(restore._build_changed_message({"buildid": "1", "steam_appid": missing}, game))

    def test_malformed_or_foreign_app_id_cannot_skip_the_real_build(self) -> None:
        backup(self.bak, self.rel, build="10")
        dest = put(self.game / self.rel, b"new20")
        manifest = self.bak / "manifest.json"
        original = json.loads(manifest.read_text())
        for value in (None, "", "invalid", 0, -2, True, 1.5, 1, "123"):
            with self.subTest(value=value):
                doc(manifest, original if value is None else {**original, "steam_appid": value})
                dest.write_bytes(b"new20")
                steam = lambda game, appid: "20" if appid == link.STEAM_APPID else None
                with patch.object(restore, "read_steam_buildid", side_effect=steam), self.assertRaisesRegex(RuntimeError, "업데이트"):
                    restore.restore(self.bak, self.game, True, force_version=True)
                self.assertEqual(b"new20", dest.read_bytes())
                self.assertFalse(dest.with_name(dest.name + restore.SwapTxn.SUFFIX).exists())

    def test_backup_without_build_cannot_replace_a_known_game(self) -> None:
        backup(self.bak, self.rel, build="")
        dest = put(self.game / self.rel, b"new20")
        with patch.object(restore, "read_steam_buildid", return_value="20"), self.assertRaisesRegex(RuntimeError, "판"):
            restore.restore(self.bak, self.game, True)
        self.assertEqual(b"new20", dest.read_bytes())

    def test_steam_change_during_restore_preflight_blocks_first_copy(self) -> None:
        backup(self.bak, self.rel, build="10")
        dest = put(self.game / self.rel, b"existing")
        index = put(self.game / "Asset/data/filemap.bin", b"stock10")
        current = ["10"]

        def update():
            current[0] = "20"
            index.write_bytes(b"stock20")
            dest.write_bytes(b"new20")
            return False

        with patch.object(restore, "read_steam_buildid", side_effect=lambda *_: current[0]), \
                patch.object(restore, "is_touqi_running", side_effect=update), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True, force_version=True)
        self.assertEqual(b"new20", dest.read_bytes())
        self.assertEqual(b"stock20", index.read_bytes())

    def test_filemap_change_alone_blocks_direct_restore(self) -> None:
        backup(self.bak, self.rel, build="10")
        dest = put(self.game / self.rel, b"new")
        index = put(self.game / "Asset/data/filemap.bin", b"same-size1")

        def update():
            index.write_bytes(b"same-size2")
            return False

        with patch.object(restore, "read_steam_buildid", return_value="10"), \
                patch.object(restore, "is_touqi_running", side_effect=update), self.assertRaisesRegex(RuntimeError, "위치표"):
            restore.restore(self.bak, self.game, True, force_version=True)
        self.assertEqual(b"new", dest.read_bytes())

    @unittest.skipUnless(sys.platform == "win32", "윈도우 세션 잠금")
    def test_other_session_denial_is_reported_as_busy(self) -> None:
        import ctypes

        with patch.object(ctypes, "WinDLL") as native:
            create = native.return_value.CreateMutexW
            create.return_value = 0
            with patch.object(ctypes, "get_last_error", return_value=5):
                with self.assertRaisesRegex(RuntimeError, "다른 창"):
                    with link.write_lock(self.game):
                        self.fail("이미 잠긴 폴더에 들어갔어요.")
            self.assertTrue(create.call_args.args[2].startswith("Global\\"))

    def test_legacy_lock_is_restored_after_backup_adoption(self) -> None:
        put(self.mod / ".write.lock")
        src = self.root / "sibling"
        doc(src / "active-mods.json", {"mode": "modded"})
        with link.write_lock(self.game, self.mod):
            link.copy_tree_atomically(src, self.mod)
            self.assertTrue((self.mod / ".write.lock").is_file())
            with (self.mod / ".write.lock").open("a+b") as other, self.assertRaises(OSError):
                link._lock_byte(other, on=True)
        with (self.mod / ".write.lock").open("a+b") as other:
            link._lock_byte(other, on=True)
            link._lock_byte(other, on=False)

    def test_legacy_lock_is_restored_after_failed_backup_adoption(self) -> None:
        put(self.mod / ".write.lock")
        source = put(self.root / "sibling" / "index")
        replace = link.replace_owned

        def fail_new(src, dst):
            if Path(dst) == self.mod and ".tmp." in Path(src).name:
                raise PermissionError("잠김")
            return replace(src, dst)

        with link.write_lock(self.mod), patch.object(link, "replace_owned", side_effect=fail_new):
            with self.assertRaises(PermissionError):
                link.copy_tree_atomically(source.parent, self.mod)
            with (self.mod / ".write.lock").open("a+b") as other, self.assertRaises(OSError):
                link._lock_byte(other, on=True)

    def test_bad_font_stops_before_game_changes(self) -> None:
        backup(self.bak, self.rel)
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        for raw in (b"", b"wrong"):
            with self.subTest(length=len(raw)):
                put(self.bak / "msyh.ttc", raw)
                self.assertEqual(1, restore._execute(args))
                self.assertFalse((self.game / self.rel).exists())
                self.assertFalse((self.game / "Asset/font/msyh.ttc").exists())

    def test_healthy_legacy_fallback_wins_over_corrupt_copy(self) -> None:
        import patch_bitmap_shader

        backup(self.bak, self.rel)
        args = Namespace(backup_dir=self.bak, game_dir=self.game, apply=True, force_version=False)
        put(self.bak / "msyh.ttc", b"wrong")
        put(self.bak / "original/msyh.ttc", b"font")
        put(self.bak / "original/bitmap.cmgl", b"wrong")
        put(self.bak / "bitmap.cmgl", b"shader")
        with patch.object(patch_bitmap_shader, "ORIGINAL_SHA256", hashlib.sha256(b"shader").hexdigest()), \
                patch.object(link, "EXPECTED_MSYH_SHA256", hashlib.sha256(b"font").hexdigest()):
            self.assertEqual(0, restore._execute(args))
        self.assertEqual(b"font", (self.game / "Asset/font/msyh.ttc").read_bytes())
        self.assertEqual(b"shader", (self.game / "Asset/shader/bitmap.cmgl").read_bytes())

    def test_extra_is_rechecked_against_its_manifest(self) -> None:
        backup(self.bak, "Asset/data/data03.bin")
        extra = backup(self.mod, self.rel)
        selected = link.leftovers(self.mod, self.game)
        self.assertEqual({self.rel: extra}, selected)
        extra.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True, extra=selected)
        self.assertFalse((self.game / self.rel).exists())

    def test_direct_restore_rejects_the_save_folder_itself(self) -> None:
        backup(self.bak, "Asset/save")
        with self.assertRaises(ValueError):
            restore.restore(self.bak, self.game, True)
        self.assertFalse((self.game / "Asset/save").exists())

    def test_safeguard_does_not_change_link_target_permissions(self) -> None:
        fp = put(self.root / "link-example")
        with patch.object(Path, "is_symlink", return_value=True), \
                patch.object(os, "chmod", side_effect=AssertionError("바깥 파일 속성을 바꾸면 안 돼요.")):
            self.assertFalse(safe_io.remove_file(fp))
        self.assertTrue(fp.exists())

    def test_direct_legacy_lock_also_covers_separate_temp_folders(self) -> None:
        other = self.root / "legacy-other"
        other.mkdir()
        with link.write_lock(self.game), patch.object(tempfile, "gettempdir", return_value=str(other)):
            with self.assertRaises(RuntimeError):
                with safe_io.lock_folders(self.game):
                    self.fail("구판 보조 잠금도 같은 작업을 막아야 해요.")

    def test_damaged_legacy_backup_stops(self) -> None:
        doc(self.mod / "active-mods.json", {"mode": "ko_vanilla", "ingame_menu": True, "options": {}})
        put(self.mod / "manifest.json", b"{")
        with self.assertRaises(RuntimeError):
            link.leftovers(self.mod, self.game)

    def test_unfinished_with_broken_backup_stops(self) -> None:
        doc(self.mod / "manifest.json", {"files": []})
        link.begin(self.bak, "apply")
        with self.assertRaises(RuntimeError):
            link.leftovers(self.mod, self.game)

    def test_missing_source_keeps_previous(self) -> None:
        prev = put(self.root / "prev")
        with self.assertRaises(OSError):
            safe_io.keep_copy(self.root / "missing", prev)
        self.assertEqual(b"sample", prev.read_bytes())

    def test_same_source_keeps_previous(self) -> None:
        prev = put(self.root / "prev")
        with self.assertRaises(ValueError):
            safe_io.keep_copy(prev, prev)
        self.assertEqual(b"sample", prev.read_bytes())

    def test_copy_writable_replaces_readonly_target(self) -> None:
        dst = put(self.root / "previous")
        dst.chmod(0o444)
        safe_io.copy_writable(put(self.root / "next", b"new"), dst)
        self.assertEqual(b"new", dst.read_bytes())

    def test_failed_copy_protects_previous(self) -> None:
        old = put(self.root / "prev", b"held")
        src = put(self.root / "src")
        with patch.object(safe_io, "replace_file", side_effect=PermissionError("잠김")):
            with self.assertRaises(PermissionError):
                safe_io.keep_copy(src, old)
        self.assertEqual(b"held", old.read_bytes())
        self.assertEqual(b"sample", src.read_bytes())
        self.assertEqual([], list(self.root.glob("*.tmp.*")))


if __name__ == "__main__":
    unittest.main()
