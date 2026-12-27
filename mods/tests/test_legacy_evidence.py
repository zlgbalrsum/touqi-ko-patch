"""예전 폴더의 스킨과 현재 자료를 가짜 파일로 구분해요."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_restore_guard as s
import test_repair_state as m
from test_restore_guard import backup, doc, link, put, restore, safe_io
from test_repair_state import mm
from ingame import patch_ingame_menu as menu


class LegacyProof(unittest.TestCase):
    setUp = s.RestoreGuard.setUp

    def _preview_pair(self, area="scripts"):
        package = self.root / "new-kit"
        source = package / "mods"
        name = "look-ikki-close.png"
        art = put(source / "assets/preview" / name, b"new icon")
        prev = put(self.assets / "preview" / name, b"released icon")
        doc(package / area / "modal-icons.json", {"files": {name: link.sha256_file(art)}})
        self.enterContext(patch.object(link, "__file__", str(package / area / "mods_link.py")))
        self.enterContext(patch.dict(menu._PREVIEW_143, {name: link.sha256_file(prev)}, clear=True))
        return source, prev, art

    def test_old_preview_uses_both_fingerprints_and_survives_interruption(self):
        source, prev, art = self._preview_pair()
        rel = "preview/" + prev.name
        marker = doc(self.assets / "mod-index.json", {"v": 2, "have": ["preview"]})
        before = marker.read_bytes()
        menu.deploy_loose_assets(source.parent, self.game, source, skins=False, dry_run=True)
        self.assertEqual((before, b"released icon"), (marker.read_bytes(), prev.read_bytes()))

        def interrupt(path):
            if path == prev:
                raise OSError("중단")

        with self.assertRaisesRegex(OSError, "중단"):
            menu.deploy_loose_assets(source.parent, self.game, source, skins=False, before_replace=interrupt)
        pending = json.loads(marker.read_bytes())
        self.assertEqual(link.sha256_file(prev), pending["installed_files"][rel])
        self.assertEqual(link.sha256_file(art), pending["pending_files"][rel])
        menu.deploy_loose_assets(source.parent, self.game, source, skins=False)
        self.assertEqual(art.read_bytes(), prev.read_bytes())
        self.assertEqual({rel: link.sha256_file(art)}, json.loads(marker.read_bytes())["installed_files"])

    def test_separate_patch_can_verify_the_old_preview(self):
        source, prev, art = self._preview_pair()
        separate = self.root / "other/mods"
        put(separate / "assets/preview" / art.name, art.read_bytes())
        doc(self.assets / "mod-index.json", {"v": 2, "have": ["preview"]})
        menu.deploy_loose_assets(source.parent, self.game, separate, skins=False)
        self.assertEqual(art.read_bytes(), prev.read_bytes())

    def test_half_replaced_icons_are_recorded_under_their_new_hashes(self):
        source, first, art = self._preview_pair()
        second = put(first.parent / "look-jusa-close.png", b"released two")
        new_two = put(art.parent / second.name, b"new two")
        doc(self.assets / "mod-index.json", {"v": 2, "have": ["preview"]})
        doc(source.parent / "scripts/modal-icons.json",
            {"files": {p.name: link.sha256_file(p) for p in (art, new_two)}})

        def interrupt(path):
            if path == second:
                raise OSError("두 번째 그림")

        with patch.dict(menu._PREVIEW_143, {second.name: link.sha256_file(second)}), self.assertRaises(OSError):
            menu.deploy_loose_assets(source.parent, self.game, source, skins=False, before_replace=interrupt)
        self.assertEqual((b"new icon", b"released two"), (first.read_bytes(), second.read_bytes()))
        menu.deploy_loose_assets(source.parent, self.game, source, skins=False)
        marker = json.loads((self.assets / "mod-index.json").read_bytes())
        self.assertNotIn("pending_files", marker)
        self.assertEqual({"preview/" + p.name: link.sha256_file(p) for p in (art, new_two)}, marker["installed_files"])

    def test_incomplete_new_skin_keeps_existing_tinted_eyes(self):
        source = self.root / "kit/mods"
        key = "Graphics/Oafs/眼-90%/1.png"
        name = "6556146e0623_0123abcd.png"
        eye = put(self.assets / "eyes_meok" / name, b"tinted")
        mine = put(self.assets / "eyes_meok/mine.png", b"mine")
        put(self.assets / "skin_meok/existing.png", b"existing")
        doc(self.assets / "mod-index.json", {"v": 2, "skin_art": {"meok": 10}, "eyes": {key: name},
                                           "installed_files": {"eyes_meok/" + name: link.sha256_file(eye)}})
        cache = source / "skins/cache/meok"
        put(cache / name, b"tinted")
        put(cache / "missing.png", b"")
        put(cache / "box.png", b"box")
        doc(cache / "cache_manifest.json", {"schema_version": link.SKIN_ART_NOW,
                                           "plain_eyes": {"Graphics/UI/box.png": "box.png"},
                                           "overrides": {key: name, "Graphics/UI/x.png": "missing.png",
                                                         "Graphics/UI/box.png": "box.png"}})
        result = menu.deploy_loose_assets(source.parent, self.game, source)
        self.assertTrue(link.has_old_skin_art(self.game))
        self.assertIn("eyes_meok", result["compact_index"]["have"])
        self.assertEqual(0, link.remove_retired(self.game))
        self.assertEqual((b"tinted", b"mine"), (eye.read_bytes(), mine.read_bytes()))
        self.assertEqual(b"box", (self.assets / "skin_meok/box.png").read_bytes())

    def test_unverified_previews_and_modern_records_do_not_fall_back(self):
        source, prev, art = self._preview_pair("tools")
        legacy = {"v": 2, "have": ["preview"]}
        for index in (None, {"v": 2}, {"v": 2, "have": "preview"}, legacy | {"installed_files": {}},
                      legacy | {"pending_files": {}}, legacy | {"installed_files": {"preview/" + prev.name: "other"}}):
            with self.subTest(index=index), self.assertRaises(FileExistsError):
                if index is not None:
                    doc(self.assets / "mod-index.json", index)
                menu.deploy_loose_assets(source.parent, self.game, source, skins=False)
        marker = doc(self.assets / "mod-index.json", legacy)
        for existing, incoming in ((b"my own icon", b"new icon"), (b"released icon", b"changed package")):
            prev.write_bytes(existing)
            art.write_bytes(incoming)
            with self.subTest(existing=existing), self.assertRaises(FileExistsError):
                menu.deploy_loose_assets(source.parent, self.game, source, skins=False)
            self.assertEqual(existing, prev.read_bytes())
            self.assertEqual(legacy, json.loads(marker.read_bytes()))
        art.write_bytes(b"new icon")
        menu.deploy_loose_assets(source.parent, self.game, source, skins=False)
        self.assertEqual(b"new icon", prev.read_bytes())

    def _layout(self, *, backup_kit=False):
        old = self.root / "old"
        new = old / ("scripts/latest" if backup_kit else "updates/v1.4.3")
        entry = put(new / "scripts/mods_link.py")
        self.enterContext(patch.object(link, "__file__", str(entry)))
        return old / "mods", new / "mods"

    def test_retired_fonts_do_not_change_the_menu_on_reinstall(self):
        source = self.root / "kit/mods"
        put(source / "assets/preview/current.png", b"new")
        marker = self.assets / "mod-index.json"
        files = [put(self.assets / "fonts" / face / "18.xfi") for face in link.RETIRED_FONTS]
        hd = put(self.assets / "fonts/notoserifhd/52.xfi", b"hd")
        mine = [put(self.assets / "fonts/jua/my.xfi", b"mine"), put(self.assets / "preview/my.png", b"mine"),
                put(self.game / "Asset/save/touqi_mod_cfg", b"mine"), put(self.game / "Asset/save/save-user", b"mine")]
        doc(marker, {"v": 2, "installed_files": {p.relative_to(self.assets).as_posix(): link.sha256_file(p)
                                                for p in [*files, hd]}})

        def reinstall():
            menu_index = menu.deploy_loose_assets(source.parent, self.game, source, skins=False)["compact_index"]
            link.remove_retired(self.game)
            return menu_index, marker.read_bytes()

        first = reinstall()
        self.assertEqual(["fonts/notoserifhd", "preview"], first[0]["have"])
        self.assertEqual(first, reinstall())
        self.assertTrue(hd.is_file() and all(not p.exists() for p in files))
        link.remove_assets(self.game, settings=False)
        self.assertTrue(all(p.read_bytes() == b"mine" for p in mine))

    def test_matching_old_skin_can_be_cleaned(self):
        old,new = self._layout()
        name = "00b3520e8500_47099f9d.jpg"
        for theme in ("eyeease","night"):
            doc(old / "skins/cache" / theme / "cache_manifest.json", {"overrides":{"a":name}})
            put(old / "skins/cache" / theme / name, b"old-color")
            put(new / "skins/cache" / theme / name, b"new-color")
            put(self.assets / ("skin_"+theme) / name, b"old-color")
        doc(self.assets / "mod-index.json", {"v":2, "skin":{"a":name}, "have":["skin_eyeease","skin_night"]})
        link.remove_assets(self.game, settings=False)
        self.assertFalse(self.assets.exists())

    def test_matching_legacy_kit_but_never_unrelated_directory(self):
        old,new = self._layout(backup_kit=True)
        name = "0abc12345678_abc12345.jpg"
        doc(old / "skins/cache/eyeease/cache_manifest.json", {"overrides":{"a":name}})
        put(old / "skins/cache/eyeease" / name,b"owned")
        put(self.root / "mods/skins/cache/night" / name,b"unrelated")
        known = put(self.assets / "skin_eyeease" / name,b"owned")
        user = put(self.assets / "skin_night" / name,b"unrelated")
        doc(self.assets / "mod-index.json", {"v":2, "skin":{"a":name}})
        link.remove_assets(self.game,settings=False)
        self.assertEqual(b"unrelated",user.read_bytes())
        self.assertFalse(known.exists())

    def test_update_carries_forward_earlier_shapes_using_the_outer_cache(self):
        old,new = self._layout()
        doc(self.assets / "mod-index.json", {"v":2, "have":["shape_realga","shape_realna","shape_realda"]})
        known = []
        for theme in ("realga","realna","realda"):
            item = f"shape_{theme}/daylight/band-78ee8ecd.png"
            put(old / "skins/cache" / item,b"first")
            known.append(put(self.assets / item,b"first"))
        mine = put(self.assets / "shape_realga/daylight/mine.png", b"my-backup")
        menu.deploy_loose_assets(new.parent, self.game, new, skins=False)
        index = json.loads((self.assets / "mod-index.json").read_bytes())
        self.assertEqual(3,len(index["installed_files"]))
        for item in known:
            put(new / "skins/cache" / item.relative_to(self.assets),b"new-color")
        menu.deploy_loose_assets(new.parent, self.game, new, skins=False)
        link.remove_assets(self.game, settings=False)
        self.assertFalse(any(p.exists() for p in known))
        self.assertEqual(b"my-backup",mine.read_bytes())

    def test_stale_art_does_not_materialise_in_a_different_update_folder(self):
        old, new = self._layout()
        item = "shape_realga/daylight/band.png"
        doc(self.assets / "mod-index.json", {"v":2, "have":["shape_realga"]})
        mine = put(self.assets / item,b"same")
        put(old.parent / "updates/v0.9.2/mods/skins/cache" / item,b"same")
        link.remove_assets(self.game, settings=False)
        self.assertEqual(b"same",mine.read_bytes())

    def test_matching_old_manifest_never_claims_changes(self):
        old,new = self._layout()
        name = "0abc12345678_abc12345.jpg"
        doc(old / "skins/cache/night/cache_manifest.json", {"overrides":{"a":name}})
        put(old / "skins/cache/night" / name, b"generated")
        mine = put(self.assets / "skin_night" / name, b"different")
        doc(self.assets / "mod-index.json", {"v":2, "skin":{"a":name}})
        link.remove_assets(self.game,settings=False)
        self.assertEqual(b"different", mine.read_bytes())

    def test_new_manifest_wins_over_legacy(self):
        old,new = self._layout()
        name = "0abc12345678_abc12345.jpg"
        doc(old / "skins/cache/night/cache_manifest.json", {"overrides":{"a":name}})
        put(old / "skins/cache/night" / name, b"mine")
        mine = put(self.assets / "skin_night" / name, b"mine")
        doc(self.assets / "mod-index.json", {"installed_files":{"skin_night/"+name:hashlib.sha256(b"first").hexdigest()}})
        link.remove_assets(self.game,settings=False)
        self.assertEqual(b"mine",mine.read_bytes())

    def test_interrupted_legacy_install_recognizes_only_confirmed_data(self):
        old,new = self._layout()
        materials = {
            "ribbon/0000.png": "ribbon/cache/Graphics_One/0123456789ab_test.png",
            "blush/.0001.png.tmp.1.2": "cute/cache/blush/0001.png",
            "audio/ui_click.mp3": "cute/cache/audio/ui_click.mp3",
            "cute/cursor_heart.png": "cute/cache/sprites/cursor_heart.png",
        }
        for rel, source in materials.items():
            put(old / source, rel.encode())
            put(self.assets / rel, rel.encode())
        mine = ("ribbon/0002.png", "cute/sticker_tear.png", "audio/ui_hover.mp3", "blush/0002.png")
        for rel in mine:
            put(self.assets / rel, b"cut")
        self.assertEqual(0,link.remove_retired(self.game))
        menu.deploy_loose_assets(new.parent,self.game,new,skins=False)
        self.assertEqual(4,link.remove_retired(self.game))
        self.assertTrue(all(not (self.assets / rel).exists() for rel in materials))
        link.remove_assets(self.game,settings=False)
        self.assertEqual([b"cut"]*4,[(self.assets / rel).read_bytes() for rel in mine])

    def test_actual_order_reinstall_then_older_menu_forgets_the_jpegs(self):
        old,new = self._layout()
        for theme in ("eyeease","night"):
            name = "00b3520e8500_47099f9d.jpg"
            src = put(new / "skins/cache" / theme / name,theme.encode())
            doc(src.parent / "cache_manifest.json",{"schema_version":10, "overrides":{"Graphics/a.jpg":name}})
            put(self.assets / ("skin_"+theme) / name,theme.encode())
        doc(self.assets / "mod-index.json", {"v":2,"skin":{"a":"first.png"},"have":["skin_princess"]})
        link.remove_assets(self.game,settings=False)
        self.assertFalse(self.assets.exists())

    def test_legacy_retired_names_alone_are_not_proof(self):
        old,new = self._layout()
        local = put(self.assets / "audio/ui_click.mp3", b"changed")
        put(old / "assets/audio/ui_click.mp3", b"original")
        doc(self.assets / "mod-index.json", {"v": 2, "have": ["audio"]})
        menu.deploy_loose_assets(self.root, self.game, new, skins=False)
        index = json.loads((self.assets / "mod-index.json").read_bytes())
        self.assertNotIn("audio/ui_click.mp3", index["installed_files"])
        link.remove_assets(self.game, settings=False)
        self.assertEqual(b"changed",local.read_bytes())

    def test_standalone_material_needs_the_same_backup_inventory(self):
        old,new = self._layout()
        sibling = self.root / "touqi-mods"
        put(sibling / "mod_manager.py")
        evidence = put(old.parent / "backup/mods/manifest.json",b"first-proof")
        previous = put(sibling / "backups/manifest.json",b"wrong-proof")
        put(sibling / "cute/cache/sprites/cursor_heart.png",b"known")
        fp = put(self.assets / "cute/cursor_heart.png",b"known")
        doc(self.assets / "mod-index.json",{"v":2,"have":["cute"]})
        self.assertEqual({},link.asset_inventory(self.assets, {"v":2}))
        previous.write_bytes(evidence.read_bytes())
        menu.deploy_loose_assets(new.parent,self.game,new,skins=False)
        self.assertEqual(1,link.remove_retired(self.game))
        self.assertFalse(fp.exists())

    def test_unrelated_cache_not_used_when_there_is_no_marker(self):
        old,new = self._layout()
        put(old / "assets/preview/user.png",b"same")
        photo = put(self.assets / "preview/user.png",b"same")
        menu.deploy_loose_assets(new.parent,self.game,new,skins=False)
        link.remove_assets(self.game,settings=False)
        self.assertTrue(photo.is_file())

    def test_versionless_shader_cannot_block_new_shader(self):
        backup(self.bak, self.rel, build="20")
        old = self.root / "touqi-mods" / "backups"
        put(old.parent / "mod_manager.py")
        previous = backup(old, self.shader, data=b"old", build="")
        current = put(self.game / self.shader, b"new")
        with patch.object(link, "is_mod_shader", return_value=False):
            self.assertFalse(link.adopt_old_state(self.mod, self.game))
        self.assertEqual(b"new", current.read_bytes())
        self.assertEqual(b"old", previous.read_bytes())
        self.assertFalse((self.mod / "manifest.json").exists())

    def test_legacy_lock_fallback_honors_existing_byte(self):
        fp = put(self.mod / ".write.lock")
        with patch.dict(sys.modules,{"mods_link":None}),fp.open("a+b") as other:
            link._lock_byte(other,on=True)
            with self.assertRaises(RuntimeError):
                with safe_io.lock_folders(self.mod):
                    self.fail("옛 창이 쓰고 있어요.")

    def test_legacy_lock_fallback_blocks_existing_manager(self):
        fp = put(self.mod / ".write.lock")
        with patch.dict(sys.modules,{"mods_link":None}),safe_io.lock_folders(self.mod):
            with fp.open("a+b") as other,self.assertRaises(OSError):
                link._lock_byte(other,on=True)
        with fp.open("a+b") as other:
            link._lock_byte(other,on=True)
            link._lock_byte(other,on=False)

    def test_second_copy_cannot_hide_an_external_change(self):
        first = backup(self.bak,self.rel)
        manifest = self.bak / "manifest.json"
        rows = json.loads(manifest.read_bytes())
        extra_rel = "Asset/data/data01.bin"
        second = backup(self.bak, extra_rel, b"second")
        rows["files"].extend(json.loads(manifest.read_bytes())["files"])
        doc(manifest,rows)
        dst1 = put(self.game / self.rel,b"start1")
        dst2 = put(self.game / extra_rel,b"start2")
        swap = restore.SwapTxn.swap_in

        def change(txn,src,dst):
            swap(txn,src,dst)
            if dst == dst2:
                link.write_atomic(dst1, b"user")

        with patch.object(restore.SwapTxn,"swap_in",change),self.assertRaises(RuntimeError):
            restore.restore(self.bak,self.game,True)
        self.assertEqual(b"user",dst1.read_bytes())
        self.assertEqual(b"start2",dst2.read_bytes())
        self.assertEqual(b"start1",dst1.with_name(dst1.name+restore.SwapTxn.SUFFIX).read_bytes())
        self.assertEqual((b"original",b"second"),(first.read_bytes(),second.read_bytes()))

    def test_second_retry_does_not_overwrite_older_previous(self):
        src = backup(self.bak,self.rel)
        dst = put(self.game / self.rel,b"current")
        previous = put(dst.with_name(dst.name+restore.SwapTxn.SUFFIX), b"oldest")
        txn = restore.SwapTxn()
        txn.swap_in(src, dst)
        self.assertEqual([],txn.rollback())
        self.assertEqual(b"current",dst.read_bytes())
        self.assertEqual(b"oldest",previous.read_bytes())


class PlayerState(unittest.TestCase):
    setUp = m.RepairState.setUp

    def test_legacy_unlisted_data_is_never_reseeded(self):
        rel = "Asset/data/data00.bin"
        fm = self.bak / "original/filemap.bin"
        entry = m.file_info(self.bak, "Asset/data/filemap.bin")
        put(fm,self.before)
        entry.update(size=len(self.before),sha256=mm._sha256_file(fm))
        doc(self.bak/"manifest.json",{"buildid":"10","files":[entry]})
        put(self.game / rel,b"x")
        old = put(self.mod / "original/data00.bin",b"unregistered")
        with self.assertRaises(RuntimeError):
            m._ensure_real(self.game,self.app,self.mod)
        self.assertEqual(b"unregistered",old.read_bytes())
        self.assertFalse((self.mod/"manifest.json").exists())

    def _backup_pair(self):
        rel = "Asset/shader/normal.cmgl"
        doc(self.bak / "manifest.json", {"buildid":"10","files":[m.file_info(self.bak,"Asset/data/data03.bin")]})
        source = put(self.game / rel,b"original")
        dest = self.mod / "original" / rel
        return source,dest

    def test_mid_copy_source_must_still_match(self):
        source,dest = self._backup_pair()
        original = mm._atomic_copy2

        def shift(src,dst,**kwargs):
            if dst == dest:
                source.write_bytes(b"altered")
            original(src,dst,**kwargs)

        with patch.object(mm,"_atomic_copy2",side_effect=shift), self.assertRaises(OSError):
            m._ensure_real(self.game,self.app,self.mod)
        self.assertFalse(dest.exists() or (self.mod/"manifest.json").exists())

    def test_new_target_during_copy_survives(self):
        _,dest = self._backup_pair()
        original = mm._atomic_copy2

        def race(src,dst,**kwargs):
            if dst == dest:
                put(dst,b"user")
            original(src,dst,**kwargs)

        with patch.object(mm,"_atomic_copy2",side_effect=race), self.assertRaises(OSError):
            m._ensure_real(self.game,self.app,self.mod)
        self.assertEqual(b"user",dest.read_bytes())
        self.assertFalse((self.mod/"manifest.json").exists())

    def test_retry_message_never_asks_for_reset(self):
        doc(self.active,{"mode":"ko_vanilla","last_options":self.old["options"]})
        before = self.cfg.read_bytes()
        link.begin(self.bak,"apply")
        with patch.object(link,"remove_assets",side_effect=OSError("잠김")),self.assertRaisesRegex(RuntimeError,"고치기"):
            mm.repair_mods(**self.common)
        mm.repair_mods(**self.common)
        self.assertEqual(before,self.cfg.read_bytes())

    def test_bad_cache_is_not_an_option_error(self):
        link.begin(self.bak,"apply")
        error = json.JSONDecodeError("깨진 목록","{",0)
        with patch.object(mm,"_ensure_ingame_loose_caches",side_effect=error), self.assertRaisesRegex(RuntimeError,"설치 자료 목록") as raised:
            mm.repair_mods(**self.common)
        self.assertNotIn("이전 설정 기록",str(raised.exception))


if __name__ == "__main__":
    unittest.main()
