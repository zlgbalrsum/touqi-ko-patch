"""파일을 원자적으로 쓰고 바꾸는 공용 도구 (`mod_manager` · `ingame` · `skins`가 함께 써요).

- 읽기 전용이 걸린 파일도 바꿀 수 있고, 복사본에 읽기 전용이 옮아가지 않아요.
- 백신 검사처럼 잠깐 잡힌 파일은 몇 번 다시 시도하고, 끝내 안 되면 한국어로 알려 줘요.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Iterator

_RETRIES = 5
_RETRY_WAIT_SEC = 0.1


def check_child(root: Path, target: Path) -> None:
    """선택한 폴더 안에서만 써요. 그 아래의 바로 가기와 윈도우 정션은 따라가지 않아요."""
    base = Path(root).absolute()
    parts = Path(target).absolute().relative_to(base).parts
    if not parts or any(part == ".." or ":" in part or part.endswith((" ", ".")) for part in parts):
        raise ValueError(f"선택한 폴더 안의 위치인지 확인해 주세요: {target}")
    here = base
    for part in parts:
        here = here / part
        try:
            info = here.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"바로 가기로 연결된 자료는 바꾸지 않아요: {here}")


def _linked(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def make_writable(path: Path) -> None:
    """읽기 전용 속성을 풀어요. 파일이 없거나 못 풀면 그냥 지나가요(다음 단계에서 오류가 나요)."""
    with contextlib.suppress(OSError):
        if _linked(path):
            return
        mode = path.lstat().st_mode
        if not mode & stat.S_IWUSR:
            os.chmod(path, stat.S_IMODE(mode) | stat.S_IWUSR)


def _busy_error(path: Path, exc: OSError) -> PermissionError:
    return PermissionError(
        f"파일을 바꾸지 못했어요: {path}\n"
        "  다른 프로그램(게임 · Steam · 백신)이 쓰고 있거나 쓰기 권한이 없어요. "
        f"그 프로그램을 닫고 다시 실행해 주세요. (오류 번호 {getattr(exc, 'winerror', None) or exc.errno})"
    )


def replace_file(src: Path, dst: Path) -> None:
    """`src`를 `dst` 자리로 옮겨요(있으면 덮어써요)."""
    if _linked(src) or _linked(dst):
        raise OSError(f"바로 가기는 교체하지 않아요: {dst}")
    make_writable(dst)
    for attempt in range(_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            if attempt == _RETRIES - 1:
                raise _busy_error(dst, exc) from exc
            time.sleep(_RETRY_WAIT_SEC)


def remove_file(path: Path) -> bool:
    """읽기 전용이어도 지워요. 지웠거나 원래 없으면 True, 못 지우면 False."""
    if _linked(path):
        return False
    make_writable(path)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False
    return True


def _tmp_path(path: Path) -> Path:
    return path.parent / f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}"


def atomic_write_bytes(path: Path, data: bytes | bytearray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_path(path)
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        replace_file(tmp, path)
    except BaseException:
        remove_file(tmp)
        raise


def copy_writable(src: Path, dst: Path) -> None:
    """내용과 시각을 복사하되 읽기 전용 속성은 옮기지 않아요."""
    if not src.is_file():
        raise FileNotFoundError(f"사본을 만들 원본을 찾지 못했어요: {src}")
    if src.is_symlink() or dst.is_symlink() or is_same_path(src, dst) or (dst.is_file() and src.samefile(dst)):
        raise ValueError("바로 가기나 원본과 같은 파일에는 복사하지 않아요.")
    make_writable(dst)
    try:
        shutil.copy2(src, dst)
    finally:
        make_writable(dst)


def keep_copy(path: Path, prev: Path) -> None:
    """파일을 교체하기 전 사본을 남겨요. 하드 링크일 수 있으므로 이후에는 `replace_file`로만 교체해요."""
    if not path.is_file():
        raise FileNotFoundError(f"사본을 만들 원본을 찾지 못했어요: {path}")
    if path.is_symlink() or prev.is_symlink() or is_same_path(path, prev):
        raise ValueError("바로 가기나 원본과 같은 자리에 사본을 만들지 않아요.")
    if prev.is_file() and path.samefile(prev):
        return
    make_writable(path)
    tmp = _tmp_path(prev)
    try:
        try:
            os.link(path, tmp)
        except OSError:  # 하드 링크를 못 쓰는 드라이브(exFAT 등)
            copy_writable(path, tmp)
        replace_file(tmp, prev)
    finally:
        remove_file(tmp)


@contextlib.contextmanager
def lock_folders(*folders: Path) -> Iterator[None]:
    """옛 한패(v1.1.x) 옆에 모드팩만 둔 배치용 잠금. 한패의 `mods_link.write_lock` 과 같은 이름의 파일을 잠가요."""
    try:
        import mods_link
    except ImportError:
        mods_link = None
    if hasattr(mods_link, "write_lock"):
        with mods_link.write_lock(*folders):
            yield
        return
    held = []
    shared = contextlib.ExitStack()
    try:
        paths = {os.path.normcase(os.path.realpath(f)) for f in folders}
        keys = {hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()[:20] for path in paths}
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
                ctypes.set_last_error(0)
                handle = create(None, False, "Global\\touqi-ko-" + key)
                error = ctypes.get_last_error()
                if handle:
                    shared.callback(close, handle)
                if error in (5, 183):
                    raise RuntimeError("다른 창에서 설치나 복구를 진행하고 있어요.")
                if not handle:
                    raise ctypes.WinError(error)
        else:
            import fcntl

            for folder in sorted(paths):
                if Path(folder).is_dir():
                    handle = os.open(folder, os.O_RDONLY)
                    shared.callback(os.close, handle)
                    try:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError as exc:
                        raise RuntimeError("다른 창에서 설치나 복구를 진행하고 있어요.") from exc
        files = [Path(tempfile.gettempdir()) / f"touqi-ko-{key}.lock" for key in sorted(keys)]
        if any(_linked(Path(value)) for value in folders):
            raise RuntimeError("구판 잠금 위치가 바로 가기로 연결되어 있어요.")
        for folder in dict.fromkeys(Path(value).resolve() for value in folders):
            old = folder / ".write.lock"
            if (folder.name.casefold() in ("mods", "backups") and folder.is_dir()) or old.is_file():
                if _linked(folder) or _linked(old):
                    raise RuntimeError("구판 잠금 위치에 바로 가기가 있어요. 백업 위치를 확인해 주세요.")
                files.append(old)
        for fp in files:
            fh = fp.open("a+b")
            held.append(fh)
            fh.seek(0)
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("다른 모드 적용·복구 작업이 이미 진행 중이에요. 그 작업이 끝난 뒤 다시 실행해 주세요.") from exc
        yield
    finally:
        for fh in held:  # 닫으면 잠금도 풀려요
            fh.close()
        shared.close()


def is_same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def atomic_copy2(src: Path, dst: Path, *, expected_sha256: str | None = None,
                 previous_sha256: str | None = None, before_replace: Callable[[Path], None] | None = None) -> None:
    if is_same_path(src, dst):
        raise ValueError(f"원본과 대상 경로가 같습니다(자기 덮어쓰기 차단): {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_path(dst)
    try:
        copy_writable(src, tmp)
        if expected_sha256 is not None:
            def fingerprint(file: Path) -> str:
                digest = hashlib.sha256()
                with file.open("rb") as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(block)
                return digest.hexdigest()

            if fingerprint(tmp) != expected_sha256:
                raise OSError(f"설치 중 원본이 달라져 이전 파일을 그대로 뒀어요: {dst.name}")
            if _linked(dst) or (dst.is_file() and fingerprint(dst) != previous_sha256):
                raise FileExistsError(f"설치하는 동안 다른 곳에서 바꾼 자료를 보존했어요: {dst.name}")
            if previous_sha256 is not None and not dst.is_file():
                raise FileNotFoundError(f"설치하는 동안 이전 사본이 사라졌어요: {dst.name}")
        if before_replace is not None:
            before_replace(dst)
        replace_file(tmp, dst)
    except BaseException:
        remove_file(tmp)
        raise
