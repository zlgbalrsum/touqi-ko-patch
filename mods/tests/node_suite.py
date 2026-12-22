"""게임 엔진을 흉내 낸 무대(`engine_harness.js`)에서 JS 시험 파일 하나를 돌려요. 창은 안 떠요."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingame import settings  # noqa: E402


def run_node_suite(script: Path, symbols: Path | None = None, audio: Path | None = None) -> dict:
    """시험이 마지막 줄에 찍은 JSON 을 돌려줘요. 하나라도 어긋나면 AssertionError."""
    with tempfile.TemporaryDirectory(prefix="touqi_node_") as tmp:
        runtime = Path(tmp) / "runtime.js"
        runtime.write_text(settings.load_runtime_js(), encoding="utf-8")
        env = os.environ | {
            "ENGINE_HARNESS_RUNTIME": str(runtime),
            "ENGINE_HARNESS_SYMBOLS": str(symbols or ""),
            "ENGINE_HARNESS_AUDIO": str(audio or ""),
        }
        proc = subprocess.run(
            ["node", str(script)], capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    if proc.returncode != 0:
        raise AssertionError(f"{script.name} 실패:\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])
