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
from typing import Iterator

_RETRIES = 5
_RETRY_WAIT_SEC = 0.1


def make_writable(path: Path) -> None:
    """읽기 전용 속성을 풀어요. 파일이 없거나 못 풀면 그냥 지나가요(다음 단계에서 오류가 나요)."""
    with contextlib.suppress(OSError):
        mode = os.stat(path).st_mode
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
    try:
        shutil.copy2(src, dst)
    finally:
        make_writable(dst)


def keep_copy(path: Path, prev: Path) -> None:
    """지금 파일을 `prev` 이름으로도 남겨요. 제자리를 비우지 않아서, 언제 꺼져도 게임 파일은 그대로 있어요."""
    make_writable(path)
    if not remove_file(prev):
        raise OSError(f"예전에 남은 파일을 지우지 못했어요: {prev}")
    try:
        os.link(path, prev)
    except OSError:  # 하드 링크를 못 쓰는 드라이브(exFAT 등)
        atomic_copy2(path, prev)


@contextlib.contextmanager
def lock_folders(*folders: Path) -> Iterator[None]:
    """옛 한패(v1.1.x) 옆에 모드팩만 둔 배치용 잠금. 한패의 `mods_link.write_lock` 과 같은 이름의 파일을 잠가요."""
    held = []
    try:
        for key in sorted({hashlib.sha1(os.path.normcase(os.path.realpath(f)).encode("utf-8", "surrogatepass")).hexdigest()[:20] for f in folders}):
            fh = (Path(tempfile.gettempdir()) / f"touqi-ko-{key}.lock").open("a+b")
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


def is_same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def atomic_copy2(src: Path, dst: Path) -> None:
    if is_same_path(src, dst):
        raise ValueError(f"원본과 대상 경로가 같습니다(자기 덮어쓰기 차단): {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp_path(dst)
    try:
        copy_writable(src, tmp)
        replace_file(tmp, dst)
    except BaseException:
        remove_file(tmp)
        raise
