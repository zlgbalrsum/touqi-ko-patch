"""PC에서 실행 중인 두칠 창의 크기만 바꿔요. 설정 파일이나 저장 자료는 쓰지 않아요."""

from __future__ import annotations

import ctypes as ct
import sys
import time
from contextlib import contextmanager
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    def near(self, other: Rect) -> bool:
        # 창틀을 다른 배율로 바꿀 때 양 끝에서 한 화소씩 반올림할 수 있어요.
        return (abs(self.x - other.x) <= 2 and abs(self.y - other.y) <= 2
                and abs(self.width - other.width) <= 2 and abs(self.height - other.height) <= 2)


@dataclass(frozen=True)
class Frame:
    handle: int
    pid: int
    outer: Rect
    client: tuple[int, int]
    room: Rect

    def belongs_to(self, other: Frame | None) -> bool:
        return other is not None and self.handle == other.handle and self.pid == other.pid


class WindowUnavailable(Exception):
    """상태를 바꿔야 크기를 조절할 수 있을 때 화면에 안내해요."""


def valid_request(body: dict[str, Any]) -> bool:
    if not isinstance(body, dict):
        return False
    if body == {"action": "read"} or body == {"action": "restore"}:
        return True
    if body.keys() != {"action", "aspect", "width", "height"} or type(body["aspect"]) is not bool:
        return False
    w, h = body["width"], body["height"]
    return (body["action"] in ("apply", "fit") and type(w) is int and type(h) is int
            and 320 <= w <= 7680 and 180 <= h <= 7680)


def place(frame: Frame, request: dict[str, Any], original: Frame | None = None) -> Rect:
    """게임 그림 960×540을 기준으로 삼아요. 비율을 맞출 때는 16×9 단위로 내려 잡아요."""
    room, old = frame.room, frame.outer
    dx, dy = old.width - frame.client[0], old.height - frame.client[1]
    if not (0 <= dx <= 256 and 0 <= dy <= 384):
        raise WindowUnavailable("창 테두리 크기를 확인할 수 없어요. 잠시 뒤 다시 눌러 주세요.")
    max_w, max_h = room.width - dx, room.height - dy
    if max_w < 320 or max_h < 180:
        raise WindowUnavailable("화면에 게임을 놓을 자리가 부족해요.")
    if request["action"] == "restore":
        if not frame.belongs_to(original):
            raise WindowUnavailable("이번에 연 게임에서 바꾼 크기가 없어요.")
        width, height = original.client
        x, y = original.outer.x, original.outer.y
        if width > max_w or height > max_h:
            scale = min(max_w / width, max_h / height)
            width, height = round(width * scale), round(height * scale)
    else:
        width, height = max_w, max_h
        if request["action"] != "fit":
            width, height = min(width, request["width"]), min(height, request["height"])
        if request["aspect"]:
            unit = min(width // 16, height // 9)
            width, height = 16 * unit, 9 * unit
        x = old.x + (old.width - width - dx) // 2
        y = old.y + (old.height - height - dy) // 2
    w, h = width + dx, height + dy
    if request["action"] == "restore" and original is not None and room == original.room:
        # 150% 배율에서 창틀이 58↔59px로 바뀌어도 되돌릴 때 반올림을 더하지 않아요.
        old_w, old_h = original.outer.width, original.outer.height
        if (old_w <= room.width and old_h <= room.height and abs(old_w - w) <= 2 and abs(old_h - h) <= 2):
            w, h = old_w, old_h
    return Rect(max(room.x, min(room.x + room.width - w, x)),
                max(room.y, min(room.y + room.height - h, y)), w, h)


class Monitor(ct.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


class WindowInfo(ct.Structure):
    # 두 사각형 모두 화면 기준이에요. 호출 스레드의 배율이 같을 때 한 번에 받아요.
    _fields_ = [("cbSize", wt.DWORD), ("outer", wt.RECT), ("client", wt.RECT),
                ("style", wt.DWORD), ("extra", wt.DWORD), ("status", wt.DWORD),
                ("cx", wt.UINT), ("cy", wt.UINT), ("kind", wt.WORD), ("version", wt.WORD)]


# The Korean input indicator creates two visible, ownerless popups on the
# game's PID. Neither can be activated. Never count or resize these overlays.
_AUXILIARY_STYLES = 0x00000080 | 0x08000000  # WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE


class Desktop:
    """Windows의 물리 화소 단위로 창틀과 작업 영역을 한꺼번에 재요."""

    def __init__(self, executable: Path) -> None:
        if sys.platform != "win32":
            raise WindowUnavailable("게임 창 조절은 Windows PC에서 쓸 수 있어요.")
        self.exe = executable
        u, k = ct.WinDLL("user32", use_last_error=True), ct.WinDLL("kernel32", use_last_error=True)
        self.user, self.kernel = u, k
        self.enum_proc = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        for function, result, args in (
            (u.SetThreadDpiAwarenessContext, wt.HANDLE, [wt.HANDLE]),
            (u.EnumWindows, wt.BOOL, [self.enum_proc, wt.LPARAM]),
            (u.GetWindowThreadProcessId, wt.DWORD, [wt.HWND, ct.POINTER(wt.DWORD)]),
            (u.GetWindow, wt.HWND, [wt.HWND, wt.UINT]),
            (u.GetWindowInfo, wt.BOOL, [wt.HWND, ct.POINTER(WindowInfo)]),
            (u.IsWindowVisible, wt.BOOL, [wt.HWND]),
            (u.IsIconic, wt.BOOL, [wt.HWND]),
            (u.IsZoomed, wt.BOOL, [wt.HWND]),
            (u.MonitorFromWindow, wt.HANDLE, [wt.HWND, wt.DWORD]),
            (u.GetMonitorInfoW, wt.BOOL, [wt.HANDLE, ct.POINTER(Monitor)]),
            (u.SetWindowPos, wt.BOOL, [wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT]),
            (k.OpenProcess, wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
            (k.QueryFullProcessImageNameW, wt.BOOL, [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]),
            (k.CloseHandle, wt.BOOL, [wt.HANDLE]),
        ):
            function.restype, function.argtypes = result, args

    @contextmanager
    def physical_pixels(self):
        previous = self.user.SetThreadDpiAwarenessContext(-4)  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        if not previous:
            raise ct.WinError(ct.get_last_error())
        try:
            yield
        finally:
            self.user.SetThreadDpiAwarenessContext(previous)

    def game_pid(self, handle: int) -> int | None:
        pid = wt.DWORD()
        u, k = self.user, self.kernel
        if not u.IsWindowVisible(handle) or u.GetWindow(handle, 4):  # GW_OWNER
            return None
        if not u.GetWindowThreadProcessId(handle, ct.byref(pid)):
            return None
        process = k.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return None
        try:
            path = ct.create_unicode_buffer(32768)
            n = wt.DWORD(len(path))
            if k.QueryFullProcessImageNameW(process, 0, path, ct.byref(n)):
                image = Path(path.value)
                if image.name.casefold() == self.exe.name.casefold():
                    try:
                        # 설치 경로가 정션·가상 드라이브여도 같은 파일임을 확인해요.
                        if image == self.exe or image.samefile(self.exe):
                            return pid.value
                    except OSError:
                        return None
        finally:
            k.CloseHandle(process)
        return None

    def find(self) -> Frame:
        found = []

        def collect(handle: int, _: int) -> bool:
            pid = self.game_pid(handle)
            if pid:
                info = WindowInfo(cbSize=ct.sizeof(WindowInfo))
                if (self.user.GetWindowInfo(handle, ct.byref(info)) and not info.extra & _AUXILIARY_STYLES
                        and (self.user.IsIconic(handle) or
                             (info.client.right > info.client.left and info.client.bottom > info.client.top))):
                    found.append((handle, pid))
            return True
        if not self.user.EnumWindows(self.enum_proc(collect), 0):
            raise ct.WinError(ct.get_last_error())
        if not found:
            raise WindowUnavailable("두칠을 창 모드로 연 뒤 다시 눌러 주세요.")
        if len(found) != 1:
            raise WindowUnavailable("두칠 창이 여러 개예요. 게임 창 하나만 열어 주세요.")
        return self.measure(*found[0])

    def measure(self, handle: int, pid: int) -> Frame:
        u = self.user
        if self.game_pid(handle) != pid:
            raise WindowUnavailable("게임 창이 바뀌었어요. 다시 확인해 주세요.")
        if u.IsIconic(handle) or u.IsZoomed(handle):
            raise WindowUnavailable("게임 창을 이전 크기로 돌린 뒤 다시 눌러 주세요.")
        info, monitor = WindowInfo(cbSize=ct.sizeof(WindowInfo)), Monitor(cbSize=ct.sizeof(Monitor))
        if not (u.GetWindowInfo(handle, ct.byref(info))
                and u.GetMonitorInfoW(u.MonitorFromWindow(handle, 2), ct.byref(monitor))):
            raise ct.WinError(ct.get_last_error())

        def box(r: wt.RECT) -> Rect:
            return Rect(r.left, r.top, r.right - r.left, r.bottom - r.top)
        outer, inner = box(info.outer), box(info.client)
        if outer.near(box(monitor.monitor)) and (info.style & 0x00C00000) != 0x00C00000:
            raise WindowUnavailable("게임에서 전체 화면을 끄고 다시 눌러 주세요.")
        if inner.width < 1 or inner.height < 1:
            raise WindowUnavailable("게임 화면이 열릴 때까지 기다려 주세요.")
        return Frame(handle, pid, outer, (inner.width, inner.height), box(monitor.work))

    def apply(self, frame: Frame, target: Rect) -> Frame:
        current = self.measure(frame.handle, frame.pid)
        if current != frame:
            raise WindowUnavailable("게임 창이 움직였어요. 놓은 뒤 다시 눌러 주세요.")
        # 다른 앱에 초점을 옮기지 않고, 게임이 바쁜 동안 설정 화면이 멎지 않게 해요.
        if not self.user.SetWindowPos(frame.handle, None, target.x, target.y, target.width, target.height,
                                      0x0004 | 0x0010 | 0x4000):  # NOZORDER | NOACTIVATE | ASYNCWINDOWPOS
            raise ct.WinError(ct.get_last_error())
        for _ in range(15):
            time.sleep(.02)
            current = self.measure(frame.handle, frame.pid)
            if current.outer != frame.outer and current.outer.near(target):
                break
        return current


class GameWindow:
    """되돌릴 크기는 같은 설정 서버 안에서 같은 게임 창에만 기억해요."""

    def __init__(self):
        self.original: Frame | None = None
        self.waiting: tuple[Frame, Rect, float] | None = None

    def change(self, game_dir: Path, body: dict[str, Any]) -> dict[str, Any]:
        if not valid_request(body):
            raise ValueError("가로·세로 크기와 비율 선택을 확인해 주세요.")
        desktop = Desktop(game_dir / "Touqi.exe")
        with desktop.physical_pixels():
            frame = desktop.find()
            if self.waiting:
                before, target, until = self.waiting
                if (frame.belongs_to(before) and frame.outer != before.outer
                        and frame.outer.near(target) and time.monotonic() <= until):
                    self.original = before
                if frame.outer != before.outer or time.monotonic() > until or body["action"] != "read":
                    self.waiting = None
            limited = pending = clipped = rounded = False
            if body["action"] != "read":
                target = place(frame, body, self.original)
                if body["action"] == "apply":
                    clipped = (body["width"] + frame.outer.width - frame.client[0] > frame.room.width or
                               body["height"] + frame.outer.height - frame.client[1] > frame.room.height)
                if target != frame.outer:
                    result = desktop.apply(frame, target)
                    pending = result.outer == frame.outer and not frame.outer.near(target)
                    if not frame.belongs_to(self.original):
                        if pending:
                            self.waiting = (frame, target, time.monotonic() + 5)
                        elif result.outer != frame.outer:
                            self.original = frame
                    # DPI를 직접 처리하지 않는 창은 150%에서 폭 1600을 1601로 올리기도 해요.
                    # 한두 화소 차이만 있을 때 한정해서 바로 아래의 16:9 크기를 시도해요.
                    if body.get("aspect") and not pending:
                        unit = (target.width - (frame.outer.width - frame.client[0])) // 16
                        for _ in range(6):
                            w, h = result.client
                            if w * 9 == h * 16 or not result.outer.near(target) or unit <= 20:
                                break
                            if abs(w - unit * 16) > 2 or abs(h - unit * 9) > 2:
                                break
                            unit -= 1
                            target = place(result, dict(action="apply", aspect=True, width=unit*16, height=unit*9))
                            result = desktop.apply(result, target)
                            rounded = True
                            if result.outer != frame.outer and not frame.belongs_to(self.original):
                                self.original = frame
                    limited = (not result.outer.near(target) or
                               (body.get("aspect") and result.client[0] * 9 != result.client[1] * 16))
                    # At fractional DPI the game can round both requested client
                    # dimensions even when there is no aspect-ratio constraint.
                    if body["action"] == "apply" and not body["aspect"] and not (pending or clipped or limited):
                        rounded = result.client != (body["width"], body["height"])
                    frame = result
                if body["action"] == "restore":
                    # 작은 모니터에서 원래 폭을 못 담으면 큰 화면으로 옮겨 다시 복구할 수 있어요.
                    clipped = frame.client != self.original.client
                    limited = limited or clipped
                    if not limited:
                        self.original = None
            return {"width": frame.client[0], "height": frame.client[1],
                    "restore": frame.belongs_to(self.original), "limited": bool(limited),
                    "clipped": clipped, "pending": pending, "rounded": rounded}
