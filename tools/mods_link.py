"""한패와 모드팩(`mods/`)을 잇는 곳. 한패 설치기와 모드 매니저가 함께 써요.

파이썬 기본 기능만 써요. 모드를 한 번도 안 쓴 사람에게는 아무 일도 하지 않아요.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

from pack import sha256_file

# 모드팩이 게임 폴더 Asset/mod 안에 만드는 것만 지워요
_ASSET_DIRS = re.compile(r"^(ribbon|blush|ribbon_blush|cute|symbols|audio|(skin|eyes)_[a-z]+)$")
_STEAM_VERIFY = "Steam의 「게임 파일 무결성 검사」"


def _load(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _entries(state_dir: Path) -> list[tuple[str, Path, dict]] | None:
    """모드 백업 목록 `[(게임 안 경로, 백업 파일, 항목)]`. 목록이 없거나 하나라도 안 맞으면 None."""
    files = _load(state_dir / "manifest.json").get("files")
    if not isinstance(files, list):
        return None
    out = []
    for e in files:
        try:
            rel = str(e["game_rel_path"]).replace("\\", "/")
            fp = state_dir / str(e["backup_rel_path"])
            inside = fp.resolve().is_relative_to(state_dir.resolve())
            if not inside or ".." in rel.split("/") or not rel.startswith("Asset/"):
                return None
            if fp.stat().st_size != int(e["size"]) or sha256_file(fp) != str(e["sha256"]):
                return None
        except (KeyError, TypeError, ValueError, OSError):
            return None
        out.append((rel, fp, e))
    return out


def adopt_old_state(state_dir: Path, log=print) -> bool:
    """따로 받아 쓰던 모드팩(v1.0.x)의 원본 백업과 적용 기록을 이어받아요. 옛 폴더는 읽기만 해요.

    `state_dir` 는 `<한패 폴더>/backup/mods` 예요. 옛 모드팩은 한패 폴더 옆에 두게 되어 있었어요.
    이름을 바꿨거나 한패 폴더 안에 둔 경우까지 찾아요.
    """
    if (state_dir / "manifest.json").exists() or not (state_dir.parent / "manifest.json").is_file():
        return False
    root = state_dir.resolve().parent.parent
    seen: set[Path] = set()
    for base, pattern in (
        (root.parent, "touqi-mods*/backups"),
        (root.parent, "touqi-mods*/touqi-mods*/backups"),
        (root, "*/backups"),
        (root, "*/*/backups"),
        (root.parent, "*/backups"),
        (root.parent, "*/*/backups"),
    ):
        for old in sorted(base.glob(pattern), reverse=True):
            if old in seen or not (old / "manifest.json").is_file() or not (old.parent / "mod_manager.py").is_file():
                continue
            seen.add(old)
            if _entries(old) is None:
                log(f"[안내] 예전 모드팩의 백업이 온전하지 않아 이어받지 않았어요: {old}")
                continue
            copy_tree_atomically(old, state_dir)
            log(f"[안내] 예전 모드팩의 원본 백업과 설정을 이어받았어요: {old}")
            return True
    return False


def copy_tree_atomically(src: Path, dst: Path) -> None:
    """폴더를 옆 이름으로 다 복사한 뒤 이름만 바꿔요. 도중에 끊겨도 반쪽짜리가 남지 않아요."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(".write.lock", "*.tmp.*"))
        if dst.is_dir():
            dst.rmdir()  # 빈 폴더일 때만 성공해요
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)


def clear_interrupted(game_dir: Path) -> None:
    """모드 적용이 도중에 끊긴 흔적을 치워요. 한패가 전부 새로 깐 뒤에만 불러요.

    남겨 두면 다음 모드 실행이 「끊긴 교체」로 보고 옛 파일을 되돌려요.
    """
    for sub in ("data", "script", "font", "shader"):
        for fp in (game_dir / "Asset" / sub).glob(".*"):
            if fp.is_file() and re.match(r"^\.(touqi-swap\..+\.json|.+\.(new|prev)\.\d+\.\d+)$", fp.name):
                fp.unlink()


def write_atomic(path: Path, raw: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}")
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def is_modded(state_dir: Path) -> bool:
    return _load(state_dir / "active-mods.json").get("mode") == "modded"


def leftovers(state_dir: Path, game_dir: Path) -> dict[str, Path]:
    """모드가 바꿔 둔 파일 중 한패가 안 다루는 것(`data00~01.bin` · 셰이더) → 원본 백업."""
    entries = _entries(state_dir)
    if entries is None:
        if not is_modded(state_dir):
            return {}
        raise RuntimeError(
            f"모드의 원본 백업이 없거나 손상돼서 아무것도 바꾸지 않고 멈췄어요: {state_dir}\n"
            f"  {_STEAM_VERIFY}로 원본을 되돌린 뒤, 이 폴더를 다른 곳으로 옮기고 다시 실행해 주세요."
        )
    out: dict[str, Path] = {}
    for rel, fp, e in entries:
        if rel == "Asset/shader/bitmap.cmgl":
            continue  # 한패가 직접 다뤄요
        cur = game_dir / rel
        if not cur.is_file() or cur.stat().st_size != e["size"] or sha256_file(cur) != e["sha256"]:
            out[rel] = fp
    return out


def remove_assets(game_dir: Path, *, settings: bool) -> int:
    """게임 폴더에 풀어 둔 모드 그림 · 소리(`Asset/mod`)를 지워요. `settings` 면 모드 설정 파일도 지워요."""
    removed = 0
    mod_root = game_dir / "Asset" / "mod"
    linked = os.path.normcase(os.path.realpath(mod_root)) != os.path.normcase(
        os.path.join(os.path.realpath(game_dir / "Asset"), "mod")
    )
    if (mod_root / "mod-index.json").is_file() and not linked:
        for child in list(mod_root.iterdir()):
            if child.is_dir() and _ASSET_DIRS.match(child.name) and not child.is_symlink():
                removed += sum(1 for p in child.rglob("*") if p.is_file())
                shutil.rmtree(child)
        (mod_root / "mod-index.json").unlink()
        removed += 1
        if not any(mod_root.iterdir()):
            mod_root.rmdir()
    cfg = game_dir / "Asset" / "save" / "touqi_mod_cfg"
    if settings and cfg.is_file():
        cfg.unlink()
        removed += 1
    return removed


def mark_state(state_dir: Path, mode: str) -> None:
    """한패가 모드를 걷어 냈다고 적어요. 고른 옵션은 남겨서 다시 켤 때 그대로 보이게 해요."""
    fp = state_dir / "active-mods.json"
    state = _load(fp)
    if not state:
        return
    state["mode"] = mode
    write_atomic(fp, (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def launchers(mods_dir: Path, prefix: str) -> dict[str, bytes]:
    """`mods/*.bat` 을 바깥 폴더에서 눌러도 되게 바꾼 것. `prefix` 는 바깥에서 본 mods 폴더예요."""
    out = {}
    for fp in sorted(mods_dir.glob("*.bat")):
        text = fp.read_bytes().decode("utf-8")
        out[fp.name] = re.sub(r"%~dp0(?=[a-z])", lambda _m: "%~dp0" + prefix, text).encode("utf-8")
    return out
