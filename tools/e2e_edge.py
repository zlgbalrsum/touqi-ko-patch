"""설치가 도중에 끊기거나, 두 창이 겹치거나, 게임이 업데이트된 때를 가짜 게임 폴더에서 돌려 보는 시험.

진짜 Steam 폴더는 건드리지 않아요. 시험마다 `--sandbox` 안에 게임 폴더를 새로 만들고, 통과하면 바로 지워요(실패한 것은 가장 최근 하나만 남겨요).

  python tools/e2e_edge.py --zip 새.zip --old-zip 이전.zip --legacy-zip touqi-ko-patch-v1.2.4.zip --sandbox 빈폴더 [시험 이름 …]
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import mods_link
from e2e_install import box_env, in_box, make_game, snapshot
from pack import default_work_dir, parse_filemap, repack_entries, sha256_file

APPID, OLD_BUILD, NEW_BUILD = 3686930, "26153083", "99999999"
KILLED = 137
QUIET = ("--yes", "--no-update")
NON_PACKS = ("Asset/script/engine.cg", "Asset/font/msyh.ttc", "Asset/shader/bitmap.cmgl")
PLAY = ("--yes", "--update-only", "--no-update")  # play.bat 이 넘기는 값(+ 인터넷 확인 끔)

# `target` 이 든 자리에 n 번째로 파일을 놓은 직후 프로세스를 바로 끝내요. 전원 차단 · 창 닫기와 같아요
KILL = """
import os, runpy, sys
script, target, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
sys.argv = [script] + sys.argv[4:]
sys.path.insert(0, os.path.dirname(script))
real, hits = os.replace, [0]
def replace(src, dst):
    real(src, dst)
    if os.path.basename(str(dst)) == target and "Asset" in str(dst):
        hits[0] += 1
        if hits[0] == n:
            os._exit(137)  # KILLED
os.replace = replace
runpy.run_path(script, run_name="__main__")
"""
HOLD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import mods_link
with mods_link.write_lock(Path(sys.argv[2])):
    print("ready", flush=True)
    sys.stdin.readline()
"""

# 인터넷 대신 `latest.json` 과 ZIP 을 이 컴퓨터의 파일로 내줘요
NET = """
import os, runpy, sys, urllib.request
latest, new_zip, script = sys.argv[1:4]
sys.argv = sys.argv[3:]
sys.path.insert(0, os.path.dirname(script))
urllib.request.urlopen = lambda req, timeout=None: open(latest if req.full_url.endswith("latest.json") else new_zip, "rb")
runpy.run_path(script, run_name="__main__")
"""

ap = argparse.ArgumentParser(description="끊김 · 겹침 · 게임 업데이트 시험(가짜 게임 폴더)")
ap.add_argument("--zip", type=Path, required=True)
ap.add_argument("--old-zip", type=Path, required=True, help="바깥 폴더에 깔아 둘 이전 배포본")
ap.add_argument("--legacy-zip", type=Path, help="옛 스킨 셰이더를 만들 수 있는 배포본(예: 1.2.4)")
ap.add_argument("--sandbox", type=Path, required=True, help="비어 있는 시험 폴더")
ap.add_argument("--work-dir", type=Path, default=default_work_dir())
ap.add_argument("names", nargs="*", help="이 시험만 돌려요")
fails: list[str] = []


def expect(name: str, ok: bool, detail: object = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{'' if ok else f' — {detail}'}", flush=True)
    if not ok:
        fails.append(name)


class World:
    """시험 하나가 쓰는 게임 폴더와 패치 폴더."""

    SAVE_SAMPLE = b"touqi edge test save"

    def __init__(self, box: Path) -> None:
        self.box = box
        self.game = box / "steamapps" / "common" / "頭七"
        self.data = self.game / "Asset" / "data"
        make_game(a.work_dir, self.game)
        self.state = a.work_dir / "backups" / "mods"
        for e in json.loads((self.state / "manifest.json").read_text(encoding="utf-8"))["files"]:
            dst = self.game / e["game_rel_path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.state / e["backup_rel_path"], dst)
        self.set_build(OLD_BUILD)
        self.ko = self.unzip("touqi-ko-patch")
        self.save_sample = self.game / "Asset" / "save" / "save-edge-test"
        self.save_sample.parent.mkdir(exist_ok=True)
        self.save_sample.write_bytes(self.SAVE_SAMPLE)
        self.clean = self.snap()

    def set_build(self, build: str) -> None:
        (self.box / "steamapps" / f"appmanifest_{APPID}.acf").write_text(f'"AppState"\n{{\n\t"buildid"\t\t"{build}"\n}}\n', encoding="utf-8")

    def unzip(self, folder: str, src: Path | None = None) -> Path:
        with zipfile.ZipFile(src or a.zip) as z:
            z.extractall(self.box / folder)
        return self.box / folder

    def snap(self) -> dict[str, str]:
        return snapshot(self.game)

    def run(self, script: Path, *args: object, kill: tuple[str, int] | None = None) -> tuple[int, str]:
        code, out = self.call(sys.executable, "-B", *(["-c", KILL] if kill else []), script, *(kill or ()), *args, "--game-dir", self.game)
        if kill and code != KILLED:  # 안 끊긴 채 지나가면 그 뒤 검사가 모두 헛것이에요
            expect(f"전제: {Path(script).name} 이 {kill[0]} 을 {kill[1]}번째로 놓은 직후 끊겨요", False, (code, out[-300:]))
        return code, out

    def status(self) -> dict:
        """모드 창이 받는 상태."""
        code, out = self.mods("status", "--json")
        return json.loads(out[out.index("{"):out.rindex("}") + 1]) if code == 0 else {"error": out}

    def call(self, *cmd: object, answer: str | None = None, env: dict[str, str] | None = None) -> tuple[int, str]:
        feed: dict = {"stdin": subprocess.DEVNULL} if answer is None else {"input": answer}
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=box_env(self.box) | (env or {}), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **feed)
        if not self.save_sample.is_file() or self.save_sample.read_bytes() != self.SAVE_SAMPLE:
            raise AssertionError("모의 저장이 없어지거나 달라졌어요.")
        return r.returncode, r.stdout + r.stderr

    def temp_dirs(self) -> list[str]:
        """제품이 임시 폴더에 남긴 큰 폴더."""
        return sorted(p.name for p in (self.box / "temp").iterdir() if p.is_dir() and p.name.startswith("touqi-"))

    def online(self, root: Path, new_zip: Path, *args: object, game_update: dict | None = None) -> tuple[int, str]:
        """공개된 최신 판이 `new_zip` 일 때 `root` 의 설치기를 돌려요."""
        ver, repo = meta_of(new_zip)
        latest = self.box / "latest.json"
        latest.write_text(json.dumps({
            "version": ver, "asset_name": f"touqi-ko-patch-v{ver}.zip", "sha256": sha256_file(new_zip), "size_bytes": new_zip.stat().st_size,
            "download_url": f"https://github.com/{repo}/releases/download/v{ver}/touqi-ko-patch-v{ver}.zip", "notes_ko": "",
            "steam_buildid": OLD_BUILD} | ({"game_update": game_update} if game_update else {})), encoding="utf-8")
        return self.call(sys.executable, "-B", "-c", NET, latest, new_zip, root / "scripts" / "install.py", *args, "--game-dir", self.game)

    def bat(self, fp: Path, *args: object, answer: str | None = None, env: dict[str, str] | None = None) -> tuple[int, str]:
        """진짜 bat 을 돌려요. Steam 을 켜는 줄은 길이가 같은 빈 줄로 바꿔요."""
        line = b'start "" "steam://rungameid/3686930"'
        # 실행 도중 새 판이 바깥 실행 파일을 바꿔도 게임을 켜지 않게 두 곳 모두 확인해요.
        updates = (fp.parent / "updates").glob("*/play.bat") if fp.name.lower() == "play.bat" else ()
        for candidate in (fp, *updates):
            if not candidate.resolve().is_relative_to(self.box.resolve()) or candidate.stat().st_nlink != 1:
                raise ValueError("시험 상자의 독립된 실행 파일만 바꿔요.")
            raw = candidate.read_bytes()
            muted = raw.replace(line, b"rem ".ljust(len(line), b"-"))
            if b"steam:" in muted.lower() or b"touqi.exe" in muted.lower():
                raise ValueError("게임을 켜는 줄을 모두 막지 못했어요.")
            if raw != muted:
                candidate.write_bytes(muted)
        return self.call("cmd", "/d", "/c", fp, *args, "--game-dir", self.game, answer=answer, env=env)

    def installed(self, root: Path) -> str:
        return json.loads((root / "backup" / "installed-version.json").read_text(encoding="utf-8"))["version"]

    def install(self, *args: object, root: Path | None = None, kill: tuple[str, int] | None = None) -> tuple[int, str]:
        return self.run((root or self.ko) / "scripts" / "install.py", *(args or QUIET), kill=kill)

    def restore(self, root: Path | None = None) -> tuple[int, str]:
        return self.install("--restore", root=root)

    def mods(self, *args: object, kill: tuple[str, int] | None = None) -> tuple[int, str]:
        return self.run(self.ko / "mods" / "mod_manager.py", *args, kill=kill)

    def window(self, root: Path, steps: str, *files: Path) -> list:
        """「모드-설정.bat」 창을 숨긴 브라우저로 열어 진짜로 눌러요. `steps` 는 카드(theme) · 글꼴(own) · 적용(apply) · 읽기(read)예요."""
        from playwright.sync_api import sync_playwright

        log = self.box / "mod-window.log"
        with log.open("wb") as sink:
            gui = subprocess.Popen([sys.executable, "-u", "-B", str(root / "mods" / "mod_gui.py"), "--no-browser", "--game-dir", str(self.game)],
                                   stdout=sink, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=box_env(self.box),
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        seen: list = []
        try:
            until = time.monotonic() + 60
            while not (url := re.search(r"http://127\.0\.0\.1:\d+/", log.read_text(encoding="utf-8", errors="replace"))):
                if gui.poll() is not None or time.monotonic() > until:
                    raise RuntimeError("모드 창이 안 열려요: " + log.read_text(encoding="utf-8", errors="replace")[-400:])
                time.sleep(0.2)
            with sync_playwright() as play:
                try:
                    browser = play.chromium.launch(channel="chrome", headless=True, args=["--mute-audio"])
                except Exception:  # noqa: BLE001 - Chrome 이 없는 PC
                    browser = play.chromium.launch(channel="msedge", headless=True, args=["--mute-audio"])
                page = browser.new_page(viewport={"width": 1200, "height": 1000})
                page.goto(url.group(0) + "#mods")
                page.wait_for_function("() => loaded && status && !status.unread", timeout=120000)
                for step in steps.split():
                    if step == "theme":
                        page.click("[data-theme=meok]")
                    elif step == "own":
                        page.set_input_files("#own-font-file", files[0])
                        page.wait_for_function("() => state.screen_font === 'own'", timeout=30000)
                    elif step == "apply":
                        page.click("#btn-apply", timeout=10000)
                        page.wait_for_selector("#btn-close-job", timeout=600000)
                        seen.append(page.inner_text("#job-status-text"))
                        page.click("#btn-close-job")
                        page.wait_for_function("() => loaded && !busy", timeout=120000)
                    else:
                        seen.append(page.evaluate("() => [state.theme, state.screen_font, !document.querySelector('#btn-apply').disabled]"))
                browser.close()
        finally:
            gui.kill()
            gui.wait(30)
        return seen

    def whole(self) -> bool:
        """위치표와 팩 여섯 개의 짝이 맞는지."""
        entries = mods_link.pack_entries(self.data / "filemap.bin")
        return entries is not None and all(mods_link.pack_fits(entries, self.data / f"data{i:02d}.bin") for i in range(6))

    def next_build(self, pack: int, root: Path) -> None:
        """게임 업데이트 + 그 빌드를 지원하는 다음 판. 팩 하나와 위치표가 서로 맞게 바뀌고 나머지는 깨끗한 원본이에요."""
        out = self.box / "_new"
        out.mkdir()
        entry = next(e for e in parse_filemap((self.data / "filemap.bin").read_bytes()) if e.pack_idx == pack)
        repack_entries(src_dir=self.data, out_dir=out, logical_overrides={}, url_overrides={entry.url: b"NEW BUILD" * 9000},
                       fallback_src_dir=self.data, verify_after=False)
        for fp in out.glob("*.bin"):
            shutil.copyfile(fp, self.data / fp.name)
        self.set_build(NEW_BUILD)
        self.clean = {k: v for k, v in self.snap().items() if not k.startswith("Asset/mod/")}  # 설정 화면이 풀어 둔 것은 원본이 아니에요
        mp = root / "patch-data" / "meta.json"
        meta = json.loads(mp.read_text(encoding="utf-8")) | {"steam_buildid": NEW_BUILD}
        for fn, e in meta["expected_originals"].items():
            e.update(size=(self.data / fn).stat().st_size, sha256=sha256_file(self.data / fn))
        mp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    def steam_verify(self, files: dict[str, bytes]) -> None:
        for rel, raw in files.items():
            (self.game / rel).write_bytes(raw)

    def old_mod_pack(self) -> Path:
        """따로 받아 쓰던 모드팩 폴더의 원본 백업."""
        d = self.box / "touqi-mods" / "backups"
        shutil.copytree(self.state, d)
        (d / "active-mods.json").write_text('{"mode": "modded", "options": {}}', encoding="utf-8")
        (d.parent / "mod_manager.py").write_text("# 옛 모드팩\n", encoding="utf-8")
        return d


def meta_of(src: Path) -> tuple[str, str]:
    with zipfile.ZipFile(src) as z:
        meta = json.loads(z.read("patch-data/meta.json"))
    return meta["patch_version"], meta["github_repo"]


def updated_from_old(w: World) -> None:
    """예전 ZIP 을 푼 폴더에서 자동 업데이트로 올라온 사용자."""
    ver, _ = meta_of(a.zip)
    root = w.unzip("old-user", a.old_zip)
    play = ("--yes", "--update-only")
    old_code = (root / "scripts" / "install.py").read_bytes()
    w.install(root=root)
    inner = root / "updates" / f"v{ver}"
    code, out = w.online(root, a.zip, *play)
    done = w.snap()
    expect("예전 판에서 play.bat 으로 올라와요", code == 0 and w.installed(root) == ver and w.whole(), out[-400:])
    for net in (True, False):
        w.install(*QUIET, "--name-mode", "pinyin", "--backup-dir", root / "backup", root=inner, kill=("data04.bin", 1))
        torn = root / "updates" / "_tmp" / ".touqi-ko-patch-v0.0.1.zip.tmp.1"
        torn.parent.mkdir(exist_ok=True)
        torn.write_bytes(b"half")
        expect("전제: 새 판의 설치가 끊기면 팩이 어긋나요", not w.whole())
        code, out = w.online(root, a.zip, *play) if net else w.install(*PLAY, root=root)
        expect(f"그 뒤 바깥 play.bat 이 다시 깔아요({'온라인' if net else '오프라인'})", code == 0 and w.snap() == done, out[-400:])
        expect("끊긴 설치의 임시 폴더를 치워요", w.temp_dirs() == [], w.temp_dirs())
        if net:
            expect("받다 만 ZIP 을 치워요", not torn.exists())
    code, out = w.online(root, a.zip, *play)
    expect("다 깔렸으면 바로 넘어가요", code == 0 and "이미 최신" in out and "[PATCH]" not in out, out[-300:])
    expect("처음 설치기는 옆에 남아요", (root / "scripts" / "install-base.py").read_bytes() == old_code)

    newer = w.box / "newer.zip"  # 그다음 판
    with zipfile.ZipFile(a.zip) as src, zipfile.ZipFile(newer, "w", zipfile.ZIP_DEFLATED) as dst:
        for i in src.infolist():
            raw = src.read(i)
            if i.filename == "patch-data/meta.json":
                raw = json.dumps(json.loads(raw) | {"patch_version": "9.9.9"}, ensure_ascii=False).encode("utf-8")
            dst.writestr(i, raw)
    code, out = w.online(root, newer, *play)
    left = sorted(p.name for p in (root / "updates").iterdir() if p.name != "_tmp")
    expect("그다음 판도 바깥 updates 에 받아 깔고 앞 판은 치워요",
           code == 0 and w.installed(root) == "9.9.9" and left == ["v9.9.9"], (left, out[-400:]))
    expect("바깥 실행 파일도 그다음 판을 가리켜요", b"updates/v9.9.9/" in (root / "scripts" / "install.py").read_bytes()
           and b"updates" not in (root / "restore.bat").read_bytes()
           and (root / "scripts" / "install-base.py").read_bytes() == old_code)

    done = w.snap()
    shutil.rmtree(root / "updates")
    code, out = w.install(root=root)
    expect("updates 를 지웠고 인터넷도 없으면 그대로 두고 까닭을 알려 줘요",
           code == 1 and w.snap() == done and "인터넷 연결을 확인" in out and "Traceback" not in out, (code, out[-400:]))
    code, out = w.online(root, newer, *play)
    expect("updates 를 지워도 다 깔려 있으면 play.bat 은 바로 넘어가요", code == 0 and "이미 최신" in out and w.snap() == done, (code, out[-400:]))
    code, out = w.online(root, newer, "--yes")
    expect("install.bat 을 누르면 같은 판을 다시 받아 깔아요",
           code == 0 and (root / "updates" / "v9.9.9" / "mods" / "mod_gui.py").is_file() and w.installed(root) == "9.9.9" and w.snap() == done, (code, out[-400:]))
    shutil.rmtree(root / "updates")
    code, out = w.bat(root / "restore.bat")
    expect("updates 를 지운 뒤에도 restore.bat 이 원본으로 되돌려요", code == 0 and w.snap() == w.clean, (code, out[-500:]))


def update_under_running_bat(w: World) -> None:
    """업데이트가 바깥 파일을 바꾸는 동안에도 돌고 있던 play.bat · install.bat 이 끝까지 가요."""
    ver, _ = meta_of(a.zip)
    for name, args in (("play.bat", ()), ("install.bat", ("--yes",))):
        root = w.unzip(f"old-{name[:-4]}", a.old_zip)
        w.install(root=root)
        inner = w.unzip(f"{root.name}/updates/v{ver}")
        (inner / ".verified.json").write_text(json.dumps(
            {"version": ver, "files": {"scripts/install.py": sha256_file(inner / "scripts" / "install.py")}}), encoding="utf-8")
        code, out = w.bat(root / name, *args, "--no-update", "--name-mode", "pinyin")
        tail = "Steam으로 게임을 실행합니다" if name == "play.bat" else "패치 설치가 완료되었습니다"
        expect(f"{name} 이 새 판을 깔고 끝까지 돌아요", code == 0 and w.installed(root) == ver and w.whole() and tail in out
               and "is not recognized" not in out and "배치 파일이 아닙니다" not in out, (code, out[-500:]))
        code, out = w.bat(root / name, *args, "--no-update")
        expect(f"이어진 {name} 도 끝까지 돌아요", code == 0 and tail in out and w.whole(), (code, out[-500:]))
        w.restore(root=root)
        expect(f"{name} 폴더에서 되돌리면 원본이에요", w.snap() == w.clean)


def killed_install(w: World) -> None:
    w.install()
    done = w.snap()
    code, _ = w.install(*QUIET, "--name-mode", "pinyin", kill=("data04.bin", 1))
    expect("전제: 이름 표기를 바꾸다 끊기면 팩이 어긋나요", code == 137 and not w.whole(), code)
    code, out = w.install(*PLAY)
    expect("끊긴 설치 뒤 play.bat 이 다시 깔아요", code == 0 and w.whole() and w.snap() == done, out[-400:])
    code, out = w.install(*PLAY)
    expect("다 깔렸으면 play.bat 이 바로 넘어가요", code == 0 and "건너뜁니다" in out, out[-300:])
    w.install(*QUIET, "--name-mode", "pinyin", kill=("filemap.bin", 1))
    expect("전제: 위치표까지 바꾸고 끊기면 짝은 맞아요", w.whole())
    code, out = w.install(*PLAY)
    expect("그래도 표시를 보고 끝까지 다시 깔아요", code == 0 and "끊긴 흔적" in out and w.snap() == done, out[-400:])


def first_install_interrupted(w: World) -> None:
    """첫 설치가 끊긴 자리에서 모드가 게임의 원본을 덮지 않아요."""
    w.install(*QUIET, kill=("data05.bin", 1))
    before = w.snap()
    for action in (("apply", "--theme", "meok", "--screen-font", "chosungu"), ("restore", "--target", "ko")):
        code, out = w.mods(*action)
        expect(f"첫 설치가 끊겼으면 {action[0]} 전에 설치를 마치라고 해요",
               code != 0 and "install.bat" in out and w.snap() == before and w.status().get("interrupted") == "install",
               (code, out[-400:]))
    code, out = w.install()
    expect("다시 설치하면 게임 팩이 모두 맞아요", code == 0 and w.whole(), (code, out[-400:]))
    code, out = w.restore()
    expect("되돌리면 엔진과 셰이더도 모두 원본이에요", code == 0 and w.snap() == w.clean, (code, out[-400:]))


def skin_update_via_library(w: World) -> None:
    """옛 스킨을 켠 채 라이브러리 바로 가기를 통해 새 판을 설치하고 다시 원복해요."""
    old = w.unzip("old-skin", a.old_zip)
    code, out = w.install(root=old)
    expect("전제: 이전 판이 깔려요", code == 0 and w.whole(), (code, out[-400:]))
    # 공개 1.4.3은 주사, 다음 판부터 두칠 테마 스킨을 써요.
    palettes = json.loads((old / "mods/ingame/palettes.json").read_text(encoding="utf-8"))["palettes"]
    theme = "meok" if any(row["id"] == "meok" for row in palettes) else "jusa"
    code, out = w.run(old / "mods/mod_manager.py", "apply", "--theme", theme, "--replace-eyes")
    expect("전제: 이전 스킨이 켜져요", code == 0 and w.whole(), (code, out[-400:]))
    previous = mods_link.skin_art(mods_link._load(w.game / "Asset/mod/mod-index.json"), theme)
    eyes = {k: v for k, v in w.snap().items() if k.startswith(f"Asset/mod/eyes_{theme}/")}
    expect("전제: 옛 판의 그림과 눈이 있어요", bool(previous and eyes), (previous, len(eyes)))
    library = w.box / "library" / "steamapps"
    library.parent.mkdir()
    if sys.platform == "win32":
        code, out = w.call("cmd", "/d", "/c", "mklink", "/J", library, w.box / "steamapps")
        if code != 0:
            raise RuntimeError(out)
    else:
        library.symlink_to(w.box / "steamapps", target_is_directory=True)
    via = library / "common" / w.game.name
    if via.resolve() != w.game.resolve():
        raise RuntimeError("시험용 게임 폴더를 다시 확인해 주세요.")
    w.game = via
    code, out = w.online(old, a.zip, "--yes", "--update-only")
    expect("바로 가기로도 스킨을 켜 둔 채 업데이트돼요",
           code == 0 and w.installed(old) == meta_of(a.zip)[0] and w.whole(), (code, out[-500:]))
    if theme == "jusa":
        now = w.snap()
        expect("없어진 스킨은 새 판에서 다시 적용하는 길을 알려 줘요", "쓰던 스킨은 이제" in out and "적용" in out, out[-500:])
        expect("옛 주사 스킨과 눈 그림이 남지 않아요",
               not any(k.startswith(("Asset/mod/skin_jusa/", "Asset/mod/eyes_jusa/")) for k in now))
    elif previous < mods_link.SKIN_ART_NOW:
        expect("옛 그림은 모드 창에서 다시 적용하라고 알려 줘요", "스킨 그림은 옛 판" in out, out[-500:])
    if theme == "meok" and previous and not mods_link.is_old_eye_dir("eyes_meok", {"skin_art": {"meok": previous}}):
        now = w.snap()
        expect("스킨 색으로 바꿨던 눈 그림은 그대로 남아요", bool(eyes) and all(now.get(k) == v for k, v in eyes.items()))
    code, out = w.install(root=old)
    expect("바로 가기로도 다시 깔려요", code == 0 and w.whole(), (code, out[-500:]))
    code, out = w.restore(root=old)
    expect("원복하면 원본과 같아요", code == 0 and w.snap() == w.clean, (code, out[-500:]))


def reapply_after_restore(w: World) -> None:
    """원작으로 되돌렸다가 모드 창만 사용해 한패를 다시 얹어도 업데이트를 확인해요."""
    w.install()
    for action in (("apply", "--theme", "meok", "--screen-font", "chosungu"), ("restore", "--target", "ko")):
        code, out = w.restore()
        expect("전제: 원작으로 모두 되돌아왔어요", code == 0 and w.snap() == w.clean, (code, out[-400:]))
        code, out = w.mods(*action)
        expect(f"{action[0]} 뒤 한패가 켜지고 지금 판 번호가 기록돼요",
               code == 0 and w.whole() and w.installed(w.ko) == meta_of(a.zip)[0], (code, out[-400:]))
        before = w.snap()
        code, out = w.install(*PLAY)
        expect("원작을 켤지 묻지 않고 현재 판을 확인해요",
               code == 0 and "원작으로 되돌려 둔" not in out and "이미 최신" in out and w.snap() == before,
               (code, out[-400:]))


def killed_restore(w: World) -> None:
    w.install()
    done = w.snap()
    w.install("--restore", kill=("data04.bin", 1))
    expect("전제: 되돌리다 끊기면 팩이 어긋나요", not w.whole())
    code, out = w.install(*PLAY)
    expect("끊긴 되돌리기 뒤 play.bat 이 다시 깔아요", code == 0 and w.snap() == done, out[-400:])
    expect("전제: 끊긴 설치가 임시 폴더를 남기지 않아요", w.temp_dirs() == [], w.temp_dirs())
    w.install("--restore", kill=("filemap.bin", 1))
    code, out = w.restore()
    expect("끊긴 되돌리기를 다시 하면 원본이에요", code == 0 and w.snap() == w.clean, out[-400:])
    w.install()
    w.mods("restore", "--target", "original", kill=("data04.bin", 1))
    expect("전제: 모드 매니저가 되돌리다 끊기면 팩이 어긋나요", not w.whole())
    code, out = w.install(*PLAY)
    expect("모드 매니저가 끊긴 뒤에도 play.bat 이 다시 깔아요", code == 0 and w.snap() == done, out[-400:])


def gap_from_old_version(w: World) -> None:
    w.install()
    done = w.snap()
    for prev in ("filemap.bin.touqi-prev", ".filemap.bin.prev.1.2"):
        os.replace(w.data / "filemap.bin", w.data / prev)  # 옛 판은 위치표를 이렇게 치운 순간이 있었어요
        code, out = w.install()
        expect(f"위치표가 옆으로 치워진 채여도 설치돼요({prev})", code == 0 and w.snap() == done, out[-400:])


def one_at_a_time(w: World) -> None:
    w.install()
    done = w.snap()
    p = subprocess.Popen([sys.executable, "-B", "-c", HOLD, str(w.ko / "scripts"), str(w.game)], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, env=box_env(w.box), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        assert p.stdout and p.stdout.readline().strip() == "ready"
        other = w.unzip("another-folder")
        for name, (code, out) in {
            "설치": w.install(), "다른 폴더의 설치": w.install(root=other), "되돌리기": w.restore(),
            "모드 매니저 되돌리기": w.mods("restore", "--target", "original"),
        }.items():
            expect(f"다른 작업이 도는 동안 {name}는 멈춰요", code == 1 and "진행 중" in out, (code, out[-300:]))
        expect("멈춘 동안 게임 파일은 그대로예요", w.snap() == done)
        code, out = w.install(*QUIET, "--dry-run")
        expect("검사만 하는 것은 안 막아요", code == 0, out[-300:])
        expect("그때까지 잠금을 쥐고 있었어요", p.poll() is None)
        p.communicate("\n", timeout=30)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    code, out = w.restore()
    expect("그 작업이 끝나면 바로 돼요", code == 0 and w.snap() == w.clean, out[-300:])


def empty_shells(w: World) -> None:
    w.install()
    fresh = w.unzip("touqi-ko-patch-new")
    for rel in ("backup/mods/.write.lock", "backup/original/data02.bin"):  # 모드 설정을 먼저 눌렀거나 첫 설치가 실패한 자리
        (fresh / rel).parent.mkdir(parents=True, exist_ok=True)
        (fresh / rel).write_bytes(b"")
    code, out = w.install(root=fresh)
    expect("빈 껍데기 backup 이 있어도 옛 백업을 이어받아 설치돼요", code == 0 and "이어받았어요" in out, out[-400:])
    expect("껍데기는 지우지 않고 옆에 둬요", len(list(fresh.glob("backup.old-*"))) == 1)
    code, out = w.restore(root=fresh)
    expect("이어받은 백업으로 원본이 돼요", code == 0 and w.snap() == w.clean, out[-400:])
    w.install()
    third = w.unzip("touqi-ko-patch-third")
    code, out = w.restore(root=third)
    expect("새로 푼 폴더의 restore.bat 도 옛 폴더의 백업으로 되돌려요", code == 0 and w.snap() == w.clean, out[-400:])


def game_updated(w: World) -> None:
    # 무결성 검사로 이 문자 글꼴도 게임 원본으로 되돌아온 뒤에 새 빌드를 만들어요.
    clean_old = {rel: (w.game / rel).read_bytes() for rel in (*NON_PACKS, "Asset/font/msyi.ttf")}
    packs = {f"Asset/data/{fp.name}": fp.read_bytes() for fp in w.data.glob("*.bin")}
    w.install(*QUIET, "--name-mode", "pinyin")
    patched = {rel: (w.game / rel).read_bytes() for rel in packs}
    w.steam_verify(clean_old | packs)
    w.next_build(4, w.ko)
    new_packs = {rel: (w.game / rel).read_bytes() for rel in packs}
    w.steam_verify(patched)  # 게임은 새 빌드라는데 파일은 아직 예전 패치본이에요
    before = w.snap()
    for flag in ((), ("--force-version",)):
        code, out = w.install(*QUIET, *flag)
        expect(f"예전 패치가 남은 새 빌드에서는 멈추고 할 일을 알려 줘요{flag}",
               code == 1 and w.snap() == before and "무결성 검사" in out and "install.bat 을 다시" in out, out[-500:])
    code, out = w.install("--restore", "--force-version")
    expect("옛 백업으로 새 게임을 덮지 않아요(--force-version 도)", code == 1 and w.snap() == before, out[-400:])
    w.steam_verify(new_packs)
    code, out = w.install()
    expect("무결성 검사 뒤 install.bat 한 번이면 깔려요", code == 0 and w.whole(), out[-500:])
    expect("새 빌드 내용이 그대로 있어요", b"NEW BUILD" * 9000 in (w.data / "data04.bin").read_bytes())
    expect("옛 백업은 옆에 남아요", (w.ko / f"backup-{OLD_BUILD}" / "manifest.json").is_file())
    mode = json.loads((w.ko / "backup" / "installed-version.json").read_text(encoding="utf-8"))["name_mode"]
    expect("고른 이름 표기를 이어 써요", mode == "pinyin", mode)
    code, out = w.restore()
    expect("되돌리면 새 빌드 원본이에요", code == 0 and w.snap() == w.clean, out[-400:])


def game_updated_packs_only(w: World) -> None:
    """게임 업데이트가 팩만 새것으로 바꾸고 엔진 · 글꼴 · 셰이더는 패치된 채 둔 경우."""
    clean = {rel: sha256_file(w.game / rel) for rel in NON_PACKS}
    packs = {f"Asset/data/{fp.name}": fp.read_bytes() for fp in w.data.glob("*.bin")}
    w.install()
    patched = {rel: sha256_file(w.game / rel) for rel in NON_PACKS}
    expect("전제: 셋 다 패치돼 있어요", not {r for r in NON_PACKS if clean[r] == patched[r]})
    w.steam_verify(packs)
    w.next_build(4, w.ko)
    code, out = w.install()
    expect("팩만 업데이트된 새 빌드에도 깔려요", code == 0 and w.whole(), out[-500:])
    code, out = w.restore()
    expect("되돌리면 셋 다 원본이고 남는 것이 없어요", code == 0 and {r: sha256_file(w.game / r) for r in NON_PACKS} == clean, (code, out[-400:]))
    w.install()
    for name in ("original/engine.cg", "msyh.ttc", "original/bitmap.cmgl"):
        (w.ko / "backup" / name).unlink()  # v1.2.3 까지는 이런 백업이 만들어졌어요
    code, out = w.restore()
    expect("이미 원본이 빠진 백업도 옆 백업에서 채워 되돌려요", code == 0 and {r: sha256_file(w.game / r) for r in NON_PACKS} == clean, (code, out[-400:]))


def game_brought_new_engine(w: World) -> None:
    """확인할 수 없는 엔진은 그대로 두고, 원본을 확인한 나머지만 되돌렸다고 알려요."""
    original = w.snap()
    packs = {f"Asset/data/{fp.name}": fp.read_bytes() for fp in w.data.glob("*.bin")}
    w.install()
    w.steam_verify(packs)
    engine = w.game / "Asset/script/engine.cg"
    engine.write_bytes(engine.read_bytes() + b"\n// new build\n")
    new = sha256_file(engine)
    w.next_build(4, w.ko)
    expected = original | {k: v for k, v in w.clean.items() if k.startswith("Asset/data/")}
    expected["Asset/script/engine.cg"] = new
    code, out = w.install(*QUIET, "--force-version")
    expect("새 엔진은 그대로 두고 지원하는 부분만 깔려요", code == 0 and w.whole() and sha256_file(engine) == new, out[-400:])
    code, out = w.restore()
    state = json.loads((w.ko / "backup/installed-version.json").read_text(encoding="utf-8-sig"))
    expect("확인할 수 없는 엔진 하나만 부분 복구로 남겨요",
           code == 2 and state.get("partial_restore") is True and state.get("restored") is False
           and state.get("missing_backups") == ["Asset/script/engine.cg"] and "무결성 검사" in out, (code, out[-400:]))
    now = w.snap()
    different = sorted(rel for rel in expected.keys() | now.keys() if expected.get(rel) != now.get(rel))
    expect("새 판의 위치표와 팩, 나머지 원본과 저장 자료를 모두 보존해요", not different and w.whole(), different[:5])
    expect("새 엔진을 옛 엔진으로 덮지 않아요", sha256_file(engine) == new)


def forced_on_other_build(w: World) -> None:
    w.set_build(NEW_BUILD)
    code, out = w.install()
    expect("전제: 다른 빌드에는 그냥은 안 깔려요", code == 1, (code, out[-300:]))
    code, out = w.install(*QUIET, "--force-version")
    expect("--force-version 으로는 깔려요", code == 0 and w.whole(), out[-400:])
    done = w.snap()
    code, out = w.install(*PLAY)
    expect("그 뒤 play.bat 이 매번 다시 깔지 않아요", code == 0 and "건너뜁니다" in out and "[PATCH]" not in out and w.snap() == done, (code, out[-400:]))
    w.set_build("99999998")
    code, out = w.install(*PLAY)
    expect("게임이 또 바뀌면 다시 살펴봐요", code == 1 and w.snap() == done, (code, out[-300:]))


def old_mods_after_update(w: World) -> None:
    w.next_build(0, w.ko)
    shader = w.game / "Asset" / "shader" / "normal.cmgl"
    shader.write_bytes(shader.read_bytes() + b"\n// new build\n")
    w.clean = w.snap()
    w.old_mod_pack()
    code, out = w.install()
    d = {k for k, v in w.snap().items() if w.clean.get(k) != v}
    expect("업데이트되기 전 게임의 모드 백업은 이어받지 않아요", code == 0 and "이어받지 않았어요" in out and w.whole(), out[-500:])
    expect("새 빌드의 data00 · 셰이더를 안 건드려요", not d & {"Asset/data/data00.bin", "Asset/shader/normal.cmgl"}, d)
    code, out = w.restore()
    expect("되돌리면 새 빌드 원본이에요", code == 0 and w.snap() == w.clean, out[-400:])


def old_mods_with_shader(w: World) -> None:
    _old_mods_with_shader(w, known_build=True)


def old_mods_unknown_with_shader(w: World) -> None:
    _old_mods_with_shader(w, known_build=False)


def _old_mods_with_shader(w: World, *, known_build: bool) -> None:
    # 바로 전 판도 옛 스킨을 못 만들 수 있어요. 이 두 시험에서만 더 오래된 배포본을 써요.
    kit = w.unzip("old-kit", a.legacy_zip or a.old_zip) / "mods"
    if "def build_normal_shader(" not in (kit / "skins" / "patch_shaders.py").read_text(encoding="utf-8"):
        raise ValueError("--legacy-zip에 옛 스킨을 지원하는 배포본(1.2.4)을 지정해 주세요.")
    code = "import sys; sys.path.insert(0, sys.argv[1]); from skins import patch_shaders as p; sys.stdout.buffer.write(p.build_normal_shader(b'', 'princess'))"
    raw = subprocess.run([sys.executable, "-B", "-c", code, str(kit)], check=True, capture_output=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    old = w.old_mod_pack()
    mf = json.loads((old / "manifest.json").read_text(encoding="utf-8"))
    # 파일을 바꾸면 전체 목록으로 구판 번호를 알아낼 수 없어요. 두 조건을 독립적으로 만들어요.
    for key in ("buildid", "steam_buildid"):
        mf.pop(key, None)
    if known_build:
        mf["steam_buildid"] = OLD_BUILD
    e = next(e for e in mf["files"] if e["game_rel_path"] == "Asset/shader/normal.cmgl")
    (old / e["backup_rel_path"]).write_bytes(raw)
    e.update(size=len(raw), sha256=sha256_file(old / e["backup_rel_path"]))
    (old / "manifest.json").write_text(json.dumps(mf), encoding="utf-8")
    before = snapshot(old)
    code, out = w.install()
    target = w.ko / "backup/mods/manifest.json"
    notes = [line for line in out.splitlines() if "이어받" in line]
    detail = (code, notes, target.is_file(), out[-400:])
    if known_build:
        copied = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
        rows = copied.get("files", [])
        expect("같은 판의 정상 백업은 이어받았어요",
               code == 0 and "이어받았어요" in out and mods_link.recorded_build(copied) == OLD_BUILD
               and any(row["game_rel_path"] == "Asset/data/data00.bin" for row in rows), detail)
        expect("모드 셰이더는 새 원본 목록에서 빠졌어요",
               all(row["game_rel_path"] != e["game_rel_path"] for row in rows), detail)
    else:
        expect("판을 알 수 없는 구판은 보존하고 이어받지 않아요",
               code == 0 and not target.exists() and "이어받았어요" not in out
               and any("게임 판을 확인할 수 없어" in line and "이어받지 않았어요" in line for line in notes), detail)
    expect("모드 셰이더가 「원본」으로 든 백업을 깔지 않아요", w.snap()["Asset/shader/normal.cmgl"] == w.clean["Asset/shader/normal.cmgl"])
    expect("설치 뒤에도 구판의 편집 파일과 목록이 모두 그대로예요", snapshot(old) == before)
    code, out = w.restore()
    expect("되돌리면 원본이에요", code == 0 and w.snap() == w.clean, out[-400:])
    expect("복구 뒤에도 구판의 편집 파일과 목록이 모두 그대로예요", snapshot(old) == before)


def baked_mod_without_backup(w: World) -> None:
    w.install()
    with (w.data / "data00.bin").open("ab") as f:
        f.write(b"baked mod")
    before = w.snap()
    code, out = w.restore()
    expect("되돌릴 수 없는 팩이 있으면 아무것도 안 바꾸고 멈춰요", code == 1 and w.snap() == before and "무결성 검사" in out, out[-400:])
    w.old_mod_pack()
    code, out = w.restore()
    expect("안내대로 옛 모드팩을 옆에 두면 다 되돌아와요", code == 0 and w.snap() == w.clean, out[-400:])


def inside_updates(w: World) -> None:
    w.install()
    inner = w.unzip("touqi-ko-patch/updates/v9.9.9")
    code, out = w.install(root=inner)
    expect("updates 안의 install.bat 도 바깥 백업을 써요", code == 0 and not (inner / "backup").exists(), out[-400:])


# ---- 2026-12-24 점검이 찾은 여섯 가지. v1.2.6 ZIP 을 `--zip` 으로 주면 여섯이 모두 FAIL 로 재현돼요


def mods_off_keeps_menu(w: World) -> None:
    """「모드만 빼기」는 게임 안 [모드 설정] 화면을 남기고, 다음에 켤 때 옛 방식(팩에 굽기)으로 돌아가지 않아요."""
    w.install()
    ko = w.snap()
    w.mods("apply", "--theme", "meok", "--replace-eyes", "--timeout-mult", "2", "--name-mode", "pinyin")
    code, out = w.mods("restore", "--target", "ko")
    now = w.snap()
    expect("모드만 빼도 게임 안 설정 화면은 남아요", code == 0 and "Asset/mod/mod-index.json" in now, (code, out[-400:]))
    leftover = [k for k in now if k.startswith(("Asset/mod/skin_", "Asset/mod/eyes_", "Asset/mod/shape_"))
                or k == "Asset/save/touqi_mod_cfg"]
    expect("스킨 그림과 고른 값은 함께 빠져요", not leftover, leftover[:2])
    d = {k for k in ko.keys() | now.keys() if ko.get(k) != now.get(k)} - {
        "Asset/mod/mod-index.json", "Asset/script/engine.cg", "Asset/data/data04.bin", "Asset/data/data05.bin",
        "Asset/data/data02.bin", "Asset/data/data03.bin", "Asset/data/filemap.bin"}  # 이름 표기를 바꿔서 팩은 달라요
    expect("그 밖의 파일은 한패를 막 깐 때와 같아요", not d, d)
    st = w.status()
    expect("다음에 켤 때 옛 방식을 처음 값으로 쓰지 않아요", st["ingame_menu"] is True and st["active_mods"]["mode"] == "ko_vanilla", st["ingame_menu"])
    expect("빼기 전에 고른 조합을 다시 불러올 수 있어요", ((st["active_mods"].get("last_options") or {}).get("theme")) == "meok", st["active_mods"].get("last_options"))
    code, out = w.install(*QUIET, "--no-mod-menu")
    expect("설정 화면을 뺀 설치가 끝까지 돌아요", code == 0, out[-400:])
    code, out = w.mods("restore", "--target", "ko")
    expect("설정 화면을 빼고 깐 사람에게는 안 넣어요", code == 0 and "Asset/mod/mod-index.json" not in w.snap(), out[-400:])


def screen_font_survives(w: World) -> None:
    """모드 창에서 스킨 카드를 누르면 화면 글꼴이 조선굴림으로 바뀌어요. 그 뒤에도 다시 깔기와 자동 업데이트가 돼야 해요."""
    slot, malgun = w.game / "Asset/font/msyh.ttc", sha256_file(w.game / "Asset/font/malgun.ttf")
    pretty = w.ko / "mods/assets/screen-fonts/chosungu/ChosunGu.TTF"
    chosun = sha256_file(pretty)
    record = w.ko / "backup/mods/active-mods.json"
    state = lambda: json.loads(record.read_text(encoding="utf-8"))  # noqa: E731

    def older() -> None:  # 새 판이 나온 것과 같게, 깔린 판 번호를 낮춰요
        fp = w.ko / "backup/installed-version.json"
        fp.write_text(json.dumps(json.loads(fp.read_text(encoding="utf-8")) | {"version": "1.0.0"}), encoding="utf-8")

    w.bat(w.ko / "install.bat", *QUIET)
    seen = w.window(w.ko, "theme read apply read")
    expect("스킨 카드를 누르고 [적용]하면 조선굴림까지 깔려요", seen[0] == ["meok", "chosungu", True] and "다 됐어요" in seen[1]
           and seen[2] == ["meok", "chosungu", False] and sha256_file(slot) == chosun, seen)
    expect("적용 기록에 깔린 화면 글꼴의 지문이 남아요", state().get("screen_font_sha256") == chosun, state().get("screen_font_sha256"))
    before = state()
    art = mods_link.skin_art(mods_link._load(w.game / "Asset/mod/mod-index.json"), "meok")
    expect("이번에 만든 스킨 그림의 판이 설치기의 기준과 같아요", art == mods_link.SKIN_ART_NOW, art)
    code, out = w.bat(w.ko / "install.bat", *QUIET)
    now = state()
    expect("그 위에 install.bat 을 다시 눌러도 고른 화면 글꼴이 그대로예요", code == 0 and w.whole() and sha256_file(slot) == chosun
           and now["options"] == before["options"] and now["screen_font_sha256"] == chosun and not now.get("dropped_screen_font")
           and "고른 글꼴도 그대로" in out and "글꼴은 빠졌으니" not in out, (code, now["options"], out[-700:]))
    seen = w.window(w.ko, "read")
    expect("모드 창도 바꿀 것 없이 그대로 열려요", seen[0] == ["meok", "chosungu", False], seen)
    older()
    code, out = w.bat(w.ko / "play.bat", "--no-update")
    expect("play.bat 의 자동 업데이트도 글꼴을 지켜요", code == 0 and w.installed(w.ko) != "1.0.0" and sha256_file(slot) == chosun, (code, out[-700:]))
    hidden = pretty.rename(pretty.with_suffix(".hidden"))
    code, out = w.bat(w.ko / "install.bat", *QUIET)
    expect("배포본의 글꼴 파일이 없어도 게임에 깔린 것에서 챙겨요", code == 0 and sha256_file(slot) == chosun and not state().get("dropped_screen_font"), (code, out[-500:]))
    shutil.copyfile(w.ko / "backup/msyh.ttc", slot)  # Steam 무결성 검사가 원본 글꼴로 돌려놓은 때예요
    code, out = w.bat(w.ko / "install.bat", *QUIET)
    expect("글꼴 파일이 정말 없을 때만 빠졌다고 알려 줘요", code == 0 and w.whole() and sha256_file(slot) == malgun and state().get("dropped_screen_font") == "chosungu"
           and "글꼴은 빠졌으니" in out and state()["mode"] == "modded", (code, out[-700:]))
    hidden.rename(pretty)
    seen = w.window(w.ko, "read apply read")
    expect("모드 창이 조선굴림을 골라 둔 채 열리고 [적용] 한 번이면 돌아와요", seen[0] == ["meok", "chosungu", True]
           and seen[2] == ["meok", "chosungu", False] and sha256_file(slot) == chosun, seen)
    record.write_text(json.dumps({k: v for k, v in state().items() if k != "screen_font_sha256"}), encoding="utf-8")
    code, out = w.install()
    expect("지문이 안 적힌 기록(적용 도중 끊김)이어도 다시 깔려요", code == 0 and sha256_file(slot) == chosun and state()["screen_font_sha256"] == chosun, (code, out[-700:]))

    mine = w.box / "나의 글꼴.ttf"
    mine.write_bytes(pretty.read_bytes() + b"\0" * 16)  # 함께 받은 조선굴림과 지문이 다른 글꼴
    seen = w.window(w.ko, "own apply read", mine)
    expect("내 글꼴을 넣고 [적용]하면 그 파일이 깔려요", seen[1] == ["meok", "own", False] and sha256_file(slot) == sha256_file(mine), seen)
    code, out = w.bat(w.ko / "install.bat", *QUIET)
    expect("내 글꼴도 다시 깔 때 그대로예요", code == 0 and sha256_file(slot) == sha256_file(mine) and not state().get("dropped_screen_font"), (code, out[-700:]))
    beside = w.unzip("touqi-ko-patch-new")
    code, out = w.bat(beside / "install.bat", *QUIET)
    expect("새 폴더에 푼 판으로 깔아도 내 글꼴이 그대로예요", code == 0 and w.whole() and sha256_file(slot) == sha256_file(mine), (code, out[-700:]))
    code, out = w.bat(beside / "restore.bat")
    left = {k for k in w.clean.keys() | w.snap().keys() if w.clean.get(k) != w.snap().get(k)}
    expect("원작으로 되돌리면 원본과 다른 파일이 없어요", code == 0 and not left, (code, sorted(left)[:5], out[-400:]))


def fonts_survive_update(w: World) -> None:
    """스킨 · 본문 글꼴 · 화면 글꼴을 골라 쓰던 앞 판에서 올라와도 셋 다 그대로예요. 어디서 꺼져도 다시 하면 똑같아요."""
    from pack import extract_logical_file

    ver, _ = meta_of(a.zip)
    root = w.unzip("old-fonts", a.old_zip)
    slot = w.game / "Asset/font/msyh.ttc"
    state = lambda: json.loads((root / "backup/mods/active-mods.json").read_text(encoding="utf-8"))  # noqa: E731
    look = lambda: (sha256_file(slot), *(extract_logical_file(f"Font/{n}", w.data)[0] for n in mods_link.BODY_FONT_FILES))  # noqa: E731
    w.install(root=root)
    plain = look()
    code, out = w.run(root / "mods/mod_manager.py", "apply", "--theme", "meok", "--font", "gothic", "--screen-font", "chosungu")
    picked, options = look(), state()["options"]
    expect("전제: 앞 판에서 스킨과 두 글꼴이 깔려요", code == 0 and not any(x == y for x, y in zip(picked, plain) if x[:4] == b"\x89PNG" or isinstance(x, str)), (code, out[-400:]))

    same = lambda code: (code == 0 and w.whole() and look() == picked and state()["options"] == options and state()["mode"] == "modded"  # noqa: E731
                         and not state().get("dropped_font") and not state().get("dropped_screen_font") and not mods_link.kept_font_dir(root / "backup").exists())
    inner = root / "updates" / f"v{ver}"
    w.unzip(f"{root.name}/updates/v{ver}")
    args = (*QUIET, "--backup-dir", root / "backup")
    w.install(*args, root=inner, kill=("msyh.ttc", 1))  # 첫 갱신이 본문 글꼴까지 넣고 화면 글꼴 앞에서 꺼져요
    expect("전제: 화면 글꼴이 아직 안 돌아온 때 꺼졌어요", look()[0] != picked[0] and look()[1:] == picked[1:] and state()["options"] == options)
    code, out = w.online(root, a.zip, "--yes", "--update-only")
    expect("끊긴 갱신을 다시 하면 스킨과 두 글꼴이 그대로예요", same(code) and w.installed(root) == ver and "고른 글꼴도 그대로" in out, (code, state()["options"], out[-600:]))
    status = json.loads((lambda s: s[s.index("{"):s.rindex("}") + 1])(w.run(inner / "mods/mod_manager.py", "status", "--json")[1]))
    expect("새 판의 모드 창도 글꼴이 빠졌다고 하지 않아요", status["active_mods"]["options"] == options and not status["active_mods"].get("dropped_font"), status.get("active_mods"))
    shutil.rmtree(root / "mods" / "cache" / "fonts")  # 앞 판이 구워 둔 글꼴까지 없어도 게임에 든 것에서 챙겨요
    for name, n in (("data02.bin", 1), ("data05.bin", 1), ("filemap.bin", 1), ("msyh.ttc", 2), ("engine.cg", 2)):
        w.install(*args, root=inner, kill=(name, n))
        code, out = w.install(*args, root=inner)
        expect(f"{name} 을 {n}번째로 놓고 꺼져도 다시 깔면 그대로예요", same(code), (code, state().get("dropped_font"), out[-600:]))
    w.install(*args, "--name-mode", "pinyin", root=inner)
    expect("이름 표기를 바꿔 깔아도 글꼴은 그대로예요", look() == picked and state()["options"] == options | {"name_mode": "pinyin"}, state()["options"])
    code, out = w.run(inner / "mods/mod_manager.py", "restore", "--target", "ko")
    expect("모드만 빼면 글꼴도 한패의 처음 값이에요", code == 0 and look() == plain, (code, out[-400:]))
    code, out = w.install(*args, "--name-mode", "hanja", root=inner)
    expect("뺀 글꼴은 다음에 깔 때 되살아나지 않아요", code == 0 and look() == plain, (code, out[-400:]))
    code, out = w.restore(root=root)
    expect("원작으로 되돌리면 원본과 같아요", code == 0 and w.snap() == w.clean, (code, out[-400:]))


def back_to_the_old_folder(w: World) -> None:
    """새 판으로 올린 뒤 앞 판의 패치 폴더를 통째로 되돌려 놓고 다시 깔면, 올리기 전의 게임으로 돌아가요."""
    root = w.unzip("old-back", a.old_zip)
    w.install(root=root)
    w.run(root / "mods/mod_manager.py", "apply", "--theme", "meok", "--replace-eyes")
    w.install(*QUIET, root=root)
    before, kept = w.snap(), w.box / "patch-before"
    shutil.copytree(root, kept)
    code, out = w.online(root, a.zip, "--yes", "--update-only")
    expect("전제: 새 판으로 올라왔어요", code == 0 and w.installed(root) == meta_of(a.zip)[0] and w.whole(), out[-400:])
    (w.box / "away" / "deep").mkdir(parents=True)  # 옆에 두면 「더 높은 판이 깔려 있다」며 멈춰요
    root.rename(w.box / "away" / "deep" / "patch-after")
    kept.rename(root)
    code, out = w.install(*QUIET, root=root)
    now = w.snap()
    changed = sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k) and not k.endswith("mod-index.json"))
    expect("앞 판 폴더로 바꿔 다시 깔면 올리기 전과 같아요", code == 0 and w.installed(root) == meta_of(a.old_zip)[0] and not changed, (code, changed[:5], out[-400:]))
    code, out = w.restore(root=root)
    expect("그 뒤 원작으로도 돌아가요", code == 0 and w.snap() == w.clean, (code, out[-400:]))


def dropped_fonts_come_back(w: World) -> None:
    """앞 판이 다시 깔면서 빼 버린 글꼴도 새 판으로 올리면 돌아와요."""
    root = w.unzip("old-dropped", a.old_zip)
    slot = w.game / "Asset/font/msyh.ttc"
    w.install(root=root)
    w.run(root / "mods/mod_manager.py", "apply", "--theme", "original", "--font", "serif", "--screen-font", "chosungu")
    chosen = sha256_file(slot)
    w.install(*QUIET, "--name-mode", "pinyin", root=root)
    before = json.loads((root / "backup/mods/active-mods.json").read_text(encoding="utf-8"))
    expect("전제: 앞 판은 다시 깔 때 두 글꼴을 뺐어요", before.get("dropped_font") == "serif" and before.get("dropped_screen_font") == "chosungu" and sha256_file(slot) != chosen, before.get("options"))
    code, out = w.online(root, a.zip, "--yes", "--update-only")
    now = json.loads((root / "backup/mods/active-mods.json").read_text(encoding="utf-8"))
    expect("새 판에서 두 글꼴이 돌아와요", code == 0 and w.whole() and sha256_file(slot) == chosen and (now["options"]["font_preset"], now["options"]["screen_font"]) == ("serif", "chosungu")
           and not now["dropped_font"] and not now["dropped_screen_font"], (code, now["options"], out[-500:]))


def screen_font_on_new_build(w: World) -> None:
    """화면 글꼴을 바꿔 둔 채 게임이 팩만 업데이트해도 새 판이 깔려요. 모르는 글꼴은 그대로 두고 멈춰요."""
    clean, slot = sha256_file(w.game / "Asset/font/msyh.ttc"), w.game / "Asset/font/msyh.ttc"
    packs = {f"Asset/data/{fp.name}": fp.read_bytes() for fp in w.data.glob("*.bin")}
    w.install()
    code, out = w.mods("apply", "--theme", "original", "--screen-font", "chosungu")
    expect("전제: 조선굴림이 깔려 있어요", code == 0 and sha256_file(slot) == mods_link._load(w.ko / "backup/mods/active-mods.json").get("screen_font_sha256"), out[-400:])
    placed = slot.read_bytes()
    slot.write_bytes(b"someone else's font")
    code, out = w.install()
    expect("우리가 놓지 않은 글꼴이면 그대로 두고 멈춰요", code == 1 and slot.read_bytes() == b"someone else's font" and "기준 원본과 다릅니다" in out, (code, out[-400:]))
    slot.write_bytes(placed)
    w.steam_verify(packs)
    w.next_build(4, w.ko)
    code, out = w.install()
    expect("팩만 업데이트된 새 빌드에도 깔려요", code == 0 and w.whole(), (code, out[-700:]))
    code, out = w.restore()
    expect("되돌리면 글꼴도 원본이에요", code == 0 and sha256_file(slot) == clean, (code, out[-400:]))


def play_after_restore(w: World) -> None:
    """원작으로 되돌린 뒤 play.bat 을 눌러도 묻지 않고 다시 깔지 않아요."""
    w.install(*QUIET, "--name-mode", "pinyin")
    pinyin = w.snap()
    for label, undo in (("restore.bat", lambda: w.bat(w.ko / "restore.bat")),
                        ("모드 창의 원작 복구", lambda: w.mods("restore", "--target", "original"))):
        code, out = undo()
        expect(f"전제: {label} 뒤 원작이에요", code == 0 and w.snap() == w.clean, (code, out[-400:]))
        for answer, how in ((None, "대답할 수 없을 때"), ("\n", "그냥 Enter"), ("1\n", "1번")):
            code, out = w.bat(w.ko / "play.bat", "--no-update", answer=answer)
            expect(f"{label} 뒤 play.bat 은 원작 그대로 켜요({how})", code == 0 and w.snap() == w.clean
                   and "원작으로 되돌려 둔" in out and "Steam으로 게임을 실행" in out, (code, out[-400:]))
        code, out = w.bat(w.ko / "play.bat", "--no-update", answer="2\n")
        expect(f"{label} 뒤 2번을 고르면 쓰던 이름 표기로 다시 깔아요", code == 0 and w.snap() == pinyin, (code, out[-400:]))


def restore_blocked(w: World) -> None:
    """복구 도중 파일 하나가 막히면 전부 이전 그대로 돌려놓아요."""
    w.install()
    before = w.snap()
    for rel in ("Asset/font/msyh.ttc", "Asset/script/engine.cg", "Asset/data/filemap.bin"):
        with (w.game / rel).open("rb"):  # 윈도우에서는 열려 있는 파일을 바꿀 수 없어요(게임이 켜진 때와 같아요)
            code, out = w.restore()
            now = w.snap()
            d = sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k))
            expect(f"{Path(rel).name} 이 막히면 아무것도 안 바뀐 채 멈춰요", code == 1 and not d and w.whole(), (code, d))
            expect("무엇을 하면 되는지 알려 줘요", "그대로" in out and "restore.bat" in out, out[-400:])
        left = [p.name for p in (w.game / "Asset").rglob("*.touqi-prev")]
        expect("옆에 치워 둔 파일이 안 남아요", not left, left)
    expect("그 뒤에도 「끊긴 상태」로 보지 않아요", w.status().get("interrupted") in (None, ""), w.status().get("interrupted"))
    code, out = w.restore()
    expect("막던 것이 없어지면 바로 되돌아가요", code == 0 and w.snap() == w.clean, out[-400:])


def leftover_pictures(w: World) -> None:
    """원작으로 되돌릴 때 모드 그림 하나가 잠겨 있어도 나머지는 다 지우고, 다시 누르면 마저 지워요."""
    for label, undo in (("모드 창", lambda: w.mods("restore", "--target", "original")), ("restore.bat", w.restore)):
        w.install()
        code, out = w.mods("apply", "--theme", "meok", "--replace-eyes")
        pic = next(iter(sorted((w.game / "Asset/mod/skin_meok").rglob("*.png"))), None)
        if code or pic is None:
            expect("전제: 스킨 그림이 깔려요", False, (code, out[-300:]))
            return
        with pic.open("rb"):
            code, out = undo()
            now = w.snap()
            left = {k for k in now if w.clean.get(k) != now[k]}
            expect(f"{label}: 잠긴 그림 하나와 우리 표시만 남아요", left == {pic.relative_to(w.game).as_posix(), "Asset/mod/mod-index.json"}, (len(left), sorted(left)[:4]))
            expect(f"{label}: 원작으로 되돌린 것은 끝난 일이에요", code == 0 and "다시 되돌리면 마저 지워요" in out, (code, out[-400:]))
        st = w.status()
        expect(f"{label}: 남은 것을 상태가 알려 줘요", st.get("leftovers") is True and st["restored"] and not st["interrupted"], [st.get(k) for k in ("leftovers", "restored", "interrupted")])
        code, out = undo()
        expect(f"{label}: 다시 되돌리면 마저 지워요", code == 0 and w.snap() == w.clean and not w.status().get("leftovers"), (code, out[-400:]))


def interrupted_is_told(w: World) -> None:
    """도중에 끊긴 적용을 「적용됨」이라고 하지 않고, 고치기 한 번으로 풀어요."""
    w.install()
    w.mods("apply", "--theme", "meok")
    done = w.snap()
    expect("전제: 다 적용됐으면 끊김이 아니에요", w.status().get("interrupted") in (None, ""))
    w.mods("apply", "--theme", "original", "--name-mode", "pinyin", kill=("data04.bin", 1))
    st = w.status()
    expect("끊긴 적용을 상태가 알려 줘요", st.get("interrupted") == "apply", st.get("interrupted"))
    code, out = w.mods("repair")
    now = w.snap()
    d = [k for k in done.keys() | now.keys() if done.get(k) != now.get(k) and k != "Asset/mod/mod-index.json"]
    expect("고치기를 누르면 마지막으로 끝까지 적용된 조합이 돼요", code == 0 and not d and w.whole(), (code, d[:4], out[-400:]))
    expect("고친 뒤에는 끊김 표시가 없어요", w.status().get("interrupted") in (None, ""))
    w.mods("restore", "--target", "original", kill=("data04.bin", 1))
    expect("끊긴 원작 복구도 알려 줘요", w.status().get("interrupted") == "restore", w.status().get("interrupted"))
    code, out = w.mods("repair")
    expect("고치면 원작까지 마저 되돌려요", code == 0 and w.snap() == w.clean, (code, out[-400:]))


def no_python_needed(w: World) -> None:
    """파이썬을 깔지 않은 PC 에서도 ZIP 만으로 돌아가요."""
    system = str(Path(os.environ["SystemRoot"]) / "System32")
    bare = {"PATH": system, "LOCALAPPDATA": str(w.box / "none"), "APPDATA": str(w.box / "none")}
    code, out = w.call("cmd", "/d", "/c", "where python & where py", env=bare)
    expect("전제: 이 환경에는 파이썬이 없어요", code != 0, out)
    code, out = w.bat(w.ko / "install.bat", *QUIET, env=bare)
    expect("install.bat 이 돌아요", code == 0 and w.whole() and w.snap() != w.clean, (code, out[-400:]))
    code, out = w.bat(w.ko / "play.bat", "--no-update", env=bare)
    expect("play.bat 이 돌아요", code == 0 and "건너뜁니다" in out, (code, out[-400:]))
    code, out = w.call("cmd", "/d", "/c", w.ko / "모드-설정.bat", "--help", env=bare, answer="n\n")
    expect("모드-설정.bat 이 함께 든 파이썬으로 열려요", code == 0 and "usage" in out.lower(), (code, out[-400:]))
    code, out = w.bat(w.ko / "restore.bat", env=bare)
    expect("restore.bat 이 돌아요", code == 0 and w.snap() == w.clean, (code, out[-400:]))
    code, out = w.bat(w.ko / "install.bat", "--dry-run", *QUIET, env=bare | {"PYTHONHOME": "C:/nowhere", "PYTHONPATH": "C:/nowhere"})
    expect("다른 프로그램이 남긴 파이썬 환경변수에 안 흔들려요", code == 0, (code, out[-400:]))


def game_update_waiting(w: World) -> None:
    """게임이 업데이트됐는데 새 패치가 아직 없을 때, 지금 어떤 상태이고 무엇을 하면 되는지 알려 줘요."""
    w.install()
    w.set_build(NEW_BUILD)
    before = w.snap()
    steps = ("할 일 1", "할 일 2", "할 일 3")
    note = {"buildid": NEW_BUILD, "status": "preparing", "note_ko": "새 회차 번역 중이에요", "updated_at_utc": "2026-12-24T00:00:00Z"}
    code, out = w.online(w.ko, a.zip, "--yes", game_update=note)
    expect("준비 중이라는 소식과 할 일 세 단계를 알려 줘요", code == 1 and w.snap() == before and "준비하고 있어요" in out
           and note["note_ko"] in out and all(s in out for s in steps), (code, out[-600:]))
    st = w.status()
    expect("모드 창도 같은 소식을 받아요", (st.get("game_update") or {}).get("status") == "preparing", st.get("game_update"))
    code, out = w.online(w.ko, a.zip, "--yes")
    expect("소식이 없으면 없다고 말해요", code == 1 and "아직 소식이 없어요" in out and all(s in out for s in steps), (code, out[-600:]))
    code, out = w.install()
    expect("인터넷을 못 봐도 할 일은 알려 줘요", code == 1 and w.snap() == before and all(s in out for s in steps), (code, out[-600:]))
    code, out = w.online(w.ko, a.zip, "--yes", game_update={"buildid": "1", "status": "<x>", "note_ko": 3})
    expect("이상한 소식은 무시해요", code == 1 and "아직 소식이 없어요" in out and "<x>" not in out, (code, out[-400:]))


TESTS = (updated_from_old, update_under_running_bat, killed_install, killed_restore, gap_from_old_version, one_at_a_time, empty_shells, game_updated,
         first_install_interrupted, skin_update_via_library, reapply_after_restore,
         game_updated_packs_only, game_brought_new_engine, forced_on_other_build, old_mods_after_update,
         old_mods_with_shader, old_mods_unknown_with_shader, baked_mod_without_backup, inside_updates,
         mods_off_keeps_menu, screen_font_survives, fonts_survive_update, back_to_the_old_folder, dropped_fonts_come_back, screen_font_on_new_build, play_after_restore, restore_blocked, leftover_pictures, interrupted_is_told, no_python_needed, game_update_waiting)

if __name__ == "__main__":
    a = ap.parse_args()
    root = a.sandbox.resolve()
    if root.exists() and any(root.iterdir()):
        ap.error("시험 폴더가 비어 있지 않아요. 새 이름을 주세요.")
    unknown = set(a.names) - {t.__name__ for t in TESTS}
    if unknown:
        ap.error(f"없는 시험이에요: {sorted(unknown)}")
    for test in TESTS:
        if a.names and test.__name__ not in a.names:
            continue
        print(f"== {test.__name__}", flush=True)
        box = root / test.__name__

        def one() -> bool:
            before = len(fails)
            try:
                test(World(box))
            except Exception as exc:  # 시험 하나가 멈춰도 나머지는 돌려요
                expect(f"{test.__name__} 이 끝까지 돌아요", False, repr(exc))
            return len(fails) == before

        in_box(box, one)
    if root.is_dir() and not any(root.iterdir()):
        root.rmdir()
    print("[ALL PASS]" if not fails else f"[FAIL] {len(fails)}건: {fails}")
    raise SystemExit(1 if fails else 0)
