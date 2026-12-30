"""같은 이름의 개인 파일과 재시도용 사본을 모의 폴더에서 대조해요."""
from __future__ import annotations

import contextlib
import hashlib
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_repair_state as m
import test_restore_guard as s
from test_restore_guard import backup, doc, link, put, restore, safe_io
from test_repair_state import mm


class AssetOwner(unittest.TestCase):
    setUp = s.RestoreGuard.setUp

    def test_retry_flags_survive_a_late_external_change(self):
        original=backup(self.bak,self.rel,b"game")
        current=put(self.game/self.rel,b"before")
        args=SimpleNamespace(game_dir=self.game,backup_dir=self.bak,apply=True,force_version=False)
        commit=restore.SwapTxn.commit

        def race(txn, **kwargs):
            link.write_atomic(current,b"external")
            return commit(txn,**kwargs)

        with patch.object(restore.SwapTxn,"commit",race):
            self.assertEqual(1,restore._execute(args))
        self.assertIn("무결성 검사", self.errors.getvalue())
        self.assertEqual("restore",link.interrupted(self.bak,self.game))
        self.assertEqual(b"external",current.read_bytes())
        self.assertEqual(b"before",current.with_name(current.name+restore.SwapTxn.SUFFIX).read_bytes())
        self.assertEqual(b"game",original.read_bytes())

    def test_partial_cleanup_releases_a_success_and_changed_art(self):
        marker = self.assets / "mod-index.json"
        one, two, mine = (put(self.assets / "skin_night" / f"{i}.png", b"ours") for i in range(3))
        rows = {p.relative_to(self.assets).as_posix(): link.sha256_file(p) for p in (one, two, mine)}
        put(mine, b"mine")
        index = {"installed_files": rows, "pending_files": rows}
        doc(marker, index)
        unlink = link.unlink_owned

        def locked(path):
            if path == two:
                raise PermissionError("잠김")
            return unlink(path)

        with patch.object(link, "unlink_owned", side_effect=locked), self.assertRaises(OSError):
            link.remove_assets(self.game, settings=False)
        self.assertFalse(one.exists())
        put(one, b"ours")
        latest = json.loads(marker.read_bytes())
        with self.subTest("이미 거둔 그림"):
            for key in index:
                self.assertNotIn("skin_night/0.png", latest[key])
                self.assertIn("skin_night/1.png", latest[key])
        with self.subTest("내용이 바뀐 그림"):
            single = {"installed_files": {"skin_night/2.png": rows["skin_night/2.png"]}}
            self.assertEqual({}, link.asset_inventory(self.assets, single))
        link.remove_assets(self.game, settings=False)
        self.assertEqual(b"ours", one.read_bytes())
        self.assertEqual(b"mine", mine.read_bytes())
        self.assertFalse(two.exists())

    def test_legacy_index_cannot_retire_current_eyes(self):
        name = "123456789abc_12345678.png"
        root = self.root / "resources"
        put(root / "skins/cache/meok" / name, b"recent")
        current = put(self.assets / "eyes_meok" / name, b"recent")
        doc(self.assets / "mod-index.json", {"v": 2})
        with patch.object(link, "_material_roots", return_value=(root,)):
            self.assertEqual(0, link.remove_retired(self.game))
        self.assertEqual(b"recent", current.read_bytes())

    def test_second_cleanup_failure_keeps_first_original(self):
        first, second = self._pairs()
        a, b = (put(p.with_name(p.name + restore.SwapTxn.SUFFIX), b"old") for p in (first, second))
        txn = restore.SwapTxn()
        self.assertEqual(0, restore.restore(self.bak, self.game, True, txn=txn))
        unlink = link.unlink_owned

        def locked(path):
            if path == b:
                raise PermissionError("잠김")
            return unlink(path)

        with patch.object(link, "unlink_owned", side_effect=locked), self.assertRaises(OSError):
            txn.commit(retry=True)
        self.assertEqual(b"second-old", second.read_bytes())
        self.assertEqual((b"old", b"old"), (a.read_bytes(), b.read_bytes()))

    def test_changed_backup_stops_before_replace(self):
        original = backup(self.bak, self.rel, b"game")
        current = put(self.game / self.rel, b"before")
        self.assertEqual(1, restore.restore(self.bak, self.game, True, before_write=lambda: put(original, b"oops")))
        self.assertEqual(b"before", current.read_bytes())
        self.assertFalse(current.with_name(current.name + restore.SwapTxn.SUFFIX).exists())

    def test_locked_backup_root_blocks_apply(self):
        backup(self.bak, self.rel)
        current = put(self.game / self.rel, b"before")
        with (self.bak / ".write.lock").open("a+b") as busy:
            link._lock_byte(busy, on=True)
            with self.assertRaises(RuntimeError):
                restore.restore(self.bak, self.game, True)
        self.assertEqual(b"before", current.read_bytes())

    def test_retired_no_longer_owned(self):
        names = ["cute/cursor_heart.png", "eyes_pastel/123456789abc_12345678.png"]
        hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
        index = self.assets / "mod-index.json"
        doc(index, {"installed_files": hashes, "pending_files": hashes, "v": 2})
        for name in names:
            put(self.assets / name, name.encode())
        self.assertEqual(2, link.remove_retired(self.game))
        after = json.loads(index.read_bytes())
        for name in names:
            put(self.assets / name, name.encode())
        self.assertEqual(0, link.remove_retired(self.game))
        self.assertEqual({}, link.asset_inventory(self.assets, after))
        for name in names:
            self.assertTrue((self.assets / name).is_file())

    def test_previously_owned_but_now_missing(self):
        doc(self.assets / "mod-index.json", {"v": 2})
        self.assertEqual({}, link.asset_inventory(self.assets, {"installed_files": {"audio/ui_click.mp3": "old"}}))

    def test_partial_cleanup_keeps_only_unfinished_entries(self):
        first = put(self.assets / "cute/cursor_heart.png")
        second = put(self.assets / "audio/ui_click.mp3")
        index = self.assets / "mod-index.json"
        doc(index, {"installed_files": {p.relative_to(self.assets).as_posix(): link.sha256_file(p) for p in (first,second)}})
        unlink = link.unlink_owned

        def locked(p):
            if p == second:
                raise OSError("잠김")
            return unlink(p)

        stuck = []
        with patch.object(link, "unlink_owned", side_effect=locked):
            self.assertEqual(1, link.remove_retired(self.game, stuck))
        self.assertEqual(1, len(stuck))
        self.assertEqual(["audio/ui_click.mp3"], list(json.loads(index.read_bytes())["installed_files"]))
        self.assertEqual(1, link.remove_retired(self.game))

    def test_closed_window_during_cleanup_can_be_finished(self):
        art = [put(self.assets / "skin_meok" / f"{i}.png", bytes([i])) for i in range(4)]
        mine = put(self.assets / "skin_meok/mine.png", b"mine")
        doc(self.assets / "mod-index.json", {"installed_files": {p.relative_to(self.assets).as_posix(): link.sha256_file(p) for p in art}})
        unlink, calls = link.unlink_owned, []

        def closed(p):
            calls.append(p) if p in art else None
            if len(calls) == 3:
                raise KeyboardInterrupt  # 창을 닫으면 뒷정리 없이 끝나요
            return unlink(p)

        with patch.object(link, "unlink_owned", side_effect=closed), self.assertRaises(KeyboardInterrupt):
            link.remove_assets(self.game, settings=False)
        self.assertEqual(2, sum(p.exists() for p in art))
        self.assertEqual(2, link.remove_assets(self.game, settings=False) - 1)  # 표시 파일까지 세요
        self.assertFalse(any(p.exists() for p in art))
        self.assertEqual(b"mine", mine.read_bytes())

    def test_empty_files_and_cache_metadata_are_not_assets(self):
        folder = self.root / "resources"
        cases = [
            ("skin_night/000000000001_22222222.jpg", "skins/cache/night/000000000001_22222222.jpg", b""),
            ("skin_night/cache_manifest.json","skins/cache/night/cache_manifest.json", b"{}"),
            ("preview/draft.txt","assets/preview/draft.txt",b"mine"),
            ("preview/other/photo.png","assets/preview/other/photo.png",b"mine"),
            ("shape_realga/daylight/notes.md","skins/cache/shape_realga/daylight/notes.md",b"mine"),
            ("audio/other.mp3","assets/audio/other.mp3",b"mine"),
        ]
        for rel, source, payload in cases:
            with self.subTest(rel=rel):
                fp=put(self.assets / rel,payload)
                put(folder / source,payload)
                self.assertFalse(link._ours(self.assets,fp,{"v":2},roots=(folder,)))

    def test_link_is_checked_before_its_contents(self):
        old = self.root / "previous"
        gate = old / "skins"
        target = Path("skins/cache/night/a.png")
        put(old / target)
        asset = put(self.assets / "skin_night/a.png")
        is_file = Path.is_file

        def protected(fp):
            if fp == old / target:
                self.fail("바로 가기 너머를 조회했어요.")
            return is_file(fp)

        with patch.object(link, "_is_link", side_effect=lambda fp:fp == gate), patch.object(Path, "is_file", protected):
            self.assertFalse(link._same_material(asset, target, (old,)))

    def test_unreadable_old_source_does_not_block_matching_next(self):
        a,b=self.root / "old",self.root / "new"
        target=Path("skins/cache/night/a.png")
        for folder in (a,b):
            put(folder / target)
        asset=put(self.assets / "skin_night/a.png")
        digest=link.sha256_file

        def blocked(fp):
            if fp==a/target:
                raise OSError("잠김")
            return digest(fp)

        with patch.object(link, "sha256_file", side_effect=blocked):
            self.assertTrue(link._same_material(asset,target,(a,b)))

    def test_old_manager_link_cannot_authorize_a_folder(self):
        project = self.root / "active"
        legacy = self.root / "touqi-mods"
        script = put(project / "scripts/mods_link.py")
        put(project / "backup/mods/manifest.json")
        put(legacy / "backups/manifest.json")
        manager = put(legacy / "mod_manager.py")
        with patch.object(link, "__file__", str(script)), patch.object(link, "_is_link", side_effect=lambda path: path == manager):
            self.assertNotIn(legacy,list(link._material_roots()))

    def _pairs(self):
        one = put(self.game / self.rel, b"first")
        two = put(self.game / "Asset/data/data01.bin", b"second-old")
        backup(self.bak, self.rel, b"first")
        current = self.bak / "manifest.json"
        record = json.loads(current.read_bytes())
        backup(self.bak, "Asset/data/data01.bin", b"second")
        record["files"].extend(json.loads(current.read_bytes())["files"])
        doc(current, record)
        return one,two

    def test_unchanged_also_checked_at_the_end(self):
        one,two=self._pairs()
        swap=restore.SwapTxn.swap_in

        def change(txn,src,dst):
            swap(txn,src,dst)
            if dst==two:
                link.write_atomic(one,b"another-program")

        with patch.object(restore.SwapTxn,"swap_in",change), self.assertRaises(RuntimeError):
            restore.restore(self.bak, self.game, True)
        self.assertEqual(b"another-program",one.read_bytes())
        self.assertEqual(b"second-old",two.read_bytes())

    def test_relative_retry_preserves_earlier_backup_on_late_change(self):
        one,two = self._pairs()
        saved = put(one.with_name(one.name + restore.SwapTxn.SUFFIX), b"earlier")
        with contextlib.chdir(self.root):
            txn=restore.SwapTxn()
            self.assertEqual(0,restore.restore(self.bak,Path("game"),True,txn=txn))
            self.assertTrue(all(fp.is_absolute() for fp in txn.verified))
            link.write_atomic(one,b"external")
            with self.assertRaises(RuntimeError):
                txn.commit(retry=True)
        self.assertEqual(b"earlier",saved.read_bytes())
        self.assertEqual(b"second-old",two.read_bytes())

    def test_retry_checks_later_file_before_cleaning_first_backup(self):
        one,two=self._pairs()
        two.write_bytes(b"second")
        originals=[put(fp.with_name(fp.name + restore.SwapTxn.SUFFIX), b"before") for fp in (one,two)]
        txn=restore.SwapTxn()
        self.assertEqual(0,restore.restore(self.bak,self.game,True,txn=txn))
        link.write_atomic(two,b"outside")
        with self.assertRaises((RuntimeError, OSError)):
            txn.commit(retry=True)
        self.assertEqual([b"before",b"before"],[p.read_bytes() for p in originals])

    def test_fallback_lock_normalizes_duplicates(self):
        put(self.mod / ".write.lock")
        other = self.bak / "alias"
        other.mkdir()
        with patch.dict(sys.modules, {"mods_link":None}), safe_io.lock_folders(self.mod,other/".."/"mods"):
            self.assertTrue(self.mod.exists())

    def test_unlocked_old_backups_still_exclude_legacy_writer(self):
        path=self.root / "old/backups"
        path.mkdir(parents=True)
        with patch.dict(sys.modules,{"mods_link":None}),safe_io.lock_folders(path):
            with (path / ".write.lock").open("a+b") as second, self.assertRaises(OSError):
                link._lock_byte(second,on=True)

    def test_occupied_source_is_never_adopted(self):
        backup(self.bak,self.rel)
        src=self.root / "touqi-mods/backups"
        put(src.parent / "mod_manager.py")
        backup(src, self.shader)
        with link.write_lock(src), self.assertRaises(RuntimeError):
            link.adopt_old_state(self.mod,self.game)
        self.assertFalse((self.mod/"manifest.json").exists())

    def test_existing_locks_hold_an_old_source_without_writing_it(self):
        backup(self.bak,self.rel)
        src=self.root / "touqi-mods/backups"
        put(src.parent / "mod_manager.py")
        backup(src,self.shader)
        self.assertTrue(link.adopt_old_state(self.mod,self.game))
        self.assertFalse((src / ".write.lock").exists())

    def test_removed_shader_does_not_forget_neighbor(self):
        first = self.shader
        second = "Asset/shader/effect/shake.cmgl"
        path = self.mod / "manifest.json"
        backup(self.mod,first,data=b"bad")
        row = json.loads(path.read_bytes())["files"][0]
        backup(self.mod,second,data=b"good")
        items=json.loads(path.read_bytes())
        items["files"].append(row)
        doc(path,items)
        put(self.game/first,b"current")
        put(self.game/second,b"good")
        aux=self.mod/"original/shader/manifest.json"
        saved={"normal.cmgl":{"size":3},"effect/shake.cmgl":{"size":4}}
        doc(aux,{"files":saved,"schema_version":1})
        put(aux.parent/"normal.cmgl",b"bad")
        keep=put(aux.parent/"effect/shake.cmgl",b"good")
        with patch.object(link,"is_mod_shader",side_effect=lambda rel,fp:fp.read_bytes()==b"bad"):
            link._drop_stale_shaders(self.mod,self.game)
        self.assertEqual(b"good",keep.read_bytes())
        self.assertEqual({"effect/shake.cmgl":{"size":4}},json.loads(aux.read_bytes())["files"])

    def test_index_not_writable_avoids_removing_the_picture(self):
        pic=put(self.assets/"cute/cursor_heart.png")
        marker=doc(self.assets/"mod-index.json",{"installed_files":{"cute/cursor_heart.png":link.sha256_file(pic)}})
        with patch.object(link,"write_atomic",side_effect=OSError("잠김")),self.assertRaises(OSError):
            link.remove_retired(self.game)
        self.assertTrue(pic.is_file())
        self.assertEqual(link.sha256_file(pic),json.loads(marker.read_bytes())["installed_files"]["cute/cursor_heart.png"])

    def test_retry_cleanup_error_rolls_back_the_new_changes(self):
        first, second=self._pairs()
        old=put(first.with_name(first.name+restore.SwapTxn.SUFFIX),b"unresolved")
        txn=restore.SwapTxn()
        self.assertEqual(0,restore.restore(self.bak,self.game,True,txn=txn))
        remove=link.unlink_owned

        def fail(fp):
            if fp==old:
                raise PermissionError("잠김")
            return remove(fp)

        with patch.object(link,"unlink_owned",side_effect=fail), self.assertRaises(OSError):
            txn.commit(retry=True)
        self.assertEqual(b"second-old",second.read_bytes())
        self.assertEqual(b"unresolved",old.read_bytes())

    def test_legacy_backup_lock_not_bypassed_when_the_tool_exists(self):
        folder=self.root/"legacy/backups"
        folder.mkdir(parents=True)
        with safe_io.lock_folders(folder):
            with (folder/".write.lock").open("a+b") as other,self.assertRaises(OSError):
                link._lock_byte(other,on=True)

    def test_legacy_shader_without_build_retained_only_as_evidence(self):
        backup(self.bak,self.rel,build="20")
        src=self.root / "touqi-mods/backups"
        put(src.parent / "mod_manager.py")
        first=backup(src,self.shader,b"origin",build="")
        put(self.game / self.shader,b"modified")
        with patch.object(link,"is_mod_shader",side_effect=lambda rel,fp: fp.read_bytes()==b"modified"):
            got=link.adopt_old_state(self.mod,self.game)
            self.assertEqual({},link.leftovers(self.mod,self.game))
            self.assertIn(self.shader,link.stuck_shaders(self.mod,self.game))
        self.assertFalse(got)
        self.assertEqual(b"origin",first.read_bytes())


class ManagerState(unittest.TestCase):
    setUp = m.RepairState.setUp

    def test_backup_error_keeps_prior_copy_without_adding_another(self):
        _, orphan=m.RepairState._orphan(self)
        with patch.object(mm,"_atomic_write_json",side_effect=OSError("쓰지 못함")),self.assertRaises(OSError):
            m._ensure_real(self.game,self.app,self.mod)
        self.assertEqual(b"broken",orphan.read_bytes())
        self.assertFalse((self.mod/"unlisted").exists())

    def test_previous_unlisted_backup_survives(self):
        _,orphan=m.RepairState._orphan(self)
        keep=put(self.mod/"unlisted"/f"{orphan.name}.{mm._sha256_file(orphan)}",orphan.read_bytes())
        with patch.object(mm,"_atomic_write_json",side_effect=OSError("쓰지 못함")),self.assertRaises(OSError):
            m._ensure_real(self.game,self.app,self.mod)
        self.assertEqual(b"broken",keep.read_bytes())
        self.assertEqual(b"broken",orphan.read_bytes())

    def test_main_build_still_checked_if_steam_unavailable(self):
        other=self.root / "other/mods"
        entry=m.file_info(other,"Asset/data/data00.bin")
        doc(self.bak / "manifest.json",{"buildid":"20","files":[m.file_info(self.bak,"Asset/data/data02.bin")]})
        for version in ("","10"):
            with self.subTest(version=version):
                doc(other/"manifest.json",{"steam_buildid":version,"files":[entry]})
                with patch.object(mm,"check_steam_build",return_value=(None,"20",None)),self.assertRaisesRegex(RuntimeError,"판"):
                    m._ensure_real(self.game,self.app,other)

    def test_cleanup_marker_already_set_when_writing_name_fails(self):
        with patch.object(mm,"_save_ko_name_mode",side_effect=RuntimeError("중단")),self.assertRaises(RuntimeError):
            mm.restore_mods(target="ko",**self.common)
        self.assertTrue(mm._read_active_mods(self.mod).get("leftovers"))
        self.assertEqual("restore-ko",link.interrupted(self.bak,self.game))

    def test_missing_cleanup_helper_stops_before_apply(self):
        initial=self.filemap.read_bytes()
        with patch.object(mm,"_mods_link",return_value=None),self.assertRaisesRegex(RuntimeError,"도구"):
            mm.restore_mods(target="ko",**self.common)
        self.assertEqual(initial,self.filemap.read_bytes())
        self.assertEqual(self.old,mm._read_active_mods(self.mod))


if __name__ == "__main__":
    unittest.main()
