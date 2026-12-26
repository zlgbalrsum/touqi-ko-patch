"""시험에 쓰는 재료(원본 백업 · 번역 원고)를 갖춘 폴더를 찾아요. 재료는 저장소에 안 올려서 git 작업 사본(worktree)에는 없어요."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def use_main_checkout() -> None:
    """작업 사본에서 그대로 돌려도 되게, 재료가 있는 원래 폴더를 `TOUQI_KO_DIR` 에 적어요. 이미 적혀 있거나 재료가 곁에 있으면 그대로 둬요."""
    git = ROOT / ".git"
    if os.environ.get("TOUQI_KO_DIR") or (ROOT / "backups" / "manifest.json").is_file() or not git.is_file():
        return
    try:
        label, _, value = git.read_text(encoding="utf-8-sig").partition(":")
        if label != "gitdir" or not value.strip():
            return
        info = (ROOT / value.strip()).resolve()
    except (OSError, RuntimeError, ValueError):
        return
    if info.parent.name != "worktrees" or info.parent.parent.name != ".git":
        return
    main = info.parents[2]
    if (main / "backups" / "manifest.json").is_file():
        os.environ["TOUQI_KO_DIR"] = str(main)


def material(name: str) -> Path:
    """저장소에 안 올린 재료 하나의 자리. 곁에 없으면 재료 폴더에서 찾아요."""
    here = ROOT / name
    return here if here.exists() else Path(os.environ.get("TOUQI_KO_DIR") or ROOT) / name
