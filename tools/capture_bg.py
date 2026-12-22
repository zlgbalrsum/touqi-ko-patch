"""Touqi.exe 비활성 창 캡처 및 검은 화면(Vulkan) 진단 유틸리티.

안전 규칙:
- --allow-launch 플래그 없이는 실행 파일을 절대 띄우지 않습니다.
- --window-only 모드는 이미 실행 중인 창을 찾아 PID/종료 없이 캡처만 수행합니다.
- 종료 시 프로세스 이름이 아니라 정확한 PID로만 종료합니다.
- 외부 패키지 없이 Windows 표준 API(ctypes)와 zlib만으로 PNG를 저장합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import ctypes
from ctypes import wintypes
import json
import struct
import subprocess
import time
import zlib
from pathlib import Path

SW_SHOWNOACTIVATE = 4
STARTF_USESHOWWINDOW = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS = 0
BI_RGB = 0
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001
DWMWA_EXTENDED_FRAME_BOUNDS = 9
MAX_PATH = 260
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


def _setup_win32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(BITMAPINFO),
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int

    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
    kernel32.TerminateProcess.restype = wintypes.BOOL

    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    return user32, gdi32, kernel32, dwmapi


def _set_dpi_aware() -> None:
    try:
        ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        pass


def _list_pids_by_name(kernel32, exe_name: str) -> set[int]:
    target = exe_name.lower()
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == INVALID_HANDLE_VALUE or not snap:
        return set()
    pids: set[int] = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() == target:
                    pids.add(int(entry.th32ProcessID))
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return pids


def _get_hwnd_pid(user32, hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _get_window_title(user32, hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _get_window_rect(user32, dwmapi, hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    hr = dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
    )
    if hr == 0 and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
        return rect.left, rect.top, rect.right, rect.bottom
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def _find_window(
    user32,
    dwmapi,
    pids: set[int],
    title_hint: str = "",
    min_size: int = 120,
) -> tuple[int, int, str, tuple[int, int, int, int]] | None:
    if not pids:
        return None
    matches: list[tuple[int, int, int, str, tuple[int, int, int, int]]] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        pid = _get_hwnd_pid(user32, hwnd)
        if pid not in pids:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _get_window_title(user32, hwnd)
        if title_hint and title_hint.lower() not in title.lower():
            return True
        l, t, r, b = _get_window_rect(user32, dwmapi, hwnd)
        w, h = r - l, b - t
        if w >= min_size and h >= min_size:
            matches.append((w * h, int(hwnd), pid, title, (l, t, r, b)))
        return True

    user32.EnumWindows(enum_proc(cb), 0)
    if not matches:
        return None
    matches.sort(reverse=True)
    _, hwnd, pid, title, rect = matches[0]
    return hwnd, pid, title, rect


def _capture_print_window(user32, gdi32, hwnd: int, width: int, height: int) -> tuple[bool, bytes]:
    hdc_win = user32.GetWindowDC(hwnd)
    if not hdc_win:
        return False, b""
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_win, width, height)
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)
        ok = bool(user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT))
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        buf = (ctypes.c_ubyte * (width * height * 4))()
        lines = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        return ok and lines == height, bytes(buf)
    finally:
        if hdc_mem and old_obj:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(hwnd, hdc_win)


def _capture_visible_rect(user32, gdi32, rect: tuple[int, int, int, int]) -> tuple[str, bytes]:
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    try:
        import mss  # type: ignore

        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
            return "fallback-mss", bytes(shot.bgra)
    except Exception:
        pass

    hdc_scr = user32.GetDC(None)
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_scr)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_scr, width, height)
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)
        ok = bool(gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_scr, left, top, SRCCOPY | CAPTUREBLT))
        if not ok:
            return "fallback-bitblt-failed", b""
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        buf = (ctypes.c_ubyte * (width * height * 4))()
        lines = gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        return ("fallback-bitblt", bytes(buf)) if lines == height else ("fallback-bitblt-failed", b"")
    finally:
        if hdc_mem and old_obj:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_scr)


def _analyze_bgra(bgra: bytes, width: int, height: int, threshold: int, black_ratio: float) -> dict:
    total_px = width * height
    if not bgra or len(bgra) < total_px * 4:
        return {"non_black_ratio": 0.0, "mean_luma": 0.0, "is_black": True, "sampled_pixels": 0}
    step_px = max(1, total_px // 200_000)
    stride = step_px * 4
    mv = memoryview(bgra)
    non_black = 0
    luma_sum = 0.0
    sampled = 0
    for i in range(0, total_px * 4, stride):
        b = mv[i]
        g = mv[i + 1]
        r = mv[i + 2]
        if r > threshold or g > threshold or b > threshold:
            non_black += 1
        luma_sum += 0.299 * r + 0.587 * g + 0.114 * b
        sampled += 1
    ratio = non_black / max(1, sampled)
    mean_luma = luma_sum / max(1, sampled)
    is_black = ratio < black_ratio and mean_luma < 3.0
    return {
        "non_black_ratio": round(ratio, 6),
        "mean_luma": round(mean_luma, 3),
        "is_black": is_black,
        "sampled_pixels": sampled,
    }


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _write_png_from_bgra(path: Path, bgra: bytes, width: int, height: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = bytearray()
    row_bytes = width * 4
    mv = memoryview(bgra)
    for y in range(height):
        rows.append(0)  # PNG filter type 0 (None)
        row = mv[y * row_bytes : (y + 1) * row_bytes]
        rgb = bytearray(width * 3)
        rgb[0::3] = row[2::4]
        rgb[1::3] = row[1::4]
        rgb[2::3] = row[0::4]
        rows.extend(rgb)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=6)
    png = b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")
    path.write_bytes(png)


def _terminate_pid(kernel32, pid: int) -> bool:
    if pid <= 0:
        return False
    res = subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if res.returncode == 0:
        return True
    handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


def main() -> int:
    parser = argparse.ArgumentParser(description="Touqi.exe 창 캡처 및 Vulkan 검은 화면 진단")
    parser.add_argument("--exe", type=Path, default=None, help="실행할 Touqi.exe 경로")
    parser.add_argument("--out", type=Path, required=True, help="저장할 PNG 경로")
    parser.add_argument(
        "--allow-launch",
        action="store_true",
        help="명시적 실행 허용 플래그 (없으면 실행 파일을 띄우지 않음)",
    )
    parser.add_argument(
        "--window-only",
        action="store_true",
        help="이미 켜진 Touqi.exe 창을 찾아 실행/종료 없이 캡처만 수행",
    )
    parser.add_argument("--pid", type=int, default=None, help="--window-only에서 특정 PID 지정")
    parser.add_argument("--exe-name", type=str, default="Touqi.exe", help="탐색할 프로세스 이름")
    parser.add_argument("--title-hint", type=str, default="", help="창 제목 부분 일치 필터")
    parser.add_argument("--wait", type=float, default=5.0, help="창 감지 후 대기 시간(초)")
    parser.add_argument("--timeout", type=float, default=25.0, help="창 탐색 최대 대기 시간(초)")
    parser.add_argument("--no-kill", action="store_true", help="--allow-launch 후 프로세스를 종료하지 않음")
    parser.add_argument(
        "--fallback-visible",
        action="store_true",
        help="PrintWindow가 검은 화면일 때만 화면 영역 직접 캡처(mss/BitBlt) 허용",
    )
    parser.add_argument("--black-threshold", type=int, default=8)
    parser.add_argument("--black-ratio", type=float, default=0.01)
    args = parser.parse_args()

    if sys.platform != "win32":
        print(json.dumps({"error": "Windows 환경에서만 사용할 수 있습니다."}, ensure_ascii=False))
        return 2

    if args.window_only and args.allow_launch:
        print(json.dumps({"error": "--window-only와 --allow-launch는 함께 사용할 수 없습니다."}, ensure_ascii=False))
        return 2

    if not args.window_only and not args.allow_launch:
        print(
            json.dumps(
                {
                    "error": "--allow-launch 플래그 없이는 실행 파일을 띄울 수 없습니다. "
                    "이미 켜진 창만 찍으려면 --window-only를 사용하세요."
                },
                ensure_ascii=False,
            )
        )
        return 2

    if args.allow_launch and (args.exe is None or not args.exe.is_file()):
        print(json.dumps({"error": "유효한 --exe 경로가 필요합니다."}, ensure_ascii=False))
        return 2

    _set_dpi_aware()
    user32, gdi32, kernel32, dwmapi = _setup_win32()

    fg_before = int(user32.GetForegroundWindow() or 0)
    focus_stolen = False
    spawned_pid: int | None = None
    target_pid: int | None = None
    steam_relaunched = False
    terminated = False
    proc = None

    exe_name = args.exe.name if args.exe is not None else args.exe_name
    pre_pids = _list_pids_by_name(kernel32, exe_name) if args.allow_launch else set()

    try:
        if args.window_only:
            cand_pids = {args.pid} if args.pid else _list_pids_by_name(kernel32, exe_name)
            found = _find_window(user32, dwmapi, cand_pids, title_hint=args.title_hint)
            if not found:
                print(json.dumps({"error": "실행 중인 대상 창을 찾지 못했습니다."}, ensure_ascii=False))
                return 1
            hwnd, target_pid, title, rect = found
        else:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= STARTF_USESHOWWINDOW
            si.wShowWindow = SW_SHOWNOACTIVATE
            proc = subprocess.Popen(
                [str(args.exe)],
                cwd=str(args.exe.parent),
                startupinfo=si,
            )
            spawned_pid = int(proc.pid)
            deadline = time.monotonic() + args.timeout
            found = None
            while time.monotonic() < deadline:
                cur_fg = int(user32.GetForegroundWindow() or 0)
                cand_pids = {spawned_pid}
                if proc.poll() is not None:
                    now_pids = _list_pids_by_name(kernel32, exe_name)
                    new_pids = now_pids - pre_pids
                    if new_pids:
                        steam_relaunched = True
                        cand_pids = new_pids
                if cur_fg and cur_fg != fg_before and _get_hwnd_pid(user32, cur_fg) in cand_pids:
                    focus_stolen = True
                found = _find_window(user32, dwmapi, cand_pids, title_hint=args.title_hint)
                if found:
                    break
                time.sleep(0.25)
            if not found:
                print(
                    json.dumps(
                        {
                            "error": "제한 시간 내에 대상 창을 찾지 못했습니다.",
                            "spawned_pid": spawned_pid,
                            "steam_relaunched": steam_relaunched,
                        },
                        ensure_ascii=False,
                    )
                )
                return 1
            hwnd, target_pid, title, rect = found

            wait_end = time.monotonic() + max(0.0, args.wait)
            while time.monotonic() < wait_end:
                cur_fg = int(user32.GetForegroundWindow() or 0)
                if cur_fg and cur_fg != fg_before and _get_hwnd_pid(user32, cur_fg) == target_pid:
                    focus_stolen = True
                time.sleep(0.2)
            rect = _get_window_rect(user32, dwmapi, hwnd)
            title = _get_window_title(user32, hwnd)

        width = rect[2] - rect[0]
        height = rect[3] - rect[1]
        if width <= 0 or height <= 0:
            print(json.dumps({"error": "창 크기가 0 이하입니다(최소화됨).", "rect": list(rect)}, ensure_ascii=False))
            return 1
        pw_ok, bgra = _capture_print_window(user32, gdi32, hwnd, width, height)
        method = "print-window" if pw_ok else "print-window-false"
        diag = _analyze_bgra(bgra, width, height, args.black_threshold, args.black_ratio)

        if diag["is_black"] and args.fallback_visible:
            fb_method, fb_bgra = _capture_visible_rect(user32, gdi32, rect)
            if fb_bgra:
                fb_diag = _analyze_bgra(fb_bgra, width, height, args.black_threshold, args.black_ratio)
                if not fb_diag["is_black"] or not bgra:
                    bgra = fb_bgra
                    diag = fb_diag
                    method = fb_method

        if not bgra:
            print(json.dumps({"error": "캡처 버퍼를 가져오지 못했습니다.", "method": method}, ensure_ascii=False))
            return 1

        _write_png_from_bgra(args.out, bgra, width, height)
        summary = {
            "mode": "window-only" if args.window_only else "launch",
            "spawned_pid": spawned_pid,
            "target_pid": target_pid,
            "steam_relaunched": steam_relaunched,
            "hwnd": f"0x{hwnd:x}",
            "window_title": title,
            "rect": list(rect),
            "size": [width, height],
            "focus_stolen": focus_stolen,
            "method": method,
            "fallback_visible_enabled": bool(args.fallback_visible),
            "diagnostics": diag,
            "output": str(args.out),
        }
    finally:
        if args.allow_launch and not args.window_only and not args.no_kill:
            kill_pid = target_pid or spawned_pid
            if kill_pid:
                terminated = _terminate_pid(kernel32, kill_pid)

    summary["terminated"] = terminated
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
