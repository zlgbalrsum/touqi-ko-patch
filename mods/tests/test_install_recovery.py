"""두칠 설치 중단·재시도 확인. 실제 게임·저장 자료·서버는 쓰지 않아요.

    python -B mods/tests/test_install_recovery.py
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import run as run_python
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import install as app  # noqa: E402
from pack import FileMapEntry, serialize_filemap  # noqa: E402


def put(path: Path, data: bytes | dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
    return path


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class InstallCase(unittest.TestCase):
    def setUp(self):
        stack = self.stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        box = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="touqi-install-test-")))
        self.home, self.game = box / "kit", box / "game"
        self.data = self.game / "Asset/data"
        self.backup = self.home / "backup"
        self.pdata = self.home / "patch-data"
        self.updates = self.home / "updates"
        self.args = argparse.Namespace(
            backup_dir=self.backup, no_text=True, no_fonts=True, no_images=True, no_shader=True,
            yes=True, force_version=False, no_update=False, name_mode=None,
            update_only=False, dry_run=False, mod_menu=None, restore=False,
        )
        self.meta = dict(
            github_repo="test/project", patch_version="1.3.0", steam_buildid="20",
            progress=dict(items_pct=100, done_items=1, total_items=1),
            expected_originals={"filemap.bin": {"sha256": digest(b"orig")}},
        )
        put(self.pdata / "translations.json", {})
        put(self.pdata / "meta.json", self.meta)
        put(self.data / "filemap.bin", b"orig")
        self.std = io.StringIO()
        stack.enter_context(contextlib.redirect_stdout(self.std))
        stack.enter_context(contextlib.redirect_stderr(self.std))
        stack.enter_context(patch.object(tempfile, "tempdir", str(box)))
        stack.enter_context(patch.object(app, "PATCH_ROOT", self.home))
        stack.enter_context(patch.object(app, "SCRIPT_DIR", self.home / "scripts"))
        stack.enter_context(patch.object(app, "read_steam_buildid", return_value="20"))
        stack.enter_context(patch.object(app, "is_touqi_running", return_value=False))
        stack.enter_context(patch.object(app.mods_link, "adopt_old_state", return_value=False))
        self.network = stack.enter_context(patch.object(app.urllib.request, "urlopen", side_effect=OSError("offline")))
        self.spawn = stack.enter_context(patch.object(app.subprocess, "run"))
        self.spawn.return_value.returncode = 0

    def record(self, version, folder=None):
        root = folder or self.backup
        put(root / "installed-version.json", dict(version=version, steam_buildid="20",
                                                    name_mode="pinyin", mod_menu=False))
        self.manifest(root)

    def manifest(self, root, build="20"):
        put(root / "original/filemap.bin", b"orig")
        put(root / "manifest.json", {"buildid": build, "files": [
            dict(name="filemap.bin", size=4, sha256=digest(b"orig"),
                 backup_rel_path="original/filemap.bin", game_rel_path="Asset/data/filemap.bin"),
        ]})

    def cached(self, version, omit=None):
        folder = self.updates / ("v" + version)
        contents = {"scripts/install.py": b"new", "patch-data/meta.json": b"{}", "patch-data/translations.json": b"{}"}
        marker = {"version": version, "files": {k: digest(v) for k, v in contents.items() if k != "patch-data/translations.json"}}
        put(folder / ".verified.json", marker)
        for path, data in contents.items():
            if path != omit:
                put(folder / path, data)
        return folder

    def install(self, menu=None):
        # 합성 위치표만 바꿔요. 글·그림·글꼴 재료는 읽지 않아요.
        def build(out_dir, **_):
            put(out_dir / "filemap.bin", b"new")
            return {"repack": {"written_files": ["filemap.bin"]}}

        with patch.multiple(app, load_speaker_glossary=lambda _: {}, load_story_names=lambda *_: {},
                            load_portrait_edges=lambda _: {}, build_patched=build,
                            _check_free_space=lambda *_: None, _add_mod_menu=menu or (lambda *_, **__: (False, "malgun"))):
            return app._execute_install(self.args, self.game, self.pdata, self.meta)

    def update(self):
        return app._check_and_run_update(self.meta, self.backup, self.game, self.args)

    def test_older_sibling_is_not_allowed_to_overwrite(self):
        self.record("1.3.0")
        self.record("1.4.2", self.home.parent / "new/backup")
        put(self.data / "filemap.bin", b"patched")
        with self.assertRaisesRegex(RuntimeError, "1.4.2"):
            self.install()
        self.assertEqual((self.data / "filemap.bin").read_bytes(), b"patched")

    def test_reverted_clean_game_can_install(self):
        self.record("1.4.2", self.home.parent / "new/backup")
        self.assertEqual(self.install(), 0)

    def test_cache_does_not_downgrade(self):
        self.cached("1.4.0")
        self.assertIsNone(app._find_newer_cached_installer(self.home, "1.3.0", "1.4.2"))

    def test_cache_missing_translation_is_not_used(self):
        self.cached("1.4.2", omit="patch-data/translations.json")
        self.assertIsNone(app._find_newer_cached_installer(self.home, "1.3.0"))

    def test_refetch_installed_version_when_only_older_cache_remains(self):
        self.record("1.4.2")
        self.cached("1.4.0")
        self.network.side_effect = None
        self.network.return_value = io.BytesIO(b"{}")
        latest = {"version": "1.4.2", "steam_buildid": "20", "game_update": None}
        with patch.object(app, "_validate_latest_manifest", return_value=latest), \
                patch.object(app, "_download_verified_zip", side_effect=OSError("offline")) as download:
            with self.assertRaisesRegex(RuntimeError, "1.4.2"):
                self.update()
            download.assert_called_once()
        self.spawn.assert_not_called()

    def test_offline_retry_uses_newer_verified_cache(self):
        self.record("1.3.0")
        folder = self.cached("1.4.2")
        self.assertEqual(self.update(), 0)
        self.assertIn(str(folder / "scripts/install.py"), self.spawn.call_args.args[0])

    def test_update_only_forwarded_without_resetting_options(self):
        self.args.update_only = True
        self.args.mod_menu = False
        self.args.name_mode = "pinyin"
        self.assertEqual(app._run_forwarded_installer(self.home / "dummy.py", self.backup, self.game, self.args), 0)
        for option in ("--update-only", "--no-mod-menu", "--no-update", "--name-mode", "pinyin"):
            self.assertIn(option, self.spawn.call_args.args[0])

    def test_preserve_backup_on_reextract(self):
        folder = self.cached("1.4.2")
        copy = put(folder / "backup/original/data05.bin", b"keep")
        with patch.object(app, "_safe_extract_zip", return_value={}):
            with self.assertRaisesRegex((RuntimeError, ValueError), "백업"):
                app._extract_update_atomically(self.home, self.home / "fake.zip", self.updates, folder,
                                               "1.4.2", "0" * 64, ())
        self.assertEqual(copy.read_bytes(), b"keep")

    def test_preserve_unpacked_stage_during_concurrent_update(self):
        stage = put(self.updates / ".tmp-v1.4.2-11-22/part", b"writing")
        with app.mods_link.write_lock(self.updates):
            app._prune_old_updates(self.backup, "1.4.2")
        self.assertEqual(stage.read_bytes(), b"writing")

    def test_cancel_download_cleans_only_own_temp(self):
        self.network.side_effect = None
        self.network.return_value.__enter__.return_value.read.side_effect = [b"x", KeyboardInterrupt()]
        self.network.return_value.__enter__.return_value.geturl.return_value = "https://github.com/test/project"
        temp = self.updates / "_tmp"
        keep = put(temp / "other", b"keep")
        with self.assertRaises(KeyboardInterrupt):
            app._download_verified_zip(dict(asset_name="demo.zip", size_bytes=2,
                                           download_url="https://github.com/test/project"), "test", temp)
        self.assertEqual(list(temp.iterdir()), [keep])

    def test_relay_falls_back_on_missing_translations(self):
        folder = self.cached("1.4.2", omit="patch-data/translations.json")
        entry = self.home / "scripts/install.py"
        kit = put(self.home / "scripts/latest/scripts/install.py", b"kit")
        script = folder / "scripts/install.py"
        relay = app._RELAY.replace("@NEW@", script.relative_to(self.home).as_posix())
        with patch.object(runpy, "run_path") as run, patch.object(sys, "path", sys.path[:]), \
                patch.object(sys, "argv", [str(entry)]):
            exec(compile(relay, "relay", "exec"), {"__file__": str(entry)})
        self.assertEqual(run.call_args.args[0], str(kit))

    def test_missing_pack_and_old_engine_come_back_before_preflight(self):
        self.record("1.3.0")
        put(self.data / ("data05.bin" + app._ApplyTxn.SUFFIX), b"pack")
        put(self.game / "Asset/script/.engine.cg.prev.1.2", b"engine")
        with patch.object(app, "_adopt_previous_backup", side_effect=RuntimeError("before")):
            with self.assertRaisesRegex(RuntimeError, "before"):
                self.install()
        self.assertEqual((self.data / "data05.bin").read_bytes(), b"pack")
        self.assertEqual((self.game / "Asset/script/engine.cg").read_bytes(), b"engine")

    def current(self, version="1.3.0"):
        self.record(version)
        put(self.data / "data00.bin", b"mock")
        entry = FileMapEntry(url="sample", ext="", pack_idx=0, offset=0, size=4, flag=0)
        put(self.data / "filemap.bin", serialize_filemap([entry]))
        self.assertFalse(app._needs_reinstall(self.game, self.backup, version))

    def test_lost_file_needs_repair_even_in_update_only(self):
        self.current()
        put(self.data / ".data05.bin.prev.123.456", b"backup")
        self.assertTrue(app._needs_reinstall(self.game, self.backup, "1.3.0"))

    def test_missing_file_is_not_revived_before_lock(self):
        self.game = self.home.parent / "other-game"
        marker = put(self.game / "Asset/data/.filemap.bin.prev.111.222", b"safe")
        with patch.object(sys, "argv", ["dummy", "--game-dir", str(self.game), "--no-update"]), \
                patch.object(app, "_write_lock", side_effect=RuntimeError("busy")):
            self.assertEqual(app.main(), 1)
        self.assertTrue(marker.exists())

    def test_restore_revives_under_lock_before_mod_checks(self):
        self.record("1.3.0")
        put(self.data / ".data05.bin.prev.1.2", b"safe")
        with patch.object(app, "_mod_leftovers", side_effect=RuntimeError("before")):
            with self.assertRaisesRegex(RuntimeError, "before"):
                app._execute_restore(self.args, self.game, self.pdata)
        self.assertEqual((self.data / "data05.bin").read_bytes(), b"safe")

    def test_dry_run_does_not_move_files(self):
        self.record("1.3.0")
        self.args.dry_run = True
        old = put(self.data / ".data05.bin.prev.1.2", b"safe")
        with patch.object(app, "_mod_leftovers", side_effect=RuntimeError("before")):
            with self.assertRaisesRegex(RuntimeError, "before"):
                self.install()
        self.assertTrue(old.is_file())

    def test_new_build_does_not_adopt_unknown_font_or_engine(self):
        old = self.home / "backup-10"
        self.manifest(old, "10")
        put(old / "mods/active-mods.json", {"mode": "modded"})
        put(old / "msyh.ttc", b"font")
        put(old / "original/engine.cg", b"old")
        put(self.pdata / "engine-ui.json", {})
        put(self.game / "Asset/font/msyh.ttc", b"new-font")
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        put(self.game / "Asset/script/engine.cg", b"new-engine")
        spec = argparse.Namespace(expected_sha256=digest(b"old"), patched_sha256=digest(b"patched"))
        with patch("patch_engine_cg.load_patch_spec", return_value=spec):
            app._carry_known_originals(self.backup, self.game, {"expected_msyh_sha256": digest(b"font")}, self.pdata)
        self.assertFalse((self.backup / "msyh.ttc").exists())
        self.assertFalse((self.backup / "original/engine.cg").exists())

    def test_known_swapped_font_can_use_matching_old_backup(self):
        old = self.home / "backup-10"
        self.manifest(old, "10")
        put(old / "msyh.ttc", b"font")
        for name in ("msyh.ttc", "malgun.ttf"):
            put(self.game / "Asset/font" / name, b"alt")
        app._carry_known_originals(self.backup, self.game, {"expected_msyh_sha256": digest(b"font")}, self.pdata)
        self.assertEqual((self.backup / "msyh.ttc").read_bytes(), b"font")

    def test_screen_font_from_mods_is_ours(self):
        old = self.home / "backup-10"
        self.manifest(old, "10")
        put(old / "msyh.ttc", b"font")
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        target = put(self.game / "Asset/font/msyh.ttc", b"mine")
        carry = lambda: app._carry_known_originals(self.backup, self.game, {"expected_msyh_sha256": digest(b"font")}, self.pdata)  # noqa: E731
        carry()
        self.assertFalse((self.backup / "msyh.ttc").exists())
        self.assertIsNone(app.mods_link.screen_font_original(old, self.game))
        for hint, data in (("active-mods.json", {"screen_font_sha256": digest(b"mine")}), ("own-font/own.ttf", b"mine")):
            fp = put(old / "mods" / hint, data)  # 적용 기록에 적힌 지문 · 사용자가 넣어 둔 글꼴
            self.assertEqual(app.mods_link.screen_font_original(old, self.game), old / "msyh.ttc")
            carry()
            self.assertEqual((self.backup / "msyh.ttc").read_bytes(), b"font")
            (self.backup / "msyh.ttc").unlink()
            fp.unlink()
        target.write_bytes((Path(app.__file__).parents[1] / "mods/assets/screen-fonts/chosungu/ChosunGu.TTF").read_bytes())
        self.assertEqual(app.mods_link.screen_font_original(old, self.game), old / "msyh.ttc")

    def test_missing_font_accepts_verified_backup(self):
        put(self.backup / "msyh.ttc", b"font")
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        plan = app._prepare_msyh_font(self.backup, self.game, False, False, digest(b"font"))
        app._apply_msyh_font(plan)
        self.assertEqual((self.game / "Asset/font/msyh.ttc").read_bytes(), b"alt")

    def test_unknown_font_stays_untouched_without_tracked_mod(self):
        put(self.backup / "msyh.ttc", b"font")
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        target = put(self.game / "Asset/font/msyh.ttc", b"other-build")
        with self.assertRaises(RuntimeError):
            app._prepare_msyh_font(self.backup, self.game, False, False, digest(b"font"))
        self.assertEqual(target.read_bytes(), b"other-build")

    def test_modded_font_uses_verified_original(self):
        self.record("1.3.0")
        self.meta["expected_msyh_sha256"] = digest(b"font")
        self.args.no_fonts = False
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        target = put(self.game / "Asset/font/msyh.ttc", b"mod")
        original = put(self.backup / "mods/original/font/msyh.ttc", b"font")
        with patch.object(app, "_mod_leftovers", return_value={"Asset/font/msyh.ttc": original}):
            self.assertEqual(self.install(), 0)
        self.assertEqual(target.read_bytes(), b"alt")
        self.assertEqual((self.backup / "msyh.ttc").read_bytes(), b"font")

    def test_already_patched_files_survive_mod_cleanup(self):
        self.record("1.3.0")
        self.args.no_fonts = self.args.no_shader = False
        files = {"Asset/font/msyh.ttc": "msyh_path", "Asset/script/engine.cg": "engine_path",
                 "Asset/shader/bitmap.cmgl": "shader_path"}
        originals = {rel: put(self.backup / "mods" / rel, b"old") for rel in files}
        plans = [{"status": "already_swapped" if key == "msyh_path" else "already_patched",
                  key: put(self.game / rel, b"patched"), "backup_path": originals[rel]} for rel, key in files.items()]
        with patch.object(app, "_mod_leftovers", return_value=originals), \
                patch.object(app, "_prepare_msyh_font", return_value=plans[0]), \
                patch.object(app, "_prepare_engine_cg", return_value=plans[1]), \
                patch.object(app, "_prepare_bitmap_shader", return_value=plans[2]):
            self.assertEqual(self.install(), 0)
        self.assertEqual([(self.game / rel).read_bytes() for rel in files], [b"patched"] * len(files))

    def test_main_manifest_has_priority_on_restore(self):
        self.record("1.3.0")
        fp = self.backup / "manifest.json"
        manifest = json.loads(fp.read_text())
        rel = "Asset/script/engine.cg"
        put(self.backup / "original/engine.cg", b"clean")
        manifest["files"].append(dict(name="engine.cg", game_rel_path=rel, backup_rel_path="original/engine.cg",
                                      size=5, sha256=digest(b"clean")))
        put(fp, manifest)
        self.args.dry_run = True
        with patch.object(app, "_restore_engine_cg") as other:
            self.assertEqual(app._execute_restore(self.args, self.game, self.pdata), 0)
        other.assert_not_called()

    def test_build_switch_keeps_options_after_interruption(self):
        self.record("1.2.0")
        self.manifest(self.backup, "10")
        app._set_aside_old_build(self.backup, self.game, self.meta, False)
        self.assertEqual(app._read_installed_name_mode(self.backup), "pinyin")
        self.assertFalse(app._wants_mod_menu(self.args))
        self.assertIsNone(app._read_installed_version(self.backup))

    def test_backup_can_be_checked_through_steam_library_alias(self):
        self.manifest(self.backup)
        library = self.game.parent / "library"
        if sys.platform == "win32":
            run_python(["cmd", "/d", "/c", "mklink", "/J", str(library), str(self.game)],
                       capture_output=True, check=True, creationflags=app.subprocess.CREATE_NO_WINDOW)
        else:
            library.symlink_to(self.game, target_is_directory=True)
        via_parent = self.home / ".." / self.home.name / "backup"
        for backup, game in ((self.backup, library), (via_parent, self.game),
                             (self.backup, self.home / ".." / self.game.name)):
            with self.subTest(backup=backup, game=game):
                original = app._init_or_verify_backup(backup, game, self.meta, dry_run=True)
                self.assertEqual((original / "filemap.bin").read_bytes(), b"orig")

    def test_game_update_preserves_private_font_without_copying_other_files(self):
        self.manifest(self.backup, "10")
        own = self.backup / "mods/own-font"
        put(own / "own.ttf", b"user font")
        put(own / "name.txt", b"chosen name")
        put(own / "own.part", b"incomplete")
        put(own / "unrelated", b"private")
        self.assertTrue(app._set_aside_old_build(self.backup, self.game, self.meta, False))
        self.assertEqual({p.name for p in own.iterdir()}, {"own.ttf", "name.txt"})
        self.assertEqual((own / "own.ttf").read_bytes(), b"user font")
        self.assertEqual((own / "name.txt").read_bytes(), b"chosen name")
        self.assertEqual((self.home / "backup-10/mods/own-font/unrelated").read_bytes(), b"private")

    def test_build_switch_can_retry_after_a_locked_font(self):
        self.manifest(self.backup, "10")
        font = put(self.backup / "mods/own-font/own.ttf", b"chosen font")
        active = put(self.backup / "mods/active-mods.json", {"mode": "modded", "options": {"screen_font": "own"}})
        copy = app._atomic_copy2

        def locked(src, dst):
            if src.name == "own.ttf":
                raise PermissionError("잠김")
            copy(src, dst)

        with patch.object(app, "_atomic_copy2", side_effect=locked), self.assertRaises((OSError, RuntimeError)):
            app._set_aside_old_build(self.backup, self.game, self.meta, False)
        self.assertEqual(b"chosen font", font.read_bytes())
        self.assertEqual("modded", json.loads(active.read_bytes())["mode"])
        self.assertTrue(app._set_aside_old_build(self.backup, self.game, self.meta, False))
        self.assertEqual(b"chosen font", font.read_bytes())
        self.assertEqual({"mode": "original", "options": {"screen_font": "own"}}, json.loads(active.read_bytes()))
        self.assertEqual(b"chosen font", (self.home / "backup-10/mods/own-font/own.ttf").read_bytes())

    def test_failed_handoff_returns_the_original_backup_to_its_place(self):
        self.manifest(self.backup, "10")
        options = put(self.backup / "mods/active-mods.json", {"mode": "modded"})
        before = (self.backup / "manifest.json").read_bytes()
        move = app.os.replace

        def locked(src, dst):
            if dst == self.backup and Path(src).name == "backup":
                raise PermissionError("새 폴더 잠김")
            move(src, dst)

        with patch.object(app.os, "replace", side_effect=locked), self.assertRaisesRegex(RuntimeError, "새 폴더 잠김"):
            app._set_aside_old_build(self.backup, self.game, self.meta, False)
        self.assertEqual(before, (self.backup / "manifest.json").read_bytes())
        self.assertEqual("modded", json.loads(options.read_bytes())["mode"])
        self.assertTrue(app._set_aside_old_build(self.backup, self.game, self.meta, False))

    def test_locked_retired_art_warns_without_losing_success(self):
        plan = {"status": "already_patched", "engine_path": self.game / "Asset/script/engine.cg"}
        with patch.object(app, "_prepare_engine_cg", return_value=plan), \
                patch.object(app.mods_link, "remove_retired", side_effect=PermissionError("locked")):
            self.assertEqual(self.install(), 0)
        self.assertEqual(app._read_installed_version(self.backup), self.meta["patch_version"])
        self.assertFalse((self.backup / "in-progress.json").exists())
        self.assertIn("[WARN]", self.std.getvalue())

    def test_failed_install_never_points_launchers_at_bad_update(self):
        with patch.object(app, "_write_root_launchers") as launchers, \
                patch.object(app._ApplyTxn, "swap_in", side_effect=PermissionError("locked")):
            self.assertEqual(self.install(), 1)
        launchers.assert_not_called()
        self.assertEqual((self.data / "filemap.bin").read_bytes(), b"orig")


    def test_fresh_download_and_subsequent_damage(self):
        version = "1.4.2"
        archive = self.home / "sample.zip"
        target = self.updates / ("v" + version)
        with app.zipfile.ZipFile(archive, "w") as zipped:
            for member, data in (("scripts/install.py", b"test"), ("patch-data/meta.json", b"{}"),
                                 ("patch-data/translations.json", b"{}")):
                zipped.writestr(member, data)
        app._extract_update_atomically(self.home, archive, self.updates, target, version, app.sha256_file(archive), ())
        selected = app._find_newer_cached_installer(self.home, "1.3.0", version)
        self.assertEqual(selected, (version, target / "scripts/install.py"))
        put(target / "patch-data/translations.json", b"broken")
        self.assertIsNone(app._find_newer_cached_installer(self.home, "1.3.0", version))

    def test_relay_uses_intact_cache_and_rejects_changed_entry(self):
        folder = self.cached("1.4.2")
        entry = self.home / "scripts/install.py"
        kit = put(self.home / "scripts/latest/scripts/install.py", b"kit")
        script = folder / "scripts/install.py"
        # 구판의 표에는 설치기 확인값 하나만 들어 있어요.
        put(folder / ".verified.json", {"version": "1.4.2", "files": {"scripts/install.py": digest(b"new")}})
        relay = app._RELAY.replace("@NEW@", script.relative_to(self.home).as_posix())
        for expected in (script, kit):
            with patch.object(runpy, "run_path") as run, patch.object(sys, "path", sys.path[:]), \
                    patch.object(sys, "argv", [str(entry)]):
                exec(compile(relay, "relay", "exec"), {"__file__": str(entry)})
            self.assertEqual(run.call_args.args[0], str(expected))
            put(script, b"damaged")

    def test_partial_launcher_write_rolls_back_game_and_kit(self):
        folder = self.cached("1.4.2")
        base = put(self.home / "scripts/install.py", b"before")
        prev = put(self.home / "scripts/latest/scripts/install.py", b"saved")
        outer = put(self.home / "restore.bat", b"old")
        put(folder / "restore.bat", b"new")
        write = app.mods_link.write_atomic

        def blocked(path, raw):
            if path == outer:
                raise PermissionError("busy")
            write(path, raw)

        with patch.object(app, "PATCH_ROOT", folder), patch.object(app.mods_link, "write_atomic", side_effect=blocked):
            self.assertEqual(self.install(), 1)
        self.assertEqual((self.data / "filemap.bin").read_bytes(), b"orig")
        self.assertEqual((base.read_bytes(), prev.read_bytes(), outer.read_bytes()), (b"before", b"saved", b"old"))
        self.assertIsNone(app._read_installed_version(self.backup))
        self.assertFalse((self.home / "scripts/install-base.py").exists())

    def test_update_keeps_aside_backup_and_current_kit(self):
        old = self.cached("1.1.0")
        backup = put(old / "backup-10/manifest.json", b"save")
        current = self.cached("1.3.0")
        future = self.cached("1.4.2")
        app._prune_old_updates(self.backup, "1.3.0")
        self.assertTrue(backup.exists())
        self.assertTrue(current.exists())
        self.assertTrue(future.exists())

    def test_never_report_done_before_mod_state_is_saved(self):
        def fail_on_final_write(*args, gone=False):
            if gone:
                raise OSError("locked")

        with patch.object(app.mods_link, "mods_alive", return_value=True), \
                patch.object(app, "_wants_mod_menu", return_value=True), \
                patch.object(app.mods_link, "is_modded", return_value=True), \
                patch.object(app, "_mod_leftovers", return_value={}), \
                patch.object(app.mods_link, "mark_state", side_effect=fail_on_final_write):
            with self.assertRaisesRegex(OSError, "locked"):
                self.install()
        self.assertNotIn("[DONE]", self.std.getvalue())
        self.assertTrue((self.backup / "in-progress.json").is_file())
        self.assertIsNone(app._read_installed_version(self.backup))

    def test_newer_backup_without_matching_original_is_ignored(self):
        self.record("1.3.0")
        other = self.home.parent / "new/backup"
        self.record("1.4.2", other)
        put(other / "original/filemap.bin", b"other")
        put(self.data / "filemap.bin", b"patched")
        self.assertEqual(self.install(), 0)

    def test_bad_manifest_cannot_hide_or_duplicate_original(self):
        self.record("1.3.0")
        manifest = self.backup / "manifest.json"
        one = json.loads(manifest.read_text())["files"][0]
        for files in ([], [one, one], [dict(one, game_rel_path="Asset/data/data05.bin")]):
            with self.subTest(files=len(files)):
                put(manifest, {"files": files, "buildid": "20"})
                with self.assertRaisesRegex((ValueError, RuntimeError), "백업"):
                    app._init_or_verify_backup(self.backup, self.game, self.meta)

    def test_optional_pack_added_by_new_patch_must_still_match_stock(self):
        self.record("1.3.0")
        self.meta["expected_originals"]["data02.bin"] = {"sha256": digest(b"original")}
        fp = put(self.data / "data02.bin", b"other")
        with self.assertRaisesRegex(RuntimeError, "data02.bin"):
            app._init_or_verify_backup(self.backup, self.game, self.meta)
        fp.write_bytes(b"original")
        app._init_or_verify_backup(self.backup, self.game, self.meta, dry_run=True)
        self.assertFalse((self.backup / "original/data02.bin").exists())
        app._init_or_verify_backup(self.backup, self.game, self.meta)
        self.assertEqual((self.backup / "original/data02.bin").read_bytes(), b"original")

    def test_explicit_old_version_keeps_warning(self):
        self.record("1.3.0")
        self.record("1.4.2", self.home.parent / "new/backup")
        put(self.data / "filemap.bin", b"patched")
        self.args.force_version = True
        self.assertEqual(self.install(), 0)
        self.assertIn("[WARN]", self.std.getvalue())


    def online(self, version="1.5.0"):
        self.network.side_effect = None
        self.network.return_value = io.BytesIO(b"{}")
        latest = dict(version=version, steam_buildid="20", game_update=None, notes_ko="")
        self.stack.enter_context(patch.object(app, "_validate_latest_manifest", return_value=latest))

    def test_update_refusal_keeps_current_install(self):
        self.current("1.4.2")
        self.online()
        self.args.update_only = True
        with patch.object(app, "_prompt_yes_no", return_value=False), patch.object(app, "_execute_install") as install:
            self.assertEqual(app._execute_main(self.args, self.game), 0)
            install.assert_not_called()
        self.spawn.assert_not_called()

    def test_update_refusal_offers_only_installed_version(self):
        self.record("1.4.2")
        folder = self.cached("1.4.2")
        self.cached("1.5.0")
        self.online()
        self.args.name_mode = "hanja"
        with patch.object(app, "_prompt_yes_no", side_effect=[False, True]):
            self.assertEqual(self.update(), 0)
        self.assertIn(str(folder / "scripts/install.py"), self.spawn.call_args.args[0])

    def test_update_only_keeps_explicit_menu_change(self):
        self.current()
        self.args.update_only = self.args.mod_menu = True
        for offline in (True, False):
            self.args.no_update = offline
            if not offline:
                self.online("1.3.0")
            with self.subTest(offline=offline), patch.object(app, "_execute_install", return_value=42):
                self.assertEqual(app._execute_main(self.args, self.game), 42)

    def test_update_only_skips_unchanged_menu(self):
        self.current()
        self.args.update_only = True
        self.args.mod_menu = False
        with patch.object(app, "_execute_install") as install:
            self.assertEqual(app._execute_main(self.args, self.game), 0)
            install.assert_not_called()

    def test_download_fallback_releases_lock_before_child_starts(self):
        self.record("1.4.2")
        self.cached("1.4.2")
        self.online()

        def child(_):
            with app.mods_link.write_lock(self.updates):
                return argparse.Namespace(returncode=0)

        self.spawn.side_effect = child
        with patch.object(app, "_download_verified_zip", side_effect=OSError("offline")):
            self.assertEqual(self.update(), 0)
        self.spawn.assert_called_once()

    def test_relay_falls_back_on_damaged_helper(self):
        folder = self.cached("1.4.2")
        entry = self.home / "scripts/install.py"
        kit = put(self.home / "scripts/latest/scripts/install.py", b"kit")
        script = folder / "scripts/install.py"
        relay = app._RELAY.replace("@NEW@", script.relative_to(self.home).as_posix())
        marker = json.loads((folder / ".verified.json").read_text())
        marker["files"]["scripts/restore.py"] = digest(b"intact")
        put(folder / ".verified.json", marker)
        for data, expected in ((b"intact", script), (b"broken", kit)):
            put(folder / "scripts/restore.py", data)
            with patch.object(runpy, "run_path") as run, patch.object(sys, "path", sys.path[:]), \
                    patch.object(sys, "argv", [str(entry)]):
                exec(compile(relay, "relay", "exec"), {"__file__": str(entry)})
            self.assertEqual(run.call_args.args[0], str(expected))

    def test_prune_skips_one_locked_folder_and_continues(self):
        first, second = self.cached("1.0.0"), self.cached("1.1.0")
        with patch.object(Path, "iterdir", return_value=iter([first, second])), \
                patch.object(app, "_holds_backup", side_effect=[OSError("busy"), False]), \
                patch.object(app.shutil, "rmtree") as cleanup:
            app._prune_old_updates(self.backup, "1.4.2")
        cleanup.assert_called_once()
        self.assertIn(".old-v1.1.0-", cleanup.call_args.args[0].name)
        self.assertTrue(first.is_dir())

    def test_backup_adoption_and_build_switch_keep_temp_locks(self):
        self.record("1.3.0", self.home.parent / "other/backup")
        put(self.data / "filemap.bin", b"patched")
        put(self.backup / "mods/.write.lock", b"1")
        self.args.no_update = True

        def install_locked(args, game, pdata, meta):
            app._adopt_previous_backup(self.backup, game, meta)
            self.assertTrue((self.backup / "manifest.json").is_file())
            self.manifest(self.backup, "10")
            put(self.data / "filemap.bin", b"orig")
            app._set_aside_old_build(self.backup, game, meta, False)
            for path in (game, self.backup / "mods"):
                with self.assertRaises(RuntimeError), app.mods_link.write_lock(path):
                    self.fail("창이 겹쳤어요")
            self.assert_old_mod_lock()
            return 0

        with patch.object(app, "_execute_install", side_effect=install_locked):
            self.assertEqual(app._execute_main(self.args, self.game), 0)

    def assert_old_mod_lock(self):
        lock = self.backup / "mods/.write.lock"
        self.assertTrue(lock.is_file())
        with lock.open("a+b") as other, self.assertRaises(OSError):
            app.mods_link._lock_byte(other, on=True)

    def test_failed_build_rotation_keeps_old_mod_lock(self):
        self.manifest(self.backup, "10")
        put(self.backup / "mods/.write.lock", b"1")
        with app._write_lock(self.args, self.game):
            with patch.object(app.os, "replace", side_effect=PermissionError("busy")), self.assertRaises(RuntimeError):
                app._set_aside_old_build(self.backup, self.game, self.meta, False)
            self.assert_old_mod_lock()

    def test_menu_interruption_preserves_options_until_retry(self):
        self.record("1.3.0")
        self.args.mod_menu = True
        options = {"theme": "sample"}
        active = put(self.backup / "mods/active-mods.json", dict(mode="modded", options=options))
        with patch.object(app, "_mod_leftovers", return_value={}):
            with self.assertRaises(KeyboardInterrupt):
                self.install(menu=lambda *_, **__: (_ for _ in ()).throw(KeyboardInterrupt()))
            self.assertEqual(json.loads(active.read_text())["mode"], "modded")
            self.assertEqual(self.install(), 0)
        self.assertEqual(json.loads(active.read_text())["last_options"], options)
        self.assertFalse((self.backup / "in-progress.json").exists())

    def test_menu_write_error_rolls_back_engine_shader_and_art(self):
        put(self.home / "mods/ingame/patch_ingame_menu.py", b"")
        engine = put(self.game / "Asset/script/engine.cg", b"engine")
        shader = put(self.game / "Asset/shader/bitmap.cmgl", b"shader")
        image = put(self.game / "Asset/mod/example", b"art")

        def fail_after_deploy(*args, default_cfg=None, before_replace=None):
            if before_replace:
                before_replace(image)
            for file in (image, engine, shader):
                app.mods_link.write_atomic(file, b"partial")
            raise OSError("write failed")

        fake = argparse.Namespace(install_ingame_runtime=fail_after_deploy)
        with patch.dict(sys.modules, {"ingame.patch_ingame_menu": fake}), patch.object(sys, "path", sys.path[:]):
            self.assertEqual(app._add_mod_menu(self.args, self.game, {"status": "ready", "engine_path": engine},
                                               {"status": "ready", "shader_path": shader}), (False, "malgun"))
        self.assertEqual([p.read_bytes() for p in (engine, shader, image)], [b"engine", b"shader", b"art"])

    def test_dry_build_switch_compares_current_files_without_moving(self):
        self.args.dry_run = True
        self.manifest(self.backup, "10")
        self.meta["expected_originals"]["filemap.bin"]["sha256"] = digest(b"stock20")
        put(self.data / "filemap.bin", b"stock20")
        self.assertEqual(self.install(), 0)
        self.assertEqual((self.backup / "original/filemap.bin").read_bytes(), b"orig")
        self.assertFalse((self.home / "backup-10").exists())

    def test_build_switch_stops_before_moving_backup_if_extra_pack_changed(self):
        self.manifest(self.backup, "10")
        put(self.data / "data00.bin", b"other")
        with patch.object(app.mods_link, "pack_entries", return_value=[object()]), \
                patch.object(app.mods_link, "pack_fits", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "data00.bin"):
                self.install()
        self.assertFalse((self.home / "backup-10").exists())

    def test_missing_or_modded_font_rollback_preserves_initial_state(self):
        self.record("1.3.0")
        self.meta["expected_msyh_sha256"] = digest(b"font")
        self.args.no_fonts = False
        put(self.game / "Asset/font/malgun.ttf", b"alt")
        original = put(self.backup / "msyh.ttc", b"font")
        target = self.game / "Asset/font/msyh.ttc"
        for present in (False, True):
            if present:
                put(target, b"mod")
            extra = {"Asset/font/msyh.ttc": original} if present else {}
            with patch.object(app, "_mod_leftovers", return_value=extra), \
                    patch.object(app, "_write_root_launchers", side_effect=OSError("busy")):
                self.assertEqual(self.install(), 1)
            self.assertEqual(target.read_bytes() if target.exists() else None, b"mod" if present else None)

    def test_nested_old_prev_cannot_come_back_after_success(self):
        target = put(self.game / "Asset/shader/inner/normal.cmgl", b"now")
        previous = put(target.with_name(".normal.cmgl.prev.12.34"), b"old")
        app._clean_leftovers(self.game)
        self.assertEqual(previous.read_bytes(), b"old")
        app.mods_link.clear_interrupted(self.game)
        self.assertEqual(target.read_bytes(), b"now")
        self.assertFalse(previous.exists())

    def test_unrelated_temp_and_link_survive_scan(self):
        note = put(self.data / ".case.tmp.notes", b"user")
        foreign = put(self.data / ".extra-file.tmp.12.34", b"external")
        own = put(self.data / ".data01.bin.tmp.12.34", b"staged")
        link = put(self.data / ("data04.bin" + app._ApplyTxn.SUFFIX), b"linked")
        is_link = app.mods_link._is_link
        with patch.object(app.mods_link, "_is_link", side_effect=lambda path: path == link or is_link(path)):
            self.assertEqual(self.install(), 0)
        self.assertEqual(note.read_bytes(), b"user")
        self.assertEqual(foreign.read_bytes(), b"external")
        self.assertFalse(own.exists())
        self.assertEqual(link.read_bytes(), b"linked")

    def test_orphan_original_wins_over_changed_optional_pack(self):
        self.record("1.3.0")
        self.meta["expected_originals"]["data02.bin"] = {"sha256": digest(b"stock")}
        old = put(self.backup / "original/data02.bin", b"stock")
        put(self.data / "data02.bin", b"modified")
        app._init_or_verify_backup(self.backup, self.game, self.meta)
        self.assertEqual(old.read_bytes(), b"stock")

    def test_restore_refusal_precedes_begin(self):
        self.record("1.3.0")
        with patch("restore.is_touqi_running", return_value=True), patch.object(app.mods_link, "begin") as begin:
            self.assertEqual(app._execute_restore(self.args, self.game, self.pdata), 1)
            begin.assert_not_called()
        self.assertEqual((self.data / "filemap.bin").read_bytes(), b"orig")

    def old_build(self):
        self.manifest(self.backup, "10")
        self.stack.enter_context(patch("restore.read_steam_buildid", side_effect=lambda game, appid:
                                         "20" if appid == app.mods_link.STEAM_APPID else None))
        self.args.force_version = True

    def test_restore_build_mismatch_does_not_revive_old_files(self):
        self.old_build()
        leftover = put(self.data / ".data05.bin.prev.11.12", b"obsolete")
        with self.assertRaisesRegex(RuntimeError, "업데이트"):
            app._execute_restore(self.args, self.game, self.pdata)
        self.assertTrue(leftover.is_file())
        self.assertFalse((self.data / "data05.bin").exists())

    def test_install_build_mismatch_does_not_revive_old_files(self):
        self.old_build()
        script = self.game / "Asset/script/engine.cg"
        leftover = put(script.with_name(script.name + app._ApplyTxn.SUFFIX), b"obsolete")
        with self.assertRaisesRegex(RuntimeError, "업데이트"):
            self.install()
        self.assertTrue(leftover.exists())
        self.assertFalse(script.exists())

    def test_stock_new_build_keeps_old_backup_aside(self):
        self.old_build()
        self.assertEqual(self.install(), 0)
        self.assertTrue((self.home / "backup-10/manifest.json").exists())
        self.assertEqual(json.loads((self.backup / "manifest.json").read_text())["buildid"], "20")

    def test_legacy_metadata_uses_game_id_for_build_check(self):
        for identifier in (None, "", "invalid", 0, 1, True, 1.5):
            meta = self.meta | {"steam_appid": identifier}
            with self.subTest(identifier=identifier), \
                    patch.object(app, "read_steam_buildid", return_value="21") as read:
                with self.assertRaises(RuntimeError):
                    app._check_steam_buildid_guard(self.game, meta, False)
                read.assert_called_once_with(self.game, app.mods_link.STEAM_APPID)

    def test_shared_defaults_are_written_in_new_backups(self):
        self.assertEqual(app.EXPECTED_MSYH_SHA256, app.mods_link.EXPECTED_MSYH_SHA256)
        self.assertEqual(self.install(), 0)
        info = json.loads((self.backup / "manifest.json").read_text())
        self.assertEqual(info.get("steam_appid"), app.mods_link.STEAM_APPID)

    def test_install_aborts_if_game_changes_during_build(self):
        for component in ("steam", "filemap"):
            with self.subTest(component=component):
                self.args.force_version = True
                app.read_steam_buildid.return_value = "20"
                location = put(self.data / "filemap.bin", b"orig")

                def update(_):
                    if component == "steam":
                        app.read_steam_buildid.return_value = "21"
                    else:
                        location.write_bytes(b"stock21")

                with patch.object(app, "_stop_if_running", side_effect=update), \
                        patch.object(app.mods_link, "begin") as begin:
                    with self.assertRaisesRegex(RuntimeError, "업데이트"):
                        self.install()
                    begin.assert_not_called()
                self.assertEqual(location.read_bytes(), b"orig" if component == "steam" else b"stock21")

    def test_game_change_before_extra_backups_aborts_early(self):
        def update(**kwargs):
            put(self.data / "filemap.bin", b"stock21")
            return {"status": "absent"}

        with patch.object(app, "_prepare_engine_cg", side_effect=update), \
                patch.object(app, "_stale_packs", return_value={}) as stale:
            with self.assertRaisesRegex(RuntimeError, "업데이트"):
                self.install()
        stale.assert_not_called()
        self.assertEqual((self.data / "filemap.bin").read_bytes(), b"stock21")

    def test_legacy_backup_gets_numbers_only_after_verification(self):
        self.manifest(self.backup, "")
        mf = self.backup / "manifest.json"
        old = mf.read_bytes()
        app._init_or_verify_backup(self.backup, self.game, self.meta, dry_run=True)
        self.assertEqual(mf.read_bytes(), old)
        original = put(self.backup / "original/filemap.bin", b"incorrect")
        with self.assertRaises(RuntimeError):
            app._init_or_verify_backup(self.backup, self.game, self.meta)
        self.assertEqual(mf.read_bytes(), old)
        original.write_bytes(b"orig")
        app._init_or_verify_backup(self.backup, self.game, self.meta)
        data = json.loads(mf.read_text())
        self.assertEqual((data.get("steam_appid"), data.get("buildid")), (app.mods_link.STEAM_APPID, "20"))

    def test_forced_build_is_recorded_with_legacy_metadata(self):
        self.args.force_version = True
        for value in (None, "invalid", 1):
            with self.subTest(value=value), patch.object(app, "read_steam_buildid", side_effect=lambda game, appid:
                                                          "21" if appid == app.mods_link.STEAM_APPID else None):
                self.meta["steam_appid"] = value
                self.assertEqual(self.install(), 0)
                info = json.loads((self.backup / "installed-version.json").read_text())
                self.assertEqual(info.get("forced_buildid"), "21")
                self.assertFalse((self.backup / "in-progress.json").exists())

    def test_revival_needs_evidence_of_the_same_build(self):
        old = self.home.parent / "other/backup"
        self.args.force_version = True
        for number, build in enumerate((None, "10", "")):
            with self.subTest(build=build):
                self.game = self.home.parent / f"game-{number}"
                self.data = self.game / "Asset/data"
                self.backup = self.args.backup_dir = self.home / f"backup-{number}"
                put(self.data / "filemap.bin", b"orig")
                target = self.game / "Asset/script/engine.cg"
                previous = put(target.with_name(target.name + app._ApplyTxn.SUFFIX), b"previous")
                if build is not None:
                    self.manifest(old, build)
                with self.assertRaisesRegex(RuntimeError, "무결성 검사"):
                    self.install()
                self.assertTrue(previous.is_file())
                self.assertFalse(target.exists())
        self.manifest(old, "20")
        self.assertEqual(self.install(), 0)
        self.assertEqual(target.read_bytes(), b"previous")

    def test_unknown_current_build_cannot_revive_leftover(self):
        self.record("1.3.0")
        left = put(self.data / ".data05.bin.prev.1.2", b"unknown")
        with patch.object(app, "read_steam_buildid", return_value=None), self.assertRaisesRegex(RuntimeError, "무결성 검사"):
            self.install()
        self.assertTrue(left.exists())
        self.assertFalse((self.data / "data05.bin").exists())

    def test_latest_kit_writes_common_module_before_entry(self):
        folder = self.cached("1.4.2")
        script = folder / "scripts/install.py"
        common = put(folder / "scripts/mods_link.py", b"new common")
        put(folder / "restore.bat", b"new")
        put(self.home / "scripts/install.py", b"launcher")
        old_install = put(self.home / "scripts/latest/scripts/install.py", b"old installer")
        put(old_install.with_name("mods_link.py"), b"old common")
        real_glob, write = Path.glob, app.mods_link.write_atomic

        def in_bad_order(path, pattern):
            if path == script.parent and pattern == "*.py":
                return iter((script, common))
            return real_glob(path, pattern)

        def interrupt(path, raw):
            if path.name == "mods_link.py":
                raise KeyboardInterrupt()
            write(path, raw)

        with patch.object(app, "PATCH_ROOT", folder), patch.object(Path, "glob", in_bad_order), \
                patch.object(app.mods_link, "write_atomic", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                app._write_root_launchers(self.backup, app._ApplyTxn())
        self.assertEqual(old_install.read_bytes(), b"old installer")

    def test_latest_kit_can_identify_shaders_without_full_update_folder(self):
        project = Path(__file__).resolve().parents[2]
        builder = runpy.run_path(str(project / "tools/build_release.py"))
        folder = self.cached("1.4.2")
        for name in builder["BUNDLE_SCRIPTS"]:
            put(folder / "scripts" / name, (project / "tools" / name).read_bytes())
        for name in app._KIT_EXTRA:
            if name.startswith("mods/"):
                put(folder / name, (project / name).read_bytes())
        put(folder / "restore.bat", b"sample")
        put(self.home / "scripts/install.py", b"old")
        txn = app._ApplyTxn()
        with patch.object(app, "PATCH_ROOT", folder):
            app._write_root_launchers(self.backup, txn)
        txn.commit()
        kit = self.home / "scripts/latest"
        put(kit / "sample", b"synthetic")
        check = ("import sys; from pathlib import Path; sys.path.insert(0,str(Path('scripts').resolve())); "
                 "import install, restore, mods_link; "
                 "assert mods_link.is_mod_shader('Asset/shader/normal.cmgl',Path('sample')) is False")
        result = run_python([sys.executable, "-I", "-B", "-X", "utf8", "-c", check], cwd=kit,
                            capture_output=True, timeout=30, creationflags=getattr(app.subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_bundle_keeps_shared_module_and_uses_its_defaults(self):
        # 앱 번호와 글꼴 기준을 공통 모듈에서 바꿔도 빌더가 그대로 따라오는지 봐요.
        tools = Path(__file__).resolve().parents[2] / "tools"
        alt = digest(b"sample font")
        with patch.multiple(app.mods_link, STEAM_APPID=12345, EXPECTED_MSYH_SHA256=alt):
            builder = runpy.run_path(str(tools / "build_release.py"))
            self.assertEqual(builder["GAME_APP_ID"], 12345)
            self.assertEqual(builder["EXPECTED_MSYH_SHA256"], alt)
            self.assertIn("steam://rungameid/12345", builder["_render_play_bat"]())
        # 배포본 대신 자체 스크립트만 메모리 안에서 묶고 다시 읽어요.
        buf = io.BytesIO()
        with app.zipfile.ZipFile(buf, "w") as bundle:
            for name in builder["BUNDLE_SCRIPTS"]:
                path = "scripts/" + name
                raw = (tools / name).read_bytes()
                builder["_validate_arcname"](path)
                builder["_scan_text_leaks"](path, raw)
                bundle.writestr(path, raw)
        with app.zipfile.ZipFile(buf) as bundle:
            self.assertIsNone(bundle.testzip())
            for name in builder["BUNDLE_SCRIPTS"]:
                data = bundle.read("scripts/" + name)
                self.assertEqual(data, (tools / name).read_bytes())
                put(self.home / "scripts" / name, data)
        # 모듈을 저장소에서 대신 읽어 빠진 파일을 놓치지 않게 새 인터프리터로 확인해요.
        check = ("import sys; from pathlib import Path; base=Path('scripts').resolve(); "
                 "sys.path.insert(0,str(base)); import install, restore, mods_link, pack; "
                 "assert all(Path(m.__file__).parent==base for m in (install,restore,mods_link,pack))")
        result = run_python([sys.executable, "-I", "-B", "-X", "utf8", "-c", check], cwd=self.home,
                            capture_output=True, timeout=30, creationflags=getattr(app.subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_bundle_audit_requires_all_scripts_and_recovery_helpers(self):
        tools = Path(__file__).resolve().parents[2] / "tools"
        builder = runpy.run_path(str(tools / "build_release.py"))
        empty = self.home / "sample.zip"
        with app.zipfile.ZipFile(empty, "w"):
            pass
        with self.assertRaisesRegex(ValueError, "필수 파일 누락") as report:
            builder["_audit_zip"](empty, expect_fonts=False)
        needed = ["scripts/" + name for name in builder["BUNDLE_SCRIPTS"]]
        needed.extend(app._KIT_EXTRA)
        needed.extend(("mods/ingame/runtime/45-mall.js", "mods/ingame/runtime/49-chat-flow.js", "mods/ingame/runtime/85-system.js"))
        self.assertEqual([name for name in needed if name not in str(report.exception)], [])

    def test_launchers_keep_windows_line_breaks(self):
        tools = Path(__file__).resolve().parents[2] / "tools"
        builder = runpy.run_path(str(tools / "build_release.py"))
        convert = builder["_launcher_bytes"]
        source = "echo 시작\ngoto :done\r\n:done\r".encode("utf-8")
        expected = "echo 시작\r\ngoto :done\r\n:done\r\n".encode("utf-8")
        for name in ("mods/assets/find-python.cmd", "install.bat", "helper.CMD"):
            self.assertEqual(convert(name, source), expected)
            self.assertEqual(convert(name, expected), expected)
        self.assertEqual(convert("other.js", source), source)
        sample = self.home / "lf.zip"
        with app.zipfile.ZipFile(sample, "w") as bundle:
            bundle.writestr("mods/assets/find-python.cmd", source)
        with self.assertRaisesRegex(ValueError, "줄바꿈"):
            builder["_audit_zip"](sample, expect_fonts=False)


if __name__ == "__main__":
    unittest.main()
