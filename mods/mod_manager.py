"""《두칠(頭七)》 통합 모드 매니저 (CLI + 라이브러리).

한패(`hanja`/`pinyin`) 위에 QoL · 폰트 프리셋 · 테마 스킨 · 셰이더를
안전하게 계층 합성하고, 실패 시 자동 롤백하며, 순정 한패(ko) 또는 중국어 원작(original)으로
언제든 깨끗하게 복구합니다.

사용 예:
  python -B mod_manager.py status
  python -B mod_manager.py preview --theme meok --timeout-mult 2.0
  python -B mod_manager.py apply --theme meok --font serif --timeout-mult 2.0 --caution-hints --puzzle-moves --calm-events soft
  python -B mod_manager.py restore --target ko
  python -B mod_manager.py restore --target original
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import contextlib
import contextvars
import datetime
import functools
import hashlib
import importlib
import importlib.util
import inspect
import json
import math
import os
import re
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

MODS_DIR = Path(__file__).resolve().parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

import ko_patch  # noqa: E402
from ingame import settings  # noqa: E402
from safe_io import (  # noqa: E402
    atomic_copy2 as _atomic_copy2,
    atomic_write_bytes as _atomic_write_bytes,
    check_child,
    copy_writable,
    is_same_path,
    keep_copy,
    lock_folders,
    remove_file,
    replace_file,
)

# 한패 자료의 자리는 전부 ko_patch 한 곳에서 정해요
_env_path = ko_patch.env_path
discover_touqi_dir = ko_patch.discover_touqi_dir
_touqi_tools_dir = ko_patch.tools_dir
_touqi_backups_dir = ko_patch.backups_dir
_touqi_translations_dir = ko_patch.translations_dir
_touqi_images_dir = ko_patch.images_dir
_touqi_pixel_font_dir = ko_patch.pixel_font_dir

TOUQI_DIR = discover_touqi_dir()
TOUQI_TOOLS_DIR = _touqi_tools_dir(TOUQI_DIR)
TOUQI_BACKUPS_DIR = _touqi_backups_dir(TOUQI_DIR)
TOUQI_ORIG_DIR = TOUQI_BACKUPS_DIR / "original"

MOD_BACKUPS_DIR = ko_patch.mod_state_dir(TOUQI_DIR)
MOD_ORIG_DIR = MOD_BACKUPS_DIR / "original"
MOD_MANIFEST_PATH = MOD_BACKUPS_DIR / "manifest.json"
ACTIVE_MODS_PATH = MOD_BACKUPS_DIR / "active-mods.json"
CACHE_DIR = MODS_DIR / "cache"

GAME_FOLDER_NAME = "\u982d\u4e03"
DEFAULT_STEAM_GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common") / GAME_FOLDER_NAME
ko_patch.ensure_tools_on_path(TOUQI_DIR)
try:
    from mods_link import EXPECTED_MSYH_SHA256, STEAM_APPID  # type: ignore
except ImportError:  # 공용 원본이 없는 v1.1.x 설치기 옆에 모드팩만 둔 옛 배치예요.
    STEAM_APPID = 3686930
    EXPECTED_MSYH_SHA256 = "d79c55e68b1131eea0cc1c47be4f572d964f28c682e143db2ad09c1e4cb07a3f"

# 고를 수 있는 스킨의 원본은 mods/ingame/palettes.json(판) · options/10-skin.json(옛 이름)이에요
VALID_THEMES: tuple[str, ...] = tuple(p["id"] for p in settings.palettes()["palettes"] if p["status"] == "ready")
DEFAULT_THEME = settings.default_cfg()["theme"]  # 처음 고르는 스킨 = 게임 안의 처음 값(원작). 설정 화면 · 명령 · 적용 함수가 모두 이것을 봐요
THEME_ALIASES: dict[str, str] = {t: t for t in VALID_THEMES} | next(
    o["aliases"] for o in settings.schema()["options"] if o["key"] == "theme"
)
VALID_CALM_MODES: tuple[str, ...] = ("off", "soft", "zero")
VALID_TEXT_OUTLINE_MODES: tuple[str, ...] = ("off", "standard", "strong")
VALID_FONT_PRESETS: tuple[str, ...] = ("pixel", "gothic", "serif", "phone")
VALID_NAME_MODES: tuple[str, ...] = ("hanja", "pinyin")
VALID_CUTE_AUDIO: tuple[str, ...] = ("off", "mute_horror")


def build_ingame_default_cfg(
    *,
    theme: str,
    replace_eyes: bool,
    horror_calm: str,
    timeout_mult: float,
    caution_hints: bool,
    puzzle_moves: bool,
    text_outline_mode: str,
    cute_audio: str = "off",
) -> dict[str, Any]:
    """인게임 `[모드 설정]` 런타임 초기값(`default_cfg`) 딕셔너리를 구성합니다."""
    if not math.isfinite(timeout_mult):
        raise ValueError(f"timeout_mult는 유한한 숫자여야 합니다: {timeout_mult}")
    if timeout_mult <= 0:
        qte_mult = 0
    else:
        qte_mult = min(3, max(1, int(round(timeout_mult))))
    return {
        "theme": theme,
        "shape": settings.SKIN["shape"] if theme == settings.SKIN["theme"] else "original",
        "replaceEyes": bool(replace_eyes),
        "horrorCalm": horror_calm,
        "qteMult": qte_mult,
        "cautionHints": bool(caution_hints),
        "puzzleMoves": bool(puzzle_moves),
        "textOutline": text_outline_mode,
        "cuteAudio": cute_audio,
    }


def normalize_theme(theme: str | None) -> str:
    raw = str(theme or "original").strip().lower()
    if raw not in THEME_ALIASES:
        raise ValueError(f"지원하지 않는 테마입니다: {theme!r} (허용: {', '.join(VALID_THEMES)})")
    return THEME_ALIASES[raw]


def normalize_text_outline(val: str | bool | None) -> str:
    if isinstance(val, bool):
        return "standard" if val else "off"
    raw = str(val if val is not None else "standard").strip().lower()
    if raw in ("true", "1", "on", "yes"):
        return "standard"
    if raw in ("false", "0", "no"):
        return "off"
    if raw not in VALID_TEXT_OUTLINE_MODES:
        raise ValueError(
            f"지원하지 않는 글자 외곽선 모드입니다: {val!r} (허용: {', '.join(VALID_TEXT_OUTLINE_MODES)})"
        )
    return raw
ALL_DATA_PACKS: tuple[str, ...] = (
    "filemap.bin",
    "data00.bin",
    "data01.bin",
    "data02.bin",
    "data03.bin",
    "data04.bin",
    "data05.bin",
)

LogFn = Callable[[str], None]

_SWAP_JOURNAL_PREFIX = ".touqi-swap."
_SWAP_LEFTOVER_RE = re.compile(r"^\.(?P<name>.+)\.(?P<kind>new|prev|tmp)\.(?P<tag>\d+\.\d+)$")
_PACK_TARGETS = frozenset(f"Asset/data/{name}" for name in ALL_DATA_PACKS)


def _is_game_target(rel: str) -> bool:
    """설치 기록과 원복이 공통으로 쓰는 게임 파일 범위예요. 저장 자료는 포함하지 않아요."""
    link = _mods_link()
    if hasattr(link, "is_game_target"):
        return link.is_game_target(rel)
    # 설치기와 모드팩을 따로 받은 옛 판에서는 공용 도구가 없을 수 있어요.
    if any(not part or part.endswith((".", " ")) or ":" in part for part in rel.split("/")):
        return False
    return (rel in _PACK_TARGETS or rel in ("Asset/font/msyh.ttc", "Asset/font/msyi.ttf", "Asset/script/engine.cg")
            or rel.startswith("Asset/shader/") and rel.endswith(".cmgl"))

STEAM_VERIFY_HELP = ko_patch.STEAM_VERIFY


def _ensure_import_paths(touqi_dir: Path = TOUQI_DIR) -> None:
    mods_str = str(MODS_DIR.resolve())
    if mods_str not in sys.path:
        sys.path.insert(0, mods_str)
    ko_patch.ensure_tools_on_path(touqi_dir)


def _mods_link() -> Any | None:
    """설치기와 같이 쓰는 도구(`mods_link.py`). 옛 한패(v1.1.x) 옆에 두고 쓰는 배치에는 없어요."""
    _ensure_import_paths()
    try:
        import mods_link  # type: ignore
    except ImportError:
        return None
    return mods_link if hasattr(mods_link, "write_lock") else None


def adopt_old_state(log: LogFn = print, game_dir: Path | str | None = None) -> None:
    """따로 받아 쓰던 모드팩(v1.0.x)의 백업 · 기록을 이어받아요. 이미 있으면 아무 일도 안 해요."""
    link = _mods_link()
    if link is None or (MOD_BACKUPS_DIR / "manifest.json").exists() or not (MOD_BACKUPS_DIR.parent / "manifest.json").is_file():
        return
    game_dir = discover_steam_game_dir(game_dir)
    try:
        with _game_write_lock(MOD_BACKUPS_DIR, game_dir):
            link.adopt_old_state(MOD_BACKUPS_DIR, game_dir, log)
    except (RuntimeError, OSError) as exc:  # 못 이어받아도 창은 열어요. 적용할 때 다시 확인해요
        log(f"[안내] 예전 모드팩의 백업을 아직 이어받지 못했어요: {exc}")


def _require_touqi_dir(touqi_dir: Path) -> None:
    """한글패치 폴더(도구 `pack.py` 포함)가 없으면 해결 방법을 담은 오류를 냅니다.

    이 검사가 없으면 `No module named 'apply_translations'` 같은 알아보기 힘든 오류로 끝나요.
    """
    message = ko_patch.problem(touqi_dir)
    if message:
        raise FileNotFoundError(message)


def _load_json_object(path: Path, label: str) -> dict[str, Any]:
    """JSON 객체 파일을 읽습니다(BOM 허용). 깨졌거나 객체가 아니면 파일 경로가 담긴 `RuntimeError`."""
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"{label} 파일을 읽을 수 없습니다(손상되었을 수 있어요): {path} ({exc})") from exc
    if not isinstance(obj, dict):
        raise RuntimeError(f"{label} 파일 형식이 올바르지 않습니다(JSON 객체가 아님): {path}")
    return obj


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _atomic_write_json(path: Path, payload: Any) -> None:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(path, raw)


class _PackSwap:
    """여러 파일을 「전부 바꾸거나, 전부 이전 그대로」로 교체합니다.

    `filemap.bin`과 `dataNN.bin`은 서로 짝이 맞아야 하므로 일부만 바뀐 상태로 남으면 게임이 깨져요.
      1. `stage()`: 새 파일을 대상과 같은 폴더(같은 볼륨)의 임시 이름으로 전부 복사합니다.
         여기서 실패(디스크 부족 등)하면 살아 있는 파일은 하나도 건드리지 않은 상태예요.
      2. `swap()`: 이전 파일을 옆 이름으로도 남겨 두고, 이름 바꾸기로 새 파일을 덮어 올립니다. `filemap.bin`은 맨 마지막이에요.
      3. `commit()`: 치워 둔 이전 파일을 지웁니다. / `rollback()`: 이전 파일을 제자리로 되돌립니다.

    `root`(게임 폴더)를 주면 교체하는 동안 `Asset/data/.touqi-swap.*.json` 기록을 남겨요. 도중에 전원이 꺼지면
    다음 실행의 `recover_interrupted_swap()`이 그 기록을 보고 이전 파일을 되돌립니다. 기록이 없으면 끝난 교체예요.
    """

    def __init__(self, root: Path | None = None) -> None:
        self._tag = f"{os.getpid()}.{time.time_ns()}"
        self._root = root
        self._journal = root / "Asset" / "data" / f"{_SWAP_JOURNAL_PREFIX}{self._tag}.json" if root else None
        self._staged: list[tuple[Path, Path]] = []  # (임시 새 파일, 대상)
        self._swapped: list[tuple[Path, Path | None]] = []  # (대상, 치워 둔 이전 파일 또는 None)
        self.failed: list[tuple[Path, str]] = []  # rollback()이 못 되돌린 (대상, 까닭)

    def stage(self, plan: list[tuple[Path, Path]]) -> None:
        destinations = {os.path.normcase(os.path.realpath(dst)) for _, dst in self._staged}
        for src, dst in plan:
            if self._root is not None:
                check_child(self._root, dst)
            if is_same_path(src, dst):
                raise ValueError(f"원본과 대상 경로가 같습니다(자기 덮어쓰기 차단): {dst}")
            key = os.path.normcase(os.path.realpath(dst))
            if key in destinations:
                raise ValueError(f"같은 파일을 한 번에 두 번 교체할 수 없어요: {dst}")
            destinations.add(key)
        for src, dst in plan:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.parent / f".{dst.name}.new.{self._tag}"
            self._staged.append((tmp, dst))
            copy_writable(src, tmp)

    def _write_journal(self) -> None:
        if self._journal is None or self._root is None:
            return
        filemap = self._root / "Asset" / "data" / "filemap.bin"
        files = []
        for tmp, dst in self._staged:
            st = tmp.stat()
            files.append(
                {
                    "path": dst.relative_to(self._root).as_posix(),
                    "size": st.st_size,
                    "mtime_ns": st.st_mtime_ns,
                    "existed": dst.exists(),
                }
            )
        before = _sha256_file(filemap) if filemap.is_file() else ""
        _atomic_write_json(self._journal, {"schema_version": 1, "files": files, "filemap_before": before})

    def protect(self, dst: Path) -> None:
        """바로 교체할 파일만 옆에 챙겨요. 처음 생긴 파일은 실패하면 다시 걷어요."""
        if dst.is_symlink():
            raise ValueError(f"바로 가기는 바꿀 수 없어요: {dst}")
        prev = None
        if dst.exists():
            prev = dst.parent / f".{dst.name}.prev.{self._tag}"
            keep_copy(dst, prev)
        self._swapped.append((dst, prev))

    def swap(self) -> None:
        self._staged.sort(key=lambda item: item[1].name == "filemap.bin")
        self._write_journal()
        while self._staged:
            tmp, dst = self._staged[0]
            prev: Path | None = None
            if dst.exists():
                prev = dst.parent / f".{dst.name}.prev.{self._tag}"
                keep_copy(dst, prev)
                self._swapped.append((dst, prev))
                replace_file(tmp, dst)
            else:
                replace_file(tmp, dst)
                self._swapped.append((dst, None))
            self._staged.pop(0)

    def rollback(self) -> list[str]:
        """이전 상태로 되돌리고, 되돌린 파일 이름 목록을 반환합니다.

        한 파일이 잠겨 있어도 나머지는 계속 되돌리고, 못 되돌린 것은 `failed`에 모아요.
        """
        restored: list[str] = []
        self.failed = []
        for dst, prev in reversed(self._swapped):
            try:
                if prev is not None:
                    replace_file(prev, dst)
                    remove_file(prev)  # 아직 안 바뀐 파일이면 두 이름이 같은 파일이라 남을 수 있어요
                elif not remove_file(dst):
                    raise OSError(f"새로 만든 파일을 지우지 못했어요: {dst}")
            except OSError as exc:
                self.failed.append((dst, str(exc)))
            else:
                restored.append(dst.name)
        self._swapped.clear()
        for tmp, _dst in self._staged:
            remove_file(tmp)
        self._staged.clear()
        if self._journal is not None and not self.failed:
            remove_file(self._journal)  # 못 되돌린 것이 있으면 남겨서 다음 실행이 마저 되돌리게 해요
        return restored

    def commit(self) -> None:
        if self._journal is not None and not remove_file(self._journal):
            # 지난 파일까지 잠긴 경우에도 확정한 교체를 다음 실행이 되돌리지 않도록 옆에 표시해요.
            try:
                _atomic_write_json(self._journal, {"schema_version": 1, "done": True, "files": []})
            except OSError:
                _atomic_write_bytes(self._journal.with_suffix(".done"), b'{"done":true}')
        # 이 순간부터 「끝난 교체」예요
        for _dst, prev in self._swapped:
            if prev is not None:
                remove_file(prev)
        self._swapped.clear()


def _report_rollback(swap: _PackSwap, emit: LogFn) -> None:
    """`swap`을 되돌리고 결과를 알립니다."""
    for name in swap.rollback():
        emit(f"  -> 롤백됨(이전 상태): {name}")
    if swap.failed:
        emit("  [경고] 다음 파일은 되돌리지 못했어요. 게임을 켜지 말아 주세요.")
        for dst, why in swap.failed:
            emit(f"    - {dst.name}: {why}")
        emit(
            "    게임 · Steam 을 닫고 이 도구를 다시 실행하면 남겨 둔 이전 파일로 마저 되돌려요. "
            "안 되면 Steam 「게임 파일 무결성 검사」를 돌려 주세요."
        )


def recover_interrupted_swap(game_dir: Path, log: LogFn) -> None:
    """지난 실행이 교체 도중 꺼져서 남긴 파일(`.이름.prev.*` · `.이름.new.*`)을 정리합니다.

    - 끝나지 않은 교체(기록 있음): 이전 파일을 제자리로 되돌려요. 그사이 Steam 이 게임 파일을
      다시 받았으면(새 파일과 크기 · 시각이 다르면) 덮지 않고 남은 이전 파일만 지워요.
      위치표(`filemap.bin`)가 교체 전과 달라졌을 때도 같아요.
    - 끝난 교체(기록 없음): 못 지운 이전 파일을 지워요. 제자리가 비어 있을 때만 되돌려요.
    """
    game_dir = Path(game_dir)
    asset = game_dir / "Asset"
    folders = [asset / "data", asset / "script", asset / "font", asset / "shader"]
    for folder in folders:
        check_child(game_dir, folder)
    folders += [p for p in (asset / "shader").rglob("*") if p.is_dir()]
    prevs: dict[str, dict[Path, Path]] = {}  # 교체 번호 -> {대상: 이전 파일}
    junk: list[Path] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        check_child(game_dir, folder)
        for fp in folder.iterdir():
            m = _SWAP_LEFTOVER_RE.match(fp.name)
            if m is None or not fp.is_file() or fp.is_symlink():
                continue
            target = folder / m.group("name")
            if not _is_game_target(target.relative_to(game_dir).as_posix()):
                continue
            check_child(game_dir, target)
            if m.group("kind") == "prev":
                prevs.setdefault(m.group("tag"), {})[target] = fp
            else:
                junk.append(fp)

    restored: list[str] = []
    for journal in sorted((asset / "data").glob(f"{_SWAP_JOURNAL_PREFIX}*.json")):
        tag = journal.name[len(_SWAP_JOURNAL_PREFIX) : -len(".json")]
        if not re.fullmatch(r"\d+\.\d+", tag) or journal.is_symlink():
            continue
        mine = prevs.pop(tag, {})
        marker = journal.with_suffix(".done")
        try:
            confirmed = marker.is_file() and not marker.is_symlink() and _load_json_object(marker, "교체 완료 표시").get("done") is True
            record = {"done": True} if confirmed else _load_json_object(journal, "교체 기록")
        except RuntimeError as exc:
            raise RuntimeError(f"교체 기록을 보존했어요. {STEAM_VERIFY_HELP}를 확인해 주세요. {exc}") from exc
        if record.get("done") is True:
            junk += list(mine.values())
            if remove_file(journal) and confirmed:
                remove_file(marker)
            continue
        placed: dict[Path, dict[str, Any]] = {}
        if not isinstance(record.get("files"), list):
            raise RuntimeError(f"교체 기록에 파일 목록이 없어요. {STEAM_VERIFY_HELP}를 확인해 주세요.")
        for entry in record["files"]:
            if (not isinstance(entry, dict) or not isinstance(entry.get("path"), str)
                    or not _is_game_target(entry["path"]) or (game_dir / entry["path"]) in placed
                    or type(entry.get("size")) is not int or type(entry.get("mtime_ns")) is not int
                    or not isinstance(entry.get("existed"), bool)):
                raise RuntimeError(f"교체 기록에 잘못된 파일이 있어요. {STEAM_VERIFY_HELP}를 확인해 주세요.")
            dst = game_dir / entry["path"]
            check_child(game_dir, dst)
            placed[dst] = entry

        def is_ours(dst: Path) -> bool:
            st, entry = dst.stat(), placed.get(dst)
            return entry is not None and (st.st_size, st.st_mtime_ns) == (entry["size"], entry["mtime_ns"])

        def not_yet(dst: Path, prev: Path) -> bool:
            """이전 파일에 이름만 하나 더 붙인(또는 사본을 뜬) 참이라, 아직 새 파일로 안 바뀐 상태"""
            if not dst.is_file():
                return False
            a, b = dst.stat(), prev.stat()
            same = (a.st_size, a.st_mtime_ns) == (b.st_size, b.st_mtime_ns)
            return os.path.samestat(a, b) or (same and not is_ours(dst))

        # 위치표를 아직 안 바꿨는데 내용이 달라졌으면, 그사이 다른 것이 게임을 새로 깔았어요. 옛 팩을 덮으면 짝이 깨져요
        filemap = asset / "data" / "filemap.bin"
        before = str(record.get("filemap_before") or "")
        moved_on = bool(before) and filemap.is_file() and not is_ours(filemap) and _sha256_file(filemap) != before
        # 이전 파일은 교체가 다 끝난 뒤에만 지워요. 위치표까지 새것이고 이전 파일이 빠진 자리가 모두 새 파일이면,
        # 기록만 못 지운 「끝난 교체」예요. 남은 이전 파일 몇 개만 되돌리면 팩이 섞여요
        gone = [dst for dst, e in placed.items() if e["existed"] and dst not in mine]
        mapped = filemap not in placed or (filemap.is_file() and is_ours(filemap) and _sha256_file(filemap) != before)
        finished = bool(gone) and mapped and all(dst.is_file() and is_ours(dst) for dst in gone)

        for dst in [dst for dst, prev in mine.items() if not_yet(dst, prev)]:
            junk.append(mine.pop(dst))

        if moved_on or finished or any(dst.is_file() and not is_ours(dst) for dst in mine):
            junk.extend(mine.values())
        else:
            for dst, prev in mine.items():
                replace_file(prev, dst)
                restored.append(dst.name)
            for dst, entry in placed.items():
                if not entry["existed"] and dst.is_file() and is_ours(dst) and not remove_file(dst):
                    raise RuntimeError(f"{dst.name}이 잠겨 교체 기록을 남겼어요. 다른 창을 닫고 다시 시도해 주세요.")
        junk.append(journal)
    for mine in prevs.values():
        for dst, prev in mine.items():
            if dst.exists():
                junk.append(prev)
            else:
                replace_file(prev, dst)
                restored.append(dst.name)
    for fp in junk:
        remove_file(fp)
    if restored:
        log(f"[정리] 지난번에 도중에 끊긴 교체를 이전 상태로 되돌렸어요: {', '.join(sorted(restored))}")
    elif junk:
        log(f"[정리] 지난번에 남은 임시 파일 {len(junk)}개를 지웠어요.")


_WRITE_LOCK_GUARD = threading.Lock()
_WRITE_LOCK_STATE: dict[str, Any] = {"owner": None, "depth": 0, "held": None, "paths": set()}
_BUSY_MESSAGE = (
    "다른 모드 적용·복구 작업이 이미 진행 중이에요. 그 작업이 끝난 뒤 다시 실행해 주세요 "
    "(모드 설정 창이나 원복 창을 두 개 띄웠는지 확인해 주세요)."
)


@contextlib.contextmanager
def _game_write_lock(mod_backups_dir: Path, game_dir: Path | None = None) -> Iterator[None]:
    """게임 폴더에 쓰는 작업(적용·복구·한패 설치)이 프로세스·스레드를 넘어 한 번에 하나만 돌게 합니다.

    잠금은 열린 파일 핸들에 걸리므로 프로세스가 죽으면 운영체제가 풀어 줘요(남은 잠금 파일은 무해).
    같은 스레드 안에서 겹쳐 잡는 것(복구 → 적용)은 허용합니다.
    """
    me = threading.get_ident()
    st = _WRITE_LOCK_STATE
    folders = [Path(mod_backups_dir), *([Path(game_dir)] if game_dir else [])]
    paths = {os.path.normcase(os.path.realpath(f)) for f in folders}
    with _WRITE_LOCK_GUARD:
        if st["depth"] > 0:
            if st["owner"] != me or not paths.issubset(st["paths"]):
                raise RuntimeError(_BUSY_MESSAGE)
            st["depth"] += 1
        else:
            link = _mods_link()
            # 구판 도구가 섞이면 중단된 교체부터 재개해 옛 파일을 되살릴 수 있어요.
            if game_dir is not None and not all(callable(getattr(link, name, None)) for name in (
                "current_steam_build", "missing_steam_build_message",
            )):
                locations = (Path(os.path.abspath(game_dir)), Path(game_dir).resolve())
                if any(p.parent.name.casefold() == "common" and p.parent.parent.name.casefold() == "steamapps"
                       for p in locations):
                    raise RuntimeError("Steam 게임 판을 확인할 도구가 없거나 오래됐어요. "
                                       "백업 폴더를 보관하고 같은 판의 한패와 모드팩을 함께 풀어 주세요.")
            held = link.write_lock(*folders) if link is not None else lock_folders(*folders)
            held.__enter__()
            st.update(owner=me, depth=1, held=held, paths=paths)
    try:
        yield
    finally:
        with _WRITE_LOCK_GUARD:
            st["depth"] -= 1
            if st["depth"] <= 0:
                held = st["held"]
                st.update(owner=None, depth=0, held=None, paths=set())
                held.__exit__(None, None, None)


def _locked_when_writing(fn: Callable[..., Any]) -> Callable[..., Any]:
    """`dry_run`이 아닐 때만 `_game_write_lock`을 잡고 실행합니다(키워드 전용 함수용)."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("dry_run", False):
            return fn(*args, **kwargs)
        state_dir = Path(kwargs.get("mod_backups_dir") or MOD_BACKUPS_DIR)
        with _game_write_lock(state_dir, discover_steam_game_dir(kwargs.get("game_dir"))):
            return fn(*args, **kwargs)

    return wrapper


# 「모드만 빼기」가 부른 적용인지. 끊겼을 때 무엇을 마저 해야 하는지 적는 데 써요
_REMOVING: contextvars.ContextVar[str] = contextvars.ContextVar("removing", default="")


def _mark_begin(mod_backups_dir: Path, what: str) -> bool:
    """게임 파일을 바꾸기 직전에 `backup/in-progress.json` 을 남깁니다. 도중에 꺼지면 설치기가 이걸 보고 다시 깔아요.

    반환: 지난번 표시가 이미 남아 있었는지. 그때는 이번 작업을 되돌려도 표시를 지우지 않아요.
    """
    link = _mods_link()
    return bool(link and link.begin(Path(mod_backups_dir).parent, what))


def _mark_finish(mod_backups_dir: Path) -> None:
    link = _mods_link()
    if link is not None:
        link.finish(Path(mod_backups_dir).parent)


def _stop_if_running(touqi_dir: Path) -> None:
    if check_touqi_running(touqi_dir):
        raise RuntimeError("Touqi.exe가 현재 실행 중입니다. 게임을 완전히 종료한 뒤 다시 실행해 주세요.")


def _has_game_data(game_dir: Path) -> bool:
    """게임 폴더인지 봅니다. 교체 도중 꺼져 `filemap.bin`이 옆으로 치워진 상태도 게임 폴더로 쳐요."""
    data = game_dir / "Asset" / "data"
    return (data / "filemap.bin").is_file() or any(data.glob(".filemap.bin.prev.*"))


def discover_steam_game_dir(explicit: Path | str | None = None) -> Path | None:
    """Steam `頭七` 설치 폴더를 자동 탐지합니다.

    순서: 직접 지정 → 환경변수 `TOUQI_STEAM_DIR`(컴패니언과 공통) → 레지스트리 `SteamPath`와
    `libraryfolders.vdf`의 모든 라이브러리(다른 드라이브 포함) → 기본 설치 경로.
    """
    if explicit is not None:
        # 짧은 상대 경로면 두 단계 위의 appmanifest 를 못 찾아 빌드 검사가 꺼져요
        p = Path(os.path.abspath(explicit))
        return p if p.is_dir() else None

    candidates: list[Path] = []
    env_game = _env_path("TOUQI_STEAM_DIR")
    if env_game is not None:
        candidates.append(env_game)
        # 컴패니언처럼 `.../Asset/data`를 가리켜도 게임 폴더로 맞춰 줘요
        if env_game.name.lower() == "data" and env_game.parent.name.lower() == "asset":
            candidates.append(env_game.parent.parent)
    if sys.platform == "win32":
        try:
            import winreg

            for root_key, sub in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            ):
                try:
                    with winreg.OpenKey(root_key, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "SteamPath")
                        if val:
                            sp = Path(val)
                            candidates.append(sp / "steamapps" / "common" / GAME_FOLDER_NAME)
                            vdf = sp / "steamapps" / "libraryfolders.vdf"
                            if vdf.is_file():
                                txt = vdf.read_text(encoding="utf-8", errors="ignore")
                                for m in re.finditer(r'"path"\s+"([^"]+)"', txt):
                                    lib = Path(m.group(1).replace("\\\\", "\\"))
                                    candidates.append(lib / "steamapps" / "common" / GAME_FOLDER_NAME)
                except OSError:
                    continue
        except Exception:
            pass

    candidates.append(DEFAULT_STEAM_GAME)
    candidates.append(Path(r"C:\Program Files\Steam\steamapps\common") / GAME_FOLDER_NAME)
    for cand in candidates:
        if _has_game_data(cand):
            return cand
    return None


def read_steam_buildid(game_dir: Path | str, appid: int = STEAM_APPID) -> str | None:
    """게임 폴더 옆 `steamapps/appmanifest_<appid>.acf`에서 지금 설치된 Steam 빌드 번호를 읽습니다."""
    link = _mods_link()
    if hasattr(link, "current_steam_build"):
        return link.current_steam_build(Path(game_dir), appid)
    acf = Path(game_dir).resolve().parent.parent / f"appmanifest_{appid}.acf"
    try:
        txt = acf.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r'"buildid"\s+"(\d+)"', txt)
    return m.group(1) if m else None


def check_steam_build(
    game_dir: Path | str,
    touqi_dir: Path = TOUQI_DIR,
) -> tuple[bool | None, str | None, str | None]:
    """한패 원본 백업을 뜬 빌드와 지금 설치된 Steam 빌드가 같은지 확인합니다.

    반환: `(일치 여부 또는 None(확인 불가), 백업 빌드, 게임 빌드)`.
    Steam 업데이트로 원본이 바뀌었는데 옛 백업으로 팩을 다시 구우면 새 실행 파일에 옛 데이터가 깔려요.
    """
    backup_build: str | None = None
    mf_path = _touqi_backups_dir(Path(touqi_dir)) / "manifest.json"
    try:
        mf = json.loads(mf_path.read_text(encoding="utf-8-sig"))
        if isinstance(mf, dict):
            raw_build = str(mf.get("buildid") or mf.get("steam_buildid") or "").strip()
            backup_build = raw_build or None
    except (OSError, ValueError, TypeError):
        backup_build = None
    game_build = read_steam_buildid(game_dir, STEAM_APPID)
    if backup_build is None or game_build is None:
        return None, backup_build, game_build
    return backup_build == game_build, backup_build, game_build


def _filemap_signature(game_dir: Path) -> str | None:
    link = _mods_link()
    if hasattr(link, "filemap_signature"):
        return link.filemap_signature(game_dir)
    fp = game_dir / "Asset" / "data" / "filemap.bin"
    check_child(game_dir, fp)
    return _sha256_file(fp) if fp.is_file() else None


def _check_prepared_game(game_dir: Path, touqi_dir: Path, expected: tuple[str | None, str | None, str | None]) -> None:
    _, backup_build, game_build = check_steam_build(game_dir, touqi_dir)
    if expected != (backup_build, game_build, _filemap_signature(game_dir)):
        raise RuntimeError("준비하는 동안 원본 판이나 게임 위치표가 달라졌어요. Steam 업데이트가 끝난 뒤 다시 시도해 주세요.")


def _steam_build_mismatch_message(backup_build: str | None, game_build: str | None) -> str:
    return (
        f"Steam 업데이트로 게임 원본이 바뀐 것 같아요(한패 백업 빌드 {backup_build} ≠ 지금 설치된 빌드 {game_build}). "
        "옛 백업으로 적용하면 새 게임에 옛 데이터가 덮여요.\n"
        f"  - {STEAM_VERIFY_HELP}를 돌리고 install.bat 을 다시 누른 다음, 여기서 다시 적용해 주세요. "
        "예전 백업은 설치기가 알아서 옆으로 옮겨요.\n"
        "  - 데이터가 바뀌지 않은 업데이트라고 확신하면 환경변수 TOUQI_IGNORE_BUILDID=1 로 이 검사를 건너뛸 수 있어요."
    )


def _steam_build_restore_message(backup_build: str | None, game_build: str | None) -> str:
    return (
        f"Steam 업데이트로 게임이 바뀐 것 같아요(백업 빌드 {backup_build} ≠ 지금 설치된 빌드 {game_build}). "
        "지금 되돌리면 새 게임에 옛 파일이 덮여 게임이 깨질 수 있어서, 아무것도 바꾸지 않고 멈췄어요.\n"
        f"  - {STEAM_VERIFY_HELP}를 돌리면 새 판 원본으로 돌아와요.\n"
        "  - 한국어로 계속 하시려면 그 뒤에 새 빌드를 지원하는 한국어 패치를 다시 설치해 주세요."
    )


def check_touqi_running(touqi_dir: Path = TOUQI_DIR) -> bool:
    """Touqi.exe 실행 여부를 확인합니다."""
    _ensure_import_paths(touqi_dir)
    import restore as touqi_restore  # type: ignore

    return bool(touqi_restore.is_touqi_running())


_PACKAGES_MB = 70
REQUIRED_PACKAGES = {"PIL": "Pillow", "numpy": "numpy", "cv2": "opencv-python", "fontTools": "fonttools"}


def _missing_packages() -> list[str]:
    """없는 부품의 이름. 받다가 끊겨 빈 폴더만 남은 것도 없는 거예요(그런 폴더는 origin 이 없어요)."""
    return [label for name, label in REQUIRED_PACKAGES.items() if getattr(importlib.util.find_spec(name), "origin", None) is None]


def missing_packages_help() -> str | None:
    """그림을 만드는 데 필요한 부품이 빠졌으면 받는 방법을, 다 있으면 None 을 돌려줘요."""
    missing = _missing_packages()
    if not missing:
        return None
    return (
        f"모드 기능에 필요한 부품이 아직 없어요: {', '.join(missing)}\n"
        f"  - 모드 창(모드-설정.bat) 맨 위의 「지금 받기」를 누르면 받아요. 처음 한 번만 받고 약 {_PACKAGES_MB}MB 예요(인터넷 연결이 필요해요)."
    )


def offer_packages() -> bool:
    """부품이 없으면 물어보고, 지금 도는 파이썬으로 받아요. 다 갖췄으면 True."""
    missing = _missing_packages()
    if not missing:
        return True
    print(f"\n모드에 필요한 부품이 아직 없어요: {', '.join(missing)}")
    try:
        answer = input(f"지금 인터넷에서 받을까요? 처음 한 번만 받아요(약 {_PACKAGES_MB}MB). [Y/n]: ").strip().lower()
    except EOFError:
        answer = "n"
        print("")
    if answer not in ("", "y", "yes", "ㅛ"):
        print("[안내] 받지 않았어요. 한국어 패치는 그대로 쓸 수 있고, 모드는 부품을 받은 뒤에 켤 수 있어요.")
        return False
    try:
        get_packages()
    except (RuntimeError, OSError) as exc:
        print(f"[오류] {exc}")
        return False
    return True


def get_packages(log: LogFn | None = None) -> dict[str, Any]:
    """모드에 필요한 부품을 지금 도는 파이썬으로 받아요. 창을 다시 열지 않아도 바로 쓸 수 있어요."""
    emit = log or (lambda msg: print(msg, flush=True))
    emit(f"부품을 받고 있어요. 약 {_PACKAGES_MB}MB 라 1~3분쯤 걸려요...")
    cmd = [
        *ko_patch.pip_command(), "install", "--disable-pip-version-check", "--prefer-binary", "--progress-bar", "off", *ko_patch.pip_target(),
        "-r", str(MODS_DIR / "requirements.txt"),
    ]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    assert proc.stdout is not None
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                emit(line)
        code = proc.wait()
    finally:  # 창에서 Ctrl+C 로 멈추면 받던 것도 멈춰요
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
    importlib.invalidate_caches()
    ko_patch.use_parts()
    if code != 0:
        raise RuntimeError("부품을 받지 못했어요. 인터넷 연결을 확인하고 다시 눌러 주세요. 계속 안 되면 위에 나온 글을 복사해 제보해 주세요.")
    if _missing_packages():
        raise RuntimeError("부품을 받았는데 아직 못 찾아요. 까만 창을 닫고 「모드-설정.bat」을 다시 열어 주세요.")
    emit("[완료] 부품을 다 받았어요. 이제 모드를 적용할 수 있어요.")
    return {"packages": True}


def _require_packages() -> None:
    message = missing_packages_help()
    if message:
        raise RuntimeError(message)


def _optional_import(module_name: str) -> Any | None:
    _ensure_import_paths()
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


def detect_available_modules() -> dict[str, bool]:
    """현재 로드 가능한 하위 모드 모듈 상태를 확인합니다."""
    return {
        "qol": _optional_import("qol.patch_qol") is not None,
        "font_preset": _optional_import("qol.font_preset") is not None,
        "skins": _optional_import("skins.build_skins") is not None,
        "shaders": _optional_import("skins.patch_shaders") is not None,
        "ingame": _optional_import("ingame.patch_ingame_menu") is not None,
    }


def _read_installed_ko_name_mode(touqi_dir: Path = TOUQI_DIR) -> str:
    fp = _touqi_backups_dir(touqi_dir) / "installed-version.json"
    if fp.is_file():
        try:
            obj = json.loads(fp.read_text(encoding="utf-8-sig"))
            mode = str(obj.get("name_mode") or "").strip().lower()
            if mode in VALID_NAME_MODES:
                return mode
        except Exception:
            pass
    return "hanja"


def _save_ko_name_mode(touqi_dir: Path, name_mode: str, log: LogFn = print, *, buildid: str | None = None) -> None:
    """고른 이름 표기를 한패의 설치 기록에도 적어요. 여기에 없으면 자동 업데이트와 원복이 옛 표기로 돌아가요."""
    fp = _touqi_backups_dir(touqi_dir) / "installed-version.json"
    if not fp.is_file():
        return
    try:
        record = _load_json_object(fp, "설치 기록")
    except RuntimeError:
        log("[경고] 설치 기록을 읽을 수 없어 선택한 이름 표기를 저장하지 못했어요. 기존 파일은 보존했어요.")
        return
    # 원작 복구 뒤 모드 창에서 한패를 다시 얹었어요. 원작 표시를 남기면 다음 실행 때 업데이트를 건너뛰어요.
    reapplied = record.get("restored") is True or record.get("partial_restore") is True
    if reapplied:
        for key in ("restored", "restored_at_utc", "partial_restore", "missing_backups"):
            record.pop(key, None)
        version = ko_patch.pack_version(touqi_dir)
        if version == "알 수 없음":
            version = ko_patch.pack_version()
        record.update(version=version if version != "알 수 없음" else "", steam_buildid=buildid or record.get("steam_buildid") or "",
                      installed_at_utc=_utc_now())
    if reapplied or record.get("name_mode") != name_mode:
        try:
            _atomic_write_json(fp, {**record, "name_mode": name_mode})
        except OSError as exc:
            # 이름만 못 적었을 때는 안내해요. 원작 표시가 남으면 업데이트가 막히므로 중단 기록을 남겨요.
            if reapplied:
                raise RuntimeError("다시 얹은 한패의 판 번호를 기록하지 못했어요. 창을 닫고 install.bat 을 다시 눌러 주세요.") from exc
            log(f"[경고] 고른 이름 표기를 설치 기록에 적지 못했어요. 다음 업데이트 때 표기가 돌아가면 다시 골라 주세요: {exc}")


def _require_finished_install(touqi_dir: Path, mod_backups_dir: Path, game_dir: Path) -> None:
    """첫 설치 도중에는 엔진과 셰이더 원본을 아직 백업하지 않았을 수 있어요."""
    link = _mods_link()
    roots = dict.fromkeys((_touqi_backups_dir(touqi_dir), Path(mod_backups_dir).parent))
    if hasattr(link, "interrupted") and any(link.interrupted(root, game_dir) == "install" for root in roots):
        raise RuntimeError("한국어 패치 설치가 도중에 끊겼어요. install.bat 을 먼저 끝낸 뒤 모드를 적용해 주세요.")


def _mod_build(manifest: dict) -> str:
    """설치기와 같은 기준을 써요. 도구가 없는 옛 설치는 적힌 판만 인정해요."""
    link = _mods_link()
    if hasattr(link, "recorded_mod_build"):
        return link.recorded_mod_build(manifest)
    return str(manifest.get("buildid") or "").strip() or str(manifest.get("steam_buildid") or "").strip()


def _verified_files(root: Path, *, mod: bool) -> dict[str, dict[str, Any]]:
    """복구할 파일의 위치와 원본을 대조해요. 처음 설치할 때는 모드 목록이 없을 수 있어요."""
    mf_path = root / "manifest.json"
    if mod and not mf_path.exists() and not mf_path.is_symlink():
        return {}
    label = "모드" if mod else "한패"
    try:
        _ensure_import_paths()
        from restore import resolve_safe_rel  # type: ignore

        manifest = _load_json_object(resolve_safe_rel(root, "manifest.json"), label + " 원본 백업")
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("목록이 비었거나 읽을 수 없어요.")
        if mod and (root.parent / "manifest.json").is_file():
            mod_build = _mod_build(manifest)
            main = _load_json_object(resolve_safe_rel(root.parent, "manifest.json"), "한패 원본 백업")
            main_build = str(main.get("buildid") or "").strip() or str(main.get("steam_buildid") or "").strip()
            if main_build and main_build != mod_build:
                raise ValueError("한패와 모드가 같은 게임 판의 원본인지 확인할 수 없어요.")
        by_rel: dict[str, dict[str, Any]] = {}
        names: set[str] = set()
        for entry in files:
            if not isinstance(entry, dict) or not isinstance(entry.get("game_rel_path"), str):
                raise ValueError("설치 위치가 빠졌어요.")
            rel = entry["game_rel_path"].replace("\\", "/")
            if rel.casefold() in names or not _is_game_target(rel):
                raise ValueError("복구할 위치가 맞지 않거나 겹쳐요.")
            names.add(rel.casefold())
            fp = resolve_safe_rel(root, entry.get("backup_rel_path"), "모드 원본" if mod else "한패 원본")
            if (not fp.is_file() or type(entry.get("size")) is not int or fp.stat().st_size != entry["size"]
                    or _sha256_file(fp) != entry.get("sha256")):
                raise ValueError(f"{rel} 원본이 없거나 내용이 달라요.")
            by_rel[rel] = {**entry, "abs_backup": fp}
        return by_rel
    except (ValueError, OSError, RuntimeError) as exc:
        raise RuntimeError(f"{label} 원본 백업 manifest.json 확인에 실패했어요. {exc}\n"
                           f"백업 폴더를 보관하고 {STEAM_VERIFY_HELP}를 확인해 주세요.") from exc


def _verify_touqi_backups(touqi_dir: Path) -> dict[str, dict[str, Any]]:
    return _verified_files(_touqi_backups_dir(touqi_dir), mod=False)


def _verify_mod_manifest(mod_backups_dir: Path) -> dict[str, dict[str, Any]]:
    return _verified_files(mod_backups_dir, mod=True)


def _known_mod_shader_variant(rel_under_shader: str, data: bytes) -> str | None:
    """`data`가 이 모드팩이 만들어 내는 셰이더 출력과 바이트 단위로 같으면 그 이름을, 아니면 None을 반환합니다.

    테마 `normal.cmgl` 3종과 공포 완화 `effect/*.cmgl`(soft/zero)은 원본과 무관한 고정 출력이라
    정확히 가려낼 수 있어요. 이런 파일을 「원본」으로 백업하면 원복해도 모드 셰이더가 되살아나요.
    """
    if rel_under_shader != "normal.cmgl" and not rel_under_shader.startswith("effect/"):
        return None
    shader_mod = _optional_import("skins.patch_shaders")
    if shader_mod is None:
        raise RuntimeError("셰이더를 확인할 도구가 없어요. 같은 판의 모드팩을 모두 풀고 다시 시도해 주세요.")
    try:
        if rel_under_shader == "normal.cmgl":
            theme = shader_mod.old_normal_theme(data)
            return f"테마 {theme}" if theme else None
        elif rel_under_shader in getattr(shader_mod, "EFFECT_SHADERS", ()):
            for level in getattr(shader_mod, "HORROR_CALM_LEVELS", ()):
                if level != "off" and shader_mod.build_effect_shader(rel_under_shader, b"", level) == data:
                    return f"공포 완화 {level}"
    except Exception as exc:
        raise RuntimeError(f"셰이더 원본을 확인하지 못했어요. {rel_under_shader} 파일을 보존하고 멈췄어요.") from exc
    return None


def _pack_size_problem(orig_fm_entries: list[Any] | None, pack_name: str, fp: Path) -> str | None:
    """팩 크기가 원본 `filemap.bin` 색인과 빈틈없이 맞지 않으면 그 까닭을, 맞으면 None을 반환합니다."""
    from pack import check_pack_contiguity  # type: ignore

    m = re.fullmatch(r"data(\d\d)\.bin", pack_name)
    if orig_fm_entries is None or m is None:
        return None
    try:
        check_pack_contiguity(orig_fm_entries, int(m.group(1)), fp.stat().st_size)
    except ValueError as exc:
        return str(exc)
    return None


def _shader_file_variant(g_rel: str, fp: Path) -> str | None:
    """`fp`가 모드팩이 만든 셰이더면 그 이름을 반환합니다(`bitmap.cmgl`은 해시로 따로 가려요)."""
    if not g_rel.startswith("Asset/shader/") or g_rel == "Asset/shader/bitmap.cmgl" or not fp.is_file():
        return None
    return _known_mod_shader_variant(g_rel[len("Asset/shader/") :], fp.read_bytes())


def _drop_poisoned_shader_copies(mod_backups_dir: Path) -> None:
    """`skins.patch_shaders`가 따로 두는 원본 사본에 모드 셰이더가 있으면 지워서, 깨끗한 파일로 다시 만들게 합니다."""
    root = mod_backups_dir / "original" / "shader"
    bad = [
        fp
        for fp in root.rglob("*.cmgl")
        if _shader_file_variant(f"Asset/shader/{fp.relative_to(root).as_posix()}", fp)
    ]
    if bad:
        for fp in (root / "manifest.json", *bad):
            check_child(mod_backups_dir, fp)
            remove_file(fp)


def ensure_mod_backups(
    game_dir: Path,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
    *,
    dry_run: bool = False,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """`data00~01.bin`과 `Asset/shader/**/*.cmgl` 원본을 `<모드 상태 폴더>/original/`에 최초 1회 백업합니다.

    이미 등록된 백업은 덮어쓰지 않고 SHA-256 무결성만 검증합니다. 예외는 하나예요: 옛 판이 모드 셰이더를
    「원본」으로 저장해 둔 경우, 지금 게임 파일이 깨끗하면 그 파일로 바로잡고 아니면 멈춰서 안내해요.
    """
    _ensure_import_paths(touqi_dir)
    import patch_bitmap_shader as pbs  # type: ignore

    emit = log or (lambda _msg: None)
    build_ok, main_build, game_build = check_steam_build(game_dir, touqi_dir)
    if build_ok is False or (game_build and not main_build):
        raise RuntimeError("한패 원본과 현재 게임 판이 달라 백업을 바꾸지 않았어요. 설치기로 먼저 확인해 주세요.")
    touqi_map = _verify_touqi_backups(touqi_dir)
    existing_map = _verify_mod_manifest(mod_backups_dir)

    mf_path = mod_backups_dir / "manifest.json"
    manifest: dict[str, Any]
    if mf_path.is_file():
        manifest = _load_json_object(mf_path, "모드 원본 백업 manifest.json")
        recorded = _mod_build(manifest)
        expected_build = game_build or main_build
        if expected_build and expected_build != recorded:
            raise RuntimeError("기존 모드 백업이 현재 게임과 같은 판인지 확인할 수 없어 보존했어요.")
        # 구판의 전체 원본 목록으로 확인한 판은 파일 추가 후에도 새 목록에 함께 남겨요.
        if recorded and not any(str(manifest.get(k) or "").strip() for k in ("buildid", "steam_buildid")):
            manifest["steam_buildid"] = recorded
        if not isinstance(manifest.get("files"), list):
            manifest["files"] = []
    else:
        manifest = {
            "schema_version": 1,
            "game_title": "頭七",
            "created_at_utc": _utc_now(),
            # 어느 게임 빌드의 원본인지 적어 둬요. 게임이 업데이트된 뒤 옛 파일로 덮지 않으려고요
            "steam_buildid": game_build or main_build or "",
            "files": [],
        }

    # 백업 대상 목록 수집: data00~01.bin + Asset/shader 하위 모든 .cmgl
    targets: list[tuple[str, str, Path]] = []
    for pname in ("data00.bin", "data01.bin"):
        g_rel = f"Asset/data/{pname}"
        src = game_dir / "Asset" / "data" / pname
        if src.is_file():
            targets.append((pname, g_rel, src))

    shader_root = game_dir / "Asset" / "shader"
    if shader_root.is_dir():
        for fp in sorted(shader_root.rglob("*.cmgl")):
            if not fp.is_file():
                continue
            rel_under_shader = fp.relative_to(shader_root).as_posix()
            g_rel = f"Asset/shader/{rel_under_shader}"
            # bitmap.cmgl은 이미 한패로 패치되어 있을 수 있으므로 touqi 원본 백업에서 우선 시드!
            src = fp
            if g_rel == "Asset/shader/bitmap.cmgl":
                touqi_bmp = _touqi_backups_dir(touqi_dir) / "original" / "bitmap.cmgl"
                if touqi_bmp.is_file() and _sha256_file(touqi_bmp) == pbs.ORIGINAL_SHA256:
                    src = touqi_bmp
                elif g_rel not in existing_map and _sha256_file(fp) != pbs.ORIGINAL_SHA256:
                    # 한패 외곽선·모드 동적 셰이더가 이미 들어간 파일은 「원본」으로 저장하지 않아요
                    emit("[백업] bitmap.cmgl 은 이미 패치된 상태라 원본 백업 대상에서 제외해요.")
                    continue
            targets.append((g_rel, g_rel, src))

    def _backup_rel(g_rel: str) -> str:
        return f"original/{Path(g_rel).name}" if g_rel.startswith("Asset/data/") else f"original/{g_rel}"

    # 원본 판별: 한패가 검증해 둔 원본 filemap.bin 색인과 팩 크기가 빈틈없이 맞아야 원본 팩이에요
    orig_fm_entries: list[Any] | None = None
    fm_info = touqi_map.get("Asset/data/filemap.bin")
    if fm_info is not None:
        from pack import parse_filemap  # type: ignore

        orig_fm_entries = parse_filemap(Path(fm_info["abs_backup"]).read_bytes())

    def _pack_mismatch(pack_name: str, fp: Path) -> str | None:
        return _pack_size_problem(orig_fm_entries, pack_name, fp)

    # (가) 이미 등록된 팩 백업이 지금 원본 색인과 어긋나면(Steam 업데이트 뒤 한패만 새로 깐 경우 등) 멈춰요
    for pname in ("data00.bin", "data01.bin"):
        info = existing_map.get(f"Asset/data/{pname}")
        if info is not None:
            why = _pack_mismatch(pname, Path(info["abs_backup"]))
            if why:
                raise RuntimeError(
                    f"모드 원본 백업 {pname} 이 지금 한패 원본 색인과 맞지 않아요({why}).\n"
                    f"  기존 백업을 보존하고 {STEAM_VERIFY_HELP}를 확인한 뒤 한패 설치기를 다시 실행해 주세요."
                )

    # (나) 새로 백업할 파일이 이미 모드 적용본이면 아무것도 저장하지 않고 멈춰요(백업 오염 방지)
    def suspect(rel: str, path: Path) -> str | None:
        if rel.startswith("Asset/data/"):
            return _pack_mismatch(Path(rel).name, path)
        if rel == "Asset/shader/bitmap.cmgl":
            return None if _sha256_file(path) == pbs.ORIGINAL_SHA256 else "원본 글자 셰이더와 내용이 달라요"
        return _shader_file_variant(rel, path)

    sources = {rel: src for _, rel, src in targets}
    source_digests = {rel: _sha256_file(src) for rel, src in sources.items() if rel not in existing_map}
    prior_digests: dict[str, str] = {}
    contaminated: list[str] = []
    reseed: set[str] = set()
    for rel, item in existing_map.items():
        variant = suspect(rel, item["abs_backup"])
        if variant:
            if rel in sources and not suspect(rel, sources[rel]):
                source_digests[rel] = _sha256_file(sources[rel])
                prior_digests[rel] = item["sha256"]
                reseed.add(rel)
            else:
                contaminated.append(f"{rel} (옛 백업의 문제: {variant})")
    for _, rel, src in targets:
        if rel in existing_map:
            continue
        dst = mod_backups_dir / _backup_rel(rel)
        check_child(mod_backups_dir, dst)
        probe = dst if dst.is_file() else src
        if probe == dst:
            prior_digests[rel] = _sha256_file(dst)
        variant = suspect(rel, probe)
        if variant:
            if probe == dst and rel.startswith("Asset/shader/") and not suspect(rel, src):
                reseed.add(rel)
            else:
                contaminated.append(f"{rel} ({variant})")
        elif dst.is_file() and _sha256_file(dst) != _sha256_file(src):
            # 둘 다 원본처럼 보이면 어느 쪽이 맞는지 추측하지 않아요.
            raise RuntimeError(f"목록 밖 사본 {dst.name}과 게임 파일이 달라요. 두 파일을 보존했어요. "
                               f"{STEAM_VERIFY_HELP}로 원본을 확인한 뒤 목록 밖 사본을 따로 보관해 주세요.")
    if contaminated:
        raise RuntimeError(
            "원본을 확인할 수 없어 백업을 바꾸지 않았어요.\n"
            + "\n".join(f"  - {line}" for line in contaminated)
            + f"\n  {STEAM_VERIFY_HELP}로 원본을 되돌리고 한국어 패치를 다시 설치해 주세요."
        )

    if reseed:
        for rel in reseed:
            existing_map.pop(rel, None)
        manifest["files"] = [e for e in manifest["files"] if str(e["game_rel_path"]).replace("\\", "/") not in reseed]
        emit(f"[백업] 이전 사본을 따로 보존하고 확인한 원본을 써요: {', '.join(sorted(reseed))}")

    added: list[str] = []
    backups = _PackSwap()
    created_copies: list[tuple[Path, Path, str]] = []
    unlisted = mod_backups_dir / "unlisted"
    new_folder = not unlisted.exists()
    try:
        for name, rel, src in targets:
            if rel in existing_map:
                continue
            added.append(rel)
            if dry_run:
                continue
            b_rel = _backup_rel(rel)
            dst = mod_backups_dir / b_rel
            check_child(mod_backups_dir, dst)
            previous = prior_digests.get(rel)
            if (dst.is_file() and _sha256_file(dst) != previous) or (not dst.is_file() and previous is not None):
                raise FileExistsError(f"백업을 준비하는 동안 사본이 바뀌어 현재 자료를 보존했어요: {rel}")
            expected = source_digests[rel]
            if previous is None or rel in reseed:
                if previous is not None:
                    keep = unlisted / f"{dst.name}.{previous}"
                    check_child(mod_backups_dir, keep)
                    if not keep.exists():
                        _atomic_copy2(dst, keep, expected_sha256=previous)
                        created_copies.append((keep, dst, previous))
                    if _sha256_file(keep) != previous:
                        raise OSError(f"이전 사본을 따로 보관하지 못했어요: {rel}")
                _atomic_copy2(src, dst, expected_sha256=expected, previous_sha256=previous, before_replace=backups.protect)
                copied = _sha256_file(dst)
            else:
                copied = _sha256_file(dst)
            if copied != expected or _sha256_file(src) != expected:
                raise IOError(f"백업을 준비하는 동안 내용이 달라졌어요: {rel}")
            entry = {"name": name, "game_rel_path": rel, "backup_rel_path": b_rel,
                     "size": dst.stat().st_size, "sha256": copied}
            manifest["files"].append(entry)
            existing_map[rel] = {**entry, "abs_backup": dst}

        if added and not dry_run:
            if check_steam_build(game_dir, touqi_dir) != (build_ok, main_build, game_build):
                raise RuntimeError("백업하는 동안 게임 판이 바뀌어 원래 백업을 보존했어요.")
            manifest["updated_at_utc"] = _utc_now()
            _atomic_write_json(mf_path, manifest)
    except BaseException:
        _report_rollback(backups, emit)
        # 이전 사본이 제자리에서 확인된 때만 이번에 만든 중복을 정리해요.
        if not backups.failed:
            for keep, dst, previous in created_copies:
                with contextlib.suppress(OSError, ValueError):
                    check_child(mod_backups_dir, keep)
                    check_child(mod_backups_dir, dst)
                    if _sha256_file(keep) == previous == _sha256_file(dst):
                        remove_file(keep)
            if new_folder and created_copies:
                with contextlib.suppress(OSError, ValueError):
                    check_child(mod_backups_dir, unlisted)
                    unlisted.rmdir()
        raise
    backups.commit()
    if not dry_run:
        _drop_poisoned_shader_copies(mod_backups_dir)
    if added:
        emit(f"[백업] {'미리 확인한' if dry_run else '저장한'} 원본 {len(added)}개예요.")
    else:
        emit(f"[백업] 기존 원본 백업이 맞아요. 한패 {len(touqi_map)}개와 모드 {len(existing_map)}개예요.")

    return {
        "touqi_map": touqi_map,
        "mod_map": existing_map,
        "added": added,
    }


def _load_ko_translations(
    touqi_dir: Path,
    name_mode: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    """`touqi/translations/`(또는 `patch-data/`)에서 `hanja` 또는 `pinyin` 번역 맵을 로드합니다."""
    _ensure_import_paths(touqi_dir)
    from apply_translations import load_all_done  # type: ignore
    from check_batches import load_speaker_glossary  # type: ignore

    tr_dir = _touqi_translations_dir(touqi_dir)
    done_dir = tr_dir / "done"
    if done_dir.is_dir():
        dlg_map, ch_map, dyn_map, _ = load_all_done(done_dir)
    elif (tr_dir / "translations.json").is_file():
        dlg_map, ch_map, dyn_map = {}, {}, {}
        tr_items = json.loads((tr_dir / "translations.json").read_text(encoding="utf-8")).get("items") or {}
        for rid, val in tr_items.items():
            if not isinstance(val, str) or not val.strip():
                continue
            if rid.startswith("d_"):
                dlg_map[rid] = val
            elif rid.startswith("c_"):
                ch_map[rid] = val
            elif rid.startswith("v_"):
                dyn_map[rid] = val
    else:
        raise FileNotFoundError(f"한패 번역 데이터를 찾을 수 없습니다: {tr_dir}")

    if name_mode == "hanja":
        delta_path = tr_dir / "translations-hanja-delta.json"
        glossary_hanja = tr_dir / "glossary-hanja.json"
        if delta_path.is_file() and glossary_hanja.is_file():
            delta_items = json.loads(delta_path.read_text(encoding="utf-8")).get("items") or {}
            for rid, val in delta_items.items():
                if not isinstance(val, str) or not val.strip():
                    continue
                if rid.startswith("d_"):
                    dlg_map[rid] = val
                elif rid.startswith("c_"):
                    ch_map[rid] = val
                elif rid.startswith("v_"):
                    dyn_map[rid] = val
            speaker_map = load_speaker_glossary(glossary_hanja)
        else:
            speaker_map = load_speaker_glossary(tr_dir / "glossary.json")
    else:
        speaker_map = load_speaker_glossary(tr_dir / "glossary.json")

    return speaker_map, dlg_map, ch_map, dyn_map


def _coerce_override_bytes(val: Any, label: str) -> bytes:
    if isinstance(val, (bytes, bytearray, memoryview)):
        return bytes(val)
    if isinstance(val, (Path, str)):
        fp = Path(val)
        if not fp.is_file():
            raise FileNotFoundError(f"오버라이드 대상 파일이 없습니다({label}): {fp}")
        return fp.read_bytes()
    raise TypeError(f"지원하지 않는 오버라이드 값 타입({label}): {type(val).__name__}")


def merge_layered_overrides(
    layers: list[tuple[str, dict[str, Any], dict[str, Any] | None]],
    orig_dir: Path,
    fallback_dir: Path | None = None,
) -> tuple[dict[str, bytes], dict[str, bytes], dict[str, int]]:
    """여러 계층(우선순위: 뒤 계층이 앞 계층 덮어씀)의 오버라이드를 URL 해시 충돌 없이 합성합니다.

    `layers` 항목: `(레이어명, logical_or_url_map, optional_url_map)`
    같은 `Map.bin` URL 해시를 공유하는 별칭 경로가 상위 레이어에서 덮이면,
    하위 레이어의 이전 별칭을 안전하게 제거해 `repack_entries` 충돌을 방지합니다.
    """
    _ensure_import_paths()
    from pack import load_index_and_map, shareres_url  # type: ignore

    _, _, map_entries = load_index_and_map(orig_dir, fallback_dir=fallback_dir)
    exact_to_url: dict[str, str] = {}
    lower_to_urls: dict[str, set[str]] = {}
    for me in map_entries:
        u = shareres_url(me.hash_str)
        exact_to_url[me.path] = u
        lower_to_urls.setdefault(me.path.lower(), set()).add(u)

    def resolve_url(key: str) -> tuple[str | None, str]:
        if key.startswith(("https://", "http://")):
            return key, key
        norm = key.replace("\\", "/").lstrip("/")
        if norm in exact_to_url:
            return exact_to_url[norm], norm
        cands = lower_to_urls.get(norm.lower(), set())
        if len(cands) == 1:
            return next(iter(cands)), norm
        return None, norm

    # URL 기준으로 최신(상위 우선순위) 레이어 값 유지
    by_url: dict[str, tuple[str, bytes, bool]] = {}  # url -> (key, payload, is_direct_url)
    counts: dict[str, int] = {}

    for layer_name, primary_map, extra_url_map in layers:
        layer_cnt = 0
        combined_items: list[tuple[str, Any, bool]] = []
        for k, v in (primary_map or {}).items():
            combined_items.append((str(k), v, str(k).startswith(("https://", "http://"))))
        for k, v in (extra_url_map or {}).items():
            combined_items.append((str(k), v, True))

        for key, raw_val, is_direct in combined_items:
            payload = _coerce_override_bytes(raw_val, f"{layer_name}:{key}")
            url, norm_key = resolve_url(key)
            if url is None:
                raise KeyError(f"Map.bin에서 논리 경로를 찾을 수 없습니다({layer_name}): {key}")
            by_url[url] = (norm_key, payload, is_direct)
            layer_cnt += 1
        counts[layer_name] = layer_cnt

    logical_out: dict[str, bytes] = {}
    url_out: dict[str, bytes] = {}
    for url, (key, payload, is_direct) in by_url.items():
        if is_direct:
            url_out[url] = payload
        else:
            logical_out[key] = payload
    return logical_out, url_out, counts


def _prepare_and_apply_engine_and_msyh(
    game_dir: Path,
    touqi_dir: Path,
    *,
    dry_run: bool,
    log: LogFn,
    rollback: list[tuple[Path, bytes]] | None = None,
    font_src: Path | None = None,
) -> list[tuple[Path, bytes]]:
    """한패의 `engine.cg` 및 `msyh.ttc` 상태를 유지/적용합니다.

    반환: 롤백용 `(대상경로, 변경 전 원본 바이트)` 리스트.
    `rollback`을 넘기면 그 리스트에 바로 덧붙이므로, 이 함수가 도중에 실패해도
    이미 바꾼 파일의 되돌리기 정보가 호출자에게 남습니다.
    """
    _ensure_import_paths(touqi_dir)
    import patch_engine_cg as pec  # type: ignore

    touched_rollback: list[tuple[Path, bytes]] = rollback if rollback is not None else []

    # 1) Asset/script/engine.cg
    patch_file = _touqi_translations_dir(touqi_dir) / "engine-ui.json"
    engine_path = game_dir / pec.DEFAULT_ENGINE_REL
    engine_orig_bk = _touqi_backups_dir(touqi_dir) / "original" / "engine.cg"
    if patch_file.is_file() and engine_path.is_file():
        spec = pec.load_patch_spec(patch_file)
        cur_bytes = engine_path.read_bytes()
        cur_sha = pec.sha256_bytes(cur_bytes)
        if cur_sha == spec.patched_sha256 and len(cur_bytes) == spec.expected_size:
            log("  -> Asset/script/engine.cg: 한패 상태 유지")
        else:
            src_orig = cur_bytes
            if cur_sha != spec.expected_sha256 and engine_orig_bk.is_file():
                pec.verify_backup(engine_orig_bk, spec)
                src_orig = engine_orig_bk.read_bytes()
            patched = pec.apply_deltas_in_memory(src_orig, spec)
            if dry_run:
                log(f"  -> [미리보기] Asset/script/engine.cg Δ=0 패치 예정 ({len(spec.patches)}곳)")
            else:
                touched_rollback.append((engine_path, cur_bytes))
                _atomic_write_bytes(engine_path, patched)
                if pec.sha256_file(engine_path) != spec.patched_sha256:
                    raise IOError("Asset/script/engine.cg 적용 후 SHA-256 검증 실패")
                log(f"  -> 적용됨: Asset/script/engine.cg ({len(spec.patches)}곳 Δ=0 패치)")

    # 2) Asset/font/msyh.ttc — 고른 화면 글꼴을 그대로 복사해요(안 골랐으면 게임에 든 malgun.ttf)
    msyh_path = game_dir / "Asset" / "font" / "msyh.ttc"
    malgun_path = font_src or game_dir / "Asset" / "font" / "malgun.ttf"
    font_name = "고른 화면 글꼴" if font_src else "malgun.ttf"
    if msyh_path.is_file() and malgun_path.is_file() and malgun_path.stat().st_size > 0:
        if _sha256_file(msyh_path) == _sha256_file(malgun_path):
            log(f"  -> Asset/font/msyh.ttc: {font_name} 상태 유지")
        else:
            bk_root = _touqi_backups_dir(touqi_dir)
            backed = any((bk_root / rel).is_file() for rel in ("msyh.ttc", "original/msyh.ttc"))
            if not backed and _sha256_file(msyh_path) != EXPECTED_MSYH_SHA256:
                log("  -> Asset/font/msyh.ttc: 원본 백업이 없는 다른 글꼴이라 바꾸지 않고 그대로 둬요")
            elif dry_run:
                log(f"  -> [미리보기] Asset/font/msyh.ttc <- {font_name} 복제 예정")
            else:
                if not backed:
                    _atomic_copy2(msyh_path, bk_root / "msyh.ttc")
                touched_rollback.append((msyh_path, msyh_path.read_bytes()))
                _atomic_copy2(malgun_path, msyh_path)
                log(f"  -> 적용됨: Asset/font/msyh.ttc ({font_name} 복제)")

    return touched_rollback


def _restore_all_mod_shaders_to_original(
    game_dir: Path,
    touqi_dir: Path,
    mod_backups_dir: Path,
    *,
    dry_run: bool,
    log: LogFn,
) -> list[str]:
    """백업된 모든 `Asset/shader/**/*.cmgl`을 원본으로 복원합니다."""
    _ensure_import_paths(touqi_dir)
    restored: list[str] = []

    shader_mod = _optional_import("skins.patch_shaders")
    if shader_mod is not None and hasattr(shader_mod, "restore_shaders") and not dry_run:
        shader_bk_manifest = mod_backups_dir / "original" / "shader" / "manifest.json"
        if shader_bk_manifest.is_file():
            try:
                shader_mod.restore_shaders(game_dir, mod_backups_dir, keep_v112_bitmap=False)
            except Exception as exc:
                log(f"  [안내] skins.patch_shaders.restore_shaders 폴백 처리: {exc}")

    mod_map = _verify_mod_manifest(mod_backups_dir)
    for g_rel, info in sorted(mod_map.items()):
        if not g_rel.startswith("Asset/shader/"):
            continue
        dst = game_dir / Path(g_rel)
        bk: Path = info["abs_backup"]
        if dst.is_file() and _sha256_file(dst) == info["sha256"]:
            continue
        if not dry_run:
            _atomic_copy2(bk, dst)
            if _sha256_file(dst) != info["sha256"]:
                raise IOError(f"셰이더 복원 후 SHA-256 불일치: {g_rel}")
        restored.append(g_rel)

    # touqi 원본 bitmap.cmgl도 보증
    touqi_bmp = _touqi_backups_dir(touqi_dir) / "original" / "bitmap.cmgl"
    bmp_dst = game_dir / "Asset" / "shader" / "bitmap.cmgl"
    if touqi_bmp.is_file():
        bk_sha = _sha256_file(touqi_bmp)
        if not (bmp_dst.is_file() and _sha256_file(bmp_dst) == bk_sha):
            if not dry_run:
                _atomic_copy2(touqi_bmp, bmp_dst)
            if "Asset/shader/bitmap.cmgl" not in restored:
                restored.append("Asset/shader/bitmap.cmgl")
    return restored


def _apply_vanilla_bitmap_outline(
    game_dir: Path,
    touqi_dir: Path,
    *,
    enable: bool,
    dry_run: bool,
    log: LogFn,
) -> dict[str, Any]:
    """`skins.patch_shaders`가 없을 때 `touqi/tools/patch_bitmap_shader.py`로 bitmap.cmgl만 처리합니다."""
    _ensure_import_paths(touqi_dir)
    import patch_bitmap_shader as pbs  # type: ignore

    shader_path = game_dir / pbs.DEFAULT_SHADER_REL
    orig_bk = _touqi_backups_dir(touqi_dir) / "original" / "bitmap.cmgl"
    if not orig_bk.is_file():
        raise FileNotFoundError(f"bitmap.cmgl 원본 백업이 없습니다: {orig_bk}")
    pbs.verify_backup(orig_bk)
    orig_data = orig_bk.read_bytes()

    target_data = pbs.apply_outline_in_memory(orig_data) if enable else orig_data
    target_sha = pbs.PATCHED_SHA256 if enable else pbs.ORIGINAL_SHA256
    label = "한패 밝은 글자 외곽선" if enable else "원본 bitmap.cmgl"

    if shader_path.is_file() and _sha256_file(shader_path) == target_sha:
        log(f"  -> Asset/shader/bitmap.cmgl: 이미 {label} 상태")
        return {"status": "unchanged", "bitmap_outline": enable}

    if dry_run:
        log(f"  -> [미리보기] Asset/shader/bitmap.cmgl <- {label} 적용 예정")
        return {"status": "dry_run", "bitmap_outline": enable}

    _atomic_write_bytes(shader_path, target_data)
    if _sha256_file(shader_path) != target_sha:
        raise IOError("Asset/shader/bitmap.cmgl 적용 후 SHA-256 검증 실패")
    log(f"  -> 적용됨: Asset/shader/bitmap.cmgl ({label})")
    return {"status": "applied", "bitmap_outline": enable}


def _find_original_pack_file(
    filename: str,
    touqi_orig_dir: Path,
    mod_orig_dir: Path,
) -> Path | None:
    for base in (touqi_orig_dir, mod_orig_dir):
        cand = base / filename
        if cand.is_file():
            return cand
    return None


def _read_active_mods(mod_backups_dir: Path = MOD_BACKUPS_DIR) -> dict[str, Any] | None:
    fp = mod_backups_dir / "active-mods.json"
    if not fp.is_file():
        return None
    try:
        obj = json.loads(fp.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(obj, dict):
        return None
    for key in ("options", "last_options"):  # 옛 판의 스킨 이름을 지금 이름으로 읽어요
        options = obj.get(key)
        if isinstance(options, dict) and ("theme" in options or "shape" in options):
            options["theme"] = settings.picked_skin(options)
            options.pop("shape", None)
    return obj


def _menu_wanted(active: dict[str, Any] | None, available: bool) -> bool:
    """모드 창의 처음 값: 게임 안 [모드 설정] 화면을 쓰는 방식인지.

    모드를 뺀 기록(ko_vanilla · original)의 값은 쓰지 않아요. v1.2.6 까지는 「모드만 빼기」가 여기에 「안 씀」을 적어서,
    다시 켜면 팩에 굽는 옛 방식으로 깔렸어요.
    """
    if not isinstance(active, dict) or active.get("mode") != "modded":
        return available
    options = active.get("options")
    return bool(options.get("ingame_menu", available)) if isinstance(options, dict) else available


def _installed_version(backup_root: Path) -> str | None:
    """한패가 깔려 있으면 그 판 번호. 안 깔렸거나 원작으로 되돌렸으면 None."""
    try:
        obj = _load_json_object(Path(backup_root) / "installed-version.json", "설치 기록")
    except (RuntimeError, OSError):
        return None
    version = str(obj.get("version") or "")
    return version if version not in ("", "0.0.0") else None


def new_skins(game_dir: Path | None, mod_backups_dir: Path | None = None) -> list[str]:
    """스킨 그림을 깔아 쓰는 게임에 아직 없는 스킨의 이름. 스킨을 안 쓰면(모드를 안 켬 · 원작 · 굽는 방식) 빈 목록이에요."""
    root = Path(game_dir) / "Asset" / "mod" if game_dir else None
    if root is None or not root.is_dir():
        return []
    if not any(d.is_dir() for d in (*root.glob("skin_*"), *root.glob("shape_*"))):
        # 없앤 스킨을 쓰던 분은 자동 업데이트 뒤 그림이 하나도 없어요. 고른 값을 보고 알려요
        try:
            active = json.loads(((mod_backups_dir or MOD_BACKUPS_DIR) / "active-mods.json").read_text(encoding="utf-8"))
            picked = active["options"]["theme"] if active["mode"] == "modded" and active["options"]["ingame_menu"] else "original"
        except (OSError, ValueError, KeyError, TypeError):
            return []
        if picked in ("", None, "original"):
            return []
    missing = [
        p["label"]
        for p in settings.palettes()["palettes"]
        if p["status"] == "ready" and p["id"] != "original" and not (root / f"skin_{p['id']}").is_dir()
    ]
    shapes_mod = _optional_import("skins.shapes")
    if shapes_mod is not None:
        for sid, shape in shapes_mod.usable().items():
            sdir = root / f"shape_{sid}"
            if not sdir.is_dir() or not any(sdir.glob("*/*.png")):
                missing.append(shape["name"])
    return list(dict.fromkeys(missing))  # 색과 꼴이 한 스킨이면 이름은 한 번만


def get_status(
    game_dir: Path | str | None = None,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
) -> dict[str, Any]:
    """현재 게임 폴더, 백업 무결성, 모듈 가용성, 적용 중인 모드 상태를 반환합니다."""
    _ensure_import_paths(touqi_dir)
    resolved_game = discover_steam_game_dir(game_dir)
    running = False
    running_error = ""
    try:
        running = check_touqi_running(touqi_dir)
    except Exception as exc:
        running_error = str(exc)

    touqi_bk_ok = False
    touqi_bk_count = 0
    try:
        tmap = _verify_touqi_backups(touqi_dir)
        touqi_bk_ok = True
        touqi_bk_count = len(tmap)
    except Exception:
        pass

    mod_bk_count = 0
    mod_bk_exists = (mod_backups_dir / "manifest.json").is_file()
    if mod_bk_exists:
        try:
            mod_bk_count = len(_verify_mod_manifest(mod_backups_dir))
        except Exception:
            mod_bk_count = -1

    cached_fonts: dict[str, bool] = {"pixel": _touqi_pixel_font_dir(touqi_dir).is_dir()}
    for preset in VALID_FONT_PRESETS[1:]:
        cached_fonts[preset] = (CACHE_DIR / "fonts" / preset / "meta.json").is_file()

    modules = detect_available_modules()
    active_mods = _read_active_mods(mod_backups_dir)
    build_ok, backup_build, game_build = (
        check_steam_build(resolved_game, touqi_dir) if resolved_game else (None, None, None)
    )
    link = _mods_link()
    backup_root = Path(mod_backups_dir).parent
    seen = link.read_news(backup_root) if hasattr(link, "read_news") else None
    news = (seen or {}).get("news")
    ingame_menu = _menu_wanted(active_mods, modules["ingame"])
    return {
        "pack_version": ko_patch.pack_version(),
        "missing_packages_help": missing_packages_help(),
        "touqi_dir": str(touqi_dir),
        "touqi_dir_ok": ko_patch.has_tools(touqi_dir),
        "steam_build_ok": build_ok,
        "steam_build_backup": backup_build,
        "steam_build_game": game_build,
        "game_dir": str(resolved_game) if resolved_game else None,
        "game_found": bool(resolved_game and (resolved_game / "Asset" / "data" / "filemap.bin").is_file()),
        "touqi_running": running,
        "touqi_running_error": running_error,
        "touqi_backup_ok": touqi_bk_ok,
        "touqi_backup_count": touqi_bk_count,
        "mod_backup_exists": mod_bk_exists,
        "mod_backup_count": mod_bk_count,
        "modules": modules,
        "ingame_menu": ingame_menu,
        # 끊긴 작업의 이름(install · apply · restore-ko · restore · unknown). 안 끊겼으면 빈 글이에요
        "interrupted": link.interrupted(backup_root, resolved_game) if resolved_game and hasattr(link, "interrupted") else "",
        "restored": bool(hasattr(link, "is_restored") and link.is_restored(backup_root)),
        # 원작으로 되돌릴 때 막혀서 남은 모드 그림이 있는지. 화면이 「마저 지우기」를 보여 줘요
        "leftovers": bool(resolved_game and (
            (active_mods or {}).get("leftovers") or
            (hasattr(link, "has_leftovers") and link.is_restored(backup_root) and link.has_leftovers(resolved_game)))),
        # 깔려 있는 스킨 그림이 옛 판 것인지. 바꾼 것이 없어도 [적용]을 누를 수 있게 해요
        "old_skin_art": bool(resolved_game and hasattr(link, "has_old_skin_art") and link.has_old_skin_art(resolved_game)),
        # 새 판에서 생겨서 아직 그림을 안 깐 스킨. 있으면 바꾼 것이 없어도 [적용]을 누를 수 있게 해요
        "new_skins": new_skins(resolved_game, mod_backups_dir),
        "installed_version": _installed_version(backup_root),
        "game_update": news if news and news["buildid"] == game_build else None,
        "game_update_line": link.news_line(game_build, seen) if build_ok is False and hasattr(link, "news_line") else "",
        "game_update_steps": list(getattr(link, "GAME_UPDATE_STEPS", ())) if build_ok is False else [],
        "cached_fonts": cached_fonts,
        "previews": {
            "skins": (MODS_DIR / "skins" / "preview.html").is_file(),
        },
        "default_name_mode": _read_installed_ko_name_mode(touqi_dir),
        "active_mods": active_mods,
        "own_font": _own_font_label(),
        "ingame_cfg": _read_ingame_save_cfg(resolved_game),
    }


def _ensure_ingame_loose_caches(
    *,
    touqi_dir: Path,
    resolved_game: Path,
    skins_cache_dir: Path,
    log: LogFn,
) -> None:
    """게임 폴더에 풀어 둘 스킨 그림(`skins/cache/<판 이름표>`)을 준비해요. 무엇을 만들지는 skins.build_skins.THEMES 예요."""
    skins_mod = _optional_import("skins.build_skins")
    for st_theme in getattr(skins_mod, "THEMES", VALID_THEMES[1:]):
        if skins_mod is None or not hasattr(skins_mod, "build_skin_overrides"):
            if (skins_cache_dir / st_theme / "cache_manifest.json").is_file():
                continue
            raise RuntimeError(
                f"인게임 메뉴용 스킨 캐시({st_theme})가 없고 skins.build_skins 모듈도 찾을 수 없습니다."
            )
        # 캐시가 있어도 늘 불러요 — 판 번호 · 재료가 맞으면 그 함수가 바로 재사용해요
        log(f"  -> 인게임 스킨 캐시 확인 중: {st_theme}")
        skins_mod.build_skin_overrides(
            st_theme,
            touqi_dir,
            resolved_game,
            skins_cache_dir,
            replace_eyes=True,
        )
    shapes_mod = _optional_import("skins.shapes")
    if shapes_mod is not None and shapes_mod.usable():
        log("  -> 스킨 창 그림 확인 중")
        try:
            shapes_mod.build(skins_cache_dir, game=skins_mod.game_reader(touqi_dir, resolved_game) if hasattr(skins_mod, "game_reader") else None)
        except ImportError as exc:
            log(
                f"  -> [안내] 그림 부품({exc.name or exc})이 없어 스킨 창 그림은 건너뛰어요. "
                "「모드-설정.bat」에서 부품을 받으면 두칠 테마 스킨도 쓸 수 있어요."
            )
        except (ValueError, OSError) as exc:
            log(f"  -> [안내] 두칠 테마 스킨 그림을 만들지 못해 건너뛰어요: {exc}")


def _read_ingame_save_cfg(game_dir: Path | None) -> dict[str, Any] | None:
    """게임 안에서 고른 값. 없거나 못 읽으면 None."""
    if game_dir is None:
        return None
    try:
        from ingame import xor_codec  # type: ignore

        key = xor_codec.derive_key_from_paths(
            engine_path=game_dir / "Asset" / "script" / "engine.cg", config_path=game_dir / "Asset" / "config.bin"
        )
        raw = (game_dir / "Asset" / "save" / settings.STORAGE_KEY).read_bytes()
        obj = json.loads(xor_codec.pingpong_xor(raw, key).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return settings.normalize(obj) if isinstance(obj, dict) else None


def _own_font_label() -> str:
    """「내 글꼴 넣기」로 넣어 둔 글꼴의 이름. 없으면 빈칸이에요."""
    mod = _optional_import("ingame.screen_font")
    return mod.own_label(MOD_BACKUPS_DIR) if mod and mod.own_file(MOD_BACKUPS_DIR) else ""


def _sync_ingame_save_cfg(
    game_dir: Path,
    default_cfg: dict[str, Any],
    *,
    keep: tuple[str, ...] = (),
    dry_run: bool,
    rollback_snapshots: list[tuple[Path, bytes]] | None,
    log: LogFn,
) -> dict[str, Any]:
    """`Asset/save/touqi_mod_cfg`만 `pingpong_xor` 동일 포맷으로 안전하게 동기화합니다.

    - 유저 게임 세이브(`Asset/save/save*`)는 절대 건드리지 않습니다.
    - 이 도구가 아는 항목만 바꿔요. 게임 안에서만 고르는 값과 `keep` 에 적은 항목은 저장본 그대로예요.
    - 기존 `touqi_mod_cfg`가 존재할 경우 `pingpong_xor` + JSON 복호화가 100% 일치할 때만 갱신합니다.
    """
    xor_mod = _optional_import("ingame.xor_codec")
    if xor_mod is None:
        return {"status": "skipped_no_codec", "format_verified": False}

    save_dir = game_dir / "Asset" / "save"
    cfg_path = save_dir / "touqi_mod_cfg"
    check_child(game_dir, cfg_path)
    if cfg_path.name != "touqi_mod_cfg" or cfg_path.parent != save_dir:
        raise ValueError("안전 가드: touqi_mod_cfg 외의 세이브 파일 경로는 허용되지 않습니다.")

    engine_path = game_dir / "Asset" / "script" / "engine.cg"
    config_path = game_dir / "Asset" / "config.bin"
    key = xor_mod.derive_key_from_paths(engine_path=engine_path, config_path=config_path)

    existing_obj: dict[str, Any] | None = None
    existing_raw: bytes | None = None
    if cfg_path.is_file():
        existing_raw = cfg_path.read_bytes()
        try:
            existing_plain = xor_mod.pingpong_xor(existing_raw, key).decode("utf-8", errors="strict")
            existing_obj = json.loads(existing_plain)
            if not isinstance(existing_obj, dict):
                raise ValueError("JSON 루트가 객체가 아닙니다.")
        except Exception as exc:
            log(f"  -> [안내] 기존 Asset/save/touqi_mod_cfg 포맷이 예상과 달라 덮어쓰지 않고 유지해요: {exc}")
            return {
                "status": "skipped_format_mismatch",
                "path": str(cfg_path),
                "format_verified": False,
                "reason": str(exc),
            }

    if "theme" in keep:  # 스킨은 두 칸이 한 벌이에요(settings.link_skin)
        keep = (*keep, "shape")
    patch = {k: v for k, v in default_cfg.items() if existing_obj is None or k not in keep}
    new_cfg = settings.merge(existing_obj or {}, patch)
    plain_json = json.dumps(new_cfg, ensure_ascii=False, separators=(",", ":"))
    enc_bytes = xor_mod.pingpong_xor(plain_json.encode("utf-8"), key)
    # 메모리 왕복 검증
    rt_plain = xor_mod.pingpong_xor(enc_bytes, key).decode("utf-8", errors="strict")
    if json.loads(rt_plain) != new_cfg:
        raise RuntimeError("touqi_mod_cfg 핑퐁 XOR 왕복 검증에 실패했습니다.")

    if dry_run:
        return {
            "status": "dry_run",
            "path": str(cfg_path),
            "size": len(enc_bytes),
            "existed": existing_raw is not None,
            "format_verified": True,
        }

    if existing_raw is not None and rollback_snapshots is not None:
        if not any(p == cfg_path for p, _ in rollback_snapshots):
            rollback_snapshots.append((cfg_path, existing_raw))

    _atomic_write_bytes(cfg_path, enc_bytes)
    verify_raw = cfg_path.read_bytes()
    verify_obj = json.loads(xor_mod.pingpong_xor(verify_raw, key).decode("utf-8", errors="strict"))
    if verify_obj != new_cfg:
        raise IOError("Asset/save/touqi_mod_cfg 기록 후 왕복 검증 실패")

    log(f"  -> Asset/save/touqi_mod_cfg 동기화 완료 ({len(enc_bytes)} B, pingpong_xor 검증 통과)")
    return {
        "status": "synced",
        "path": str(cfg_path),
        "size": len(enc_bytes),
        "existed": existing_raw is not None,
        "format_verified": True,
    }


@_locked_when_writing
def apply_mods(
    *,
    game_dir: Path | str | None = None,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
    cache_dir: Path = CACHE_DIR,
    theme: str = DEFAULT_THEME,
    replace_eyes: bool = False,
    horror_calm: str = "off",
    calm_events: str | None = None,
    timeout_mult: float = 1.0,
    caution_hints: bool = False,
    puzzle_moves: bool = False,
    font_preset: str = "pixel",
    name_mode: str = "hanja",
    text_outline: str | bool = "standard",
    cute_audio: str = "off",
    ingame_menu: bool = True,
    keep_ingame: tuple[str, ...] = (),
    screen_font: str = "malgun",
    dry_run: bool = False,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """선택한 모드 구성을 한패 위에 적용(또는 드라이런 검증)합니다.

    - `ingame_menu=True`(기본):
      `data00..05.bin`에는 순수 한패 + `font_preset`만 굽고(스킨·QoL 정적 미베이킹),
      느슨한 에셋(`Asset/mod/`)과 `engine.cg` 런타임 + 동적 `bitmap.cmgl`을 설치해
      게임 안에서 옵션을 실시간 전환할 수 있게 합니다(이중 적용·원복 불가 원천 차단).
    - `ingame_menu=False`(`--no-ingame-menu`):
      기존 V1 정적 팩 베이킹 경로(`skin_ov`, `Game.bin` QoL, `skins.patch_shaders`)를 수행합니다.
    """
    _require_touqi_dir(touqi_dir)
    _require_packages()
    _ensure_import_paths(touqi_dir)
    from apply_translations import (  # type: ignore
        HEADER_TITLE_KO,
        apply_maps_to_orgdat,
        build_mall_bin_overrides,
        collect_image_overrides,
        load_portrait_edges,
        load_story_names,
    )
    from orgdat import OrgDat  # type: ignore
    from pack import GAME_BIN_PATH, extract_logical_file, repack_entries  # type: ignore
    from qol.font_preset import get_font_overrides  # type: ignore
    from qol.patch_qol import apply_qol_to_orgdat  # type: ignore

    emit = log or (lambda msg: print(msg))

    ingame_menu = bool(ingame_menu)
    theme = normalize_theme(theme)
    horror_calm = str(horror_calm or "off").strip().lower()
    if horror_calm not in VALID_CALM_MODES:
        raise ValueError(f"지원하지 않는 공포 완화 단계입니다: {horror_calm!r}")
    eff_calm_events = str(calm_events if calm_events is not None else horror_calm).strip().lower()
    if eff_calm_events not in VALID_CALM_MODES:
        raise ValueError(f"지원하지 않는 이벤트 완화 단계입니다: {eff_calm_events!r}")
    font_preset = str(font_preset or "pixel").strip().lower()
    if font_preset not in VALID_FONT_PRESETS:
        raise ValueError(f"지원하지 않는 폰트 프리셋입니다: {font_preset!r}")
    name_mode = str(name_mode or "hanja").strip().lower()
    if name_mode not in VALID_NAME_MODES:
        raise ValueError(f"지원하지 않는 이름 표기입니다: {name_mode!r}")
    text_outline_mode = normalize_text_outline(text_outline)
    cute_audio = str(cute_audio or "off").strip().lower()
    if cute_audio == "cute":  # v1.2.4 까지 있던 값. 저장해 둔 옵션으로 다시 적용해도 되게 받아요
        cute_audio = "mute_horror"
    if cute_audio not in VALID_CUTE_AUDIO:
        raise ValueError(
            f"지원하지 않는 무서운 소리 옵션입니다: {cute_audio!r} (허용: {', '.join(VALID_CUTE_AUDIO)})"
        )
    timeout_mult = float(timeout_mult)
    if not math.isfinite(timeout_mult):
        raise ValueError(f"timeout_mult는 유한한 숫자여야 합니다: {timeout_mult}")
    if ingame_menu:
        if timeout_mult < 0.0:
            raise ValueError(f"timeout_mult는 0 이상이어야 합니다: {timeout_mult}")
    else:
        if timeout_mult < 1.0:
            raise ValueError(f"정적 모드에서 timeout_mult는 1.0 이상이어야 합니다: {timeout_mult}")

    ingame_mod: Any | None = None
    default_cfg: dict[str, Any] | None = None
    if ingame_menu:
        ingame_mod = _optional_import("ingame.patch_ingame_menu")
        if ingame_mod is None:
            raise RuntimeError(
                "인게임 메뉴 모듈(ingame.patch_ingame_menu)을 찾을 수 없습니다. "
                "정적 팩 베이킹 모드를 사용하려면 --no-ingame-menu를 지정해 주세요."
            )
        default_cfg = build_ingame_default_cfg(
            theme=theme,
            replace_eyes=replace_eyes,
            horror_calm=horror_calm,
            timeout_mult=timeout_mult,
            caution_hints=caution_hints,
            puzzle_moves=puzzle_moves,
            text_outline_mode=text_outline_mode,
            cute_audio=cute_audio,
        )
    screen_font = str(screen_font or "malgun").strip().lower()
    screen_mod = _optional_import("ingame.screen_font") if ingame_menu else None
    font_src = screen_mod.source(screen_font, mod_backups_dir) if screen_mod else None
    screen = {"engineFont": screen_mod.index_entry(screen_font, mod_backups_dir)} if screen_mod else None
    if screen and (screen["engineFont"] or {}).get("clash"):
        emit("[안내] 넣은 글꼴에 한자가 아주 많아서, 게임 안 [글자]의 나머지 글꼴과 함께 쓸 수 없어요. 조선굴림이나 맑은 고딕을 고르면 다시 고를 수 있어요.")

    resolved_game = discover_steam_game_dir(game_dir)
    if resolved_game is None or not _has_game_data(resolved_game):
        raise FileNotFoundError("Steam 《頭七》 설치 폴더를 찾지 못했습니다. --game-dir로 지정해 주세요.")

    mode_label = "인게임 실시간 메뉴 모드" if ingame_menu else "정적 팩 베이킹 모드(V1)"
    emit(f"[1/6] 게임 폴더 확인: {resolved_game} ({mode_label})")
    if not dry_run:
        _require_finished_install(touqi_dir, mod_backups_dir, resolved_game)
    if ingame_menu:
        check_child(resolved_game, resolved_game / "Asset" / "save" / settings.STORAGE_KEY)
        check_child(resolved_game, resolved_game / "Asset" / "mod")
    if not dry_run:
        _stop_if_running(touqi_dir)

    # Steam 업데이트로 원본이 바뀌었는지 확인 (옛 백업으로 새 게임을 덮어쓰지 않게)
    build_ok, backup_build, game_build = check_steam_build(resolved_game, touqi_dir)
    if build_ok is None:
        if not dry_run:
            link = _mods_link()
            if hasattr(link, "missing_steam_build_message"):
                missing = link.missing_steam_build_message(resolved_game, game_build)
                if missing:
                    raise RuntimeError(missing)
            if game_build and not backup_build:
                raise RuntimeError("백업한 게임 판을 알 수 없어요. install.bat으로 한패의 원본을 먼저 확인해 주세요.")
        emit("[경고] 게임 판 번호를 확인할 수 없어요. 백업 목록과 게임 파일을 대조해요.")
    if build_ok is False and os.environ.get("TOUQI_IGNORE_BUILDID") != "1":
        if not dry_run:
            raise RuntimeError(_steam_build_mismatch_message(backup_build, game_build))
        emit(f"[경고] {_steam_build_mismatch_message(backup_build, game_build)}")
    if not dry_run:
        recover_interrupted_swap(resolved_game, emit)
        prepared = (backup_build, game_build, _filemap_signature(resolved_game))

    # 1) 안전 백업 검증 및 최초 1회 추가 백업 (data00~01.bin + Asset/shader/**/*.cmgl)
    bk_info = ensure_mod_backups(
        resolved_game,
        touqi_dir=touqi_dir,
        mod_backups_dir=mod_backups_dir,
        dry_run=dry_run,
        log=emit,
    )

    touqi_orig_dir = _touqi_backups_dir(touqi_dir) / "original"
    mod_orig_dir = mod_backups_dir / "original"
    fallback_data_dir = (
        mod_orig_dir
        if (mod_orig_dir / "data00.bin").is_file() and (mod_orig_dir / "data01.bin").is_file()
        else (resolved_game / "Asset" / "data")
    )

    # 2) Data/Game.bin 빌드 및 CRC32 왕복 검증
    #    주의: ingame_menu=True일 때는 이중 적용/원복 불가 방지를 위해 Game.bin에 QoL을 굽지 않음!
    name_label = "한국 한자 독음" if name_mode == "hanja" else "중국어 발음"
    if ingame_menu:
        emit(f"[2/6] 한패 ({name_label}) 순수 Game.bin 빌드 중 (QoL은 인게임 런타임 처리)...")
    else:
        emit(f"[2/6] 한패 ({name_label}) + 정적 QoL 빌드 중...")
    speaker_map, dlg_map, ch_map, dyn_map = _load_ko_translations(touqi_dir, name_mode)
    game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, touqi_orig_dir, fallback_dir=fallback_data_dir)
    doc = OrgDat.from_bytes(game_raw, verify_crc=True)

    ko_stats = apply_maps_to_orgdat(
        doc,
        speaker_map,
        dlg_map,
        ch_map,
        dyn_map,
        story_title=HEADER_TITLE_KO,
        name_mode=name_mode,
        story_names=load_story_names(_touqi_translations_dir(touqi_dir), name_mode),
        portrait_edges=load_portrait_edges(_touqi_translations_dir(touqi_dir)),
    )
    if ingame_menu:
        qol_report: dict[str, Any] = {
            "mode": "ingame_runtime",
            "baked_into_game_bin": False,
            "qte_changed": 0,
            "qte_excluded": 0,
            "shake_processed": 0,
            "shake_modified": 0,
            "flash_processed": 0,
            "flash_modified": 0,
            "caution_events_checked": 0,
            "caution_events_tagged": 0,
            "caution_choices_tagged": 0,
            "puzzle_moves_replaced": 0,
            "puzzle_slot31_delta": 0,
            "default_cfg": default_cfg,
        }
    else:
        qol_opts = {
            "timeout_mult": timeout_mult,
            "calm_events": eff_calm_events,
            "caution_hints": bool(caution_hints),
            "puzzle_moves": bool(puzzle_moves),
            "theme": theme,
        }
        qol_report = apply_qol_to_orgdat(doc, qol_opts)

    new_game_bin = doc.to_bytes()
    # 왕복 재파싱 + 0x4c CRC32 검증
    verified_doc = OrgDat.from_bytes(new_game_bin, verify_crc=True)
    crc_at_4c = struct.unpack_from("<I", new_game_bin, 0x4C)[0]
    if crc_at_4c != verified_doc.stored_crc32:
        raise AssertionError(f"Game.bin CRC32 오프셋 불일치: 0x{crc_at_4c:08x} != 0x{verified_doc.stored_crc32:08x}")
    if ingame_menu:
        emit(
            f"  -> 순수 한패 Game.bin 검증 완료 (CRC=0x{verified_doc.stored_crc32:08x}, "
            f"인게임 초기값: theme={default_cfg['theme']}, "
            f"qteMult={default_cfg['qteMult']}, calm={default_cfg['horrorCalm']})"
        )
    else:
        emit(
            f"  -> Game.bin 검증 완료 (CRC=0x{verified_doc.stored_crc32:08x}, "
            f"QTE={qol_report['qte_changed']}건, 흔들림={qol_report['shake_modified']}건, "
            f"플래시={qol_report['flash_modified']}건, 신중={qol_report['caution_events_tagged']}곳, "
            f"퍼즐={qol_report['puzzle_moves_replaced']}곳)"
        )

    mall_ov, mall_applied = build_mall_bin_overrides(touqi_orig_dir, fallback_src_dir=fallback_data_dir)
    ko_stats["mall_bin_applied"] = mall_applied

    # 3) 폰트 프리셋 준비
    emit(f"[3/6] 폰트 프리셋 준비 중 ({font_preset})...")
    font_ov, font_meta = get_font_overrides(
        font_preset,
        touqi_dir=touqi_dir,
        cache_root=cache_dir / "fonts",
        steam_dir=resolved_game,
    )
    emit(f"  -> 폰트 준비 완료: {font_preset} ({font_meta.get('ttf_name', '')}, 캐시={font_meta.get('cached', False)})")

    # 4) 이미지 오버라이드 계층 수집
    base_img_dir = _touqi_images_dir(touqi_dir)
    ko_img_l, ko_img_u = collect_image_overrides(base_img_dir) if base_img_dir.is_dir() else ({}, {})
    if name_mode == "hanja":
        # 그림 속 이름도 한자 독음을 따라요(한패 설치기와 같은 겹치기)
        for key, fp in ko_patch.hanja_image_manifest(touqi_dir).items():
            (ko_img_u if key.startswith("https://") else ko_img_l)[key] = fp
    skins_cache_dir = (MODS_DIR / "skins" / "cache") if cache_dir == CACHE_DIR else (cache_dir / "skins")

    skin_ov: dict[str, Any] = {}
    if ingame_menu:
        emit("[4/6] 인게임 느슨한 에셋 캐시 확인 중 (팩에는 순수 한패+폰트만 반영)...")
        _ensure_ingame_loose_caches(
            touqi_dir=touqi_dir,
            resolved_game=resolved_game,
            skins_cache_dir=skins_cache_dir,
            log=emit,
        )
        skin_status = "ingame_loose"
    else:
        emit("[4/6] 정적 이미지 오버라이드 계층 수집 중 (한패 -> 스킨)...")
        skin_status = "skipped"
        if theme != "original":
            skins_mod = _optional_import("skins.build_skins")
            if skins_mod is not None and hasattr(skins_mod, "build_skin_overrides"):
                skin_ov = skins_mod.build_skin_overrides(
                    theme,
                    touqi_dir,
                    resolved_game,
                    skins_cache_dir,
                    replace_eyes=replace_eyes,
                ) or {}
                skin_status = f"loaded:{len(skin_ov)}"
                emit(f"  -> 스킨 레이어({theme}, 눈알 스킨 색={replace_eyes}): {len(skin_ov)}개")
            else:
                skin_status = "module_not_installed"
                emit("  -> [안내] skins.build_skins 모듈이 아직 없어 스킨 이미지 레이어는 건너뜁니다.")

    layers: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = [
        ("core_data", {GAME_BIN_PATH: new_game_bin, **mall_ov}, None),
        ("font", font_ov, None),
        ("ko_images", ko_img_l, ko_img_u),
        ("skins", skin_ov, None),
    ]
    merged_logical, merged_urls, layer_counts = merge_layered_overrides(
        layers,
        orig_dir=touqi_orig_dir,
        fallback_dir=fallback_data_dir,
    )
    emit(f"  -> 계층 합성 완료: 논리 {len(merged_logical)}개 + URL {len(merged_urls)}개 ({layer_counts})")

    # 5) 임시 스테이징 폴더에서 data00~05.bin + filemap.bin 빌드 & 무결성 검증
    emit("[5/6] 임시 스테이징 폴더에서 팩 빌드 및 무결성 검증 중...")
    link = _mods_link()
    make_dir = link.work_dir if hasattr(link, "work_dir") else (lambda prefix: tempfile.TemporaryDirectory(prefix=prefix))
    with make_dir("touqi-mods-stage-") as tmp:
        staging = Path(tmp)
        repack_report = repack_entries(
            src_dir=touqi_orig_dir,
            out_dir=staging,
            logical_overrides=merged_logical,
            url_overrides=merged_urls,
            fallback_src_dir=fallback_data_dir,
            verify_after=True,
        )
        written_packs: list[str] = list(repack_report["written_files"])
        emit(f"  -> 스테이징 빌드·검증 완료: 변경 팩 {written_packs}")

        if dry_run:
            _prepare_and_apply_engine_and_msyh(resolved_game, touqi_dir, dry_run=True, log=emit, font_src=font_src)
            loose_assets_report: dict[str, Any] | None = None
            ingame_runtime_report: dict[str, Any] | None = None
            save_cfg_sync: dict[str, Any] | None = None
            if ingame_menu and ingame_mod is not None and default_cfg is not None:
                # install_ingame_runtime 이 느슨한 에셋 배치(계획)까지 함께 수행하고 그 결과를 돌려줘요
                ingame_runtime_report = ingame_mod.install_ingame_runtime(
                    touqi_dir,
                    resolved_game,
                    MODS_DIR,
                    mod_backups_dir,
                    default_cfg=default_cfg,
                    dry_run=True,
                    screen=screen,
                )
                loose_assets_report = dict(ingame_runtime_report["assets"])
                save_cfg_sync = _sync_ingame_save_cfg(
                    resolved_game,
                    default_cfg,
                    keep=keep_ingame,
                    dry_run=True,
                    rollback_snapshots=None,
                    log=emit,
                )
                emit(
                    f"  -> [미리보기] 인게임 느슨한 에셋: "
                    f"스킨 {loose_assets_report['skin_count']}장×{len(loose_assets_report['skin_themes'])}테마, "
                    f"눈알 {loose_assets_report['eyes_count']}장"
                )
                emit(
                    f"  -> [미리보기] 인게임 런타임 JS 구문검증={_js_check_label(ingame_runtime_report['js_syntax_ok'])}, "
                    f"동적 bitmap.cmgl 검증={(ingame_runtime_report.get('shader_verify') or {}).get('ok', '미확인')}, "
                    f"touqi_mod_cfg 포맷검증={save_cfg_sync.get('format_verified')}"
                )
            emit("[6/6] [미리보기] 실제 게임 폴더는 전혀 수정하지 않았습니다.")
            return {
                "dry_run": True,
                "ingame_menu": ingame_menu,
                "game_dir": str(resolved_game),
                "options": {
                    "theme": theme,
                    "replace_eyes": replace_eyes,
                    "horror_calm": horror_calm,
                    "calm_events": eff_calm_events,
                    "timeout_mult": timeout_mult,
                    "caution_hints": caution_hints,
                    "puzzle_moves": puzzle_moves,
                    "font_preset": font_preset,
                    "screen_font": screen_font,
                    "name_mode": name_mode,
                    "text_outline": text_outline_mode,
                    "cute_audio": cute_audio,
                    "ingame_menu": ingame_menu,
                },
                "screen_font_sha256": _sha256_file(font_src) if font_src else "",
                "default_cfg": default_cfg,
                "layer_counts": layer_counts,
                "skin_status": skin_status,
                "qol_report": qol_report,
                "loose_assets": loose_assets_report,
                "ingame_runtime": ingame_runtime_report,
                "save_cfg_sync": save_cfg_sync,
                "font_meta": font_meta,
                "repack": repack_report,
                "ko_stats": ko_stats,
            }

        # 6) 원자적 교체 + 실패 시 자동 롤백
        emit("[6/6] 게임 폴더에 원자적으로 적용 중...")
        asset_data = resolved_game / "Asset" / "data"
        rollback_snapshots: list[tuple[Path, bytes]] = []
        pack_swap = _PackSwap(resolved_game)
        loose_swap = _PackSwap()
        loose_assets_report = None
        ingame_runtime_report = None
        save_cfg_sync = None
        shader_report: dict[str, Any] = {}
        _stop_if_running(touqi_dir)  # 만드는 사이에 게임을 켰을 수 있어요
        _check_prepared_game(resolved_game, touqi_dir, prepared)
        was_broken = _mark_begin(mod_backups_dir, _REMOVING.get() or "apply")

        try:
            # 6-a) 변경된 팩 교체 + 이전에 다른 모드가 건드렸다가 이번엔 미변경된 팩은 원본으로 정돈
            #      filemap.bin 과 dataNN.bin 은 짝이 맞아야 하므로 「전부 교체 / 전부 이전 그대로」로 처리
            pack_plan: list[tuple[Path, Path]] = []
            pack_labels: list[str] = []
            for pname in ALL_DATA_PACKS:
                dst = asset_data / pname
                if pname in written_packs:
                    pack_plan.append((staging / pname, dst))
                    pack_labels.append(f"  -> 적용됨: Asset/data/{pname}")
                else:
                    orig_bk = _find_original_pack_file(pname, touqi_orig_dir, mod_orig_dir)
                    if orig_bk is not None and (
                        not dst.is_file()
                        or dst.stat().st_size != orig_bk.stat().st_size
                        or _sha256_file(dst) != _sha256_file(orig_bk)
                    ):
                        pack_plan.append((orig_bk, dst))
                        pack_labels.append(f"  -> 미사용 팩 원본 정돈: Asset/data/{pname}")
            pack_swap.stage(pack_plan)
            _check_prepared_game(resolved_game, touqi_dir, prepared)
            pack_swap.swap()
            for line in pack_labels:
                emit(line)

            # 6-b) engine.cg · msyh.ttc 한패 정돈 (기존 런타임 주입이 있으면 먼저 깨끗한 한패로)
            _prepare_and_apply_engine_and_msyh(
                resolved_game, touqi_dir, dry_run=False, log=emit, rollback=rollback_snapshots, font_src=font_src
            )

            # 6-c) 셰이더: 항상 깨끗한 원본 셰이더에서 출발해 잔여 테마/정적 이펙트 셰이더 완전 제거
            #      (실패 시 「이전 상태」로 되돌릴 수 있게 지금 셰이더를 먼저 기억해 둬요 — 전부 수 KB)
            shader_root = resolved_game / "Asset" / "shader"
            if shader_root.is_dir():
                for sh_fp in sorted(shader_root.rglob("*.cmgl")):
                    if sh_fp.is_file() and not any(p == sh_fp for p, _ in rollback_snapshots):
                        rollback_snapshots.append((sh_fp, sh_fp.read_bytes()))
            _restore_all_mod_shaders_to_original(
                resolved_game, touqi_dir, mod_backups_dir, dry_run=False, log=emit
            )

            if ingame_menu and ingame_mod is not None and default_cfg is not None:
                # 롤백 안전을 위해 engine.cg 사전 스냅샷 확보
                eng_fp = resolved_game / "Asset" / "script" / "engine.cg"
                if eng_fp.is_file() and not any(p == eng_fp for p, _ in rollback_snapshots):
                    rollback_snapshots.append((eng_fp, eng_fp.read_bytes()))

                # install_ingame_runtime 이 느슨한 에셋 배치까지 함께 수행해요(중복 배치 호출 없음)
                ingame_runtime_report = ingame_mod.install_ingame_runtime(
                    touqi_dir,
                    resolved_game,
                    MODS_DIR,
                    mod_backups_dir,
                    default_cfg=default_cfg,
                    dry_run=False,
                    before_replace=loose_swap.protect,
                    screen=screen,
                )
                loose_assets_report = dict(ingame_runtime_report["assets"])
                emit(
                    f"  -> 느슨한 에셋 배치 완료: "
                    f"스킨 {loose_assets_report['skin_count']}장×{len(loose_assets_report['skin_themes'])}테마, "
                    f"눈알 {loose_assets_report['eyes_count']}장 "
                    f"(복사 {loose_assets_report['copied_files']} / 유지 {loose_assets_report['skipped_files']})"
                )
                cfg_path = resolved_game / "Asset" / "save" / settings.STORAGE_KEY
                if not cfg_path.exists():
                    loose_swap.protect(cfg_path)
                save_cfg_sync = _sync_ingame_save_cfg(
                    resolved_game,
                    default_cfg,
                    keep=keep_ingame,
                    dry_run=False,
                    rollback_snapshots=rollback_snapshots,
                    log=emit,
                )
                shader_report = {
                    "mode": "ingame_dynamic_bitmap",
                    "bitmap_size": ingame_runtime_report["bitmap_size"],
                    "bitmap_sha256": ingame_runtime_report["bitmap_sha256"],
                    "shader_verify": ingame_runtime_report.get("shader_verify"),
                }
                emit(
                    f"  -> 인게임 [모드 설정] 런타임 + 동적 bitmap.cmgl 설치 완료 "
                    f"(한패 UI 보존={ingame_runtime_report['preserved_v112_ko_ui']}, "
                    f"JS 구문검사={_js_check_label(ingame_runtime_report['js_syntax_ok'])})"
                )
            else:
                shader_mod = _optional_import("skins.patch_shaders")
                if shader_mod is not None and hasattr(shader_mod, "apply_shaders"):
                    shader_report = shader_mod.apply_shaders(
                        resolved_game,
                        mod_backups_dir,
                        horror_calm=horror_calm,
                        text_outline=text_outline_mode,
                    )
                    emit(f"  -> 셰이더 패치 적용 완료: calm={horror_calm}, outline={text_outline_mode}")
                else:
                    shader_report = _apply_vanilla_bitmap_outline(
                        resolved_game,
                        touqi_dir,
                        enable=(text_outline_mode != "off"),
                        dry_run=False,
                        log=emit,
                    )
                    shader_report["note"] = "skins.patch_shaders 모듈 미설치로 bitmap.cmgl 외곽선만 적용됨"

            active_state: dict[str, Any] = {
                "schema_version": 2,
                "mode": "modded",
                "ingame_menu": ingame_menu,
                "applied_at_utc": _utc_now(),
                "game_dir": str(resolved_game),
                "options": {
                    "theme": theme,
                    "replace_eyes": replace_eyes,
                    "horror_calm": horror_calm,
                    "calm_events": eff_calm_events,
                    "timeout_mult": timeout_mult,
                    "caution_hints": caution_hints,
                    "puzzle_moves": puzzle_moves,
                    "font_preset": font_preset,
                    "screen_font": screen_font,
                    "name_mode": name_mode,
                    "text_outline": text_outline_mode,
                    "cute_audio": cute_audio,
                    "ingame_menu": ingame_menu,
                },
                "screen_font_sha256": _sha256_file(font_src) if font_src else "",  # 한패를 다시 깔 때 이 글꼴이 우리 것인지 알아봐요
                "body_font_sha256": link.font_mark(font_ov) if font_preset != "pixel" and hasattr(link, "font_mark") else "",
                "default_cfg": default_cfg,
                "layer_counts": layer_counts,
                "skin_status": skin_status,
                "written_packs": written_packs,
                "qol_report": qol_report,
                "shader_report": shader_report,
                "loose_assets": loose_assets_report,
                "ingame_runtime": ingame_runtime_report,
                "save_cfg_sync": save_cfg_sync,
                "font_meta": {
                    "preset": font_preset,
                    "ttf_name": font_meta.get("ttf_name", ""),
                },
                "backup_added": bk_info["added"],
            }
            # 모드 빼기가 끝나기 전까지 마지막 조합 기록을 그대로 둬요.
            if not _REMOVING.get():
                _atomic_write_json(mod_backups_dir / "active-mods.json", active_state)
        except BaseException as exc:
            emit(f"[경고] 적용 중 오류가 발생해 변경 파일을 이전 상태로 자동 롤백합니다: {exc}")
            _report_rollback(loose_swap, emit)
            undone = True
            for fp, prev_bytes in reversed(rollback_snapshots):
                try:
                    _atomic_write_bytes(fp, prev_bytes)
                except BaseException as rb_exc:
                    undone = False
                    emit(f"  [경고] 파일 롤백 실패({fp.name}): {rb_exc}")
            _report_rollback(pack_swap, emit)
            if undone and not pack_swap.failed and not loose_swap.failed and not was_broken:
                _mark_finish(mod_backups_dir)
            raise
        else:
            pack_swap.commit()
            loose_swap.commit()

    if _REMOVING.get():
        return active_state
    _save_ko_name_mode(touqi_dir, name_mode, emit, buildid=backup_build or game_build)
    _mark_finish(mod_backups_dir)
    # 새 설정과 게임 파일을 맞춘 뒤에만 옛 꾸미기를 걷어요.
    if hasattr(link, "remove_retired"):
        try:
            retired = link.remove_retired(resolved_game)
            if retired:
                emit(f"  -> 이제 쓰지 않는 옛 꾸미기 그림과 소리를 지웠어요 ({retired:,}개)")
        except OSError as exc:
            emit(f"[경고] 옛 꾸미기를 일부 남겼어요. 다음에 적용할 때 다시 정리해요. {exc}")
    emit("[완료] 선택한 모드 적용과 검증을 마쳤어요.")
    return active_state


def _js_check_label(val: Any) -> str:
    return "생략(Node.js 없음)" if val is None else str(val)


def _last_options(active: dict[str, Any] | None) -> dict[str, Any] | None:
    """모드를 빼기 직전에 고른 조합. 다시 켤 때 「빼기 전 조합 불러오기」로 써요."""
    if not isinstance(active, dict):
        return None
    options = active.get("options") if active.get("mode") == "modded" else active.get("last_options")
    return dict(options) if isinstance(options, dict) and options else None


def _keep_game_menu(game_dir: Path, touqi_dir: Path, mod_backups_dir: Path, ingame_mod: Any | None, emit: LogFn) -> bool:
    """모드를 뺀 한패 위에 게임 안 [모드 설정] 화면을 다시 얹어요(한패 설치기와 같은 방법 · 처음 값은 원작 그대로).

    설정 화면을 빼고 깐 사람(`--no-mod-menu`)에게는 안 얹어요. 못 얹어도 한패는 그대로예요.
    """
    try:
        record = _load_json_object(Path(mod_backups_dir).parent / "installed-version.json", "설치 기록")
    except (RuntimeError, OSError):
        record = {}
    if ingame_mod is None or record.get("mod_menu") is False:
        return False
    changes = _PackSwap()
    try:
        for rel in ("Asset/script/engine.cg", "Asset/shader/bitmap.cmgl"):
            check_child(game_dir, game_dir / rel)
            changes.protect(game_dir / rel)
        ingame_mod.install_ingame_runtime(touqi_dir, game_dir, MODS_DIR, mod_backups_dir, skins=False,
                                          before_replace=changes.protect)
    except BaseException as exc:
        _report_rollback(changes, emit)
        if changes.failed:
            raise RuntimeError("설정 화면을 복구하지 못했어요. 프로그램을 닫고 고치기를 다시 눌러 주세요.") from exc
        if not isinstance(exc, Exception):
            raise
        emit(f"[안내] 게임 안 [모드 설정] 화면은 넣지 못했어요. 한국어 패치는 그대로예요: {exc}")
        return False
    changes.commit()
    emit("  -> 게임 안 [모드 설정] 화면은 남겨 뒀어요(처음 값은 원작 그대로)")
    return True


@_locked_when_writing
def repair_mods(
    *,
    game_dir: Path | str | None = None,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """도중에 끊긴 작업을 풀어요.

    모드 적용이 끊겼으면 마지막으로 끝까지 적용된 조합으로, 모드 빼기 · 원작 복구가 끊겼으면 그 일을 마저 해요.
    """
    emit = log or (lambda msg: print(msg))
    link = _mods_link()
    resolved_game = discover_steam_game_dir(game_dir)
    if resolved_game is None:
        raise FileNotFoundError("Steam 《頭七》 설치 폴더를 찾지 못했습니다. --game-dir로 지정해 주세요.")
    if link is None or not hasattr(link, "interrupted"):
        raise RuntimeError("중단 기록을 읽는 도구가 없어요. 같은 판의 설치 묶음을 모두 풀고 다시 실행해 주세요.")
    what = link.interrupted(Path(mod_backups_dir).parent, resolved_game)
    if not what:
        emit("[안내] 끊긴 작업이 없어요. 고칠 것이 없어요.")
        return {"repaired": False}
    common: dict[str, Any] = {"game_dir": resolved_game, "touqi_dir": touqi_dir, "mod_backups_dir": mod_backups_dir, "log": emit}
    if what == "restore":
        emit("[고치기] 원작으로 되돌리다 끊겼어요. 마저 되돌려요...")
        return {**restore_mods(target="original", **common), "repaired": True}
    if what == "install":
        raise RuntimeError("한국어 패치 설치가 도중에 끊겼어요. install.bat 을 다시 누르면 처음부터 깨끗하게 깔아요.")
    active = _read_active_mods(mod_backups_dir)
    installation = Path(mod_backups_dir).parent
    if (what != "restore-ko"
            and (link.is_restored(installation) or
                 ((active or {}).get("mode") == "original" and not (installation / "installed-version.json").exists()))):
        emit("[고치기] 원작 파일이 어긋나 있어요. 원작으로 다시 맞춰요...")
        return {**restore_mods(target="original", **common), "repaired": True}
    if what != "restore-ko" and (active or {}).get("mode") not in ("modded", "ko_vanilla", "original"):
        raise RuntimeError("마지막 설정 기록을 읽지 못했어요. 지금 설정을 지우지 않았어요. 원하는 조합을 다시 골라 적용해 주세요.")
    if active and active.get("mode") == "modded" and what != "restore-ko":
        emit("[고치기] 모드를 적용하다 끊겼어요. 마지막으로 끝까지 적용된 조합으로 다시 맞춰요...")
        known = set(inspect.signature(apply_mods).parameters) - {*common, "cache_dir", "dry_run", "keep_ingame"}
        options = {k: v for k, v in (_last_options(active) or {}).items() if k in known}
        if not options:
            raise RuntimeError("이전 기록에 복구할 설정이 없어요. 조합을 다시 골라 적용해 주세요.")
        try:
            res = apply_mods(**options, **common, keep_ingame=tuple(settings.default_cfg()))
        except json.JSONDecodeError as exc:
            raise RuntimeError("설치 자료 목록을 읽을 수 없어요. 기존 설정은 그대로 두고 설치 자료를 확인해 주세요.") from exc
        except (ValueError, TypeError, OverflowError) as exc:
            raise RuntimeError(f"이전 설정 기록으로 복구하지 못했어요. 조합을 다시 골라 적용해 주세요. {exc}") from exc
    else:
        emit("[고치기] 도중에 끊겼어요. 모드를 뺀 한국어 패치로 깨끗하게 맞춰요...")
        res = restore_mods(target="ko", keep_settings=what != "restore-ko", **common)
    return {**res, "repaired": True}


@_locked_when_writing
def restore_mods(
    *,
    target: str,
    game_dir: Path | str | None = None,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
    name_mode: str | None = None,
    dry_run: bool = False,
    keep_settings: bool = False,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """`target='ko'`(순정 한패) 또는 `target='original'`(중국어 원작)으로 복구합니다."""
    _ensure_import_paths(touqi_dir)
    emit = log or (lambda msg: print(msg))

    target = str(target or "").strip().lower()
    if target not in ("ko", "original"):
        raise ValueError(f"지원하지 않는 복구 대상입니다: {target!r} (허용: ko, original)")
    _require_touqi_dir(touqi_dir)
    cleanup_tool = _mods_link() if target == "ko" and not dry_run else None
    if target == "ko" and not dry_run and not callable(getattr(cleanup_tool, "remove_assets", None)):
        raise RuntimeError("정리 도구가 없어 모드를 그대로 뒀어요. 같은 판의 한패와 모드팩을 함께 풀어 주세요.")

    resolved_game = discover_steam_game_dir(game_dir)
    if resolved_game is None or not resolved_game.is_dir():
        raise FileNotFoundError("Steam 《頭七》 설치 폴더를 찾지 못했습니다. --game-dir로 지정해 주세요.")

    if not dry_run:
        if target == "ko":
            _require_finished_install(touqi_dir, mod_backups_dir, resolved_game)
        _stop_if_running(touqi_dir)

    # 게임이 업데이트됐으면 옛 백업으로 덮지 않아요(적용과 같은 규칙)
    build_ok, backup_build, game_build = check_steam_build(resolved_game, touqi_dir)
    if build_ok is None:
        if not dry_run:
            link = _mods_link()
            if hasattr(link, "missing_steam_build_message"):
                missing = link.missing_steam_build_message(resolved_game, game_build)
                if missing:
                    raise RuntimeError(missing)
            if game_build and not backup_build:
                raise RuntimeError("백업한 게임 판을 알 수 없어요. install.bat으로 한패의 원본을 먼저 확인해 주세요.")
        emit("[경고] 게임 판 번호를 확인할 수 없어요. 백업 목록과 게임 파일을 대조해요.")
    if build_ok is False and os.environ.get("TOUQI_IGNORE_BUILDID") != "1":
        message = _steam_build_restore_message(backup_build, game_build)
        if not dry_run:
            raise RuntimeError(message)
        emit(f"[경고] {message}")
    if not dry_run:
        recover_interrupted_swap(resolved_game, emit)
        prepared = (backup_build, game_build, _filemap_signature(resolved_game))

    if target == "ko":
        action = "apply" if keep_settings else "restore-ko"
        _require_packages()  # 한패를 다시 빌드해요. 게임 파일을 건드리기 전에 확인해요
        ingame_mod = _optional_import("ingame.patch_ingame_menu")
        before = _read_active_mods(mod_backups_dir)
        # engine.cg 를 건드리기 전에 백업부터 확인해요
        ensure_mod_backups(resolved_game, touqi_dir=touqi_dir, mod_backups_dir=mod_backups_dir, dry_run=True)
        eff_name_mode = name_mode or _read_installed_ko_name_mode(touqi_dir)
        if not dry_run:
            _check_prepared_game(resolved_game, touqi_dir, prepared)
        emit(f"[복구] 순정 한국어 패치({eff_name_mode}) 상태로 되돌립니다...")
        if ingame_mod is not None and hasattr(ingame_mod, "restore_ingame_runtime") and not dry_run:
            if (mod_backups_dir / "ingame").is_dir():
                _mark_begin(mod_backups_dir, action)  # 다시 중단돼도 설정 보존 여부를 기억해요.
                try:
                    ig_res = ingame_mod.restore_ingame_runtime(
                        resolved_game, mod_backups_dir, keep_v112_ko=True
                    )
                    emit(
                        f"  -> 인게임 런타임 원복 완료 (engine={ig_res['engine_mode']}, "
                        f"bitmap={ig_res['bitmap_mode']})"
                    )
                except Exception as exc:
                    emit(f"  [안내] 인게임 런타임 원복 폴백 처리: {exc}")
        # 모드·스킨·QoL·인게임 메뉴 전부 OFF + 픽셀 폰트 + 한패 bitmap 외곽선 ON으로 빌드
        removing = _REMOVING.set(action)
        try:
            res = apply_mods(
                game_dir=resolved_game,
                touqi_dir=touqi_dir,
                mod_backups_dir=mod_backups_dir,
                theme="original",
                replace_eyes=False,
                horror_calm="off",
                calm_events="off",
                timeout_mult=1.0,
                caution_hints=False,
                puzzle_moves=False,
                font_preset="pixel",
                name_mode=eff_name_mode,
                text_outline="standard",
                ingame_menu=False,
                dry_run=dry_run,
                log=emit,
            )
        finally:
            _REMOVING.reset(removing)
        # 순정 한패 복구 시 bitmap.cmgl이 정확히 한패 외곽선 SHA-256인지 최종 보증
        _apply_vanilla_bitmap_outline(
            resolved_game,
            touqi_dir,
            enable=True,
            dry_run=dry_run,
            log=emit,
        )
        if not dry_run:
            res["mode"] = "ko_vanilla"
            res["leftovers"] = True
            last = _last_options(before)
            if last:
                res["last_options"] = last
            _atomic_write_json(mod_backups_dir / "active-mods.json", res)
            _save_ko_name_mode(touqi_dir, eff_name_mode, emit, buildid=backup_build or game_build)
            # 상태를 먼저 적고 그림을 지워요. 지우다 끊겨도 게임은 멀쩡하고, 다시 누르면 마저 지워요
            try:
                removed = cleanup_tool.remove_assets(resolved_game, settings=not keep_settings)
            except OSError as exc:
                action_label = "고치기" if keep_settings else "모드 빼기"
                raise RuntimeError("한국어 패치는 되돌렸지만 모드 자료가 남았어요. "
                                   f"게임과 다른 창을 닫고 「{action_label}」를 다시 눌러 주세요.") from exc
            res["leftovers"] = False
            if removed:
                emit(f"  -> 게임 폴더에 풀어 둔 모드 그림 · 소리 · 설정을 지웠어요 ({removed:,}개)")
            res["removed_mod_assets"] = removed
            res["ingame_menu"] = res["options"]["ingame_menu"] = _keep_game_menu(
                resolved_game, touqi_dir, mod_backups_dir, ingame_mod, emit
            )
            _atomic_write_json(mod_backups_dir / "active-mods.json", res)
            _mark_finish(mod_backups_dir)
        emit("[완료] 모드를 모두 뺐어요. 한국어 패치는 그대로예요.")
        return res

    # target == "original": 완전 중국어 원작 복구
    emit("[복구] 원본 백업 무결성을 검증하고 중국어 원작 상태로 복구합니다...")
    originals, blocked, font_problem = _collect_originals(resolved_game, touqi_dir, mod_backups_dir)
    if blocked:
        raise RuntimeError(
            "다음 파일은 되돌릴 원본 백업이 없어서, 아무것도 바꾸지 않고 멈췄어요:\n"
            + "\n".join(f"  - {line}" for line in blocked)
            + f"\n  해결: {STEAM_VERIFY_HELP}를 돌리면 전부 원본으로 돌아와요."
        )

    todo = [
        (g_rel, src, sha)
        for g_rel, (src, sha) in sorted(originals.items())
        if not ((resolved_game / g_rel).is_file() and _sha256_file(resolved_game / g_rel) == sha)
    ]
    if dry_run:
        for g_rel, _src, _sha in todo:
            emit(f"  -> [미리보기] 복구 예정: {g_rel}")
    else:
        # 팩 · 셰이더 · 엔진 · 글꼴을 한 묶음으로 바꿔요. 하나라도 실패하면 전부 이전 그대로예요
        swap = _PackSwap(resolved_game)
        was_broken = _mark_begin(mod_backups_dir, "restore")
        try:
            swap.stage([(src, resolved_game / g_rel) for g_rel, src, _sha in todo])
            _stop_if_running(touqi_dir)
            _check_prepared_game(resolved_game, touqi_dir, prepared)
            swap.swap()
            for g_rel, _src, sha in todo:
                if _sha256_file(resolved_game / g_rel) != sha:
                    raise IOError(f"복구 후 SHA-256 불일치: {g_rel}")
                emit(f"  -> 복구됨: {g_rel}")
        except BaseException as exc:
            emit(f"[경고] 복구 중 오류가 발생해 이전 상태로 되돌립니다: {exc}")
            _report_rollback(swap, emit)
            if not swap.failed and not was_broken:
                _mark_finish(mod_backups_dir)
            raise
        swap.commit()

    removed_assets, leftovers = 0, False
    if not dry_run:
        with contextlib.suppress(ImportError):
            import mods_link  # type: ignore

            leftovers = True
            try:
                removed_assets = mods_link.remove_assets(resolved_game, settings=True)
                leftovers = False
            except OSError as exc:  # 게임 파일은 이미 원작이에요. 남은 그림은 게임이 안 읽어요
                emit(f"[경고] 모드 그림을 다 지우지 못했어요. 게임에는 영향이 없고, 다시 되돌리면 마저 지워요: {exc}")
    result = {
        "schema_version": 1,
        "mode": "original",
        "dry_run": dry_run,
        "restored_at_utc": _utc_now(),
        "game_dir": str(resolved_game),
        "restored_files": [g_rel for g_rel, _src, _sha in todo],
        "removed_mod_assets": removed_assets,
        "leftovers": leftovers,
        "unrestored_files": ["Asset/font/msyh.ttc"] if font_problem else [],
    }
    if not dry_run:
        last = _last_options(_read_active_mods(mod_backups_dir))
        if last:
            result["last_options"] = last
        _atomic_write_json(mod_backups_dir / "active-mods.json", result)
        link = _mods_link()
        if hasattr(link, "mark_restored"):
            try:
                link.mark_restored(Path(mod_backups_dir).parent, ["Asset/font/msyh.ttc"] if font_problem else None)
            except OSError as exc:
                raise RuntimeError("원작 파일을 되돌린 뒤 설치 기록을 남기지 못했어요. "
                                   "실행하기 전에 고치기를 눌러 원작 복구를 마쳐 주세요.") from exc
        _mark_finish(mod_backups_dir)
    if font_problem:
        message = (
            f"글꼴 Asset/font/msyh.ttc 는 {font_problem} 상태라 되돌릴 수 없어요. 나머지 {len(todo)}개 파일은 원본으로 "
            f"{'되돌릴 수 있어요' if dry_run else '되돌렸어요'}.\n"
            f"  해결: {STEAM_VERIFY_HELP}를 돌리면 글꼴도 원본으로 돌아와요."
        )
        if not dry_run:
            raise RuntimeError(message)
        emit(f"[경고] {message}")
    if not dry_run:
        emit(f"[완료] 중국어 원작 상태로 복구를 마쳤어요! (복구 파일 {len(todo)}개)")
    else:
        emit(f"[미리보기] 원작 복구 예정 파일: {len(todo)}개 (실제 변경 없음)")
    return result


def _collect_originals(
    game_dir: Path,
    touqi_dir: Path,
    mod_backups_dir: Path,
) -> tuple[dict[str, tuple[Path, str]], list[str], str | None]:
    """원작 복구에 쓸 원본을 모두 찾아 검증합니다. 게임 폴더는 읽기만 해요.

    반환: `({게임 상대 경로: (원본 파일, SHA-256)}, 원본이 없어 복구를 막는 파일 설명들, 글꼴을 못 되돌리는 까닭)`.
    백업이 없어도 지금 게임 파일이 이미 원본이면 막지 않습니다.
    """
    import patch_bitmap_shader as pbs  # type: ignore
    import patch_engine_cg as pec  # type: ignore
    from pack import parse_filemap  # type: ignore

    bk_root = _touqi_backups_dir(touqi_dir)
    touqi_map = _verify_touqi_backups(touqi_dir)
    mod_map = _verify_mod_manifest(mod_backups_dir)
    originals: dict[str, tuple[Path, str]] = {}
    blocked: list[str] = []

    # 1) 백업 목록에 있는 파일(같은 파일은 한패 백업이 우선). 옛 백업에 든 모드 셰이더는 원본으로 안 써요
    for g_rel, info in {**mod_map, **touqi_map}.items():
        variant = _shader_file_variant(g_rel, info["abs_backup"])
        if variant is None:
            originals[g_rel] = (info["abs_backup"], info["sha256"])
        elif not (game_dir / g_rel).is_file():
            blocked.append(f"{g_rel} (옛 백업에 든 모드 셰이더: {variant})")

    # 2) 팩: 원본 색인과 크기가 맞는지 확인
    fm_info = touqi_map.get("Asset/data/filemap.bin")
    if fm_info is None:
        blocked.append("Asset/data/filemap.bin (한패 백업 목록에 없음)")
    else:
        entries = parse_filemap(Path(fm_info["abs_backup"]).read_bytes())
        for pname in ALL_DATA_PACKS:
            if pname == "filemap.bin":
                continue
            g_rel = f"Asset/data/{pname}"
            fp = originals[g_rel][0] if g_rel in originals else game_dir / g_rel
            why = _pack_size_problem(entries, pname, fp) if fp.is_file() else "파일 없음"
            if why:
                blocked.append(f"{g_rel} ({why})")

    # 3) 셰이더: 백업이 없는데 모드 셰이더가 깔려 있으면 막아요
    shader_root = game_dir / "Asset" / "shader"
    for fp in sorted(shader_root.rglob("*.cmgl")):
        g_rel = f"Asset/shader/{fp.relative_to(shader_root).as_posix()}"
        variant = _shader_file_variant(g_rel, fp)
        if g_rel not in originals and variant:
            blocked.append(f"{g_rel} (모드 셰이더: {variant})")

    def pick(g_rel: str, candidates: tuple[Path, ...], expected: str | None) -> str | None:
        """해시가 맞는 첫 후보를 원본으로 씁니다. 원본이 없고 지금 파일도 원본이 아니면 까닭을 반환해요."""
        if g_rel in originals and (expected is None or originals[g_rel][1] == expected):
            return None
        found = [(fp, _sha256_file(fp)) for fp in candidates if fp.is_file()]
        for fp, sha in found:
            if expected is None or sha == expected:
                originals[g_rel] = (fp, sha)
                return None
        originals.pop(g_rel, None)
        cur = game_dir / g_rel
        if expected is not None and cur.is_file() and _sha256_file(cur) == expected:
            return None
        return "원본 백업이 손상된" if found else "원본 백업이 없는"

    # 4) bitmap.cmgl · engine.cg · msyh.ttc: 정해진 원본 해시와 대조
    g_rel = "Asset/shader/bitmap.cmgl"
    why = pick(g_rel, (bk_root / "original" / "bitmap.cmgl",), pbs.ORIGINAL_SHA256)
    if why:
        blocked.append(f"{g_rel} ({why} 파일)")

    spec_path = _touqi_translations_dir(touqi_dir) / "engine-ui.json"
    engine_sha = pec.load_patch_spec(spec_path).expected_sha256 if spec_path.is_file() else None
    g_rel = "Asset/script/engine.cg"
    why = pick(
        g_rel,
        (bk_root / "original" / "engine.cg", mod_backups_dir / "ingame" / "engine.original.cg"),
        engine_sha,
    )
    if why:
        blocked.append(f"{g_rel} ({why} 파일)")

    # 한패 설치기는 글꼴을 backup/msyh.ttc 에, 옛 판은 original/msyh.ttc 에 둬요
    font_problem = pick(
        "Asset/font/msyh.ttc",
        (bk_root / "msyh.ttc", bk_root / "original" / "msyh.ttc"),
        EXPECTED_MSYH_SHA256,
    )
    return originals, blocked, font_problem


def _add_apply_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--game-dir", type=Path, default=None, help="Steam 게임 폴더(미지정 시 자동 탐지)")
    p.add_argument(
        "--ingame-menu",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="인게임 [모드 설정] 실시간 메뉴 설치 (기본 켜짐, 정적 팩 베이킹은 --no-ingame-menu)",
    )
    p.add_argument(
        "--theme",
        choices=tuple(THEME_ALIASES.keys()),
        default=DEFAULT_THEME,
        help=f"UI/배경 스킨 테마 ({' | '.join(VALID_THEMES)} · 기본 {DEFAULT_THEME})",
    )
    p.add_argument("--replace-eyes", action="store_true", help="눈알 그림을 모양은 그대로 두고 스킨 색으로 칠하기(원작 스킨은 그대로)")
    p.add_argument("--horror-calm", choices=VALID_CALM_MODES, default="off", help="공포 연출·셰이더 완화 단계")
    p.add_argument(
        "--calm-events",
        choices=VALID_CALM_MODES,
        default=None,
        help="흔들림/플래시 이벤트 완화 단계(미지정 시 --horror-calm과 동일)",
    )
    p.add_argument("--timeout-mult", type=float, default=1.0, help="QTE 제한시간 배수 (0: 무제한[인게임], 1/2/3)")
    p.add_argument("--caution-hints", action="store_true", help="죽음/중요 선택지 10곳 [신중] 표식 추가")
    p.add_argument("--puzzle-moves", action="store_true", help="오장 퍼즐 이동 횟수 5회 -> 9회 확대")
    p.add_argument("--font", choices=VALID_FONT_PRESETS, default="pixel", help="게임 본문 비트맵 폰트")
    p.add_argument("--screen-font", choices=("malgun", "chosungu", "own"), default="malgun", help="대화방 · 모드 창 글꼴(malgun: 맑은 고딕 | chosungu: 조선굴림 | own: 내 글꼴)")
    p.add_argument("--name-mode", choices=VALID_NAME_MODES, default="hanja", help="인물 이름 표기")
    p.add_argument(
        "--text-outline",
        choices=VALID_TEXT_OUTLINE_MODES,
        default="standard",
        help="밝은 글자 외곽선 강도 (off | standard | strong)",
    )
    p.add_argument("--no-text-outline", action="store_true", help="밝은 글자 외곽선 끄기 (--text-outline off)")
    p.add_argument(
        "--cute-audio",
        choices=VALID_CUTE_AUDIO,
        default="off",
        help="무서운 소리 (off: 원작 | mute_horror: 공포음 무음)",
    )


def _harden_stdio() -> None:
    """출력이 cp949 파이프·파일로 나갈 때 못 적는 글자(간체자·이모지 경로 등) 때문에 죽지 않게 합니다."""
    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if enc in ("utf8", "utf8sig"):
            continue
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _harden_stdio()
    parser = argparse.ArgumentParser(description="《두칠(頭七)》 통합 모드 매니저")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_status = sub.add_parser("status", help="현재 설치 상태와 백업·모듈 가용성 확인")
    p_status.add_argument("--game-dir", type=Path, default=None)
    p_status.add_argument("--json", action="store_true", dest="as_json")

    p_preview = sub.add_parser("preview", help="실제 게임 폴더를 수정하지 않고 빌드/검증 미리보기")
    _add_apply_options(p_preview)

    p_apply = sub.add_parser("apply", help="선택한 모드 조합을 게임 폴더에 적용")
    _add_apply_options(p_apply)
    p_apply.add_argument("--dry-run", action="store_true", help="스테이징 빌드·검증만 수행(게임 폴더 무수정)")

    p_restore = sub.add_parser("restore", help="순정 한패(ko) 또는 중국어 원작(original)으로 복구")
    p_restore.add_argument("--target", choices=("ko", "original"), required=True, help="복구 대상")
    p_restore.add_argument("--game-dir", type=Path, default=None)
    p_restore.add_argument("--name-mode", choices=VALID_NAME_MODES, default=None, help="ko 복구 시 이름 표기")
    p_restore.add_argument("--dry-run", action="store_true")

    p_repair = sub.add_parser("repair", help="도중에 끊긴 모드 적용 · 복구를 고치기")
    p_repair.add_argument("--game-dir", type=Path, default=None)

    sub.add_parser("packages", help="모드에 필요한 부품이 없으면 물어보고 받기")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "packages":
            return 0 if offer_packages() else 1
        adopt_old_state(game_dir=getattr(args, "game_dir", None))
        if args.cmd == "status":
            st = get_status(game_dir=args.game_dir)
            if args.as_json:
                print(json.dumps(st, ensure_ascii=False, indent=2))
            else:
                print(f"게임 폴더: {st['game_dir'] or '찾지 못함'}")
                print(f"Touqi.exe 실행 중: {'예 (종료 필요)' if st['touqi_running'] else '아니요'}")
                print(f"한패 백업: {'정상' if st['touqi_backup_ok'] else '미확인'} ({st['touqi_backup_count']}개)")
                print(f"모드 백업: {'존재' if st['mod_backup_exists'] else '최초 적용 시 자동 생성'} ({st['mod_backup_count']}개)")
                print(f"사용 가능 모듈: {st['modules']}")
                print(f"현재 적용 상태: {(st['active_mods'] or {}).get('mode', '기록 없음')}")
            return 0

        if args.cmd in ("preview", "apply"):
            is_dry = args.cmd == "preview" or bool(getattr(args, "dry_run", False))
            res = apply_mods(
                game_dir=args.game_dir,
                theme=args.theme,
                replace_eyes=bool(args.replace_eyes),
                horror_calm=args.horror_calm,
                calm_events=args.calm_events,
                timeout_mult=args.timeout_mult,
                caution_hints=bool(args.caution_hints),
                puzzle_moves=bool(args.puzzle_moves),
                font_preset=args.font,
                screen_font=args.screen_font,
                name_mode=args.name_mode,
                text_outline="off" if bool(args.no_text_outline) else args.text_outline,
                cute_audio=args.cute_audio,
                ingame_menu=bool(args.ingame_menu),
                dry_run=is_dry,
            )
            if is_dry:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "repair":
            repair_mods(game_dir=args.game_dir)
            return 0

        if args.cmd == "restore":
            restore_mods(
                target=args.target,
                game_dir=args.game_dir,
                name_mode=args.name_mode,
                dry_run=bool(args.dry_run),
            )
            return 0
    except ModuleNotFoundError as exc:
        print(f"[오류] 필요한 파이썬 모듈을 찾지 못했어요: {exc.name}", file=sys.stderr)
        print("        「모드-설정.bat」을 열고 맨 위의 「지금 받기」를 눌러 주세요.", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
