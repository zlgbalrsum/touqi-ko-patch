"""《두칠(頭七)》 한국어 비공식 팬 패치 설치/원복 스크립트.

사용법:
  python -B scripts/install.py                  # 스팀 폴더 자동 탐색 후 설치
  python -B scripts/install.py --game-dir "..." # 게임 폴더 직접 지정
  python -B scripts/install.py --dry-run        # 적용 없이 검사만 수행
  python -B scripts/install.py --restore        # 원본 백업으로 복구
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import contextlib
import datetime
import hashlib
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PATCH_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

from apply_translations import (
    HEADER_TITLE_KO,
    build_patched,
    collect_font_overrides,
    collect_image_overrides,
    load_portrait_edges,
    load_story_names,
)
import mods_link
from check_batches import load_speaker_glossary
from pack import check_pack_contiguity, ensure_backup, load_index_and_map, sha256_file
from restore import (
    SwapTxn as _ApplyTxn,
    _atomic_copy2,
    _build_changed_message,
    assert_distinct_paths,
    blocked_message,
    ensure_safe_subdir,
    find_bitmap_shader_backup,
    find_msyh_backup,
    is_touqi_running,
    read_steam_buildid,
    resolve_safe_rel,
    restore as restore_backup,
)

GAME_FOLDER_NAME = "\u982d\u4e03"
DEFAULT_STEAM_GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common") / GAME_FOLDER_NAME
EXPECTED_MSYH_SHA256 = mods_link.EXPECTED_MSYH_SHA256
UPDATE_TIMEOUT_SEC = 8
UPDATE_MAX_BYTES = 200 * 1024 * 1024
UPDATE_MAX_UNZIPPED_BYTES = 500 * 1024 * 1024
SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
SAFE_VER_DIR_RE = re.compile(r"^[0-9A-Za-z._-]+$")


_NO_GAME_DIR = (
    "[ERROR] 게임 설치 폴더를 찾지 못했습니다. Touqi.exe가 있는 폴더를 이렇게 지정해 주세요.\n"
    '  install.bat --game-dir "D:\\SteamLibrary\\steamapps\\common\\頭七"'
)


def _utc_now_str() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_version(ver: str) -> tuple[tuple[int, int, int], int, tuple[tuple[int, int | str], ...]]:
    s = (ver or "").strip()
    m = VERSION_RE.match(s)
    if not m:
        raise ValueError(f"지원하지 않는 버전 형식: {ver!r}")
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    pre = m.group(4)
    if not pre:
        return (core, 1, ())
    parts: list[tuple[int, int | str]] = []
    for tok in pre.split("."):
        parts.append((0, int(tok)) if tok.isdigit() else (1, tok))
    return (core, 0, tuple(parts))


def _compare_versions(a: str, b: str) -> int:
    pa, pb = _parse_version(a), _parse_version(b)
    return -1 if pa < pb else (1 if pa > pb else 0)


def _normalize_ver(ver: str) -> str:
    s = (ver or "").strip()
    return s[1:] if s.startswith(("v", "V")) else s


def _read_installed_info(backup_dir: Path) -> tuple[str | None, str]:
    fp = backup_dir / "installed-version.json"
    if not fp.is_file():
        return None, ""
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("restored") is True:
            return None, ""
        ver = _normalize_ver(str(data.get("version") or ""))
        if not ver:
            return None, ""
        _parse_version(ver)
        buildid = str(data.get("steam_buildid") or "").strip()
        return ver, buildid
    except Exception:
        return None, ""


def _read_installed_version(backup_dir: Path) -> str | None:
    return _read_installed_info(backup_dir)[0]


def _read_installed_name_mode(backup_dir: Path) -> str | None:
    fp = backup_dir / "installed-version.json"
    if not fp.is_file():
        return None
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        mode = str(data.get("name_mode") or "").strip().lower()
        return mode if mode in ("pinyin", "hanja") else None
    except Exception:
        return None


def _keep_original(backup_dir: Path, game_dir: Path) -> bool:
    """원작으로 되돌려 둔 사람이 play.bat 을 눌렀을 때, 원작 그대로 켤지 물어요. 대답이 없으면 원작이에요."""
    if not mods_link.is_restored(backup_dir) or mods_link.unfinished(backup_dir, game_dir):
        return False
    print("[안내] 지금은 원작으로 되돌려 둔 상태예요.")
    print("  1. 원작 그대로 시작 (그냥 Enter)")
    print("  2. 한국어 패치를 다시 깔고 시작")
    try:
        answer = input("번호를 골라 주세요 [1/2]: ").strip()
    except EOFError:
        print("")
        answer = ""
    if answer == "2":
        return False
    print("  원작 그대로 둘게요. 한국어로 바꾸려면 install.bat 을 눌러 주세요.")
    return True


def _prompt_name_mode(saved_mode: str | None) -> str:
    default_mode = saved_mode if saved_mode in ("pinyin", "hanja") else "hanja"
    cur_hint = ""
    if saved_mode == "hanja":
        cur_hint = " (현재: 1)"
    elif saved_mode == "pinyin":
        cur_hint = " (현재: 2)"
    prompt = f"인물 이름 표기를 선택하세요 [1. 한국 한자 독음 (기본) / 2. 중국어 발음]{cur_hint}: "
    try:
        ans = input(prompt).strip().lower()
    except EOFError:
        print("")
        return default_mode
    except KeyboardInterrupt:
        print("")
        raise
    if not ans:
        return default_mode
    if ans in ("1", "hanja", "독음", "한자"):
        return "hanja"
    if ans in ("2", "pinyin", "발음", "중국어"):
        return "pinyin"
    print(f"[INFO] 인식할 수 없는 입력입니다. 기존/기본값({default_mode})으로 진행합니다.")
    return default_mode


def _is_steam_common_dir(game_dir: Path) -> bool:
    try:
        res = game_dir.resolve()
        return (
            len(res.parts) >= 3
            and res.parent.name.lower() == "common"
            and res.parent.parent.name.lower() == "steamapps"
        )
    except OSError:
        return False


def _install_stamp(game_dir: Path) -> tuple[str | None, str]:
    """준비하는 사이에 게임이 업데이트됐는지 빌드 번호와 위치표를 함께 확인해요."""
    stamp = mods_link.filemap_signature(game_dir)
    if not stamp:
        raise RuntimeError("게임 위치표를 읽지 못했어요. Steam 게임 파일 무결성 검사를 해 주세요.")
    return read_steam_buildid(game_dir, mods_link.STEAM_APPID), stamp


def _check_install_stamp(game_dir: Path, initial: tuple[str | None, str]) -> None:
    if _install_stamp(game_dir) != initial:
        raise RuntimeError("설치를 준비하는 동안 게임이 업데이트됐거나 위치표가 달라졌어요. 업데이트가 끝나면 다시 실행해 주세요.")


def _check_steam_buildid_guard(game_dir: Path, meta: dict, force_version: bool, news: dict | None = None) -> None:
    """Steam appmanifest buildid가 패치 기준과 다르면 구 빌드 덮어쓰기를 차단합니다."""
    meta_bid = str(meta.get("steam_buildid") or "").strip()
    appid = mods_link.STEAM_APPID
    if not meta_bid:
        return
    steam_bid = read_steam_buildid(game_dir, appid)
    if steam_bid is not None:
        if steam_bid != meta_bid:
            msg = mods_link.game_update_help(steam_bid, meta_bid, news)
            if not force_version:
                raise RuntimeError(msg)
            print(f"  [WARN] {msg}")
    else:
        if _is_steam_common_dir(game_dir):
            msg = (
                f"Steam 게임 폴더에서 appmanifest_{appid}.acf(buildid)를 찾을 수 없어 안전을 위해 중단합니다.\n"
                "  Steam에서 게임 무결성 검사 또는 재실행 후 다시 시도하거나, "
                "위험을 감수하고 진행하려면 --force-version을 지정하세요."
            )
            if not force_version:
                raise RuntimeError(msg)
            print(f"  [WARN] {msg}")
        else:
            print(f"  [WARN] appmanifest_{appid}.acf(buildid)를 찾지 못해 Steam 빌드 일치 여부를 확인할 수 없습니다.")


def _is_reverted_to_original(game_dir: Path, backup_dir: Path) -> bool:
    """Steam 무결성 검사 등으로 Asset/data/filemap.bin이 원본으로 되돌아갔는지(또는 누락) 확인합니다."""
    bk_fm = backup_dir / "original" / "filemap.bin"
    gm_fm = game_dir / "Asset" / "data" / "filemap.bin"
    if not bk_fm.is_file() or bk_fm.is_symlink():
        return False
    if not gm_fm.is_file():
        return True
    try:
        if gm_fm.stat().st_size != bk_fm.stat().st_size:
            return False
        return sha256_file(gm_fm) == sha256_file(bk_fm)
    except OSError:
        return False


def _needs_reinstall(game_dir: Path, backup_dir: Path, installed: str | None) -> bool:
    """판 기록은 최신인데 게임 파일은 그렇지 않은 경우예요. 「이미 최신」으로 넘기면 깨진 게임이 켜져요."""
    if mods_link.unfinished(backup_dir, game_dir) or any(_missing_swaps(game_dir)):
        if installed is not None:
            print("[UPDATE] 지난번 설치나 모드 적용이 도중에 끊긴 흔적이 있어 패치를 다시 적용합니다.")
        return True
    if _is_reverted_to_original(game_dir, backup_dir):
        if installed is not None:
            print("[UPDATE] 게임 파일(filemap.bin)이 원본으로 되돌아가 있어 패치를 다시 적용합니다.")
        return True
    return False


def _guard_no_downgrade(installed_rec: str | None, patch_ver: str, force_version: bool) -> None:
    if installed_rec and patch_ver:
        try:
            if _compare_versions(installed_rec, patch_ver) > 0:
                msg = (
                    f"현재 설치된 버전(v{installed_rec})이 이 폴더의 버전(v{patch_ver})보다 높습니다. "
                    "구버전으로 다운그레이드되지 않도록 중단합니다. "
                    "네트워크 연결 후 다시 시도하거나 최신 ZIP을 받으세요(강제 진행: --force-version)."
                )
                if not force_version:
                    raise RuntimeError(msg)
                print(f"[WARN] {msg}")
        except ValueError:
            pass


def _forced_buildid(backup_dir: Path) -> str:
    """`--force-version` 으로 깔았을 때 게임의 실제 빌드 번호. 보통 설치면 빈 글이에요."""
    try:
        return str(json.loads((backup_dir / "installed-version.json").read_text(encoding="utf-8")).get("forced_buildid") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _is_buildid_changed(game_dir: Path, meta: dict, installed_buildid: str, backup_dir: Path) -> bool:
    meta_bid = str(meta.get("steam_buildid") or "").strip()
    if installed_buildid and meta_bid and installed_buildid != meta_bid:
        return True
    steam_bid = read_steam_buildid(game_dir, mods_link.STEAM_APPID)
    forced = _forced_buildid(backup_dir)
    if steam_bid and forced:
        return steam_bid != forced  # --force-version 으로 깐 바로 그 빌드면 매번 다시 깔지 않아요
    if steam_bid and installed_buildid and steam_bid != installed_buildid:
        return True
    if steam_bid and meta_bid and steam_bid != meta_bid:
        return True
    return False


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _write_installed_version(backup_dir: Path, payload: dict) -> None:
    _atomic_write_json(backup_dir / "installed-version.json", payload)


def _prompt_yes_no(prompt: str, auto_yes: bool) -> bool:
    if auto_yes:
        print(f"{prompt}Y (--yes)")
        return True
    try:
        ans = input(prompt).strip().lower()
    except EOFError:
        print("")
        return False
    except KeyboardInterrupt:
        print("")
        raise
    return ans in ("", "y", "yes")


def _is_allowed_download_host(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() != "https":
        return False
    host = (parsed.hostname or "").lower()
    return host == "github.com" or host.endswith(".githubusercontent.com")


def _validate_latest_manifest(data: object, github_repo: str) -> dict:
    if not isinstance(data, dict):
        raise ValueError("latest.json 형식이 올바르지 않습니다.")
    raw_ver = _normalize_ver(str(data.get("version") or ""))
    if not raw_ver or not SAFE_VER_DIR_RE.fullmatch(raw_ver) or raw_ver in (".", ".."):
        raise ValueError("latest.json version 값이 올바르지 않습니다.")
    _parse_version(raw_ver)

    asset_name = data.get("asset_name")
    if (
        not isinstance(asset_name, str)
        or not asset_name
        or "/" in asset_name
        or "\\" in asset_name
        or ".." in asset_name
        or asset_name in (".", "..")
        or re.match(r"^[A-Za-z]:", asset_name)
        or not asset_name.lower().endswith(".zip")
    ):
        raise ValueError("latest.json asset_name 값이 올바르지 않습니다.")

    download_url = data.get("download_url")
    expected_prefix = f"https://github.com/{github_repo}/releases/download/"
    if (
        not isinstance(download_url, str)
        or any(ch.isspace() or ord(ch) < 32 for ch in download_url)
        or not download_url.startswith(expected_prefix)
    ):
        raise ValueError("허용되지 않은 다운로드 주소입니다.")
    parsed = urllib.parse.urlparse(download_url)
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() != "github.com":
        raise ValueError("허용되지 않은 다운로드 호스트입니다.")

    sha256_hex = data.get("sha256")
    if not isinstance(sha256_hex, str) or not SHA256_HEX_RE.fullmatch(sha256_hex):
        raise ValueError("latest.json sha256 형식이 올바르지 않습니다.")

    size_bytes = data.get("size_bytes")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or not (1 <= size_bytes <= UPDATE_MAX_BYTES):
        raise ValueError("latest.json size_bytes 값이 허용 범위(1B~200MB)를 벗어났습니다.")

    notes_ko = str(data.get("notes_ko") or "")
    steam_buildid = str(data.get("steam_buildid") or "").strip()
    return {
        "version": raw_ver,
        "steam_buildid": steam_buildid,
        "asset_name": asset_name,
        "download_url": download_url,
        "sha256": sha256_hex.lower(),
        "size_bytes": size_bytes,
        "notes_ko": notes_ko,
        "game_update": mods_link.clean_news(data.get("game_update")),
    }


def _is_core_update_member(member: str) -> bool:
    if member in ("install.bat", "restore.bat", "play.bat", "patch-data/meta.json", "patch-data/translations.json"):
        return True
    return (member.startswith(("scripts/", "mods/")) and member.endswith(".py")) or member.startswith("python/")


def _safe_extract_zip(zip_path: Path, target_dir: Path, forbidden_roots: tuple[Path, ...] = ()) -> dict[str, str]:
    if target_dir.exists() and target_dir.is_symlink():
        raise ValueError("업데이트 압축 해제 대상 폴더가 심볼릭 링크입니다.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target_resolved = target_dir.resolve()
    target_real = os.path.normcase(os.path.realpath(target_dir))
    forbidden_resolved = [os.path.normcase(os.path.realpath(p)) for p in forbidden_roots]

    def _within(base_real: str, cand: Path) -> bool:
        cr = os.path.normcase(os.path.realpath(cand))
        return cr == base_real or cr.startswith(base_real + ("" if base_real.endswith(os.sep) else os.sep))

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        seen_names: set[str] = set()
        total_header = 0
        validated: list[tuple[zipfile.ZipInfo, Path]] = []
        # 1) 헤더 선검사 + 500MB 누적 상한 (ZIP 폭탄이 메모리에 풀리기 전 차단)
        for info in infos:
            member = info.filename
            if not member or any(ord(ch) < 32 for ch in member):
                raise ValueError(f"허용되지 않은 ZIP 경로입니다: {member!r}")
            if "\\" in member or member.startswith("/") or re.match(r"^[A-Za-z]:", member):
                raise ValueError(f"허용되지 않은 ZIP 경로입니다: {member}")
            raw_parts = member.rstrip("/").split("/") if info.is_dir() else member.split("/")
            if any(p in ("", ".", "..") for p in raw_parts):
                raise ValueError(f"ZipSlip 경로 이탈이 감지되었습니다: {member}")
            if member in seen_names:
                raise ValueError(f"중복 ZIP 항목이 감지되었습니다: {member}")
            seen_names.add(member)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"심볼릭 링크 ZIP 항목은 허용되지 않습니다: {member}")
            declared_size = int(info.file_size or 0)
            if declared_size < 0:
                raise ValueError(f"ZIP 항목 크기가 올바르지 않습니다: {member}")
            total_header += declared_size
            if total_header > UPDATE_MAX_UNZIPPED_BYTES:
                raise ValueError("업데이트 ZIP 압축 해제 크기가 상한(500MB)을 초과했습니다.")
            dest = (target_dir / member).resolve()
            if dest != target_resolved and target_resolved not in dest.parents:
                raise ValueError(f"ZipSlip 대상 폴더 이탈이 감지되었습니다: {member}")
            if not _within(target_real, dest):
                raise ValueError(f"ZipSlip 실제 경로 이탈이 감지되었습니다: {member}")
            for fr in forbidden_resolved:
                if _within(fr, dest):
                    raise ValueError(f"보호 경로 덮어쓰기 시도가 감지되었습니다: {member}")
            validated.append((info, target_dir / Path(*raw_parts)))

        for needed in ("scripts/install.py", "patch-data/meta.json", "patch-data/translations.json"):
            if needed not in seen_names:
                raise ValueError(f"업데이트 압축 파일에 {needed} 파일이 없어요.")

        # 2) 스트리밍 해제 + 실제 읽은 바이트 수 상한 + 핵심 파일 SHA-256 수집 (ZipExtFile이 CRC-32 검증)
        total_written = 0
        core_hashes: dict[str, str] = {}
        for info, dest in validated:
            member = info.filename
            if info.is_dir():
                ensure_safe_subdir(target_dir, dest, member)
                dest.mkdir(parents=True, exist_ok=True)
                continue
            ensure_safe_subdir(target_dir, dest.parent, member)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() and dest.is_symlink():
                raise ValueError(f"압축 해제 대상에 심볼릭 링크가 있습니다: {member}")
            declared_size = int(info.file_size or 0)
            entry_written = 0
            hasher = hashlib.sha256() if _is_core_update_member(member) else None
            with zf.open(info, "r") as src_f, dest.open("wb") as dst_f:
                while True:
                    chunk = src_f.read(65536)
                    if not chunk:
                        break
                    entry_written += len(chunk)
                    total_written += len(chunk)
                    if total_written > UPDATE_MAX_UNZIPPED_BYTES:
                        raise ValueError("업데이트 ZIP 실제 해제 크기가 상한(500MB)을 초과했습니다.")
                    if entry_written > declared_size:
                        raise ValueError(f"업데이트 ZIP 헤더 크기와 실제 해제 크기가 다릅니다: {member}")
                    if hasher is not None:
                        hasher.update(chunk)
                    dst_f.write(chunk)
            if hasher is not None:
                core_hashes[member] = hasher.hexdigest().lower()
        return core_hashes


def _download_verified_zip(info: dict, user_agent: str, tmp_dir: Path) -> Path:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = tmp_dir / f".{info['asset_name']}.tmp.{os.getpid()}"
    req = urllib.request.Request(info["download_url"], headers={"User-Agent": user_agent})
    hasher = hashlib.sha256()
    downloaded = 0
    expected_size = info["size_bytes"]
    last_pct = -10
    try:
        with urllib.request.urlopen(req, timeout=UPDATE_TIMEOUT_SEC) as resp:
            if hasattr(resp, "geturl"):
                final_url = str(resp.geturl() or "")
                if final_url and not _is_allowed_download_host(final_url):
                    raise ValueError("허용되지 않은 리다이렉트 호스트가 감지되었습니다.")
            with tmp_zip.open("wb") as out_f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > UPDATE_MAX_BYTES or downloaded > expected_size:
                        raise ValueError("다운로드 크기가 예상 크기 또는 상한(200MB)을 초과했습니다.")
                    hasher.update(chunk)
                    out_f.write(chunk)
                    pct = int(downloaded * 100 // expected_size)
                    if pct >= last_pct + 10 or pct == 100:
                        print(f"  다운로드 중... {pct}% ({downloaded:,}/{expected_size:,} B)")
                        last_pct = pct
        if downloaded != expected_size:
            raise ValueError(f"다운로드 크기 불일치: {downloaded:,} B != {expected_size:,} B")
        actual_sha = hasher.hexdigest().lower()
        if actual_sha != info["sha256"]:
            raise ValueError(
                f"다운로드 SHA-256 불일치: {actual_sha[:16]}... != {info['sha256'][:16]}..."
            )
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_zip.unlink(missing_ok=True)
        raise
    return tmp_zip


def _extract_update_atomically(
    patch_root: Path,
    tmp_zip: Path,
    updates_root: Path,
    target_dir: Path,
    new_ver: str,
    zip_sha256: str,
    forbidden_roots: tuple[Path, ...],
) -> None:
    """업데이트 ZIP을 임시 폴더에 풀고 .verified.json을 기록한 뒤 원자적으로 배치합니다."""
    ensure_safe_subdir(patch_root, updates_root, "updates")
    updates_root.mkdir(parents=True, exist_ok=True)
    ensure_safe_subdir(patch_root, updates_root, "updates")
    ensure_safe_subdir(patch_root, target_dir, f"updates/v{new_ver}")
    stage_dir = updates_root / f".tmp-v{new_ver}-{os.getpid()}-{time.time_ns()}"
    old_dir: Path | None = None
    try:
        core_hashes = _safe_extract_zip(tmp_zip, stage_dir, forbidden_roots=forbidden_roots)
        marker = {
            "schema_version": 1,
            "version": new_ver,
            "zip_sha256": zip_sha256.lower(),
            "verified_at_utc": _utc_now_str(),
            "files": core_hashes,
        }
        _atomic_write_json(stage_dir / ".verified.json", marker)
        if target_dir.exists():
            ensure_safe_subdir(patch_root, target_dir, f"updates/v{new_ver}")
            if _holds_backup(target_dir):
                raise ValueError(f"이 판의 폴더에 원본 백업이 있어서 덮어쓰지 않았어요. 새 폴더에 다시 풀어 주세요: {target_dir}")
            old_dir = updates_root / f".old-v{new_ver}-{os.getpid()}-{time.time_ns()}"
            os.replace(target_dir, old_dir)
            try:
                os.replace(stage_dir, target_dir)
            except BaseException:
                if not target_dir.exists() and old_dir.exists():
                    try:
                        os.replace(old_dir, target_dir)
                    except OSError:
                        pass
                raise
            shutil.rmtree(old_dir, ignore_errors=True)
            old_dir = None
        else:
            os.replace(stage_dir, target_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)


def _is_verified_cached_dir(patch_root: Path, cache_dir: Path, expected_ver: str) -> Path | None:
    """캐시된 업데이트 폴더의 심볼릭 링크/정션 여부와 .verified.json SHA-256을 검증합니다."""
    try:
        ensure_safe_subdir(patch_root, cache_dir, f"updates/v{expected_ver}")
        if not cache_dir.is_dir():
            return None
        # 옛 검증표에는 번역 파일이 없어도, 실제 설치에는 반드시 필요해요.
        for needed in ("patch-data/meta.json", "patch-data/translations.json"):
            data = resolve_safe_rel(cache_dir, needed, needed)
            if not data.is_file() or not data.stat().st_size:
                return None
        marker_path = resolve_safe_rel(cache_dir, ".verified.json", ".verified.json")
        if not marker_path.is_file() or marker_path.is_symlink():
            print(f"[WARN] 캐시 v{expected_ver}에 .verified.json 마커가 없어 무시합니다.")
            return None
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if not isinstance(marker, dict) or _normalize_ver(str(marker.get("version") or "")) != _normalize_ver(expected_ver):
            print(f"[WARN] 캐시 v{expected_ver}의 .verified.json 버전이 일치하지 않아 무시합니다.")
            return None
        files = marker.get("files")
        if not isinstance(files, dict) or "scripts/install.py" not in files:
            print(f"[WARN] 캐시 v{expected_ver}의 .verified.json 형식이 올바르지 않아 무시합니다.")
            return None
        for rel, exp_sha in files.items():
            if not isinstance(exp_sha, str) or not SHA256_HEX_RE.fullmatch(exp_sha):
                print(f"[WARN] 캐시 v{expected_ver}의 해시 항목이 올바르지 않아 무시합니다.")
                return None
            fp = resolve_safe_rel(cache_dir, rel, f"cache/{rel}")
            if not fp.is_file() or fp.is_symlink() or sha256_file(fp).lower() != exp_sha.lower():
                print(f"[WARN] 캐시 v{expected_ver}의 파일 무결성 검증 실패({rel})로 무시합니다.")
                return None
        cand = resolve_safe_rel(cache_dir, "scripts/install.py", "scripts/install.py")
        return cand if cand.is_file() else None
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"[WARN] 캐시 v{expected_ver} 검증 실패로 무시합니다: {exc}")
        return None


def _find_newer_cached_installer(
    patch_root: Path,
    cur_patch_ver: str,
    minimum_ver: str | None = None,
) -> tuple[str, Path] | None:
    """updates/ 아래에서 현재 루트 버전보다 높고 .verified.json 검증을 통과한 최신 install.py를 찾습니다."""
    updates_root = patch_root / "updates"
    if not cur_patch_ver or not updates_root.is_dir():
        return None
    try:
        ensure_safe_subdir(patch_root, updates_root, "updates")
    except ValueError as exc:
        print(f"[WARN] {exc}")
        return None
    try:
        self_resolved = os.path.normcase(os.path.realpath(Path(__file__)))
    except OSError:
        self_resolved = None
    cands: list[tuple[str, Path]] = []
    try:
        children = list(updates_root.iterdir())
    except OSError:
        return None
    for child in children:
        if not child.is_dir() or child.is_symlink() or child.name.startswith(("_", ".")):
            continue
        ver = _normalize_ver(child.name)
        if not ver or not SAFE_VER_DIR_RE.fullmatch(ver):
            continue
        try:
            if _compare_versions(ver, cur_patch_ver) <= 0 or (minimum_ver and _compare_versions(ver, minimum_ver) < 0):
                continue
        except ValueError:
            continue
        cands.append((ver, child))
    cands.sort(key=lambda item: _parse_version(item[0]), reverse=True)
    for ver, cdir in cands:
        cand = _is_verified_cached_dir(patch_root, cdir, ver)
        if cand is None:
            continue
        try:
            if self_resolved is not None and os.path.normcase(os.path.realpath(cand)) == self_resolved:
                continue
        except OSError:
            continue
        return (ver, cand)
    return None


def _run_forwarded_installer(
    new_script: Path,
    backup_dir: Path,
    game_dir: Path,
    args: argparse.Namespace,
) -> int:
    cmd = [
        sys.executable,
        *(("-X", "utf8") if sys.flags.utf8_mode else ()),  # 함께 든 파이썬은 환경변수 PYTHONUTF8 을 안 읽어요
        "-B",
        str(new_script),
        "--no-update",
        "--game-dir",
        str(game_dir),
        "--backup-dir",
        str(backup_dir.resolve()),
    ]
    if args.no_text:
        cmd.append("--no-text")
    if args.no_fonts:
        cmd.append("--no-fonts")
    if args.no_images:
        cmd.append("--no-images")
    if getattr(args, "no_shader", False):
        cmd.append("--no-shader")
    if getattr(args, "mod_menu", None) is not None:
        cmd.append("--mod-menu" if args.mod_menu else "--no-mod-menu")
    if args.force_version:
        cmd.append("--force-version")
    if getattr(args, "update_only", False) and not mods_link.is_restored(backup_dir):
        cmd.append("--update-only")
    if args.yes:
        cmd.append("--yes")
    if getattr(args, "name_mode", None) in ("pinyin", "hanja"):
        cmd.extend(["--name-mode", str(args.name_mode)])
    proc = subprocess.run(cmd)
    return int(proc.returncode)


def _choices_changed(args: argparse.Namespace, backup_dir: Path, meta: dict) -> bool:
    """온라인·오프라인 모두 사용자가 지정한 이름 표기와 설정 화면을 확인해요."""
    mode = getattr(args, "name_mode", None)
    default = "pinyin" if meta.get("default_name_mode") == "pinyin" else "hanja"
    if mode in ("pinyin", "hanja") and mode != (_read_installed_name_mode(backup_dir) or default):
        return True
    menu = getattr(args, "mod_menu", None)
    return menu is not None and menu != _saved_mod_menu(backup_dir)


def _check_and_run_update(
    meta: dict,
    backup_dir: Path,
    game_dir: Path,
    args: argparse.Namespace,
) -> int | None:
    home = _home()
    _clear_downloads(home)
    github_repo = str(meta.get("github_repo") or "").strip()
    if not github_repo or not GITHUB_REPO_RE.fullmatch(github_repo):
        return None
    patch_ver = _normalize_ver(str(meta.get("patch_version") or ""))
    if not patch_ver:
        return None
    try:
        _parse_version(patch_ver)
    except ValueError:
        return None

    installed_rec, installed_buildid = _read_installed_info(backup_dir)
    installed_ver = patch_ver
    if installed_rec and _compare_versions(installed_rec, installed_ver) > 0:
        installed_ver = installed_rec
    update_only = bool(getattr(args, "update_only", False))
    mode_changed = _choices_changed(args, backup_dir, meta)
    buildid_changed = _is_buildid_changed(game_dir, meta, installed_buildid, backup_dir)
    reverted = _needs_reinstall(game_dir, backup_dir, installed_rec)
    has_current_local = (
        installed_rec is not None
        and _compare_versions(installed_rec, patch_ver) >= 0
        and not buildid_changed
        and not mode_changed
        and not reverted
    )

    user_agent = f"touqi-ko-patch/{patch_ver}"
    latest_url = f"https://github.com/{github_repo}/releases/latest/download/latest.json"
    print(f"[UPDATE] 최신 버전을 확인합니다... ({github_repo})")
    try:
        req = urllib.request.Request(latest_url, headers={"User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=UPDATE_TIMEOUT_SEC) as resp:
            if hasattr(resp, "geturl"):
                final_url = str(resp.geturl() or "")
                if final_url and not _is_allowed_download_host(final_url):
                    raise ValueError("허용되지 않은 리다이렉트 호스트")
            raw = resp.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("latest.json 크기 초과")
        latest_raw = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, http.client.HTTPException, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        cached = _find_newer_cached_installer(home, patch_ver, installed_rec)
        if cached and (not update_only or not has_current_local or _compare_versions(cached[0], installed_ver) > 0):
            print(f"[UPDATE] 서버에 연결할 수 없지만 이미 받아 둔 새 판(v{cached[0]})이 있어요.")
            if _prompt_yes_no(f"이 판으로 설치할까요? [Y/n]: ", auto_yes=args.yes or update_only):
                return _run_forwarded_installer(cached[1], backup_dir, game_dir, args)
        if update_only and has_current_local:
            print(f"[UPDATE] 업데이트 서버에 연결할 수 없어 재패치를 건너뜁니다 (현재 v{installed_rec}).")
            return 0
        _guard_no_downgrade(installed_rec, patch_ver, args.force_version)
        print("[UPDATE] 업데이트 서버에 연결할 수 없어 현재 버전으로 계속 진행합니다.")
        return None

    try:
        latest = _validate_latest_manifest(latest_raw, github_repo)
    except ValueError as exc:
        print(f"[ERROR] 업데이트 정보 보안 검증 실패: {exc}")
        return 1
    mods_link.save_news(backup_dir, latest["game_update"])

    new_ver = latest["version"]
    latest_bid = str(latest.get("steam_buildid") or "").strip()
    if latest_bid and installed_buildid and latest_bid != installed_buildid:
        buildid_changed = True
    refetch = False  # 깔린 판을 받아 둔 폴더(updates)가 없어져서 다시 받아야 하는지
    if _compare_versions(new_ver, installed_ver) <= 0:
        if (
            update_only
            and installed_rec is not None
            and _compare_versions(installed_rec, new_ver) >= 0
            and _compare_versions(installed_rec, patch_ver) >= 0
            and not buildid_changed
            and not mode_changed
            and not reverted
        ):
            print(f"[UPDATE] 이미 최신 버전(v{installed_rec})이 설치되어 있습니다.")
            return 0
        cached = _find_newer_cached_installer(home, patch_ver, installed_ver)
        refetch = cached is None and new_ver == installed_ver and (_is_kit() or _compare_versions(installed_ver, patch_ver) > 0)
        if refetch:
            print(f"[UPDATE] 설치된 v{new_ver} 의 파일 폴더(updates)가 없어서 다시 받아요.")
        elif _compare_versions(installed_ver, patch_ver) > 0:
            print(f"[UPDATE] 이미 더 새로운 버전(v{installed_ver})이 설치되어 있습니다.")
            if cached is not None:
                cver, cached_script = cached
                if _prompt_yes_no(
                    f"이미 받아 둔 v{cver} 설치 스크립트로 실행할까요? [Y/n]: ",
                    auto_yes=args.yes or update_only,
                ):
                    return _run_forwarded_installer(cached_script, backup_dir, game_dir, args)
            _guard_no_downgrade(installed_rec, patch_ver, args.force_version)
            print(f"[UPDATE] 현재 폴더 버전(v{patch_ver})으로 계속 진행합니다.")
        else:
            print(f"[UPDATE] 이미 최신 버전(v{patch_ver})입니다.")
        if not refetch:
            return None

    if not refetch:
        print(f"[UPDATE] 새 버전 v{new_ver}이 있습니다.")
        if latest["notes_ko"]:
            print(f"  변경 내용: {latest['notes_ko']}")
    if not _prompt_yes_no(
        f"v{new_ver} 을 다시 받아서 설치할까요? [Y/n]: "
        if refetch
        else f"새 버전 v{new_ver}이 있습니다. 지금 받아서 업데이트할까요? [Y/n]: ",
        auto_yes=args.yes,
    ):
        if refetch or _is_kit() or (update_only and has_current_local):
            print("[안내] 받지 않았어요. 게임 파일은 그대로예요.")
            return 0
        if installed_rec and _compare_versions(installed_rec, patch_ver) > 0:
            # 방금 거절한 새 판이 캐시에 있어도 깔지 않아요. 현재 쓰는 판만 제안해요.
            current = _is_verified_cached_dir(home, home / "updates" / f"v{installed_rec}", installed_rec)
            if current and _prompt_yes_no(f"쓰던 v{installed_rec}으로 다시 설치할까요? [Y/n]: ", auto_yes=False):
                return _run_forwarded_installer(current, backup_dir, game_dir, args)
            _guard_no_downgrade(installed_rec, patch_ver, args.force_version)
        print("[UPDATE] 업데이트를 건너뛰고 현재 버전으로 계속 진행합니다.")
        return None

    updates_root = home / "updates"
    tmp_dir = updates_root / "_tmp"
    target_dir = updates_root / f"v{new_ver}"
    try:
        ensure_safe_subdir(home, updates_root, "updates")
        ensure_safe_subdir(home, tmp_dir, "updates/_tmp")
        ensure_safe_subdir(home, target_dir, f"updates/v{new_ver}")
    except ValueError as exc:
        print(f"[ERROR] {exc}")
        return 1
    if target_dir.resolve() == home.resolve() or updates_root.resolve() not in target_dir.resolve().parents:
        print("[ERROR] 허용되지 않은 업데이트 대상 폴더입니다.")
        return 1

    failed = None
    with mods_link.write_lock(updates_root):
        try:
            tmp_zip = _download_verified_zip(latest, user_agent=user_agent, tmp_dir=tmp_dir)
        except (urllib.error.URLError, urllib.error.HTTPError, http.client.HTTPException, TimeoutError, OSError) as exc:
            failed = exc
        except ValueError as exc:
            print(f"[ERROR] 업데이트 다운로드 보안/무결성 검증 실패로 중단합니다: {exc}")
            return 1
        else:
            try:
                _extract_update_atomically(
                    patch_root=home, tmp_zip=tmp_zip, updates_root=updates_root, target_dir=target_dir,
                    new_ver=new_ver, zip_sha256=latest["sha256"],
                    forbidden_roots=(backup_dir, home / "backup", home / "install.bat", home / "restore.bat", home / "play.bat"),
                )
            except (OSError, ValueError, zipfile.BadZipFile) as exc:
                print(f"[ERROR] 업데이트 파일 압축 해제/무결성 검증 실패로 중단합니다: {exc}")
                return 1
            finally:
                with contextlib.suppress(OSError):
                    tmp_zip.unlink(missing_ok=True)

    # 자식 설치기도 묵은 판을 정리하려면 같은 잠금이 필요해요.
    if failed is not None:
        if update_only and has_current_local:
            print(f"[UPDATE] 다운로드 중 오류가 발생해 재패치를 건너뜁니다 (현재 v{installed_rec}): {failed}")
            return 0
        cached = _find_newer_cached_installer(home, patch_ver, installed_rec)
        if cached is not None:
            print(f"[UPDATE] 새 판을 아직 받을 수 없어서, 이미 받아 둔 v{cached[0]} 설치기를 써요: {failed}")
            return _run_forwarded_installer(cached[1], backup_dir, game_dir, args)
        _guard_no_downgrade(installed_rec, patch_ver, args.force_version)
        print(f"[UPDATE] 다운로드 중 오류가 발생해 현재 버전으로 계속 진행합니다: {failed}")
        return None

    new_script = target_dir / "scripts" / "install.py"
    print(f"[UPDATE] v{new_ver} 검증 완료 — 새 버전 설치 스크립트를 실행합니다...")
    rc = _run_forwarded_installer(new_script, backup_dir, game_dir, args)
    if rc:
        return rc
    new_play_bat = target_dir / "play.bat"
    root_play_bat = home / "play.bat"
    if new_play_bat.is_file() and (not root_play_bat.is_file() or not update_only):
        try:
            _atomic_copy2(new_play_bat, root_play_bat)
            print("[UPDATE] play.bat을 최신 버전으로 갱신했습니다.")
        except OSError:
            pass

    return rc


def _clear_downloads(home: Path) -> None:
    """지난번에 받다가 끊긴 ZIP(약 50MB)을 치워요. 다른 창이 받는 중이면 그냥 둬요."""
    updates = home / "updates"
    if not updates.is_dir():
        return
    with contextlib.suppress(RuntimeError, OSError, ValueError):
        ensure_safe_subdir(home, updates / "_tmp", "updates/_tmp")
        with mods_link.write_lock(updates):
            mods_link.sweep_downloads(updates)


def _has_game_data(game_dir: Path) -> bool:
    """게임 폴더인지 봐요. 교체 도중 꺼져 `filemap.bin` 이 옆 이름으로 치워진 상태도 게임 폴더예요."""
    data = game_dir / "Asset" / "data"
    return (
        (data / "filemap.bin").is_file()
        or (data / f"filemap.bin{_ApplyTxn.SUFFIX}").is_file()
        or any(data.glob(".filemap.bin.prev.*"))
    )


def _swap_pairs(game_dir: Path):
    """현재와 옛 판이 남긴 교체 사본과 원래 위치를 짝지어요. 링크는 따라가지 않아요."""
    for folder in mods_link.swap_dirs(game_dir):
        for prev in (*folder.glob(f"*{_ApplyTxn.SUFFIX}"), *folder.glob(".*.prev.*")):
            m = re.fullmatch(r"\.(.+)\.prev\.\d+\.\d+|(.+)" + re.escape(_ApplyTxn.SUFFIX), prev.name)
            if m is None or mods_link._is_link(prev) or not prev.is_file():
                continue
            target = prev.with_name(m.group(1) or m.group(2))
            if mods_link.is_game_target(target.relative_to(game_dir)) and not mods_link._is_link(target):
                ensure_safe_subdir(game_dir, target, "중단된 파일")
                yield prev, target


def _missing_swaps(game_dir: Path):
    return ((old, target) for old, target in _swap_pairs(game_dir) if not target.exists())


def _revive_missing(game_dir: Path, backup_dir: Path, *, restoring: bool = False, meta: dict | None = None) -> None:
    """설치·복구 잠금 안에서 옛 판이 옆으로 치워 둔 파일을 돌려놓아요."""
    missing = list(_missing_swaps(game_dir))
    if not restoring and not missing:
        return
    manifest_path = resolve_safe_rel(backup_dir, "manifest.json", "백업 목록")
    if not manifest_path.is_file() and missing and meta is not None:
        prior = _find_previous_backup(backup_dir, meta)
        if prior:
            manifest_path = resolve_safe_rel(prior, "manifest.json", "이전 백업 목록")
    manifest = {}
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("백업 목록이 올바르지 않아요.")
        changed = _build_changed_message(manifest, game_dir)
        if changed:
            raise RuntimeError(changed)
    if missing:
        saved = str(manifest.get("buildid") or manifest.get("steam_buildid") or "").strip()
        if not saved or saved != read_steam_buildid(game_dir, mods_link.STEAM_APPID):
            raise RuntimeError("중단된 파일이 지금 게임과 같은 빌드인지 확인할 수 없어요. Steam 게임 파일 무결성 검사를 해 주세요.")
    for prev, target in missing:
        if target.exists() or mods_link._is_link(target):
            continue
        mods_link.replace_owned(prev, target)
        print(f"  도중에 끊긴 작업이 치워 둔 파일을 제자리에 돌려놓았어요: {target.name}")


def _discover_steam_game_dir(allow_missing_filemap: bool = False) -> Path | None:
    candidates: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            for root_key, sub in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            ):
                # 사용자 키는 SteamPath, 컴퓨터 키는 InstallPath 라는 이름을 써요
                value_name = "SteamPath" if root_key == winreg.HKEY_CURRENT_USER else "InstallPath"
                try:
                    with winreg.OpenKey(root_key, sub) as k:
                        val, _ = winreg.QueryValueEx(k, value_name)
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
    for cand in candidates:
        if _has_game_data(cand):
            return cand
        if allow_missing_filemap and cand.is_dir() and (cand / "Asset").is_dir():
            return cand
    return None


def _original_mismatch(name: str, expected: str, current: str, meta: dict) -> str:
    return (
        f"원본 파일 SHA-256이 지원 버전(buildid {meta.get('steam_buildid')})과 다릅니다: {name}\n"
        f"  예상: {expected[:16]}... / 현재: {current[:16]}...\n"
        "  - 이 한글패치를 다른 폴더에서 이미 설치했다면: 예전 패치 폴더의 backup 폴더를 이 폴더로 통째로 복사한 뒤 다시 실행하세요.\n"
        "  - 그 밖에는(다른 패치 적용·게임 업데이트): Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → "
        "「게임 파일 무결성 검사」를 한 뒤 install.bat 을 다시 눌러 주세요."
    )


def _find_previous_backup(backup_root: Path, meta: dict, *, newer_than: str | None = None) -> Path | None:
    """옆에 있는 예전 패치 폴더의 원본 백업 가운데 가장 온전하고 판이 높은 것. 이 판의 기준 원본과 같은 것만 봐요."""
    expected: dict[str, dict] = meta.get("expected_originals") or {}
    beside = backup_root.resolve().parent.parent
    found: list[tuple[tuple, Path]] = []
    seen: set[Path] = set()
    for mf in [*beside.glob("*/backup/manifest.json"), *beside.glob("touqi*/*/backup/manifest.json")]:
        old = mf.parent
        if old in seen or old.resolve() == backup_root.resolve() or not expected:
            continue
        seen.add(old)
        ver, _ = _read_installed_info(old)
        if newer_than and (not ver or _compare_versions(ver, newer_than) <= 0):
            continue
        if not all((old / "original" / fn).is_file() and sha256_file(old / "original" / fn) == e["sha256"] for fn, e in expected.items()):
            continue
        whole = ((old / "original" / "engine.cg").is_file(), find_msyh_backup(old) is not None, find_bitmap_shader_backup(old) is not None)
        found.append(((0 if newer_than else sum(whole), _parse_version(ver) if ver else ((0, 0, 0), 0, ()), mf.stat().st_mtime), old))
    return max(found, key=lambda x: x[0])[1] if found else None


def _adopt_previous_backup(backup_root: Path, game_dir: Path, meta: dict) -> None:
    """새 ZIP을 새 폴더에 푼 경우: 옆에 있는 예전 패치 폴더의 원본 백업을 복사해 이어받아요.

    게임이 이미 패치돼 있고, 백업이 이 판의 기준 원본과 정확히 같을 때만요. 예전 폴더는 그대로 둬요.
    """
    expected: dict[str, dict] = meta.get("expected_originals") or {}
    if (backup_root / "manifest.json").exists() or not expected:
        return
    if sha256_file(game_dir / "Asset" / "data" / "filemap.bin") == expected["filemap.bin"]["sha256"]:
        return
    old = _find_previous_backup(backup_root, meta)
    if old is not None:
        mods_link.copy_tree_atomically(old, backup_root)
        print(f"[안내] 예전 패치 폴더의 원본 백업을 이어받았어요: {old}")


def _set_aside_old_build(backup_root: Path, game_dir: Path, meta: dict, dry_run: bool) -> bool:
    """예전 빌드의 백업은 옆에 보존해요. 새로 백업할 빌드면 검사만 할 때도 True를 돌려줘요.

    지금 게임 파일이 이 판의 기준 원본과 같을 때만 옮겨요. 아니면 아무것도 바꾸지 않고 멈춰 안내해요.
    """
    mf = backup_root / "manifest.json"
    if not mf.is_file():
        return False
    manifest = json.loads(mf.read_text(encoding="utf-8"))
    expected: dict[str, dict] = meta.get("expected_originals") or {}
    have = {e["name"]: e["sha256"] for e in manifest["files"]}
    old_bid = str(manifest.get("buildid") or manifest.get("steam_buildid") or "").strip()
    meta_bid = str(meta.get("steam_buildid") or "").strip()
    now_bid = read_steam_buildid(game_dir, mods_link.STEAM_APPID) or meta_bid
    same_files = all(have.get(fn, e["sha256"]) == e["sha256"] for fn, e in expected.items())
    if same_files and (not old_bid or not now_bid or old_bid == now_bid):
        return False
    asset_data = game_dir / "Asset" / "data"
    if not all((asset_data / fn).is_file() and sha256_file(asset_data / fn) == e["sha256"] for fn, e in expected.items()):
        raise RuntimeError(
            f"게임이 업데이트됐어요(백업한 빌드 {old_bid or '모름'} / 지금 빌드 {now_bid}). 그런데 게임 파일에 예전 패치가 남아 있어서, "
            "아무것도 바꾸지 않고 멈췄어요.\n"
            "  1) Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → 「게임 파일 무결성 검사」를 눌러 주세요.\n"
            "  2) 끝나면 install.bat 을 다시 눌러 주세요. 예전 백업은 자동으로 옆에 옮겨 두고 새로 백업해요."
        )
    # 위치표가 바뀌고 모드가 바꾼 다른 팩만 남았을 수도 있어요. 백업을 옮기기 전에 먼저 봐요.
    _verify_extra_packs(game_dir, asset_data / "filemap.bin",
                        {f"asset/data/{name.casefold()}" for name in expected}, {}, backup_root)
    if dry_run:
        return True
    name_mode = _read_installed_name_mode(backup_root)
    mod_menu = _saved_mod_menu(backup_root)
    aside = backup_root.with_name(f"{backup_root.name}-{old_bid or 'old'}")
    if aside.exists():
        aside = aside.with_name(f"{aside.name}-{time.strftime('%Y%m%d-%H%M%S')}")
    # 백업을 옮기기 전에 선택과 글꼴부터 준비해요. 복사 중 끊기거나 잠겨도 다음에 그대로 다시 읽어요.
    with tempfile.TemporaryDirectory(prefix=".touqi-prepare-", dir=backup_root.parent) as temp:
        ready = Path(temp) / "backup"
        try:
            _write_installed_version(ready, {"name_mode": name_mode, "mod_menu": mod_menu})
            options = resolve_safe_rel(backup_root, "mods/active-mods.json", "이전 모드 선택")
            if options.is_file():
                _atomic_copy2(options, ready / "mods/active-mods.json")
                mods_link.mark_state(ready / "mods", "original")
            for name in ("own.ttf", "own.otf", "own.ttc", "name.txt"):
                rel = f"mods/own-font/{name}"
                src = resolve_safe_rel(backup_root, rel, "이전 내 글꼴")
                if src.is_file():
                    _atomic_copy2(src, ready / rel)
        except OSError as exc:
            raise RuntimeError(f"모드 설정과 글꼴을 복사하지 못해 이전 백업을 그대로 뒀어요. {exc}") from exc
        mods_link.release_old_locks(backup_root)
        try:
            os.replace(backup_root, aside)
            try:
                os.replace(ready, backup_root)
            except BaseException:
                os.replace(aside, backup_root)
                raise
        except OSError as exc:
            raise RuntimeError(
                f"백업 폴더를 옮기지 못했어요. 폴더를 연 창을 닫고 다시 실행해 주세요: {backup_root} ({exc})"
            ) from exc
        finally:
            mods_link.refresh_old_locks(backup_root)
        print(f"[안내] 게임이 업데이트돼서 예전 백업을 옮겨 두고 새로 백업해요: {aside}")
    return True


def _carry_known_originals(backup_root: Path, game_dir: Path, meta: dict, pdata: Path) -> None:
    """엔진 · 글꼴 · 셰이더의 원본 백업이 없으면, 옆으로 옮겨 둔 옛 백업(`backup-빌드번호`)에서 가져와요.

    게임 업데이트는 팩만 바꾸고 이 셋은 패치된 채 둘 수 있어요. 이 판이 아는 원본과 똑같은 파일만,
    그것도 게임 쪽 파일이 우리가 패치한 것일 때만 가져와요. 게임이 새로 준 파일이면 옛 원본이 더는 원본이 아니에요.
    """
    root = backup_root.resolve()
    asides = sorted((d for d in root.parent.glob(f"{root.name}-*") if (d / "manifest.json").is_file()), key=lambda d: d.stat().st_mtime, reverse=True)
    if not asides:
        return
    menu = set().union(*(mods_link.menu_hashes(d / "mods") for d in (root, *asides)))  # 설정 화면을 얹은 엔진 · 셰이더도 우리 것이에요
    ours: dict[str, bool] = {}
    known: dict[str, str] = {"msyh.ttc": str(meta.get("expected_msyh_sha256") or EXPECTED_MSYH_SHA256)}
    font = game_dir / "Asset/font/msyh.ttc"
    alt = font.with_name("malgun.ttf")
    fonts = {known["msyh.ttc"]}.union(*(mods_link.screen_font_hashes(d / "mods") for d in (root, *asides)))  # 조선굴림 · 내 글꼴도 우리가 놓은 것이에요
    if alt.is_file() and alt.stat().st_size:
        fonts.add(sha256_file(alt))
    ours["msyh.ttc"] = not font.is_file() or sha256_file(font) in fonts
    if (pdata / "engine-ui.json").is_file():
        import patch_engine_cg as pec

        spec = pec.load_patch_spec(pdata / "engine-ui.json")
        known["original/engine.cg"] = spec.expected_sha256
        cur = game_dir / pec.DEFAULT_ENGINE_REL
        ours["original/engine.cg"] = not cur.is_file() or sha256_file(cur) in (spec.expected_sha256, spec.patched_sha256, *menu)
    if (SCRIPT_DIR / "patch_bitmap_shader.py").is_file():
        import patch_bitmap_shader as pbs

        known["original/bitmap.cmgl"] = pbs.ORIGINAL_SHA256
        cur, seen = game_dir / "Asset/shader/bitmap.cmgl", (pbs.ORIGINAL_SHA256, pbs.PATCHED_SHA256, pbs.LEGACY_OUTLINE_SHA256, *menu)
        ours["original/bitmap.cmgl"] = not cur.is_file() or sha256_file(cur) in seen
    for rel, sha in known.items():
        name = Path(rel).name
        if not ours[rel] or any((root / r).is_file() for r in (name, f"original/{name}")):
            continue
        for src in (d / r for d in asides for r in (f"original/{name}", name)):
            if src.is_file() and not src.is_symlink() and sha256_file(src) == sha:
                _atomic_copy2(src, root / rel)
                print(f"  -> 예전 백업에서 원본을 가져왔어요: {name}")
                break


def _mod_leftovers(backup_dir: Path, game_dir: Path) -> dict[str, Path]:
    """모드가 바꿔 둔 파일 → 원본. 원본을 모르는 채 팩이 바뀌어 있으면 손대기 전에 멈춰요."""
    out = mods_link.leftovers(backup_dir / "mods", game_dir)
    _verify_extra_packs(game_dir, backup_dir / "original/filemap.bin", mods_link.main_targets(backup_dir), out, backup_dir)
    return out


def _verify_extra_packs(game_dir: Path, filemap: Path, listed: set[str], originals: dict[str, Path], backup_dir: Path) -> None:
    entries = mods_link.pack_entries(filemap)
    for idx in range(6):
        name = f"data{idx:02d}.bin"
        rel = f"Asset/data/{name}"
        fp = originals.get(rel, game_dir / rel)
        if entries is None or rel.casefold() in listed or not fp.is_file() or mods_link.pack_fits(entries, fp, name):
            continue
        raise RuntimeError(
            f"{rel} 이 원본이 아닌데 되돌릴 백업을 찾지 못해서, 아무것도 바꾸지 않고 멈췄어요.\n"
            f"  예전에 받은 모드팩(touqi-mods) 폴더가 있으면 {backup_dir.resolve().parent.parent} 안으로 옮기고 다시 실행해 주세요.\n"
            "  이미 지웠다면 Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → 「게임 파일 무결성 검사」를 한 뒤 다시 실행해 주세요."
        )


_RELAY_MARK = "# touqi-ko-patch: relay"
_RELAY = _RELAY_MARK + '''
"""자동 업데이트로 받은 새 판 설치기로 넘겨요. 이 폴더에 처음 들어 있던 설치기는 install-base.py 예요."""
import hashlib
import json
import runpy
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
script = here.parent / "@NEW@"
root = script.parent.parent
try:
    stamp = root / ".verified.json"
    if stamp.resolve() != stamp or not root.is_relative_to(here.parent / "updates"):
        raise ValueError
    marker = json.loads(stamp.read_text(encoding="utf-8"))
    files = marker["files"]
    # 예전 검증표는 설치기 지문만 담았어요. 자료의 존재는 별도로 확인해요.
    ok = (marker["version"].removeprefix("v") == root.name.removeprefix("v")
          and isinstance(files, dict) and "scripts/install.py" in files)
    for name in set(files) | {"scripts/install.py", "patch-data/meta.json", "patch-data/translations.json"}:
        path = root / name
        if not ok or not path.is_relative_to(root) or path.resolve() != path or not path.is_file():
            ok = False
            break
        if name in ("scripts/install.py", "patch-data/meta.json", "patch-data/translations.json") and not path.stat().st_size:
            ok = False
            break
        if name in files:
            digest = hashlib.sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != files[name].lower():
                ok = False
                break
except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
    ok = False
if not ok:  # 새 판의 자료가 깨졌으면 따로 둔 설치기로 다시 받아요.
    script = here / "latest" / "scripts" / "install.py"
if not script.is_file():
    script = here / "install-base.py"
sys.path.insert(0, str(script.parent))
sys.argv[:1] = [str(script), "--backup-dir", str(here.parent / "backup")]
runpy.run_path(str(script), run_name="__main__")
'''


_KIT_EXTRA = (
    "patch-data/meta.json", "patch-data/engine-ui.json", "mods/safe_io.py", "mods/skins/patch_shaders.py",
    # 업데이트 폴더가 사라져도 남아 있는 모드 셰이더를 가릴 수 있게 색·설정 원본을 함께 둬요.
    "mods/ingame/settings.py", "mods/ingame/palettes.json", "mods/look/look.py", "mods/look/look.json",
    "mods/skins/shapes.py", "mods/skins/game_art.py",
)


def _is_kit() -> bool:
    """번역 자료 없이 설치기만 따로 둔 `scripts/latest` 에서 도는지. 되돌리기와 다시 받기만 할 수 있어요."""
    return PATCH_ROOT.name == "latest" and not (PATCH_ROOT / "patch-data" / "translations.json").is_file()


def _wants_mod_menu(args: argparse.Namespace) -> bool:
    if args.mod_menu is not None:
        return bool(args.mod_menu)
    return _saved_mod_menu(args.backup_dir)


def _saved_mod_menu(backup_dir: Path) -> bool:
    try:
        saved = json.loads((backup_dir / "installed-version.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return not (isinstance(saved, dict) and saved.get("mod_menu") is False)


def _add_mod_menu(args: argparse.Namespace, game_dir: Path, engine_plan: dict, shader_plan: dict,
                  *, keep_mods: bool = False, screen_font: str = "malgun") -> tuple[bool, str]:
    """방금 깐 한패 위에 게임 안 [모드 설정] 화면을 얹어요. 못 얹어도 한패는 그대로 두고 까닭만 알려요.

    `screen_font` 는 갱신하기 전에 쓰던 화면 글꼴이에요. 파일이 있으면 그대로 다시 넣어요.
    파이썬 기본 기능만 써요. 그림 재료는 여기서 만들지 않고, 전에 깔아 둔 것이 있으면 이어 써요.
    반환: (화면을 넣었는지, 실제로 넣은 화면 글꼴)
    """
    if screen_font != "malgun":
        try:
            return _put_mod_menu(args, game_dir, engine_plan, shader_plan, keep_mods, screen_font), screen_font
        except _FontGone as exc:
            print(f"  [안내] 쓰던 화면 글꼴을 다시 넣지 못했어요: {exc}", file=sys.stderr)
    return _put_mod_menu(args, game_dir, engine_plan, shader_plan, keep_mods, "malgun"), "malgun"


class _FontGone(Exception):
    """화면 글꼴 파일이 없거나 못 써서, 그 글꼴 없이 다시 해야 해요."""


def _screen_font_file(args: argparse.Namespace, game_dir: Path, pick: str) -> Path | None:
    """쓰던 화면 글꼴의 파일. 게임에만 남아 있으면 맑은 고딕으로 덮기 전에 챙겨 둬요."""
    mods = PATCH_ROOT / "mods"
    if str(mods) not in sys.path:
        sys.path.append(str(mods))
    try:
        from ingame import screen_font  # type: ignore

        own = screen_font.source(pick, args.backup_dir / "mods")
    except (ImportError, OSError, ValueError):
        own = None
    return mods_link.screen_font_file(args.backup_dir, game_dir, pick, own)


def _put_screen_font(args: argparse.Namespace, game_dir: Path, pick: str, txn: _ApplyTxn) -> dict:
    """고른 화면 글꼴을 `msyh.ttc` 자리에 놓고, 게임 안 코드에 넘길 값을 돌려줘요(모드 창의 [적용]과 같아요)."""
    from ingame import screen_font  # type: ignore

    slot = game_dir / "Asset" / "font" / "msyh.ttc"
    try:
        src = _screen_font_file(args, game_dir, pick)
        if src is None:
            raise ValueError("쓰던 글꼴 파일이 없어요")
        if find_msyh_backup(args.backup_dir) is None:
            raise ValueError("원본 글꼴의 백업이 없어요")
        entry = screen_font.index_entry(pick, args.backup_dir / "mods", src)
        txn.protect(slot)
        _atomic_copy2(src, slot)
        if sha256_file(slot) != sha256_file(src):
            raise ValueError("복사한 글꼴이 달라요")
    except (OSError, ValueError) as exc:
        raise _FontGone(str(exc)) from exc
    return {"engineFont": entry}


def _put_mod_menu(args: argparse.Namespace, game_dir: Path, engine_plan: dict, shader_plan: dict, keep_mods: bool, screen_font: str) -> bool:
    mods = PATCH_ROOT / "mods"
    ready = ("ready", "already_patched")
    if not (mods / "ingame" / "patch_ingame_menu.py").is_file():
        return False
    if engine_plan.get("status") not in ready or shader_plan.get("status") not in ready:
        return False  # 엔진이나 글자 셰이더를 건너뛴 설치예요. 둘은 짝이라 화면도 안 얹어요
    menu = _ApplyTxn()
    try:
        if str(mods) not in sys.path:
            sys.path.append(str(mods))
        from ingame.patch_ingame_menu import install_ingame_runtime  # type: ignore

        cfg = None
        if keep_mods:
            saved = mods_link.menu_defaults(args.backup_dir / "mods")
            if saved:
                from ingame import settings  # type: ignore

                normalized = settings.normalize(saved)
                cfg = {key: normalized[key] for key in settings.default_cfg()}
        # 메뉴는 선택 사항이에요. 한패를 마친 직후의 엔진·글자·그림을 한 묶음으로 지켜요.
        menu.protect(engine_plan["engine_path"])
        menu.protect(shader_plan["shader_path"])
        screen = _put_screen_font(args, game_dir, screen_font, menu) if screen_font != "malgun" else None
        install_ingame_runtime(PATCH_ROOT, game_dir, mods, args.backup_dir / "mods",
                               default_cfg=cfg, before_replace=menu.protect, screen=screen)
    except BaseException as exc:
        failed = menu.rollback()
        if failed:
            raise RuntimeError(f"설정 화면을 되돌리지 못한 파일이 있어요. 설치를 다시 실행해 주세요. {failed}") from exc
        if not isinstance(exc, Exception) or isinstance(exc, _FontGone):
            raise
        print(f"[안내] 게임 안 [모드 설정] 화면은 넣지 못했어요. 한국어 패치는 그대로 잘 깔렸어요: {exc}", file=sys.stderr)
        return False
    menu.commit()
    print("  -> 게임 안 [모드 설정] 화면을 넣었어요" + ("(쓰던 모드 설정 유지)" if cfg else "(처음 값은 원작 그대로)"))
    return True


def _write_root_launchers(backup_dir: Path, txn: _ApplyTxn) -> None:
    """자동 업데이트로 `updates/vX.Y.Z` 에서 돌고 있으면, 바깥 폴더의 실행 파일이 새 판을 가리키게 해요.

    바깥 `play.bat` · `install.bat` 은 지금 이 설치를 부른 채 돌고 있을 수 있어요. 도는 bat 을 바꾸면 cmd 가 엉뚱한
    줄부터 이어 읽으니 그대로 두고, 둘이 부르는 `scripts/install.py` 를 새 판으로 넘기는 파일로 바꿔요.
    `restore.bat` 도 그 파일을 거쳐요. `updates` 를 지워도 되돌릴 수 있게 설치기만 `scripts/latest` 에 한 벌 더 둬요.
    """
    root = backup_dir.resolve().parent
    here = PATCH_ROOT.resolve()
    if not here.is_relative_to(root / "updates"):
        return
    rel = here.relative_to(root)

    def write(path: Path, raw: bytes) -> None:
        txn.protect(path)
        mods_link.write_atomic(path, raw)

    prefix = str(rel).replace("/", "\\") + "\\"
    files = mods_link.launchers(here / "mods", prefix + "mods\\")
    restore_bat = (here / "restore.bat").read_bytes()
    entry = root / "scripts" / "install.py"
    if not entry.is_file():
        text = restore_bat.decode("utf-8").replace("scripts\\install.py", prefix + "scripts\\install.py")
        restore_bat = text.replace("--restore", '--restore --backup-dir "%~dp0backup"').encode("utf-8")
    else:
        # 교체 중 전원이 꺼져도 새 설치기가 옛 공용 모듈을 읽지 않게 해요.
        sources = [*(here / "scripts").glob("*.py"), *(here / rel_fp for rel_fp in _KIT_EXTRA)]
        for src in sorted(sources, key=lambda p: (p.name == "install.py", p.name != "mods_link.py", p.name)):
            if src.is_file():
                dst = root / "scripts" / "latest" / src.relative_to(here)
                dst.parent.mkdir(parents=True, exist_ok=True)
                write(dst, src.read_bytes())
        old = entry.read_bytes()
        if not old.startswith(_RELAY_MARK.encode()):
            write(entry.with_name("install-base.py"), old)
        files["scripts/install.py"] = _RELAY.replace("@NEW@", f"{rel.as_posix()}/scripts/install.py").encode("utf-8")
    files["restore.bat"] = restore_bat
    for name, raw in files.items():
        write(root / name, raw)


def _holds_backup(folder: Path) -> bool:
    """직접 설치하며 만든 백업과 빌드 전환 때 옆에 둔 백업을 모두 지켜요."""
    return any(child.name.casefold() == "backup" or child.name.casefold().startswith("backup-")
               for child in folder.iterdir())


def _prune_old_updates(backup_dir: Path, current_ver: str) -> None:
    """자동 업데이트로 받아 둔 옛 판 폴더(`updates/vX.Y.Z`)를 지워 최근 한 벌만 남겨요. 실패해도 설치에는 영향이 없어요."""
    root = backup_dir.resolve().parent
    updates = root / "updates"
    here = PATCH_ROOT.resolve()
    if here != root and here.parent != updates:
        return
    if not updates.is_dir():
        return
    with contextlib.suppress(OSError, ValueError, RuntimeError):
        ensure_safe_subdir(root, updates, "updates")
        with mods_link.write_lock(updates):
            _prune_locked(root, updates, here, current_ver)


def _prune_locked(root: Path, updates: Path, here: Path, current_ver: str) -> None:
    removed = 0
    for child in list(updates.iterdir()):
        try:
            if not child.is_dir() or child.is_symlink():
                continue
            old_leftover = re.fullmatch(r"\.(old|tmp)-v.+-\d+-\d+", child.name) is not None
            if not old_leftover:
                if not re.fullmatch(r"v\d+\.\d+\.\d+", child.name) or not (child / ".verified.json").is_file():
                    continue  # 우리가 받아 푼 폴더가 아니에요
                if _compare_versions(child.name, current_ver) >= 0:
                    continue
            # 그 폴더에서 따로 설치한 적이 있으면 원본 백업이 들어 있어요
            ensure_safe_subdir(root, child, f"updates/{child.name}")
            if child.resolve() == here or _holds_backup(child):
                continue
            gone = child if old_leftover else updates / f".old-{child.name}-{os.getpid()}-{time.time_ns()}"
            if gone != child:
                os.replace(child, gone)
            shutil.rmtree(gone, ignore_errors=True)
            removed += not old_leftover
        except (OSError, ValueError):
            continue  # 이 폴더가 잠겨 있어도 다음 폴더는 따로 확인해요.
    if removed:
        print(f"  예전에 받아 둔 옛 판 폴더 {removed}개를 정리했어요 (updates).")


def _init_or_verify_backup(
    backup_root: Path,
    game_dir: Path,
    meta: dict,
    dry_run: bool = False,
) -> Path:
    manifest_path = backup_root / "manifest.json"
    orig_dir = backup_root / "original"
    asset_data = game_dir / "Asset" / "data"
    assert_distinct_paths(backup_root, game_dir, "backup/game")
    assert_distinct_paths(orig_dir, asset_data, "backup/original vs Asset/data")
    expected: dict[str, dict] = meta.get("expected_originals") or {}
    if not expected.get("filemap.bin"):
        raise ValueError("설치 파일에 원본 백업 기준이 빠져 있어요. 새 압축 파일로 다시 시도해 주세요.")

    if not manifest_path.is_file():
        if dry_run:
            print("[1/3] [DRY-RUN] 최초 백업 예정(스킵) — 원본 파일 SHA-256만 읽기 전용으로 검증합니다...")
            for fn, exp in expected.items():
                src = asset_data / fn
                if not src.is_file():
                    raise FileNotFoundError(f"원본 게임 파일이 없습니다: Asset/data/{fn}")
                src_sha = sha256_file(src)
                if src_sha != exp["sha256"]:
                    raise RuntimeError(_original_mismatch(fn, exp["sha256"], src_sha, meta))
            print(f"  -> 원본 검증 정상 ({len(expected)}개 파일, 백업 미생성)")
            return asset_data

        print("[1/3] 최초 실행 — 원본 파일 백업을 생성합니다...")
        # 전부 원본인지 먼저 다 본 뒤에 복사해요. 원본이 아닌 것은 --force-version 이어도 「원본」으로 저장하지 않아요
        shas: dict[str, str] = {}
        for fn, exp in expected.items():
            src = asset_data / fn
            if not src.is_file():
                raise FileNotFoundError(f"원본 게임 파일이 없습니다: Asset/data/{fn}")
            shas[fn] = sha256_file(src)
            if shas[fn] != exp["sha256"]:
                raise RuntimeError(_original_mismatch(fn, exp["sha256"], shas[fn], meta))
        files_meta = []
        for fn, src_sha in shas.items():
            src, dst = asset_data / fn, orig_dir / fn
            src_sz = src.stat().st_size
            assert_distinct_paths(src, dst, f"backup/{fn}")
            _atomic_copy2(src, dst)
            if sha256_file(dst) != src_sha:
                raise IOError(f"백업 복사 후 SHA-256 불일치: {fn}")
            files_meta.append(
                {
                    "name": fn,
                    "game_rel_path": f"Asset/data/{fn}",
                    "backup_rel_path": f"original/{fn}",
                    "size": src_sz,
                    "sha256": src_sha,
                }
            )
        manifest = {
            "schema_version": 1,
            "steam_appid": mods_link.STEAM_APPID,
            # 실제로 설치된 빌드를 적어요. 다르게 적으면 나중에 복구가 「게임이 업데이트됐다」며 막혀요
            "buildid": read_steam_buildid(game_dir, mods_link.STEAM_APPID) or meta.get("steam_buildid"),
            "backed_up_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": files_meta,
        }
        _atomic_write_json(manifest_path, manifest)
        print(f"  -> 백업 완료 ({len(files_meta)}개 파일)")
        return orig_dir
    else:
        print("[1/3] 기존 원본 백업 무결성을 확인합니다...")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = manifest.get("files") if isinstance(manifest, dict) else None
        if not entries or not isinstance(entries, list) or not all(
            isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"]
            and isinstance(e.get("sha256"), str) and type(e.get("size")) is int for e in entries
        ):
            raise ValueError("백업 목록이 비어 있거나 손상됐어요.")
        names = {e["name"] for e in entries}
        missing = set(expected) - names
        if (len(names) != len(entries) or not missing <= {"data02.bin", "data03.bin"}
                or len(mods_link.main_targets(backup_root)) != len(entries)):
            raise ValueError("백업 목록에 빠지거나 겹친 파일이 있어요. 원본을 확인해 주세요.")
        for entry in entries:
            fp = resolve_safe_rel(backup_root, entry.get("backup_rel_path"), "backup_rel_path")
            gdst = resolve_safe_rel(game_dir, entry.get("game_rel_path"), "game_rel_path")
            assert_distinct_paths(fp, gdst, str(entry.get("name") or "backup"))
            name = entry["name"]
            if name in expected and (entry["sha256"] != expected[name]["sha256"]
                                     or fp.resolve() != (orig_dir / name).resolve()
                                     or gdst.resolve() != (asset_data / name).resolve()):
                raise ValueError(f"백업 경로나 내용이 이 판의 원본과 달라요: {name}")
            if not fp.is_file() or fp.stat().st_size != entry["size"] or sha256_file(fp) != entry["sha256"]:
                raise RuntimeError(f"백업 파일이 손상되었습니다: {entry['name']}")
        # 옛 판이 쓰지 않았던 선택 팩은 원본과 같은 파일만 새 목록에 보태요.
        for name in sorted(missing):
            source = orig_dir / name if (orig_dir / name).exists() else asset_data / name
            if not source.is_file() or source.is_symlink() or sha256_file(source) != expected[name]["sha256"]:
                raise RuntimeError(f"새로 필요한 {name}의 원본을 확인하지 못했어요. Steam 무결성 검사를 해 주세요.")
        if missing and not dry_run:
            ensure_backup(backup_root, game_dir, sorted(missing))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        # 원본과 추가 팩이 모두 확인된 뒤에만 옛 목록을 보완해요. 빌드 번호는 추정하지 않아요.
        if not dry_run and (manifest.get("steam_appid") != mods_link.STEAM_APPID or not manifest.get("buildid")):
            current = read_steam_buildid(game_dir, mods_link.STEAM_APPID)
            if not manifest.get("buildid") and current and current == str(meta.get("steam_buildid") or "").strip():
                manifest["buildid"] = current
            manifest["steam_appid"] = mods_link.STEAM_APPID
            _atomic_write_json(manifest_path, manifest)
        print(f"  -> 백업 정상 ({len(entries) + (0 if dry_run else len(missing))}개 파일)")
        return orig_dir


def _prepare_engine_cg(
    pdata: Path,
    backup_dir: Path,
    game_dir: Path,
    force_version: bool,
    dry_run: bool,
) -> dict:
    patch_file = pdata / "engine-ui.json"
    if not patch_file.is_file():
        return {"status": "absent"}
    import patch_engine_cg as pec

    spec = pec.load_patch_spec(patch_file)
    engine_path = game_dir / pec.DEFAULT_ENGINE_REL
    backup_path = backup_dir / "original" / "engine.cg"
    assert_distinct_paths(backup_path, engine_path, "engine.cg")
    if not engine_path.is_file():
        msg = "엔진 스크립트 파일이 없습니다: Asset/script/engine.cg"
        if force_version:
            print(f"  [WARN] {msg} (--force-version으로 엔진 UI 패치 건너뜀)")
            return {"status": "skipped"}
        raise FileNotFoundError(msg)

    orig_data = engine_path.read_bytes()
    cur_sha = pec.sha256_bytes(orig_data)
    tag = "[DRY-RUN] " if dry_run else ""

    if len(orig_data) == spec.expected_size and cur_sha == spec.patched_sha256:
        if backup_path.is_file():
            pec.verify_backup(backup_path, spec)
        else:
            print("  [WARN] Asset/script/engine.cg는 이미 패치되어 있으나 backup/original/engine.cg가 없습니다.")
        print(f"  -> {tag}Asset/script/engine.cg: ALREADY PATCHED (건너뜀)")
        return {"status": "already_patched", "spec": spec, "engine_path": engine_path, "backup_path": backup_path}

    restore_first = False
    if len(orig_data) != spec.expected_size or cur_sha != spec.expected_sha256:
        if backup_path.is_file():
            bk_data = backup_path.read_bytes()
            if len(bk_data) == spec.expected_size and pec.sha256_bytes(bk_data) == spec.expected_sha256:
                orig_data = bk_data
                restore_first = True
        if not restore_first:
            msg = (
                "Asset/script/engine.cg 버전/SHA-256이 패치 기준과 다릅니다.\n"
                f"  예상: {spec.expected_sha256[:16]}... ({spec.expected_size:,} B) / "
                f"현재: {cur_sha[:16]}... ({len(orig_data):,} B)\n"
                "  이미 이전 엔진 패치가 적용됐거나 게임이 업데이트됐을 수 있습니다. "
                "--restore 또는 스팀 무결성 검사 후 다시 시도하거나, "
                "엔진 UI 패치를 건너뛰고 진행하려면 --force-version을 쓰세요."
            )
            if force_version:
                print(f"  [WARN] {msg}")
                return {"status": "skipped"}
            raise RuntimeError(msg)

    if backup_path.is_file() and not restore_first:
        pec.verify_backup(backup_path, spec)

    patched_data = pec.apply_deltas_in_memory(orig_data, spec)
    if restore_first:
        bk_note = "이전 패치 감지 — 원본 백업 복원 후 재적용 예정"
    else:
        bk_note = "기존 백업 정상" if backup_path.is_file() else ("최초 백업 예정(미생성)" if dry_run else "적용 시 백업 예정")
    print(f"  -> {tag}Asset/script/engine.cg 검증 정상 ({len(spec.patches)}곳 Δ=0, {bk_note})")
    return {
        "status": "ready",
        "spec": spec,
        "engine_path": engine_path,
        "backup_path": backup_path,
        "orig_data": orig_data,
        "patched_data": patched_data,
        "restore_first": restore_first,
    }


def _apply_engine_cg(plan: dict) -> None:
    if plan.get("status") != "ready":
        return
    import patch_engine_cg as pec

    spec = plan["spec"]
    engine_path: Path = plan["engine_path"]
    backup_path: Path = plan["backup_path"]
    if not backup_path.is_file():
        pec._atomic_write_bytes(backup_path, plan["orig_data"])
        pec.verify_backup(backup_path, spec)
        print("  -> 원본 백업 완료: backup/original/engine.cg")
    elif plan.get("restore_first"):
        pec.verify_backup(backup_path, spec)
        try:
            pec._atomic_write_bytes(engine_path, backup_path.read_bytes())
        except PermissionError as exc:
            raise PermissionError(
                "Asset/script/engine.cg에 쓸 수 없습니다(Touqi.exe가 실행 중일 수 있음). "
                "게임을 완전히 종료한 뒤 다시 실행하세요."
            ) from exc
        if pec.sha256_file(engine_path) != spec.expected_sha256:
            raise IOError("Asset/script/engine.cg 재적용 전 원본 복원 검증 실패")
        print("  -> 원본 백업에서 Asset/script/engine.cg 선복원 완료")
    try:
        pec._atomic_write_bytes(engine_path, plan["patched_data"])
    except PermissionError as exc:
        raise PermissionError(
            "Asset/script/engine.cg에 쓸 수 없습니다(Touqi.exe가 실행 중일 수 있음). "
            "게임을 완전히 종료한 뒤 다시 실행하세요."
        ) from exc
    if pec.sha256_file(engine_path) != spec.patched_sha256:
        raise IOError("Asset/script/engine.cg 적용 후 SHA-256 검증 실패")
    print(f"  -> 적용됨: Asset/script/engine.cg ({len(spec.patches)}곳 Δ=0 패치)")


def _restore_engine_cg(pdata: Path, backup_dir: Path, game_dir: Path, apply: bool, txn: _ApplyTxn) -> int:
    backup_path = backup_dir / "original" / "engine.cg"
    patch_file = pdata / "engine-ui.json"
    engine_path = game_dir / "Asset" / "script" / "engine.cg"
    assert_distinct_paths(backup_path, engine_path, "engine.cg")
    if not backup_path.is_file():
        if patch_file.is_file():
            import patch_engine_cg as _pec

            spec = _pec.load_patch_spec(patch_file)
            if engine_path.is_file() and sha256_file(engine_path) == spec.expected_sha256:
                print("  Asset/script/engine.cg: UNCHANGED (이미 원본)")
                return 0
            print("  [WARN] Asset/script/engine.cg 백업(backup/original/engine.cg)이 없어 복구할 수 없습니다.")
            return 2
        return 0
    pec = None
    if patch_file.is_file():
        import patch_engine_cg as _pec

        pec = _pec
        spec = pec.load_patch_spec(patch_file)
        pec.verify_backup(backup_path, spec)
        expected_sha = spec.expected_sha256
        engine_path = game_dir / pec.DEFAULT_ENGINE_REL
    else:
        expected_sha = sha256_file(backup_path)
        print("  [WARN] patch-data/engine-ui.json이 없어 백업 파일 자체 SHA-256 기준으로 복구합니다.")

    if engine_path.is_file() and sha256_file(engine_path) == expected_sha:
        print("  Asset/script/engine.cg: UNCHANGED")
        return 0

    print("  Asset/script/engine.cg: DIFF" if engine_path.is_file() else "  Asset/script/engine.cg: MISSING")
    if not apply:
        print("[DRY-RUN] Asset/script/engine.cg 복구 예정 (변경 없음)")
        return 0
    engine_path.parent.mkdir(parents=True, exist_ok=True)
    txn.swap_in(backup_path, engine_path)
    if sha256_file(engine_path) != expected_sha:
        raise IOError("Asset/script/engine.cg 복구 후 SHA-256 검증 실패")
    print("    -> RESTORED & VERIFIED")
    return 0


def _prepare_msyh_font(
    backup_dir: Path,
    game_dir: Path,
    force_version: bool,
    dry_run: bool,
    expected_sha: str = EXPECTED_MSYH_SHA256,
    mod_original: Path | None = None,
) -> dict:
    font_dir = game_dir / "Asset" / "font"
    msyh_path = font_dir / "msyh.ttc"
    malgun_path = font_dir / "malgun.ttf"
    existing_backup = find_msyh_backup(backup_dir)
    backup_path = existing_backup if existing_backup is not None else (backup_dir / "msyh.ttc")
    assert_distinct_paths(backup_path, msyh_path, "msyh.ttc")
    tag = "[DRY-RUN] " if dry_run else ""

    if not malgun_path.is_file() or malgun_path.stat().st_size == 0:
        msg = "로컬 폰트 파일이 없거나 비어 있습니다: Asset/font/malgun.ttf"
        if force_version:
            print(f"  [WARN] {msg} (--force-version으로 msyh.ttc 교체 건너뜀)")
            return {"status": "skipped"}
        raise FileNotFoundError(msg)

    have_backup = backup_path.is_file() and sha256_file(backup_path) == expected_sha
    if not msyh_path.is_file() and not have_backup and mod_original is None:
        msg = "대상 폰트 파일이 없습니다: Asset/font/msyh.ttc"
        if force_version:
            print(f"  [WARN] {msg} (--force-version으로 msyh.ttc 교체 건너뜀)")
            return {"status": "skipped"}
        raise FileNotFoundError(msg)

    malgun_sha = sha256_file(malgun_path)
    msyh_sha = sha256_file(msyh_path) if msyh_path.is_file() else ""

    if msyh_sha == malgun_sha:
        if not backup_path.is_file():
            print("  [WARN] Asset/font/msyh.ttc는 이미 malgun.ttf와 동일하지만 backup/msyh.ttc 백업이 없습니다.")
        elif not have_backup:
            print("  [WARN] 기존 backup/msyh.ttc 해시가 기준 원본과 다릅니다(덮어쓰지 않고 유지).")
        print(f"  -> {tag}Asset/font/msyh.ttc: ALREADY SWAPPED (malgun.ttf와 동일, 건너뜀)")
        return {"status": "already_swapped", "msyh_path": msyh_path, "backup_path": backup_path}

    # 모드가 남긴 글꼴은 적용 단계에서 검증한 원본으로 돌아와요. 출처 모를 다른 글꼴은 덮지 않아요.
    if mod_original is not None:
        msyh_sha = sha256_file(mod_original)
    if msyh_sha != expected_sha and not (have_backup and not msyh_path.exists()):
        msg = (
            "Asset/font/msyh.ttc SHA-256이 기준 원본과 다릅니다.\n"
            f"  예상: {expected_sha[:16]}... / 현재: {msyh_sha[:16]}...\n"
            "  이미 다른 폰트로 바뀌었거나 게임이 업데이트됐을 수 있습니다. "
            "--restore 또는 스팀 무결성 검사 후 다시 시도하거나, "
            "폰트 교체를 건너뛰고 진행하려면 --force-version을 쓰세요."
        )
        if force_version:
            print(f"  [WARN] {msg}")
            return {"status": "skipped"}
        raise RuntimeError(msg)

    if backup_path.is_file() and not have_backup:
        raise RuntimeError(f"기존 원본 백업이 기준 해시와 다릅니다: {backup_path}")

    bk_note = "기존 백업 정상" if backup_path.is_file() else ("최초 백업 예정(미생성)" if dry_run else "적용 시 백업 예정")
    print(f"  -> {tag}Asset/font/msyh.ttc 검증 정상 (로컬 malgun.ttf 복제 예정, {bk_note})")
    return {
        "status": "ready",
        "msyh_path": msyh_path,
        "malgun_path": malgun_path,
        "backup_path": backup_path,
        "msyh_sha": msyh_sha,
        "malgun_sha": malgun_sha,
    }


def _apply_msyh_font(plan: dict) -> None:
    if plan.get("status") != "ready":
        return
    msyh_path: Path = plan["msyh_path"]
    malgun_path: Path = plan["malgun_path"]
    backup_path: Path = plan["backup_path"]
    if not backup_path.is_file():
        _atomic_copy2(msyh_path, backup_path)
        if sha256_file(backup_path) != plan["msyh_sha"]:
            raise IOError("msyh.ttc 백업 복사 후 SHA-256 검증 실패")
        print(f"  -> 원본 백업 완료: {backup_path}")
    try:
        _atomic_copy2(malgun_path, msyh_path)
    except PermissionError as exc:
        raise PermissionError(
            "Asset/font/msyh.ttc에 쓸 수 없습니다(Touqi.exe가 실행 중일 수 있음). "
            "게임을 완전히 종료한 뒤 다시 실행하세요."
        ) from exc
    if sha256_file(msyh_path) != plan["malgun_sha"]:
        raise IOError("Asset/font/msyh.ttc 교체 후 SHA-256 검증 실패")
    print("  -> 적용됨: Asset/font/msyh.ttc (로컬 malgun.ttf 복제)")


def _restore_msyh_font(
    pdata: Path,
    backup_dir: Path,
    game_dir: Path,
    apply: bool,
    txn: _ApplyTxn,
    expected_sha: str | None = None,
) -> int:
    backup_path = find_msyh_backup(backup_dir)
    if expected_sha is None:
        meta_path = pdata / "meta.json"
        if meta_path.is_file():
            meta_obj = json.loads(meta_path.read_text(encoding="utf-8"))
            expected_sha = str(meta_obj.get("expected_msyh_sha256") or EXPECTED_MSYH_SHA256)
        else:
            expected_sha = EXPECTED_MSYH_SHA256
    msyh_path = game_dir / "Asset" / "font" / "msyh.ttc"
    if backup_path is None:
        if (pdata / "engine-ui.json").is_file() and (not msyh_path.is_file() or sha256_file(msyh_path) != expected_sha):
            print("  [WARN] Asset/font/msyh.ttc 백업이 없어 복구할 수 없습니다.")
            return 2
        return 0
    assert_distinct_paths(backup_path, msyh_path, "msyh.ttc")
    bk_sha = sha256_file(backup_path)
    if bk_sha != expected_sha:
        raise RuntimeError(
            f"{backup_path.relative_to(backup_dir).as_posix()} SHA-256이 기준 원본과 다릅니다: {bk_sha[:16]}... != {expected_sha[:16]}..."
        )
    if msyh_path.is_file() and sha256_file(msyh_path) == bk_sha:
        print("  Asset/font/msyh.ttc: UNCHANGED")
        return 0
    print("  Asset/font/msyh.ttc: DIFF" if msyh_path.is_file() else "  Asset/font/msyh.ttc: MISSING")
    if not apply:
        print("[DRY-RUN] Asset/font/msyh.ttc 복구 예정 (변경 없음)")
        return 0
    msyh_path.parent.mkdir(parents=True, exist_ok=True)
    txn.swap_in(backup_path, msyh_path)
    if sha256_file(msyh_path) != bk_sha:
        raise IOError("Asset/font/msyh.ttc 복구 후 SHA-256 검증 실패")
    print("    -> RESTORED & VERIFIED")
    return 0


def _prepare_bitmap_shader(
    backup_dir: Path,
    game_dir: Path,
    force_version: bool,
    dry_run: bool,
) -> dict:
    if not (SCRIPT_DIR / "patch_bitmap_shader.py").is_file():
        return {"status": "absent"}
    import patch_bitmap_shader as pbs

    shader_path = game_dir / pbs.DEFAULT_SHADER_REL
    existing_backup = find_bitmap_shader_backup(backup_dir)
    backup_path = existing_backup if existing_backup is not None else (backup_dir / "original" / "bitmap.cmgl")
    assert_distinct_paths(backup_path, shader_path, "bitmap.cmgl")
    tag = "[DRY-RUN] " if dry_run else ""

    if not shader_path.is_file():
        msg = "비트맵 글자 셰이더 파일이 없습니다: Asset/shader/bitmap.cmgl"
        if force_version:
            print(f"  [WARN] {msg} (--force-version으로 글자 외곽선 셰이더 패치 건너뜀)")
            return {"status": "skipped"}
        raise FileNotFoundError(msg)

    cur_data = shader_path.read_bytes()
    cur_sha = pbs.sha256_bytes(cur_data)

    if len(cur_data) == pbs.PATCHED_SIZE and cur_sha == pbs.PATCHED_SHA256:
        seed_from: Path | None = None
        if backup_path.is_file():
            pbs.verify_backup(backup_path)
        else:
            fallback = pbs.find_verified_original_backup(backup_dir, game_dir)
            if fallback is not None:
                seed_from = fallback
            else:
                print("  [WARN] Asset/shader/bitmap.cmgl은 이미 패치되어 있으나 backup/original/bitmap.cmgl이 없습니다.")
        print(f"  -> {tag}Asset/shader/bitmap.cmgl: ALREADY PATCHED (건너뜀)")
        return {
            "status": "already_patched",
            "shader_path": shader_path,
            "backup_path": backup_path,
            "seed_from": seed_from,
        }

    orig_data = cur_data
    restore_first = False
    if len(cur_data) != pbs.ORIGINAL_SIZE or cur_sha != pbs.ORIGINAL_SHA256:
        fallback = pbs.find_verified_original_backup(backup_dir, game_dir)
        if fallback is not None:
            orig_data = fallback.read_bytes()
            restore_first = True
        else:
            msg = (
                "Asset/shader/bitmap.cmgl 버전/SHA-256이 패치 기준과 다릅니다.\n"
                f"  예상: {pbs.ORIGINAL_SHA256[:16]}... ({pbs.ORIGINAL_SIZE:,} B) / "
                f"현재: {cur_sha[:16]}... ({len(cur_data):,} B)\n"
                "  이미 다른 셰이더 수정이 적용됐거나 게임이 업데이트됐을 수 있습니다. "
                "--restore 또는 스팀 무결성 검사 후 다시 시도하거나, "
                "글자 외곽선 패치를 건너뛰고 진행하려면 --no-shader 또는 --force-version을 쓰세요."
            )
            if force_version:
                print(f"  [WARN] {msg}")
                return {"status": "skipped"}
            raise RuntimeError(msg)

    if backup_path.is_file() and not restore_first:
        pbs.verify_backup(backup_path)

    patched_data = pbs.apply_outline_in_memory(orig_data)
    if restore_first:
        if cur_sha == pbs.LEGACY_OUTLINE_SHA256:
            bk_note = "기존 외곽선 셰이더 감지 — 검증된 원본 백업 기준 최신 외곽선으로 업그레이드 예정"
        else:
            bk_note = "이전 셰이더 패치 감지 — 원본 백업 복원 후 재적용 예정"
    else:
        bk_note = "기존 백업 정상" if backup_path.is_file() else ("최초 백업 예정(미생성)" if dry_run else "적용 시 백업 예정")
    print(f"  -> {tag}Asset/shader/bitmap.cmgl 검증 정상 ($26 고휘도 8방향 외곽선, {bk_note})")
    return {
        "status": "ready",
        "shader_path": shader_path,
        "backup_path": backup_path,
        "orig_data": orig_data,
        "patched_data": patched_data,
        "restore_first": restore_first,
    }


def _apply_bitmap_shader(plan: dict) -> bool:
    status = plan.get("status")
    if status == "already_patched":
        seed_from = plan.get("seed_from")
        backup_path: Path = plan["backup_path"]
        if isinstance(seed_from, Path) and seed_from.is_file() and not backup_path.is_file():
            import patch_bitmap_shader as pbs

            pbs._atomic_write_bytes(backup_path, seed_from.read_bytes())
            pbs.verify_backup(backup_path)
            print("  -> 기존 백업에서 원본 확보 완료: backup/original/bitmap.cmgl")
        return False
    if status != "ready":
        return False
    import patch_bitmap_shader as pbs

    shader_path: Path = plan["shader_path"]
    backup_path = plan["backup_path"]
    if not backup_path.is_file():
        pbs._atomic_write_bytes(backup_path, plan["orig_data"])
        pbs.verify_backup(backup_path)
        print("  -> 원본 백업 완료: backup/original/bitmap.cmgl")
    elif plan.get("restore_first"):
        pbs.verify_backup(backup_path)
    try:
        pbs._atomic_write_bytes(shader_path, plan["patched_data"])
    except PermissionError as exc:
        raise PermissionError(
            "Asset/shader/bitmap.cmgl에 쓸 수 없습니다(Touqi.exe가 실행 중일 수 있음). "
            "게임을 완전히 종료한 뒤 다시 실행하세요."
        ) from exc
    if pbs.sha256_file(shader_path) != pbs.PATCHED_SHA256:
        raise IOError("Asset/shader/bitmap.cmgl 적용 후 SHA-256 검증 실패")
    print("  -> 적용됨: Asset/shader/bitmap.cmgl ($26 고휘도 8방향 1px 외곽선)")
    return True


def _restore_bitmap_shader(
    pdata: Path,
    backup_dir: Path,
    game_dir: Path,
    apply: bool,
    txn: _ApplyTxn,
) -> int:
    expected_sha = ""
    meta_path = pdata / "meta.json"
    if meta_path.is_file():
        meta_obj = json.loads(meta_path.read_text(encoding="utf-8"))
        expected_sha = str(meta_obj.get("expected_bitmap_shader_sha256") or "")
    has_tool = (SCRIPT_DIR / "patch_bitmap_shader.py").is_file()
    pbs = None
    if has_tool:
        import patch_bitmap_shader as _pbs

        pbs = _pbs
        if not expected_sha:
            expected_sha = pbs.ORIGINAL_SHA256

    shader_path = game_dir / "Asset" / "shader" / "bitmap.cmgl"
    backup_path = find_bitmap_shader_backup(backup_dir)
    if backup_path is None and pbs is not None:
        backup_path = pbs.find_verified_original_backup(backup_dir, game_dir)
    if backup_path is None:
        if expected_sha and shader_path.is_file() and sha256_file(shader_path) == expected_sha:
            print("  Asset/shader/bitmap.cmgl: UNCHANGED (이미 원본)")
            return 0
        if has_tool or expected_sha:
            print("  [WARN] Asset/shader/bitmap.cmgl 백업(backup/original/bitmap.cmgl)이 없어 복구할 수 없습니다.")
            return 2
        return 0

    assert_distinct_paths(backup_path, shader_path, "bitmap.cmgl")
    bk_sha = sha256_file(backup_path)
    if expected_sha and bk_sha != expected_sha:
        raise RuntimeError(
            f"bitmap.cmgl 백업 SHA-256이 기준 원본과 다릅니다: {bk_sha[:16]}... != {expected_sha[:16]}..."
        )
    if shader_path.is_file() and sha256_file(shader_path) == bk_sha:
        print("  Asset/shader/bitmap.cmgl: UNCHANGED")
        return 0

    print("  Asset/shader/bitmap.cmgl: DIFF" if shader_path.is_file() else "  Asset/shader/bitmap.cmgl: MISSING")
    if not apply:
        print("[DRY-RUN] Asset/shader/bitmap.cmgl 복구 예정 (변경 없음)")
        return 0
    shader_path.parent.mkdir(parents=True, exist_ok=True)
    txn.swap_in(backup_path, shader_path)
    if sha256_file(shader_path) != bk_sha:
        raise IOError("Asset/shader/bitmap.cmgl 복구 후 SHA-256 검증 실패")
    print("    -> RESTORED & VERIFIED")
    return 0


def _clean_leftovers(game_dir: Path) -> None:
    """전원이 꺼지는 등으로 남은 임시 파일을 치워요. 제자리 파일이 없으면 되살려요."""
    for prev, target in _swap_pairs(game_dir):
        if target.is_file() and prev.name.endswith(_ApplyTxn.SUFFIX):
            mods_link.unlink_owned(prev)
        elif not target.exists():
            mods_link.replace_owned(prev, target)
    # 옛 모드의 .prev 사본은 설치가 성공한 뒤에만 clear_interrupted에서 거둬요.
    for folder in mods_link.swap_dirs(game_dir):
        for tmp in folder.glob(".*.tmp.*"):
            match = re.fullmatch(r"\.(.+)\.tmp\.\d+\.\d+", tmp.name)
            if match and mods_link.is_game_target((folder / match[1]).relative_to(game_dir)) and not mods_link._is_link(tmp):
                mods_link.unlink_owned(tmp)


def _stale_packs(backup_root: Path, asset_data: Path, written: list[str]) -> dict[str, Path]:
    """이번 빌드가 만들지 않지만 게임 폴더에는 예전 패치본이 남은 팩 → 원본 백업.

    filemap.bin 은 원본 팩 기준으로 새로 쓰이므로, 묵은 팩을 두면 위치가 어긋나 게임이 깨져요.
    (예: 이미지까지 설치한 뒤 --no-images 로 다시 설치)
    """
    manifest = json.loads((backup_root / "manifest.json").read_text(encoding="utf-8"))
    stale: dict[str, Path] = {}
    for e in manifest["files"]:
        name = str(e["name"])
        if name in written or str(e.get("game_rel_path") or "").replace("\\", "/") != f"Asset/data/{name}":
            continue
        cur = asset_data / name
        if not cur.is_file() or cur.stat().st_size != e["size"] or sha256_file(cur) != e["sha256"]:
            stale[name] = resolve_safe_rel(backup_root, e.get("backup_rel_path"), "backup_rel_path")
    return stale


def _check_free_space(targets: list[tuple[str, Path, int]]) -> None:
    """같은 드라이브끼리 더해, 모자라면 손대기 전에 알려요."""
    need: dict[str, list] = {}
    for label, path, size in targets:
        base = path
        while not base.exists() and base != base.parent:
            base = base.parent
        row = need.setdefault(os.path.splitdrive(str(base.resolve()))[0] or "/", [base, 0, []])
        row[1] += size
        row[2].append(label)
    for drive, (base, size, labels) in need.items():
        free = shutil.disk_usage(base).free
        want = size + 64 * 1024 * 1024
        if free < want:
            raise RuntimeError(
                f"{drive} 드라이브 공간이 모자라요({' · '.join(labels)}). "
                f"필요 {want / 1048576:,.0f}MB / 남음 {free / 1048576:,.0f}MB — 공간을 비운 뒤 다시 실행해 주세요."
            )


def _ask_game_dir(allow_missing_filemap: bool) -> Path | None:
    """자동으로 못 찾았을 때 폴더 주소를 붙여 넣게 해요. 자동 실행이면 묻지 않아요."""
    if not sys.stdin or not sys.stdin.isatty():
        return None
    print("[안내] 게임 폴더를 자동으로 찾지 못했어요.")
    print("  Steam 라이브러리 > 頭七 우클릭 > 관리 > 로컬 파일 보기 로 폴더를 연 뒤,")
    print("  탐색기 주소창의 경로를 복사해 여기에 붙여 넣어 주세요. (그냥 Enter = 그만두기)")
    for _ in range(3):
        try:
            raw = input("게임 폴더 경로: ").strip().strip('"').strip()
        except EOFError:
            return None
        if not raw:
            return None
        cand = Path(raw)
        # Asset · Asset/data 안쪽을 붙여 넣어도 알아서 올라가요
        for p in (cand, cand.parent, cand.parent.parent):
            if _has_game_data(p) or (allow_missing_filemap and (p / "Asset" / "data").is_dir()):
                return p
        print("  이 폴더에는 Asset/data/filemap.bin 이 없어요. Touqi.exe 가 있는 폴더인지 확인해 주세요.")
    return None


def _home() -> Path:
    """사용자가 처음 푼 바깥 폴더. 자동 업데이트가 받아 둔 `updates/vX.Y.Z` 안에서 돌면 그 바깥이에요."""
    root = PATCH_ROOT.parent.parent if _is_kit() else PATCH_ROOT
    while root.parent.name == "updates":
        outer = root.parent.parent
        if not (outer / "scripts" / "install.py").is_file() and not (outer / "backup" / "manifest.json").is_file():
            break
        root = outer
    return root


def _default_backup_dir() -> Path:
    return _home() / "backup"


def main() -> int:
    # bat 없이 바로 돌리면 화면 글자표(cp949)에 없는 글자에서 멈출 수 있어요. 그 글자만 풀어 써요
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="《두칠(頭七)》 한국어 패치 설치/원복")
    parser.add_argument("--game-dir", type=Path, default=None, help="스팀 게임 설치 폴더")
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=_default_backup_dir(),
        help="원본 백업 저장 폴더 (기본: 패치 폴더 내 backup/, updates 안에서 실행하면 바깥 폴더의 backup/)",
    )
    parser.add_argument("--restore", action="store_true", help="원본 백업으로 복구")
    parser.add_argument("--dry-run", action="store_true", help="게임 폴더·백업을 수정하지 않고 검사만 수행")
    parser.add_argument("--no-text", action="store_true", help="텍스트 제외 (폰트/이미지만)")
    parser.add_argument("--no-fonts", action="store_true", help="폰트 교체 제외")
    parser.add_argument("--no-images", action="store_true", help="이미지 교체 제외")
    parser.add_argument("--no-shader", action="store_true", help="글자 외곽선 셰이더(bitmap.cmgl) 패치 제외")
    parser.add_argument(
        "--mod-menu",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="게임 안 [모드 설정] 화면 넣기(기본: 넣음 · 처음 값은 원작 그대로). --no-mod-menu 로 빼면 다음 판에서도 안 넣어요",
    )
    parser.add_argument("--force-version", action="store_true", help="엔진·글꼴·셰이더가 다르면 그 부분만 빼고 설치(원본 백업이 없거나 다른 게임 빌드의 백업이면 이 옵션으로도 멈춰요)")
    parser.add_argument("--no-update", action="store_true", help="자동 업데이트 확인 건너뜀")
    parser.add_argument("--update-only", action="store_true", help="이미 최신 버전이면 재패치 없이 즉시 종료")
    parser.add_argument("--yes", action="store_true", help="업데이트 확인 프롬프트 자동 승인")
    parser.add_argument(
        "--name-mode",
        choices=("pinyin", "hanja"),
        default=None,
        help="인물 이름 표기 선택 (hanja: 한국 한자 독음(기본), pinyin: 중국어 발음)",
    )
    args = parser.parse_args()

    game_dir = args.game_dir or _discover_steam_game_dir(allow_missing_filemap=bool(args.restore))
    if game_dir is None:
        game_dir = _ask_game_dir(allow_missing_filemap=bool(args.restore))
    if args.restore:
        if game_dir is None or not game_dir.is_dir():
            print(_NO_GAME_DIR)
            return 1
    elif game_dir is None or not _has_game_data(game_dir):
        print(_NO_GAME_DIR)
        return 1
    print(f"[GAME] {game_dir}")

    try:
        if not args.dry_run:
            _stop_if_running(args.force_version)
        return _execute_main(args, game_dir)
    except KeyboardInterrupt:
        print("\n[안내] 사용자가 취소하여 작업을 중단했습니다.", file=sys.stderr)
        return 130
    except PermissionError as exc:
        print(f"[ERROR] 파일 접근이 거부되었습니다(Touqi.exe 실행 중 여부·권한 확인): {exc}", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # 배포본 손상 등: 창이 그냥 닫히지 않게 원인을 남겨요
        traceback.print_exc()
        print(
            f"[ERROR] 예상하지 못한 오류예요({type(exc).__name__}). 위 내용을 그대로 복사해 제보해 주세요.\n"
            "  ZIP을 새 폴더에 다시 풀어 실행하면 풀릴 수도 있어요. 게임 원본은 restore.bat으로 되돌릴 수 있어요.",
            file=sys.stderr,
        )
        return 1


def _stop_if_running(force_version: bool) -> None:
    try:
        running = is_touqi_running()
    except RuntimeError as exc:
        if not force_version:
            raise RuntimeError(f"{exc} --force-version으로 무시하고 진행할 수 있습니다.") from exc
        print(f"[WARN] {exc} (--force-version으로 계속 진행)", file=sys.stderr)
        return
    if running:
        raise RuntimeError("Touqi.exe가 현재 실행 중입니다. 게임을 완전히 종료한 뒤 다시 실행해 주세요.")


def _write_lock(args: argparse.Namespace, game_dir: Path) -> contextlib.AbstractContextManager:
    """설치 · 복구 · 모드 매니저가 같이 쓰는 잠금. 검사만 할 때는 안 잡아요."""
    return contextlib.nullcontext() if args.dry_run else mods_link.write_lock(game_dir, args.backup_dir / "mods")


def _execute_main(args: argparse.Namespace, game_dir: Path) -> int:
    pdata = PATCH_ROOT / "patch-data"
    if args.restore:
        return _execute_restore(args, game_dir, pdata)

    if args.update_only and not args.dry_run and _keep_original(args.backup_dir, game_dir):
        return 0
    meta = json.loads((pdata / "meta.json").read_text(encoding="utf-8"))
    if meta.get("github_repo") and not args.dry_run and not args.no_update:
        upd_rc = _check_and_run_update(meta=meta, backup_dir=args.backup_dir, game_dir=game_dir, args=args)
        if upd_rc is not None:
            return upd_rc
    elif not args.dry_run:
        inst_rec, inst_bid = _read_installed_info(args.backup_dir)
        cur_patch_ver = _normalize_ver(str(meta.get("patch_version") or ""))
        mode_changed = _choices_changed(args, args.backup_dir, meta)
        reverted = _needs_reinstall(game_dir, args.backup_dir, inst_rec)
        if (
            args.update_only
            and inst_rec is not None
            and cur_patch_ver
            and _compare_versions(inst_rec, cur_patch_ver) >= 0
            and not _is_buildid_changed(game_dir, meta, inst_bid, args.backup_dir)
            and not mode_changed
            and not reverted
        ):
            print(f"[UPDATE] 이미 최신 버전(v{inst_rec})이 설치되어 있어 재패치를 건너뜁니다.")
            return 0
        if args.no_update and cur_patch_ver and (mode_changed or args.update_only or (inst_rec is not None and _compare_versions(inst_rec, cur_patch_ver) > 0)):
            cached = _find_newer_cached_installer(_home(), cur_patch_ver, inst_rec)
            if cached is not None:
                cver, cscript = cached
                print(
                    f"[UPDATE] --no-update 실행이지만 이미 받아 둔 최신 캐시(v{cver})가 있어 "
                    f"구버전(v{cur_patch_ver}) 다운그레이드를 방지하고 v{cver} 설치 스크립트를 사용합니다."
                )
                return _run_forwarded_installer(cscript, args.backup_dir, game_dir, args)
        _guard_no_downgrade(inst_rec, cur_patch_ver, args.force_version)
    if _is_kit():
        raise RuntimeError(
            "설치 파일이 든 updates 폴더가 없어져서 다시 받아야 하는데, 지금은 받지 못했어요. 게임 파일은 그대로예요.\n"
            "  인터넷 연결을 확인하고 install.bat 을 다시 눌러 주세요. 원본으로 되돌리기(restore.bat)는 지금도 돼요."
        )
    with _write_lock(args, game_dir):
        return _execute_install(args, game_dir, pdata, meta)


def _execute_restore(args: argparse.Namespace, game_dir: Path, pdata: Path) -> int:
    assert_distinct_paths(args.backup_dir, game_dir, "backup/game")
    if not (args.backup_dir / "manifest.json").is_file():
        # 새로 푼 폴더에서 바로 누른 경우: 옆에 있는 예전 패치 폴더의 백업으로 되돌려요
        meta = json.loads((pdata / "meta.json").read_text(encoding="utf-8")) if (pdata / "meta.json").is_file() else {}
        old = _find_previous_backup(args.backup_dir, meta)
        if old is None:
            raise RuntimeError(
                f"되돌릴 원본 백업을 찾지 못해서 아무것도 바꾸지 않았어요: {args.backup_dir}\n"
                "  - 예전에 설치한 패치 폴더가 있으면 그 안의 restore.bat 을 눌러 주세요.\n"
                "  - 없으면 Steam 라이브러리 → 게임 우클릭 → 속성 → 설치된 파일 → 「게임 파일 무결성 검사」를 하면 원본으로 돌아가요."
            )
        print(f"[안내] 이 폴더에는 백업이 없어서 예전 패치 폴더의 백업으로 되돌려요: {old}")
        args.backup_dir = old
    with _write_lock(args, game_dir):
        return _restore_locked(args, game_dir, pdata)


def _restore_locked(args: argparse.Namespace, game_dir: Path, pdata: Path) -> int:
    apply = not args.dry_run
    mod_state = args.backup_dir / "mods"
    if apply:
        _revive_missing(game_dir, args.backup_dir, restoring=True)
        mods_link.adopt_old_state(mod_state, game_dir)
        meta_fp = pdata / "meta.json"
        _carry_known_originals(args.backup_dir, game_dir, json.loads(meta_fp.read_text(encoding="utf-8")) if meta_fp.is_file() else {}, pdata)
    mod_files = _mod_leftovers(args.backup_dir, game_dir)
    if apply:  # 지난번에 끊긴 채 남은 옆자리 파일이 이번 묶음의 「이전 파일」과 섞이지 않게 해요
        _clean_leftovers(game_dir)
    was_broken: list[bool] = []
    txn = _ApplyTxn()
    try:
        rc = restore_backup(
            args.backup_dir,
            game_dir,
            apply=apply,
            force_version=args.force_version,
            extra=mod_files,
            before_write=lambda: was_broken.append(mods_link.begin(args.backup_dir, "restore")),
            txn=txn,
        )
        if rc != 0:
            return rc
        partial_missing: list[str] = mods_link.stuck_shaders(mod_state, game_dir)
        restored = mods_link.main_targets(args.backup_dir)
        restored.update(rel.replace("\\", "/").casefold() for rel in mod_files)
        for rel, fn in (
            ("Asset/script/engine.cg", _restore_engine_cg),
            ("Asset/font/msyh.ttc", _restore_msyh_font),
            ("Asset/shader/bitmap.cmgl", _restore_bitmap_shader),
        ):
            if rel.casefold() not in restored and fn(pdata, args.backup_dir, game_dir, apply=apply, txn=txn) == 2:
                partial_missing.append(rel)
    except BaseException as exc:
        if not txn.active and not was_broken:
            raise
        print("[WARN] 되돌리다 막혀서 누르기 전 상태로 돌려놓습니다...", file=sys.stderr)
        failed = txn.rollback()
        if not failed and was_broken == [False]:
            mods_link.finish(args.backup_dir)
        if isinstance(exc, OSError):
            print(blocked_message(exc, failed), file=sys.stderr)
            return 1
        raise
    txn.commit()
    if apply:
        # 게임 파일을 다 되돌린 뒤에 모드 그림을 지워요. 먼저 지우면 도중에 끊겼을 때 엔진만 모드를 찾아요
        _clean_leftovers(game_dir)
        mods_link.clear_interrupted(game_dir)
        try:
            removed = mods_link.remove_assets(game_dir, settings=True)
        except OSError as exc:  # 게임 파일은 이미 원작이에요. 남은 그림은 게임이 안 읽어요
            removed = 0
            print(f"[WARN] 모드 그림을 다 지우지 못했어요. 게임에는 영향이 없고, 다시 되돌리면 마저 지워요: {exc}", file=sys.stderr)
        if removed:
            print(f"  게임 폴더에 풀어 둔 모드 그림 · 소리 · 설정을 지웠어요 ({removed:,}개)")
        mods_link.mark_state(mod_state, "original")
        mods_link.mark_restored(args.backup_dir, partial_missing)
        mods_link.finish(args.backup_dir)
    if partial_missing:
        print(
            f"[WARN] 부분 복구 완료 — 백업 누락으로 복구되지 않은 파일: {partial_missing}. "
            "Steam 게임 파일 무결성 검사를 실행해 주세요.",
            file=sys.stderr,
        )
        return 2
    return 0


def _execute_install(args: argparse.Namespace, game_dir: Path, pdata: Path, meta: dict) -> int:
    print(
        f"[PATCH] v{meta['patch_version']} | "
        f"진행률 {meta['progress']['items_pct']:.2f}% ({meta['progress']['done_items']:,}/{meta['progress']['total_items']:,}줄)"
    )

    _check_steam_buildid_guard(game_dir, meta, args.force_version, mods_link.read_news(args.backup_dir))
    if not args.dry_run:
        _revive_missing(game_dir, args.backup_dir, meta=meta)
        initial = _install_stamp(game_dir)
        _adopt_previous_backup(args.backup_dir, game_dir, meta)
        # 이어받은 뒤에 봐요. 옆 폴더에 더 높은 판이 깔린 기록이 있을 수 있어요
        installed, _ = _read_installed_info(args.backup_dir)
        version = _normalize_ver(str(meta.get("patch_version") or ""))
        _guard_no_downgrade(installed, version, args.force_version)
        # 새 ZIP을 옆에 풀어 설치해도 예전 폴더의 기록은 그대로 남아요.
        original = (meta.get("expected_originals") or {}).get("filemap.bin", {}).get("sha256")
        if version and original and sha256_file(game_dir / "Asset/data/filemap.bin") != original:
            newer = _find_previous_backup(args.backup_dir, meta, newer_than=version)
            if newer:
                _guard_no_downgrade(_read_installed_version(newer), version, args.force_version)
    changed_build = _set_aside_old_build(args.backup_dir, game_dir, meta, args.dry_run)
    preview_new = args.dry_run and changed_build
    if not args.dry_run:
        _carry_known_originals(args.backup_dir, game_dir, meta, pdata)
    # 검사만 할 때는 이미 확인한 새 원본을 써요. 실제 이동하지 않은 옛 백업은 읽지 않아요.
    src_orig_dir = game_dir / "Asset/data" if preview_new else _init_or_verify_backup(
        args.backup_dir,
        game_dir,
        meta,
        dry_run=args.dry_run,
    )

    # 모드가 바꿔 둔 파일은 원본에서 다시 시작해요. 원본 팩을 읽을 때도 게임 폴더 대신 모드의 백업을 봐요
    mod_state = args.backup_dir / "mods"
    was_modded = False
    mod_files: dict[str, Path] = {}
    if not preview_new and (args.backup_dir / "manifest.json").is_file():
        if not args.dry_run:
            mods_link.adopt_old_state(mod_state, game_dir)
        was_modded = mods_link.is_modded(mod_state)
        mod_files = _mod_leftovers(args.backup_dir, game_dir)

    delta_path = pdata / "translations-hanja-delta.json"
    glossary_hanja_path = pdata / "glossary-hanja.json"
    has_hanja_delta = delta_path.is_file() and glossary_hanja_path.is_file()
    saved_mode = _read_installed_name_mode(args.backup_dir)
    if args.name_mode in ("pinyin", "hanja"):
        name_mode = str(args.name_mode)
    elif not has_hanja_delta:
        name_mode = "pinyin"
    elif args.yes or args.update_only:
        name_mode = saved_mode if saved_mode in ("pinyin", "hanja") else "hanja"
    else:
        name_mode = _prompt_name_mode(saved_mode)
    if name_mode == "hanja" and not has_hanja_delta:
        print("[WARN] 이 배포본에 한자 독음 델타 파일이 없어 기본(중국어 발음) 모드로 진행합니다.")
        name_mode = "pinyin"

    tr_obj = json.loads((pdata / "translations.json").read_text(encoding="utf-8"))
    items_map: dict[str, str] = tr_obj.get("items") or {}
    if name_mode == "hanja":
        delta_obj = json.loads(delta_path.read_text(encoding="utf-8"))
        delta_items: dict[str, str] = delta_obj.get("items") or {}
        items_map.update(delta_items)
        speaker_map = load_speaker_glossary(glossary_hanja_path)
        print(f"[MODE] 인물 이름 표기: 한국 한자 독음 (기본, 델타 {len(delta_items):,}줄 적용)")
    else:
        speaker_map = load_speaker_glossary(pdata / "glossary.json")
        print("[MODE] 인물 이름 표기: 중국어 발음")
    dlg_map = {k: v for k, v in items_map.items() if k.startswith("d_")}
    ch_map = {k: v for k, v in items_map.items() if k.startswith("c_")}
    dyn_map = {k: v for k, v in items_map.items() if k.startswith("v_")}

    font_dir = pdata / "fonts"
    img_dir = pdata / "images"
    font_ov = collect_font_overrides(font_dir) if (font_dir.is_dir() and not args.no_fonts) else {}
    # 쓰던 모드가 이어지면 고른 글꼴도 같이 이어요. 본문 글꼴은 팩에 함께 구워요
    want_menu = _wants_mod_menu(args)
    body_font, screen_font = "pixel", "malgun"
    if want_menu and font_ov and not preview_new and mods_link.mods_alive(mod_state, game_dir):
        picked, screen_font = mods_link.picked_fonts(mod_state)
        letters = {ch for text in (*items_map.values(), *speaker_map.values()) for ch in text}
        kept = mods_link.body_font(picked, backup_root=args.backup_dir, patch_root=PATCH_ROOT, game_dir=game_dir, pixel=font_ov, need=letters)
        if kept:
            files, same = kept
            body_font, font_ov = picked, {**font_ov, **files}
            print("[MODE] 쓰던 본문 글꼴을 그대로 이어요" if same else "[MODE] 전에 구운 본문 글꼴이 없어서, 배포본에 든 같은 종류의 글꼴로 이어요")
            if not args.dry_run:
                mods_link.save_body_font(args.backup_dir, picked, files)
        if screen_font != "malgun" and not args.dry_run:
            _screen_font_file(args, game_dir, screen_font)
    img_l, img_u = collect_image_overrides(img_dir) if (img_dir.is_dir() and not args.no_images) else ({}, {})
    if name_mode == "hanja" and img_l and (pdata / "images-hanja" / "manifest.json").is_file():
        hj_l, hj_u = collect_image_overrides(pdata / "images-hanja")
        img_l.update(hj_l)
        img_u.update(hj_u)
        print(f"[MODE] 이미지 속 이름도 한자 독음으로 바꿔요 ({len(hj_l) + len(hj_u):,}곳)")
    extra_logical = dict(font_ov)
    extra_logical.update(img_l)

    print("[2/3] 패치 파일을 빌드·검증합니다... (1~2분 걸릴 수 있어요)")
    asset_data = game_dir / "Asset" / "data"
    fallback_dir = mod_state / "original" if any(rel.startswith("Asset/data/") for rel in mod_files) else asset_data
    if not args.dry_run:
        _clean_leftovers(game_dir)
    pack_bytes = sum(p.stat().st_size for p in src_orig_dir.glob("data*.bin")) if src_orig_dir.is_dir() else 0
    with mods_link.work_dir("touqi-ko-") as staging:
        _check_free_space([("임시 폴더", staging, pack_bytes)])
        report = build_patched(
            backup_orig_dir=src_orig_dir,
            out_dir=staging,
            speaker_map=speaker_map,
            dlg_map=dlg_map,
            ch_map=ch_map,
            dyn_map=dyn_map,
            story_title=HEADER_TITLE_KO,
            include_text=not args.no_text,
            extra_logical_overrides=extra_logical,
            extra_url_overrides=img_u,
            fallback_src_dir=fallback_dir,
            name_mode=name_mode,
            story_names=load_story_names(pdata, name_mode),
            portrait_edges=load_portrait_edges(pdata),
        )
        written = report["repack"]["written_files"]
        print(f"  -> 빌드·검증 완료: 변경 파일 {written}")

        # 게임 폴더 수정 전에 engine.cg Δ=0 패치도 사전 검증(버전 불일치 시 조기 중단 또는 --force-version 스킵)
        planned_backup = staging / "backup" if preview_new else args.backup_dir
        engine_plan = _prepare_engine_cg(
            pdata=pdata,
            backup_dir=planned_backup,
            game_dir=game_dir,
            force_version=args.force_version,
            dry_run=args.dry_run,
        )
        msyh_plan = (
            {"status": "disabled"}
            if args.no_fonts
            else _prepare_msyh_font(
                backup_dir=planned_backup,
                game_dir=game_dir,
                force_version=args.force_version,
                dry_run=args.dry_run,
                expected_sha=str(meta.get("expected_msyh_sha256") or EXPECTED_MSYH_SHA256),
                mod_original=mod_files.get("Asset/font/msyh.ttc") or mods_link.screen_font_original(args.backup_dir, game_dir),
            )
        )
        shader_plan = (
            {"status": "disabled"}
            if args.no_shader
            else _prepare_bitmap_shader(
                backup_dir=planned_backup,
                game_dir=game_dir,
                force_version=args.force_version,
                dry_run=args.dry_run,
            )
        )

        if args.dry_run:
            print("[3/3] [DRY-RUN] 게임 폴더는 수정하지 않았습니다.")
            return 0

        # data00~03.bin 등 추가 변경 팩이 있으면 적용 직전 자동 백업
        _check_install_stamp(game_dir, initial)
        manifest = json.loads((args.backup_dir / "manifest.json").read_text(encoding="utf-8"))
        backed = {e["name"] for e in manifest["files"]}
        missing_bk = [fn for fn in written if fn not in backed]
        if any(f"Asset/data/{fn}" in mod_files for fn in missing_bk):
            raise RuntimeError("모드가 바꾼 팩은 원본으로 백업할 수 없어요. 「원복.bat」으로 모드를 먼저 빼 주세요.")
        if missing_bk:
            added = ensure_backup(args.backup_dir, game_dir, missing_bk)
            print(f"  -> 추가 원본 백업 완료: {added}")

        stale = _stale_packs(args.backup_dir, asset_data, written)
        # 모드가 바꾼 팩도 위치표보다 먼저 원본으로 돌려요
        mod_packs = {Path(rel).name: src for rel, src in mod_files.items() if rel.startswith("Asset/data/")}
        stale |= {fn: src for fn, src in mod_packs.items() if fn not in written}
        sources = {fn: staging / fn for fn in written} | stale
        _check_free_space([("게임 폴더", asset_data, sum(p.stat().st_size for p in sources.values()))])

        print("[3/3] 게임 폴더에 적용합니다...")
        _stop_if_running(args.force_version)  # 만드는 1~2분 사이에 게임을 켰을 수 있어요
        _check_install_stamp(game_dir, initial)
        was_broken = mods_link.begin(args.backup_dir, "install")
        txn = _ApplyTxn()
        try:
            # 위치표(filemap.bin)는 팩을 다 바꾼 뒤 마지막에 넣어요
            for fn in sorted(sources, key=lambda n: (n == "filemap.bin", n)):
                txn.swap_in(sources[fn], asset_data / fn)
                print(f"  -> {'원본으로 되돌림' if fn in stale else '적용됨'}: Asset/data/{fn}")
            plans = (
                (engine_plan, "engine_path", _apply_engine_cg),
                (msyh_plan, "msyh_path", _apply_msyh_font),
                (shader_plan, "shader_path", _apply_bitmap_shader),
            )
            # 이미 완성된 파일은 아래에서 다시 쓰지 않으니 모드 정리도 건너뛰어요.
            already = {p[k] for p, k, _ in plans if p.get("status") in ("already_patched", "already_swapped")}
            for rel, src in mod_files.items():
                if rel.removeprefix("Asset/data/") not in sources and game_dir / rel not in already:
                    txn.swap_in(src, game_dir / rel)
                    print(f"  -> 모드 파일을 원본으로 되돌림: {rel}")
            for plan, key, fn_apply in plans:
                if plan.get("status") == "ready":
                    txn.protect(plan[key])
                if plan.get("status") in ("ready", "already_patched"):
                    fn_apply(plan)
            # 게임 파일을 모두 붙인 뒤 실행기를 바꿔요. 중간에 막히면 실행기도 함께 돌아가요.
            _write_root_launchers(args.backup_dir, txn)
        except BaseException as exc:
            print("[WARN] 적용 도중 오류가 나서 바꾸기 전 상태로 되돌립니다...", file=sys.stderr)
            rb_failed = txn.rollback()
            if not rb_failed and not was_broken:
                mods_link.finish(args.backup_dir)
            if rb_failed:
                print(
                    f"  [WARN] 되돌리지 못한 파일: {rb_failed}. restore.bat 또는 Steam 무결성 검사를 실행해 주세요.",
                    file=sys.stderr,
                )
            if isinstance(exc, PermissionError):
                print(
                    "[ERROR] 게임 파일에 쓸 수 없습니다(Touqi.exe가 실행 중이거나 권한이 부족할 수 있음). "
                    f"게임을 완전히 종료한 뒤 다시 실행해 주세요: {exc}",
                    file=sys.stderr,
                )
                return 1
            if isinstance(exc, OSError):
                print(f"[ERROR] 게임 파일 적용 중 파일 오류가 발생했습니다(디스크 공간·잠금 확인): {exc}", file=sys.stderr)
                return 1
            raise
        txn.commit()

    mods_link.clear_interrupted(game_dir)
    alive = mods_link.mods_alive(mod_state, game_dir)
    # 도중에 끊겨도 다음 시도에서 원래 선택과 모드 해제 여부를 알 수 있도록 마지막에 한 번만 적어요.
    screen_ready = alive and msyh_plan.get("status") in ("ready", "already_swapped")
    has_menu, screen_font = (_add_mod_menu(args, game_dir, engine_plan, shader_plan, keep_mods=alive, screen_font=screen_font if screen_ready else "malgun")
                             if want_menu else (False, "malgun"))
    if not want_menu:
        mods_link.restore_faces(game_dir)  # 설정 화면을 빼면 게임 안에서 고르는 글꼴도 빠져요
    # 엔진을 새로 깔았으면 이 그림을 찾는 코드가 없어요. 엔진을 건너뛴 설치는 옛 코드가 남아 있어서 두고 가요.
    # 설정 화면을 얹은 뒤에 해요 — 옛 적용이 끊겨 우리 표시(mod-index.json)가 없던 폴더도 그때는 알아볼 수 있어요
    if engine_plan.get("status") in ("ready", "already_patched"):
        stuck: list[OSError] = []
        try:
            retired = mods_link.remove_retired(game_dir, stuck)
            if retired:
                print(f"  -> 이제 쓰지 않는 옛 꾸미기 그림 · 소리를 지웠어요 ({retired:,}개)")
        except OSError as exc:
            stuck.append(exc)
        if stuck:
            print("[WARN] 잠겨 있는 옛 꾸미기 파일이 남았어요. 게임에는 영향이 없고 다음 설치 때 다시 정리해요.", file=sys.stderr)
    if alive and has_menu:
        screen_sha = sha256_file(game_dir / "Asset/font/msyh.ttc") if screen_font != "malgun" else ""
        dropped = mods_link.keep_modded(mod_state, name_mode, body=body_font, body_mark=mods_link.font_mark(font_ov) if body_font != "pixel" else "", screen=screen_font, screen_sha=screen_sha)
    elif was_modded:
        mods_link.mark_state(mod_state, "ko_vanilla", gone=True)
    record = {
        "version": _normalize_ver(str(meta.get("patch_version") or "")),
        "steam_buildid": str(meta.get("steam_buildid") or ""),
        "name_mode": name_mode,
        "bitmap_shader": shader_plan.get("status") in ("ready", "already_patched"),
        "mod_menu": want_menu,
        "installed_at_utc": _utc_now_str(),
    }
    now_bid = read_steam_buildid(game_dir, mods_link.STEAM_APPID)
    if args.force_version and now_bid and now_bid != record["steam_buildid"]:
        record["forced_buildid"] = now_bid
    _write_installed_version(args.backup_dir, record)
    mods_link.finish(args.backup_dir)
    mods_link.drop_kept_fonts(args.backup_dir)
    _prune_old_updates(args.backup_dir, _normalize_ver(str(meta.get("patch_version") or "")))
    print("[DONE] 패치 설치가 완료되었습니다! Steam에서 평소처럼 게임을 실행하세요.")
    if has_menu:
        print("  글꼴 · 스킨 · 효과는 게임 안 설정 → [모드 설정] 에서 골라요. 전에 게임 안에서 고른 값은 그대로예요.")
    if alive and has_menu:
        print("  쓰던 모드도 이어서 얹었어요." + (" 「모드-설정.bat」 에서 고른 글꼴은 빠졌으니, 쓰려면 그 창에서 「적용」을 눌러 주세요." if dropped
                                                  else " 고른 글꼴도 그대로예요." if (body_font, screen_font) != ("pixel", "malgun") else ""))
    elif was_modded:
        print("  쓰던 모드는 빠졌어요. 「모드-설정.bat」을 열어 「적용」을 누르면 새 판 위에 다시 얹어요(골라 둔 옵션은 그대로예요).")
    if alive and has_menu and mods_link.lacks_skin_art(mod_state, game_dir):
        print("  쓰던 스킨은 이제 「두칠 테마 스킨」으로 이어져요. 「모드-설정.bat」 에서 「적용」을 한 번 누르면 그림이 깔려요.")
    if mods_link.has_old_skin_art(game_dir):
        print("  깔려 있는 스킨 그림은 옛 판 것이에요. 「모드-설정.bat」 에서 「적용」을 한 번 누르면 새 그림(스킨 색 눈알 등)으로 바뀌어요.")
    print("  폰으로 하려면: 폰으로-하기.bat (그림 안내)")
    print("  원본으로 되돌리기: restore.bat  /  이름 표기 바꾸기: install.bat 다시 실행")
    print(f"  backup 폴더는 지우지 마세요(원본 복구와 다음 업데이트에 써요): {args.backup_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
