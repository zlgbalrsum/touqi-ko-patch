"""한패와 모드팩(`mods/`)을 잇는 곳. 한패 설치기와 모드 매니저가 함께 써요.

파이썬 기본 기능만 써요. 모드를 한 번도 안 쓴 사람에게는 아무 일도 하지 않아요.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Callable, Iterator

from pack import check_pack_contiguity, parse_filemap, sha256_file

STEAM_APPID = 3686930
EXPECTED_MSYH_SHA256 = "d79c55e68b1131eea0cc1c47be4f572d964f28c682e143db2ad09c1e4cb07a3f"

# 모드팩이 게임 폴더에 만드는 것의 목록. 까는 쪽(mods/ingame)도 이 목록에 있는 폴더에만 써요.
# 폴더를 새로 만들려면 여기에 먼저 더해요. 뺄 때도 이름은 남겨 둬요(옛 판이 깐 것을 지워야 해요)
RETIRED_DIRS = ("ribbon", "blush", "ribbon_blush", "cute", "symbols")  # v1.2.4 까지 깔던 꾸미기. 이제는 지우기만 해요
ASSET_DIRS = (*RETIRED_DIRS, "audio", "fonts", "preview")
ASSET_PREFIXES = ("skin_", "eyes_", "shape_")  # 뒤에 판 · 꼴 이름표(영문 소문자)가 붙어요
# 없앤 스킨 · 꼴의 이름표(두칠 테마 스킨 하나만 남겼어요). 그림 폴더는 설치 기록과 맞는 것만 지워요
RETIRED_LOOKS = ("princess", "daylight", "pastel", "eyeease", "night", "jusa", "jijeon", "ikki", "cheonji",
                 "realga", "realna", "realda", "sample")
# 구운 그림으로 깔던 글꼴. 이제 글꼴 파일 하나(아래 FACE_SLOT)로 그려서 지우기만 해요
RETIRED_FONTS = ("notosans", "presentation", "notoserif", "hahmlet", "gowunbatang", "gowundodum", "jua", "gaegu", "gamjaflower", "shared")
_RETIRED_SAMPLE = re.compile(r"font-(?:%s)-[a-z-]+\.png" % "|".join(RETIRED_FONTS))
SETTING_FILES = ("touqi_mod_cfg", "touqi_mod_boot")  # Asset/save 안. 세이브는 건드리지 않아요


# 없앤 꾸미기가 게임 폴더에 남긴 파일의 이름. 여기에 맞는 것만 지우고, 다른 파일은 직접 넣은 것이니 남겨요
_RETIRED_STANDING = re.compile(r"([0-9]{4}|[0-9a-f]{12})\.png")  # 12자리는 v1.0.0 전에 쓰던 이름이에요
_RETIRED_FILES = {
    "ribbon": _RETIRED_STANDING,
    "blush": _RETIRED_STANDING,
    "ribbon_blush": _RETIRED_STANDING,
    "cute": re.compile(
        r"(cursor_heart|petal_sakura|pop_heart|sparkle_stars|sticker_(anger|music|question|sweatdrop|tear)"
        r"|mascot_(bunny|cat|fox)(_(happy|love|normal|shy|surprised|wink))?)\.png"
    ),
    "audio": re.compile(r"(chat_ping|horror_soft_chime|mascot_boop|ui_click|ui_hover)\.mp3"),
}
# `symbols/` 의 그림 25장은 파일 이름의 지문(sha1 앞 10자리)으로 알아봐요
_RETIRED_SYMBOLS = frozenset((
    "01f235468c 0b48288a2f 1dfacff4fa 21be73a301 256233f934 34bf04e40d 34d94ed39e 3930d0b86d 42cbf5d51b "
    "433cc2d607 5b86a5b6b2 5bb14d612e 5e904ea703 77bf0367a4 7c5523add9 a6d9172155 b06a1fc13d b320c45a6f "
    "bd30f6f969 bedde1a733 d0d79db77c da5dede058 da73c2e1f9 e23bae6e2e f85c29476f"
).split())
_TMP_NAME = re.compile(r"\.(.+)\.tmp\.[0-9]+\.[0-9]+")  # 복사하다 끊긴 우리 임시 파일


def _final_name(name: str) -> str:
    """복사하다 끊긴 임시 파일이면 원래 되려던 이름."""
    tmp = _TMP_NAME.fullmatch(name)
    return tmp[1] if tmp else name


def is_retired_file(folder: str, name: str) -> bool:
    """`Asset/mod/<folder>/<name>` 이 없앤 꾸미기가 깔았던 파일인지."""
    name = _final_name(name)
    if folder == "symbols":
        return hashlib.sha1(name.encode("utf-8", "surrogatepass")).hexdigest()[:10] in _RETIRED_SYMBOLS
    rule = _RETIRED_FILES.get(folder)
    return bool(rule and rule.fullmatch(name))


def is_retired_dir(name: str) -> bool:
    return name in RETIRED_DIRS or name.startswith(ASSET_PREFIXES) and name.split("_", 1)[1] in RETIRED_LOOKS


def is_asset_dir(name: str) -> bool:
    return name in ASSET_DIRS or any(re.fullmatch(p + "[a-z]+", name) for p in ASSET_PREFIXES)


_STEAM_VERIFY = "Steam의 「게임 파일 무결성 검사」"
_PROGRESS = "in-progress.json"
_BUSY = (
    "다른 창에서 설치 · 모드 적용 · 복구가 이미 진행 중이에요. 그 작업이 끝난 뒤 다시 실행해 주세요 "
    "(설치 창이나 모드 설정 창을 두 개 띄웠는지 확인해 주세요)."
)


# ---- 한 번에 하나만: 설치기 · 복구 · 모드 매니저가 같이 잡는 잠금


def _lock_byte(fh, *, on: bool) -> None:
    fh.seek(0)
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK if on else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh.fileno(), (fcntl.LOCK_EX | fcntl.LOCK_NB) if on else fcntl.LOCK_UN)


_OLD_LOCKS: list = []
_OLD_TARGETS: dict[Path, list] = {}


def release_old_locks(under: Path) -> None:
    """`under` 안에 있는 옛 모드 매니저의 잠금 파일을 놓아요. 그 폴더를 통째로 옮기기 직전에 불러요(열린 파일이 있으면 못 옮겨요)."""
    root = Path(under).resolve()
    for fh in [fh for fh in _OLD_LOCKS if Path(fh.name).resolve().is_relative_to(root)]:
        _OLD_LOCKS.remove(fh)
        with contextlib.suppress(OSError):
            _lock_byte(fh, on=False)
        fh.close()


def _hold_old_lock(folder: Path, owner: list) -> None:
    old = folder / ".write.lock"
    if any(not fh.closed and Path(fh.name) == old for fh in owner):
        return
    if _is_link(folder) or _is_link(old):
        raise RuntimeError("옛 잠금 위치가 바로 가기에 연결되어 있어요. 백업 폴더를 확인해 주세요.")
    fh = old.open("a+b")
    try:
        _lock_byte(fh, on=True)
    except OSError as exc:
        fh.close()
        raise RuntimeError(_BUSY) from exc
    _OLD_LOCKS.append(fh)
    owner.append(fh)


def refresh_old_locks(under: Path) -> None:
    """백업을 옮기거나 되돌린 뒤, 작업이 끝날 때까지 구판의 잠금도 다시 잡아요."""
    root = Path(under).resolve()
    for folder, owner in list(_OLD_TARGETS.items()):
        if not folder.is_relative_to(root):
            continue
        had_lock = any(Path(fh.name).parent == folder for fh in owner)
        if had_lock and folder.name == "mods" and folder.parent == root and root.is_dir() and not _is_link(root):
            folder.mkdir(exist_ok=True)
        if folder.is_dir():
            _hold_old_lock(folder, owner)


def _lock_across_temp_dirs(keys: set[str], paths: dict[str, Path], stack: contextlib.ExitStack) -> None:
    """설치기와 모드 창이 서로 다른 임시 폴더를 써도 같은 설치에 동시에 쓰지 않아요."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateMutexW
        create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL
        for key in sorted(keys):
            # 같은 이름의 핸들이 열려 있는 동안이 잠금 범위예요. 프로세스 종료 시 자동으로 풀려요.
            ctypes.set_last_error(0)
            handle = create(None, False, "Global\\touqi-ko-" + key)
            error = ctypes.get_last_error()
            if not handle:
                if error == 5:  # 다른 윈도우 계정이 먼저 잠가 접근할 수 없어요.
                    raise RuntimeError(_BUSY)
                raise ctypes.WinError(error)
            stack.callback(close, handle)
            if error == 183:  # ERROR_ALREADY_EXISTS
                raise RuntimeError(_BUSY)
    else:
        import fcntl

        for name in sorted(paths):
            if paths[name].is_dir():
                fd = os.open(name, os.O_RDONLY)
                stack.callback(os.close, fd)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError(_BUSY) from exc


@contextlib.contextmanager
def write_lock(*folders: Path, read_only: bool = False) -> Iterator[None]:
    """`folders`(게임 폴더 · 모드 상태 폴더)를 쓰는 작업이 동시에 하나만 돌게 해요. 이미 도는 중이면 RuntimeError.

    잠금 파일은 임시 폴더에 둬요. 백업 폴더에 두면 빈 껍데기 폴더가 생겨 옛 백업 이어받기가 막혀요.
    프로세스가 죽으면 운영체제가 잠금을 풀어 줘요(남은 파일은 무해해요).
    """
    unique = {os.path.normcase(os.path.realpath(f)): Path(f) for f in folders}
    keys = {hashlib.sha1(name.encode("utf-8", "surrogatepass")).hexdigest()[:20] for name in unique}
    held, old_held = [], []
    shared = contextlib.ExitStack()
    try:
        _lock_across_temp_dirs(keys, unique, shared)
        for key in sorted(keys):
            fh = (Path(tempfile.gettempdir()) / f"touqi-ko-{key}.lock").open("a+b")
            try:
                _lock_byte(fh, on=True)
            except OSError as exc:
                fh.close()
                raise RuntimeError(_BUSY) from exc
            held.append(fh)
        for path in unique.values():  # v1.2.1 까지의 모드 매니저도 같은 폴더에 쓰지 못하게 해요.
            if ((not read_only and path.name.casefold() in ("mods", "backups")) or (path / ".write.lock").is_file()):
                if _is_link(path) or _is_link(path / ".write.lock"):
                    raise RuntimeError("잠금 위치가 바로 가기로 연결되어 있어요. 백업 폴더를 확인해 주세요.")
                folder = path.resolve()
                _OLD_TARGETS[folder] = old_held
                if folder.is_dir():
                    _hold_old_lock(folder, old_held)
        yield
    finally:
        for folder, owner in list(_OLD_TARGETS.items()):
            if owner is old_held:
                _OLD_TARGETS.pop(folder, None)
        for fh in [fh for fh in old_held if fh in _OLD_LOCKS]:
            _OLD_LOCKS.remove(fh)
            with contextlib.suppress(OSError):
                _lock_byte(fh, on=False)
            fh.close()
        for fh in held:
            with contextlib.suppress(OSError):
                _lock_byte(fh, on=False)
            fh.close()
        shared.close()


# ---- 임시 폴더: 끝나면 지우고, 지난번에 끊겨서 남은 것도 치워요

_WORK_PREFIXES = ("touqi-ko-", "touqi-mods-stage-")
_ALIVE = ".alive"
_UNKNOWN_AGE_SEC = 24 * 3600


def sweep_work_dirs() -> int:
    """끊긴 설치 · 모드 적용이 임시 폴더에 남긴 큰 폴더(한 번에 약 350MB)를 지워요. 지운 개수를 돌려줘요.

    쓰는 중인 폴더는 안쪽 `.alive` 가 잠겨 있어요. 표시가 없는 것(v1.2.3 까지)은 하루가 지났을 때만 지워요.
    """
    removed = 0
    for prefix in _WORK_PREFIXES:
        for d in Path(tempfile.gettempdir()).glob(prefix + "*"):
            try:
                if (not re.fullmatch(re.escape(prefix) + "[a-z0-9_]{8}", d.name) or not d.is_dir()
                        or _is_link(d) or _is_link(d / _ALIVE)):
                    continue
                if (d / _ALIVE).is_file():
                    with (d / _ALIVE).open("a+b") as fh:
                        _lock_byte(fh, on=True)
                        _lock_byte(fh, on=False)
                elif time.time() - d.stat().st_mtime < _UNKNOWN_AGE_SEC:
                    continue
            except OSError:  # 다른 창이 쓰는 중이에요
                continue
            shutil.rmtree(d, ignore_errors=True)
            removed += not d.exists()
    return removed


@contextlib.contextmanager
def work_dir(prefix: str) -> Iterator[Path]:
    """큰 파일을 만들 임시 폴더. 프로세스가 죽어 못 지우면 다음 실행이 치워요."""
    if sweep_work_dirs():
        print("  지난번에 끊긴 작업이 남긴 임시 폴더를 치웠어요.")
    with tempfile.TemporaryDirectory(prefix=prefix, ignore_cleanup_errors=True) as tmp:
        with (Path(tmp) / _ALIVE).open("a+b") as fh:
            _lock_byte(fh, on=True)
            try:
                out = Path(tmp) / "work"
                out.mkdir()
                yield out
            finally:
                _lock_byte(fh, on=False)


def sweep_downloads(updates: Path) -> None:
    """끊긴 내려받기 · 압축 풀기가 `updates` 에 남긴 것을 치워요. 이 폴더의 잠금을 잡은 뒤에만 불러요."""
    if _is_link(updates):
        return
    if not _is_link(updates / "_tmp"):
        for fp in (updates / "_tmp").glob(".*.zip.tmp.*"):
            with contextlib.suppress(OSError):
                unlink_owned(fp)
    for d in updates.glob(".tmp-v*"):
        if re.fullmatch(r"\.tmp-v.+-\d+-\d+", d.name) and d.is_dir() and not _is_link(d):
            shutil.rmtree(d, ignore_errors=True)


# ---- 도중에 끊긴 작업 알아보기


def _progress_files(backup_root: Path) -> Iterator[Path]:
    """통합 설치기와 옛 모드팩에서 이어받은 두 위치를 함께 봐요."""
    for folder in (Path(backup_root), Path(backup_root) / "mods"):
        fp = folder / _PROGRESS
        if not _is_link(folder) and not _is_link(fp) and fp.is_file():
            yield fp


def swap_dirs(game_dir: Path) -> Iterator[Path]:
    """설치기와 모드 복구가 함께 보는 실제 폴더예요. 바깥으로 이어지는 경로는 제외해요."""
    base = Path(game_dir) / "Asset"
    if _is_link(base):
        return
    for sub in ("data", "script", "font", "shader"):
        folder = base / sub
        if not folder.is_dir() or _is_link(folder):
            continue
        if sub != "shader":
            yield folder
            continue
        for here, children, _ in os.walk(folder):
            children[:] = [name for name in children if not _is_link(Path(here) / name)]
            yield Path(here)


def is_game_target(rel: str | Path) -> bool:
    """게임 폴더 기준으로 복구 도구가 바꾸는 파일인지 봐요. 저장 자료는 포함하지 않아요."""
    name = str(rel).replace("\\", "/")
    if any(not part or part.endswith((".", " ")) or ":" in part for part in name.split("/")):
        return False
    return bool(re.fullmatch(r"Asset/data/(filemap|data0[0-5])\.bin", name)
                or name in ("Asset/font/msyh.ttc", FACE_SLOT, "Asset/script/engine.cg")
                or name.startswith("Asset/shader/") and name.endswith(".cmgl"))


# ---- 글꼴 모음(mods/assets/screen-fonts/faces)이 들어가는 자리

FACE_SLOT = "Asset/font/msyi.ttf"  # 게임이 켤 때 읽는 이(彝) 문자 글꼴. 두칠의 글에는 안 나와요
FACE_KEEP = "msyi.original.ttf"  # 되돌릴 원본. Asset/mod 바로 아래에 둬요
_FACE_MARK = "Touqi Mod Faces".encode("utf-16-be")  # tools/build_faces.py 가 적는 글꼴 이름


def is_faces(path: Path) -> bool:
    """우리가 만든 글꼴 모음인지(옛 판 것도). 아니면 게임의 파일이에요."""
    return path.is_file() and _FACE_MARK in path.read_bytes()


def _faces_paths_safe(slot: Path, keep: Path) -> bool:
    """상위 폴더부터 확인해요. 바로 가기 너머의 글꼴이나 보관본에는 손대지 않아요."""
    return not any(_is_link(p) for p in (slot.parent.parent, slot.parent, slot, keep.parent, keep))


def _face_record(game_dir: Path) -> dict:
    root = _our_mod_root(game_dir)
    return _load(root / "mod-index.json") if root is not None else {}


def _face_matches(record: dict, digest: str, ours: bool) -> bool:
    """새 보관본을 쓰다가 멈춘 때만 직전 지문도 인정해요."""
    if "face_originals" not in record:  # 지문을 적기 전 판
        return ours or bool(record.get("faces"))
    hashes = record["face_originals"]
    return isinstance(hashes, list) and digest in hashes[:1 if ours else 2]


def face_backup_plan(game_dir: Path) -> tuple[str, str] | None:
    """설치 목록을 쓰기 전에 (보관할 원본, 이미 있는 보관본)의 지문을 고정해요."""
    slot, keep = Path(game_dir) / FACE_SLOT, Path(game_dir) / "Asset" / "mod" / FACE_KEEP
    if not _faces_paths_safe(slot, keep) or not slot.is_file() or not slot.stat().st_size:
        return None
    ours = is_faces(slot)
    previous = ""
    if keep.exists():
        if not keep.is_file() or not keep.stat().st_size:
            return None
        previous = sha256_file(keep)
        if not _face_matches(_face_record(game_dir), previous, ours):
            return None
    return (previous if ours else sha256_file(slot), previous)


def faces_fit(game_dir: Path) -> bool:
    return face_backup_plan(game_dir) is not None


def place_faces(game_dir: Path, source: Path, before: Callable[[Path], None] | None = None, *,
                expected: tuple[str, str] | None = None) -> bool:
    """글꼴 모음을 게임에 넣어요. 자리에 있던 게임 파일은 먼저 챙겨요. 바꿨으면 True."""
    slot, keep = Path(game_dir) / FACE_SLOT, Path(game_dir) / "Asset" / "mod" / FACE_KEEP
    plan = face_backup_plan(game_dir)
    if plan is None or (expected is not None and plan != expected):
        raise OSError("게임 글꼴이나 보관할 곳을 확인하지 못해 파일을 그대로 뒀어요.")
    original = slot.read_bytes()
    if _FACE_MARK not in original:  # 처음이거나, Steam 이 원본(새 판일 수도 있어요)으로 되돌려 놓은 뒤예요
        if not keep.is_file() or keep.read_bytes() != original:
            if before is not None:
                before(keep)
            if face_backup_plan(game_dir) != plan:
                raise OSError("설치 중 원본 글꼴이나 보관본이 바뀌어 그대로 뒀어요.")
            write_atomic(keep, original)
    raw = source.read_bytes()
    if original == raw:
        return False
    if before is not None:
        before(slot)
    if (not _faces_paths_safe(slot, keep) or slot.read_bytes() != original
            or (sha256_file(keep) if keep.is_file() else "") != plan[0]):
        raise OSError("설치 중 원본 글꼴이나 보관본이 바뀌어 그대로 뒀어요.")
    write_atomic(slot, raw)
    return True


def restore_faces(game_dir: Path) -> bool:
    """글꼴 모음을 빼고 게임의 원본을 돌려놓아요. 원본인 것을 확인한 뒤에만 챙겨 둔 것을 지워요."""
    slot, keep = Path(game_dir) / FACE_SLOT, Path(game_dir) / "Asset" / "mod" / FACE_KEEP
    if not _faces_paths_safe(slot, keep):
        return False
    ours = is_faces(slot)
    record = _face_record(game_dir)
    if keep.is_file() and not _face_matches(record, sha256_file(keep), ours):
        print(f"[안내] 직접 넣거나 바꾼 글꼴을 보존했어요: Asset/mod/{FACE_KEEP}", file=sys.stderr)
        return False
    # 모음을 넣은 뒤 파일 한 개만 사라진 때에도 설치 목록과 보관본이 있으면 복구해요.
    missing = not slot.exists() and slot.parent.is_dir()
    if ours or (missing and (record.get("faces") or record.get("face_originals"))):
        if not keep.is_file() or not keep.stat().st_size or is_faces(keep):
            print(f"[안내] 글꼴 {FACE_SLOT} 의 원본을 못 찾아서 그대로 뒀어요. {_STEAM_VERIFY}를 하면 돌아와요.", file=sys.stderr)
            return False
        raw = keep.read_bytes()
        write_atomic(slot, raw)
        if slot.read_bytes() != raw:
            raise OSError(f"{FACE_SLOT} 을 원본으로 되돌리지 못했어요")
        unlink_owned(keep)
        return True
    # Steam이 새 원본을 설치했으면 그 파일은 그대로 두고, 지문이 확인된 옛 보관본만 정리해요.
    if slot.is_file() and slot.stat().st_size and keep.is_file() and (record.get("face_originals") or slot.read_bytes() == keep.read_bytes()):
        unlink_owned(keep)
    return False


def filemap_signature(game_dir: Path) -> str | None:
    """긴 작업을 준비하는 동안 위치표가 바뀌었는지 비교해요."""
    fp = Path(game_dir) / "Asset" / "data" / "filemap.bin"
    if any(_is_link(path) for path in (fp.parent.parent, fp.parent, fp)):
        raise ValueError("게임 위치표가 바로 가기로 연결되어 있어요.")
    return sha256_file(fp) if fp.is_file() else None


def begin(backup_root: Path, what: str, *, keep_previous: bool = False) -> bool:
    """게임 파일을 바꾸기 직전에 「진행 중」이라고 적어요. 지난번 표시가 이미 남아 있었으면 True."""
    fp = Path(backup_root) / _PROGRESS
    had = any(_progress_files(backup_root))
    if had and keep_previous:
        return True
    fp.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(fp, (json.dumps({"what": what, "pid": os.getpid()}, ensure_ascii=False) + "\n").encode("utf-8"))
    return had


def finish(backup_root: Path, *, current_only: bool = False) -> None:
    for fp in reversed(list(_progress_files(backup_root))):
        if not current_only or fp.parent == Path(backup_root):
            unlink_owned(fp)


def pending_restore(backup_root: Path) -> bool:
    """직접 원복을 다시 마칠 때 설치나 모드 적용의 표시는 남겨요."""
    fp = Path(backup_root) / _PROGRESS
    return not _is_link(fp) and _load(fp).get("what") == "restore"


def unfinished(backup_root: Path, game_dir: Path) -> bool:
    """지난 설치 · 모드 적용 · 복구가 끝까지 못 갔는지 봐요. 그렇다면 「이미 최신」으로 넘기면 안 돼요."""
    data = Path(game_dir) / "Asset" / "data"
    if any(_progress_files(backup_root)):
        return True
    mod_root = _our_mod_root(game_dir)
    if mod_root is not None and _load(mod_root / "mod-index.json").get("pending_files"):
        return True
    if any(_load(fp).get("done") is not True and _load(fp.with_suffix(".done")).get("done") is not True
           for folder in swap_dirs(game_dir)
           for fp in folder.glob(".touqi-swap.*.json") if not _is_link(fp)):
        return True
    # 흔적이 없어도(옛 판에서 끊김) 위치표와 팩의 짝이 어긋나 있으면 깨진 상태예요
    filemap = data / "filemap.bin"
    entries = pack_entries(filemap)
    if not entries:
        return filemap.is_file() or any(data.glob("data[0-9][0-9].bin"))
    return any(
        fp.is_file() and not pack_fits(entries, fp) for fp in (data / f"data{i:02d}.bin" for i in range(6))
    )


def interrupted(backup_root: Path, game_dir: Path) -> str:
    """끊긴 작업의 이름(install · apply · restore-ko · restore). 안 끊겼으면 빈 글, 흔적만 있고 이름을 모르면 "unknown"."""
    if not unfinished(backup_root, game_dir):
        return ""
    what = next((_load(fp).get("what") for fp in _progress_files(backup_root)), None)
    return what if what in ("install", "apply", "restore-ko", "restore") else "unknown"


# ---- 원작으로 되돌린 기록


def mark_restored(backup_root: Path, missing: list[str] | None = None) -> None:
    """원작으로 되돌렸다고 적어요. 고른 이름 표기 · 설정 화면을 뺀 선택은 남겨서 다시 깔 때 그대로 써요."""
    fp = Path(backup_root) / "installed-version.json"
    kept = {k: v for k, v in _load(fp).items() if k in ("name_mode", "mod_menu")}
    record = {"version": "0.0.0", "restored": not missing, "restored_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **kept}
    if missing:
        record |= {"partial_restore": True, "missing_backups": missing}
    write_atomic(fp, (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def is_restored(backup_root: Path) -> bool:
    data = _load(Path(backup_root) / "installed-version.json")
    return data.get("restored") is True or data.get("partial_restore") is True


# ---- 게임이 업데이트됐을 때의 소식(`latest.json` 의 `game_update`)

NEWS_STATUS = {
    "preparing": "새 게임에 맞는 한국어 패치를 준비하고 있어요.",
    "ready": "새 게임에 맞는 한국어 패치가 나왔어요.",
    "paused": "새 게임에 맞는 한국어 패치는 아직 시작하지 못했어요.",
}
_NEWS = "game-update-news.json"


def clean_news(raw: object) -> dict | None:
    """`{"buildid", "status", "note_ko", "updated_at_utc"}` 만 골라요. 모르는 값이 섞였으면 통째로 버려요."""
    if not isinstance(raw, dict) or raw.get("status") not in NEWS_STATUS:
        return None
    build, note, when = raw.get("buildid"), raw.get("note_ko") or "", raw.get("updated_at_utc") or ""
    if not isinstance(build, str) or not re.fullmatch(r"\d{1,20}", build) or not isinstance(note, str) or not isinstance(when, str):
        return None
    note = re.sub(r"[\x00-\x1f\x7f]+", " ", note).strip()[:200]
    return {"buildid": build, "status": raw["status"], "note_ko": note, "updated_at_utc": when if re.fullmatch(r"[0-9TZ:\-]{10,20}", when) else ""}


_seen_now: dict = {}  # 이번에 켠 동안 본 소식. 처음 까는 분은 적어 둘 백업 폴더가 아직 없어요


def save_news(backup_root: Path, news: dict | None) -> None:
    """마지막으로 본 소식을 적어 둬요(모드 창이 읽어요). 못 적어도 설치는 계속해요."""
    _seen_now.update(checked=time.time(), news=news)
    if not (Path(backup_root) / "manifest.json").is_file():
        return  # 아직 아무것도 안 깐 폴더에 빈 백업 폴더를 만들지 않아요
    with contextlib.suppress(OSError):
        write_atomic(Path(backup_root) / _NEWS, (json.dumps({"checked": time.time(), "news": news}, ensure_ascii=False) + "\n").encode("utf-8"))


def read_news(backup_root: Path) -> dict | None:
    """`{"checked": 확인한 때, "news": 소식 또는 None}`. 하루가 지났거나 확인한 적이 없으면 None."""
    data = _load(Path(backup_root) / _NEWS) or _seen_now
    checked = data.get("checked")
    if not isinstance(checked, (int, float)) or not 0 <= time.time() - checked < 24 * 3600:
        return None
    return {"checked": checked, "news": clean_news(data.get("news"))}


def news_line(game_build: str | None, seen: dict | None) -> str:
    """지금 상태를 한 줄로."""
    if seen is None:
        return "인터넷에서 소식을 확인하지 못했어요."
    news = seen["news"]
    if not news or news["buildid"] != str(game_build or ""):
        return "이번 게임 업데이트에 맞는 패치는 아직 소식이 없어요."
    return NEWS_STATUS[news["status"]] + (f" {news['note_ko']}" if news["note_ko"] else "")


GAME_UPDATE_STEPS = (
    "Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → 「게임 파일 무결성 검사」를 눌러요. 글자가 섞여 보이던 것이 원작으로 깨끗해져요.",
    "새 패치가 나올 때까지는 Steam 에서 원작(중국어)으로 해요. 세이브는 그대로 이어져요.",
    "며칠 뒤 install.bat 을 다시 눌러요. 새 패치가 나와 있으면 알아서 받아 깔아요.",
)


def game_update_help(game_build: str | None, patch_build: str | None, seen: dict | None) -> str:
    return (
        f"게임이 새 판(빌드 {game_build})으로 업데이트됐는데, 이 한국어 패치는 빌드 {patch_build} 까지 맞아요. 게임 파일은 건드리지 않았어요.\n"
        f"  지금 상태: {news_line(game_build, seen)}\n"
        + "\n".join(f"  할 일 {i}. {step}" for i, step in enumerate(GAME_UPDATE_STEPS, 1))
    )


def pack_entries(filemap: Path) -> list | None:
    try:
        return parse_filemap(Path(filemap).read_bytes())
    except (OSError, ValueError):
        return None


def pack_fits(entries: list, fp: Path, name: str | None = None) -> bool:
    """팩 `fp` 의 크기가 위치표 `entries` 와 빈틈없이 맞는지 봐요."""
    try:
        check_pack_contiguity(entries, int((name or fp.name)[4:6]), fp.stat().st_size)
    except (OSError, ValueError):
        return False
    return True


# ---- 모드 셰이더 가려내기


def is_mod_shader(rel: str, fp: Path) -> bool | None:
    """모드 셰이더면 True, 판별에 필요한 파일이 없으면 None이에요."""
    prefix = "Asset/shader/"
    if not rel.startswith(prefix) or rel == prefix + "bitmap.cmgl":
        return False
    mods = str(Path(__file__).resolve().parent.parent / "mods")
    if mods not in sys.path:
        sys.path.append(mods)
    try:
        from skins import patch_shaders as ps  # type: ignore

        data, name = fp.read_bytes(), rel[len(prefix):]
        if name == "normal.cmgl":
            return ps.old_normal_theme(data) is not None
        if name in ps.EFFECT_SHADERS:
            return any(ps.build_effect_shader(name, b"", v) == data for v in ps.HORROR_CALM_LEVELS if v != "off")
    except (ImportError, OSError, ValueError):
        return None
    return False


def _load(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def main_targets(backup_root: Path) -> set[str]:
    """한패 원본 목록에 이미 있는 경로예요. 모드 사본이나 별도 글꼴로 다시 덮지 않아요."""
    fp = backup_root / "manifest.json"
    entries = _load(fp).get("files") if not _is_link(fp) else None
    if not isinstance(entries, list):
        return set()
    return {str(entry.get("game_rel_path") or "").replace("\\", "/").casefold()
            for entry in entries if isinstance(entry, dict)}


def _entries(state_dir: Path) -> list[tuple[str, Path, dict]] | None:
    """모드 백업 목록 `[(게임 안 경로, 백업 파일, 항목)]`. 목록이 없거나 하나라도 안 맞으면 None."""
    if _is_link(state_dir) or _is_link(state_dir / "manifest.json"):
        return None
    files = _load(state_dir / "manifest.json").get("files")
    if not isinstance(files, list) or not files:
        return None
    from restore import resolve_safe_rel

    out = []
    seen: set[str] = set()
    for e in files:
        try:
            rel = e["game_rel_path"]
            if not isinstance(rel, str):
                return None
            rel = rel.replace("\\", "/")
            fp = resolve_safe_rel(state_dir, e["backup_rel_path"], "모드 원본")
            if not fp.is_file() or not is_game_target(rel) or rel.casefold() in seen:
                return None
            if type(e["size"]) is not int or fp.stat().st_size != e["size"] or sha256_file(fp) != e["sha256"]:
                return None
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return None
        seen.add(rel.casefold())
        out.append((rel, fp, e))
    return out


class _NoOriginals(ValueError):
    """이어받을 목록에 확인 가능한 원본이 한 개도 남지 않았어요."""


def steam_build_required(game_dir: Path) -> bool:
    """Steam 설치 경로를 다른 곳으로 연결해 둔 때도 원래 경로와 실제 위치를 함께 봐요."""
    try:
        locations = (Path(os.path.abspath(game_dir)), Path(game_dir).resolve())
    except (RuntimeError, OSError):
        return True
    return any(p.parent.name.casefold() == "common" and p.parent.parent.name.casefold() == "steamapps"
               for p in locations)


def current_steam_build(game_dir: Path, appid: int) -> str | None:
    """현재 게임의 설치 기록이 없거나 서로 다르면 판 번호를 추정하지 않아요."""
    if type(appid) is not int or appid <= 0:
        return None
    try:
        given, resolved = Path(os.path.abspath(game_dir)), Path(game_dir).resolve()
        locations = [p for p in (given, resolved) if p.parent.name.casefold() == "common"
                     and p.parent.parent.name.casefold() == "steamapps"] or [resolved]
        versions = set()
        for folder in {p.parent.parent for p in locations}:
            acf = folder / f"appmanifest_{appid}.acf"
            if _is_link(acf) or not acf.is_file():
                return None
            raw = acf.read_text(encoding="utf-8-sig")
            ids = re.findall(r'"appid"\s+"([^"]*)"', raw, re.I)
            builds = re.findall(r'"buildid"\s+"([^"]*)"', raw, re.I)
            if ids and ids != [str(appid)]:
                return None
            if len(builds) != 1 or not re.fullmatch(r"[1-9][0-9]*", builds[0]):
                return None
            versions.add(builds[0])
        return versions.pop() if len(versions) == 1 else None
    except (OSError, UnicodeError, RuntimeError):
        return None


def missing_steam_build_message(game_dir: Path, build: str | None) -> str | None:
    if not build and steam_build_required(game_dir):
        return ("Steam에서 지금 설치된 게임 판을 확인하지 못해 기존 파일을 그대로 뒀어요. "
                "게임 업데이트를 마친 뒤 Steam에서 게임 파일 무결성을 확인하고 다시 시도해 주세요.")
    return None


def recorded_build(info: dict) -> str:
    """옛 목록과 현재 목록에서 함께 쓰는 판 번호예요."""
    return str(info.get("buildid") or "").strip() or str(info.get("steam_buildid") or "").strip()


# 이 판에서만 확인한 원본 전체 묶음이에요. 판이 적힌 두 백업과 옛 세 백업의 35개 파일이 모두 같았어요.
# 이름·시각·PC 경로는 빼고 앱과 게임 판, 게임 안 상대 경로·바이트 수·내용 확인값을 함께 대조해요.
_LEGACY_MOD_BASES = {"26153083": "b93d3ee2b59d5da6fe9ae62c0ef55cdfe84607e91bf33af5f7a9cda81deb6a09"}


def recorded_mod_build(info: dict) -> str:
    """판이 비어 있는 옛 모드 목록만, 파일 전체가 확인된 묶음과 일치할 때 판을 알아봐요."""
    explicit = recorded_build(info)
    if explicit:
        return explicit
    if str(info.get("steam_appid", STEAM_APPID)) != str(STEAM_APPID):
        return ""
    files = info.get("files")
    if not isinstance(files, list) or not files:
        return ""
    rows = []
    for entry in files:
        if (not isinstance(entry, dict) or not isinstance(entry.get("game_rel_path"), str)
                or type(entry.get("size")) is not int or not isinstance(entry.get("sha256"), str)):
            return ""
        rows.append((entry["game_rel_path"].replace("\\", "/"), entry["size"], entry["sha256"]))
    rows.sort()
    for build, expected in _LEGACY_MOD_BASES.items():
        raw = json.dumps([STEAM_APPID, build, rows], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if hashlib.sha256(raw).hexdigest() == expected:
            return build
    return ""


def adopt_old_state(state_dir: Path, game_dir: Path | None = None, log=print) -> bool:
    """따로 받아 쓰던 모드팩(v1.0.x)의 원본 백업과 적용 기록을 이어받아요. 옛 폴더는 읽기만 해요.

    백업의 팩이 지금 한패의 원본 위치표와 맞을 때만 이어받아요. 게임이 업데이트된 뒤라면 옛 게임의 파일이라서,
    이어받으면 새 게임을 덮어 깨뜨려요.

    `state_dir` 는 `<한패 폴더>/backup/mods` 예요. 옛 모드팩은 한패 폴더 옆에 두게 되어 있었어요.
    이름을 바꿨거나 한패 폴더 안에 둔 경우까지 찾아요.
    """
    if (state_dir / "manifest.json").exists() or not (state_dir.parent / "manifest.json").is_file():
        return False
    root = state_dir.resolve().parent.parent
    entries = pack_entries(state_dir.parent / "original" / "filemap.bin")
    build = recorded_build(_load(state_dir.parent / "manifest.json"))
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
            if (old in seen or _is_link(old.parent) or _is_link(old) or _is_link(old.parent / "mod_manager.py")
                    or not (old / "manifest.json").is_file() or not (old.parent / "mod_manager.py").is_file()):
                continue
            seen.add(old)
            # 원래 폴더에는 파일을 새로 만들지 않고, 검증부터 사본 확정까지 잠금을 유지해요.
            with write_lock(old, read_only=True):
                files = _entries(old)
                if files is None:
                    log(f"[안내] 예전 모드팩의 백업이 온전하지 않아 이어받지 않았어요: {old}")
                    continue
                original = _load(old / "manifest.json")
                if original.get("files") != [entry for _, _, entry in files]:
                    log(f"[안내] 확인 중 원본 목록이 바뀌어 구판 폴더를 보존했어요: {old}")
                    continue
                old_build = recorded_mod_build(original)
                if build and not old_build:
                    log(f"[안내] 예전 모드팩의 게임 판을 확인할 수 없어 구판 폴더를 보존하고 이어받지 않았어요: {old}")
                    continue
                if (old_build and build and old_build != build) or (
                    entries is not None
                    and any(rel.startswith("Asset/data/data") and not pack_fits(entries, fp, Path(rel).name) for rel, fp, _ in files)
                ):
                    log(f"[안내] 예전 모드팩의 백업은 업데이트되기 전 게임의 것이라 이어받지 않았어요: {old}")
                    continue
                try:
                    same_build = bool(build) and old_build == build

                    def verify_copy(tmp: Path) -> None:
                        # 잠금 파일이 없는 구판이 복사 도중 원본을 바꿔도 불완전한 사본은 확정하지 않아요.
                        if (_is_link(old / "manifest.json") or not _entries(tmp)
                                or _load(tmp / "manifest.json") != original or _load(old / "manifest.json") != original):
                            raise _NoOriginals()
                        _drop_stale_shaders(tmp, game_dir, same_build=same_build)

                    copy_tree_atomically(old, state_dir, verify_copy)
                except _NoOriginals:
                    log(f"[안내] 복사한 원본을 확인할 수 없어 구판 폴더를 보존하고 이어받지 않았어요: {old}")
                    continue
            log(f"[안내] 예전 모드팩의 원본 백업과 설정을 이어받았어요: {old}")
            return True
    return False


def _drop_stale_shaders(state_dir: Path, game_dir: Path | None, *, same_build: bool = True) -> None:
    """이어받은 셰이더 백업 가운데 지금 게임의 깨끗한 셰이더와 다른 것을 목록에서 빼요.

    게임이 업데이트됐거나, 백업에 모드 셰이더가 「원본」으로 잘못 들어 있는 경우예요. 뺀 것은 다음 모드 적용 때 새로 백업해요.
    """
    if game_dir is None:
        return
    manifest = _load(state_dir / "manifest.json")
    drop = []
    for rel, fp, e in _entries(state_dir) or []:
        cur = Path(game_dir) / rel
        if not rel.startswith("Asset/shader/") or rel == "Asset/shader/bitmap.cmgl":
            continue
        if cur.is_file() and sha256_file(cur) == e["sha256"]:
            continue
        if not same_build or (cur.is_file() and is_mod_shader(rel, cur) is False and is_mod_shader(rel, fp) is True):
            drop.append(rel)
            for old in (fp, state_dir / "original" / "shader" / rel[len("Asset/shader/"):]):
                unlink_owned(old)
    if drop:
        manifest["files"] = [e for e in manifest["files"] if str(e["game_rel_path"]).replace("\\", "/") not in drop]
        if not manifest["files"]:
            raise _NoOriginals()
        # 함께 복사한 나머지 셰이더의 목록을 지켜요. 원래 폴더의 기록은 그대로예요.
        aux = state_dir / "original/shader/manifest.json"
        detail = _load(aux)
        rows = detail.get("files")
        if isinstance(rows, dict):
            for rel in drop:
                rows.pop(rel.removeprefix("Asset/shader/"), None)
            if rows:
                write_atomic(aux, (json.dumps(detail, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            else:
                unlink_owned(aux)
        write_atomic(state_dir / "manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _is_link(path: Path) -> bool:
    """끊어진 링크와 윈도우 정션도 따라가지 않고 확인해요."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def make_writable(path: Path) -> None:
    """이 도구가 바꿀 일반 파일만 쓰기 가능하게 해요."""
    if _is_link(path):
        raise OSError(f"바로 가기는 바꾸지 않아요: {path}")
    if path.is_file():
        mode = path.stat().st_mode
        if not mode & stat.S_IWRITE:
            path.chmod(stat.S_IMODE(mode) | stat.S_IWRITE)


def unlink_owned(path: Path) -> None:
    make_writable(path)
    path.unlink(missing_ok=True)


def replace_owned(src: Path, dst: Path) -> None:
    """잠시 잡힌 파일은 조금 기다렸다가 다시 바꿔요."""
    if _is_link(src):
        raise OSError(f"바로 가기는 옮기지 않아요: {src}")
    make_writable(dst)
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1)


def copy_tree_atomically(src: Path, dst: Path, fix: Callable[[Path], None] | None = None) -> None:
    """폴더를 옆 이름으로 다 복사한 뒤 이름만 바꿔요. 도중에 끊겨도 반쪽짜리가 남지 않아요.

    `dst` 에 백업 목록(manifest.json)이 없는 껍데기 폴더가 남아 있으면, 지우지 않고 옆 이름으로 치워요.
    """
    if (_is_link(src) or _is_link(dst) or dst.resolve().is_relative_to(src.resolve())
            or src.resolve().is_relative_to(dst.resolve())):
        raise ValueError("백업 원본과 대상은 링크가 아닌 별개의 폴더여야 해요.")
    if (dst / "manifest.json").exists():
        raise RuntimeError(f"이미 백업이 있는 폴더라 덮지 않았어요: {dst}")

    ignore = shutil.ignore_patterns(".write.lock", "*.tmp.*")

    def check(folder: str, names: list[str]) -> set[str]:
        skipped = ignore(folder, names)
        if any(_is_link(Path(folder) / name) for name in names if name not in skipped):
            raise ValueError("백업 안에 바로 가기가 있어요. 원본 폴더를 확인해 주세요.")
        return skipped

    def copy(src_file: str, dst_file: str) -> str:
        written = shutil.copy2(src_file, dst_file)
        make_writable(Path(written))
        return written

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=dst.parent, prefix=f".{dst.name}.tmp.{os.getpid()}."))
    previous: Path | None = None
    try:
        # 「진행 중」 표시도 같이 가져와요. 빼면 끊긴 게임을 멀쩡한 것으로 보게 돼요
        shutil.copytree(src, tmp, ignore=check, copy_function=copy, dirs_exist_ok=True)
        if fix is not None:
            fix(tmp)
        if dst.is_dir():
            if (dst / "manifest.json").exists():
                raise RuntimeError(f"복사하는 동안 백업이 생겨 덮지 않았어요: {dst}")
            release_old_locks(dst)
            previous = dst.with_name(f"{dst.name}.old-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}")
            replace_owned(dst, previous)
        try:
            replace_owned(tmp, dst)
        except BaseException:
            if previous is not None:
                try:
                    replace_owned(previous, dst)
                except OSError as exc:
                    raise OSError(f"이전 백업을 제자리에 놓지 못했어요. 보관 위치는 {previous}예요.") from exc
            raise
        if previous is not None:
            with contextlib.suppress(OSError):
                previous.rmdir()  # 빈 껍데기만 거둬요. 내용이 있으면 옆에 보존해요.
    finally:
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        failure = sys.exc_info()[1]
        try:
            refresh_old_locks(dst)
        except (OSError, RuntimeError) as exc:
            if failure is None:
                raise
            if hasattr(failure, "add_note"):
                failure.add_note(f"구판 잠금도 다시 잡지 못했어요. {exc}")


def clear_interrupted(game_dir: Path) -> None:
    """모드 적용이 도중에 끊긴 흔적을 치워요. 한패가 전부 새로 깐 뒤에만 불러요.

    남겨 두면 다음 모드 실행이 「끊긴 교체」로 보고 옛 파일을 되돌려요.
    """
    for folder in swap_dirs(game_dir):
        for fp in folder.glob(".*"):
            if not fp.is_file() or _is_link(fp):
                continue
            item = re.fullmatch(r"\.(.+)\.(new|prev)\.\d+\.\d+", fp.name)
            if (re.fullmatch(r"\.touqi-swap\.\d+\.\d+\.json", fp.name)
                    or (item and is_game_target((folder / item[1]).relative_to(game_dir)))):
                unlink_owned(fp)
                if fp.name.startswith(".touqi-swap.") and fp.suffix == ".json":
                    unlink_owned(fp.with_suffix(".done"))


def write_atomic(path: Path, raw: bytes) -> None:
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}")
    stream = tmp.open("xb")  # 이미 있는 파일이면 그 파일을 치우지 않고 여기서 멈춰요.
    try:
        with stream as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        replace_owned(tmp, path)
    finally:
        unlink_owned(tmp)


def is_modded(state_dir: Path) -> bool:
    return _load(state_dir / "active-mods.json").get("mode") == "modded"


def was_ingame(state_dir: Path) -> bool:
    """마지막 모드 적용이 게임 안에서 바꾸는 방식이었는지. 팩에 굽는 방식이면 다시 구워야 해서 이어 얹을 수 없어요."""
    return _load(state_dir / "active-mods.json").get("ingame_menu") is True


def leftovers(state_dir: Path, game_dir: Path) -> dict[str, Path]:
    """모드가 바꿔 둔 파일 중 한패가 안 다루는 것(`data00~01.bin` · 셰이더) → 원본 백업.

    지금 게임과 짝이 안 맞는 백업(업데이트되기 전 게임의 것 · 모드 셰이더가 든 것)은 내놓지 않아요.
    """
    entries = _entries(state_dir)
    if entries is None:
        state = _load(state_dir / "active-mods.json")
        carried = (state.get("mode") == "ko_vanilla" and state.get("ingame_menu") is True
                   and "last_options" not in state and "removed_mod_assets" not in state)
        # 한패를 처음 깔 때도 설정 화면은 생겨요. 그것만으로 모드 백업을 요구하지 않아요.
        broken = ((state_dir / "manifest.json").exists()
                  and (unfinished(state_dir.parent, game_dir) or _our_mod_root(game_dir) is not None))
        if not (state.get("mode") == "modded" or carried or broken):
            return {}
        raise RuntimeError(
            f"모드의 원본 백업이 없거나 손상돼서 아무것도 바꾸지 않고 멈췄어요: {state_dir}\n"
            f"  {_STEAM_VERIFY}로 원본을 되돌린 뒤, 이 폴더를 다른 곳으로 옮기고 다시 실행해 주세요."
        )
    build = recorded_build(_load(state_dir.parent / "manifest.json"))
    mod_build = recorded_mod_build(_load(state_dir / "manifest.json"))
    same_build = bool(build) and mod_build == build
    index = pack_entries(state_dir.parent / "original" / "filemap.bin")
    listed = main_targets(state_dir.parent)
    out: dict[str, Path] = {}
    for rel, fp, e in entries:
        if rel.casefold() in listed or rel.casefold() == "asset/shader/bitmap.cmgl":
            continue  # 한패가 직접 다뤄요
        if not (rel in ("Asset/data/data00.bin", "Asset/data/data01.bin")
                or rel.startswith("Asset/shader/") and rel.endswith(".cmgl")):
            continue
        from restore import resolve_safe_rel

        cur = resolve_safe_rel(game_dir, rel, "모드 복구 대상")
        if cur.is_file() and cur.stat().st_size == e["size"] and sha256_file(cur) == e["sha256"]:
            continue
        if build and mod_build and not same_build:
            continue
        if rel.startswith("Asset/data/data"):
            if not index and not same_build:
                raise RuntimeError(f"{rel}의 백업과 게임이 같은 판인지 확인할 수 없어요. {_STEAM_VERIFY}를 해 주세요.")
            if index and not pack_fits(index, fp, cur.name):
                continue  # 다른 게임 빌드의 백업이에요
            if not same_build and cur.is_file() and pack_fits(index, cur):
                continue  # 지금 파일이 원본 위치표와 맞아요. 어느 빌드의 백업인지 모르면 덮지 않아요
        elif not same_build or is_mod_shader(rel, fp) is not False:
            continue
        out[rel] = fp
    return out


def stuck_shaders(state_dir: Path, game_dir: Path) -> list[str]:
    """모드 셰이더가 깔려 있는데 되돌릴 원본 백업이 없는 것."""
    root = Path(game_dir) / "Asset" / "shader"
    entries = _entries(state_dir) or []
    affected = {rel for rel, _, _ in entries}
    stuck = []
    for fp in sorted(root.rglob("*.cmgl")):
        rel = f"Asset/shader/{fp.relative_to(root).as_posix()}"
        found = is_mod_shader(rel, fp)
        if found is True or (found is None and (rel in affected or is_modded(state_dir))):
            stuck.append(rel)
    return stuck


def _our_mod_root(game_dir: Path) -> Path | None:
    """우리가 만든 `Asset/mod`. 표시(mod-index.json)가 없거나 바로 가기 폴더면 None 이에요."""
    mod_root = Path(game_dir) / "Asset" / "mod"
    index = mod_root / "mod-index.json"
    if any(_is_link(path) for path in (mod_root.parent, mod_root, index)):
        return None
    return mod_root if index.is_file() else None


# 그림을 다시 적용할 판과 장미 눈을 걷을 판은 달라요. 1.4.3의 그림(10)도 스킨 색 눈은 보존해요.
SKIN_ART_NOW = 17  # build_skins.CACHE_SCHEMA_VERSION · 어긋난 달
_TINTED_EYES_SINCE = 9
_EYE_FILE = re.compile(r"[0-9a-f]{12}_[0-9a-f]{8}\.png")


def skin_art(index: dict, theme: str) -> int:
    """깔린 목록(mod-index.json)에 적힌 그 스킨의 그림 판. 없거나 숫자가 아니면 0(옛 그림)으로 봐요."""
    art = index.get("skin_art")
    ver = art.get(theme) if isinstance(art, dict) else None
    return ver if type(ver) is int else 0


def incomplete_skin_art(index: dict, theme: str, incoming: object) -> int:
    """두 판 다 스킨 색 눈을 쓰면 눈은 남기고 그림을 다시 적용하라고 알려요."""
    if type(incoming) is int and min(skin_art(index, theme), incoming) >= _TINTED_EYES_SINCE:
        return _TINTED_EYES_SINCE
    return 0


def has_old_skin_art(game_dir: Path) -> bool:
    """옛 판의 스킨 그림이 깔려 있는지. 새 판이 깐 목록에는 `skin_art` 가 스킨마다 적혀 있어요."""
    root = _our_mod_root(game_dir)
    if root is None:
        return False
    index = _load(root / "mod-index.json")
    return any(d.is_dir() and is_asset_dir(d.name) and not is_retired_dir(d.name) and skin_art(index, d.name[len("skin_"):]) < SKIN_ART_NOW for d in root.glob("skin_*"))


def lacks_skin_art(state_dir: Path, game_dir: Path) -> bool:
    """스킨을 골라 쓰는데 그림이 하나도 없는지. 없앤 스킨을 쓰던 분이 자동 업데이트하면 이렇게 돼요."""
    root = _our_mod_root(game_dir)
    state = _load(state_dir / "active-mods.json")
    options = state.get("options")
    return (root is not None and state.get("mode") == "modded" and isinstance(options, dict)
            and options.get("theme") not in (None, "", "original") and not any(d.is_dir() for d in root.glob("skin_*")))


def is_old_eye_dir(name: str, index: dict) -> bool:
    """`Asset/mod/<name>` 이 옛 판의 장미 그림이 든 눈알 폴더인지."""
    return name.startswith("eyes_") and skin_art(index, name[len("eyes_"):]) < _TINTED_EYES_SINCE


def _material_roots() -> Iterator[Path]:
    """같은 설치의 캐시와, 이어받은 백업 목록까지 일치하는 옛 모드팩만 확인해요."""
    here = Path(__file__).resolve().parent.parent
    parent = here
    yield here / "mods"
    if ((here.parent.name == "updates" and re.fullmatch(r"v\d+\.\d+\.\d+(?:[-.][a-zA-Z0-9.-]+)?", here.name))
            or (here.parent.name == "scripts" and here.name == "latest")):
        parent = here.parent.parent
        yield parent / "mods"
    installed = parent / "backup/mods/manifest.json"
    try:
        if any(_is_link(path) for path in (installed.parent.parent, installed.parent, installed)):
            return
        if not installed.is_file() or not installed.stat().st_size:
            return
        peers = list(parent.parent.glob("touqi-mods*"))
    except OSError:
        return
    for candidate in peers:
        try:
            original = candidate / "backups/manifest.json"
            manager = candidate / "mod_manager.py"
            if any(_is_link(path) for path in (candidate, manager, original.parent, original)):
                continue
            if (original.is_file() and manager.is_file() and installed.stat().st_size == original.stat().st_size
                    and sha256_file(installed) == sha256_file(original)):
                yield candidate
        except OSError:
            continue


def _same_material(fp: Path, rel: Path, roots: tuple[Path, ...]) -> bool:
    """두 판의 캐시가 달라도 같은 위치와 같은 내용의 설치 원본만 인정해요."""
    if rel.is_absolute() or ".." in rel.parts or _is_link(fp) or not fp.stat().st_size:
        return False
    for root in roots:
        try:
            if _is_link(root) or any(_is_link(root.joinpath(*rel.parts[:k])) for k in range(1, len(rel.parts) + 1)):
                continue
            source = root / rel
            if source.is_file() and source.stat().st_size == fp.stat().st_size and sha256_file(source) == sha256_file(fp):
                return True
        except OSError:
            continue
    return False


def _ribbon_hashes(roots: tuple[Path, ...]) -> set[str]:
    """옛 리본은 장면별 폴더에서 번호로 바꿔 배치했어요. 원본 내용으로 대조해요."""
    result: set[str] = set()
    for mods in roots:
        root = mods / "ribbon" / "cache"
        with contextlib.suppress(OSError):
            if any(_is_link(folder) for folder in (mods, root.parent, root)) or not root.is_dir():
                continue
            for folder in root.iterdir():
                if _is_link(folder) or not folder.is_dir() or not folder.name.startswith("Graphics_"):
                    continue
                for source in folder.glob("*.png"):
                    with contextlib.suppress(OSError):
                        if (re.fullmatch(r"[0-9a-f]{12}_.+\.png", source.name)
                                and not _is_link(source) and source.is_file() and source.stat().st_size):
                            result.add(sha256_file(source))
    return result


def _ours(mod_root: Path, fp: Path, index: dict, known: dict[str, set[str]] | None = None,
          roots: tuple[Path, ...] | None = None) -> bool:
    """우리 설치 기록과 내용이 맞을 때만 걷어요. 옛 판은 정해진 이름과 설치물을 대조해요."""
    rel = fp.relative_to(mod_root)
    installed = index.get("installed_files")
    if "installed_files" in index or "pending_files" in index:
        # 새 판의 목록에 없는 것은 옛 파일처럼 생겼더라도 직접 넣은 자료예요.
        expected = [rows[rel.as_posix()] for rows in (installed, index.get("pending_files"))
                    if isinstance(rows, dict) and rel.as_posix() in rows]
        return bool(expected) and sha256_file(fp) in expected
    folder, *rest = rel.parts
    name = _final_name(fp.name)
    if roots is None:
        roots = tuple(_material_roots())
    if len(rest) == 1 and is_retired_file(folder, fp.name):
        if not fp.stat().st_size:
            return False
        if folder == "ribbon":
            cache = known if known is not None else {}
            if folder not in cache:
                cache[folder] = _ribbon_hashes(roots)
            return sha256_file(fp) in cache[folder]
        source_folder = "sprites" if folder == "cute" else folder
        return _same_material(fp, Path("cute/cache") / source_folder / name, roots)
    if not index:
        return False
    if (folder == "fonts" and len(rest) >= 2
            or folder == "preview" and len(rest) == 1 and fp.suffix == ".png"
            or folder == "audio" and rest == ["silence.mp3"]):
        source = Path("assets") / rel
    elif folder.startswith("shape_") and len(rest) == 2 and fp.suffix == ".png":
        source = Path("skins/cache") / rel
    elif len(rest) == 1 and folder.startswith(("eyes_", "skin_")) and Path(name).suffix.lower() in (".png",".jpg",".jpeg",".webp"):
        source = Path("skins/cache") / folder.split("_", 1)[1] / name
    else:
        return False
    return _same_material(fp, source, roots)


def asset_inventory(mod_root: Path, index: dict) -> dict[str, str]:
    """옛 판이거나 설치 도중 끊겼을 때만 현장과 비교해 설치된 파일 목록을 이어요."""
    if not mod_root.is_dir() or _is_link(mod_root) or _is_link(mod_root.parent):
        return {}
    if not index and (mod_root / "mod-index.json").exists():
        return {}
    previous = index.get("installed_files")
    if isinstance(previous, dict) and "pending_files" not in index:
        # 사라진 파일은 나중에 같은 자리에 새로 생겨도 이전 설치 기록을 물려받지 않아요.
        return {rel: digest for rel, digest in previous.items() if _present_asset(mod_root, rel, digest)}
    found: dict[str, str] = {}
    known: dict[str, set[str]] = {}
    roots = tuple(_material_roots())
    for folder in mod_root.iterdir():
        if not is_asset_dir(folder.name) or _is_link(folder) or not folder.is_dir():
            continue
        if not index and folder.name not in (*RETIRED_DIRS, "audio"):
            continue  # 설치가 끊겨 표시가 없으면 옛 꾸미기 원본으로 입증되는 것만 확인해요.
        for here, directories, names in os.walk(folder):
            base = Path(here)
            directories[:] = [name for name in directories if index and not _is_link(base / name)]
            for name in names:
                fp = base / name
                if not _is_link(fp) and fp.is_file() and _ours(mod_root, fp, index, known, roots):
                    found[fp.relative_to(mod_root).as_posix()] = sha256_file(fp)
    return found


def _present_asset(mod_root: Path, rel: str, digest: str) -> bool:
    if not isinstance(rel, str) or not isinstance(digest, str):
        return False
    parts = rel.split("/")
    if len(parts) < 2 or not is_asset_dir(parts[0]) or any(
            segment in ("", ".", "..") or ":" in segment or "\\" in segment for segment in parts):
        return False
    path = mod_root
    for part in parts:
        path = path / part
        if _is_link(path):
            return False
    return path.is_file() and sha256_file(path) == digest


def _retired_files(mod_root: Path) -> Iterator[tuple[Path, list[Path]]]:
    """없앤 것이 든 폴더와 그 안의 지울 파일. 직접 넣은 파일은 이름이 안 맞아서 빠져요."""
    index = _load(mod_root / "mod-index.json")
    if not index:
        return
    known: dict[str, set[str]] = {}
    roots = () if "installed_files" in index else tuple(_material_roots())
    for folder in [mod_root / name for name in (*RETIRED_DIRS, "audio")] + sorted(d for p in ASSET_PREFIXES for d in mod_root.glob(p + "*")):
        if _is_link(folder) or not folder.is_dir():
            continue
        if folder.name not in RETIRED_DIRS and is_retired_dir(folder.name):
            for group in _installed_groups(mod_root, folder, index, [], roots):
                yield group
            continue
        if folder.name.startswith(("skin_", "shape_")):
            continue
        if folder.name.startswith("eyes_"):
            if not is_asset_dir(folder.name) or not is_old_eye_dir(folder.name, index):
                continue
            # 옛 판이 설치 목록을 다시 쓴 경우, 현재 캐시와 같다는 이유만으로 구판 그림으로 보지 않아요.
            if ("installed_files" not in index and "pending_files" not in index
                    and not skin_art(index, folder.name[len("eyes_"):])):
                continue
            old = [fp for fp in folder.iterdir() if _EYE_FILE.fullmatch(_final_name(fp.name))]
        else:
            old = [fp for fp in folder.iterdir() if is_retired_file(folder.name, fp.name)]
        yield folder, [fp for fp in old if fp.is_file() and not _is_link(fp) and _ours(mod_root, fp, index, known, roots)]
    fonts, preview = mod_root / "fonts", mod_root / "preview"
    for folder in [fonts / name for name in RETIRED_FONTS] if not _is_link(fonts) else []:
        if folder.is_dir() and not _is_link(folder):
            yield from _installed_groups(mod_root, folder, index, [], roots)
    if preview.is_dir() and not _is_link(preview):
        yield preview, [fp for fp in preview.iterdir() if _RETIRED_SAMPLE.fullmatch(_final_name(fp.name)) and fp.is_file()
                        and not _is_link(fp) and _ours(mod_root, fp, index, known, roots)]


def _delete(fp: Path, stuck: list[OSError]) -> int:
    """파일 하나를 지워요. 못 지우면 멈추지 않고 `stuck` 에 적어요."""
    try:
        if _is_link(fp):
            return 0
        unlink_owned(fp)
        return 1
    except OSError as exc:
        stuck.append(exc)
        return 0


def _installed_groups(mod_root: Path, folder: Path, index: dict, stuck: list[OSError],
                      roots: tuple[Path, ...]) -> Iterator[tuple[Path, list[Path]]]:
    """설치 기록과 일치하는 일반 파일만 모아요. 하위 폴더부터 정리해요."""
    files = []
    nested = False
    try:
        children = list(folder.iterdir())
    except OSError as exc:
        stuck.append(exc)
        return
    for child in children:
        try:
            if _is_link(child):
                continue
            if child.is_dir():
                for group in _installed_groups(mod_root, child, index, stuck, roots):
                    nested = True
                    yield group
            elif child.is_file() and _ours(mod_root, child, index, roots=roots):
                files.append(child)
        except OSError as exc:
            stuck.append(exc)
    if files or nested or folder.parent == mod_root:
        yield folder, files


def remove_retired(game_dir: Path, stuck: list[OSError] | None = None) -> int:
    """옛 판이 깔아 둔 꾸미기 그림 · 소리와 장미 눈알을 지워요. 지운 개수를 돌려줘요.

    못 지운 파일(다른 프로그램이 쥐고 있음)은 그대로 두고 `stuck` 에 적어요. 새 판은 그 파일을 쓰지 않고, 다음 설치나 원복 때 다시 지워요.
    """
    stuck = [] if stuck is None else stuck
    mod_root = _our_mod_root(game_dir)
    if mod_root is None:
        return 0
    marker = mod_root / "mod-index.json"
    index = _load(marker)
    if not index:
        return 0
    return _remove_groups(mod_root, index, list(_retired_files(mod_root)), stuck)


def _remove_groups(mod_root: Path, index: dict, groups: list[tuple[Path, list[Path]]],
                   stuck: list[OSError]) -> int:
    """지우는 중이라고 먼저 적고, 다 지운 뒤에 기록을 거둬요. 막힌 항목은 기록에 남겨요.

    기록부터 거두면 도중에 창을 닫았을 때 남은 그림의 주인을 알 수 없어 다시 복구해도 못 지워요.
    """
    marker = mod_root / "mod-index.json"
    owned = {fp.relative_to(mod_root).as_posix() for _, files in groups for fp in files}
    pending = index.get("pending_files")
    during = json.dumps({**index, "pending_files": pending if isinstance(pending, dict) else {}}, ensure_ascii=False, indent=2) + "\n"
    saved = {}
    for key in ("installed_files", "pending_files"):
        rows = index.get(key)
        if isinstance(rows, dict):
            saved[key] = {rel: rows.pop(rel) for rel in owned if rel in rows}

    def save_index() -> None:
        write_atomic(marker, (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    tracked = any(saved.values())
    if tracked:
        write_atomic(marker, during.encode("utf-8"))  # 쓰기 실패 때 그림은 제자리에 남아요.
    removed = 0
    sources = () if tracked or not groups else tuple(_material_roots())
    known: dict[str, set[str]] = {}
    for folder, old in groups:
        for fp in old:
            rel = fp.relative_to(mod_root).as_posix()
            claims = {key: rows[rel] for key, rows in saved.items() if rel in rows}
            try:
                if (any(_is_link(p) for p in (fp, *fp.parents) if p.is_relative_to(mod_root))
                        or not fp.is_file()):
                    continue
                if claims and sha256_file(fp) not in claims.values():
                    continue
                if not claims and not _ours(mod_root, fp, index, known, sources):
                    continue
                if _delete(fp, stuck):
                    removed += 1
                    continue
            except OSError as exc:
                stuck.append(exc)
            if claims:
                for key, digest in claims.items():
                    index[key][rel] = digest
        with contextlib.suppress(OSError):  # 직접 넣은 파일이 있으면 폴더도 남아요
            if not _is_link(folder):
                folder.rmdir()
    if tracked:
        save_index()
    return removed


def remove_assets(game_dir: Path, *, settings: bool) -> int:
    """게임 폴더에 풀어 둔 모드 그림 · 소리(`Asset/mod`)를 지워요. `settings` 면 모드 설정 파일도 지워요.

    한 파일이 막혀도 나머지는 끝까지 지우고, 다 돈 뒤에 OSError 로 알려요.
    우리 표시(mod-index.json)는 남은 것이 없을 때만 지워요. 표시가 있어야 다음에 남은 것을 알아보고 마저 지워요.
    """
    stuck: list[OSError] = []
    try:
        restore_faces(game_dir)
    except OSError as exc:
        stuck.append(exc)
    removed = remove_retired(game_dir, stuck)  # 이 폴더들은 이름이 맞는 파일만 지워요. 직접 넣은 파일은 남아요
    mod_root = _our_mod_root(game_dir)
    if mod_root:
        index = _load(mod_root / "mod-index.json")
        if not index:
            raise OSError("설치 목록을 확인할 수 없어 원래 자료와 설정을 보존했어요. 설치 목록을 먼저 확인해 주세요.")
        roots = () if "installed_files" in index else tuple(_material_roots())
        groups = []
        for child in list(mod_root.iterdir()):
            if is_asset_dir(child.name) and not is_retired_dir(child.name) and not _is_link(child) and child.is_dir():
                groups.extend(_installed_groups(mod_root, child, index, stuck, roots))
        removed += _remove_groups(mod_root, index, groups, stuck)
    save = game_dir / "Asset" / "save"
    for name in SETTING_FILES if settings and not _is_link(save.parent) and not _is_link(save) else ():
        fp = save / name
        if fp.is_file():
            removed += _delete(fp, stuck)
    if mod_root and not stuck:
        removed += _delete(mod_root / "mod-index.json", stuck)
        with contextlib.suppress(OSError):  # 직접 넣은 파일이 있으면 폴더도 남아요
            mod_root.rmdir()
    if stuck:
        raise OSError(f"{len(stuck)}개가 남았어요 · {stuck[0]}")
    return removed


def has_leftovers(game_dir: Path) -> bool:
    """우리가 풀어 둔 모드 그림이 게임 폴더에 있는지. 원작으로 되돌린 뒤에도 있으면 지우다 막힌 거예요."""
    return _our_mod_root(game_dir) is not None


def menu_hashes(state_dir: Path) -> set[str]:
    """게임 안 설정 화면을 얹을 때 우리가 쓴 엔진 · 글자 셰이더의 지문. 이런 파일은 「게임이 새로 준 것」이 아니에요."""
    state = _load(state_dir / "ingame" / "install-state.json")
    return {str(state[k]) for k in ("engine_sha256", "bitmap_sha256") if state.get(k)}


def mark_state(state_dir: Path, mode: str, *, gone: bool = False) -> None:
    """한패가 모드를 걷어 냈다고 적어요. 고른 옵션은 남겨서 다시 켤 때 그대로 보이게 해요. `gone` 이면 정말 빠진 것이라 다음에 깔 때도 저절로 켜지지 않아요."""
    fp = state_dir / "active-mods.json"
    state = _load(fp)
    if not state:
        return
    state["mode"] = mode
    if gone and isinstance(state.get("options"), dict):
        state["last_options"] = state["options"]
    write_atomic(fp, (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def mods_alive(state_dir: Path, game_dir: Path) -> bool:
    """설치기가 새 엔진에 [모드 설정] 화면을 다시 얹으면 쓰던 모드가 이어지는지.

    예전 설치기는 이어진 모드도 「뺐다」(ko_vanilla)고 적었어요. 진짜로 뺐을 때만 있는 기록이 없으면 이어진 것이에요.
    """
    state = _load(state_dir / "active-mods.json")
    on = state.get("mode") == "modded" or (state.get("mode") == "ko_vanilla" and "last_options" not in state and "removed_mod_assets" not in state)
    # Steam 이 게임을 새로 받아 풀어 둔 그림까지 없어졌으면 이어질 것이 없어요
    return on and (game_dir / "Asset" / "mod").is_dir() and state.get("ingame_menu") is True and isinstance(state.get("options"), dict) and _entries(state_dir) is not None


def menu_defaults(state_dir: Path) -> dict | None:
    """실제로 쓰던 모드의 메뉴 처음 값만 읽어요. 게임에서 따로 저장한 설정은 건드리지 않아요."""
    # 1.5.3이 메뉴 기록을 원작 값으로 바꿔도 마지막으로 적용한 모드 기록은 남아 있어요.
    for path in (state_dir / "active-mods.json", state_dir / "ingame" / "install-state.json"):
        if _is_link(path.parent) or _is_link(path):
            continue
        cfg = _load(path).get("default_cfg")
        if isinstance(cfg, dict) and cfg:
            return cfg
    return None


def screen_font_hashes(state_dir: Path) -> set[str]:
    """모드가 `msyh.ttc` 자리에 놓는 화면 글꼴의 지문.

    적용 기록에 적힌 것이 먼저예요. 적용이 도중에 끊겨 기록이 없을 수도 있어서, 함께 받은 글꼴과 사용자가 넣은 글꼴도 봐요.
    """
    here = Path(__file__).resolve().parent.parent / "mods" / "assets" / "screen-fonts"
    files = [p for folder, shape in ((here, "*/*"), (Path(state_dir) / "own-font", "own.*")) for p in folder.glob(shape)]
    found = {sha256_file(p) for p in files if p.suffix.lower() in (".ttf", ".otf", ".ttc") and p.is_file()}
    return found | {str(sha) for sha in (_load(Path(state_dir) / "active-mods.json").get("screen_font_sha256"),) if sha}


def screen_font_original(backup_root: Path, game_dir: Path) -> Path | None:
    """지금 글꼴이 모드가 놓은 화면 글꼴(조선굴림 · 내 글꼴)이면 되돌릴 원본 백업. 모르는 글꼴이면 None 이에요."""
    now = Path(game_dir) / "Asset" / "font" / "msyh.ttc"
    if not now.is_file() or sha256_file(now) not in screen_font_hashes(Path(backup_root) / "mods"):
        return None
    return next((p for p in (Path(backup_root) / "msyh.ttc", Path(backup_root) / "original" / "msyh.ttc") if p.is_file()), None)


# ---- 갱신해도 지킬 글꼴. 본문 글꼴은 팩 안의 그림 여섯 개, 화면 글꼴은 `msyh.ttc` 자리의 파일 하나예요
BODY_FONT_FILES = tuple(f"Fusion Pixel monospaced${name}" for name in ("18.xfi", "18$1.png", "26.xfi", "26$1.png", "26$2.png", "26$3.png"))
# 배포본에 미리 구워 둔 글꼴(mods/qol/font_preset.py 의 BAKED 와 같아요): 폴더, 굵기 · 크기, 함께 쓰는 셋째 장
BAKED_BODY = {"phone": ("notosans", "bold-large", "sans"), "gothic": ("notosans", "regular", "sans"), "serif": ("notoserif", "regular", "serif")}


def picked_fonts(state_dir: Path) -> tuple[str, str]:
    """(본문 글꼴, 화면 글꼴). 예전 갱신이 빼 버린 뒤 다시 적용하지 않았으면 그때 적어 둔 글꼴이 고른 글꼴이에요."""
    state = _load(Path(state_dir) / "active-mods.json")
    options = state.get("options") if isinstance(state.get("options"), dict) else {}
    body, screen = str(options.get("font_preset") or "pixel"), str(options.get("screen_font") or "malgun")
    return (body if body != "pixel" else str(state.get("dropped_font") or "pixel"),
            screen if screen != "malgun" else str(state.get("dropped_screen_font") or "malgun"))


def _xfi_letters(raw: bytes, cell: int) -> set[str]:
    """글꼴 표에 든 글자. 칸 크기가 다르거나 빈칸 · 영문이 반 칸이 아니면 ValueError."""
    _, _, wide, high, count = struct.unpack_from("<5i", raw)
    if (wide, high) != (cell, cell) or count <= 0 or len(raw) != 20 + 14 * count:
        raise ValueError("글꼴 표가 달라요")
    found = {}
    for n in range(count):
        _, width, _, code = struct.unpack_from("<iiiH", raw, 20 + 14 * n)
        found[chr(code)] = width
    if any(w != cell // 2 for ch, w in found.items() if ch < "\x80"):
        raise ValueError("글자 폭이 달라요")
    return set(found)


def _png_parts(raw: bytes) -> tuple[int, int, int, dict[bytes, bytes]]:
    """(너비, 높이, 점 하나의 바이트 수, 조각들). 팩에 넣을 수 있는 꼴(색표 · RGBA)이 아니거나 끝까지 성하지 않으면 ValueError."""
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("PNG 가 아니에요")
    width, high, depth, kind, _, _, laced = struct.unpack(">IIBBBBB", raw[16:29])
    if depth != 8 or kind not in (3, 6) or laced or not 0 < width <= 4096 or not 0 < high <= 4096:
        raise ValueError("모르는 PNG 예요")
    parts: dict[bytes, bytes] = {}
    at = 8
    while at + 12 <= len(raw):
        size, name = struct.unpack_from(">I4s", raw, at)
        body = raw[at + 8 : at + 8 + size]
        if raw[at + 8 + size : at + 12 + size] != struct.pack(">I", zlib.crc32(name + body)):
            raise ValueError("PNG 가 깨졌어요")
        parts[name] = parts.get(name, b"") + body
        at += 12 + size
    step = 4 if kind == 6 else 1
    parts[b"IDAT"] = zlib.decompress(parts[b"IDAT"])
    if b"IEND" not in parts or len(parts[b"IDAT"]) != (width * step + 1) * high:
        raise ValueError("PNG 가 잘렸어요")
    return width, high, step, parts


def _png_rows(width: int, high: int, step: int, flat: bytes) -> Iterator[bytearray]:
    """PNG 의 줄 거름(필터)을 푼 한 줄씩."""
    wide = width * step
    above = bytearray(wide)
    for y in range(high):
        start = y * (wide + 1)
        how, line = flat[start], bytearray(flat[start + 1 : start + 1 + wide])
        if how > 4:
            raise ValueError("모르는 PNG 예요")
        if how == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, above))
        elif how:
            for x in range(wide):
                left, up = line[x - step] if x >= step else 0, above[x]
                if how == 1:
                    near = left
                elif how == 3:
                    near = (left + up) // 2
                else:
                    corner = above[x - step] if x >= step else 0
                    guess = left + up - corner
                    a, b, c = abs(guess - left), abs(guess - up), abs(guess - corner)
                    near = left if a <= b and a <= c else up if b <= c else corner
                line[x] = (line[x] + near) & 255
        above = line
        yield line


def _rgba_png(raw: bytes) -> bytes:
    """미리 구운 색표 PNG 를 팩이 쓰는 RGBA 로 바꿔요. 이미 RGBA 면 그대로예요. 설치기는 파이썬 기본 기능만 써요."""
    width, high, step, parts = _png_parts(raw)
    if step == 4:
        return raw
    colors = parts[b"PLTE"].ljust(768, b"\0")
    tables = [bytes(colors[c : 768 : 3]) for c in range(3)] + [parts.get(b"tRNS", b"").ljust(256, b"\xff")[:256]]
    rows = []
    for line in _png_rows(width, high, step, parts[b"IDAT"]):
        out = bytearray(width * 4)
        for c, table in enumerate(tables):
            out[c::4] = line.translate(table)
        rows.append(b"\0" + out)

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    return raw[:8] + chunk(b"IHDR", struct.pack(">IIBBBBB", width, high, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b"")


def _is_dots(raw: bytes) -> bool:
    """도트 글꼴의 그림인지. 도트는 점이 있거나 없거나뿐이고, 나머지 글꼴은 가장자리가 흐려요."""
    width, high, step, parts = _png_parts(raw)
    return step == 4 and not any(0 < a < 255 for line in _png_rows(width, high, step, parts[b"IDAT"]) for a in line[3::4])


def _check_body_font(files: dict[str, bytes], need: set[str], pixel: dict[str, bytes]) -> dict[str, bytes]:
    """팩에 그대로 넣어도 되는 글꼴 한 벌인지 봐요. 새 번역의 글자가 하나라도 없으면 ValueError."""
    out = {name: _rgba_png(raw) if name.endswith(".png") else raw for name, raw in files.items()}
    for cell in (18, 26):
        table = BODY_FONT_FILES[0 if cell == 18 else 2]
        # 한패의 도트 글꼴에도 없는 글자는 게임이 다른 글꼴로 그려요
        if lacking := (need & _xfi_letters(pixel[table], cell)) - _xfi_letters(out[table], cell):
            raise ValueError(f"새 번역의 글자가 없어요: {''.join(sorted(lacking))[:10]}")
    for name in BODY_FONT_FILES:
        if name.endswith(".png") and out[name][16:24] != pixel[name][16:24]:
            raise ValueError("글꼴 그림의 크기가 달라요")
    return out


def font_mark(files: dict[str, bytes]) -> str:
    """본문 글꼴 여섯 파일의 지문. 모드 창과 설치기가 함께 적어서, 게임에 든 글꼴이 고른 것인지 알아봐요."""
    named = {Path(name).name: raw for name, raw in files.items()}
    return hashlib.sha256("".join(hashlib.sha256(named[name]).hexdigest() for name in BODY_FONT_FILES).encode("ascii")).hexdigest()


def kept_font_dir(backup_root: Path) -> Path:
    """갱신하는 동안 본문 글꼴을 챙겨 두는 자리. 도중에 꺼져도 다음 설치가 여기서 이어 써요."""
    return Path(backup_root) / "mods" / "kept-font"


def body_font(preset: str, *, backup_root: Path, patch_root: Path, game_dir: Path, pixel: dict[str, bytes], need: set[str]) -> tuple[dict[str, bytes], bool] | None:
    """고른 본문 글꼴의 파일 여섯 개(`Font/…` → 내용)와, 쓰던 것 그대로인지. 못 찾거나 새 번역을 못 그리면 None.

    챙겨 둔 것 → 그 글꼴을 구운 판의 캐시 → 지금 게임에 든 것 → 배포본에 미리 구워 둔 것 차례로 봐요. 적용할 때 적은 지문이 있으면 그것과 같은 것이 먼저예요.
    """
    if preset not in BAKED_BODY:
        return None
    pixel = {Path(name).name: raw for name, raw in pixel.items()}
    if set(pixel) != set(BODY_FONT_FILES):
        return None
    home = Path(backup_root).resolve().parent
    # 새 폴더에 풀어 깔았으면 옆에 있는 예전 패치 폴더의 캐시도 봐요
    beside = [p for p in sorted(home.parent.glob("touqi*")) if p != home and (p / "patch-data").is_dir() and not _is_link(p)]
    roots = [inner for root in (home, *beside) for inner in (*sorted((root / "updates").glob("v*"), reverse=True), root)]
    caches = [root / "mods" / "cache" / "fonts" / preset for root in (*roots, Path(patch_root))]
    mark = _load(Path(backup_root) / "mods" / "active-mods.json").get("body_font_sha256")

    def cached(folder: Path, sure: bool) -> dict[str, bytes]:
        if _is_link(folder):
            raise ValueError("바로 가기예요")
        meta = _load(folder / "meta.json")
        rows = {row["name"]: row["sha256"] for row in meta["files"]}
        files = {name: (folder / name).read_bytes() for name in BODY_FONT_FILES}
        if meta.get("preset") != preset or not meta.get("verified") or any(hashlib.sha256(raw).hexdigest() != rows[name] for name, raw in files.items()):
            raise ValueError("글꼴 캐시가 달라요")
        if sure and mark and font_mark(files) != mark:
            raise ValueError("적용했던 글꼴과 달라요")
        return files

    def in_game() -> dict[str, bytes]:
        from pack import extract_logical_file

        if unfinished(backup_root, game_dir) or picked_fonts(Path(backup_root) / "mods")[0] != _installed_body(backup_root):
            raise ValueError("게임에 든 글꼴이 고른 것인지 몰라요")
        data = Path(game_dir) / "Asset" / "data"
        files = {name: extract_logical_file(f"Font/{name}", data)[0] for name in BODY_FONT_FILES}
        # 다른 패치 폴더가 그 뒤에 도트를 깔았을 수도 있어요. 지문이 없는 옛 기록이면 도트인지만 봐요
        if font_mark(files) != mark if mark else _is_dots(files[BODY_FONT_FILES[3]]):
            raise ValueError("게임에 든 글꼴이 고른 것과 달라요")
        return files

    def baked() -> dict[str, bytes]:
        font, look, third = BAKED_BODY[preset]
        root = Path(patch_root) / "mods" / "assets" / "fonts"
        paths = (root / font / "18.xfi", root / font / look / "18-1.png", root / font / "26.xfi", root / font / look / "26-1.png",
                 root / font / look / "26-2.png", root / "shared" / third / look / "26-3.png")
        return dict(zip(BODY_FONT_FILES, (p.read_bytes() for p in paths)))

    # 챙겨 둔 것은 설치가 끊겼을 때만 봐요. 그 뒤에 다시 고른 글꼴과 섞이지 않아요
    saved = [kept_font_dir(backup_root)] if any(_progress_files(backup_root)) else []
    loose = tuple(lambda c=c: cached(c, False) for c in (*saved, *caches)) if mark else ()
    tries = (*(lambda c=c: cached(c, True) for c in (*saved, *caches)), in_game, *loose, baked)
    for read in tries:
        try:
            files = {f"Font/{name}": raw for name, raw in _check_body_font(read(), need, pixel).items()}
            return files, read not in (*loose, baked) or preset == "phone"  # 폰용은 언제나 구워 둔 것을 써요
        except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error, zlib.error):
            continue
    return None


def _installed_body(backup_root: Path) -> str:
    """지금 게임의 팩에 구워져 있는 본문 글꼴."""
    options = _load(Path(backup_root) / "mods" / "active-mods.json").get("options")
    return str(options.get("font_preset") or "pixel") if isinstance(options, dict) else "pixel"


def screen_font_file(backup_root: Path, game_dir: Path, pick: str, own: Path | None) -> Path | None:
    """다시 넣을 화면 글꼴 파일. 적용할 때 적은 지문과 같은 것만 골라요. 게임에만 남아 있으면 바꾸기 전에 챙겨 둬요.

    `own` 은 보관해 둔 파일(조선굴림 원본이나 내 글꼴)이에요. 조선굴림은 배포본의 것이 언제나 맞아요.
    """
    want = str(_load(Path(backup_root) / "mods" / "active-mods.json").get("screen_font_sha256") or "")
    if own is not None and (pick == "chosungu" or not want or sha256_file(own) == want):
        return own
    saved = kept_font_dir(backup_root) / "screen.font"
    now = Path(game_dir) / "Asset" / "font" / "msyh.ttc"
    if not want:
        return None
    if saved.is_file() and not _is_link(saved) and sha256_file(saved) == want:
        return saved
    if now.is_file() and sha256_file(now) == want:
        saved.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(saved, now.read_bytes())
        return saved
    return None


def save_body_font(backup_root: Path, preset: str, files: dict[str, bytes]) -> None:
    folder = kept_font_dir(backup_root)
    rows = [{"name": Path(path).name, "sha256": hashlib.sha256(raw).hexdigest()} for path, raw in files.items()]
    meta = {"preset": preset, "verified": True, "files": rows}
    if _load(folder / "meta.json") == meta and all((folder / row["name"]).is_file() for row in rows):
        return  # 끊긴 설치를 다시 하는 중이에요. 챙겨 둔 것을 건드리지 않아요
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "meta.json").exists():
        unlink_owned(folder / "meta.json")
    for path, raw in files.items():
        write_atomic(folder / Path(path).name, raw)
    write_atomic(folder / "meta.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))


def drop_kept_fonts(backup_root: Path) -> None:
    folder = kept_font_dir(backup_root)
    if folder.is_dir() and not _is_link(folder):
        for name in ("meta.json", "screen.font", *BODY_FONT_FILES):  # 「다 챙겼다」는 표(meta.json)부터 지워요
            if (folder / name).exists():
                unlink_owned(folder / name)
        with contextlib.suppress(OSError):
            folder.rmdir()


def keep_modded(state_dir: Path, name_mode: str, *, body: str = "pixel", body_mark: str = "", screen: str = "malgun", screen_sha: str = "") -> str:
    """덮어 깐 뒤에도 모드가 켜져 있다고 적어요. `body` · `screen` 은 이번에 그대로 살려 넣은 글꼴이에요.

    고른 글꼴 가운데 못 살린 것의 이름을 적어 두고 돌려줘요(없으면 빈 글). 모드 창이 그 글꼴을 골라 둔 채 열려요.
    """
    fp = state_dir / "active-mods.json"
    state = _load(fp)
    options = state["options"]
    picked_body, picked_screen = picked_fonts(state_dir)
    dropped = picked_body if body != picked_body else ""
    dropped_screen = picked_screen if screen != picked_screen else ""
    options.update(font_preset=body, name_mode=name_mode)
    if options.get("screen_font") or screen != "malgun":
        options["screen_font"] = screen
    state.update(mode="modded", dropped_font=dropped, dropped_screen_font=dropped_screen)
    state.update(body_font_sha256=body_mark, screen_font_sha256=screen_sha or (str(state.get("screen_font_sha256") or "") if dropped_screen else ""))
    write_atomic(fp, (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return dropped or dropped_screen


def launchers(mods_dir: Path, prefix: str) -> dict[str, bytes]:
    """`mods/*.bat` 을 바깥 폴더에서 눌러도 되게 바꾼 것. `prefix` 는 바깥에서 본 mods 폴더예요."""
    out = {}
    for fp in sorted(mods_dir.glob("*.bat")):
        text = fp.read_bytes().decode("utf-8")
        out[fp.name] = re.sub(r"%~dp0(?=[a-z])", lambda _m: "%~dp0" + prefix, text).encode("utf-8")
    return out
