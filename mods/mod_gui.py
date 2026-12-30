"""「두칠 한국어 패치」 창 — 설치 · 모드 고르기 · 되돌리기 · 컴패니언 열기(파이썬 표준 라이브러리만).

`http://127.0.0.1:<빈 포트>` 에 켜고 브라우저를 열어요. 이 파일은 서버예요.
화면의 글과 동작은 gui/, 색 · 아이콘 · 부품은 look/ 에 있어요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import html
import importlib.util
import json
import mimetypes
import os
import re
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from contextlib import ExitStack
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

MODS_DIR = Path(__file__).resolve().parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

import game_window  # noqa: E402
import live_settings  # noqa: E402
import mod_manager  # noqa: E402
from ingame import screen_font  # noqa: E402
from look import look  # noqa: E402

ALLOWED_STATIC_ROOTS = ("skins", "assets")
# 미리보기에 필요한 종류만 내보내요(.py · 캐시 색인 · 원화 폴더의 다른 파일은 열지 않아요).
ALLOWED_STATIC_SUFFIXES = frozenset({".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".mp3"})
STATUS_CACHE_SEC = 3.0


class JobCancelled(BaseException):
    """창에서 Ctrl+C 를 눌러 작업을 멈춰요. `BaseException`이라 중간의 `except Exception`에 먹히지 않아요."""

    def __str__(self) -> str:
        return "Ctrl+C 로 작업을 멈췄어요."


class _JobState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running: bool = False
        self.kind: str = ""
        self.code: str = ""  # apply | install | restore-ko | restore-original | repair | packages
        self.status: str = "idle"  # idle | running | done | error
        self.logs: list[str] = []
        self.result: dict[str, Any] | None = None
        self.error: str = ""
        self.started_at: float = 0.0
        self.finished_at: float = 0.0
        self._status_stale: bool = False
        self._cancel: bool = False

    def start(self, kind: str, code: str = "") -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.kind = kind
            self.code = code
            self.status = "running"
            self.logs = [f"[시작] {kind} 준비를 하고 있어요..."]
            self.result = None
            self.error = ""
            self.started_at = time.time()
            self.finished_at = 0.0
            self._cancel = False
            return True

    def append_log(self, msg: str) -> None:
        with self._lock:
            self.logs.append(str(msg))
            # 한 번만 던져요 — 되돌리는 동안의 기록까지 막으면 롤백이 끊겨요. 이미 「완료」면 멈출 것이 없어요
            cancel = self._cancel and not str(msg).startswith("[완료]")
            self._cancel = False
        if cancel:
            raise JobCancelled()

    def request_cancel(self) -> bool:
        """도는 작업이 다음 진행 기록에서 멈추고 롤백하게 합니다. 도는 작업이 없으면 False."""
        with self._lock:
            self._cancel = self.running
            return self.running

    def finish_ok(self, result: dict[str, Any]) -> None:
        with self._lock:
            self.running = False
            self.status = "done"
            self.result = result
            self._status_stale = True
            self.finished_at = time.time()

    def finish_err(self, err: str) -> None:
        with self._lock:
            self.running = False
            self.status = "error"
            self.error = err
            self._status_stale = True
            self.logs.append(f"[오류] {err}")
            self.finished_at = time.time()

    def just_finished(self) -> bool:
        """작업이 끝난 뒤 첫 상태 조회 한 번은 캐시를 건너뛰게 해요."""
        with self._lock:
            if self._status_stale:
                self._status_stale = False
                return True
            return False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "kind": self.kind,
                "code": self.code,
                "status": self.status,
                "logs": list(self.logs),
                "result": self.result,
                "error": self.error,
                "elapsed_sec": round(
                    ((self.finished_at or time.time()) - self.started_at), 2
                )
                if self.started_at
                else 0.0,
            }


GUI_DIR = MODS_DIR / "gui"


def _skin_cards() -> str:
    """스킨 고르는 카드. 이름은 게임 안과 같은 palettes.json 에서 가져와요."""
    palettes = {p["id"]: p for p in mod_manager.settings.palettes()["palettes"]}
    cards = json.loads((GUI_DIR / "skins.json").read_text(encoding="utf-8"))
    picks, proofs = [], []
    for theme in mod_manager.VALID_THEMES:
        style = ";".join(f"--{k}:{v}" for k, v in zip(("pb", "pl", "pd", "pt", "pn", "pnt"), cards[theme]["pv"]))
        help_text, name = html.escape(cards[theme]["help"]), html.escape(palettes[theme]["label"])
        icon = "original" if theme == "original" else "theme"
        picks.append(
            f'<button type="button" class="pick-card" role="radio" data-theme="{theme}" aria-checked="false" '
            f'data-help="{help_text}" aria-description="{help_text}" disabled>'
            f'<span class="nm"><!--glyph:{icon}--><span>{name}</span></span>'
            f'<span class="seal-print" aria-hidden="true"><!--glyph:seal--></span></button>'
        )
        proofs.append(
            f'<div class="pv" data-scene="{theme}" style="{style}" hidden>'
            '<div class="scene-art"><div class="dusk"></div><div class="cuts"></div></div>'
            '<div class="passage"><i></i><span class="speech">겁내지 마세요.</span></div>'
            '<div class="moon"><!--glyph:eye-open--></div></div>'
        )
    return ('<div class="proof" aria-hidden="true">' + "".join(proofs) + '</div>'
            '<div class="picks duo" id="theme-grid" role="radiogroup" aria-label="스킨">' + "".join(picks) + '</div>')


def _page() -> str:
    """설정 화면. 색 · 아이콘은 look/, 글과 동작은 gui/ 에 있어요. 판 번호와 처음 고르는 스킨은 각각의 원본에서 가져와요."""
    def part(name: str) -> str:
        return (GUI_DIR / name).read_text(encoding="utf-8")

    page = (part("index.html").replace("<!--skins-->", _skin_cards())
            .replace("/*__GUI_CSS__*/", part("gui.css") + "\n" + part("live-settings.css"))
            .replace("/*__GUI_JS__*/", part("gui.js") + "\n" + part("live-settings.js"))
            .replace("__PACK_VERSION__", mod_manager.ko_patch.pack_version()).replace("__DEFAULT_THEME__", mod_manager.DEFAULT_THEME))
    # 설정 창 전용 문양은 원본 한 벌을 읽어 배포본에도 그대로 넣어요.
    water = look.paper_colors(MODS_DIR)
    colors = ";".join(f"--sk-{k}:{v}" for k, v in water.items() if re.fullmatch(r"#[a-fA-F0-9]{6}", v))
    page = page.replace("/*__INK__*/", colors, 1)
    glyphs = json.loads(part("icons.json"))

    def icon(match: re.Match[str]) -> str:
        name = match[1]
        size = "32 19" if name.startswith("eye-") else "32 32" if name == "seal" else "24 24"
        return f'<svg class="ic {name}" viewBox="0 0 {size}" aria-hidden="true">{glyphs[name]}</svg>'

    page = re.sub(r"<!--glyph:([a-z-]+)-->", icon, page)
    return look.render(page, mod_manager.MOD_BACKUPS_DIR)


def _describe_error(exc: BaseException) -> str:
    """`KeyError('x')` · `AssertionError()` 처럼 글이 비는 예외도 무엇이 났는지 보이게 해요."""
    text = str(exc).strip()
    name = type(exc).__name__
    if not text:
        return name
    if isinstance(exc, (RuntimeError, ValueError, OSError, JobCancelled)):
        return text
    return f"{name}: {text}"


def _is_local_request(headers: Any, port: int) -> bool:
    """이 PC 의 이 화면에서 온 요청만 받아요.

    브라우저로 연 다른 웹페이지가 `fetch` 로 적용·원작 복구를 걸지 못하게
    `Host`(DNS 리바인딩) 와 `Origin`(교차 출처) 을 확인해요.
    """
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if port == 80:
        allowed_hosts |= {"127.0.0.1", "localhost"}  # 브라우저는 80 포트를 Host 에 안 적어요
    host = str(headers.get("Host") or "").strip().lower()
    if host not in allowed_hosts:
        return False
    if str(headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
        return False
    origin = str(headers.get("Origin") or "").strip().lower()
    if origin and origin not in {f"http://{h}" for h in allowed_hosts}:
        return False
    return True


class _GuiServer(ThreadingHTTPServer):
    # Windows 에서 SO_REUSEADDR 는 이미 쓰이는 포트에 겹쳐 열리게 해요 — 꺼 둬요.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True
    # 화면을 열 때 글꼴·그림·소리를 한꺼번에 불러요. 기본값 5로는 넘친 연결이 거절돼 글꼴과 그림이 빠져요.
    request_queue_size = 128
    job: _JobState
    live: live_settings.LiveLink

    def server_close(self) -> None:
        if hasattr(self, "live"):
            self.live.close()
        super().server_close()


def _render_missing_preview_html(label: str, rel_path: str) -> bytes:
    safe_label = html.escape(label)
    safe_path = html.escape(rel_path)
    body = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{safe_label}</title>
<!--look--></head><body class="app"><main class="tq-main"><section class="win"><div class="win-head"><h2>{safe_label}</h2><span class="stripes"></span></div>
<div class="win-body stack"><p>아직 준비되지 않았어요. <code>{safe_path}</code> 파일이 생기면 여기서 볼 수 있어요.</p>
<div class="acts"><a class="btn" href="/">모드 설정으로 돌아가기</a></div></div></section></main></body></html>"""
    return look.render(body, mod_manager.MOD_BACKUPS_DIR).encode("utf-8")


def _safe_resolve_static(rel_path: str) -> Path | None:
    cleaned = urllib.parse.unquote(rel_path).lstrip("/")
    if not cleaned or ".." in cleaned.split("/") or "\\" in cleaned:
        return None
    first = cleaned.split("/", 1)[0]
    if first not in ALLOWED_STATIC_ROOTS:
        return None
    root = MODS_DIR.resolve()
    try:
        cand = (root / cleaned).resolve()
        cand.relative_to(root)
    except (OSError, ValueError):  # 널 문자가 든 경로 · 폴더 밖
        return None
    if cand.suffix.lower() not in ALLOWED_STATIC_SUFFIXES:
        return None
    if cand.is_file():
        return cand
    return None


class _StatusCache:
    """`get_status` 는 백업 수백 MB 를 SHA-256 으로 다시 읽어요 — 몇 초 동안은 같은 답을 돌려줘요."""

    def __init__(self, game_dir: Path | None) -> None:
        self.game_dir = game_dir  # 화면에서 폴더를 알려 주면 바뀌어요
        self._lock = threading.Lock()
        self._value: dict[str, Any] | None = None
        self._at = 0.0

    def choose(self, found: Path) -> None:
        """읽을 수 있는 게임인지 확인하고 예전 설정까지 옮긴 뒤 선택을 바꿔요."""
        with self._lock:
            status = mod_manager.get_status(game_dir=found)
            if not status.get("game_found") and not status.get("interrupted"):
                raise ValueError("게임 상태를 확인하지 못했어요. 폴더를 다시 확인해 주세요.")
            if not status.get("touqi_running") and not status.get("touqi_running_error") and status.get("steam_build_ok") is not False:
                mod_manager.adopt_old_state(game_dir=found)
            self.game_dir = found
            self._value = None
            self._at = 0.0

    def get(self, fresh: bool = False, working: bool = False) -> dict[str, Any]:
        with self._lock:
            if working and self._value is not None:  # 게임 파일을 바꾸는 동안에는 같은 파일을 열지 않아요(윈도우에서 서로 막혀요)
                return self._value
            now = time.monotonic()
            if fresh or self._value is None or now - self._at > STATUS_CACHE_SEC:
                self._value = mod_manager.get_status(game_dir=self.game_dir)
                self._at = time.monotonic()
            return self._value


def _install_patch(name_mode: str, game_dir: Path | None, log: Any) -> dict[str, Any]:
    """한국어 패치 설치기를 그대로 불러요. 글은 진행 기록으로 옮겨요."""
    script = mod_manager.ko_patch.tools_dir(mod_manager.TOUQI_DIR) / "install.py"
    if not script.is_file():
        raise FileNotFoundError("설치기를 찾지 못했어요. 압축을 푼 폴더 안의 파일을 옮기거나 지우지 않았는지 봐 주세요.")
    cmd = [sys.executable, "-B", "-X", "utf8", str(script), "--yes", "--no-update", "--name-mode", name_mode]
    if game_dir is not None:
        cmd += ["--game-dir", str(game_dir)]
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    # 까만 창을 함께 써요. 창에서 Ctrl+C 를 누르면 설치기도 스스로 되돌리고 끝나요
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=str(script.parent))
    cancelled: BaseException | None = None
    lines: list[str] = []
    assert proc.stdout is not None
    for raw in proc.stdout:
        lines.append(raw.decode("utf-8", errors="replace").rstrip())
        try:
            log(lines[-1])
        except JobCancelled as exc:
            cancelled = exc  # 되돌리기가 끝날 때까지 기다렸다가 알려요
    code = proc.wait()
    if cancelled is not None and code != 0:  # 멈추라고 했어도 끝까지 깔렸으면 깔린 거예요
        raise cancelled
    if code != 0:
        told = [line for line in lines if line.startswith(("[오류]", "[중단]", "오류"))]
        raise RuntimeError((told or [line for line in lines if line] or ["설치하지 못했어요."])[-1].removeprefix("[오류]").strip())
    return {"installed": True, "name_mode": name_mode}


def _open_steam_game() -> None:
    os.startfile("steam://rungameid/3686930")  # type: ignore[attr-defined]  # Steam 이 게임을 켜요


class _Companion:
    """컴패니언은 처음 누를 때 이 창 안에서 켜요. 까만 창을 하나 더 열지 않아요."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._server: Any = None
        self._module: Any = None

    def url(self, game_dir: Path | None) -> str:
        with self._lock:
            if self._module is None:
                spec = importlib.util.spec_from_file_location("touqi_companion_server", MODS_DIR / "companion" / "server.py")
                assert spec is not None and spec.loader is not None
                mod = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = mod
                spec.loader.exec_module(mod)
                os.environ.setdefault("COMPANION_QUIET", "1")
                self._module = mod
            mod = self._module
            problem = mod._touqi_dir_problem(mod_manager.TOUQI_DIR)
            if problem:
                raise ValueError(problem)
            try:
                mod.ensure_companion_data(touqi_dir=mod_manager.TOUQI_DIR, steam_dir=game_dir)
            except FileNotFoundError as exc:
                raise ValueError("컴패니언이 읽을 게임 파일을 못 찾았어요. 한국어 패치를 먼저 깔아 주세요.") from exc
            if self._server is None:
                # 늘 같은 주소로 열어야 브라우저에 적어 둔 보기 설정이 다음에도 남아요(쓰는 중이면 옆 번호)
                server = mod.create_server(touqi_dir=mod_manager.TOUQI_DIR, steam_dir=game_dir)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                self._server = server
            else:
                # 창을 다시 열 때 폴더와 설치 상태를 새로 읽고, 주소와 보기 설정은 유지해요.
                self._server.resolver = mod.AssetResolver(
                    touqi_dir=mod_manager.TOUQI_DIR, steam_data_dir=game_dir, data_dir=self._server.data_dir
                )
            return f"http://127.0.0.1:{int(self._server.server_address[1])}/"


def _blocked_action(status: dict[str, Any], path: str) -> str:
    if path == "/api/companion":
        return "끊긴 작업을 먼저 고쳐 주세요." if status.get("interrupted") else ""
    if status.get("touqi_running_error"):
        return "실행 상태를 읽지 못했어요. 게임을 닫고 다시 확인해 주세요."
    if status.get("touqi_running"):
        return "게임이 켜져 있어요. 게임을 닫고 다시 확인해 주세요."
    if status.get("steam_build_ok") is False and path != "/api/play":
        return "게임이 새 판이에요. 호환되는 한국어 패치로 바꾼 뒤 다시 해 주세요."
    if status.get("interrupted") and path != "/api/repair":
        return "끊긴 작업이 있어요. 먼저 고치기를 눌러 주세요."
    return ""


def make_handler(job: _JobState, default_game_dir: Path | None) -> type[BaseHTTPRequestHandler]:
    status_cache = _StatusCache(default_game_dir)
    companion = _Companion()
    window = game_window.GameWindow()
    # 컴패니언 자료 준비와 폴더 변경도 게임 파일을 쓰는 작업과 동시에 시작하지 않아요.
    action_lock = threading.Lock()
    # A status scan can take seconds. Pairing touches no game files and must
    # not compete with that scan. Reserve both locks before starting a write
    # so the live.active check and job.start are atomic with respect to open.
    pairing_lock = threading.Lock()
    allowed_during_link = ("/api/game-window", "/api/companion")

    def run_job(kind: str, code: str, work: Any) -> bool:
        """뒤에서 한 가지 일만 돌려요. 이미 도는 일이 있으면 False."""
        if not job.start(kind, code):
            return False

        def worker() -> None:
            try:
                job.finish_ok(work())
            except BaseException as exc:
                job.finish_err(_describe_error(exc))

        threading.Thread(target=worker, daemon=True).start()
        return True

    class ModGuiHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # 터미널 소음 최소화
            pass

        def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")  # 다른 웹페이지가 이 화면을 몰래 끼워 넣고 누르게 하지 못해요
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                # 브라우저가 먼저 끊은 것 — 할 일이 없어요.
                pass

        def _send_json(self, status: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0 or length > 1024 * 1024:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not _is_local_request(self.headers, int(self.server.server_address[1])):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "이 PC 의 모드 설정 화면에서 보낸 요청만 받아요."})
                return

            if path == "/" or path == "/index.html":
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", _page().encode("utf-8"))
                return

            if path in ("/paper.woff2", "/title-han.woff2", "/clock.woff2"):
                self._send_bytes(HTTPStatus.OK, "font/woff2", (GUI_DIR / path[1:]).read_bytes())
                return

            if path == "/api/status":
                try:
                    with action_lock:
                        current = status_cache.get(working=job.running, fresh=not job.running and (job.just_finished() or parsed.query == "fresh=1"))
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "게임 상태를 읽지 못했어요. 잠시 후 다시 확인해 주세요."})
                    return
                self._send_json(HTTPStatus.OK, current)
                return

            if path == "/api/look":
                self._send_json(HTTPStatus.OK, look.read(mod_manager.MOD_BACKUPS_DIR, "gui"))
                return

            made = look.asset(path)
            if made is not None:
                self._send_bytes(HTTPStatus.OK, *made)
                return

            if path == "/api/job":
                self._send_json(HTTPStatus.OK, job.snapshot())
                return

            if path == "/preview/skins":
                if (MODS_DIR / "skins" / "preview.html").is_file():
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/files/skins/preview.html")
                    self.end_headers()
                else:
                    self._send_bytes(
                        HTTPStatus.OK,
                        "text/html; charset=utf-8",
                        _render_missing_preview_html("스킨 미리보기", "skins/preview.html"),
                    )
                return

            if path.startswith("/files/"):
                fp = _safe_resolve_static(path[len("/files/") :])
                if fp is None:
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", "파일을 찾지 못했어요.".encode("utf-8"))
                    return
                ctype, _ = mimetypes.guess_type(str(fp))
                if not ctype:
                    ctype = "application/octet-stream"
                if ctype.startswith("text/") or ctype == "application/javascript":
                    ctype += "; charset=utf-8"
                self._send_bytes(HTTPStatus.OK, ctype, fp.read_bytes())
                return

            self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain; charset=utf-8", "페이지를 찾지 못했어요.".encode("utf-8"))

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not _is_local_request(self.headers, int(self.server.server_address[1])):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "이 PC 의 모드 설정 화면에서 보낸 요청만 받아요."})
                return
            ctype = str(self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if path == "/api/font" and ctype == "application/octet-stream":
                self._take_font()
                return
            if ctype != "application/json":
                self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "요청 형식이 올바르지 않아요."})
                return
            try:
                body = self._read_json_body()
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"요청 형식이 올바르지 않아요: {exc}"})
                return

            if path == "/api/look":
                self._send_json(HTTPStatus.OK, look.save(mod_manager.MOD_BACKUPS_DIR, body, "gui"))
                return

            if path == "/api/live":
                # LiveLink serializes requests and checks ownership internally.
                # Only open can create a new link.
                locks = (pairing_lock,) if body.get("action") == "open" else ()
            elif path in allowed_during_link:
                locks = (action_lock,)
            else:
                locks = (action_lock, pairing_lock)
            with ExitStack() as held:
                for lock in locks:
                    if not lock.acquire(blocking=False):
                        self._send_json(HTTPStatus.CONFLICT, {"error": "지금 하는 일이 끝나면 눌러 주세요."})
                        return
                    held.callback(lock.release)
                if job.running:
                    self._send_json(HTTPStatus.CONFLICT, {"error": "지금 하는 일이 끝나면 눌러 주세요."})
                    return
                self._action(path, body)

        def _take_font(self) -> None:
            """「내 글꼴 넣기」. 글꼴인지 보고 이 PC 의 백업 폴더에만 둬요."""
            size = int(self.headers.get("Content-Length") or "0")
            if not 0 < size <= screen_font.MOST:
                self.close_connection = True
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "글꼴 파일은 40MB 까지 넣을 수 있어요."})
                return
            data = self.rfile.read(size)
            if not action_lock.acquire(blocking=False):
                self._send_json(HTTPStatus.CONFLICT, {"error": "지금 하는 일이 끝나면 눌러 주세요."})
                return
            try:
                if job.running:
                    self._send_json(HTTPStatus.CONFLICT, {"error": "지금 하는 일이 끝나면 눌러 주세요."})
                    return
                name = urllib.parse.unquote(str(self.headers.get("X-Font-Name") or ""))
                self._send_json(HTTPStatus.OK, screen_font.save_own(mod_manager.MOD_BACKUPS_DIR, data, name))
            except (OSError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": _describe_error(exc)})
            finally:
                action_lock.release()

        def _action(self, path: str, body: dict[str, Any]) -> None:
            live = self.server.live
            if path == "/api/live":
                # 일반 상태 조회와 다르게, 이 창에서 시작한 같은 출처의 JSON 요청만 받아요.
                host = self.headers.get("Host", "")
                if (self.headers.get_all("Origin") != ["http://" + host]
                        or self.headers.get_all("Host") != [host]
                        or self.headers.get_all("Sec-Fetch-Site", ["same-origin"]) != ["same-origin"]):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "이 설정 창에서 직접 연결해 주세요."})
                    return
                try:
                    data = live.browser(body)
                except live_settings.LinkError as exc:
                    self._send_json(HTTPStatus.CONFLICT, {"error": str(exc), "refresh": exc.refresh, "retry": exc.retry})
                else:
                    self._send_json(HTTPStatus.OK, data)
                return
            if live.active and path not in allowed_during_link:
                self._send_json(HTTPStatus.CONFLICT, {"error": "먼저 게임과 연결한 설정 창을 닫아 주세요."})
                return
            if path == "/api/game-window":
                # 창 번호나 실행 파일은 요청에서 받지 않아요. 설정에서 확인한 두칠만 찾아요.
                try:
                    found = mod_manager.discover_steam_game_dir(status_cache.game_dir)
                    if not found or not mod_manager._has_game_data(found) or not (found / "Touqi.exe").is_file():
                        raise game_window.WindowUnavailable("먼저 두칠 게임 폴더를 골라 주세요.")
                    result = window.change(found, body)
                except (ValueError, game_window.WindowUnavailable) as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                except (OSError, AttributeError):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "게임 창을 조절하지 못했어요. 창 모드에서 다시 눌러 주세요."})
                else:
                    self._send_json(HTTPStatus.OK, result)
                return
            if path == "/api/game-dir":
                raw = str(body.get("path") or "").strip().strip('"').strip()
                try:
                    found = mod_manager.discover_steam_game_dir(raw) if raw else None
                    if found is None or not mod_manager._has_game_data(found):
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "그 폴더에는 게임이 없어요. Asset 폴더가 들어 있는 폴더의 주소를 붙여 넣어 주세요."})
                        return
                    status_cache.choose(found)
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "이 폴더의 게임 상태를 읽지 못했어요. 이전 폴더를 유지해요."})
                    return
                self._send_json(HTTPStatus.OK, {"game_dir": str(found)})
                return

            if path == "/api/restore" and str(body.get("target") or "").strip().lower() not in ("ko", "original"):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "되돌릴 곳은 ko 또는 original 이어야 해요."})
                return
            if path in ("/api/play", "/api/companion", "/api/repair", "/api/apply", "/api/restore", "/api/install"):
                try:
                    current = status_cache.get(fresh=True)
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "게임 상태를 읽지 못해 시작하지 않았어요. 다시 확인해 주세요."})
                    return
                blocked = _blocked_action(current, path)
                if blocked:
                    self._send_json(HTTPStatus.CONFLICT, {"error": blocked})
                    return

            if path in ("/api/play", "/api/companion"):
                try:
                    if path == "/api/play":
                        _open_steam_game()
                        self._send_json(HTTPStatus.OK, {"started": True})
                    else:
                        self._send_json(HTTPStatus.OK, {"url": companion.url(status_cache.game_dir)})
                except Exception as exc:
                    what = "Steam 을 열지 못했어요. Steam 에서 직접 켜 주세요" if path == "/api/play" else "컴패니언을 열지 못했어요"
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{what}: {_describe_error(exc)}"})
                return

            name_mode = str(body.get("name_mode") or "hanja")
            if name_mode not in mod_manager.VALID_NAME_MODES:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "모르는 이름 표기예요."})
                return

            if path in ("/api/apply", "/api/preview"):
                dry_run = (path == "/api/preview") or bool(body.get("dry_run", False))
                kind, code = ("미리 검사" if dry_run else "모드 적용"), "apply"

                def work() -> dict[str, Any]:
                    return mod_manager.apply_mods(
                        game_dir=status_cache.game_dir,
                        theme=str(body.get("theme") or mod_manager.DEFAULT_THEME),
                        replace_eyes=bool(body.get("replace_eyes", False)),
                        horror_calm=str(body.get("horror_calm") or "off"),
                        calm_events=str(body.get("calm_events") or "off"),
                        timeout_mult=float(body.get("timeout_mult", 1.0)),
                        caution_hints=bool(body.get("caution_hints", False)),
                        puzzle_moves=bool(body.get("puzzle_moves", False)),
                        font_preset=str(body.get("font_preset") or "pixel"),
                        screen_font=str(body.get("screen_font") or "malgun"),
                        name_mode=name_mode,
                        text_outline=body.get("text_outline", "standard"),
                        cute_audio=str(body.get("cute_audio") or "off"),
                        ingame_menu=bool(body.get("ingame_menu", True)),
                        keep_ingame=tuple(str(k) for k in body.get("keep_ingame") or ()),
                        dry_run=dry_run,
                        log=job.append_log,
                    )
            elif path == "/api/restore":
                target = str(body.get("target") or "").strip().lower()
                kind, code = ("모드 빼기" if target == "ko" else "원작으로 되돌리기"), f"restore-{target}"

                def work() -> dict[str, Any]:
                    return mod_manager.restore_mods(
                        target=target,
                        game_dir=status_cache.game_dir,
                        name_mode=body.get("name_mode"),
                        dry_run=bool(body.get("dry_run", False)),
                        log=job.append_log,
                    )
            elif path == "/api/install":
                kind, code = "한국어 패치 설치", "install"

                def work() -> dict[str, Any]:
                    return _install_patch(name_mode, status_cache.game_dir, job.append_log)
            elif path == "/api/packages":
                kind, code = "부품 받기", "packages"

                def work() -> dict[str, Any]:
                    return mod_manager.get_packages(job.append_log)
            elif path == "/api/repair":
                kind, code = "고치기", "repair"

                def work() -> dict[str, Any]:
                    if current.get("interrupted") == "install":  # 설치가 끊긴 것은 설치기가 처음부터 깨끗하게 깔아요
                        mode = name_mode if body.get("name_mode") else str(current.get("default_name_mode") or "hanja")
                        return _install_patch(mode, status_cache.game_dir, job.append_log)
                    return mod_manager.repair_mods(game_dir=status_cache.game_dir, log=job.append_log)
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "알 수 없는 요청 경로예요."})
                return
            if not run_job(kind, code, work):
                self._send_json(HTTPStatus.CONFLICT, {"error": "이미 다른 일을 하고 있어요. 잠시만 기다려 주세요."})
                return
            self._send_json(HTTPStatus.ACCEPTED, {"started": True, "kind": kind})

    return ModGuiHandler


def create_server(port: int = 0, game_dir: Path | None = None) -> tuple[_GuiServer, str]:
    job = _JobState()
    handler = make_handler(job, game_dir)
    server = _GuiServer(("127.0.0.1", port), handler)
    server.job = job
    server.live = live_settings.LiveLink()
    actual_port = int(server.server_address[1])
    url = f"http://127.0.0.1:{actual_port}/"
    return server, url


def _finish_running_job(job: _JobState) -> None:
    """도는 작업을 멈추게 하고 되돌리기까지 끝난 뒤 돌아옵니다(그냥 닫으면 파일이 반만 바뀐 채 남아요)."""
    if not job.request_cancel():
        return
    print("\n[안내] 작업을 멈추고 이전 상태로 되돌리고 있어요. 끝나면 저절로 닫히니 창을 닫지 말아 주세요.")
    while job.running:
        try:
            time.sleep(0.1)
        except KeyboardInterrupt:
            print("[안내] 아직 되돌리는 중이에요. 잠시만 기다려 주세요.")
    logs = job.snapshot()["logs"]
    start = next((i for i, line in enumerate(logs) if line.startswith("[경고]")), len(logs) - 1)
    print("\n".join(logs[start:]))  # 무엇을 되돌렸는지 · 못 되돌렸는지 그대로 보여 줘요


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="《두칠(頭七)》 모드 설정 로컬 웹 UI")
    parser.add_argument("--port", type=int, default=0, help="바인딩 포트 (기본 0 = 빈 포트 자동 배정)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저 자동 열기 끄기")
    parser.add_argument("--game-dir", type=Path, default=None, help="Steam 게임 폴더 직접 지정")
    args = parser.parse_args(argv)

    mod_manager.adopt_old_state(game_dir=args.game_dir)
    server, url = create_server(port=args.port, game_dir=args.game_dir)
    print(f"[모드 설정] 로컬 서버가 열렸어요: {url}")
    print("[안내] 설정을 마치면 이 창을 닫거나 Ctrl+C를 눌러 종료할 수 있어요.")
    if not args.no_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _finish_running_job(server.job)
        print("\n[안내] 모드 설정 서버를 종료해요.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
