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
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Iterator

from pack import check_pack_contiguity, parse_filemap, sha256_file

# 모드팩이 게임 폴더에 만드는 것의 목록. 까는 쪽(mods/ingame)도 이 목록에 있는 폴더에만 써요.
# 폴더를 새로 만들려면 여기에 먼저 더해요. 뺄 때도 이름은 남겨 둬요(옛 판이 깐 것을 지워야 해요)
RETIRED_DIRS = ("ribbon", "blush", "ribbon_blush", "cute", "symbols")  # v1.2.4 까지 깔던 꾸미기. 이제는 지우기만 해요
ASSET_DIRS = (*RETIRED_DIRS, "audio", "fonts", "preview")
ASSET_PREFIXES = ("skin_", "eyes_", "shape_")  # 뒤에 판 · 꼴 이름표(영문 소문자)가 붙어요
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


def release_old_locks(under: Path) -> None:
    """`under` 안에 있는 옛 모드 매니저의 잠금 파일을 놓아요. 그 폴더를 통째로 옮기기 직전에 불러요(열린 파일이 있으면 못 옮겨요)."""
    root = Path(under).resolve()
    for fh in [fh for fh in _OLD_LOCKS if Path(fh.name).resolve().is_relative_to(root)]:
        _OLD_LOCKS.remove(fh)
        with contextlib.suppress(OSError):
            _lock_byte(fh, on=False)
        fh.close()


@contextlib.contextmanager
def write_lock(*folders: Path) -> Iterator[None]:
    """`folders`(게임 폴더 · 모드 상태 폴더)를 쓰는 작업이 동시에 하나만 돌게 해요. 이미 도는 중이면 RuntimeError.

    잠금 파일은 임시 폴더에 둬요. 백업 폴더에 두면 빈 껍데기 폴더가 생겨 옛 백업 이어받기가 막혀요.
    프로세스가 죽으면 운영체제가 잠금을 풀어 줘요(남은 파일은 무해해요).
    """
    keys = {hashlib.sha1(os.path.normcase(os.path.realpath(f)).encode("utf-8", "surrogatepass")).hexdigest()[:20] for f in folders}
    held, old_held = [], []
    try:
        for key in sorted(keys):
            fh = (Path(tempfile.gettempdir()) / f"touqi-ko-{key}.lock").open("a+b")
            try:
                _lock_byte(fh, on=True)
            except OSError as exc:
                fh.close()
                raise RuntimeError(_BUSY) from exc
            held.append(fh)
        for folder in folders:  # v1.2.1 까지의 모드 매니저는 이 자리의 파일을 잠가요. 끝날 때까지 우리도 쥐고 있어요
            old = Path(folder) / ".write.lock"
            if old.is_file():
                fh = old.open("a+b")
                try:
                    _lock_byte(fh, on=True)
                except OSError as exc:
                    fh.close()
                    raise RuntimeError(_BUSY) from exc
                _OLD_LOCKS.append(fh)
                old_held.append(fh)
        yield
    finally:
        for fh in [fh for fh in old_held if fh in _OLD_LOCKS]:
            _OLD_LOCKS.remove(fh)
            with contextlib.suppress(OSError):
                _lock_byte(fh, on=False)
            fh.close()
        for fh in held:
            with contextlib.suppress(OSError):
                _lock_byte(fh, on=False)
            fh.close()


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
                if not re.fullmatch(re.escape(prefix) + "[a-z0-9_]{8}", d.name) or not d.is_dir() or d.is_symlink():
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
    for fp in (updates / "_tmp").glob(".*.zip.tmp.*"):
        with contextlib.suppress(OSError):
            fp.unlink()
    for d in updates.glob(".tmp-v*"):
        if re.fullmatch(r"\.tmp-v.+-\d+-\d+", d.name) and d.is_dir() and not d.is_symlink():
            shutil.rmtree(d, ignore_errors=True)


# ---- 도중에 끊긴 작업 알아보기


def begin(backup_root: Path, what: str) -> bool:
    """게임 파일을 바꾸기 직전에 「진행 중」이라고 적어요. 지난번 표시가 이미 남아 있었으면 True."""
    fp = Path(backup_root) / _PROGRESS
    had = fp.is_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(fp, (json.dumps({"what": what, "pid": os.getpid()}, ensure_ascii=False) + "\n").encode("utf-8"))
    return had


def finish(backup_root: Path) -> None:
    (Path(backup_root) / _PROGRESS).unlink(missing_ok=True)


def unfinished(backup_root: Path, game_dir: Path) -> bool:
    """지난 설치 · 모드 적용 · 복구가 끝까지 못 갔는지 봐요. 그렇다면 「이미 최신」으로 넘기면 안 돼요."""
    data = Path(game_dir) / "Asset" / "data"
    if (Path(backup_root) / _PROGRESS).is_file():
        return True
    if any(not _load(fp).get("done") for fp in data.glob(".touqi-swap.*.json")):
        return True
    # 흔적이 없어도(옛 판에서 끊김) 위치표와 팩의 짝이 어긋나 있으면 깨진 상태예요
    entries = pack_entries(data / "filemap.bin")
    return entries is not None and any(
        fp.is_file() and not pack_fits(entries, fp) for fp in (data / f"data{i:02d}.bin" for i in range(6))
    )


def interrupted(backup_root: Path, game_dir: Path) -> str:
    """끊긴 작업의 이름(install · apply · restore-ko · restore). 안 끊겼으면 빈 글, 흔적만 있고 이름을 모르면 "unknown"."""
    if not unfinished(backup_root, game_dir):
        return ""
    what = _load(Path(backup_root) / _PROGRESS).get("what")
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


def is_mod_shader(rel: str, fp: Path) -> bool:
    """`fp` 가 모드팩이 만들어 내는 셰이더와 바이트까지 같은지 봐요. 이런 파일은 「원본」이 아니에요."""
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
            return any(ps.build_normal_shader(b"", t) == data for t in ps.THEMES if t != "original")
        if name in ps.EFFECT_SHADERS:
            return any(ps.build_effect_shader(name, b"", v) == data for v in ps.HORROR_CALM_LEVELS if v != "off")
    except (ImportError, OSError, ValueError):
        pass
    return False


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
    build = str(_load(state_dir.parent / "manifest.json").get("buildid") or "")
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
            files = _entries(old)
            if files is None:
                log(f"[안내] 예전 모드팩의 백업이 온전하지 않아 이어받지 않았어요: {old}")
                continue
            old_build = str(_load(old / "manifest.json").get("steam_buildid") or "")
            if (old_build and build and old_build != build) or (
                entries is not None
                and any(rel.startswith("Asset/data/data") and not pack_fits(entries, fp, Path(rel).name) for rel, fp, _ in files)
            ):
                log(f"[안내] 예전 모드팩의 백업은 업데이트되기 전 게임의 것이라 이어받지 않았어요: {old}")
                continue
            copy_tree_atomically(old, state_dir, lambda tmp: _drop_stale_shaders(tmp, game_dir))
            log(f"[안내] 예전 모드팩의 원본 백업과 설정을 이어받았어요: {old}")
            return True
    return False


def _drop_stale_shaders(state_dir: Path, game_dir: Path | None) -> None:
    """이어받은 셰이더 백업 가운데 지금 게임의 깨끗한 셰이더와 다른 것을 목록에서 빼요.

    게임이 업데이트됐거나, 백업에 모드 셰이더가 「원본」으로 잘못 들어 있는 경우예요. 뺀 것은 다음 모드 적용 때 새로 백업해요.
    """
    if game_dir is None:
        return
    manifest = _load(state_dir / "manifest.json")
    drop = []
    for rel, fp, e in _entries(state_dir) or []:
        cur = Path(game_dir) / rel
        if not rel.startswith("Asset/shader/") or rel == "Asset/shader/bitmap.cmgl" or not cur.is_file():
            continue
        if sha256_file(cur) != e["sha256"] and not is_mod_shader(rel, cur):
            drop.append(rel)
            for old in (fp, state_dir / "original" / "shader" / rel[len("Asset/shader/"):], state_dir / "original/shader/manifest.json"):
                old.unlink(missing_ok=True)
    if drop:
        manifest["files"] = [e for e in manifest["files"] if str(e["game_rel_path"]).replace("\\", "/") not in drop]
        write_atomic(state_dir / "manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def copy_tree_atomically(src: Path, dst: Path, fix: Callable[[Path], None] | None = None) -> None:
    """폴더를 옆 이름으로 다 복사한 뒤 이름만 바꿔요. 도중에 끊겨도 반쪽짜리가 남지 않아요.

    `dst` 에 백업 목록(manifest.json)이 없는 껍데기 폴더가 남아 있으면, 지우지 않고 옆 이름으로 치워요.
    """
    if (dst / "manifest.json").exists():
        raise RuntimeError(f"이미 백업이 있는 폴더라 덮지 않았어요: {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parent / f".{dst.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        # 「진행 중」 표시도 같이 가져와요. 빼면 끊긴 게임을 멀쩡한 것으로 보게 돼요
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(".write.lock", "*.tmp.*"))
        if fix is not None:
            fix(tmp)
        if dst.is_dir():
            release_old_locks(dst)
            if any(dst.iterdir()):
                os.replace(dst, dst.with_name(f"{dst.name}.old-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"))
            else:
                dst.rmdir()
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


def was_ingame(state_dir: Path) -> bool:
    """마지막 모드 적용이 게임 안에서 바꾸는 방식이었는지. 팩에 굽는 방식이면 다시 구워야 해서 이어 얹을 수 없어요."""
    return _load(state_dir / "active-mods.json").get("ingame_menu") is True


def leftovers(state_dir: Path, game_dir: Path) -> dict[str, Path]:
    """모드가 바꿔 둔 파일 중 한패가 안 다루는 것(`data00~01.bin` · 셰이더) → 원본 백업.

    지금 게임과 짝이 안 맞는 백업(업데이트되기 전 게임의 것 · 모드 셰이더가 든 것)은 내놓지 않아요.
    """
    entries = _entries(state_dir)
    if entries is None:
        if not is_modded(state_dir):
            return {}
        raise RuntimeError(
            f"모드의 원본 백업이 없거나 손상돼서 아무것도 바꾸지 않고 멈췄어요: {state_dir}\n"
            f"  {_STEAM_VERIFY}로 원본을 되돌린 뒤, 이 폴더를 다른 곳으로 옮기고 다시 실행해 주세요."
        )
    build = str(_load(state_dir.parent / "manifest.json").get("buildid") or "")
    same_build = bool(build) and str(_load(state_dir / "manifest.json").get("steam_buildid") or "") == build
    index = pack_entries(state_dir.parent / "original" / "filemap.bin")
    out: dict[str, Path] = {}
    for rel, fp, e in entries:
        if rel == "Asset/shader/bitmap.cmgl":
            continue  # 한패가 직접 다뤄요
        cur = game_dir / rel
        if cur.is_file() and cur.stat().st_size == e["size"] and sha256_file(cur) == e["sha256"]:
            continue
        if rel.startswith("Asset/data/data") and index is not None:
            if not pack_fits(index, fp, cur.name):
                continue  # 다른 게임 빌드의 백업이에요
            if not same_build and cur.is_file() and pack_fits(index, cur):
                continue  # 지금 파일이 원본 위치표와 맞아요. 어느 빌드의 백업인지 모르면 덮지 않아요
        elif is_mod_shader(rel, fp) or (not same_build and cur.is_file() and not is_mod_shader(rel, cur)):
            continue
        out[rel] = fp
    return out


def stuck_shaders(state_dir: Path, game_dir: Path) -> list[str]:
    """모드 셰이더가 깔려 있는데 되돌릴 원본 백업이 없는 것."""
    root = Path(game_dir) / "Asset" / "shader"
    good = {rel for rel, fp, _ in _entries(state_dir) or [] if not is_mod_shader(rel, fp)}
    rels = [f"Asset/shader/{fp.relative_to(root).as_posix()}" for fp in sorted(root.rglob("*.cmgl"))]
    return [rel for rel in rels if rel not in good and is_mod_shader(rel, Path(game_dir) / rel)]


def _is_link(path: Path) -> bool:
    """바로 가기 폴더(심볼릭 링크 · 정션)인지. 안쪽을 지우면 바깥의 진짜 파일이 지워져요."""
    here = os.path.join(os.path.realpath(path.parent), path.name)
    return os.path.normcase(os.path.realpath(path)) != os.path.normcase(here)


def _our_mod_root(game_dir: Path) -> Path | None:
    """우리가 만든 `Asset/mod`. 표시(mod-index.json)가 없거나 바로 가기 폴더면 None 이에요."""
    mod_root = Path(game_dir) / "Asset" / "mod"
    return mod_root if (mod_root / "mod-index.json").is_file() and not _is_link(mod_root) else None


# 눈알이 장미 대신 스킨 색 눈알이 된 스킨 그림의 판(`build_skins.CACHE_SCHEMA_VERSION`). 이보다 옛 판이면 다시 적용하라고 알려요
SKIN_ART_NOW = 9
_EYE_FILE = re.compile(r"[0-9a-f]{12}_[0-9a-f]{8}\.png")


def skin_art(index: dict, theme: str) -> int:
    """깔린 목록(mod-index.json)에 적힌 그 스킨의 그림 판. 없거나 숫자가 아니면 0(옛 그림)으로 봐요."""
    art = index.get("skin_art")
    ver = art.get(theme) if isinstance(art, dict) else None
    return ver if type(ver) is int else 0


def has_old_skin_art(game_dir: Path) -> bool:
    """옛 판의 스킨 그림이 깔려 있는지. 새 판이 깐 목록에는 `skin_art` 가 스킨마다 적혀 있어요."""
    root = _our_mod_root(game_dir)
    if root is None:
        return False
    index = _load(root / "mod-index.json")
    return any(d.is_dir() and is_asset_dir(d.name) and skin_art(index, d.name[len("skin_"):]) < SKIN_ART_NOW for d in root.glob("skin_*"))


def is_old_eye_dir(name: str, index: dict) -> bool:
    """`Asset/mod/<name>` 이 옛 판의 장미 그림이 든 눈알 폴더인지."""
    return name.startswith("eyes_") and skin_art(index, name[len("eyes_"):]) < SKIN_ART_NOW


def _retired_files(mod_root: Path) -> Iterator[tuple[Path, list[Path]]]:
    """없앤 것이 든 폴더와 그 안의 지울 파일. 직접 넣은 파일은 이름이 안 맞아서 빠져요."""
    index = _load(mod_root / "mod-index.json")
    for folder in [mod_root / name for name in (*RETIRED_DIRS, "audio")] + sorted(mod_root.glob("eyes_*")):
        if not folder.is_dir() or _is_link(folder):
            continue
        if folder.name.startswith("eyes_"):
            if not is_asset_dir(folder.name) or not is_old_eye_dir(folder.name, index):
                continue
            old = [fp for fp in folder.iterdir() if _EYE_FILE.fullmatch(_final_name(fp.name))]
        else:
            old = [fp for fp in folder.iterdir() if is_retired_file(folder.name, fp.name)]
        yield folder, old


def _delete(fp: Path, stuck: list[OSError]) -> int:
    """파일 하나를 지워요. 못 지우면 멈추지 않고 `stuck` 에 적어요."""
    try:
        fp.chmod(0o666)
        fp.unlink()
        return 1
    except OSError as exc:
        stuck.append(exc)
        return 0


def _delete_tree(folder: Path, stuck: list[OSError]) -> int:
    """폴더째 지워요. 한 파일이 막혀도 나머지는 끝까지 지워요. 안쪽의 바로 가기 폴더는 따라가지 않아요."""
    removed, before = 0, len(stuck)
    try:
        children = list(folder.iterdir())
    except OSError as exc:
        stuck.append(exc)
        return 0
    for child in children:
        if _is_link(child):
            try:
                os.unlink(child)  # 바로 가기만 떼요. 바깥의 진짜 파일은 그대로예요
            except OSError as exc:
                stuck.append(exc)
        elif child.is_dir():
            removed += _delete_tree(child, stuck)
        else:
            removed += _delete(child, stuck)
    try:
        folder.rmdir()
    except OSError as exc:
        if len(stuck) == before:  # 못 지운 파일 때문에 남은 것이면 그 까닭을 이미 적었어요
            stuck.append(exc)
    return removed


def remove_retired(game_dir: Path, stuck: list[OSError] | None = None) -> int:
    """옛 판이 깔아 둔 꾸미기 그림 · 소리와 장미 눈알을 지워요. 지운 개수를 돌려줘요.

    못 지운 파일(다른 프로그램이 쥐고 있음)은 그대로 두고 `stuck` 에 적어요. 새 판은 그 파일을 쓰지 않고, 다음 설치나 원복 때 다시 지워요.
    """
    stuck = [] if stuck is None else stuck
    mod_root = _our_mod_root(game_dir)
    removed = 0
    for folder, old in _retired_files(mod_root) if mod_root else ():
        removed += sum(_delete(fp, stuck) for fp in old if fp.is_file() and not fp.is_symlink())
        with contextlib.suppress(OSError):  # 직접 넣은 파일이 있으면 폴더도 남아요
            folder.rmdir()
    return removed


def remove_assets(game_dir: Path, *, settings: bool) -> int:
    """게임 폴더에 풀어 둔 모드 그림 · 소리(`Asset/mod`)를 지워요. `settings` 면 모드 설정 파일도 지워요.

    한 파일이 막혀도 나머지는 끝까지 지우고, 다 돈 뒤에 OSError 로 알려요.
    우리 표시(mod-index.json)는 남은 것이 없을 때만 지워요. 표시가 있어야 다음에 남은 것을 알아보고 마저 지워요.
    """
    stuck: list[OSError] = []
    removed = remove_retired(game_dir, stuck)  # 이 폴더들은 이름이 맞는 파일만 지워요. 직접 넣은 파일은 남아요
    mod_root = _our_mod_root(game_dir)
    if mod_root:
        for child in list(mod_root.iterdir()):
            if child.is_dir() and is_asset_dir(child.name) and child.name not in RETIRED_DIRS and not _is_link(child):
                removed += _delete_tree(child, stuck)
    for name in SETTING_FILES if settings else ():
        fp = game_dir / "Asset" / "save" / name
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


def keep_modded(state_dir: Path, name_mode: str) -> str:
    """덮어 깐 뒤에도 모드가 켜져 있다고 적어요. 팩에 구운 글꼴만 빠져서, 빠진 글꼴 이름을 적어 두고 돌려줘요(없으면 빈 글)."""
    fp = state_dir / "active-mods.json"
    state = _load(fp)
    options = state["options"]
    font = str(options.get("font_preset") or "pixel")
    dropped = font if font != "pixel" else str(state.get("dropped_font") or "")
    options.update(font_preset="pixel", name_mode=name_mode)
    state.update(mode="modded", dropped_font=dropped)
    write_atomic(fp, (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return dropped


def launchers(mods_dir: Path, prefix: str) -> dict[str, bytes]:
    """`mods/*.bat` 을 바깥 폴더에서 눌러도 되게 바꾼 것. `prefix` 는 바깥에서 본 mods 폴더예요."""
    out = {}
    for fp in sorted(mods_dir.glob("*.bat")):
        text = fp.read_bytes().decode("utf-8")
        out[fp.name] = re.sub(r"%~dp0(?=[a-z])", lambda _m: "%~dp0" + prefix, text).encode("utf-8")
    return out
