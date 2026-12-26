"""Steam 설치 경로에서 판을 알 수 없으면 원복을 멈춰요. 작은 가짜 폴더를 써요."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(MODS), str(MODS.parent / "tools")]
import mods_link as link
import restore
import install
import mod_manager as manager


class BuildGuard(unittest.TestCase):
    def setUp(self):
        ctx = self.ctx = contextlib.ExitStack()
        self.addCleanup(ctx.close)
        self.root = Path(ctx.enter_context(tempfile.TemporaryDirectory(prefix="touqi-build-guard-")))
        self.game = self.root / "steamapps" / "common" / "mock"
        self.acf = self.root / "steamapps" / f"appmanifest_{link.STEAM_APPID}.acf"
        self.bak = self.root / "kit" / "backup"
        self.dst = self.game / "Asset" / "data" / "data02.bin"
        self.save = self.game / "Asset" / "save" / "save-demo"
        self.dst.parent.mkdir(parents=True)
        self.dst.write_bytes(b"newer")
        self.save.parent.mkdir()
        self.save.write_bytes(b"save")
        self.entry = self.bak / "original" / "data02.bin"
        self.entry.parent.mkdir(parents=True)
        self.entry.write_bytes(b"old")
        self.write_backup("10")
        ctx.enter_context(patch.object(tempfile, "gettempdir", return_value=str(self.root)))
        ctx.enter_context(patch.object(restore, "is_touqi_running", return_value=False))
        ctx.enter_context(patch.object(manager, "_stop_if_running"))
        ctx.enter_context(patch.object(manager, "_require_touqi_dir"))
        ctx.enter_context(patch.object(manager, "_require_packages"))
        ctx.enter_context(patch.object(manager, "_has_game_data", return_value=True))
        ctx.enter_context(contextlib.redirect_stdout(io.StringIO()))
        ctx.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def write_backup(self, build):
        item = {"name": self.entry.name, "backup_rel_path": "original/data02.bin",
                "game_rel_path": "Asset/data/data02.bin", "size": 3,
                "sha256": hashlib.sha256(b"old").hexdigest()}
        info = {"steam_appid": link.STEAM_APPID, "buildid": build, "files": [item]}
        (self.bak / "manifest.json").write_text(json.dumps(info), encoding="utf-8")

    def blocked(self):
        with self.assertRaisesRegex(RuntimeError, "Steam"):
            restore.restore(self.bak, self.game, True, force_version=True)
        self.assertEqual(self.dst.read_bytes(), b"newer")
        self.assertEqual(self.entry.read_bytes(), b"old")
        self.assertEqual(self.save.read_bytes(), b"save")
        self.assertFalse((self.bak / "installed-version.json").exists())

    def test_missing_manifest(self):
        self.blocked()

    def test_unknown_backup_and_game(self):
        self.write_backup("")
        self.blocked()

    def test_no_build_field(self):
        self.acf.write_text('"AppState" {}', encoding="utf-8")
        self.blocked()

    def test_other_app(self):
        self.acf.write_text('"appid" "1" "buildid" "10"', encoding="utf-8")
        self.blocked()

    def test_two_builds(self):
        self.acf.write_text('"buildid" "10" "buildid" "20"', encoding="utf-8")
        self.blocked()

    def test_zero_build(self):
        self.write_backup("0")
        self.acf.write_text('"buildid" "0"', encoding="utf-8")
        self.blocked()

    def test_mismatch(self):
        self.acf.write_text('"buildid" "20"', encoding="utf-8")
        self.blocked()

    def test_same_build(self):
        self.acf.write_text(f'"appid" "{link.STEAM_APPID}" "buildid" "10"', encoding="utf-8")
        self.assertEqual(restore.restore(self.bak, self.game, True), 0)
        self.assertEqual(self.dst.read_bytes(), b"old")
        self.assertEqual(self.save.read_bytes(), b"save")

    def test_build_only_is_compatible_with_edge(self):
        self.acf.write_text('"AppState"\n{\n\t"buildid"\t\t"10"\n}\n', encoding="utf-8")
        self.assertEqual(restore.restore(self.bak, self.game, True), 0)

    def test_ordinary_folder_without_steam(self):
        plain = self.root / "nonsteam"
        plain.mkdir()
        self.assertEqual(restore.restore(self.bak, plain, True), 0)

    def test_read_only_still_works(self):
        self.assertEqual(restore.restore(self.bak, self.game, False), 0)
        self.assertEqual(self.dst.read_bytes(), b"newer")

    def test_installer_before_adoption(self):
        args = argparse.Namespace(backup_dir=self.bak, dry_run=False, force_version=True)
        with patch.object(link, "adopt_old_state", side_effect=AssertionError("승계 전 차단이 필요해요.")):
            with self.assertRaisesRegex(RuntimeError, "Steam"):
                install._restore_locked(args, self.game, self.root / "patch-data")
        self.assertEqual(self.dst.read_bytes(), b"newer")

    def _legacy_link(self):
        # 초기에 가져온 실제 도구에서 구판이 지원하지 않는 두 함수만 빼요.
        for name in ("current_steam_build", "missing_steam_build_message"):
            self.addCleanup(setattr, link, name, getattr(link, name))
            delattr(link, name)

    def test_old_tool_stops_before_resuming_interrupted_restore(self):
        self._legacy_link()
        self.dst.write_bytes(b"old")
        candidate = self.root / "candidate"
        candidate.write_bytes(b"newer")
        swap = manager._PackSwap(self.game)
        swap.stage([(candidate, self.dst)])
        swap.swap()
        previous = next(self.dst.parent.glob(".data02.bin.prev.*"))
        with self.assertRaisesRegex(RuntimeError, "Steam 게임 판을 확인할 도구"):
            manager.restore_mods(target="original", game_dir=self.game, touqi_dir=self.bak.parent, mod_backups_dir=self.bak / "mods")
        self.assertEqual(self.dst.read_bytes(), b"newer")
        self.assertEqual(previous.read_bytes(), b"old")
        self.assertTrue(swap._journal.is_file())
        self.assertEqual(self.save.read_bytes(), b"save")

    def test_old_tool_cannot_apply_when_first_of_two_builds_matches(self):
        self._legacy_link()
        self.acf.write_text('"buildid" "10"\n"buildid" "11"', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "Steam 게임 판을 확인할 도구"):
            manager.apply_mods(game_dir=self.game, touqi_dir=self.bak.parent, mod_backups_dir=self.bak / "mods", ingame_menu=False)
        self.assertEqual(self.dst.read_bytes(), b"newer")

    def test_old_tool_still_allows_nonsteam_lock(self):
        self._legacy_link()
        plain = self.root / "nonsteam"
        plain.mkdir()
        with manager._game_write_lock(self.bak / "mods", plain):
            self.assertTrue(plain.is_dir())

    def test_mod_restore_before_interrupted_writes(self):
        with patch.object(manager, "recover_interrupted_swap", side_effect=AssertionError("중단 재개 전 차단이 필요해요.")):
            with self.assertRaisesRegex(RuntimeError, "Steam"):
                manager.restore_mods(target="original", game_dir=self.game, touqi_dir=self.bak.parent, mod_backups_dir=self.bak / "mods")
        self.assertEqual(self.dst.read_bytes(), b"newer")

    def test_mod_apply_before_interrupted_writes(self):
        with patch.object(manager, "recover_interrupted_swap", side_effect=AssertionError("중단 재개 전 차단이 필요해요.")):
            with self.assertRaisesRegex(RuntimeError, "Steam"):
                manager.apply_mods(game_dir=self.game, touqi_dir=self.bak.parent, mod_backups_dir=self.bak / "mods", ingame_menu=False)
        self.assertEqual(self.dst.read_bytes(), b"newer")


if __name__ == "__main__":
    unittest.main()
