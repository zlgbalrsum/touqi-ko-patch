"""판 번호가 없는 구판의 전체 사본 확인을 합성 자료로 검사해요."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "mods")]
import mods_link as link
import mod_manager as mm


def put(fp: Path, content: bytes) -> None:
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_bytes(content)


def record(fp: Path, info: dict) -> None:
    put(fp, json.dumps(info).encode())


class LegacyBuild(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(prefix="touqi-legacy-version-")
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.home = self.root / "new"
        self.source = self.root / "touqi-mods" / "backups"
        self.state = self.home / "backup" / "mods"
        self.game = self.root / "game"
        self.main = self.state.parent / "manifest.json"
        self.shader = "Asset/shader/normal.cmgl"
        self.files = []
        rows = []
        for rel in ("Asset/data/data00.bin", "Asset/data/data01.bin", self.shader):
            data = rel.encode()
            digest = hashlib.sha256(data).hexdigest()
            name = "original/" + Path(rel).name
            put(self.source / name, data)
            put(self.game / rel, b"mod" if rel == self.shader else data)
            self.files.append({"game_rel_path":rel, "size":len(data), "sha256":digest, "backup_rel_path":name})
            rows.append((rel,len(data),digest))
        record(self.main, {"buildid":"20","files":[]})
        put(self.source.parent / "mod_manager.py", b"")
        record(self.source / "manifest.json", {"files":self.files})
        self.info = {"files":self.files}
        raw = json.dumps([link.STEAM_APPID,"20",sorted(rows)],ensure_ascii=False,separators=(",",":")).encode()
        self.enterContext(patch.object(link, "_LEGACY_MOD_BASES", {"20":hashlib.sha256(raw).hexdigest()},create=True))
        self.enterContext(patch.object(link, "is_mod_shader", side_effect=lambda rel, fp: fp.read_bytes() == b"mod"))
        self.enterContext(patch.object(tempfile, "gettempdir", return_value=str(self.root)))

    def test_verified_build_survives_growth(self):
        before = (self.source / "manifest.json").read_bytes()
        self.assertTrue(link.adopt_old_state(self.state, self.game, log=lambda _: None))
        put(self.game / "Asset/shader/extra.cmgl", b"extra")
        target = self.state / "manifest.json"
        with patch.object(mm, "check_steam_build", return_value=(True, "20", "20")), \
                patch.object(mm, "_verify_touqi_backups", return_value={}), \
                patch.object(mm, "_shader_file_variant", return_value=None):
            def run(dry):
                return mm.ensure_mod_backups(self.game, self.home, self.state, dry_run=dry)
            run(True)
            self.assertEqual(before, target.read_bytes())
            with patch.object(mm, "_atomic_write_json", side_effect=PermissionError("잠김")), \
                    self.assertRaises(PermissionError):
                run(False)
            self.assertEqual(before, target.read_bytes())
            run(False)
            self.assertEqual("20", link.recorded_build(json.loads(target.read_bytes())))
            self.assertEqual([], run(False)["added"])
        self.assertEqual(before, (self.source / "manifest.json").read_bytes())

    def test_unknown_mixed_backup_never_reports_success(self):
        rows = {p: p.read_bytes() for p in self.source.rglob("*") if p.is_file()}
        notes = []
        with patch.object(link, "_LEGACY_MOD_BASES", {}):
            self.assertFalse(link.adopt_old_state(self.state, self.game, log=notes.append))
        self.assertTrue(any("판" in note and "보존" in note for note in notes))
        self.assertFalse((self.state / "manifest.json").exists())
        self.assertEqual(rows, {p: p.read_bytes() for p in self.source.rglob("*") if p.is_file()})

    def test_legacy_copy_must_still_match(self):
        copy = link.copy_tree_atomically

        def race(old, dst, fix):
            put(old / self.files[0]["backup_rel_path"], b"changed")
            return copy(old, dst, fix)

        with patch.object(link, "copy_tree_atomically", race):
            self.assertFalse(link.adopt_old_state(self.state, self.game, log=lambda _: None))
        self.assertFalse((self.state / "manifest.json").exists())
        self.assertFalse((self.source / ".write.lock").exists())

    def test_exact_inventory_preserves_original_and_current_setting(self):
        before = (self.source/"manifest.json").read_bytes()
        self.assertTrue(link.adopt_old_state(self.state,self.game))
        self.assertEqual(before,(self.source/"manifest.json").read_bytes())
        self.assertEqual(before,(self.state/"manifest.json").read_bytes())
        self.assertEqual(3,len(mm._verify_mod_manifest(self.state)))
        self.assertEqual({self.shader},set(link.leftovers(self.state,self.game)))
        with patch.object(mm,"check_steam_build",return_value=(True,"20","20")), \
                patch.object(mm,"_verify_touqi_backups",return_value={}), \
                patch.object(mm,"_shader_file_variant",return_value=None):
            result = mm.ensure_mod_backups(self.game,self.home,self.state,dry_run=True)
        self.assertEqual([],result["added"])

    def test_update_when_current_shader_already_matches(self):
        put(self.game/self.shader,self.shader.encode())
        self.assertTrue(link.adopt_old_state(self.state,self.game))
        self.assertEqual(3,len(mm._verify_mod_manifest(self.state)))
        self.assertEqual({},link.leftovers(self.state,self.game))

    def test_order_and_backup_location_do_not_change_identity(self):
        rows = [dict(e,backup_rel_path="other",game_rel_path=e["game_rel_path"].replace("/","\\"))
                for e in reversed(self.files)]
        self.assertEqual("20",link.recorded_mod_build({"files":rows}))

    def test_unrelated_inventory_stays_unknown(self):
        first = self.files[0]
        for changed in ({"files":self.files[:-1]}, {"files":self.files+[first]}, {"files":[]},
                        {"files":[None]}, dict(self.info,steam_appid=link.STEAM_APPID+1),
                        {"files":[dict(first,size=999),*self.files[1:]]},
                        {"files":[dict(first,sha256="0"*64),*self.files[1:]]},
                        {"files":[dict(first,game_rel_path="Asset/data/data05.bin"),*self.files[1:]]}):
            self.assertEqual("",link.recorded_mod_build(changed))

    def test_explicit_different_version_is_never_reassigned(self):
        record(self.source/"manifest.json",dict(self.info,steam_buildid="19"))
        self.assertFalse(link.adopt_old_state(self.state,self.game,log=lambda _: None))
        self.assertFalse((self.state/"manifest.json").exists())

    def test_newer_game_does_not_accept_the_older_profile(self):
        record(self.main,{"buildid":"21","files":[]})
        self.assertFalse(link.adopt_old_state(self.state,self.game,log=lambda _: None))
        self.assertFalse((self.state/"manifest.json").exists())

    def test_changed_actual_file_rejected_even_with_matching_metadata(self):
        put(self.source/self.files[0]["backup_rel_path"],b"changed")
        self.assertFalse(link.adopt_old_state(self.state,self.game,log=lambda _: None))
        self.assertFalse((self.state/"manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
