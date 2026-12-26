"""원본 백업(backups/original) 검증 및 스팀 폴더 원복 도구.

기본 동작은 드라이런(--dry-run)이며, --apply를 명시할 때만 복사합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import contextlib
import filecmp
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

import mods_link
from pack import default_work_dir, sha256_file


def _is_within_real(root_real: str, cand: Path) -> bool:
    cand_real = os.path.normcase(os.path.realpath(cand))
    if cand_real == root_real:
        return True
    prefix = root_real if root_real.endswith(os.sep) else root_real + os.sep
    return cand_real.startswith(prefix)


def assert_distinct_paths(a: Path, b: Path, label: str = "경로") -> None:
    """두 경로가 동일 파일/폴더를 가리키지 않는지 확인합니다(대소문자·심볼릭 링크·정션 포함)."""
    na = os.path.normcase(os.path.realpath(a))
    nb = os.path.normcase(os.path.realpath(b))
    if na == nb or (a.is_file() and b.is_file() and os.path.samefile(a, b)):
        raise ValueError(f"{label}의 원본과 대상이 같습니다(자기 덮어쓰기 차단).")


def ensure_safe_subdir(root: Path, target: Path, label: str = "하위 경로") -> None:
    """root 아래의 모든 기존 구성 요소에 심볼릭 링크·정션 이탈이 없는지 검증합니다."""
    root_abs = Path(os.path.abspath(root))
    target_abs = Path(os.path.abspath(target))
    root_real = os.path.normcase(os.path.realpath(root_abs))
    if not target_abs.is_relative_to(root_abs):
        raise ValueError(f"{label}이(가) 기준 폴더 밖에 있습니다.")
    rel = target_abs.relative_to(root_abs)
    cur = root_abs
    for part in rel.parts:
        cur = cur / part
        if mods_link._is_link(cur):
            raise ValueError(f"{label}에 심볼릭 링크가 포함되어 있습니다: {part}")
        if not _is_within_real(root_real, cur):
            raise ValueError(f"{label}이(가) 기준 폴더 밖으로 연결(정션/링크)되어 있습니다: {part}")


def resolve_safe_rel(root: Path, rel_str: object, label: str = "경로") -> Path:
    """상대 경로가 드라이브/선두 슬래시/../심볼릭 링크·정션 없이 root 내부를 가리키는지 검증합니다."""
    if not isinstance(rel_str, str) or not rel_str.strip():
        raise ValueError(f"{label} 값이 비어 있거나 올바르지 않습니다.")
    if rel_str.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel_str):
        raise ValueError(f"{label}에 절대 경로 또는 드라이브 문자가 허용되지 않습니다: {rel_str}")
    if any(ord(ch) < 32 for ch in rel_str):
        raise ValueError(f"{label}에 제어 문자가 포함되어 있습니다.")
    parts = re.split(r"[/\\]+", rel_str)
    if any(not p or p.endswith((".", " ")) or ":" in p for p in parts):
        raise ValueError(f"{label}에 허용되지 않은 경로 세그먼트가 있습니다: {rel_str}")
    root_real = os.path.normcase(os.path.realpath(root))
    cur = root
    for part in parts:
        cur = cur / part
        if mods_link._is_link(cur):
            raise ValueError(f"{label}에 심볼릭 링크가 포함되어 있습니다: {rel_str}")
        if not _is_within_real(root_real, cur):
            raise ValueError(f"{label}이(가) 기준 폴더 밖으로 이탈했습니다: {rel_str}")
    resolved = cur.resolve()
    root_resolved = root.resolve()
    if resolved == root_resolved or not resolved.is_relative_to(root_resolved):
        raise ValueError(f"{label}이(가) 기준 폴더 밖으로 이탈했습니다: {rel_str}")
    if not _is_within_real(root_real, resolved) or os.path.normcase(os.path.realpath(resolved)) == root_real:
        raise ValueError(f"{label}이(가) 기준 폴더 밖으로 이탈했습니다: {rel_str}")
    return cur


def check_touqi_running() -> tuple[bool | None, str]:
    """Windows에서 Touqi.exe 실행 여부를 확인합니다. 실패 시 (None, 오류메시지)를 반환합니다."""
    if sys.platform != "win32":
        return False, ""
    try:
        proc = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Touqi.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0:
            return None, f"tasklist 종료 코드 {proc.returncode}"
        return any(line.strip().lower().startswith('"touqi.exe"') for line in proc.stdout.splitlines()), ""
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)


def is_touqi_running() -> bool:
    """Windows에서 Touqi.exe 실행 여부를 반환합니다. tasklist 조회 실패 시 RuntimeError를 발생시킵니다."""
    running, err = check_touqi_running()
    if running is None:
        raise RuntimeError(f"Touqi.exe 실행 여부를 확인할 수 없습니다(tasklist 오류: {err}).")
    return running


def find_msyh_backup(backup_root: Path) -> Path | None:
    """msyh.ttc 백업 경로를 조회합니다(backup/msyh.ttc 우선, 없으면 backup/original/msyh.ttc 폴백)."""
    for rel in ("msyh.ttc", "original/msyh.ttc"):
        try:
            cand = resolve_safe_rel(backup_root, rel, "msyh.ttc 백업")
        except ValueError:
            continue
        if cand.is_file() and not cand.is_symlink():
            return cand
    return None


def find_bitmap_shader_backup(backup_root: Path) -> Path | None:
    """bitmap.cmgl 백업 경로를 조회합니다(backup/original/bitmap.cmgl 우선, 없으면 backup/bitmap.cmgl 폴백)."""
    for rel in ("original/bitmap.cmgl", "bitmap.cmgl"):
        try:
            cand = resolve_safe_rel(backup_root, rel, "bitmap.cmgl 백업")
        except ValueError:
            continue
        if cand.is_file() and not cand.is_symlink():
            return cand
    return None


def _atomic_copy2(src: Path, dst: Path) -> None:
    assert_distinct_paths(src, dst, "복사")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        shutil.copy2(src, tmp)
        mods_link.make_writable(tmp)
        mods_link.replace_owned(tmp, dst)
    except BaseException:
        mods_link.unlink_owned(tmp)
        raise


class SwapTxn:
    """게임 파일 교체를 한 묶음으로 다뤄요.

    바꾸기 직전의 파일을 같은 폴더의 `.touqi-prev` 이름으로 옮겨 두고, 도중에 실패하면
    전부 되돌려요. 이미 패치된 게임을 업데이트하다 실패해도 옛 팩과 새 팩이 섞이지 않아요.
    """

    SUFFIX = ".touqi-prev"

    def __init__(self) -> None:
        self._done: list[tuple[Path, Path | None]] = []
        self.verified: dict[Path, str] = {}
        self.restored_files: dict[Path, str] = {}
        self.commit_failures: list[str] = []

    @property
    def active(self) -> bool:
        """하나라도 바꿨거나 바꾸려 했는지."""
        return bool(self._done)

    @staticmethod
    def _keep(dst: Path, prev: Path) -> None:
        """지금 파일을 `prev` 이름으로도 남겨요. 치우지 않으므로 언제 꺼져도 제자리 파일은 있어요."""
        mods_link.make_writable(dst)
        os.rename(dst, dst)  # 다른 프로그램이 쥐고 있으면 여기서 막혀요. 이름을 하나 더 붙이기 전에 알아야 흔적이 안 남아요
        tmp = prev.with_name(f".{prev.name}.tmp.{os.getpid()}.{time.time_ns()}")
        try:
            try:
                os.link(dst, tmp)
            except OSError:  # 하드 링크를 못 쓰는 드라이브(exFAT 등)
                _atomic_copy2(dst, prev)
            else:
                mods_link.replace_owned(tmp, prev)
        finally:
            mods_link.unlink_owned(tmp)

    def _known(self, path: Path) -> bool:
        """이번 묶음에서 이미 챙긴 파일인지. 두 번 바꿔도 맨 처음 내용으로 되돌아가야 해요."""
        return any(dst == path for dst, _ in self._done)

    def _previous_path(self, path: Path) -> Path:
        """이전 시도가 남긴 첫 사본을 지키고, 재시도 중의 상태는 다른 이름에 담아요."""
        prev = path.with_name(path.name + self.SUFFIX)
        if prev.exists() or mods_link._is_link(prev):
            return path.with_name(f".{prev.name}.tmp.{os.getpid()}.{time.time_ns()}")
        return prev

    def protect(self, path: Path) -> None:
        """다른 함수가 `path` 를 바꾸기 전에 지금 내용을 옆에 복사해 둬요."""
        mods_link.make_writable(path)
        path = path.resolve()
        if self._known(path):
            return
        if not path.is_file():
            self._done.append((path, None))
            return
        prev = self._previous_path(path)
        _atomic_copy2(path, prev)
        self._done.append((path, prev))

    def swap_in(self, src: Path, dst: Path) -> None:
        """`src` 를 `dst` 자리에 넣어요. 새 파일을 먼저 다 복사한 뒤 이름만 바꿔요."""
        assert_distinct_paths(src, dst, "복사")
        if mods_link._is_link(dst):
            raise ValueError("복구할 자리에 바로 가기가 있어요.")
        dst = dst.resolve()
        new = dst.with_name(f".{dst.name}.tmp.{os.getpid()}.{time.time_ns()}")
        prev = self._previous_path(dst)
        try:
            shutil.copyfile(src, new)
            if new.stat().st_size != src.stat().st_size:
                raise OSError(f"복사한 크기가 달라요: {dst.name}")
            expected = self.verified.get(dst)
            if expected and sha256_file(new) != expected:
                raise OSError(f"복사 도중 원본 내용이 달라져 바꾸지 않았어요: {dst.name}")
            if not self._known(dst):
                had = dst.is_file()
                if had:
                    self._keep(dst, prev)
                self._done.append((dst, prev if had else None))
            mods_link.replace_owned(new, dst)
        finally:
            mods_link.unlink_owned(new)

    def rollback(self) -> list[str]:
        failed: list[str] = []
        for dst, prev in reversed(self._done):
            try:
                if dst in self.restored_files and dst.is_file() and sha256_file(dst) != self.restored_files[dst]:
                    raise OSError(f"다른 프로그램이 변경한 파일과 이전 사본을 그대로 뒀어요: {dst.name}")
                if prev is None:
                    mods_link.unlink_owned(dst)
                else:
                    if not prev.is_file() or mods_link._is_link(prev):
                        raise FileNotFoundError(f"되돌릴 이전 사본을 찾지 못했어요: {prev.name}")
                    if dst.is_file() and os.path.samefile(prev, dst):  # 아직 안 바뀐 파일이에요
                        mods_link.unlink_owned(prev)
                        continue
                    mods_link.replace_owned(prev, dst)
                print(f"  -> 되돌림: {dst.name}", file=sys.stderr)
            except OSError as exc:
                with contextlib.suppress(OSError):  # 막혔어도 내용이 처음 그대로면 되돌릴 것이 없어요
                    if prev is not None and not mods_link._is_link(prev) and not mods_link._is_link(dst) and filecmp.cmp(prev, dst, shallow=False):
                        mods_link.unlink_owned(prev)
                        continue
                failed.append(dst.name)
                print(f"  [WARN] 되돌리기 실패: {dst.name} ({exc})", file=sys.stderr)
        self._done.clear()
        self.restored_files.clear()
        self.verified.clear()
        return failed

    def commit(self, *, retry: bool = False) -> None:
        # 뒤 파일을 복사하는 사이에 앞 파일만 바뀌어도 이전 사본을 먼저 거두면 안 돼요.
        try:
            for dst, expected in (self.verified | self.restored_files).items():
                if mods_link._is_link(dst) or not dst.is_file() or sha256_file(dst) != expected:
                    raise RuntimeError(f"복구 중 {dst.name}이 다시 바뀌었어요. 다른 창을 닫고 원본을 확인해 주세요.")
            if retry:
                self.finish_retry()
        except (RuntimeError, OSError):
            self.commit_failures = self.rollback()
            raise
        for _, prev in self._done:
            if prev is not None:
                try:
                    mods_link.unlink_owned(prev)
                except OSError:
                    pass
        self._done.clear()
        self.restored_files.clear()
        self.verified.clear()

    def finish_retry(self) -> None:
        """재시도로 원본과 맞아진 파일의 사본만 걷어요. 끝까지 확인하지 못했으면 보존해요."""
        active = {prev for _, prev in self._done if prev is not None}
        cleanup: list[tuple[Path, Path]] = []
        for dst, expected in self.verified.items():
            old = dst.with_name(dst.name + self.SUFFIX)
            previous = [old] if old.is_file() else []
            temp = re.compile(r"\." + re.escape(dst.name) + "(?:" + re.escape(self.SUFFIX) + r")?\.tmp\.\d+\.\d+")
            previous += [fp for fp in dst.parent.iterdir() if temp.fullmatch(fp.name) and fp.is_file()]
            if not previous:
                continue
            if not dst.is_file() or mods_link._is_link(dst) or sha256_file(dst) != expected:
                raise OSError(f"다시 확인하는 동안 {dst.name}의 내용이 달라졌어요. 이전 사본을 남겼어요.")
            cleanup.extend((fp, dst) for fp in previous if fp not in active)
        # 뒤 파일이 잠겨 되돌릴 때 앞 사본도 복원할 수 있게, 마지막 한 개를 제외하고 이름을 하나 더 지켜요.
        guards: list[tuple[Path, Path]] = []
        try:
            for fp, dst in cleanup[:-1]:
                if mods_link._is_link(fp):
                    raise OSError(f"이전 사본이 바로 가기로 바뀌었어요: {fp.name}")
                guard = dst.with_name(f".{dst.name}{self.SUFFIX}.tmp.{os.getpid()}.{time.time_ns()}")
                if guard.exists() or mods_link._is_link(guard):
                    raise OSError(f"다시 확인할 사본이 이미 있어요: {guard.name}")
                self._keep(fp, guard)
                guards.append((fp, guard))
            for fp, _ in cleanup:
                mods_link.unlink_owned(fp)
        except BaseException:
            for fp, guard in reversed(guards):
                try:
                    if not (mods_link._is_link(fp) or fp.exists()):
                        os.rename(guard, fp)
                    elif not mods_link._is_link(fp) and filecmp.cmp(fp, guard, shallow=False):
                        mods_link.unlink_owned(guard)
                except OSError as exc:
                    print(f"  [WARN] 다시 확인할 사본이 있어요: {guard} ({exc})", file=sys.stderr)
            raise
        for _, guard in guards:
            try:
                mods_link.unlink_owned(guard)
            except OSError as exc:
                print(f"  [WARN] 원본은 복구했지만 정리하지 못한 사본이 있어요: {guard} ({exc})", file=sys.stderr)


def read_steam_buildid(game_dir: Path, appid: int) -> str | None:
    """지금 설치된 Steam 빌드 번호. 알 수 없으면 None."""
    if appid <= 0:
        return None
    try:
        acf = game_dir.resolve().parent.parent / f"appmanifest_{appid}.acf"
        if not acf.is_file():
            return None
        m = re.search(r'"buildid"\s+"(\d+)"', acf.read_text(encoding="utf-8", errors="ignore"))
        return m.group(1) if m else None
    except OSError:
        return None


def _build_changed_message(manifest: dict, game_dir: Path) -> str | None:
    """백업을 뜬 뒤 게임이 업데이트됐으면 안내문을 돌려줘요. 옛 파일로 새 게임을 덮으면 게임이 깨져요."""
    backup_build = mods_link.recorded_build(manifest)
    # 이 복구기는 두칠 전용이에요. 옛 기록에 다른 앱 번호가 남아도 다른 게임과 대조하지 않아요.
    game_build = read_steam_buildid(game_dir, mods_link.STEAM_APPID)
    if game_build is None or backup_build == game_build:
        return None
    if not backup_build:
        return ("백업한 게임 판을 알 수 없어서 지금 파일을 덮지 않았어요. "
                "Steam에서 게임 파일 무결성 검사를 마친 뒤 설치기로 원본을 확인해 주세요.")
    return (
        f"백업한 뒤에 게임이 업데이트됐어요(백업 빌드 {backup_build} / 지금 빌드 {game_build}).\n"
        "  옛 파일을 덮으면 게임이 깨질 수 있어서 아무것도 바꾸지 않았어요.\n"
        "  원본으로 되돌리려면 Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → "
        "「게임 파일 무결성 검사」를 실행해 주세요."
    )


def blocked_message(exc: BaseException, failed: list[str]) -> str:
    """되돌리다 막혔을 때의 안내. 무엇이 막혔고, 게임이 지금 어떤 상태이고, 무엇을 하면 되는지."""
    name = Path(str(getattr(exc, "filename2", None) or getattr(exc, "filename", None) or "")).name
    why = f"「{name}」 파일을 바꿀 수 없어서" if name else "파일을 바꾸다 막혀서"
    if failed:
        return (
            f"[ERROR] {why} 멈췄는데, 이 파일은 제자리로 돌리지 못했어요: {', '.join(failed)}\n"
            "  컴퓨터를 다시 켠 뒤 restore.bat 을 한 번 더 누르거나, Steam 의 「게임 파일 무결성 검사」를 해 주세요.\n"
            f"  자세히: {exc}"
        )
    return (
        f"[ERROR] {why} 되돌리기를 멈췄어요. 게임은 누르기 전 그대로예요(반만 바뀌지 않았어요).\n"
        "  1. 게임(Touqi.exe)과 백신 · 탐색기 창처럼 게임 폴더를 쓰는 프로그램을 닫아 주세요.\n"
        "  2. restore.bat 을 다시 눌러 주세요. 계속 막히면 컴퓨터를 다시 켠 뒤 눌러 주세요.\n"
        f"  자세히: {exc}"
    )


def restore(
    backup_root: Path,
    game_dir: Path,
    apply: bool,
    force_version: bool = False,
    extra: dict[str, Path] | None = None,
    before_write: Callable[[], object] | None = None,
    txn: SwapTxn | None = None,
) -> int:
    """백업으로 되돌려요. `extra` 는 같이 되돌릴 모드의 원본(`{게임 안 경로: 원본}`), `before_write` 는 첫 파일을 바꾸기 직전에 불러요.

    도중에 막히면 이미 바꾼 파일까지 전부 이전 그대로 돌려놓아요. `txn` 을 주면 그 묶음에 담기만 하고,
    확정(commit)과 되돌리기(rollback)는 부른 쪽이 해요 — 엔진 · 글꼴 · 셰이더까지 한 묶음으로 바꾸려고요.
    """
    lock = mods_link.write_lock(game_dir, backup_root, backup_root / "mods") if apply and txn is None else contextlib.nullcontext()
    with lock:
        return _restore_checked(backup_root, game_dir, apply, force_version, extra, before_write, txn)


def _restore_checked(
    backup_root: Path, game_dir: Path, apply: bool, force_version: bool, extra: dict[str, Path] | None,
    before_write: Callable[[], object] | None, txn: SwapTxn | None,
) -> int:
    assert_distinct_paths(backup_root, game_dir, "backup/game")
    manifest_path = resolve_safe_rel(backup_root, "manifest.json", "manifest.json")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json을 찾을 수 없습니다: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    entries = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError("백업 목록이 비었거나 올바르지 않아요.")

    first_build = read_steam_buildid(game_dir, mods_link.STEAM_APPID) if apply else None
    changed_build = _build_changed_message(manifest, game_dir)
    if changed_build:
        if apply:  # 옛 게임의 파일로 새 게임을 덮는 일은 --force-version 으로도 하지 않아요
            raise RuntimeError(changed_build)
        print(f"[WARN] {changed_build}", file=sys.stderr)
    first_index = mods_link.filemap_signature(game_dir) if apply else None

    def check_game(expected_index: str | None) -> None:
        if first_build != read_steam_buildid(game_dir, mods_link.STEAM_APPID):
            raise RuntimeError("복구 중 게임 판을 확인할 수 없거나 판이 달라졌어요. Steam 업데이트를 확인해 주세요.")
        if expected_index != mods_link.filemap_signature(game_dir):
            raise RuntimeError("복구 중 게임 위치표가 달라졌어요. Steam 업데이트를 확인해 주세요.")

    # 1) 경로 안전성·자기 덮어쓰기 차단 및 백업 무결성 선검증
    resolved_pairs: list[tuple[dict, Path, Path]] = []
    destinations: set[str] = set()

    def check_pair(src: Path, rel: object) -> Path:
        dst = resolve_safe_rel(game_dir, rel, "game_rel_path")
        if not mods_link.is_game_target(dst.relative_to(game_dir)):
            raise ValueError("복구 목록에 게임 파일 외의 위치가 있어요. 저장 자료는 바꾸지 않아요.")
        key = str(dst.resolve()).casefold()
        if key in destinations:
            raise ValueError(f"같은 파일에 백업을 두 번 쓰려 해요: {rel}")
        if not src.is_file() or src.is_symlink():
            raise FileNotFoundError(f"백업 파일을 읽을 수 없어요: {src.name}")
        assert_distinct_paths(src, dst, "복구")
        destinations.add(key)
        return dst

    for entry in entries:
        if not isinstance(entry, dict) or type(entry.get("size")) is not int or not isinstance(entry.get("sha256"), str):
            raise ValueError("manifest.json 항목 형식이 올바르지 않습니다.")
        src = resolve_safe_rel(backup_root, entry.get("backup_rel_path"), "backup_rel_path")
        dst = check_pair(src, entry.get("game_rel_path"))
        if src.stat().st_size != entry["size"]:
            raise ValueError(f"백업 크기 불일치: {src.name}")
        if sha256_file(src) != entry["sha256"]:
            raise ValueError(f"백업 SHA-256 불일치: {src.name}")
        resolved_pairs.append((entry, src, dst))
    verified_mods: dict[tuple[str, Path], str] | None = None
    for rel, src in (extra or {}).items():
        if not isinstance(src, Path):
            raise ValueError("추가 백업 경로가 올바르지 않아요.")
        src_rel = src.absolute().relative_to(backup_root.absolute()).as_posix()
        src = resolve_safe_rel(backup_root, src_rel, "추가 백업")
        dst = check_pair(src, rel)
        size, digest = src.stat().st_size, sha256_file(src)
        if not size:
            raise ValueError(f"추가 백업이 비어 있어요: {src.name}")
        if src_rel.startswith("mods/"):
            if verified_mods is None:
                rows = mods_link._entries(backup_root / "mods") or []
                verified_mods = {(path, file): data["sha256"] for path, file, data in rows}
            if verified_mods.get((dst.relative_to(game_dir).as_posix(), src)) != digest:
                raise ValueError(f"모드 원본 목록과 실제 파일이 달라요: {src.name}")
        entry = {"name": Path(rel).name, "game_rel_path": rel, "size": size, "sha256": digest}
        resolved_pairs.append((entry, src, dst))
    print(f"[OK] 백업 무결성 검증 통과 ({len(entries)}개 파일)")
    # 위치표(filemap.bin)는 맨 마지막이에요
    resolved_pairs.sort(key=lambda item: item[2].name.casefold() == "filemap.bin")

    if apply:
        try:
            running = is_touqi_running()
        except RuntimeError as exc:
            if not force_version:
                print(f"[ERROR] {exc} --force-version으로 무시하고 진행할 수 있습니다.", file=sys.stderr)
                return 1
            print(f"[WARN] {exc} (--force-version으로 계속 진행)", file=sys.stderr)
            running = False
        if running:
            print("[ERROR] Touqi.exe가 현재 실행 중입니다. 게임을 완전히 종료한 뒤 다시 실행해 주세요.", file=sys.stderr)
            return 1

    # 2) 게임 폴더 대조 및 복구
    if apply:
        changed_build = _build_changed_message(manifest, game_dir)
        if changed_build:
            raise RuntimeError(changed_build)
        if first_index != mods_link.filemap_signature(game_dir):
            raise RuntimeError("복구를 준비하는 동안 게임 위치표가 달라졌어요. Steam 업데이트가 끝난 뒤 다시 실행해 주세요.")
    if apply and before_write is not None:
        before_write()
    changed = 0
    group = txn or SwapTxn()
    try:
        if apply:
            check_game(first_index)
            # 처음부터 원본과 같은 파일도 마지막 단계에서 다시 확인해요.
            group.verified.update((dst.resolve(), entry["sha256"]) for entry, _, dst in resolved_pairs)
        for entry, src, dst in resolved_pairs:
            rel = str(entry["game_rel_path"])
            if not dst.is_file():
                status = "MISSING"
            elif dst.stat().st_size == entry["size"] and sha256_file(dst) == entry["sha256"]:
                status = "UNCHANGED"
            else:
                status = "DIFF"
            print(f"  {rel}: {status}")
            if status == "UNCHANGED":
                continue
            changed += 1
            if apply:
                check_game(first_index)
                dst.parent.mkdir(parents=True, exist_ok=True)
                group.swap_in(src, dst)
                group.restored_files[dst.resolve()] = entry["sha256"]
                if dst.name.casefold() == "filemap.bin":
                    first_index = entry["sha256"]
                check_game(first_index)
                if sha256_file(dst) != entry["sha256"]:
                    raise IOError(f"복구 후 SHA-256 불일치: {rel}")
                print("    -> RESTORED & VERIFIED")
        if apply:
            check_game(first_index)
    except BaseException as exc:
        if txn is not None:
            raise  # 묶음을 쥔 쪽이 엔진 · 글꼴까지 함께 되돌려요
        failed = group.rollback()
        if isinstance(exc, OSError):
            print(blocked_message(exc, failed), file=sys.stderr)
            return 1
        raise
    if txn is None:
        group.commit()

    if not apply:
        print(f"[DRY-RUN] 변경 없음 (복구 필요 파일: {changed}개). 실제 복구는 --apply를 지정하세요.")
    elif txn is None:
        print(f"[DONE] 총 {changed}개 파일 원본 복구 완료.")
    else:
        print(f"[확인] 원본 파일 {changed}개를 바꿨어요. 최종 대조를 기다려요.")
    return 0


def _restore_all(args: argparse.Namespace, txn: SwapTxn, before_write: Callable[[], object] | None = None) -> int:
    """목록에 없는 옛 글꼴·셰이더만 보태고, 모두 확인한 뒤 첫 파일을 바꿔요."""
    listed = mods_link.main_targets(args.backup_dir)
    extra = {}
    for rel, find in (("Asset/font/msyh.ttc", find_msyh_backup), ("Asset/shader/bitmap.cmgl", find_bitmap_shader_backup)):
        if rel.casefold() not in listed and (fp := find(args.backup_dir)) is not None:
            if rel == "Asset/font/msyh.ttc":
                expected = mods_link.EXPECTED_MSYH_SHA256
            else:
                from patch_bitmap_shader import ORIGINAL_SHA256

                expected = ORIGINAL_SHA256
            if sha256_file(fp) != expected:
                other = fp.name if fp.parent != args.backup_dir else "original/" + fp.name
                alternate = resolve_safe_rel(args.backup_dir, other, "이전 원본")
                if not alternate.is_file() or sha256_file(alternate) != expected:
                    raise ValueError(f"별도 보관한 {fp.name}이 원본과 달라서 복구를 시작하지 않았어요.")
                fp = alternate
            extra[rel] = fp
    return restore(args.backup_dir, args.game_dir, apply=args.apply, force_version=args.force_version,
                   extra=extra, before_write=before_write, txn=txn)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 원본 파일 검증 및 복구")
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=work / "backups",
        help="manifest.json이 있는 백업 루트 (기본: backups)",
    )
    parser.add_argument("--game-dir", type=Path, required=True, help="스팀 게임 폴더")
    parser.add_argument("--dry-run", action="store_true", help="비교만 수행 (기본값)")
    parser.add_argument("--apply", action="store_true", help="실제로 원본 파일 복사")
    parser.add_argument("--force-version", action="store_true", help="tasklist 조회 실패 등 경고 시에도 강제 진행")
    args = parser.parse_args()
    if args.apply and args.dry_run:
        parser.error("--apply와 --dry-run은 함께 쓸 수 없습니다.")
    try:
        lock = mods_link.write_lock(args.game_dir, args.backup_dir, args.backup_dir / "mods") if args.apply else contextlib.nullcontext()
        with lock:
            return _execute(args)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


def _execute(args: argparse.Namespace) -> int:
    txn = SwapTxn()
    started = False
    resuming = args.apply and mods_link.pending_restore(args.backup_dir)

    def start() -> None:
        nonlocal started
        started = not mods_link.begin(args.backup_dir, "restore", keep_previous=True)

    try:
        rc = _restore_all(args, txn, start)
        if rc == 0:
            txn.commit(retry=resuming)
    except (ValueError, RuntimeError, OSError) as exc:
        touched = txn.active
        failed = txn.commit_failures or txn.rollback()
        if started and not failed:
            mods_link.finish(args.backup_dir, current_only=True)
        message = blocked_message(exc, failed) if failed or (touched and isinstance(exc, OSError)) else f"[ERROR] {exc}"
        if resuming and not failed:
            message = f"[ERROR] 이전 원복을 마치지 못했어요. 게임을 켜기 전에 다시 복구해 주세요. {exc}"
        print(message, file=sys.stderr)
        return 1
    except BaseException:
        txn.rollback()
        raise
    if rc != 0:
        txn.rollback()
        return rc
    if started or resuming:
        mods_link.finish(args.backup_dir, current_only=True)
    if args.apply:
        print("[DONE] 원본 복구와 최종 대조를 마쳤어요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
