"""기기·엔진 대신 모의 게임 창과 임시 설치 폴더만 사용해요."""

import json
import sys
import tempfile
import threading
import unittest
from contextlib import nullcontext
from dataclasses import replace
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game_window as gw
import mod_gui

R = gw.Rect
FIT = {"action": "fit", "width": 960, "height": 540, "aspect": True}
PICK = {**FIT, "action": "apply"}
FIRST = gw.Frame(101, 301, R(80, 80, 976, 579), (960, 540), R(0, 0, 1920, 1040))


class FakeDesktop:
    current = FIRST
    limited = False

    def physical_pixels(self):
        return nullcontext()

    def find(self):
        return self.current

    def apply(self, frame, target):
        self.current = replace(frame, outer=target, client=(target.width - 16, target.height - 39))
        if self.limited:
            self.current = replace(self.current, client=(1184, 721))
        return self.current


class GameWindowTests(unittest.TestCase):
    def test_work_area_and_ratio_with_titlebar_dpi_and_negative_origins(self):
        for x, y, w, h in [(0, 0, 1366, 728), (-1080, -1910, 1080, 1872),
                            (2560, -200, 3840, 2080), (100, 200, 3440, 1392), (-700, 0, 350, 260)]:
            for dpi in [1, 1.25, 1.5, 2]:
                dx, dy = round(dpi * 16), round(dpi * 39)
                frame = replace(FIRST, room=R(x, y, w, h), outer=R(-700, -900, 960 + dx, 540 + dy))
                for body in [FIT, PICK, {**PICK, "width": 2560, "height": 1440}]:
                    with self.subTest(room=frame.room, dpi=dpi, request=body):
                        if w - dx < 320 or h - dy < 180:
                            with self.assertRaises(gw.WindowUnavailable):
                                gw.place(frame, body)
                            continue
                        result = gw.place(frame, body)
                        self.assertGreaterEqual(result.x, x)
                        self.assertGreaterEqual(result.y, y)
                        self.assertLessEqual(result.x + result.width, x + w)
                        self.assertLessEqual(result.y + result.height, y + h)
                        self.assertEqual((result.width - dx) * 9, (result.height - dy) * 16)
                        if body == FIT:
                            self.assertTrue(result.width + 16 > w or result.height + 9 > h)

    def test_free_size_and_titlebar_are_distinct(self):
        requested = {**PICK, "aspect": False, "width": 825, "height": 810}
        rect = gw.place(FIRST, requested)
        self.assertEqual((rect.width, rect.height), (841, 849))
        self.assertEqual(gw.place(FIRST, {**FIT, "aspect": False}), FIRST.room)

    def test_input_never_selects_a_window_or_an_executable(self):
        for key, value in [("handle", 101), ("pid", 301), ("path", "other.exe"), ("height", 179),
                           ("width", 319), ("width", True), ("height", 720.0), ("width", 7681),
                           ("action", "play"), ("aspect", 1)]:
            with self.subTest(key=key):
                self.assertFalse(gw.valid_request({**PICK, key: value}))
        self.assertFalse(gw.valid_request({"action": "restore", "pid": 301}))
        self.assertFalse(gw.valid_request(None))
        self.assertTrue(gw.valid_request(PICK))

    def test_first_size_survives_several_clicks_then_restores(self):
        window = gw.GameWindow()
        fake = FakeDesktop()
        with patch.object(gw, "Desktop", return_value=fake):
            self.assertFalse(window.change(Path("."), {"action": "read"})["restore"])
            self.assertTrue(window.change(Path("."), FIT)["restore"])
            window.change(Path("."), {**PICK, "width": 1280, "height": 720})
            self.assertFalse(window.change(Path("."), {"action": "restore"})["restore"])
            self.assertEqual(fake.current, FIRST)

    def test_changed_game_cannot_restore_old_frame(self):
        window = gw.GameWindow()
        fake = FakeDesktop()
        with patch.object(gw, "Desktop", return_value=fake):
            window.change(Path("."), FIT)
            fake.current = replace(fake.current, pid=302)
            with self.assertRaises(gw.WindowUnavailable):
                window.change(Path("."), {"action": "restore"})
            self.assertFalse(window.change(Path("."), {"action": "read"})["restore"])

    def test_restore_again_after_returning_from_a_smaller_monitor(self):
        window = gw.GameWindow()
        fake = FakeDesktop()
        with patch.object(gw, "Desktop", return_value=fake):
            window.change(Path("."), FIT)
            fake.current = replace(fake.current, room=R(-730, 0, 730, 470))
            state = window.change(Path("."), {"action": "restore"})
            self.assertTrue(state["limited"] and state["restore"])
            fake.current = replace(fake.current, room=FIRST.room)
            state = window.change(Path("."), {"action": "restore"})
            self.assertFalse(state["limited"] or state["restore"])
            self.assertEqual(fake.current, FIRST)

    def test_restore_keeps_the_saved_outer_size_when_borders_round_up(self):
        original = gw.Frame(101, 301, R(40, 50, 1380, 900), (1356, 842), R(0, 0, 3840, 2160))
        now = replace(original, outer=R(0, 0, 984, 599), client=(960, 540))
        self.assertEqual(gw.place(now, {"action": "restore"}, original), original.outer)

    def test_engine_limit_shows_actual_size(self):
        window = gw.GameWindow()
        fake = FakeDesktop()
        fake.limited = True
        with patch.object(gw, "Desktop", return_value=fake):
            result = window.change(Path("."), FIT)
            self.assertEqual((result["width"], result["height"]), (1184, 721))
            self.assertTrue(result["limited"])

    def test_busy_game_does_not_claim_size_was_applied(self):
        fake = FakeDesktop()
        fake.apply = lambda frame, target: frame
        with patch.object(gw, "Desktop", return_value=fake):
            window = gw.GameWindow()
            result = window.change(Path("."), FIT)
            self.assertTrue(result["pending"])
            self.assertFalse(result["restore"])
            self.assertEqual((result["width"], result["height"]), FIRST.client)
            FakeDesktop.apply(fake, FIRST, gw.place(FIRST, FIT))
            self.assertTrue(window.change(Path("."), {"action": "read"})["restore"])

    def test_game_dragging_or_permission_failure_does_not_activate_restore(self):
        window = gw.GameWindow()
        fake = FakeDesktop()
        with patch.object(gw, "Desktop", return_value=fake), patch.object(fake, "apply", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                window.change(Path("."), FIT)
            self.assertFalse(window.change(Path("."), {"action": "read"})["restore"])

    def test_clamped_preset_reports_work_area(self):
        with patch.object(gw, "Desktop", return_value=FakeDesktop()):
            result = gw.GameWindow().change(Path("."), {**PICK, "width": 3840, "height": 2160})
            self.assertTrue(result["clipped"])
            self.assertEqual(result["width"] * 9, result["height"] * 16)

    def test_rounding_in_a_scaled_window_keeps_the_original_ratio(self):
        class Scaled(FakeDesktop):
            def apply(self, frame, target):
                def px(v):
                    return round(round(v / scale) * scale)
                client = px(target.width-16), px(target.height-39)
                self.current = replace(frame, outer=replace(target, width=client[0]+16, height=client[1]+39), client=client)
                return self.current
        for scale in (1, 1.25, 1.5, 1.75, 2, 2.25):
            with patch.object(gw, "Desktop", return_value=Scaled()):
                for unit in (33, 48, 60, 75, 80, 90, 100, 105, 120):
                    actual = gw.GameWindow().change(Path("."), {**PICK, "width": 16 * unit, "height": 9 * unit})
                    self.assertEqual(actual["width"] * 9, actual["height"] * 16, (scale, unit, actual))

    def test_free_form_reports_client_rounding_without_clipping_or_aspect_changes(self):
        fake = FakeDesktop()
        request = {**PICK, "aspect": False, "width": 1201, "height": 691}
        with patch.object(gw, "Desktop", return_value=fake):
            game = gw.GameWindow()
            with patch.object(fake, "apply", side_effect=lambda frame, target:
                              FakeDesktop.apply(fake, frame, replace(target, width=target.width - 1,
                                                                     height=target.height - 1))):
                changed = game.change(Path("."), request)
                self.assertEqual((changed["width"], changed["height"]), (1200, 690))
                self.assertTrue(changed["rounded"] and changed["restore"])
                self.assertFalse(changed["limited"] or changed["clipped"] or changed["pending"])
            self.assertFalse(game.change(Path("."), request)["rounded"])
            self.assertFalse(game.change(Path("."), {"action": "restore"})["rounded"])
            self.assertEqual(fake.current, FIRST)

    @unittest.skipUnless(sys.platform == "win32", "Windows 창틀 실측")
    def test_same_process_input_indicators_do_not_look_like_extra_game_windows(self):
        desktop = gw.Desktop(Path("."))
        user = MagicMock()
        # Extended styles and physical dimensions from a 150% DPI machine.
        windows = {1: (0x28200808, 90, 90), 2: (0xe8080828, 90, 90), 3: (0x80, 300, 240)}

        def inspect(hwnd, dest):
            info = gw.ct.cast(dest, gw.ct.POINTER(gw.WindowInfo)).contents
            info.extra, info.client.right, info.client.bottom = windows[hwnd]
            return True

        user.GetWindowInfo.side_effect = inspect
        user.IsIconic.return_value = False
        user.EnumWindows.side_effect = lambda callback, _: all(callback(hwnd, 0) for hwnd in windows)
        with patch.object(desktop, "user", user), patch.object(desktop, "game_pid", return_value=44), \
                patch.object(desktop, "measure", return_value=FIRST) as measure:
            with self.assertRaisesRegex(gw.WindowUnavailable, "창 모드"):
                desktop.find()
            windows[101] = (0x20040910, 1920, 1080)
            self.assertEqual(desktop.find(), FIRST)
            measure.assert_called_once_with(101, 44)
            windows[102] = (0x20040910, 960, 540)
            with self.assertRaisesRegex(gw.WindowUnavailable, "여러 개"):
                desktop.find()
            user.SetWindowPos.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows 창틀 실측")
    def test_minimized_client_zero_still_has_restore_hint(self):
        desktop = gw.Desktop(Path("."))
        user = MagicMock()
        user.EnumWindows.side_effect = lambda callback, _: callback(15, 0)
        user.GetWindowInfo.return_value = True
        user.IsIconic.return_value = True
        with patch.object(desktop, "user", user), patch.object(desktop, "game_pid", return_value=44):
            with self.assertRaisesRegex(gw.WindowUnavailable, "이전 크기"):
                desktop.find()
            user.SetWindowPos.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows 창틀 실측")
    def test_windows_hidden_client_uses_real_titlebar(self):
        for awareness in (-1, -2, -4): # DPI-unaware · system-aware · per-monitor v2
            with self.subTest(awareness=awareness):
                self._measure_hidden_frame(awareness)

    def _measure_hidden_frame(self, awareness):
        # WS_VISIBLE 없이 만든 이 프로세스의 빈 창 하나만 대상으로 삼아요.
        from ctypes import byref, c_int, c_void_p, wintypes as wt
        import os

        desktop = gw.Desktop(Path("."))
        u = desktop.user
        create = u.CreateWindowExW
        create.restype = wt.HWND
        create.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, c_int, c_int,
                           c_int, c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, c_void_p]
        u.DestroyWindow.argtypes = [wt.HWND]
        with desktop.physical_pixels():
            previous = u.SetThreadDpiAwarenessContext(awareness)
            self.assertTrue(previous)
            try:
                handle = create(0, "STATIC", "", 0x00CF0000, -20000, -20000, 920, 600, None, None, None, None)
            finally:
                u.SetThreadDpiAwarenessContext(previous)
            self.assertTrue(handle)
            try:
                self.assertFalse(u.IsWindowVisible(handle))
                pid = wt.DWORD()
                u.GetWindowThreadProcessId(handle, byref(pid))
                self.assertEqual(pid.value, os.getpid())
                self.assertIsNone(desktop.game_pid(handle))
                with patch.object(desktop, "game_pid", side_effect=lambda h: pid.value if h == handle else None):
                    frame = desktop.measure(handle, pid.value)
                    target = gw.place(frame, FIT)
                    applied = desktop.apply(frame, target)
                    self.assertEqual(applied.client[0] * 9, applied.client[1] * 16)
                    self.assertTrue(applied.outer.near(target))
                    with patch.object(gw, "Desktop", return_value=desktop), patch.object(
                            desktop, "find", side_effect=lambda: desktop.measure(handle, pid.value)):
                        window = gw.GameWindow()
                        for unit in [60, 75, 80, 90, 100, 120, 150, 160, 180, 210, 240]:
                            result = window.change(Path("."), {**PICK, "width": 16 * unit, "height": 9 * unit})
                            self.assertEqual(result["width"] * 9, result["height"] * 16, result)
                        wide = {**PICK, "width": 1600, "height": 900}
                        window.change(Path("."), {**wide, "aspect": False})
                        result = window.change(Path("."), wide)
                        self.assertEqual(result["width"] * 9, result["height"] * 16, result)
                        self.assertFalse(window.change(Path("."), {"action":"restore"})["restore"])
                    self.assertFalse(u.IsWindowVisible(handle))
            finally:
                u.DestroyWindow(handle)

    def test_local_request_and_game_folder_only(self):
        with tempfile.TemporaryDirectory() as d, patch.object(gw, "Desktop", return_value=FakeDesktop()) as desktop:
            root = Path(d)
            (root / "Asset" / "data").mkdir(parents=True)
            (root / "Asset" / "data" / "filemap.bin").touch()
            app = root / "Touqi.exe"
            app.touch()
            server, _ = mod_gui.create_server(port=0, game_dir=root)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def ask(data, origin=None):
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    try:
                        headers = {"Content-Type": "application/json"}
                        if origin:
                            headers["Origin"] = origin
                        conn.request("POST", "/api/game-window", json.dumps(data), headers)
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()
                self.assertEqual(ask(FIT, "https://example.invalid")[0], 403)
                self.assertEqual(ask({**FIT, "path": "other.exe"})[0], 400)
                desktop.assert_not_called()
                code, state = ask(FIT)
                self.assertEqual(code, 200)
                desktop.assert_called_once_with(app)
                self.assertEqual(state["width"] * 9, state["height"] * 16)
                self.assertEqual(ask({"action": "restore"})[1]["width"], 960)
                self.assertEqual(app.stat().st_size, 0)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(3)


if __name__ == "__main__":
    unittest.main()
