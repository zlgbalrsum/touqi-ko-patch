"""두칠 자체 모드와 이 PC의 설정 창을 잇는 일시적인 연결.

두 창에서 직접 연동을 시작해야 해요. 모드가 허용한 선택값만 주고받고,
기존 설치기·파일·게임 저장 경로를 이 연결로 호출할 수 없어요.
"""

from __future__ import annotations

import json
import re
import socket
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

from ingame import settings

PORT = 28768
PREFIX = "/touqi-live/v1/"
MAX_URL = 12288
WINDOW_ID = re.compile(r"[0-9a-f]{24}")
READ_ONLY = {"theme", "paused"}
RESULTS = {"ok", "busy", "stale", "invalid", "failed"}
VIEWS = {"ready", "editing", "protected", "preview"}


class LinkError(Exception):
    """설정 창에만 알리는 실패예요."""

    refresh = False
    retry = False


class Changed(LinkError):
    """연결을 그대로 두고 최신 상태를 다시 읽어야 해요."""

    refresh = True


class Closing(LinkError):
    retry = True


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


def _number(value: object) -> bool:
    return type(value) is int and 0 <= value < 2 ** 31


def _allowed(opt: dict, value: object) -> bool:
    if opt["type"] == "bool":
        return type(value) is bool
    if opt["type"] == "range":
        return (type(value) is int and opt["min"] <= value <= opt["max"]
                and (value - opt["min"]) % opt["step"] == 0)
    return any(type(value) is type(v["value"]) and value == v["value"] for v in opt["values"])


def _unpack(packet, options):
    """선택지 전체 대신 이번에 고를 수 있는 위치만 확인해요. 옵션 순서에 기대지 않아요."""
    if not isinstance(packet, list) or len(packet) != 4:
        raise ValueError
    revision, view, values, availability = packet
    if (not isinstance(values, dict) or values.keys() != options.keys()
            or not isinstance(availability, list) or len(availability) != len(options)):
        raise ValueError
    keys, choices = [], {}
    for key, mask in zip(sorted(values), availability):
        if not _number(mask):
            raise ValueError
        if not mask:
            continue
        opt = options[key]
        if opt.get("ready") is False or opt["apply"] == "restart" or key in READ_ONLY:
            raise ValueError
        keys.append(key)
        if opt["type"] == "choice":
            group = opt["values"]
            if mask >> len(group):
                raise ValueError
            choices[key] = [v["value"] for i, v in enumerate(group) if mask & (1 << i)]
        elif mask != 1:
            raise ValueError
    return {"revision": revision, "view": view, "values": values, "available": keys, "choices": choices}


def _valid_state(raw: str, options: dict, *, compact: bool = False) -> dict:
    state = json.loads(raw, object_pairs_hook=_object)
    if compact:
        state = _unpack(state, options)
    if type(state) is not dict or state.keys() != {"revision", "view", "values", "available", "choices"}:
        raise ValueError
    if not _number(state["revision"]) or state["view"] not in VIEWS:
        raise ValueError
    values, keys, choices = state["values"], state["available"], state["choices"]
    if (not isinstance(values, dict) or values.keys() != options.keys()
            or not all(_allowed(options[k], v) for k, v in values.items())):
        raise ValueError
    if (not isinstance(keys, list) or not isinstance(choices, dict)
            or not all(isinstance(k, str) and k in options and k not in READ_ONLY
                       and options[k].get("ready") is not False and options[k]["apply"] != "restart" for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError
    for key, group in choices.items():
        opt = options.get(key)
        if (not opt or opt["type"] != "choice" or not isinstance(group, list)
                or len(group) > len(opt["values"]) or not all(_allowed(opt, v) for v in group)
                or any(item.get("ready") is False and item["value"] in group for item in opt["values"])
                or len(set(group)) != len(group)):
            raise ValueError
    if any(options[k]["type"] == "choice" and not choices.get(k) for k in keys):
        raise ValueError
    return state


def _schema():
    raw = settings.schema()
    options = {o["key"]: o for o in raw["options"]}
    display = []
    for k, opt in options.items():
        if k in READ_ONLY or opt.get("ready") is False:
            continue
        item = {f: opt[f] for f in ("key", "tab", "type", "label", "help", "apply", "min", "max", "step", "unit") if f in opt}
        if opt["type"] == "choice":
            item["values"] = [{"value": v["value"], "text": v["text"]} for v in opt["values"] if v.get("ready") is not False]
        display.append(item)
    return options, {"tabs": raw["tabs"], "options": display}


class _LocalServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(0.75)
        return conn, addr

    def handle_error(self, request, client_address):
        # 연결 번호, 주소와 선택값은 터미널이나 파일에 기록하지 않아요.
        pass


class _GameHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status: int, payload: dict):
        data = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def do_GET(self):
        local = "127.0.0.1"
        if (self.client_address[0] != local or self.headers.get_all("Host") != [f"{local}:{self.server.server_port}"]
                or any(h.lower().startswith("sec-fetch-") or h.lower() in {"origin", "referer", "transfer-encoding"}
                       for h in self.headers)):
            self._send(403, {})
            return
        try:
            if len(self.path) > MAX_URL or not self.path.startswith(PREFIX):
                raise ValueError
            url = urlsplit(self.path)
            if url.scheme or url.netloc or url.fragment:
                raise ValueError
            query = _object(parse_qsl(url.query, strict_parsing=True, keep_blank_values=True, max_num_fields=4))
            reply = self.server.link.game(url.path[len(PREFIX):], query)
        except (ValueError, TypeError, RecursionError):
            self._send(400, {})
        except LinkError:
            self._send(409, {})
        else:
            self._send(200, reply)


class LiveLink:
    """화면 한 개와 게임 한 개만 이어서 마지막으로 확인된 값에만 변경을 더해요."""

    def __init__(self, port=PORT, clock=time.monotonic):
        self._clock = clock
        self._port = port
        self._lock = threading.Lock()
        self._http = None
        self._thread = None
        self.options, self.schema = _schema()
        self._clear()

    def _clear(self):
        self.owner = self.session = self.server = ""
        self.approved = False
        self.ui_until = self.game_until = 0
        self.state = self.pending = self.result = None
        self._ack = None
        self.next_id = 1
        self.last_seq = 0
        self.last_ping = 0
        self.closing = False

    def _expire(self):
        if self.owner and self._clock() >= min(self.ui_until, self.game_until):
            self._clear()

    @property
    def active(self):
        with self._lock:
            self._expire()
            return bool(self.owner)

    def _start(self):
        if self._http is not None:
            return
        try:
            server = _LocalServer(("127.0.0.1", self._port), _GameHandler)
        except OSError:
            raise LinkError("다른 설정 창이 연결을 사용 중이에요. 먼저 연 창의 연결을 닫아 주세요.") from None
        self._http = server
        server.link = self
        server.timeout = 0.25
        self._thread = threading.Thread(target=self._serve, args=(server,), daemon=True)
        self._thread.start()

    def _serve(self, server):
        try:
            while True:
                with self._lock:
                    self._expire()
                    if not self.owner or self._http is not server:
                        server.server_close()
                        if self._http is server:
                            self._http = None
                        break
                server.handle_request()
        finally:
            with self._lock:
                server.server_close()
                if self._http is server:
                    self._http = None
                    self._clear()

    def close(self):
        with self._lock:
            self._clear()
            thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=1.2)

    def _queue(self, action: str, body: dict):
        self.pending = {"id": self.next_id, "action": action, "revision": self.state["revision"],
                        "patch": body.get("patch", {})}
        self.result = None
        self._ack = None
        self.next_id += 1

    def browser(self, body: dict) -> dict:
        owner, action, seq = body.get("window"), body.get("action"), body.get("seq")
        if (not isinstance(owner, str) or not WINDOW_ID.fullmatch(owner) or not _number(seq)
                or not isinstance(action, str) or seq < 1):
            raise LinkError("창을 확인할 수 없어요. 다시 연결해 주세요.")
        keys = {"action", "window", "seq"}
        if action == "read" and body.get("hidden") is True:
            keys.add("hidden")
        if action in {"preview", "commit", "cancel"}:
            keys.add("revision")
        if action in {"preview", "commit"}:
            keys.add("patch")
        if action == "approve":
            keys.add("link")
        if body.keys() != keys:
            raise LinkError("요청 형식이 맞지 않아요.")
        with self._lock:
            self._expire()
            if action == "open":
                if self.closing:
                    raise Closing("이전 연결을 닫고 있어요.")
                if self.owner and self.owner != owner:
                    raise LinkError("먼저 연 창에서 연결을 끊고 다시 시도해 주세요.")
                if not self.owner:
                    self._start()
                    self.owner, self.server = owner, uuid.uuid4().hex[:24]
                    self.game_until = self._clock() + 90
            if self.owner != owner:
                raise LinkError("게임 연결이 끝났어요. 다시 연결해 주세요.")
            if seq <= self.last_seq:
                raise LinkError("이미 처리한 요청이에요.")
            self.last_seq = seq
            if self.closing:
                raise LinkError("게임과 연결을 끊고 있어요.")
            # 게임 창이 앞에 오면 브라우저가 숨은 탭의 타이머를 초 단위로 늦춰요.
            # 직접 닫거나 게임의 응답이 끊기면 이 유예를 쓰지 않아요.
            self.ui_until = self._clock() + (25 if body.get("hidden") is True else 4)
            if action == "approve":
                if not self.session or self.approved or body["link"] != self.session[-6:]:
                    raise LinkError("게임에 표시된 번호를 다시 확인해 주세요.")
                self.approved = True
                self.game_until = self._clock() + 45
            elif action == "close":
                if self.state:
                    self.closing = True
                    if self.pending and self.pending["action"] == "commit":
                        self.ui_until = self._clock() + 5
                    else:
                        self.ui_until = self._clock() + 1.5
                        self._queue("disconnect", {})
                else:
                    self._clear()
                return {"closed": True}
            elif action in {"preview", "commit", "cancel"}:
                s = self.state
                if (not s or s["view"] not in {"ready", "preview"} or not _number(body["revision"])
                        or s["revision"] != body["revision"]
                        or any(cmd and cmd["action"] == "commit" for cmd in (self.pending, self._ack))):
                    raise Changed("게임 설정이 바뀌었어요. 최신 상태를 확인해 주세요.")
                if action != "cancel":
                    patch = body["patch"]
                    if (not isinstance(patch, dict) or not patch or not patch.keys() <= set(s["available"])
                            or any(not _allowed(self.options[k], val) or val not in s["choices"].get(k, [val])
                                   for k, val in patch.items())):
                        raise Changed("지금 쓸 수 없는 값이 있어요. 게임에 표시된 값을 확인해 주세요.")
                self._queue(action, body)
            elif action not in {"open", "read"}:
                raise LinkError("지원하지 않는 요청이에요.")
            waiting = self.pending or self._ack
            result = {"link": self.session[-6:], "approved": self.approved, "state": self.state,
                      "pending": waiting and waiting["action"], "result": self.result}
            if action == "open":
                result["schema"] = self.schema
            return result

    def game(self, action: str, q: dict) -> dict:
        session = q.get("session", "")
        if not WINDOW_ID.fullmatch(session):
            raise ValueError
        with self._lock:
            self._expire()
            if not self.owner or self.session and self.session != session:
                raise LinkError
            reply = {"v": 1, "session": session, "server": self.server}
            if action == "hello" and q.keys() in ({"session"}, {"session", "n"}):
                # n은 엔진이 앞선 답을 다시 쓰지 않게 바뀌는 번호예요. 차례를 가리지 않아요.
                if not re.fullmatch("[1-9][0-9]{0,9}", q.get("n", "1")):
                    raise ValueError
                if not self.session:
                    self.session = session
                    self.game_until = self._clock() + 45
                return {**reply, "approved": self.approved}
            if self.session != session or q.get("server") != self.server:
                raise LinkError
            if action == "bye" and q.keys() == {"session", "server"}:
                self._clear()
                return reply
            if not self.approved:
                raise LinkError
            if action == "poll" and q.keys() == {"session", "server", "n"}:
                # 최초 연결과 변경 직후에는 반드시 상태 원본을 받아요.
                if (not self.state or self._ack or not re.fullmatch("[1-9][0-9]{0,9}", q["n"])
                        or not _number(int(q["n"])) or int(q["n"]) <= self.last_ping):
                    raise ValueError
                self.last_ping = int(q["n"])
                self.game_until = self._clock() + 5
                return {**reply, **(self.pending or {"id": 0})}
            if action == "poll" and q.keys() in ({"session", "server", "state"}, {"session", "server", "compact"},
                                                 {"session", "server", "compact", "n"}):
                if not re.fullmatch("[1-9][0-9]{0,9}", q.get("n", "1")):
                    raise ValueError
                field = "compact" if "compact" in q else "state"
                state = _valid_state(q[field], self.options, compact=field == "compact")
                if self.state and self.state["revision"] > state["revision"]:
                    raise LinkError
                self.state = state
                if self._ack:
                    self.result, self._ack = self._ack, None
                self.game_until = self._clock() + 5
                return {**reply, **(self.pending or {"id": 0})}
            if action == "ack" and q.keys() == {"session", "server", "id", "result"}:
                if not q["id"].isdecimal() or q["result"] not in RESULTS:
                    raise ValueError
                number = int(q["id"])
                if self.pending and number == self.pending["id"]:
                    item, self.pending = self.pending, None
                    if item["action"] == "disconnect":
                        self._clear()
                    elif self.closing and item["action"] == "commit":
                        self._queue("disconnect", {})
                        self.ui_until = self._clock() + 1.5
                    else:
                        # 결과와 게임에서 다시 받은 값을 함께 표시해요.
                        self._ack = {"id": number, "action": item["action"], "code": q["result"]}
                return reply
            raise ValueError
