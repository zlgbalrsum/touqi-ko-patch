"""게임 바깥의 클릭 효과와 창 사이 선택 보존을 확인해요."""
from pathlib import Path
from unittest import TestCase, main, mock
import io
import json
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from look import look


class ButtonSound(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="touqi-feedback-")
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "mods"
        self.addCleanup(look._unsaved.pop, str(self.state), None)
        self.file = self.state / "look.json"
        self.sound = look._sound_path(self.state)
        self.addCleanup(look._pending_sound.pop, self.sound, None)

    def screen(self):
        return look.render('<html lang="ko"><!--look-->', self.state)

    def test_fixed_audio_paths(self):
        self.assertEqual(set(look.BUTTON_SOUNDS), {"tap", "press", "slide", "return"})
        for name, url in look.BUTTON_SOUNDS.items():
            with self.subTest(name=name):
                self.assertEqual(url, "/look/" + name + ".wav")
                mime, raw = look.asset(url)
                self.assertEqual(mime, "audio/wav")
                with wave.open(io.BytesIO(raw)) as fx:
                    self.assertEqual((fx.getnchannels(), fx.getsampwidth(), fx.getframerate()), (1, 2, 44100))
                    self.assertTrue(0.04 < fx.getnframes() / fx.getframerate() < 0.25)
        for target in ("/tap.wav", "/look/other.wav", "/look/../tap.wav", "/look/../look/tap.wav"):
            self.assertIsNone(look.asset(target))

    def test_before_and_after_setting(self):
        self.assertIn('data-button-sound="on"', self.screen())
        self.assertFalse(self.file.exists())
        look.save(self.state, {"buttonSound": "off"})
        self.assertIn('data-button-sound="off"', self.screen())
        self.assertFalse(self.file.exists())
        self.assertEqual(json.loads(self.sound.read_bytes())["buttonSound"], "off")

    def test_partial_preferences_are_merged(self):
        self.state.mkdir()
        self.file.write_text('{"hue":"ikki","newMode":4}', encoding="utf-8")
        look.save(self.state, {"buttonSound": "off"})
        look.save(self.state, {"tone": "night"})
        for bad in (True, None, "auto", 1, [], {}, 'x" onload="alert(1)'):
            look.save(self.state, {"buttonSound": bad})
        expected = {"hue":"ikki", "newMode":4, "tone":"night"}
        self.assertEqual(look.read(self.state)["buttonSound"], "off")
        self.assertEqual(json.loads(self.file.read_bytes()), expected)
        self.assertEqual(look.save(self.state, {"buttonSound": "on"})["buttonSound"], "on")
        self.assertEqual(json.loads(self.file.read_bytes()), expected)

    def test_first_install_and_new_build_use_the_same_choice(self):
        before = self.state.parent / "backup" / "mods"
        look.save(before, {"buttonSound":"off"})
        self.assertFalse(before.parent.exists(), "설정 때문에 빈 게임 백업을 만들지 않아요")
        self.assertNotIn(look._sound_path(before), look._pending_sound)
        before.mkdir(parents=True)
        self.assertEqual(look.read(before)["buttonSound"], "off")
        after = self.state.parent / "backups" / "mods"
        after.mkdir(parents=True)
        self.assertEqual(look.read(after)["buttonSound"], "off")

    def test_corrupt_file_stays_silent_then_recovers(self):
        self.state.mkdir()
        original = b'{"buttonSound":"on","revision":1}'
        self.sound.write_bytes(b'{"buttonSound":')
        self.assertIn('data-button-sound="off"', self.screen())
        self.assertEqual(look.save(self.state, {"buttonSound":"off","soundRevision":"1"})["soundPending"], "true")
        self.assertEqual(self.sound.read_bytes(), b'{"buttonSound":')
        self.sound.write_bytes(original)
        self.assertEqual(look.read(self.state)["buttonSound"], "off")
        self.assertEqual(json.loads(self.sound.read_bytes())["buttonSound"], "off")

    def test_pending_mute_and_newer_tone(self):
        with mock.patch.object(look.safe_io, "atomic_write_bytes", side_effect=PermissionError):
            result = look.save(self.state, {"buttonSound":"off"})
            self.assertEqual(result.get("soundPending"), "true")
            self.assertIn('data-sound-pending="server"', self.screen())
            self.assertIn('data-button-sound="off"', self.screen())
        self.state.mkdir(exist_ok=True)
        self.file.write_text('{"tone":"day"}', encoding="utf-8")
        self.assertEqual(look.read(self.state)["buttonSound"], "off")
        self.assertEqual(json.loads(self.file.read_bytes()), {"tone":"day"})
        self.assertEqual(json.loads(self.sound.read_bytes())["buttonSound"], "off")

    def test_unreadable_pending_enable_does_not_override_another_mute(self):
        look.save(self.state, {"buttonSound":"on"})
        with mock.patch.object(look.safe_io, "lock_folders", side_effect=OSError):
            self.assertEqual(look.save(self.state, {"buttonSound":"on"})["soundPending"], "true")
        held = look._pending_sound.pop(self.sound)
        self.assertEqual(held, (1, "on"))
        look.save(self.state, {"buttonSound":"off"})
        look._pending_sound[self.sound] = held
        before = self.sound.read_bytes()
        self.assertEqual(look.read(self.state)["buttonSound"], "off")
        self.assertEqual(self.sound.read_bytes(), before)

    def test_older_pending_mute_respects_a_newer_explicit_enable(self):
        for mode, other in (("off","on"), ("on","off")):
            start = look.save(self.state, {"buttonSound":other})
            with mock.patch.object(look.safe_io, "lock_folders", side_effect=OSError):
                blocked = look.save(self.state, {"buttonSound":mode, "soundRevision":start["soundRevision"]})
            self.assertEqual(blocked["soundPending"], "true")
            held = look._pending_sound.pop(self.sound)
            look.save(self.state, {"buttonSound":mode})
            latest = look.save(self.state, {"buttonSound":other})
            before = self.sound.read_bytes()
            look._pending_sound[self.sound] = held
            self.assertEqual(look.read(self.state), {**latest,"soundChanged":"true"})
            self.assertEqual(self.sound.read_bytes(), before)
            self.assertEqual(look.read(self.state), latest)

    def test_no_baseline_never_overwrites_recovered_settings(self):
        self.state.mkdir()
        with mock.patch.object(Path, "read_text", side_effect=PermissionError):
            result = look._sound(self.state, {"buttonSound":"off"})
        self.assertEqual(result["soundPending"], "true")
        saved = b'{"buttonSound":"on","revision":4}'
        self.sound.write_bytes(saved)
        self.assertEqual(look.read(self.state)["buttonSound"], "on")
        self.assertEqual(self.sound.read_bytes(), saved)
        # 처음부터 판을 읽지 못한 새 창의 늦은 요청은 판을 보내지 않던 옛 창과 구별해요.
        late = look.save(self.state, {"buttonSound":"off", "soundRevision":""})
        self.assertEqual(late["soundChanged"], "true")
        self.assertEqual(self.sound.read_bytes(), saved)

    def test_newer_window_wins_on_storage_recovery(self):
        with mock.patch.object(look.safe_io, "atomic_write_bytes", side_effect=PermissionError):
            look.save(self.state, {"buttonSound":"off"})
        self.state.mkdir(exist_ok=True)
        self.sound.write_text('{"buttonSound":"on","revision":1}', encoding="utf-8")
        self.assertEqual(look.read(self.state)["buttonSound"], "on")
        self.assertEqual(json.loads(self.sound.read_bytes()), {"buttonSound":"on", "revision":1})


if __name__ == "__main__":
    main()
