"""창의 작업 잠금과 중단 복구를 합성 자료로만 점검해요. Steam이나 게임을 열지 않아요."""
from __future__ import annotations
from pathlib import Path
from unittest import TestCase, mock, main
from types import SimpleNamespace as NS
import http.client
import importlib.util
import json
import sys
import tempfile
import threading
import time

MODS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODS))


class GuiStateTest(TestCase):
    def setUp(self):
        self.gdir = Path("이전")
        self.info = dict(game_found=True, touqi_running=False, steam_build_ok=True, interrupted="",
                         active_mods={}, touqi_backup_ok=True, default_name_mode="pinyin")
        self.fail_status = False
        self.call = []
        self.enter, self.release = threading.Event(), threading.Event()
        self.count = 0
        def get_status(game_dir=None):
            self.count += 1
            if self.fail_status:
                raise OSError("검사용 읽기 실패")
            return dict(self.info, game_dir=str(game_dir or "이전"))
        def mark(kind):
            def invoke(*args, **kw):
                self.call.append(kind)
                return {}
            return invoke
        self.fake = NS(get_status=get_status, VALID_NAME_MODES=("hanja", "pinyin"), DEFAULT_THEME="original",
                       MOD_BACKUPS_DIR=MODS / "선택자료없음", TOUQI_DIR=MODS.parent,
                       discover_steam_game_dir=lambda q: Path(q) if q else None, _has_game_data=lambda p: True,
                       adopt_old_state=mark("승계"), restore_mods=mark("복원"), repair_mods=mark("복구"),
                       get_packages=mark("부품"), apply_mods=mark("적용"))
        spec = importlib.util.spec_from_file_location("isolated_gui_for_test", MODS/"mod_gui.py")
        self.gui = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"mod_manager": self.fake}):
            spec.loader.exec_module(self.gui)
        self.gui._open_steam_game = mark("실행")
        self.gui._install_patch = lambda mode, _dir, _log: self.call.append("설치 " + mode) or {}
        self.server, _ = self.gui.create_server(port=0, game_dir=self.gdir)
        self.server.handle_error = lambda *_:None
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval":0.02},daemon=True)
        self.worker.start()

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(2)

    def ask(self, path, obj=None):
        port = self.server.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1",port,timeout=4)
        try:
            conn.request("GET" if obj is None else "POST","/api/"+path,
                         body=None if obj is None else json.dumps(obj),
                         headers={"Content-Type":"application/json","Origin":f"http://127.0.0.1:{port}"})
            res = conn.getresponse()
            return res.status,json.loads(res.read())
        finally:
            conn.close()

    def ended(self):
        for _ in range(100):
            _,info = self.ask("job")
            if not info["running"]:return info
            time.sleep(.01)
        self.fail_job()

    def fail_job(self):
        raise AssertionError("모의 작업이 끝나지 않았어요")

    def test_own_font_is_checked_and_saved_here_only(self):
        good = (MODS / "assets/screen-fonts/chosungu/ChosunGu.TTF").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            self.fake.MOD_BACKUPS_DIR = Path(tmp)
            port = self.server.server_address[1]
            def send(data, origin=f"http://127.0.0.1:{port}"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    conn.request("POST", "/api/font", body=data, headers={"Content-Type": "application/octet-stream", "X-Font-Name": "%EB%82%98.ttf", "Origin": origin})
                    res = conn.getresponse()
                    return res.status, json.loads(res.read())
                finally:
                    conn.close()
            self.assertEqual(send(b"MZ" * 900)[0], 400)
            self.assertEqual(send(b"x" * 1200, "http://example.com")[0], 403)
            self.assertFalse((Path(tmp) / "own-font").exists())
            self.assertEqual(send(good), (200, {"name": "나", "size": len(good)}))
            self.assertEqual((Path(tmp) / "own-font/own.ttf").read_bytes(), good)
        self.assertFalse(self.call)

    def test_interrupted_game_does_not_launch(self):
        self.info["interrupted"]="apply"
        self.assertEqual(self.ask("play",{})[0],409)
        self.assertEqual(self.call,[])

    def test_interrupted_work_blocks_a_second_action(self):
        self.info["interrupted"] = "install"
        for path,body in (("install",{}),("restore",{"target":"original"}),("apply",{}),("companion",{})):
            self.assertEqual(self.ask(path,body)[0],409)
        self.assertFalse(self.call)

    def test_invalid_restore_is_rejected_before_access(self):
        self.fail_status = True
        self.assertEqual(self.ask("restore",{"target":"어긋남"})[0],400)
        self.assertEqual(self.count,0)

    def test_repair_not_started_while_running(self):
        self.info.update(interrupted="install",touqi_running=True)
        self.assertEqual(self.ask("repair",{})[0],409)
        self.assertFalse(self.call)

    def test_repair_not_started_across_versions(self):
        self.info.update(interrupted="apply",steam_build_ok=False)
        self.assertEqual(self.ask("repair",{})[0],409)
        self.assertFalse(self.call)

    def test_launch_rechecks_even_with_cached_good_state(self):
        self.assertEqual(self.ask("status")[0],200)
        self.info["interrupted"]="restore"
        self.assertEqual(self.ask("play",{})[0],409)
        self.assertFalse(self.call)

    def test_repair_keeps_the_known_spelling(self):
        self.info["interrupted"]="install"
        self.assertEqual(self.ask("repair",{})[0],202)
        self.assertEqual(self.ended()["status"],"done")
        self.assertEqual(self.call,["설치 pinyin"])

    def test_repair_uses_selected_spelling_before_the_first_install(self):
        self.info.update(interrupted="install",default_name_mode="hanja")
        self.assertEqual(self.ask("repair",{"name_mode":"pinyin"})[0],202)
        self.assertEqual(self.ended()["status"],"done")
        self.assertEqual(self.call,["설치 pinyin"])

    def test_status_error_responds_and_can_recover(self):
        self.fail_status=True
        code,out=self.ask("status")
        self.assertEqual(code,500)
        self.assertIn("상태",out["error"])
        self.fail_status=False
        self.assertEqual(self.ask("status")[0],200)

    def test_link_during_slow_status_scan(self):
        self.server.live = self.gui.live_settings.LiveLink(0)
        owner = "a" * 24
        def scan(**kw):
            self.enter.set()
            self.release.wait(8)
            return self.info
        self.fake.get_status = scan
        result = []
        task = threading.Thread(target=lambda: result.append(self.ask("status?fresh=1")[0]))
        task.start()
        try:
            self.assertTrue(self.enter.wait(2))
            self.assertEqual(self.ask("live", dict(window=owner, action="open", seq=1))[0], 200)
            self.assertEqual(self.ask("live", dict(window=owner, action="read", seq=2))[0], 200)
            self.assertEqual(self.ask("preview", {})[0], 409)
            self.assertEqual(result, [])
        finally:
            self.release.set()
            task.join(3)
        self.assertEqual(result, [200])
        self.assertEqual(self.ask("apply", {})[0], 409)
        self.assertEqual(self.ask("live", dict(window=owner, action="close", seq=3))[0], 200)
        self.assertFalse(self.call)

    def test_link_blocked_before_and_during_install(self):
        self.server.live = self.gui.live_settings.LiveLink(0)
        checking, writing = threading.Event(), threading.Event()
        def scan(**kw):
            checking.set()
            self.enter.wait(8)
            return self.info
        def install(*args):
            writing.set()
            self.release.wait(8)
            return {}
        self.fake.get_status = scan
        self.gui._install_patch = install
        result = []
        task = threading.Thread(target=lambda: result.append(self.ask("install", {})[0]))
        task.start()
        try:
            self.assertTrue(checking.wait(2))
            self.assertEqual(self.ask("live", dict(window="b" * 24, action="open", seq=1))[0], 409)
            self.enter.set()
            self.assertTrue(writing.wait(2))
            task.join(3)
            self.assertEqual(result, [202])
            self.assertEqual(self.ask("live", dict(window="b" * 24, action="open", seq=2))[0], 409)
            self.assertFalse(self.server.live.active)
        finally:
            self.enter.set()
            self.release.set()
            task.join(3)
        self.assertEqual(self.ended()["status"], "done")

    def test_folder_failure_keeps_previous_location(self):
        self.fail_status=True
        with mock.patch.object(Path,"is_file",return_value=True):
            self.assertEqual(self.ask("game-dir",{"path":"새폴더"})[0],500)
        self.fail_status=False
        self.assertEqual(self.ask("status?fresh=1")[1]["game_dir"],str(self.gdir))

    def test_folder_change_imports_old_choices(self):
        with mock.patch.object(Path,"is_file",return_value=True):
            self.assertEqual(self.ask("game-dir",{"path":"새폴더"})[0],200)
        self.assertEqual(self.call,["승계"])
        self.assertEqual(self.ask("status")[1]["game_dir"],"새폴더")

    def test_folder_during_work_has_busy_status(self):
        def wait(**kw):
            self.enter.set()
            self.release.wait(3)
            return {}
        self.fake.restore_mods=wait
        self.assertEqual(self.ask("restore",{"target":"ko"})[0],202)
        self.assertTrue(self.enter.wait(1))
        try:
            self.assertEqual(self.ask("game-dir",{"path":"새폴더"})[0],409)
        finally:self.release.set()

    def test_companion_and_write_exclude_each_other(self):
        def wait(_this, _path):
            self.enter.set()
            self.release.wait(3)
            return "http://127.0.0.1/"
        result=[]
        with mock.patch.object(self.gui._Companion,"url",wait):
            task=threading.Thread(target=lambda:result.append(self.ask("companion",{})[0]))
            task.start()
            self.assertTrue(self.enter.wait(1))
            try:
                self.assertEqual(self.ask("apply",{})[0],409)
                self.assertEqual(self.ask("game-dir",{"path":"새폴더"})[0],409)
            finally:
                self.release.set()
                task.join(3)
        self.assertEqual(result,[200])
        self.assertFalse(self.call)

    def test_companion_reopens_on_same_port_with_new_folder(self):
        state=NS(server_address=("127.0.0.1",8765),data_dir=MODS/"빈목록",resolver="이전",serve_forever=lambda:None)
        calls=[]
        loader=NS(exec_module=lambda module:None)
        mod=NS(_touqi_dir_problem=lambda *_:None, ensure_companion_data=lambda **kw:calls.append(kw["steam_dir"]) or False,
               create_server=lambda **kw:state, AssetResolver=lambda **kw:kw["steam_data_dir"])
        obj=self.gui._Companion()
        with mock.patch.dict(sys.modules,{}), mock.patch.dict(self.gui.os.environ,{}), \
             mock.patch.object(self.gui.importlib.util,"spec_from_file_location",return_value=NS(name="test_companion_isolated",loader=loader)), \
             mock.patch.object(self.gui.importlib.util,"module_from_spec",return_value=mod):
            u=obj.url(self.gdir)
            self.assertEqual(obj.url(Path("새폴더")),u)
        self.assertEqual(calls,[self.gdir,Path("새폴더")])
        self.assertEqual(state.resolver,Path("새폴더"))

    def test_recovery_install_rejects_unknown_game_status(self):
        self.info.update(interrupted="install",touqi_running_error="실행 상태를 못 읽었어요.")
        self.assertEqual(self.ask("repair",{})[0],409)
        self.assertFalse(self.call)

    def test_safe_paths_still_work(self):
        self.assertEqual(self.ask("play",{})[0],200)
        self.assertEqual(self.ask("install",{"name_mode":"pinyin"})[0],202)
        self.assertEqual(self.ended()["status"],"done")
        self.assertEqual(self.call,["실행","설치 pinyin"])


if __name__ == "__main__":
    main()
