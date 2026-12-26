"""실제 파일을 만들거나 정리하지 않고 시험 상자 소유 범위를 대조해요."""

from __future__ import annotations

import io
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

import e2e_install as module  # noqa: E402


def simulate(ok: bool, *, exists: bool = False, changed: bool = False, link: bool = False,
             busy: bool = False, interrupted: bool = False, marked: bool = False):
    root = Path("용도별-시험")
    box, other = root / "이번", root / "다른-실패"
    visits, notes, calls = [], [], []
    ticks = iter((1, 2 if changed else 1))

    def children(where):
        visits.append(where)
        if where == root:
            return iter((box, other))
        return iter((box / "기존",)) if busy else iter(())

    def body():
        calls.append(box)
        if interrupted:
            raise KeyboardInterrupt
        return ok

    def opened(where, mode="r", **kwargs):
        notes.append((where, mode))
        if marked:
            raise FileExistsError()
        return io.StringIO()

    effect = FileExistsError() if exists else None
    with (patch.object(Path, "mkdir", side_effect=effect),
          patch.object(Path, "absolute", lambda path: path),
          patch.object(Path, "resolve", lambda path: path if not link else other),
          patch.object(Path, "lstat", lambda path: SimpleNamespace(st_dev=5, st_ino=next(ticks), st_mode=stat.S_IFDIR)),
          patch.object(Path, "iterdir", children),
          patch.object(Path, "is_dir", lambda path: True),
          patch.object(Path, "is_file", lambda path: path == other / "이-시험은-실패했어요.txt"),
          patch.object(Path, "open", opened),
          patch.object(module, "_drop", Mock()) as dropped):
        try:
            result = module.in_box(box, body)
        except KeyboardInterrupt:
            result = "중단"
        except ValueError:
            result = "거부"
        names = [event.args[0].name for event in dropped.call_args_list]
    return result, names, root in visits, len(calls), [mode for _, mode in notes]


def test_scope() -> None:
    assert simulate(False) == (False, [], False, 1, ["x"])
    assert simulate(True) == (True, ["이번"], False, 1, [])
    assert simulate(True, exists=True) == (True, [], False, 1, [])
    assert simulate(False, interrupted=True) == ("중단", [], False, 1, ["x"])
    assert simulate(False, marked=True) == (False, [], False, 1, ["x"])
    for ok in (False, True):
        assert simulate(ok, changed=True) == (ok, [], False, 1, [])
        assert simulate(ok, link=True) == ("거부", [], False, 0, [])
        assert simulate(ok, busy=True, exists=True) == ("거부", [], False, 0, [])


if __name__ == "__main__":
    test_scope()
    print("[PASS] test_scope")
