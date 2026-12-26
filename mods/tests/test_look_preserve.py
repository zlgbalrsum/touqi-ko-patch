"""보기 선택의 충돌을 가짜 상태 폴더에서만 시험해요."""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, mock, main
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from look import look


class LookPreserve(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="touqi-look-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root/"백업"/"표시"
        self.file = self.state/"look.json"
        self.addCleanup(look._unsaved.clear)

    def test_settings_before_install_survive(self):
        look.save(self.state, {"hue":"ikki"})
        self.assertFalse(self.state.exists())
        self.state.parent.mkdir()
        self.assertEqual(look.read(self.state)["hue"],"ikki")
        self.assertTrue(self.file.is_file())

    def test_newer_hue_wins_while_unsaved_tone_survives(self):
        look.save(self.state, {"hue":"ikki","tone":"night"})
        self.state.mkdir(parents=True)
        self.file.write_text('{"hue":"jijeon"}',encoding="utf-8")
        self.assertEqual(look.read(self.state), {"hue":"jijeon","tone":"night"})
        self.assertEqual(json.loads(self.file.read_text("utf-8"))["hue"],"jijeon")

    def test_palette_is_never_a_save_target(self):
        folder=self.root/"모양원본"
        folder.mkdir()
        path=folder/"look.json"
        path.write_bytes((look.LOOK_DIR/"look.json").read_bytes())
        original=path.read_bytes()
        with mock.patch.object(look,"LOOK_DIR",folder):
            try:look.save(folder,{"hue":"ikki"})
            except ValueError:pass
        self.assertEqual(path.read_bytes(),original)

    def test_unrelated_future_keys_survive(self):
        self.state.mkdir(parents=True)
        self.file.write_text('{"tone":"night","newMode":2}',encoding="utf-8")
        self.assertEqual(look.save(self.state,{"hue":"ikki"})["tone"],"night")
        self.assertEqual(json.loads(self.file.read_text("utf-8"))["newMode"],2)

    def test_failed_read_keeps_existing_file(self):
        self.state.mkdir(parents=True)
        self.file.write_text('{"hue":"ikki"',encoding="utf-8")
        original=self.file.read_bytes()
        look.save(self.state,{"tone":"night"})
        look.read(self.state)
        self.assertEqual(self.file.read_bytes(),original)

    def test_pending_save_does_not_override_a_renewed_file(self):
        self.state.mkdir(parents=True)
        self.file.write_text('{"tone":"day","hue":"jusa"}',encoding="utf-8")
        with mock.patch.object(look,"_write",return_value=False):
            self.assertEqual(look.save(self.state,{"hue":"ikki"})["hue"],"ikki")
        self.file.write_text('{"tone":"night","hue":"jijeon"}',encoding="utf-8")
        self.assertEqual(look.read(self.state),{"tone":"night","hue":"jijeon"})

if __name__=="__main__":
    main()
