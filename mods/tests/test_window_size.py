"""PC의 모드 설정과 컴패니언이 각각 기억한 크기를 확인해요. 합성 임시 폴더만 써요."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from look import look  # noqa: E402


class WindowSize(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "backup" / "mods"
        self.gui = self.root / ".touqi-window-gui.json"
        self.item = dict(width=1280, height=720, locked=True, fit=False, revision=0)

    def save(self, item=None, pane="gui"):
        return look.save(self.state, {"windowSize": self.item if item is None else item}, pane)

    def test_first_read_creates_nothing_and_stays_separate(self):
        before = look.read(self.state, "companion")["windowSize"]
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(before["locked"])
        self.assertNotIn("windowSize", look.read(self.state))
        self.assertEqual(self.save()["windowSize"], {**self.item, "revision": 1})
        self.assertTrue(self.gui.exists())
        self.assertFalse(self.state.exists())
        self.assertEqual(look.read(self.state, "companion")["windowSize"], before)
        self.save({**self.item, "width": 940, "fit": True}, "companion")
        self.assertEqual(look.read(self.state, "gui")["windowSize"]["width"], 1280)
        self.assertTrue(look.read(self.state, "companion")["windowSize"]["fit"])

    def test_old_settings_and_mute_unchanged(self):
        self.state.mkdir(parents=True)
        look.save(self.state, {"tone": "night", "hue": "ikki", "buttonSound": "off"})
        baseline = look.read(self.state)
        sound = look._sound_path(self.state).read_bytes()
        look.save(self.state, {"windowSize": self.item, "tone": "day", "buttonSound": "on"}, "gui")
        self.assertEqual(look._sound_path(self.state).read_bytes(), sound)
        self.assertEqual(look.read(self.state), baseline)
        self.assertEqual(look.read(self.root / "backups" / "mods", "gui")["windowSize"]["width"], 1280)

    def test_no_overwrite_if_broken_or_not_readable(self):
        self.gui.write_bytes(b'{"width":')
        self.assertEqual(self.save()["windowIssue"], "storage")
        self.assertEqual(self.gui.read_bytes(), b'{"width":')
        self.gui.write_text(json.dumps(self.item), encoding="utf-8")
        raw = self.gui.read_bytes()
        with patch.object(look.safe_io, "atomic_write_bytes", side_effect=PermissionError):
            self.assertEqual(self.save({**self.item, "height": 640})["windowIssue"], "storage")
        self.assertEqual(self.gui.read_bytes(), raw)

    def test_late_write_and_noop(self):
        first = self.save()["windowSize"]
        second = self.save({**first, "locked": False})["windowSize"]
        self.assertEqual(self.save({**first, "height": 960}), {"windowSize": second, "windowIssue": "changed"})
        self.assertEqual(self.save(second), {"windowSize": second})
        self.assertEqual(json.loads(self.gui.read_bytes()), second)

    def test_another_process_writing_keeps_the_old_file_and_allows_retry(self):
        first = self.save()["windowSize"]
        before = self.gui.read_bytes()
        new = {**first, "width": 1500}
        with look.safe_io.lock_folders(self.gui):
            self.assertEqual(look.window_size(self.state, "gui"), {"windowIssue":"storage"})
            self.assertEqual(self.save(new), {"windowIssue":"storage"})
            self.assertEqual(self.gui.read_bytes(), before)
        self.assertEqual(self.save(new)["windowSize"], {**new, "revision": first["revision"] + 1})

    def test_simultaneous_changes_never_combine_two_different_choices(self):
        from concurrent.futures import ThreadPoolExecutor
        choices = [{**self.item, "width":900+i, "height":700+i, "locked":i%2==0} for i in range(6)]
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(self.save, choices))
        self.assertEqual(sum("windowIssue" not in r for r in results), 1)
        chosen = json.loads(self.gui.read_bytes())
        self.assertIn(chosen, [{**c, "revision":1} for c in choices])
        self.assertEqual([r["windowSize"] for r in results], [chosen] * len(choices))

    def test_only_follow_our_previous_value_when_acknowledgement_arrives_late(self):
        first = self.save()["windowSize"]
        picked = {**self.item, "width": 1130}
        moved = look.save(self.state, {"windowSize": picked, "beforeSize": self.item}, "gui")
        self.assertEqual(moved["windowSize"], {**picked, "revision": first["revision"] + 1})
        other = self.save({**moved["windowSize"], "height": 800})["windowSize"]
        late = look.save(self.state, {"windowSize": picked, "beforeSize": self.item}, "gui")
        self.assertEqual(late, {"windowSize": other, "windowIssue": "changed"})
        self.assertEqual(json.loads(self.gui.read_bytes()), other)

    def test_only_accept_whole_bounded_pixels_and_flags(self):
        for bad in (True, 319, 7681, "620", None, [], {}, 720.1, -3):
            with self.subTest(bad=bad):
                self.assertEqual(self.save({**self.item, "width": bad})["windowIssue"], "invalid")
                self.assertEqual(self.save({**self.item, "height": bad})["windowIssue"], "invalid")
        for key, bad in (("locked", 1), ("fit", "true"), ("revision", True), ("revision", -1), ("unknown", "x")):
            self.assertEqual(self.save({**self.item, key: bad})["windowIssue"], "invalid")
        self.assertFalse(self.gui.exists())
        self.assertFalse(self.save({**self.item, "width": 320, "height": 7680}).get("windowIssue"))


if __name__ == "__main__":
    unittest.main()
