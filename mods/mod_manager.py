"""《두칠(頭七)》 통합 모드 매니저 (CLI + 라이브러리).

한패(`hanja`/`pinyin`) 위에 QoL · 폰트 프리셋 · 테마 스킨 · 리본 · 셰이더를
안전하게 계층 합성하고, 실패 시 자동 롤백하며, 순정 한패(ko) 또는 중국어 원작(original)으로
언제든 깨끗하게 복구합니다.

사용 예:
  python -B mod_manager.py status
  python -B mod_manager.py preview --theme princess --ribbon pink --timeout-mult 2.0
  python -B mod_manager.py apply --theme princess --ribbon pink --font serif --timeout-mult 2.0 --caution-hints --puzzle-moves --calm-events soft
  python -B mod_manager.py restore --target ko
  python -B mod_manager.py restore --target original
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import contextlib
import datetime
import functools
import hashlib
import importlib
import importlib.util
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
    copy_writable,
    is_same_path,
    keep_copy,
    lock_folders,
    remove_file,
    replace_file,
)

STEAM_APPID = 3686930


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
EXPECTED_MSYH_SHA256 = "d79c55e68b1131eea0cc1c47be4f572d964f28c682e143db2ad09c1e4cb07a3f"

# 고를 수 있는 스킨의 원본은 mods/ingame/palettes.json(판) · options/10-skin.json(옛 이름)이에요
VALID_THEMES: tuple[str, ...] = tuple(p["id"] for p in settings.palettes()["palettes"] if p["status"] == "ready")
THEME_ALIASES: dict[str, str] = {t: t for t in VALID_THEMES} | next(
    o["aliases"] for o in settings.schema()["options"] if o["key"] == "theme"
)
VALID_RIBBON_STYLES: tuple[str, ...] = (
    "off",
    "auto",
    "touqi",
    "pastel",
    "pink",
    "rose_gold",
    "mint_lavender",
    "side_clip",
)
VALID_CALM_MODES: tuple[str, ...] = ("off", "soft", "zero")
VALID_TEXT_OUTLINE_MODES: tuple[str, ...] = ("off", "standard", "strong")
VALID_FONT_PRESETS: tuple[str, ...] = ("pixel", "gothic", "serif", "phone")
VALID_NAME_MODES: tuple[str, ...] = ("hanja", "pinyin")
VALID_CUTE_PARTICLES: tuple[str, ...] = ("off", "soft", "sparkle")
VALID_MINI_MASCOTS: tuple[str, ...] = ("off", "fox", "bunny", "cat")
VALID_CUTE_AUDIO: tuple[str, ...] = ("off", "cute", "mute_horror")


def build_ingame_default_cfg(
    *,
    theme: str,
    ribbon_style: str,
    replace_eyes: bool,
    horror_calm: str,
    timeout_mult: float,
    caution_hints: bool,
    puzzle_moves: bool,
    text_outline_mode: str,
    cute_particles: str = "off",
    cheek_blush: bool = False,
    mini_mascot: str = "off",
    speaker_symbol: bool = False,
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
        "ribbon": ribbon_style != "off",
        "replaceEyes": bool(replace_eyes),
        "horrorCalm": horror_calm,
        "qteMult": qte_mult,
        "cautionHints": bool(caution_hints),
        "puzzleMoves": bool(puzzle_moves),
        "textOutline": text_outline_mode,
        "cuteParticles": cute_particles,
        "cheekBlush": bool(cheek_blush),
        "miniMascot": mini_mascot,
        "speakerSymbol": bool(speaker_symbol),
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
        for src, dst in plan:
            if is_same_path(src, dst):
                raise ValueError(f"원본과 대상 경로가 같습니다(자기 덮어쓰기 차단): {dst}")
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
            # 못 지우면 끝났다고 적어요. 그것도 안 되면 아래에서 이전 파일을 지워서, 다음 실행이 되돌릴 것이 없게 해요
            with contextlib.suppress(OSError):
                _atomic_write_json(self._journal, {"schema_version": 1, "done": True, "files": []})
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
    folders += [p for p in (asset / "shader").rglob("*") if p.is_dir()]
    prevs: dict[str, dict[Path, Path]] = {}  # 교체 번호 -> {대상: 이전 파일}
    junk: list[Path] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for fp in folder.iterdir():
            m = _SWAP_LEFTOVER_RE.match(fp.name)
            if m is None or not fp.is_file():
                continue
            if m.group("kind") == "prev":
                prevs.setdefault(m.group("tag"), {})[folder / m.group("name")] = fp
            else:
                junk.append(fp)

    restored: list[str] = []
    for journal in sorted((asset / "data").glob(f"{_SWAP_JOURNAL_PREFIX}*.json")):
        mine = prevs.pop(journal.name[len(_SWAP_JOURNAL_PREFIX) : -len(".json")], {})
        record = _load_json_object(journal, "교체 기록")
        if record.get("done"):
            junk += [*mine.values(), journal]
            continue
        placed = {game_dir / str(e["path"]): e for e in record.get("files") or []}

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
                if not entry["existed"] and dst.is_file() and is_ours(dst):
                    remove_file(dst)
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
_WRITE_LOCK_STATE: dict[str, Any] = {"owner": None, "depth": 0, "held": None}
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
    with _WRITE_LOCK_GUARD:
        if st["depth"] > 0:
            if st["owner"] != me:
                raise RuntimeError(_BUSY_MESSAGE)
            st["depth"] += 1
        else:
            link = _mods_link()
            folders = [Path(mod_backups_dir), *([Path(game_dir)] if game_dir else [])]
            held = link.write_lock(*folders) if link is not None else lock_folders(*folders)
            held.__enter__()
            st.update(owner=me, depth=1, held=held)
    try:
        yield
    finally:
        with _WRITE_LOCK_GUARD:
            st["depth"] -= 1
            if st["depth"] <= 0:
                held = st["held"]
                st.update(owner=None, depth=0, held=None)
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
    acf = Path(game_dir).parent.parent / f"appmanifest_{appid}.acf"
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
    appid = STEAM_APPID
    mf_path = _touqi_backups_dir(Path(touqi_dir)) / "manifest.json"
    try:
        mf = json.loads(mf_path.read_text(encoding="utf-8-sig"))
        if isinstance(mf, dict):
            raw_build = str(mf.get("buildid") or "").strip()
            backup_build = raw_build or None
            appid = int(mf.get("steam_appid") or STEAM_APPID)
    except (OSError, ValueError, TypeError):
        backup_build = None
    game_build = read_steam_buildid(game_dir, appid)
    if backup_build is None or game_build is None:
        return None, backup_build, game_build
    return backup_build == game_build, backup_build, game_build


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
    return [label for name, label in REQUIRED_PACKAGES.items() if importlib.util.find_spec(name) is None]


def missing_packages_help() -> str | None:
    """그림을 만드는 데 필요한 부품이 빠졌으면 받는 방법을, 다 있으면 None 을 돌려줘요."""
    missing = _missing_packages()
    if not missing:
        return None
    return (
        f"모드 기능에 필요한 부품이 아직 없어요: {', '.join(missing)}\n"
        "  1. 이 화면과 같이 열린 까만 창을 닫아요.\n"
        "  2. 「모드-설정.bat」을 다시 더블클릭해요. 부품을 받을지 물어보면 Enter 를 눌러요(인터넷 연결이 필요해요)."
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
    print("부품을 받고 있어요. 1~3분쯤 걸려요...", flush=True)
    rc = subprocess.call(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--prefer-binary", "-r", str(MODS_DIR / "requirements.txt")]
    )
    if rc != 0:
        print("[오류] 부품을 받지 못했어요. 인터넷 연결을 확인하고 다시 열어 주세요. 계속 안 되면 위에 나온 글을 복사해 제보해 주세요.")
        return False
    print("[완료] 부품을 다 받았어요.")
    return True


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
        "ribbon": _optional_import("ribbon.build_ribbons") is not None,
        "skins": _optional_import("skins.build_skins") is not None,
        "shaders": _optional_import("skins.patch_shaders") is not None,
        "ingame": _optional_import("ingame.patch_ingame_menu") is not None,
        "cute": _optional_import("cute.cutout_cute") is not None,
    }


def _read_installed_ko_name_mode(touqi_dir: Path = TOUQI_DIR) -> str:
    fp = _touqi_backups_dir(touqi_dir) / "installed-version.json"
    if fp.is_file():
        try:
            obj = json.loads(fp.read_text(encoding="utf-8"))
            mode = str(obj.get("name_mode") or "").strip().lower()
            if mode in VALID_NAME_MODES:
                return mode
        except Exception:
            pass
    return "hanja"


def _save_ko_name_mode(touqi_dir: Path, name_mode: str, log: LogFn = print) -> None:
    """고른 이름 표기를 한패의 설치 기록에도 적어요. 여기에 없으면 자동 업데이트와 원복이 옛 표기로 돌아가요."""
    fp = _touqi_backups_dir(touqi_dir) / "installed-version.json"
    if not fp.is_file():
        return
    try:
        record = _load_json_object(fp, "설치 기록")
    except RuntimeError:
        return  # 못 읽는 기록은 설치기가 새로 써요
    if record.get("name_mode") != name_mode:
        try:
            _atomic_write_json(fp, {**record, "name_mode": name_mode})
        except OSError as exc:  # 게임 파일은 이미 다 바뀌었어요. 기록 하나 때문에 실패로 끝내지 않아요
            log(f"[경고] 고른 이름 표기를 설치 기록에 적지 못했어요. 다음 업데이트 때 표기가 돌아가면 다시 골라 주세요: {exc}")


def _verify_touqi_backups(touqi_dir: Path) -> dict[str, dict[str, Any]]:
    """`touqi/backups/manifest.json`(또는 `backup/manifest.json`) 무결성을 읽기 전용으로 검증하고 파일 메타 맵을 반환합니다."""
    bk_root = _touqi_backups_dir(touqi_dir)
    mf_path = bk_root / "manifest.json"
    if not mf_path.is_file():
        raise FileNotFoundError(f"한패 원본 백업 manifest.json을 찾을 수 없습니다: {mf_path}")
    manifest = json.loads(mf_path.read_text(encoding="utf-8"))
    by_rel: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("files", []):
        fp = bk_root / entry["backup_rel_path"]
        if not fp.is_file() or fp.stat().st_size != entry["size"] or _sha256_file(fp) != entry["sha256"]:
            raise RuntimeError(f"한패 원본 백업이 손상되었습니다: {entry['name']}")
        rel = str(entry["game_rel_path"]).replace("\\", "/")
        by_rel[rel] = {**entry, "abs_backup": fp}
    return by_rel


def _verify_mod_manifest(mod_backups_dir: Path) -> dict[str, dict[str, Any]]:
    """`<모드 상태 폴더>/manifest.json`의 기존 항목 무결성을 검증합니다."""
    mf_path = mod_backups_dir / "manifest.json"
    if not mf_path.is_file():
        return {}
    manifest = _load_json_object(mf_path, "모드 원본 백업 manifest.json")
    files = manifest.get("files", [])
    if not isinstance(files, list):
        raise RuntimeError(f"모드 원본 백업 manifest.json 의 files 항목이 목록이 아닙니다: {mf_path}")
    by_rel: dict[str, dict[str, Any]] = {}
    for entry in files:
        try:
            g_rel_raw = str(entry["game_rel_path"])
            fp = mod_backups_dir / str(entry["backup_rel_path"])
            exp_size = int(entry["size"])
            exp_sha = str(entry["sha256"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                f"모드 원본 백업 manifest.json 항목이 올바르지 않습니다({exc!r}): {mf_path}"
            ) from exc
        if not fp.is_file() or fp.stat().st_size != exp_size or _sha256_file(fp) != exp_sha:
            raise RuntimeError(f"모드 원본 백업이 손상되었습니다: {g_rel_raw}")
        rel = g_rel_raw.replace("\\", "/")
        by_rel[rel] = {**entry, "abs_backup": fp}
    return by_rel


def _known_mod_shader_variant(rel_under_shader: str, data: bytes) -> str | None:
    """`data`가 이 모드팩이 만들어 내는 셰이더 출력과 바이트 단위로 같으면 그 이름을, 아니면 None을 반환합니다.

    테마 `normal.cmgl` 3종과 공포 완화 `effect/*.cmgl`(soft/zero)은 원본과 무관한 고정 출력이라
    정확히 가려낼 수 있어요. 이런 파일을 「원본」으로 백업하면 원복해도 모드 셰이더가 되살아나요.
    """
    shader_mod = _optional_import("skins.patch_shaders")
    if shader_mod is None:
        return None
    try:
        if rel_under_shader == "normal.cmgl":
            for theme in getattr(shader_mod, "THEMES", ()):
                if theme != "original" and shader_mod.build_normal_shader(b"", theme) == data:
                    return f"테마 {theme}"
        elif rel_under_shader in getattr(shader_mod, "EFFECT_SHADERS", ()):
            for level in getattr(shader_mod, "HORROR_CALM_LEVELS", ()):
                if level != "off" and shader_mod.build_effect_shader(rel_under_shader, b"", level) == data:
                    return f"공포 완화 {level}"
    except Exception:
        return None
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
    touqi_map = _verify_touqi_backups(touqi_dir)
    existing_map = _verify_mod_manifest(mod_backups_dir)

    mf_path = mod_backups_dir / "manifest.json"
    manifest: dict[str, Any]
    if mf_path.is_file():
        manifest = _load_json_object(mf_path, "모드 원본 백업 manifest.json")
        if not isinstance(manifest.get("files"), list):
            manifest["files"] = []
    else:
        manifest = {
            "schema_version": 1,
            "game_title": "頭七",
            "created_at_utc": _utc_now(),
            # 어느 게임 빌드의 원본인지 적어 둬요. 게임이 업데이트된 뒤 옛 파일로 덮지 않으려고요
            "steam_buildid": read_steam_buildid(game_dir) or "",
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
                    f"  Steam 업데이트로 원본이 바뀌었다면 {mod_backups_dir} 폴더를 다른 이름으로 옮긴 뒤 다시 적용해 주세요."
                )

    # (나) 새로 백업할 파일이 이미 모드 적용본이면 아무것도 저장하지 않고 멈춰요(백업 오염 방지)
    contaminated: list[str] = []
    reseed: set[str] = set()
    for g_rel, info in existing_map.items():
        variant = _shader_file_variant(g_rel, info["abs_backup"])
        if variant:
            cur = game_dir / g_rel
            if cur.is_file() and _shader_file_variant(g_rel, cur) is None:
                reseed.add(g_rel)
            else:
                contaminated.append(f"{g_rel} (옛 백업에 든 모드 셰이더: {variant})")
    for _name, g_rel, src in targets:
        if g_rel in existing_map:
            continue
        dst = mod_backups_dir / _backup_rel(g_rel)
        probe = dst if dst.is_file() else src
        if g_rel.startswith("Asset/data/"):
            why = _pack_mismatch(Path(g_rel).name, probe)
            if why:
                contaminated.append(f"{g_rel} (원본 색인과 크기 불일치: {why})")
        else:
            variant = _shader_file_variant(g_rel, probe)
            if variant:
                contaminated.append(f"{g_rel} (모드 셰이더: {variant})")
    if contaminated:
        raise RuntimeError(
            "게임 폴더의 다음 파일이 이미 모드가 적용된 상태라 「원본」으로 백업할 수 없어요:\n"
            + "\n".join(f"  - {line}" for line in contaminated)
            + f"\n  해결: {STEAM_VERIFY_HELP}로 원본을 되돌리고, "
            "한국어 패치를 다시 설치한 뒤 한 번 더 실행해 주세요."
        )

    if reseed:
        for g_rel in reseed:
            existing_map.pop(g_rel)
        manifest["files"] = [e for e in manifest["files"] if str(e["game_rel_path"]).replace("\\", "/") not in reseed]
        emit(f"[백업] 옛 백업에 모드 셰이더가 들어 있어 지금 게임의 원본으로 바로잡아요: {', '.join(sorted(reseed))}")
    if not dry_run:
        _drop_poisoned_shader_copies(mod_backups_dir)

    added: list[str] = []
    for name, g_rel, src in targets:
        if g_rel in existing_map:
            continue
        b_rel = _backup_rel(g_rel)
        dst = mod_backups_dir / b_rel
        if dry_run:
            added.append(g_rel)
            continue
        if dst.is_file() and g_rel not in reseed:
            # 파일이 이미 존재하면 덮어쓰지 않고 해시만 등록
            dst_sha = _sha256_file(dst)
        else:
            src_sha = _sha256_file(src)
            _atomic_copy2(src, dst)
            dst_sha = _sha256_file(dst)
            if dst_sha != src_sha:
                raise IOError(f"백업 복사 후 SHA-256 불일치: {g_rel}")
        entry = {
            "name": name,
            "game_rel_path": g_rel,
            "backup_rel_path": b_rel,
            "size": dst.stat().st_size,
            "sha256": dst_sha,
        }
        manifest["files"].append(entry)
        existing_map[g_rel] = {**entry, "abs_backup": dst}
        added.append(g_rel)

    if added and not dry_run:
        manifest["updated_at_utc"] = _utc_now()
        _atomic_write_json(mf_path, manifest)
        emit(f"[백업] 신규 원본 백업 완료 ({len(added)}개 파일 -> {mod_backups_dir / 'original'})")
    elif added and dry_run:
        emit(f"[백업][미리보기] 최초 적용 시 {len(added)}개 파일 원본 백업 예정")
    else:
        emit(f"[백업] 기존 원본 백업 무결성 정상 (한패 {len(touqi_map)}개 + 모드 {len(existing_map)}개)")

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

    # 2) Asset/font/msyh.ttc (malgun.ttf 복제 유지)
    msyh_path = game_dir / "Asset" / "font" / "msyh.ttc"
    malgun_path = game_dir / "Asset" / "font" / "malgun.ttf"
    if msyh_path.is_file() and malgun_path.is_file() and malgun_path.stat().st_size > 0:
        if _sha256_file(msyh_path) == _sha256_file(malgun_path):
            log("  -> Asset/font/msyh.ttc: 한패(malgun.ttf) 상태 유지")
        else:
            bk_root = _touqi_backups_dir(touqi_dir)
            backed = any((bk_root / rel).is_file() for rel in ("msyh.ttc", "original/msyh.ttc"))
            if not backed and _sha256_file(msyh_path) != EXPECTED_MSYH_SHA256:
                log("  -> Asset/font/msyh.ttc: 원본 백업이 없는 다른 글꼴이라 바꾸지 않고 그대로 둬요")
            elif dry_run:
                log("  -> [미리보기] Asset/font/msyh.ttc <- malgun.ttf 복제 예정")
            else:
                if not backed:
                    _atomic_copy2(msyh_path, bk_root / "msyh.ttc")
                touched_rollback.append((msyh_path, msyh_path.read_bytes()))
                _atomic_copy2(malgun_path, msyh_path)
                log("  -> 적용됨: Asset/font/msyh.ttc (malgun.ttf 복제)")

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
    return obj if isinstance(obj, dict) else None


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
        "ingame_menu": bool(
            (active_mods.get("options") or {}).get("ingame_menu", modules["ingame"])
            if isinstance(active_mods, dict)
            else modules["ingame"]
        ),
        "cached_fonts": cached_fonts,
        "previews": {
            "skins": (MODS_DIR / "skins" / "preview.html").is_file(),
            "ribbon": (MODS_DIR / "ribbon" / "preview.html").is_file(),
        },
        "default_name_mode": _read_installed_ko_name_mode(touqi_dir),
        "active_mods": active_mods,
        "ingame_cfg": _read_ingame_save_cfg(resolved_game),
    }


def _ensure_ingame_loose_caches(
    *,
    touqi_dir: Path,
    resolved_game: Path,
    skins_cache_dir: Path,
    ribbon_cache_dir: Path,
    ribbon_style: str,
    dry_run: bool,
    log: LogFn,
) -> None:
    """인게임 모드용 느슨한 에셋 소스(`skins/cache/`·`ribbon/cache/`·`cute/cache/`) 준비를 보장합니다.

    첫 클론 환경처럼 로컬 캐시나 누끼 폴더가 비어 있으면 필요한 빌더
    (`ribbon.cutout`, `skins.build_skins`, `ribbon.build_ribbons`,
    `cute.cutout_cute`, `cute.build_blush`, `cute.build_audio`)를 자동으로 호출해 생성합니다.
    """
    # 0) 리본 누끼(V2 26종 / 필요 시 V1 4종) 선행 보장
    cutout_mod = _optional_import("ribbon.cutout")
    if cutout_mod is not None:
        cutout_v2_dir = MODS_DIR / "assets" / "cutout_v2"
        expected_v2 = getattr(cutout_mod, "RIBBON_V2_NAMES", ())
        missing_v2 = not cutout_v2_dir.is_dir() or any(
            not (cutout_v2_dir / f"{name}.png").is_file() for name in expected_v2
        )
        if missing_v2 and hasattr(cutout_mod, "ensure_cutouts_v2"):
            log("  -> 누락된 V2 리본 누끼 에셋 자동 생성 중 (ribbon.cutout)...")
            cutout_mod.ensure_cutouts_v2(qa_path=None, force=False)
        if ribbon_style in ("pastel", "pink", "rose_gold", "mint_lavender", "side_clip"):
            cutout_v1_dir = MODS_DIR / "assets" / "cutout"
            expected_v1 = getattr(cutout_mod, "RIBBON_NAMES", ())
            missing_v1 = not cutout_v1_dir.is_dir() or any(
                not (cutout_v1_dir / f"{name}.png").is_file() for name in expected_v1
            )
            if missing_v1 and hasattr(cutout_mod, "ensure_cutouts"):
                log("  -> 누락된 V1 리본 누끼 에셋 자동 생성 중 (ribbon.cutout)...")
                cutout_mod.ensure_cutouts(qa_path=None, force=False)

    # 1) 테마 스킨 캐시 (`skins/cache/<판 이름표>`) — 무엇을 만들지는 skins.build_skins.THEMES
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

    # 2) 리본 스탠딩 캐시 (`ribbon/cache/`)
    ribbon_mod = _optional_import("ribbon.build_ribbons")
    ribbon_mf = ribbon_cache_dir / "manifest.json"
    desired_style = "auto" if ribbon_style == "off" else ribbon_style
    need_ribbon_build = not ribbon_mf.is_file()
    if not need_ribbon_build and not dry_run and ribbon_style != "off" and ribbon_mod is not None:
        try:
            cur_style = str(json.loads(ribbon_mf.read_text(encoding="utf-8")).get("style") or "auto").lower()
        except Exception:
            cur_style = ""
        # auto / touqi는 둘 다 V2 26종 캐시
        v2_set = {"auto", "touqi"}
        if not (cur_style in v2_set and desired_style in v2_set) and cur_style != desired_style:
            need_ribbon_build = True
    if need_ribbon_build:
        if ribbon_mod is None or not hasattr(ribbon_mod, "build_ribbon_overrides"):
            raise RuntimeError(
                "인게임 메뉴용 리본 캐시가 없고 ribbon.build_ribbons 모듈도 찾을 수 없습니다."
            )
        log(f"  -> 인게임 리본 캐시 준비 중 (style={desired_style})...")
        ribbon_mod.build_ribbon_overrides(
            touqi_dir,
            resolved_game,
            ribbon_cache_dir,
            style=desired_style,
        )

    # 3) 귀염 5종 캐시 자동 준비 (`cute/cache/{sprites,symbols,blush,ribbon_blush,audio}`)
    cute_cache_root = MODS_DIR / "cute" / "cache"
    cute_cutout_mod = _optional_import("cute.cutout_cute")
    is_current = getattr(cute_cutout_mod, "sprites_cache_current", None)
    need_sprites = (is_current is not None and not is_current(cute_cache_root)) or not (
        (cute_cache_root / "sprites").is_dir()
        and any((cute_cache_root / "sprites").glob("*.png"))
        and (cute_cache_root / "symbols" / "symbol_map.json").is_file()
    )
    if need_sprites:
        if cute_cutout_mod is not None and hasattr(cute_cutout_mod, "build_all_cute_assets"):
            log("  -> 귀염 스프라이트·마스코트·심볼 캐시 생성 중 (cute.cutout_cute)...")
            cute_cutout_mod.build_all_cute_assets(
                touqi_dir=touqi_dir,
                qa_path=None,
                qa_mascots_path=None,
                force=False,
            )

    need_blush = not (
        (cute_cache_root / "blush_manifest.json").is_file()
        and (cute_cache_root / "blush").is_dir()
        and any((cute_cache_root / "blush").glob("*.png"))
        and (cute_cache_root / "ribbon_blush").is_dir()
        and any((cute_cache_root / "ribbon_blush").glob("*.png"))
    )
    if need_blush:
        blush_mod = _optional_import("cute.build_blush")
        if blush_mod is not None and hasattr(blush_mod, "build_all_blush"):
            log("  -> 누락된 스탠딩 표정 스티커 캐시 자동 생성 중 (cute.build_blush)...")
            blush_mod.build_all_blush(
                qa_path=None,
                force=False,
                touqi_dir=touqi_dir,
                steam_dir=resolved_game,
                ribbon_cache_dir=ribbon_cache_dir,
            )

    audio_dir = cute_cache_root / "audio"
    audio_map_path = audio_dir / "audio_map.json"
    need_audio = not audio_map_path.is_file()
    if not need_audio:
        try:
            amap = json.loads(audio_map_path.read_text(encoding="utf-8"))
            files_map = amap.get("files") or {}
            if not files_map or any(not (audio_dir / fn).is_file() for fn in files_map.values()):
                need_audio = True
        except Exception:
            need_audio = True
    if need_audio:
        audio_mod = _optional_import("cute.build_audio")
        if audio_mod is not None and hasattr(audio_mod, "build_all_audio"):
            log("  -> 누락된 귀염 오디오 6종 캐시 자동 준비 중 (cute.build_audio)...")
            audio_mod.build_all_audio(out_dir=audio_dir, force=False)

    cute_checks = {
        "blush": (cute_cache_root / "blush_manifest.json").is_file(),
        "sprites": (cute_cache_root / "sprites").is_dir() and any((cute_cache_root / "sprites").glob("*.png")),
        "symbols": (cute_cache_root / "symbols" / "symbol_map.json").is_file(),
        "audio": (cute_cache_root / "audio" / "audio_map.json").is_file(),
    }
    missing_cute = [k for k, ok in cute_checks.items() if not ok]
    if missing_cute:
        log(f"  -> [안내] cute/cache 일부 항목이 아직 준비되지 않았어요: {missing_cute}")
    else:
        log("  -> 귀염 5종 캐시 준비 확인 완료 (blush · sprites · symbols · audio)")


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
    theme: str = "princess",
    ribbon_style: str = "auto",
    replace_eyes: bool = False,
    horror_calm: str = "off",
    calm_events: str | None = None,
    timeout_mult: float = 1.0,
    caution_hints: bool = False,
    puzzle_moves: bool = False,
    font_preset: str = "pixel",
    name_mode: str = "hanja",
    text_outline: str | bool = "standard",
    cute_particles: str = "off",
    cheek_blush: bool = False,
    mini_mascot: str = "off",
    speaker_symbol: bool = False,
    cute_audio: str = "off",
    ingame_menu: bool = True,
    keep_ingame: tuple[str, ...] = (),
    dry_run: bool = False,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """선택한 모드 구성을 한패 위에 적용(또는 드라이런 검증)합니다.

    - `ingame_menu=True`(기본):
      `data00..05.bin`에는 순수 한패 + `font_preset`만 굽고(스킨·리본·QoL 정적 미베이킹),
      느슨한 에셋(`Asset/mod/`)과 `engine.cg` 런타임 + 동적 `bitmap.cmgl`을 설치해
      게임 안에서 8개 옵션을 실시간 ON/OFF 전환할 수 있게 합니다(이중 적용·원복 불가 원천 차단).
    - `ingame_menu=False`(`--no-ingame-menu`):
      기존 V1 정적 팩 베이킹 경로(`skin_ov`, `ribbon_ov`, `Game.bin` QoL, `skins.patch_shaders`)를 수행합니다.
    """
    _require_touqi_dir(touqi_dir)
    _require_packages()
    _ensure_import_paths(touqi_dir)
    from apply_translations import (  # type: ignore
        HEADER_TITLE_KO,
        apply_maps_to_orgdat,
        build_mall_bin_overrides,
        collect_image_overrides,
    )
    from orgdat import OrgDat  # type: ignore
    from pack import GAME_BIN_PATH, extract_logical_file, repack_entries  # type: ignore
    from qol.font_preset import get_font_overrides  # type: ignore
    from qol.patch_qol import apply_qol_to_orgdat  # type: ignore

    emit = log or (lambda msg: print(msg))

    ingame_menu = bool(ingame_menu)
    theme = normalize_theme(theme)
    ribbon_style = str(ribbon_style or "off").strip().lower()
    if ribbon_style == "on":
        ribbon_style = "auto"
    if ribbon_style not in VALID_RIBBON_STYLES:
        raise ValueError(
            f"지원하지 않는 리본 스타일입니다: {ribbon_style!r} (허용: {', '.join(VALID_RIBBON_STYLES)})"
        )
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
    cute_particles = str(cute_particles or "off").strip().lower()
    if cute_particles not in VALID_CUTE_PARTICLES:
        raise ValueError(
            f"지원하지 않는 파티클 옵션입니다: {cute_particles!r} (허용: {', '.join(VALID_CUTE_PARTICLES)})"
        )
    cheek_blush = bool(cheek_blush)
    mini_mascot = str(mini_mascot or "off").strip().lower()
    if mini_mascot not in VALID_MINI_MASCOTS:
        raise ValueError(
            f"지원하지 않는 미니 마스코트 옵션입니다: {mini_mascot!r} (허용: {', '.join(VALID_MINI_MASCOTS)})"
        )
    speaker_symbol = bool(speaker_symbol)
    cute_audio = str(cute_audio or "off").strip().lower()
    if cute_audio not in VALID_CUTE_AUDIO:
        raise ValueError(
            f"지원하지 않는 귀염 오디오 옵션입니다: {cute_audio!r} (허용: {', '.join(VALID_CUTE_AUDIO)})"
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
            ribbon_style=ribbon_style,
            replace_eyes=replace_eyes,
            horror_calm=horror_calm,
            timeout_mult=timeout_mult,
            caution_hints=caution_hints,
            puzzle_moves=puzzle_moves,
            text_outline_mode=text_outline_mode,
            cute_particles=cute_particles,
            cheek_blush=cheek_blush,
            mini_mascot=mini_mascot,
            speaker_symbol=speaker_symbol,
            cute_audio=cute_audio,
        )

    resolved_game = discover_steam_game_dir(game_dir)
    if resolved_game is None or not _has_game_data(resolved_game):
        raise FileNotFoundError("Steam 《頭七》 설치 폴더를 찾지 못했습니다. --game-dir로 지정해 주세요.")

    mode_label = "인게임 실시간 메뉴 모드" if ingame_menu else "정적 팩 베이킹 모드(V1)"
    emit(f"[1/6] 게임 폴더 확인: {resolved_game} ({mode_label})")
    if not dry_run:
        _stop_if_running(touqi_dir)

    # Steam 업데이트로 원본이 바뀌었는지 확인 (옛 백업으로 새 게임을 덮어쓰지 않게)
    build_ok, backup_build, game_build = check_steam_build(resolved_game, touqi_dir)
    if build_ok is False and os.environ.get("TOUQI_IGNORE_BUILDID") != "1":
        if not dry_run:
            raise RuntimeError(_steam_build_mismatch_message(backup_build, game_build))
        emit(f"[경고] {_steam_build_mismatch_message(backup_build, game_build)}")
    if not dry_run:
        recover_interrupted_swap(resolved_game, emit)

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
            f"인게임 초기값: theme={default_cfg['theme']}, ribbon={default_cfg['ribbon']}, "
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
    ribbon_cache_dir = (MODS_DIR / "ribbon" / "cache") if cache_dir == CACHE_DIR else (cache_dir / "ribbon")

    skin_ov: dict[str, Any] = {}
    ribbon_ov: dict[str, Any] = {}
    if ingame_menu:
        emit("[4/6] 인게임 느슨한 에셋 캐시 확인 중 (팩에는 순수 한패+폰트만 반영)...")
        _ensure_ingame_loose_caches(
            touqi_dir=touqi_dir,
            resolved_game=resolved_game,
            skins_cache_dir=skins_cache_dir,
            ribbon_cache_dir=ribbon_cache_dir,
            ribbon_style=ribbon_style,
            dry_run=dry_run,
            log=emit,
        )
        skin_status = "ingame_loose"
        ribbon_status = "ingame_loose"
    else:
        emit("[4/6] 정적 이미지 오버라이드 계층 수집 중 (한패 -> 스킨 -> 리본)...")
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
                emit(f"  -> 스킨 레이어({theme}, 눈알교체={replace_eyes}): {len(skin_ov)}개")
            else:
                skin_status = "module_not_installed"
                emit("  -> [안내] skins.build_skins 모듈이 아직 없어 스킨 이미지 레이어는 건너뜁니다.")

        ribbon_status = "skipped"
        if ribbon_style != "off":
            ribbon_mod = _optional_import("ribbon.build_ribbons")
            if ribbon_mod is not None and hasattr(ribbon_mod, "build_ribbon_overrides"):
                ribbon_ov = ribbon_mod.build_ribbon_overrides(
                    touqi_dir,
                    resolved_game,
                    ribbon_cache_dir,
                    style=ribbon_style,
                ) or {}
                ribbon_status = f"loaded:{len(ribbon_ov)}"
                emit(f"  -> 리본 레이어({ribbon_style}): {len(ribbon_ov)}개")
            else:
                ribbon_status = "module_not_installed"
                emit("  -> [안내] ribbon.build_ribbons 모듈이 아직 없어 리본 이미지 레이어는 건너뜁니다.")

    layers: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = [
        ("core_data", {GAME_BIN_PATH: new_game_bin, **mall_ov}, None),
        ("font", font_ov, None),
        ("ko_images", ko_img_l, ko_img_u),
        ("skins", skin_ov, None),
        ("ribbon", ribbon_ov, None),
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
            _prepare_and_apply_engine_and_msyh(resolved_game, touqi_dir, dry_run=True, log=emit)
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
                    f"  -> [미리보기] 인게임 느슨한 에셋: 리본 {loose_assets_report['ribbon_count']}장, "
                    f"표정 스티커 {loose_assets_report.get('blush_count', 0)}장, "
                    f"스킨 {loose_assets_report['skin_count']}장×{len(loose_assets_report['skin_themes'])}테마, "
                    f"눈알 {loose_assets_report['eyes_count']}장, "
                    f"귀염 스프라이트 {loose_assets_report.get('cute_sprites_count', 0)}개, "
                    f"심볼 {loose_assets_report.get('symbols_count', 0)}종, "
                    f"오디오 {loose_assets_report.get('audio_count', 0)}종"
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
                    "ribbon_style": ribbon_style,
                    "replace_eyes": replace_eyes,
                    "horror_calm": horror_calm,
                    "calm_events": eff_calm_events,
                    "timeout_mult": timeout_mult,
                    "caution_hints": caution_hints,
                    "puzzle_moves": puzzle_moves,
                    "font_preset": font_preset,
                    "name_mode": name_mode,
                    "text_outline": text_outline_mode,
                    "cute_particles": cute_particles,
                    "cheek_blush": cheek_blush,
                    "mini_mascot": mini_mascot,
                    "speaker_symbol": speaker_symbol,
                    "cute_audio": cute_audio,
                    "ingame_menu": ingame_menu,
                },
                "default_cfg": default_cfg,
                "layer_counts": layer_counts,
                "skin_status": skin_status,
                "ribbon_status": ribbon_status,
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
        loose_assets_report = None
        ingame_runtime_report = None
        save_cfg_sync = None
        shader_report: dict[str, Any] = {}
        _stop_if_running(touqi_dir)  # 만드는 사이에 게임을 켰을 수 있어요
        was_broken = _mark_begin(mod_backups_dir, "mods")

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
            pack_swap.swap()
            for line in pack_labels:
                emit(line)

            # 6-b) engine.cg · msyh.ttc 한패 정돈 (기존 런타임 주입이 있으면 먼저 깨끗한 한패로)
            _prepare_and_apply_engine_and_msyh(
                resolved_game, touqi_dir, dry_run=False, log=emit, rollback=rollback_snapshots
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
                )
                loose_assets_report = dict(ingame_runtime_report["assets"])
                emit(
                    f"  -> 느슨한 에셋 배치 완료: 리본 {loose_assets_report['ribbon_count']}장, "
                    f"표정 스티커 {loose_assets_report.get('blush_count', 0)}장, "
                    f"스킨 {loose_assets_report['skin_count']}장×{len(loose_assets_report['skin_themes'])}테마, "
                    f"눈알 {loose_assets_report['eyes_count']}장, "
                    f"귀염 스프라이트 {loose_assets_report.get('cute_sprites_count', 0)}개, "
                    f"심볼 {loose_assets_report.get('symbols_count', 0)}종, "
                    f"오디오 {loose_assets_report.get('audio_count', 0)}종 "
                    f"(복사 {loose_assets_report['copied_files']} / 유지 {loose_assets_report['skipped_files']})"
                )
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
                        theme=theme,
                        horror_calm=horror_calm,
                        text_outline=text_outline_mode,
                    )
                    emit(f"  -> 셰이더 패치 적용 완료: theme={theme}, calm={horror_calm}, outline={text_outline_mode}")
                else:
                    shader_report = _apply_vanilla_bitmap_outline(
                        resolved_game,
                        touqi_dir,
                        enable=(text_outline_mode != "off"),
                        dry_run=False,
                        log=emit,
                    )
                    shader_report["note"] = "skins.patch_shaders 모듈 미설치로 bitmap.cmgl 외곽선만 적용됨"

        except BaseException as exc:
            emit(f"[경고] 적용 중 오류가 발생해 변경 파일을 이전 상태로 자동 롤백합니다: {exc}")
            undone = True
            for fp, prev_bytes in reversed(rollback_snapshots):
                try:
                    _atomic_write_bytes(fp, prev_bytes)
                except BaseException as rb_exc:
                    undone = False
                    emit(f"  [경고] 파일 롤백 실패({fp.name}): {rb_exc}")
            _report_rollback(pack_swap, emit)
            if undone and not pack_swap.failed and not was_broken:
                _mark_finish(mod_backups_dir)
            raise
        else:
            pack_swap.commit()

    active_state: dict[str, Any] = {
        "schema_version": 2,
        "mode": "modded",
        "ingame_menu": ingame_menu,
        "applied_at_utc": _utc_now(),
        "game_dir": str(resolved_game),
        "options": {
            "theme": theme,
            "ribbon_style": ribbon_style,
            "replace_eyes": replace_eyes,
            "horror_calm": horror_calm,
            "calm_events": eff_calm_events,
            "timeout_mult": timeout_mult,
            "caution_hints": caution_hints,
            "puzzle_moves": puzzle_moves,
            "font_preset": font_preset,
            "name_mode": name_mode,
            "text_outline": text_outline_mode,
            "cute_particles": cute_particles,
            "cheek_blush": cheek_blush,
            "mini_mascot": mini_mascot,
            "speaker_symbol": speaker_symbol,
            "cute_audio": cute_audio,
            "ingame_menu": ingame_menu,
        },
        "default_cfg": default_cfg,
        "layer_counts": layer_counts,
        "skin_status": skin_status,
        "ribbon_status": ribbon_status,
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
    _atomic_write_json(mod_backups_dir / "active-mods.json", active_state)
    _save_ko_name_mode(touqi_dir, name_mode, emit)
    _mark_finish(mod_backups_dir)
    emit("[완료] 선택한 모드 적용과 검증을 모두 마쳤어요!")
    return active_state


def _js_check_label(val: Any) -> str:
    return "생략(Node.js 없음)" if val is None else str(val)


@_locked_when_writing
def restore_mods(
    *,
    target: str,
    game_dir: Path | str | None = None,
    touqi_dir: Path = TOUQI_DIR,
    mod_backups_dir: Path = MOD_BACKUPS_DIR,
    name_mode: str | None = None,
    dry_run: bool = False,
    log: LogFn | None = None,
) -> dict[str, Any]:
    """`target='ko'`(순정 한패) 또는 `target='original'`(중국어 원작)으로 복구합니다."""
    _ensure_import_paths(touqi_dir)
    emit = log or (lambda msg: print(msg))

    target = str(target or "").strip().lower()
    if target not in ("ko", "original"):
        raise ValueError(f"지원하지 않는 복구 대상입니다: {target!r} (허용: ko, original)")
    _require_touqi_dir(touqi_dir)

    resolved_game = discover_steam_game_dir(game_dir)
    if resolved_game is None or not resolved_game.is_dir():
        raise FileNotFoundError("Steam 《頭七》 설치 폴더를 찾지 못했습니다. --game-dir로 지정해 주세요.")

    if not dry_run:
        _stop_if_running(touqi_dir)

    # 게임이 업데이트됐으면 옛 백업으로 덮지 않아요(적용과 같은 규칙)
    build_ok, backup_build, game_build = check_steam_build(resolved_game, touqi_dir)
    if build_ok is False and os.environ.get("TOUQI_IGNORE_BUILDID") != "1":
        message = _steam_build_restore_message(backup_build, game_build)
        if not dry_run:
            raise RuntimeError(message)
        emit(f"[경고] {message}")
    if not dry_run:
        recover_interrupted_swap(resolved_game, emit)

    if target == "ko":
        _require_packages()  # 한패를 다시 빌드해요. 게임 파일을 건드리기 전에 확인해요
        ingame_mod = _optional_import("ingame.patch_ingame_menu")
        # engine.cg 를 건드리기 전에 백업부터 확인해요
        ensure_mod_backups(resolved_game, touqi_dir=touqi_dir, mod_backups_dir=mod_backups_dir, dry_run=True)
        eff_name_mode = name_mode or _read_installed_ko_name_mode(touqi_dir)
        emit(f"[복구] 순정 한국어 패치({eff_name_mode}) 상태로 되돌립니다...")
        if ingame_mod is not None and hasattr(ingame_mod, "restore_ingame_runtime") and not dry_run:
            if (mod_backups_dir / "ingame").is_dir():
                _mark_begin(mod_backups_dir, "restore-ko")  # 아래 다시 굽기가 끝나야 지워져요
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
        # 모드·스킨·리본·QoL·인게임 메뉴 전부 OFF + 픽셀 폰트 + 한패 bitmap 외곽선 ON으로 빌드
        res = apply_mods(
            game_dir=resolved_game,
            touqi_dir=touqi_dir,
            mod_backups_dir=mod_backups_dir,
            theme="original",
            ribbon_style="off",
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
            _atomic_write_json(mod_backups_dir / "active-mods.json", res)
            # 상태를 먼저 적고 그림을 지워요. 지우다 끊겨도 게임은 멀쩡하고, 다시 누르면 마저 지워요
            link = _mods_link()
            try:
                removed = link.remove_assets(resolved_game, settings=True) if link is not None else 0
            except OSError as exc:
                removed = 0
                emit(f"[경고] 모드 그림을 다 지우지 못했어요. 게임에는 영향이 없고, 원복.bat 을 다시 누르면 마저 지워요: {exc}")
            if removed:
                emit(f"  -> 게임 폴더에 풀어 둔 모드 그림 · 소리 · 설정을 지웠어요 ({removed:,}개)")
            res["removed_mod_assets"] = removed
        emit("[완료] 순정 한국어 패치 상태로 깨끗하게 복구했어요!")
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

    removed_assets = 0
    if not dry_run:
        with contextlib.suppress(ImportError):
            import mods_link  # type: ignore

            removed_assets = mods_link.remove_assets(resolved_game, settings=True)
    result = {
        "schema_version": 1,
        "mode": "original",
        "dry_run": dry_run,
        "restored_at_utc": _utc_now(),
        "game_dir": str(resolved_game),
        "restored_files": [g_rel for g_rel, _src, _sha in todo],
        "removed_mod_assets": removed_assets,
        "unrestored_files": ["Asset/font/msyh.ttc"] if font_problem else [],
    }
    if not dry_run:
        _atomic_write_json(mod_backups_dir / "active-mods.json", result)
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
    listed = (originals[g_rel][0],) if g_rel in originals else ()
    why = pick(g_rel, (*listed, bk_root / "original" / "bitmap.cmgl"), pbs.ORIGINAL_SHA256)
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
        default="princess",
        help="UI/배경 스킨 테마 (princess | daylight | pastel | original)",
    )
    p.add_argument(
        "--ribbon",
        choices=VALID_RIBBON_STYLES,
        default="auto",
        help="리본 장식 스타일 (auto/touqi: V2 캐해 26종 추천 | pastel: V1 파스텔 4종 | off)",
    )
    p.add_argument("--replace-eyes", action="store_true", help="공포 눈알 그래픽을 반짝이로 교체")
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
    p.add_argument("--name-mode", choices=VALID_NAME_MODES, default="hanja", help="인물 이름 표기")
    p.add_argument(
        "--text-outline",
        choices=VALID_TEXT_OUTLINE_MODES,
        default="standard",
        help="밝은 글자 외곽선 강도 (off | standard | strong)",
    )
    p.add_argument("--no-text-outline", action="store_true", help="밝은 글자 외곽선 끄기 (--text-outline off)")
    p.add_argument(
        "--cute-particles",
        choices=VALID_CUTE_PARTICLES,
        default="off",
        help="벚꽃·반짝이 파티클 + 클릭 하트 (off | soft | sparkle)",
    )
    p.add_argument(
        "--emotion-stickers",
        "--cheek-blush",
        dest="cheek_blush",
        action="store_true",
        help="스탠딩 표정 스티커 켜기 (6종)",
    )
    p.add_argument(
        "--mini-mascot",
        choices=VALID_MINI_MASCOTS,
        default="off",
        help="대화창 카오모지 마스코트 (off | fox | bunny | cat)",
    )
    p.add_argument("--speaker-symbol", action="store_true", help="화자 미니 심볼 + 하트 넘김 커서 켜기")
    p.add_argument(
        "--cute-audio",
        choices=VALID_CUTE_AUDIO,
        default="off",
        help="공포 효과음 순화 + 귀여운 버튼음 (off | cute | mute_horror)",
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
                ribbon_style=args.ribbon,
                replace_eyes=bool(args.replace_eyes),
                horror_calm=args.horror_calm,
                calm_events=args.calm_events,
                timeout_mult=args.timeout_mult,
                caution_hints=bool(args.caution_hints),
                puzzle_moves=bool(args.puzzle_moves),
                font_preset=args.font,
                name_mode=args.name_mode,
                text_outline="off" if bool(args.no_text_outline) else args.text_outline,
                cute_particles=args.cute_particles,
                cheek_blush=bool(args.cheek_blush),
                mini_mascot=args.mini_mascot,
                speaker_symbol=bool(args.speaker_symbol),
                cute_audio=args.cute_audio,
                ingame_menu=bool(args.ingame_menu),
                dry_run=is_dry,
            )
            if is_dry:
                print(json.dumps(res, ensure_ascii=False, indent=2))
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
        print("        「모드-설정.bat」을 다시 열고, 부품을 받을지 물어보면 Enter 를 눌러 주세요.", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
