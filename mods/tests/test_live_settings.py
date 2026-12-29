"""두칠에서 직접 만든 모드와 관리 창 사이의 일시 연결만 시험해요."""

from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import threading
import unittest
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live_settings as live
import mod_gui


def sample(link):
    return dict(
        revision=4, view="ready",
        values={k: v["default"] for k, v in link.options.items()},
        available=[k for k in link.options if k not in live.READ_ONLY],
        choices={k: [choice["value"] for choice in v["values"]] for k, v in link.options.items()
                 if v["type"] == "choice" and k not in live.READ_ONLY},
    )


def exchange(port, target, data=None, headers=None):
    client = HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        client.request("GET" if data is None else "POST", target, body=data, headers=headers or {})
        response = client.getresponse()
        assert not response.getheader("Access-Control-Allow-Origin")
        return response.status, json.loads(response.read())
    finally:
        client.close()


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.time, self.seq = 100, 0
        self.conn = live.LiveLink(port=0, clock=lambda: self.time)
        self.addCleanup(self.conn.close)
        self.state = sample(self.conn)
        self.session = "a" * 24
        self.assertIsNone(self.conn._http)
        self.schema = self.gui("open")["schema"]
        self.port = self.conn._http.server_port
        self.hello = self.call("hello", session=self.session)
        self.address = {"session": self.session, "server": self.hello["server"]}

    def gui(self, action="read", **kwargs):
        self.seq += 1
        return self.conn.browser({"window": "b" * 24, "seq": self.seq, "action": action, **kwargs})

    def call(self, name, expected=200, **kwargs):
        path = live.PREFIX + name + "?" + urlencode(kwargs)
        status, data = exchange(self.port, path)
        self.assertEqual(expected, status)
        return data

    def poll(self, expected=200):
        return self.call("poll", expected, state=json.dumps(self.state), **self.address)

    def connect(self):
        self.assertFalse(self.hello["approved"])
        self.gui("approve", link=self.gui()["link"])
        self.assertTrue(self.call("hello", session=self.session)["approved"])
        self.assertEqual(0, self.poll()["id"])

    def acknowledge(self, packet, result="ok"):
        return self.call("ack", **self.address, id=packet["id"], result=result)

    def test_pairing(self):
        self.poll(409)
        self.call("hello", 409, session="e" * 24)
        with self.assertRaises(live.LinkError):
            self.gui("approve", link="ffffff")
        with self.assertRaises(live.LinkError):
            self.gui("read", window="c" * 24)
        self.connect()
        self.assertEqual(self.gui()["state"], self.state)
        self.call("bye", **self.address)
        self.assertFalse(self.conn.active)

    def test_rules(self):
        self.connect()
        for patch in [{"font": "other"}, {"shape": "x"}, {"letterSpacing": True}, {"letterSpacing": -5},
                      {"dialogScale": 0.1}, {"warm": 3}, {"qteMult": True}, {"theme": "meok"},
                      {"paused": False}, {"new": "abc"}, {"reduceMotion": 1}, {}]:
            with self.subTest(keys=patch.keys()), self.assertRaises(live.LinkError):
                self.gui("preview", revision=4, patch=patch)
        self.state["available"].remove("replaceEyes")
        self.state["choices"]["font"] = ["auto"]
        self.poll()
        for patch in [{"font": "engine"}, {"replaceEyes": True}]:
            with self.assertRaises(live.LinkError):
                self.gui("commit", revision=4, patch=patch)
        with self.assertRaises(live.LinkError):
            self.gui("preview", revision=3, patch={"letterSpacing": 1})
        self.assertEqual(self.poll()["id"], 0)

    def test_update(self):
        self.connect()
        a = {"letterSpacing": 2, "qteMult": 3, "reduceMotion": True}
        self.gui("preview", revision=4, patch={"letterSpacing": 1})
        first = self.poll()
        self.gui("preview", revision=4, patch=a)
        newest = self.poll()
        self.assertEqual(newest["patch"], a)
        self.acknowledge(first)
        self.assertEqual(self.poll(), newest)
        self.acknowledge(newest)
        self.assertIsNone(self.gui()["result"])
        self.state["view"] = "preview"
        self.state["values"].update(a)
        self.poll()
        self.assertEqual(self.gui()["result"]["code"], "ok")
        self.gui("commit", revision=4, patch=a)
        commit = self.poll()
        with self.assertRaises(live.LinkError):
            self.gui("preview", revision=4, patch={"letterSpacing": 4})
        self.acknowledge(commit)
        self.assertEqual("commit", self.gui()["pending"])
        self.state.update(view="ready", revision=5)
        self.poll()
        self.assertEqual(5, self.gui()["state"]["revision"])
        self.assertEqual("commit", self.gui()["result"]["action"])

    def test_cancel(self):
        self.connect()
        self.gui("preview", revision=4, patch={"warm": 8})
        self.gui("cancel", revision=4)
        item = self.poll()
        self.assertEqual("cancel", item["action"])
        self.acknowledge(item)
        self.poll()
        self.gui("close")
        bye = self.poll()
        self.assertEqual("disconnect", bye["action"])
        self.acknowledge(bye)
        self.assertFalse(self.conn.active)

    def test_close_during_commit(self):
        self.connect()
        self.gui("commit", revision=4, patch={"warm": 8})
        self.gui("close")
        item = self.poll()
        self.assertEqual("commit", item["action"])
        self.acknowledge(item)
        bye = self.poll()
        self.assertEqual("disconnect", bye["action"])
        self.acknowledge(bye)
        self.assertFalse(self.conn.active)

    def test_stale_recoverable(self):
        self.connect()
        self.state["revision"] += 1
        self.poll()
        with self.assertRaises(live.LinkError) as caught:
            self.gui("preview", revision=4, patch={"warm": 4})
        self.assertTrue(getattr(caught.exception, "refresh", False))
        self.assertEqual(self.gui()["state"]["revision"], 5)
        self.gui("preview", revision=5, patch={"warm": 4})
        self.assertEqual("preview", self.poll()["action"])

    def test_protected(self):
        self.connect()
        for stage in ["editing", "protected"]:
            self.state["view"] = stage
            self.poll()
            with self.assertRaises(live.LinkError):
                self.gui("commit", revision=4, patch={"letterSpacing": 1})

    def test_bad_state(self):
        self.connect()
        for malformed in [{"revision": False}, {"view": "wrong"}, {"values": {"unknown": 2}},
                          {"choices": {"font": [2]}}, {"available": ["theme"]}, {"choices": {}},
                          {"extra": {}}]:
            data = dict(self.state, **malformed)
            self.call("poll", 400, state=json.dumps(data), **self.address)
        self.assertEqual(self.gui()["state"], self.state)
        self.call("hello", 400, session="a" * 25)
        self.assertTrue(self.call("hello", session=self.session, n=3)["approved"])
        self.call("hello", 400, session=self.session, n="0")
        self.call("poll", 400, **self.address, state="{")
        self.call("ack", 400, **self.address, id="a", result="ok")

    def test_local_only(self):
        url = live.PREFIX + "hello?session=" + self.session
        for headers in [{"Host": "outside.invalid"}, {"Origin": "null"}, {"Origin": "https://outside.invalid"},
                        {"Referer": "http://127.0.0.1/"}, {"Sec-Fetch-Mode": "navigate"}]:
            self.assertEqual(403, exchange(self.port, url, headers=headers)[0])
        self.assertEqual(400, exchange(self.port, url + "&session=" + self.session)[0])
        self.assertEqual(400, exchange(self.port, "/bad")[0])
        self.assertEqual(400, exchange(self.port, url + "0" * live.MAX_URL)[0])
        other = live.LiveLink(self.port)
        with self.assertRaises(live.LinkError):
            other.browser({"action":"open", "seq":1, "window":"c" * 24})
        self.assertFalse(other.active)

    def test_browser_timeout(self):
        self.connect()
        self.time += 4.1
        self.assertFalse(self.conn.active)

    def test_hidden_tab(self):
        self.connect()
        self.gui(hidden=True)
        for _ in range(5):
            self.time += 4
            self.assertEqual(0, self.poll()["id"])
        self.gui("close")
        self.time += 2
        self.assertFalse(self.conn.active)

    def test_reconnect(self):
        self.connect()
        self.gui("close")
        with self.assertRaises(live.Closing):
            self.gui("open", window="e" * 24)
        self.acknowledge(self.poll())
        self.conn.close()
        for _ in range(5):
            server = live.LiveLink(port=self.port)
            try:
                server.browser({"action": "open", "seq": 1, "window": "d" * 24})
                self.assertFalse(self.call("hello", session=self.session)["approved"])
            finally:
                server.close()

    def test_game_timeout(self):
        self.connect()
        self.time += 3
        self.gui()
        self.time += 2.1
        self.assertFalse(self.conn.active)

    def compact(self):
        s = self.state
        return [s["revision"], s["view"], s["values"], [
            0 if k not in s["available"] else
            sum(1 << i for i, v in enumerate(self.conn.options[k]["values"]) if v["value"] in s["choices"][k])
            if k in s["choices"] else 1 for k in sorted(s["values"])
        ]]

    def test_compact(self):
        self.gui("approve", link=self.gui()["link"])
        self.call("poll", 400, **self.address, n=1)
        self.state["choices"]["font"] = ["auto", "engine", "gaegu"]
        packet = self.compact()
        body = json.dumps(packet, separators=(",", ":"))
        self.assertEqual(0, self.call("poll", **self.address, compact=body)["id"])
        shown = self.gui()["state"]
        self.assertEqual(shown["values"], self.state["values"])
        self.assertEqual(shown["choices"], self.state["choices"])
        self.assertEqual(sorted(self.state["available"]), shown["available"])
        self.gui("preview", patch={"textWide": 90}, revision=4)
        item = self.call("poll", **self.address, n=1)
        self.assertEqual({"textWide":90}, item["patch"])
        self.acknowledge(item)
        self.call("poll", 400, **self.address, n=2)
        packet[1] = "preview"
        packet[2]["textWide"] = 90
        self.call("poll", **self.address, compact=json.dumps(packet))
        self.assertEqual(self.gui()["state"]["values"]["textWide"], 90)
        self.assertEqual(self.gui()["result"]["code"], "ok")
        self.assertEqual(0, self.call("poll", **self.address, n=3)["id"])
        for n in ["-1", "00", "2", "3", "4.5", "2147483648"]:
            self.call("poll", 400, **self.address, n=n)
        length = len(live.PREFIX + "poll?" + urlencode(dict(self.address,compact=body)))
        self.assertLess(length, 2048)

    def test_compact_bad(self):
        self.connect()
        packet = self.compact()
        keys = sorted(packet[2])
        for key, value in [("font", 1<<25), ("shape", False), ("textWide",2), ("paused",1),
                           ("font",-1),("theme",1),("letterSpacing",None)]:
            with self.subTest(key=key):
                p = self.compact()
                p[3][keys.index(key)] = value
                self.call("poll", 400, **self.address, compact=json.dumps(p))
        for payload in [[1],{},None,packet[:-1],[*packet[:-1],[]]]:
            self.call("poll", 400, **self.address, compact=json.dumps(payload))
        self.assertEqual(self.gui()["state"],self.state)

    def test_next_link_begins_without_the_old_ping_or_result(self):
        self.connect()
        self.call("poll", **self.address, n=9999)
        self.gui("preview", revision=4, patch={"textWide": 88})
        self.acknowledge(self.poll(), "busy")
        self.call("bye", **self.address)
        self.gui("open")
        self.port = self.conn._http.server_port
        self.session = "e" * 24
        self.hello = self.call("hello", session=self.session)
        self.address = {"session": self.session, "server": self.hello["server"]}
        self.assertIsNone(self.gui()["state"])
        self.assertIsNone(self.gui()["result"])
        self.connect()
        self.assertEqual(0, self.call("poll", **self.address, n=1)["id"])

    def test_previous_answer_does_not_replace_a_new_change(self):
        self.connect()
        self.gui("preview", revision=4, patch={"warm": 4})
        self.acknowledge(self.poll(), "failed")
        self.poll()
        result = self.gui("preview", revision=4, patch={"warm": 8})
        self.assertEqual("preview", result["pending"])
        self.assertIsNone(result["result"])
        self.assertEqual({"warm":8}, self.poll()["patch"])
        self.gui("cancel", revision=4)
        self.gui("cancel", revision=4)
        self.gui("preview", revision=4, patch={"textWide":90})
        self.assertEqual({"textWide":90}, self.poll()["patch"])

    def test_close_during_previous_reply(self):
        self.connect()
        self.gui("preview", revision=4, patch={"warm": 4})
        old = self.poll()
        self.gui("commit", revision=4, patch={"warm": 8})
        self.gui("close")
        self.acknowledge(old)
        saved = self.poll()
        self.assertEqual(saved["action"], "commit")
        self.assertEqual(saved["patch"], {"warm":8})
        self.acknowledge(saved)
        self.assertEqual(self.poll()["action"], "disconnect")

    def test_close_during_preview(self):
        self.connect()
        self.gui("preview", revision=4, patch={"warm": 4})
        old = self.poll()
        self.gui(hidden=True)
        self.gui("close")
        self.acknowledge(old)
        self.assertEqual(self.poll()["action"], "disconnect")
        self.time += 1.6
        self.assertFalse(self.conn.active)

    def test_origin(self):
        server, _ = mod_gui.create_server(port=0)
        server.live = live.LiveLink(port=0)
        self.addCleanup(server.server_close)
        port = server.server_port
        self.addCleanup(server.shutdown)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        headers = {"Content-Type":"application/json"}
        body = json.dumps({"action":"open", "seq":1, "window":"a" * 24})
        path = "/api/live"
        self.assertEqual(403, exchange(port, path, body, headers)[0])
        headers["Origin"] = "http://127.0.0.1:" + str(port)
        self.assertEqual(200, exchange(port, path, body, headers)[0])
        self.assertEqual(409, exchange(port, "/api/game-dir", "{}", headers)[0])


if __name__ == "__main__":
    unittest.main()
