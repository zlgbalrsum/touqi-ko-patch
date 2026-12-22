#!/usr/bin/env python3
"""두칠괴담(頭七) 로컬 웹 컴패니언 HTTP 서버.

- 로컬 전용(127.0.0.1) 표준 ThreadingHTTPServer
- 정적 UI(web/) 및 정적 인덱스(data/) 서빙
- 온디맨드 게임 에셋 스트리밍(/api/asset?path=...):
  1) ?ribbon=1 요청 시 mods/ribbon/cache/에 리본판 PNG가 있으면 우선 서빙
  2) ?orig=1이 아니고 touqi/images/all/manifest.json에 한글 식자판이 있으면 우선 서빙
  3) 그 외 Steam Asset/data/filemap.bin + data00..05.bin에서 바이트 슬라이스 직접 스트리밍
     (HTTP Range 요청 지원으로 오디오 시크 가능, 경로 탐색 '..' 엄격 차단)
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import mimetypes
import os
import re
import socket
import threading
import urllib.parse
import webbrowser
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

COMPANION_DIR = Path(__file__).resolve().parent
MODS_ROOT = COMPANION_DIR.parent


sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

_env_path = ko_patch.env_path


def _touqi_dir_problem(touqi_dir: Path) -> str | None:
    """한패 폴더를 쓸 수 없으면 첫 실행 안내문을, 괜찮으면 None을 반환합니다."""
    message = ko_patch.problem(touqi_dir)
    return f"[오류] {message}" if message else None


def _harden_stdio() -> None:
    """출력이 cp949 파이프·파일로 나가도 못 적는 글자 때문에 죽지 않게 합니다."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
        except Exception:
            pass


_discover_default_touqi_dir = ko_patch.discover_touqi_dir


DEFAULT_TOUQI_DIR = _discover_default_touqi_dir()
DEFAULT_RIBBON_CACHE_DIR = MODS_ROOT / "ribbon" / "cache"

ALLOWED_ASSET_PREFIXES = ("Graphics/", "Audio/", "Font/")
ALLOWED_DATA_FILES = frozenset(
    {"forum.json", "graph.json", "endings_codex.json", "glossary.json", "audio.json"}
)
ALLOWED_WEB_FILES = frozenset({"index.html", "style.css", "app.js"})
CHUNK_SIZE = 65536


_ensure_touqi_tools = ko_patch.ensure_tools_on_path


def detect_steam_data_dir(explicit_dir: Path | None = None) -> Path | None:
    """스팀 頭七 Asset/data 폴더를 자동 탐지합니다."""
    candidates: list[Path] = []
    if explicit_dir is not None:
        candidates.append(explicit_dir)
        candidates.append(explicit_dir / "Asset" / "data")

    p = _env_path("TOUQI_STEAM_DIR")
    if p is not None:
        candidates.extend([p, p / "Asset" / "data"])

    # 표준 경로
    for root in (
        Path("C:/Program Files (x86)/Steam"),
        Path("C:/Program Files/Steam"),
        Path("D:/SteamLibrary"),
        Path("E:/SteamLibrary"),
        Path("F:/SteamLibrary"),
    ):
        candidates.append(root / "steamapps" / "common" / "頭七" / "Asset" / "data")

    # Windows 레지스트리에서 SteamPath 및 libraryfolders.vdf 조회
    try:
        import winreg  # type: ignore

        for hive, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "SteamPath")
                    if val:
                        sp = Path(val)
                        candidates.append(sp / "steamapps" / "common" / "頭七" / "Asset" / "data")
                        vdf = sp / "steamapps" / "libraryfolders.vdf"
                        if vdf.is_file():
                            text = vdf.read_text(encoding="utf-8", errors="ignore")
                            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                                lib = Path(m.group(1).replace("\\\\", "/"))
                                candidates.append(lib / "steamapps" / "common" / "頭七" / "Asset" / "data")
            except OSError:
                continue
    except ImportError:
        pass

    for cand in candidates:
        if cand.is_dir() and (cand / "filemap.bin").is_file():
            return cand
    return None


def validate_logical_asset_path(raw_path: str) -> tuple[str | None, int, str]:
    """사용자 요청 에셋 경로를 정규화하고 경로 탐색 공격을 차단합니다.

    반환: (normalized_path_or_None, error_status, error_message)
    """
    if not raw_path or not isinstance(raw_path, str):
        return None, 400, "에셋 경로(path)가 비어 있습니다."
    if "\x00" in raw_path or "\r" in raw_path or "\n" in raw_path:
        return None, 400, "유효하지 않은 문자가 포함되어 있습니다."
    norm = raw_path.replace("\\", "/")
    if norm.startswith("/") or norm.startswith("~") or ":" in norm:
        return None, 403, "절대 경로나 드라이브 지정은 허용되지 않습니다."
    parts = norm.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None, 403, "상위 경로 탐색(..)이나 빈 경로 세그먼트는 차단됩니다."
    # Windows는 세그먼트 끝의 점·공백을 떼고 해석하므로 `.. ` · `...` · `a.png.` 같은 변형도 막아요
    if any(p != p.rstrip(" .") or p != p.lstrip(" ") for p in parts):
        return None, 403, "점이나 공백으로 시작·끝나는 경로 세그먼트는 차단됩니다."
    if not norm.startswith(ALLOWED_ASSET_PREFIXES):
        return None, 403, "허용되지 않은 에셋 영역입니다."
    return norm, 200, ""


def guess_content_type(logical_path: str) -> str:
    ext = Path(logical_path).suffix.lower()
    table = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",
        ".wav": "audio/wav",
        ".json": "application/json; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
    }
    if ext in table:
        return table[ext]
    mt, _ = mimetypes.guess_type(logical_path)
    return mt or "application/octet-stream"


@dataclass
class PackSlice:
    pack_path: Path
    offset: int
    size: int
    hash_str: str


class AssetResolver:
    """스팀 팩(filemap.bin + data00..05.bin), 한패 이미지, 리본 캐시를 통합 해석합니다."""

    def __init__(
        self,
        touqi_dir: Path,
        steam_data_dir: Path | None,
        ribbon_cache_dir: Path,
        data_dir: Path,
    ) -> None:
        self.touqi_dir = touqi_dir
        self.backup_orig_dir = ko_patch.original_dir(touqi_dir)
        self.patch_img_dir = ko_patch.images_dir(touqi_dir)
        self.ribbon_cache_dir = ribbon_cache_dir
        self.data_dir = data_dir
        self.steam_data_dir = detect_steam_data_dir(steam_data_dir)

        self.patch_map: dict[str, Path] = {}
        self.patch_map_lower: dict[str, Path] = {}
        self.pack_map: dict[str, PackSlice] = {}
        self.pack_map_lower: dict[str, PackSlice] = {}
        self.available_packs: list[int] = []
        self.map_entry_count: int = 0
        self._ribbon_manifest_mtime: float = -1.0
        self._ribbon_manifest_map: dict[str, Path] = {}
        self._ribbon_manifest_lower: dict[str, Path] = {}
        self._load_patch_manifest()
        self._load_pack_index()
        self._refresh_ribbon_manifest()

    def _safe_under(self, base: Path, target: Path) -> bool:
        try:
            res_base = base.resolve()
            res_target = target.resolve()
            return res_target.is_relative_to(res_base) and res_target.is_file()
        except OSError:
            return False

    def _load_patch_manifest(self) -> None:
        mf_path = self.patch_img_dir / "manifest.json"
        if not mf_path.is_file():
            return
        data = json.loads(mf_path.read_text(encoding="utf-8"))
        items = data.get("files", data) if isinstance(data, dict) else {}
        if not isinstance(items, dict):
            return
        for k, v in items.items():
            if not isinstance(k, str) or not isinstance(v, str):
                continue
            if k.startswith("http://") or k.startswith("https://") or k.startswith("_"):
                continue
            norm = k.replace("\\", "/").lstrip("/")
            fp = self.patch_img_dir / v
            if self._safe_under(self.patch_img_dir, fp):
                self.patch_map[norm] = fp
                self.patch_map_lower[norm.lower()] = fp

    def _load_pack_index(self) -> None:
        _ensure_touqi_tools(self.touqi_dir)
        from pack import load_index_and_map, pack_filename, shareres_url

        primary = self.steam_data_dir if self.steam_data_dir is not None else self.backup_orig_dir
        fallback = self.backup_orig_dir if primary != self.backup_orig_dir else None
        if not primary.is_dir() or not (primary / "filemap.bin").is_file():
            return

        fm_entries, _, map_entries = load_index_and_map(primary, fallback_dir=fallback)
        self.map_entry_count = len(map_entries)
        by_url = {e.url: e for e in fm_entries}

        pack_paths: dict[int, Path] = {}
        for idx in range(6):
            pname = pack_filename(idx)
            p_cand = primary / pname
            if p_cand.is_file():
                pack_paths[idx] = p_cand
            elif fallback is not None and (fallback / pname).is_file():
                pack_paths[idx] = fallback / pname
        self.available_packs = sorted(pack_paths.keys())

        for me in map_entries:
            url = shareres_url(me.hash_str)
            fe = by_url.get(url)
            if fe is None or fe.pack_idx not in pack_paths:
                continue
            sl = PackSlice(
                pack_path=pack_paths[fe.pack_idx],
                offset=fe.offset,
                size=fe.size,
                hash_str=me.hash_str,
            )
            norm = me.path.replace("\\", "/").lstrip("/")
            self.pack_map[norm] = sl
            self.pack_map_lower[norm.lower()] = sl

    def _refresh_ribbon_manifest(self) -> None:
        """ribbon/cache/manifest.json이 갱신되었으면 O(1) 조회 인덱스를 다시 읽습니다."""
        base = self.ribbon_cache_dir
        mf = base / "manifest.json"
        if not mf.is_file():
            self._ribbon_manifest_mtime = -1.0
            self._ribbon_manifest_map.clear()
            self._ribbon_manifest_lower.clear()
            return
        try:
            mtime = mf.stat().st_mtime
        except OSError:
            return
        if mtime == self._ribbon_manifest_mtime:
            return
        exact: dict[str, Path] = {}
        lower: dict[str, Path] = {}
        try:
            mdata = json.loads(mf.read_text(encoding="utf-8"))
            if isinstance(mdata, dict):
                # 1) mods/ribbon 표준 포맷: {"records": {logical_path: {"cache_rel_path": "..."}}}
                records = mdata.get("records")
                if isinstance(records, dict):
                    for k, rec in records.items():
                        if not isinstance(k, str) or not isinstance(rec, dict):
                            continue
                        rel = rec.get("cache_rel_path") or rec.get("file") or rec.get("path")
                        if isinstance(rel, str):
                            cand = base / rel
                            if self._safe_under(base, cand):
                                norm = k.replace("\\", "/").lstrip("/")
                                exact[norm] = cand
                                lower[norm.lower()] = cand
                # 2) 단순 dict 포맷: {"files": {logical_path: rel}} 또는 {logical_path: rel}
                mapping = mdata.get("files", mdata)
                if isinstance(mapping, dict):
                    for k, v in mapping.items():
                        if isinstance(k, str) and isinstance(v, str) and k not in exact:
                            cand = base / v
                            if self._safe_under(base, cand):
                                norm = k.replace("\\", "/").lstrip("/")
                                exact[norm] = cand
                                lower[norm.lower()] = cand
        except Exception:
            pass
        self._ribbon_manifest_map = exact
        self._ribbon_manifest_lower = lower
        self._ribbon_manifest_mtime = mtime

    def resolve_ribbon_file(self, norm_path: str) -> Path | None:
        """mods/ribbon/cache/에서 리본판 PNG를 동적으로 조회합니다."""
        base = self.ribbon_cache_dir
        if not base.is_dir():
            return None

        # 1) manifest.json O(1) 조회 (records / files / flat 모두 지원)
        self._refresh_ribbon_manifest()
        hit = self._ribbon_manifest_map.get(norm_path) or self._ribbon_manifest_lower.get(norm_path.lower())
        if hit is not None and hit.is_file():
            return hit

        # 2) 다양한 디렉터리 배치 패턴 폴백 지원
        cands: list[Path] = [base / norm_path]
        if norm_path.startswith("Graphics/"):
            cands.append(base / norm_path[len("Graphics/") :])
        if "立绘/" in norm_path:
            after = norm_path.split("立绘/", 1)[1]
            cands.append(base / after)
            cands.append(base / "立绘" / after)
        stem_name = Path(norm_path).name
        cands.append(base / stem_name)

        sl = self.pack_map.get(norm_path) or self.pack_map_lower.get(norm_path.lower())
        if sl is not None:
            cands.append(base / f"{sl.hash_str}.png")

        for c in cands:
            if self._safe_under(base, c):
                return c
        return None

    def resolve_asset(
        self, norm_path: str, prefer_ribbon: bool = False, force_orig: bool = False
    ) -> tuple[str, Path | PackSlice | None]:
        """우선순위에 따라 (source_tag, Path_or_PackSlice)를 반환합니다."""
        if prefer_ribbon:
            rf = self.resolve_ribbon_file(norm_path)
            if rf is not None:
                return "ribbon-cache", rf

        if not force_orig:
            pf = self.patch_map.get(norm_path) or self.patch_map_lower.get(norm_path.lower())
            if pf is not None and pf.is_file():
                return "patch-korean", pf

        sl = self.pack_map.get(norm_path) or self.pack_map_lower.get(norm_path.lower())
        if sl is not None:
            return "steam-pack", sl

        return "missing", None

    def get_health_info(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        try:
            f_meta = json.loads((self.data_dir / "forum.json").read_text(encoding="utf-8"))["meta"]
            counts["forum_stories"] = f_meta.get("total_stories", 0)
            counts["forum_messages"] = f_meta.get("total_messages", 0)
        except Exception:
            counts["forum_stories"] = 0
            counts["forum_messages"] = 0

        try:
            g_meta = json.loads((self.data_dir / "graph.json").read_text(encoding="utf-8"))["meta"]
            counts["graph_stories"] = g_meta.get("total_stories", 0)
        except Exception:
            counts["graph_stories"] = 0

        try:
            ec_meta = json.loads((self.data_dir / "endings_codex.json").read_text(encoding="utf-8"))["meta"]
            counts["endings"] = ec_meta.get("ending_count", 0)
            counts["cgs"] = ec_meta.get("cg_count", 0)
        except Exception:
            counts["endings"] = 0
            counts["cgs"] = 0

        try:
            gl_meta = json.loads((self.data_dir / "glossary.json").read_text(encoding="utf-8"))["meta"]
            counts["speakers"] = gl_meta.get("speaker_count", 0)
            counts["speakers_with_sprite"] = gl_meta.get("speaker_with_sprite", 0)
            counts["terms"] = gl_meta.get("term_count", 0)
        except Exception:
            counts["speakers"] = 0
            counts["terms"] = 0

        try:
            au_meta = json.loads((self.data_dir / "audio.json").read_text(encoding="utf-8"))["meta"]
            counts["bgm"] = au_meta.get("bgm_count", 0)
            counts["bgs"] = au_meta.get("bgs_count", 0)
            counts["voice"] = au_meta.get("voice_count", 0)
        except Exception:
            counts["bgm"] = 0
            counts["bgs"] = 0
            counts["voice"] = 0

        ribbon_count = 0
        if self.ribbon_cache_dir.is_dir():
            ribbon_count = sum(1 for p in self.ribbon_cache_dir.rglob("*.png") if p.is_file())

        return {
            "ok": True,
            "counts": counts,
            "steam_connected": self.steam_data_dir is not None,
            "available_packs": [f"data{i:02d}.bin" for i in self.available_packs],
            "map_entries": self.map_entry_count,
            "patch_images_count": len(self.patch_map),
            "ribbon_cache_available": ribbon_count > 0,
            "ribbon_cache_count": ribbon_count,
        }


def _parse_range_header(range_hdr: str | None, total_size: int) -> tuple[int, int, bool] | None:
    """HTTP Range 헤더를 (start, end_inclusive, is_partial)로 파싱합니다. 잘못된 범위면 None."""
    if not range_hdr:
        return 0, max(0, total_size - 1), False
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", range_hdr.strip())
    if not m:
        return None
    s_str, e_str = m.group(1), m.group(2)
    if not s_str and not e_str:
        return None
    if total_size <= 0:
        return None
    if not s_str:
        # bytes=-N (suffix)
        suffix = int(e_str)
        if suffix <= 0:
            return None
        start = max(0, total_size - suffix)
        end = total_size - 1
    else:
        start = int(s_str)
        end = int(e_str) if e_str else total_size - 1
        if start >= total_size:
            return None
        end = min(end, total_size - 1)
        if end < start:
            return None
    return start, end, True


def _is_local_host(host: str | None, port: int) -> bool:
    """이 PC 주소로 연 요청인지 봅니다. 다른 이름(DNS 리바인딩)으로 온 웹페이지가 내용을 못 읽게 해요."""
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed |= {"127.0.0.1", "localhost"}  # 브라우저는 80 포트를 Host 에 안 적어요
    return str(host or "").strip().lower() in allowed


class CompanionHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # Windows의 SO_REUSEADDR는 「이미 다른 프로그램이 듣고 있는 포트」에도 겹쳐서 바인드되게 해요.
    # 그러면 포트 충돌을 알아채지 못하고 요청이 엉뚱한 서버로 가므로 Windows에서는 끕니다.
    allow_reuse_address = sys.platform != "win32"
    requested_port: int | None = None

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        resolver: AssetResolver,
        web_dir: Path,
        data_dir: Path,
    ) -> None:
        self.resolver = resolver
        self.web_dir = web_dir
        self.data_dir = data_dir
        super().__init__(server_address, handler_cls)


class CompanionHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("COMPANION_QUIET") == "1":
            return
        super().log_message(format, *args)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def _stream_file_slice(
        self,
        file_path: Path,
        base_offset: int,
        total_size: int,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
        cache_control: str = "public, max-age=3600",
    ) -> None:
        # 색인이 말하는 범위가 실제 파일보다 길면(잘린 팩·옛 색인) 보낼 수 있는 만큼만 약속해요.
        # 그러지 않으면 Content-Length 만큼 못 보내 keep-alive 연결이 그대로 멈춰요.
        try:
            avail = max(0, file_path.stat().st_size - base_offset)
        except OSError:
            self._send_error_json(404, "에셋 파일을 열 수 없습니다.")
            return
        total_size = min(total_size, avail)

        range_hdr = self.headers.get("Range")
        parsed = _parse_range_header(range_hdr, total_size)
        if parsed is None:
            self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            self.send_header("Content-Range", f"bytes */{total_size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        start, end, is_partial = parsed
        length = (end - start + 1) if total_size > 0 else 0

        self.send_response(HTTPStatus.PARTIAL_CONTENT if is_partial else HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache_control)
        if is_partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total_size}")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()

        if self.command == "HEAD" or length == 0:
            return

        try:
            with file_path.open("rb") as f:
                f.seek(base_offset + start)
                rem = length
                while rem > 0:
                    buf = f.read(min(CHUNK_SIZE, rem))
                    if not buf:
                        break
                    self.wfile.write(buf)
                    rem -= len(buf)
            if rem > 0:
                # 약속한 길이를 다 못 보냈으면 연결을 닫아 상대가 끝을 알 수 있게 해요
                self.close_connection = True
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # 브라우저가 오디오 시크 중 기존 스트림을 끊는 정상 동작
            self.close_connection = True
        except OSError:
            # 헤더를 보낸 뒤 파일을 못 읽은 경우(잠김 등): 본문을 더 보낼 수 없으니 연결만 닫아요
            self.close_connection = True

    def _handle_request(self) -> None:
        srv: CompanionHTTPServer = self.server  # type: ignore
        if not _is_local_host(self.headers.get("Host"), int(srv.server_address[1])):
            self._send_error_json(403, "이 PC 에서 연 컴패니언 화면의 요청만 받아요.")
            return
        parsed = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(parsed.path)
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

        # 1) 헬스 체크 API
        if path == "/api/health":
            self._send_json(srv.resolver.get_health_info(), 200)
            return

        # 2) 리본 캐시 존재 확인 API
        if path == "/api/ribbon-status":
            raw_p = (query.get("path") or [""])[0]
            norm, err_code, err_msg = validate_logical_asset_path(raw_p)
            if norm is None:
                self._send_error_json(err_code, err_msg)
                return
            rf = srv.resolver.resolve_ribbon_file(norm)
            self._send_json({"ok": True, "path": norm, "available": rf is not None}, 200)
            return

        # 3) 온디맨드 게임 에셋 스트리밍 API
        if path == "/api/asset":
            raw_p = (query.get("path") or [""])[0]
            norm, err_code, err_msg = validate_logical_asset_path(raw_p)
            if norm is None:
                self._send_error_json(err_code, err_msg)
                return

            prefer_ribbon = (query.get("ribbon") or ["0"])[0] in ("1", "true", "yes")
            force_orig = (query.get("orig") or ["0"])[0] in ("1", "true", "yes")
            source_tag, target = srv.resolver.resolve_asset(
                norm, prefer_ribbon=prefer_ribbon, force_orig=force_orig
            )
            if target is None:
                self._send_error_json(404, f"에셋을 찾을 수 없습니다: {norm}")
                return

            ctype = guess_content_type(norm)
            extra = {"X-Asset-Source": source_tag}
            if isinstance(target, Path):
                size = target.stat().st_size
                self._stream_file_slice(target, 0, size, ctype, extra_headers=extra)
            else:
                self._stream_file_slice(
                    target.pack_path, target.offset, target.size, ctype, extra_headers=extra
                )
            return

        # 4) 정적 데이터 JSON 서빙 (/data/*.json)
        if path.startswith("/data/"):
            fname = path[len("/data/") :]
            if "/" in fname or "\\" in fname or ".." in fname or fname not in ALLOWED_DATA_FILES:
                self._send_error_json(403, "허용되지 않은 데이터 경로입니다.")
                return
            fp = srv.data_dir / fname
            if not fp.is_file():
                self._send_error_json(404, f"데이터 파일이 없습니다: {fname}")
                return
            self._stream_file_slice(
                fp,
                0,
                fp.stat().st_size,
                "application/json; charset=utf-8",
                cache_control="no-cache",
            )
            return

        # 5) 정적 웹 UI 서빙 (/, /index.html, /style.css, /app.js)
        if path == "/":
            rel_web = "index.html"
        elif path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        else:
            rel_web = path.lstrip("/")

        if "/" in rel_web or "\\" in rel_web or ".." in rel_web or rel_web not in ALLOWED_WEB_FILES:
            self._send_error_json(404, "페이지를 찾을 수 없습니다.")
            return

        wfp = srv.web_dir / rel_web
        if not wfp.is_file():
            self._send_error_json(404, f"웹 파일이 없습니다: {rel_web}")
            return
        self._stream_file_slice(
            wfp,
            0,
            wfp.stat().st_size,
            guess_content_type(rel_web),
            cache_control="no-cache",
        )

    def do_GET(self) -> None:
        self._handle_request()

    def do_HEAD(self) -> None:
        self._handle_request()


def create_server(
    port: int = 8765,
    touqi_dir: Path = DEFAULT_TOUQI_DIR,
    steam_dir: Path | None = None,
    ribbon_dir: Path = DEFAULT_RIBBON_CACHE_DIR,
    web_dir: Path | None = None,
    data_dir: Path | None = None,
    auto_fallback_port: bool = True,
) -> CompanionHTTPServer:
    """컴패니언 HTTP 서버 인스턴스를 생성합니다."""
    wdir = web_dir or (COMPANION_DIR / "web")
    ddir = data_dir or (COMPANION_DIR / "data")
    resolver = AssetResolver(
        touqi_dir=touqi_dir,
        steam_data_dir=steam_dir,
        ribbon_cache_dir=ribbon_dir,
        data_dir=ddir,
    )

    def _bind(bind_port: int) -> CompanionHTTPServer:
        srv = CompanionHTTPServer(("127.0.0.1", bind_port), CompanionHandler, resolver, wdir, ddir)
        srv.requested_port = port
        return srv

    if port == 0 or not auto_fallback_port:
        return _bind(port)

    last_err: OSError | None = None
    for cand_port in range(port, port + 20):
        try:
            return _bind(cand_port)
        except OSError as exc:
            last_err = exc
            continue
    # 모두 사용 중이면 OS 자동 할당
    try:
        return _bind(0)
    except OSError:
        assert last_err is not None
        raise last_err


def ensure_companion_data(
    touqi_dir: Path,
    data_dir: Path | None = None,
    steam_dir: Path | None = None,
) -> bool:
    """`companion/data/forum.json` 등 정적 데이터가 없으면 로컬에서 자동 빌드합니다."""
    ddir = data_dir or (COMPANION_DIR / "data")
    if all((ddir / fn).is_file() for fn in ALLOWED_DATA_FILES):
        return False
    if str(COMPANION_DIR) not in sys.path:
        sys.path.insert(0, str(COMPANION_DIR))
    import build_data  # type: ignore

    print("[준비] 컴패니언 데이터가 없어 Steam 《頭七》 및 한패 데이터에서 자동 생성하고 있어요...", flush=True)
    build_data.build_all(touqi_dir, ddir, steam_dir=steam_dir)
    print("[준비] 컴패니언 데이터 생성을 마쳤어요!", flush=True)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="두칠괴담 로컬 웹 컴패니언 서버")
    ap.add_argument("--port", type=int, default=8765, help="바인드 포트 (0이면 자동 할당, 기본 8765)")
    ap.add_argument("--touqi-dir", type=Path, default=DEFAULT_TOUQI_DIR, help="touqi 한글패치 작업 폴더")
    ap.add_argument("--steam-dir", type=Path, default=None, help="스팀 頭七 폴더(미지정 시 자동 탐지)")
    ap.add_argument("--ribbon-dir", type=Path, default=DEFAULT_RIBBON_CACHE_DIR, help="리본 캐시 폴더")
    ap.add_argument("--open", action="store_true", dest="open_browser", help="시작 시 기본 브라우저 자동 열기")
    args = ap.parse_args()
    _harden_stdio()

    problem = _touqi_dir_problem(args.touqi_dir)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    try:
        ensure_companion_data(touqi_dir=args.touqi_dir, steam_dir=args.steam_dir)
    except FileNotFoundError as exc:
        print(f"[오류] 컴패니언 데이터를 만들 원본을 찾지 못했어요: {exc}", file=sys.stderr)
        print(
            "  - Steam 《頭七》와 한국어 패치가 설치되어 있는지 확인해 주세요 "
            "(다른 드라이브라면 환경변수 TOUQI_STEAM_DIR · TOUQI_KO_DIR 로 지정).",
            file=sys.stderr,
        )
        return 1

    try:
        srv = create_server(
            port=args.port,
            touqi_dir=args.touqi_dir,
            steam_dir=args.steam_dir,
            ribbon_dir=args.ribbon_dir,
        )
    except OSError as exc:
        print(f"[오류] 포트 {args.port} 근처에서 서버를 열지 못했어요: {exc}", file=sys.stderr)
        print("  - 다른 프로그램이 포트를 쓰고 있다면 `--port 0`(빈 포트 자동 배정)으로 다시 실행해 주세요.", file=sys.stderr)
        return 1
    bound_port = srv.server_address[1]
    url = f"http://127.0.0.1:{bound_port}/"
    health = srv.resolver.get_health_info()
    print("============================================================")
    print("  두칠괴담 로컬 컴패니언 서버가 켜졌어요!")
    print(f"  주소 : {url}")
    if args.port not in (0, bound_port):
        print(f"  (포트 {args.port} 는 이미 쓰이고 있어서 {bound_port} 로 열었어요. 컴패니언 창이 이미 떠 있는지 확인해 주세요.)")
    print(
        f"  스팀 팩 연결: {'연결됨' if health['steam_connected'] else '백업 폴백'} "
        f"(팩 {len(health['available_packs'])}개, 리소스 {health['map_entries']:,}개)"
    )
    print(
        f"  한패 이미지: {health['patch_images_count']}장 | "
        f"리본 캐시: {health['ribbon_cache_count']}장"
    )
    print("  종료하려면 이 창을 닫거나 Ctrl+C를 눌러 주세요.")
    print("============================================================", flush=True)

    if args.open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n컴패니언 서버를 종료할게요.")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
