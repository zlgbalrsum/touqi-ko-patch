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
import stat
import subprocess
import time
from pathlib import Path
from typing import Callable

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
    if na == nb or a.resolve() == b.resolve():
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
        if cur.is_symlink():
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
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"{label}에 허용되지 않은 경로 세그먼트가 있습니다: {rel_str}")
    root_real = os.path.normcase(os.path.realpath(root))
    cur = root
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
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
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class SwapTxn:
    """게임 파일 교체를 한 묶음으로 다뤄요.

    바꾸기 직전의 파일을 같은 폴더의 `.touqi-prev` 이름으로 옮겨 두고, 도중에 실패하면
    전부 되돌려요. 이미 패치된 게임을 업데이트하다 실패해도 옛 팩과 새 팩이 섞이지 않아요.
    """

    SUFFIX = ".touqi-prev"

    def __init__(self) -> None:
        self._done: list[tuple[Path, Path | None]] = []

    @property
    def active(self) -> bool:
        """하나라도 바꿨거나 바꾸려 했는지."""
        return bool(self._done)

    @staticmethod
    def _keep(dst: Path, prev: Path) -> None:
        """지금 파일을 `prev` 이름으로도 남겨요. 치우지 않으므로 언제 꺼져도 제자리 파일은 있어요."""
        for fp in (dst, prev):
            if fp.is_file() and not fp.stat().st_mode & stat.S_IWRITE:
                fp.chmod(fp.stat().st_mode | stat.S_IWRITE)
        os.rename(dst, dst)  # 다른 프로그램이 쥐고 있으면 여기서 막혀요. 이름을 하나 더 붙이기 전에 알아야 흔적이 안 남아요
        prev.unlink(missing_ok=True)
        try:
            os.link(dst, prev)
        except OSError:  # 하드 링크를 못 쓰는 드라이브(exFAT 등)
            SwapTxn._copy(dst, prev)

    @staticmethod
    def _copy(src: Path, prev: Path) -> None:
        """옆에 복사해요. 복사하다 막히면 반쪽짜리를 남기지 않아요."""
        try:
            shutil.copy2(src, prev)
        except BaseException:
            with contextlib.suppress(OSError):
                prev.unlink(missing_ok=True)
            raise

    def _known(self, path: Path) -> bool:
        """이번 묶음에서 이미 챙긴 파일인지. 두 번 바꿔도 맨 처음 내용으로 되돌아가야 해요."""
        return any(dst == path for dst, _ in self._done)

    def protect(self, path: Path) -> None:
        """다른 함수가 `path` 를 바꾸기 전에 지금 내용을 옆에 복사해 둬요."""
        if self._known(path):
            return
        if not path.is_file():
            self._done.append((path, None))
            return
        if not path.stat().st_mode & stat.S_IWRITE:  # 읽기 전용이면 되돌릴 때 막혀요
            path.chmod(path.stat().st_mode | stat.S_IWRITE)
        prev = path.with_name(path.name + self.SUFFIX)
        prev.unlink(missing_ok=True)
        self._copy(path, prev)
        self._done.append((path, prev))

    def swap_in(self, src: Path, dst: Path) -> None:
        """`src` 를 `dst` 자리에 넣어요. 새 파일을 먼저 다 복사한 뒤 이름만 바꿔요."""
        assert_distinct_paths(src, dst, "복사")
        new = dst.with_name(f".{dst.name}.tmp.{os.getpid()}.{time.time_ns()}")
        prev = dst.with_name(dst.name + self.SUFFIX)
        try:
            shutil.copyfile(src, new)
            if new.stat().st_size != src.stat().st_size:
                raise OSError(f"복사한 크기가 달라요: {dst.name}")
            if not self._known(dst):
                had = dst.is_file()
                if had:
                    self._keep(dst, prev)
                self._done.append((dst, prev if had else None))
            os.replace(new, dst)
        finally:
            new.unlink(missing_ok=True)

    def rollback(self) -> list[str]:
        failed: list[str] = []
        for dst, prev in reversed(self._done):
            try:
                if prev is None:
                    dst.unlink(missing_ok=True)
                elif prev.is_file():
                    if dst.is_file() and os.path.samefile(prev, dst):  # 아직 안 바뀐 파일이에요
                        prev.unlink()
                        continue
                    os.replace(prev, dst)
                print(f"  -> 되돌림: {dst.name}", file=sys.stderr)
            except OSError as exc:
                with contextlib.suppress(OSError):  # 막혔어도 내용이 처음 그대로면 되돌릴 것이 없어요
                    if prev is not None and filecmp.cmp(prev, dst, shallow=False):
                        prev.unlink()
                        continue
                failed.append(dst.name)
                print(f"  [WARN] 되돌리기 실패: {dst.name} ({exc})", file=sys.stderr)
        self._done.clear()
        return failed

    def commit(self) -> None:
        for _, prev in self._done:
            if prev is not None:
                try:
                    prev.unlink(missing_ok=True)
                except OSError:
                    pass
        self._done.clear()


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
    backup_build = str(manifest.get("buildid") or "").strip()
    try:
        game_build = read_steam_buildid(game_dir, int(manifest.get("steam_appid") or 0))
    except (TypeError, ValueError):
        return None
    if not backup_build or game_build is None or backup_build == game_build:
        return None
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
    assert_distinct_paths(backup_root, game_dir, "backup/game")
    manifest_path = resolve_safe_rel(backup_root, "manifest.json", "manifest.json")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest.json을 찾을 수 없습니다: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("files")
    if not isinstance(entries, list):
        raise ValueError("manifest.json files 형식이 올바르지 않습니다.")

    changed_build = _build_changed_message(manifest, game_dir)
    if changed_build:
        if apply:  # 옛 게임의 파일로 새 게임을 덮는 일은 --force-version 으로도 하지 않아요
            raise RuntimeError(changed_build)
        print(f"[WARN] {changed_build}", file=sys.stderr)

    # 1) 경로 안전성·자기 덮어쓰기 차단 및 백업 무결성 선검증
    resolved_pairs: list[tuple[dict, Path, Path]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("manifest.json 항목 형식이 올바르지 않습니다.")
        src = resolve_safe_rel(backup_root, entry.get("backup_rel_path"), "backup_rel_path")
        dst = resolve_safe_rel(game_dir, entry.get("game_rel_path"), "game_rel_path")
        assert_distinct_paths(src, dst, str(entry.get("name") or "restore"))
        if not src.is_file() or src.is_symlink():
            raise FileNotFoundError(f"백업 파일 누락: {entry.get('backup_rel_path')}")
        if src.stat().st_size != entry["size"]:
            raise ValueError(f"백업 크기 불일치: {entry['name']}")
        if sha256_file(src) != entry["sha256"]:
            raise ValueError(f"백업 SHA-256 불일치: {entry['name']}")
        resolved_pairs.append((entry, src, dst))
    print(f"[OK] 백업 무결성 검증 통과 ({len(resolved_pairs)}개 파일)")
    for rel, src in (extra or {}).items():
        entry = {"name": Path(rel).name, "game_rel_path": rel, "size": src.stat().st_size, "sha256": sha256_file(src)}
        resolved_pairs.append((entry, src, resolve_safe_rel(game_dir, rel, "game_rel_path")))
    # 위치표(filemap.bin)는 맨 마지막이에요
    resolved_pairs.sort(key=lambda item: str(item[0]["game_rel_path"]).endswith("filemap.bin"))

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
    if apply and before_write is not None:
        before_write()
    changed = 0
    group = txn or SwapTxn()
    try:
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
                dst.parent.mkdir(parents=True, exist_ok=True)
                group.swap_in(src, dst)
                if sha256_file(dst) != entry["sha256"]:
                    raise IOError(f"복구 후 SHA-256 불일치: {rel}")
                print("    -> RESTORED & VERIFIED")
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
    else:
        print(f"[DONE] 총 {changed}개 파일 원본 복구 완료.")
    return 0


def _restore_single(src: Path, backup_root: Path, game_dir: Path, rel: str, apply: bool, txn: SwapTxn) -> None:
    """manifest.json에 없는 파일 하나(폰트·셰이더)를 백업에서 복구합니다."""
    dst = resolve_safe_rel(game_dir, rel, f"{Path(rel).name} 대상")
    assert_distinct_paths(src, dst, Path(rel).name)
    want = sha256_file(src)
    if dst.is_file() and sha256_file(dst) == want:
        print(f"  {rel}: UNCHANGED")
        return
    print(f"  {rel}: {'DIFF' if dst.is_file() else 'MISSING'}")
    if not apply:
        print(f"[DRY-RUN] {rel} 복구 예정 (변경 없음)")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    txn.swap_in(src, dst)
    if sha256_file(dst) != want:
        raise IOError(f"{rel} 복구 후 SHA-256 검증 실패")
    print(f"    -> RESTORED & VERIFIED ({src.relative_to(backup_root).as_posix()})")


def _restore_all(args: argparse.Namespace, txn: SwapTxn) -> int:
    rc = restore(args.backup_dir, args.game_dir, apply=args.apply, force_version=args.force_version, txn=txn)
    if rc != 0:
        return rc
    msyh_bk = find_msyh_backup(args.backup_dir)
    if msyh_bk is not None:
        _restore_single(msyh_bk, args.backup_dir, args.game_dir, "Asset/font/msyh.ttc", args.apply, txn)

    # manifest.json에 bitmap.cmgl이 없는 백업 폴더(배포 ZIP backup/)를 위한 폴백 복구
    manifest_has_shader = False
    try:
        mf_path = resolve_safe_rel(args.backup_dir, "manifest.json", "manifest.json")
        if mf_path.is_file():
            mf_obj = json.loads(mf_path.read_text(encoding="utf-8"))
            manifest_has_shader = any(
                isinstance(e, dict) and str(e.get("game_rel_path") or "").replace("\\", "/") == "Asset/shader/bitmap.cmgl"
                for e in (mf_obj.get("files") or [])
            )
    except (ValueError, OSError, json.JSONDecodeError):
        manifest_has_shader = False
    if not manifest_has_shader:
        shader_bk = find_bitmap_shader_backup(args.backup_dir)
        if shader_bk is not None:
            _restore_single(shader_bk, args.backup_dir, args.game_dir, "Asset/shader/bitmap.cmgl", args.apply, txn)
    return 0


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
    txn = SwapTxn()
    try:
        rc = _restore_all(args, txn)
    except (ValueError, RuntimeError, OSError) as exc:
        touched = txn.active
        failed = txn.rollback()
        message = blocked_message(exc, failed) if touched and isinstance(exc, OSError) else f"[ERROR] {exc}"
        print(message, file=sys.stderr)
        return 1
    except BaseException:
        txn.rollback()
        raise
    if rc != 0:
        txn.rollback()
        return rc
    txn.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
