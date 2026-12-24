"""끝단 시험이 게임 사본 상자를 스스로 치우는지 시험해요(`tools/e2e_install.py` 의 `in_box`).

    python -B mods/tests/test_e2e_box.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from e2e_install import in_box  # noqa: E402


def test_only_latest_failure_is_left() -> None:
    with tempfile.TemporaryDirectory(prefix="touqi_box_") as tmp:
        root = Path(tmp)
        mine = root / "남의 폴더"
        mine.mkdir()

        def run(name: str, ok: bool) -> None:
            def body() -> bool:
                (root / name / "game").mkdir(parents=True)
                locked = root / name / "game" / "a.bin"
                locked.write_bytes(b"x")
                locked.chmod(0o444)
                return ok

            assert in_box(root / name, body) is ok

        run("fail1", False)
        run("pass", True)
        assert {p.name for p in root.iterdir()} == {"남의 폴더", "fail1"}
        run("fail2", False)
        assert {p.name for p in root.iterdir()} == {"남의 폴더", "fail2"}

        def boom() -> bool:
            (root / "멈춤").mkdir()
            raise RuntimeError("시험")

        try:
            in_box(root / "멈춤", boom)
        except RuntimeError:
            pass
        assert {p.name for p in root.iterdir()} == {"남의 폴더", "멈춤"}


if __name__ == "__main__":
    test_only_latest_failure_is_left()
    print("[PASS] test_only_latest_failure_is_left")
