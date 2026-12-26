"""막대의 방향키 이동과 이전 판 설정 보존을 모의 자료로만 확인해요."""
from pathlib import Path
import sys
from unittest import TestCase, main, mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from ingame import modal_look, settings
from node_suite import run_node_suite


class SliderChoice(TestCase):
    def test_expanded_controls_fit_the_options(self):
        for height, row in [(34, 4), (40, 8), (44, 4)]:
            controls = {**modal_look.control_source(), "height":height, "row":row}
            with mock.patch.object(modal_look, "control_source", return_value=controls):
                score = run_node_suite(HERE / "modal_room_suites.js")
            self.assertEqual(score["tests"],28)

    def test_direction_keys_and_pad(self):
        proof = run_node_suite(HERE / "slider_choice_suites.js")
        self.assertEqual(proof["tests"], 6)

    def test_patch_preserves_newer_version_and_valid_choices(self):
        saved = {"font":"jua","v":3,"theme":"night","qteMult":3,"extra":7}
        result = settings.merge(saved, {"theme":"오타","font":None,"v":2,"qteMult":None})
        self.assertEqual({k:result[k] for k in saved},saved)
        self.assertEqual(settings.merge(saved,{"font":"pixel","v":4})["v"],4)
        self.assertEqual(settings.merge(saved,{"font":"pixel","v":4})["font"],"pixel")

    def test_calm_allows_a_partial_update(self):
        cfg = {"flashCalm":"zero","shakeCalm":"soft","effectCalm":"off"}
        update = settings.merge(cfg,{"horrorCalm":"없는값","shakeCalm":"off"})
        self.assertEqual([update[k] for k in ("flashCalm","shakeCalm","effectCalm")],["zero","off","off"])

    def test_slot_parts_are_patched_individually(self):
        active = settings.normalize({"mine1":{"dialog":"night","name":"jusa"}})
        update = settings.merge(active,{"mine1":{"name":"모르는 값","menu":"jijeon"}})
        self.assertEqual(update["mine1"]["dialog"],active["mine1"]["dialog"])
        self.assertEqual(update["mine1"]["name"],active["mine1"]["name"])
        self.assertEqual(update["mine1"]["menu"],"jijeon")


if __name__ == "__main__":
    main()
