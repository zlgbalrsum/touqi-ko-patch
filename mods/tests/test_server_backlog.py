"""화면 하나가 연결을 한꺼번에 여러 개 열어도 로컬 서버가 거절하지 않는지 봐요."""

from __future__ import annotations

import socket
import sys
from pathlib import Path

MODS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODS))
import mod_gui  # noqa: E402


def _waiting(kind) -> int:
    """받는 쪽이 바빠 아직 accept 하지 못한 때를 흉내 내요."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Quiet(kind):
        __init__ = ThreadingHTTPServer.__init__

        def server_close(self) -> None:
            ThreadingHTTPServer.server_close(self)

    srv = Quiet(("127.0.0.1", 0), BaseHTTPRequestHandler)
    held = []
    try:
        for _ in range(40):
            conn = socket.socket()
            conn.settimeout(0.4)
            held.append(conn)
            try:
                conn.connect(srv.server_address)
            except OSError:
                return len(held) - 1
        return len(held)
    finally:
        for conn in held:
            conn.close()
        srv.server_close()


def test_page_burst_is_never_refused() -> None:
    assert _waiting(mod_gui._GuiServer) == 40, "모드 설정 창이 연결을 거절했어요."


if __name__ == "__main__":
    test_page_burst_is_never_refused()
    print("[PASS] 한꺼번에 온 연결 40개를 모두 받아요.")
