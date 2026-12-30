"""실제 게임에서 찾은 줄바꿈 · 미리보기 · 자막 문제를 엔진 대본으로 봐요. 게임은 켜지 않아요.

  python -B mods/tests/test_chat_flow.py
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent.parent / "tools")]
import patch_engine_cg as pec  # noqa: E402
from ingame import xor_codec  # noqa: E402
from materials import ROOT  # noqa: E402
from test_shapes import ORIGINALS, _face_file, _require_originals, _run  # noqa: E402


def test_chat_history_and_captions_in_the_real_engine() -> None:
    _require_originals()
    with tempfile.TemporaryDirectory(prefix="touqi_chat_") as tmp:
        spec = pec.load_patch_spec(ROOT / "translations" / "engine-ui.json")
        patched = pec.apply_deltas_in_memory((ORIGINALS / "engine.cg").read_bytes(), spec)
        engine = Path(tmp) / "engine-ko.js"
        engine.write_text(xor_codec.decrypt_engine_cg(patched)[0], encoding="utf-8", newline="")
        table, _ = _face_file(Path(tmp))
        assert _run("chat_flow_suites.js", {"PATCHED_ENGINE": str(engine), "FACES": str(table)})["ok"]


if __name__ == "__main__":
    test_chat_history_and_captions_in_the_real_engine()
    print("[PASS] 말풍선 · 지난 대화 · 영상 자막을 확인했어요.")
