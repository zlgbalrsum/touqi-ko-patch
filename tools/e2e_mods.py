"""한패와 모드팩을 함께 쓰는 길을 가짜 Steam 폴더에서 끝까지 돌려 보는 시험.

진짜 Steam 폴더는 건드리지 않아요. 실행 창도 띄우지 않아요. 시험 폴더는 지우지 않고 남겨 둬요.

  가. 새 사용자      : ZIP 설치 → 모드 적용 → 다시 적용 → 원복(한패) → 다시 적용 → restore.bat → 원작 복구
  나. 기존 사용자    : 옛 한패 + 옛 모드팩 적용 → 자동 업데이트 → 모드 다시 적용 → 바깥 restore.bat
  다. 새 폴더에 푼 분: 옛 한패 + 옛 모드팩 적용 → 옆 폴더에 새 ZIP 설치 → 복구
  라. 게임이 업데이트된 뒤에는 복구가 아무것도 안 바꾸고 멈춰요
  바. v1.2.4 까지의 꾸미기(리본 · 스티커 · 마스코트 …)를 전부 켜 둔 분: 새 판을 깔면 그림과 설정이 함께 사라지고, 원복하면 원본 그대로
  마. 옛 모드팩을 「팩에 굽는 방식」으로 쓴 분: 폴더 이름을 바꿔도 이어받고, 폴더가 없으면 그대로 멈춰 안내해요

  사. 이전 판에서 모드를 쓰던 분  : 자동 업데이트 → 두칠 테마 스킨 유지 또는 옛 스킨에서 이전 → 원작 고르기 → 원작 복구

  python tools/e2e_mods.py --zip 새.zip --old-zip v1.2.4.zip --prev-zip v1.4.2.zip --old-mods 예전-모드팩-폴더 --sandbox 빈폴더
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path

import mods_link
from e2e_install import box_env, in_box, make_game, snapshot
from pack import check_pack_contiguity, default_work_dir, load_index_and_map, sha256_file

APPID, BUILD = 3686930, "26153083"
MOD_ARGS = "--theme meok --replace-eyes --horror-calm soft --timeout-mult 2 --caution-hints --cute-audio mute_horror".split()
PREV_ARGS = ["princess" if x == "meok" else x for x in MOD_ARGS]  # 앞 판에만 있던 스킨을 고른 분
# 옛 판에는 이제 없는 꾸미기까지 전부 켜요
OLD_ARGS = (
    "--theme princess --ribbon auto --replace-eyes --horror-calm soft --timeout-mult 2 --caution-hints "
    "--cute-particles sparkle --cheek-blush --mini-mascot fox --speaker-symbol --cute-audio cute"
).split()
ART = ("Asset/mod/skin_", "Asset/mod/eyes_", "Asset/mod/shape_")  # 모드를 켜야 깔리는 그림(색 스킨 · 눈알 · 꼴 스킨)
CACHES = ("skins/cache", "assets/cutout")
OLD_CACHES = (*CACHES, "ribbon/cache", "cute/cache", "assets/cutout_v2", "assets/cute_cutout")
# 옛 판의 진짜 업데이트 코드로 새 ZIP 을 풀고 넘겨받는 부분을 그대로 불러요(내려받기만 빼요)
OLD_UPDATE = """
import sys, argparse, hashlib
from pathlib import Path
root, zip_path, game = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ver = sys.argv[4]
sys.path.insert(0, str(root / "scripts"))
import install as old
target = root / "updates" / f"v{ver}"
old._extract_update_atomically(root, zip_path, root / "updates", target, ver,
    hashlib.sha256(zip_path.read_bytes()).hexdigest(),
    (root / "backup", root / "install.bat", root / "restore.bat", root / "play.bat"))
args = argparse.Namespace(no_text=False, no_fonts=False, no_images=False, no_shader=False,
                          force_version=False, yes=True, name_mode=None)
raise SystemExit(old._run_forwarded_installer(target / "scripts" / "install.py", root / "backup", game, args))
"""


def engine_text(root: Path, game: Path) -> tuple[str, str, list]:
    """(끼워 넣은 처음 값 · 재료 목록을 뺀 엔진 글, 재료 목록, 게임 안에서 고른 값)."""
    code = (
        "import json, re, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1])\n"
        "import mod_manager as mm; from ingame import patch_ingame_menu as p\n"
        "g = Path(sys.argv[2]); js, _ = p.decrypt_engine_cg((g / 'Asset/script/engine.cg').read_bytes())\n"
        "idx = re.search(r'(?m)^ *var EMBEDDED_INDEX = .*$', js).group(0)\n"
        "print(json.dumps([re.sub(r'(?m)^ *var EMBEDDED_(INDEX|DEFAULTS) = .*$', '', js), idx, mm._read_ingame_save_cfg(g)]))\n"
    )
    r = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code, str(root / "mods"), str(game)], check=True,
                       capture_output=True, text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return tuple(json.loads(r.stdout.strip().splitlines()[-1]))


def skin_files(files: dict) -> list[str]:
    """모드가 풀어 둔 그림 · 꼴 전용 글꼴과 고른 값이에요. 일반 글꼴과 견본은 한패에 남아요."""
    return [k for k in files if k.startswith(ART) or k == "Asset/save/touqi_mod_cfg"
            or (k.startswith("Asset/mod/fonts/") and k.split("/")[3].endswith("hd"))]


def missing_shape_files(mods: Path, installed: dict, looks: list[str], shapes: list[str]) -> set[str]:
    """색 폴더만 있어도 통과하지 않도록 만든 그림 한 장과 고해상도 글꼴 한 쪽까지 대조해요."""
    cache = mods / "skins" / "cache"
    needed = set()
    for shape in shapes:
        for look in looks:
            folder = f"shape_{shape}/{look}"
            needed.update(f"Asset/mod/{folder}/{fp.name}" for fp in (cache / folder).glob("*.png"))
        source = json.loads((mods / "skins" / shape / "skin.json").read_text(encoding="utf-8-sig"))
        face = source.get("text", {}).get("face")
        if face:
            needed.add(f"Asset/mod/fonts/{face}hd/52.xfi")
            needed.update(f"Asset/mod/fonts/{face}hd/{fp.name}" for fp in (mods / "assets" / "fonts" / f"{face}hd").glob("52-*.png"))
    return needed.difference(installed)


def main() -> int:
    ap = argparse.ArgumentParser(description="한패 + 모드팩 시험(가짜 게임 폴더)")
    for name in ("--zip", "--old-zip", "--prev-zip", "--old-mods", "--sandbox"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--work-dir", type=Path, default=default_work_dir())
    a = ap.parse_args()
    box = a.sandbox.resolve()
    if box.exists() and any(box.iterdir()):
        ap.error("시험 폴더가 비어 있지 않아요. 새 이름을 주세요.")
    return 0 if in_box(box, lambda: check(a, box)) else 1


def check(a: argparse.Namespace, box: Path) -> bool:
    with zipfile.ZipFile(a.zip) as z:
        version = json.loads(z.read("patch-data/meta.json"))["patch_version"]
    fails: list[str] = []
    env = box_env(box)

    def expect(name: str, ok: bool, detail: object = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}{f' — {detail}' if detail else ''}", flush=True)
        if not ok:
            fails.append(name)

    def run(*cmd: object, want: int = 0) -> str:
        r = subprocess.run(
            [str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = r.stdout + r.stderr
        if r.returncode != want:
            expect(f"종료 코드 {want}", False, f"{cmd[1:4]} → {r.returncode}\n{out[-2500:]}")
        return out

    def py(script: Path, *args: object, want: int = 0) -> str:
        return run(sys.executable, "-B", script, *args, want=want)

    def bat(path: Path, *args: object, want: int = 0) -> str:
        return run("cmd", "/d", "/c", path, *args, want=want)

    def diff(x: dict[str, str], y: dict[str, str]) -> list[str]:
        return sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))

    def without_mods(snap: dict[str, str]) -> dict[str, str]:
        return {k: v for k, v in snap.items() if not k.startswith("Asset/mod/") and k != "Asset/save/touqi_mod_cfg"}

    def new_game(name: str) -> Path:
        """원본 백업으로 만든 `steamapps/common/頭七`. data00~01 과 셰이더 전부까지 원본이에요."""
        lib = box / name / "steamapps"
        game = lib / "common" / "頭七"
        make_game(a.work_dir, game)
        state = a.work_dir / "backups" / "mods"
        for e in json.loads((state / "manifest.json").read_text(encoding="utf-8"))["files"]:
            dst = game / e["game_rel_path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(state / e["backup_rel_path"], dst)
        (game / "Asset" / "save").mkdir()
        (game / "Asset" / "save" / "save-user").write_bytes(b"my save")
        (game / "Touqi.exe").write_bytes(b"fake")
        set_build(game, BUILD)
        return game

    def set_build(game: Path, build: str) -> None:
        acf = game.parent.parent / f"appmanifest_{APPID}.acf"
        acf.write_text(f'"AppState"\n{{\n\t"appid"\t\t"{APPID}"\n\t"buildid"\t\t"{build}"\n}}\n', encoding="utf-8")

    def packs_ok(game: Path) -> bool:
        data = game / "Asset" / "data"
        entries, _, _ = load_index_and_map(data)
        try:
            for i in range(6):
                check_pack_contiguity(entries, i, (data / f"data{i:02d}.bin").stat().st_size)
        except ValueError as exc:
            print(exc)
            return False
        return True

    def unzip(src: Path, dst: Path) -> Path:
        with zipfile.ZipFile(src) as z:
            z.extractall(dst)
        return dst

    def decor(game: Path) -> list[str]:
        """게임 폴더에 남은 옛 꾸미기 파일(직접 넣은 파일은 빼고)."""
        found = (k.split("/") for k in snapshot(game) if k.startswith("Asset/mod/"))
        return ["/".join(x) for x in found if len(x) == 4 and mods_link.is_retired_file(x[2], x[3])]

    def old_looks(game: Path) -> list[str]:
        """없앤 스킨(색 · 꼴)의 그림."""
        return [k for k in snapshot(game) if k.startswith("Asset/mod/") and mods_link.is_retired_dir(k.split("/")[2])]

    def saved_cfg(root: Path, game: Path) -> dict:
        """`Asset/save/touqi_mod_cfg` 를 풀기만 한 값(옛 이름을 버리기 전 그대로)."""
        code = (
            "import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from ingame import xor_codec as x\n"
            "g = Path(sys.argv[2]); key = x.derive_key_from_paths(engine_path=g / 'Asset/script/engine.cg', config_path=g / 'Asset/config.bin')\n"
            "print(json.dumps(json.loads(x.pingpong_xor((g / 'Asset/save/touqi_mod_cfg').read_bytes(), key).decode('utf-8'))))\n"
        )
        return json.loads(run(sys.executable, "-B", "-X", "utf8", "-c", code, root / "mods", game).strip().splitlines()[-1])

    def copy_caches(src: Path, dst: Path, rels: tuple[str, ...] = CACHES) -> None:
        for rel in rels:
            if (src / rel).is_dir():
                shutil.copytree(src / rel, dst / rel, dirs_exist_ok=True)

    def old_setup(name: str, mod_args: tuple[str, ...] | list[str] = OLD_ARGS) -> tuple[Path, dict[str, str], Path]:
        """옛 한패와 옛 모드팩을 따로 깔아 쓰던 PC."""
        game = new_game(name)
        base = snapshot(game)
        root = unzip(a.old_zip, box / name / "touqi-ko-patch")
        py(root / "scripts" / "install.py", "--yes", "--no-update", "--game-dir", game)
        mods = box / name / "touqi-mods"
        shutil.copytree(a.old_mods, mods, ignore=shutil.ignore_patterns(".git", "backups", "data", "__pycache__"))
        py(mods / "mod_manager.py", "apply", "--game-dir", game, *mod_args)
        expect(f"[{name}] 옛 한패 + 옛 모드팩이 깔렸어요", (mods / "backups/active-mods.json").is_file() and packs_ok(game))
        return game, base, root

    def quiet_for(game: Path) -> tuple[object, ...]:
        return "--yes", "--no-update", "--game-dir", game

    # ---- 가. 새 사용자
    game = new_game("fresh")
    base = snapshot(game)
    root = unzip(a.zip, box / "fresh" / f"touqi-ko-patch-v{version}")
    mm = root / "mods" / "mod_manager.py"
    quiet = ("--yes", "--no-update", "--game-dir", game)
    bat(root / "install.bat", *quiet, "--no-mod-menu")
    plain = snapshot(game)
    bat(root / "install.bat", *quiet)
    expect("[가] 설정 화면을 뺀 사람은 다음에도 빼 줘요", not diff(plain, snapshot(game)))
    bat(root / "install.bat", *quiet, "--mod-menu")
    ko, ko_eng = snapshot(game), engine_text(root, game)
    menu = ["Asset/font/msyi.ttf", "Asset/mod/audio/silence.mp3", "Asset/mod/mod-index.json", "Asset/mod/msyi.original.ttf", "Asset/script/engine.cg", "Asset/shader/bitmap.cmgl"]
    fonts = [k for k in ko if k.startswith("Asset/mod/preview/")]  # 설정 창의 그림
    expect("[가] 게임 안에서 고르는 글꼴이 들어가고 그 자리의 원본을 챙겨 둬요", ko["Asset/mod/msyi.original.ttf"] == plain["Asset/font/msyi.ttf"] != ko["Asset/font/msyi.ttf"])
    d = [k for k in diff(plain, ko) if k not in fonts]
    expect("[가] 한패만 깔아도 게임 안 설정 화면이 들어가요(그림 말고 바뀌는 것은 여섯뿐)", d == menu and fonts, d)
    expect("[가] 한패 설치", packs_ok(game) and bool(diff(base, ko)), f"바뀐 파일 {len(diff(base, ko))}개")
    py(mm, "apply", "--game-dir", game, *MOD_ARGS)
    modded = snapshot(game)
    packs = [k for k in ko if k.startswith("Asset/data/")]
    expect("[가] 모드를 켜도 팩은 한패 그대로예요(한자 이름 그림까지)", all(ko[k] == modded[k] for k in packs))
    eng = engine_text(root, game)
    out = bat(root / "install.bat", *quiet)
    d = [k for k in diff(modded, snapshot(game)) if k not in ("Asset/mod/mod-index.json", "Asset/script/engine.cg")]
    same = [a == b for a, b in zip(eng, engine_text(root, game))]
    expect("[가] 한패를 다시 깔아도 쓰던 모드 · 고른 값 · 재료 목록이 이어져요",
           not d and all(same) and eng[2]["theme"] != "original" and "이어서 얹었어요" in out, (d, same))
    act = json.loads((root / "backup/mods/active-mods.json").read_text(encoding="utf-8"))
    expect("[가] 덮어 깐 뒤에도 모드가 켜져 있다고 적혀요", act["mode"] == "modded" and act["options"]["theme"] == "meok", act["mode"])
    expect("[가] 글꼴을 안 바꿨으면 글꼴이 빠졌다고 하지 않아요", "글꼴은 빠졌으니" not in out)
    skins = sum(k.startswith(("Asset/mod/skin_", "Asset/mod/eyes_")) for k in modded)
    expect("[가] 스킨 그림이 깔리고 없앤 꾸미기는 안 깔려요", skins > 500 and not decor(game), (skins, len(decor(game))))
    expect("[가] 상태는 한패 백업 안에 있어요", (root / "backup/mods/active-mods.json").is_file() and not (root / "mods/backups").exists())
    mods = root / "mods"
    looks = [p["id"] for p in json.loads((mods / "ingame/palettes.json").read_text(encoding="utf-8"))["palettes"]
             if p["status"] == "ready" and p["id"] != "original"]  # 원작 색과 짝인 꼴은 없어요
    shapes = [p.parent.name for p in mods.glob("skins/*/skin.json") if json.loads(p.read_text(encoding="utf-8"))["status"] == "ready"]
    want = {f"Asset/mod/shape_{s}/{look}" for s in shapes for look in looks}
    have = {k.rsplit("/", 1)[0] for k in modded if k.startswith("Asset/mod/shape_")}
    expect("[가] 꼴 스킨 그림이 꼴마다 · 색마다 깔려요", shapes and have == want, f"꼴 {len(shapes)} × 색 {len(looks)} · {sorted(have ^ want)[:4]}")
    missing = missing_shape_files(mods, modded, looks, shapes)
    expect("[가] 꼴 전용 글꼴과 색별 그림이 모두 깔려요", not missing, sorted(missing)[:5])
    expect("[가] 스킨을 고르면 색과 꼴이 한 벌로 켜져요", (eng[2]["theme"], eng[2]["shape"]) == ("meok", "maedan"), eng[2])
    index = game / "Asset/mod/mod-index.json"
    first = index.read_bytes()
    py(mm, "apply", "--game-dir", game, *MOD_ARGS)
    d = [k for k in diff(modded, snapshot(game)) if k != "Asset/mod/mod-index.json"]
    same_index = first == index.read_bytes()
    expect("[가] 다시 적용해도 결과가 같아요", not d and same_index, d)
    py(mm, "restore", "--target", "ko", "--game-dir", game)
    now = snapshot(game)
    d = [k for k in diff(ko, now) if k not in ("Asset/mod/mod-index.json", "Asset/script/engine.cg")]
    expect("[가] 모드만 빼면 막 깐 한패(게임 안 설정 화면 있음)와 같아요", not d and "Asset/mod/mod-index.json" in now, d)
    left = skin_files(now)
    expect("[가] 풀어 둔 스킨 그림 · 고른 값은 남지 않아요", not left, len(left))
    py(mm, "apply", "--game-dir", game, *MOD_ARGS, "--name-mode", "pinyin")
    pinyin = snapshot(game)
    py(mm, "restore", "--target", "ko", "--game-dir", game)
    expect("[가] 모드에서 고른 이름 표기는 원복해도 그대로예요", all(snapshot(game)[k] == pinyin[k] for k in ko if k.startswith("Asset/data/"))
           and pinyin["Asset/data/data04.bin"] != ko["Asset/data/data04.bin"])
    out = py(root / "scripts" / "install.py", "--yes", "--no-update", "--game-dir", game)
    expect("[가] 다시 깔아도(자동 업데이트) 고른 표기를 써요", "인물 이름 표기: 중국어 발음" in out)
    py(mm, "restore", "--target", "ko", "--name-mode", "hanja", "--game-dir", game)
    py(mm, "apply", "--game-dir", game, "--no-ingame-menu", "--theme", "meok", "--font", "gothic", "--horror-calm", "zero")
    expect("[가] 팩에 직접 굽는 방식 · 다른 글꼴도 돼요", packs_ok(game))
    bat(root / "install.bat", *quiet)
    d = [k for k in diff(without_mods(ko), without_mods(snapshot(game))) if k != "Asset/script/engine.cg"]
    expect("[가] 모드 위에 한패를 다시 깔면 한패 설치 직후와 같아요(끼워 넣은 재료 목록만 달라요)",
           not d and engine_text(root, game)[0] == ko_eng[0], d)
    py(mm, "apply", "--game-dir", game, "--no-ingame-menu", "--theme", "meok", "--horror-calm", "zero")
    set_build(game, "99999999")
    before = snapshot(game)
    out = bat(root / "restore.bat", "--game-dir", game, want=1)
    expect("[라] 게임이 업데이트됐으면 멈추고 안내해요", not diff(before, snapshot(game)) and "무결성 검사" in out)
    set_build(game, BUILD)
    bat(root / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[가] restore.bat 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")
    bat(root / "install.bat", *quiet)
    py(mm, "apply", "--game-dir", game, *MOD_ARGS)
    py(mm, "restore", "--target", "original", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[가] 모드팩의 원작 복구 뒤 원본과 다른 파일 0개", not d, d)
    out = py(root / "mods/companion/build_data.py", "--steam-dir", game, "--out-dir", box / "fresh/companion-data")
    expect("[가] 컴패니언 자료가 만들어져요", len(list((box / "fresh/companion-data").glob("*.json"))) == 5)
    gl = json.loads((box / "fresh/companion-data/glossary.json").read_text(encoding="utf-8"))
    expect("[가] 용어 풀이 148개와 인물 설명이 들어 있어요", len(gl["terms"]) == 148 and all(t["note_hanja"] for t in gl["terms"]) and gl["meta"]["note_count"] >= 300, gl["meta"])

    # ---- 나. 기존 사용자 + 자동 업데이트
    game, base, root = old_setup("update")
    old_state = snapshot(box / "update" / "touqi-mods" / "backups")
    active = json.loads((box / "update/touqi-mods/backups/active-mods.json").read_text(encoding="utf-8"))
    for name, keep in (("v1.1.8", "backup/original"), ("v1.1.9", "scripts")):  # 예전 업데이트가 남긴 옛 판 폴더
        (root / "updates" / name / keep).mkdir(parents=True)
        (root / "updates" / name / ".verified.json").write_text("{}", encoding="utf-8")
    run(sys.executable, "-B", "-c", OLD_UPDATE, root, a.zip.resolve(), game, version)
    left = sorted(p.name for p in (root / "updates").iterdir() if p.name != "_tmp")
    expect("[나] 옛 판 폴더는 치우고 원본 백업이 든 것은 남겨요", left == sorted(["v1.1.8", f"v{version}"]), left)
    expect("[나] 업데이트 뒤 팩이 맞고 새 한패 그대로예요", packs_ok(game) and all(snapshot(game)[k] == ko[k] for k in packs))
    expect("[나] 업데이트한 판에도 용어 풀이가 있어요", (root / f"updates/v{version}/patch-data/companion-notes.json").is_file())
    state = json.loads((root / "backup/mods/active-mods.json").read_text(encoding="utf-8"))
    expect("[나] 고른 옵션을 이어받았어요", all(state["options"][k] == v for k, v in active["options"].items() if k != "name_mode")
           and state["mode"] == ("modded" if active["ingame_menu"] else "ko_vanilla"), (state["mode"], state["options"]))
    expect("[나] 옛 모드팩 폴더는 그대로예요", not diff(old_state, snapshot(box / "update" / "touqi-mods" / "backups")))
    here = root / "updates" / f"v{version}"
    text = {p.name: p.read_text(encoding="utf-8") for p in root.glob("*.bat")}
    expect("[나] 바깥 실행 파일이 새 판을 가리켜요", {"모드-설정.bat", "원복.bat", "컴패니언-열기.bat"} <= set(text)
           and all(f"updates\\v{version}\\" in text[n] for n in text if n not in ("install.bat", "play.bat", "restore.bat")), sorted(text))
    copy_caches(box / "fresh" / f"touqi-ko-patch-v{version}" / "mods", here / "mods")
    py(here / "mods" / "mod_manager.py", "apply", "--game-dir", game, *MOD_ARGS)
    expect("[나] 새 판에서 모드가 다시 켜져요", packs_ok(game) and all(snapshot(game)[k] == modded[k] for k in packs))
    bat(root / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[나] 바깥 restore.bat 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")

    # ---- 다. 새 폴더에 새로 푼 기존 사용자
    game, base, _ = old_setup("beside")
    root = unzip(a.zip, box / "beside" / f"touqi-ko-patch-v{version}")
    out = bat(root / "install.bat", "--yes", "--no-update", "--game-dir", game)
    expect("[다] 옆 폴더의 백업 둘을 이어받아요", out.count("이어받았어요") == 2 and packs_ok(game))
    bat(root / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[다] 복구 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")

    # ---- 바. v1.2.4 의 꾸미기를 전부 켜 둔 사용자(ZIP 안 모드 매니저로)
    game, old_root, retired = new_game("decor"), unzip(a.old_zip, box / "decor" / "old"), set(json.loads(
        (Path(__file__).resolve().parent.parent / "mods/ingame/options/50-ease.json").read_text(encoding="utf-8"))["retired"])
    base = snapshot(game)
    old_mm = old_root / "mods" / "mod_manager.py"
    copy_caches(a.old_mods, old_root / "mods", OLD_CACHES)
    py(old_root / "scripts" / "install.py", *quiet_for(game))
    py(old_mm, "apply", "--game-dir", game, *OLD_ARGS)
    on = snapshot(game)
    size = lambda: sum(p.stat().st_size for p in (game / "Asset/mod").rglob("*") if p.is_file())  # noqa: E731
    before_size, before_n = size(), len(decor(game))
    old_cfg = saved_cfg(old_root, game)
    expect("[바] 옛 판의 꾸미기가 전부 켜져 있어요", before_n > 2000 and len(retired & old_cfg.keys()) >= 5
           and old_cfg["ribbon"] is True, f"{before_n:,}개 · {sorted(retired & old_cfg.keys())}")
    # 더 옛 판 이름도 실제로 구판이 만든 내용과 일치해야 거둬요.
    legacy_cache = old_root / "mods"
    ribbon = next((legacy_cache / "ribbon/cache").glob("Graphics_*/*.png"))
    shutil.copyfile(ribbon, game / "Asset/mod/ribbon/0123456789ab.png")
    (game / "Asset/mod/blush/0001.png").chmod(stat.S_IREAD)
    # 바-1: 자동 업데이트만 해도 그림이 사라져요
    out = run(sys.executable, "-B", "-c", OLD_UPDATE, old_root, a.zip.resolve(), game, version)
    new_root = old_root / "updates" / f"v{version}"
    expect("[바] 새 판을 깔면 옛 꾸미기 파일이 0개예요", not decor(game) and "옛 꾸미기" in out, decor(game)[:3])
    expect("[바] 옛 꾸미기 폴더도 안 남아요", not [d for d in mods_link.RETIRED_DIRS if (game / "Asset/mod" / d).exists()])
    now = engine_text(new_root, game)
    eyes = lambda: {k: v for k, v in snapshot(game).items() if k.startswith("Asset/mod/eyes_")}  # noqa: E731
    expect("[바] 옛 장미 눈알은 사라지고 「눈알 바꾸기」는 켜진 채 이어져요", any(k.startswith("Asset/mod/eyes_") for k in on)
           and not eyes() and now[2]["replaceEyes"] is True, len(eyes()))
    expect("[바] 스탠딩은 원작 경로로 돌아가고 옛 스킨은 두칠 테마 스킨으로 이어지며 다른 설정은 그대로예요", "standing" not in now[1] and not retired & now[2].keys()
           and (now[2]["theme"], now[2]["shape"]) == ("meok", "maedan") and now[2]["qteMult"] == 2 and now[2]["cuteAudio"] == "mute_horror", now[2])
    expect("[바] 옛 스킨 그림이 안 남아요", not old_looks(game), old_looks(game)[:3])
    # 바-2: 모드 설정에서 다시 적용하면 저장된 설정 파일에서도 빠져요
    copy_caches(box / "fresh" / f"touqi-ko-patch-v{version}" / "mods", new_root / "mods")
    py(new_root / "mods/mod_manager.py", "apply", "--game-dir", game, *MOD_ARGS)
    cfg = saved_cfg(new_root, game)
    want = {k: v for k, v in modded.items() if k.startswith("Asset/mod/eyes_")}
    looks = json.loads((new_root / "mods/ingame/palettes.json").read_text(encoding="utf-8"))["palettes"]
    looks = {f"eyes_{p['id']}" for p in looks if p["status"] == "ready" and p["id"] != "original"}
    expect("[바] 다시 적용하면 스킨 색 눈알이 모든 스킨에 깔려요", eyes() == want and {k.split("/")[2] for k in want} == looks
           and not set(want.values()) & {v for k, v in on.items() if k.startswith("Asset/mod/eyes_")} and cfg["replaceEyes"] is True, len(want))
    expect("[바] 저장된 설정 파일에서도 없앤 항목이 빠져요", not retired & cfg.keys() and cfg["theme"] == "meok", sorted(cfg))
    print(f"       Asset/mod: {before_size:,}B → {size():,}B")
    py(new_root / "mods/mod_manager.py", "restore", "--target", "ko", "--game-dir", game)
    left = skin_files(snapshot(game))
    expect("[바] 모드만 뺀 뒤 스킨 그림 0개 · 게임 안 설정 화면은 있어요", not left and (game / "Asset/mod/mod-index.json").is_file(), left[:3])
    bat(old_root / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[바] 원작 복구 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")
    # 바-3: 옛 판으로 켠 채 새 판을 거치지 않고 새 원복을 눌러도 돼요
    py(old_root / "scripts" / "install.py", *quiet_for(game))
    py(old_mm, "apply", "--game-dir", game, *OLD_ARGS)
    expect("[바] 옛 판에서 다시 켰어요", len(decor(game)) == before_n, len(decor(game)))
    bat(old_root / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[바] 옛 판이 만든 것을 새 판의 복구로 바로 걷어도 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")
    # 바-4: 옛 판의 첫 적용이 그림만 풀다 끊겨 우리 표시가 없는 폴더
    samples = {
        "ribbon/0000.png": ribbon, "cute/cursor_heart.png": legacy_cache / "cute/cache/sprites/cursor_heart.png",
        "audio/ui_click.mp3": legacy_cache / "cute/cache/audio/ui_click.mp3",
        "blush/.0001.png.tmp.1.2": legacy_cache / "cute/cache/blush/0001.png",
    }
    # 파일 이름은 옛 판과 같지만 내용을 바꾼 자료를 원래 게임의 일부로 놓아요.
    edits = {"ribbon/0002.png", "cute/sticker_tear.png", "audio/ui_hover.mp3", "blush/0002.png"}
    for rel in edits:
        (game / "Asset/mod" / rel).parent.mkdir(parents=True, exist_ok=True)
        (game / "Asset/mod" / rel).write_bytes(b"cut")
    expected = base | {f"Asset/mod/{rel}": sha256_file(game / "Asset/mod" / rel) for rel in edits}
    for rel, src in samples.items():
        shutil.copyfile(src, game / "Asset/mod" / rel)
    bat(new_root / "install.bat", *quiet_for(game), "--mod-menu", "--backup-dir", old_root / "backup")
    after = snapshot(game)
    expect("[바] 끊긴 구판의 파일만 걷고 같은 이름의 사용자 편집본은 보존해요",
           set(decor(game)) == {f"Asset/mod/{rel}" for rel in edits}
           and all(after.get(f"Asset/mod/{rel}") == expected[f"Asset/mod/{rel}"] for rel in edits), decor(game))
    bat(old_root / "restore.bat", "--game-dir", game)
    d = diff(expected, snapshot(game))
    expect("[바] 복구 뒤 게임 원본과 사용자 편집본까지 다른 파일 0개", not d, d or f"{len(expected)}개 비교")

    # ---- 사. 1.4.2의 옛 스킨 또는 1.5.2의 두칠 테마 스킨을 쓰던 사용자
    game, prev = new_game("prev"), unzip(a.prev_zip, box / "prev" / "touqi-ko-patch")
    palettes = json.loads((prev / "mods/ingame/palettes.json").read_text(encoding="utf-8"))["palettes"]
    has_meok = any(p["id"] == "meok" for p in palettes)
    previous_theme = "meok" if has_meok else "princess"
    base = snapshot(game)
    bat(prev / "install.bat", *quiet_for(game))
    copy_caches(box / "fresh" / f"touqi-ko-patch-v{version}" / "mods", prev / "mods")
    py(prev / "mods/mod_manager.py", "apply", "--game-dir", game, *(MOD_ARGS if has_meok else PREV_ARGS))
    (prev / "backup/mods/look.json").write_text('{"hue": "ikki", "tone": "night"}', encoding="utf-8")  # 바깥 창에서 고른 색
    code = (  # 명령으로는 못 고르고 게임 안에서만 고르는 값. 다시 적용해도 남아야 해요
        "import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); from ingame import xor_codec as x\n"
        "g = Path(sys.argv[2]); key = x.derive_key_from_paths(engine_path=g / 'Asset/script/engine.cg', config_path=g / 'Asset/config.bin')\n"
        "fp = g / 'Asset/save/touqi_mod_cfg'; cfg = json.loads(x.pingpong_xor(fp.read_bytes(), key).decode('utf-8'))\n"
        "cfg.update(textSpeed='fast', textColor='warm', dim=20); fp.write_bytes(x.pingpong_xor(json.dumps(cfg).encode('utf-8'), key))\n"
    )
    run(sys.executable, "-B", "-X", "utf8", "-c", code, prev / "mods", game)
    art = lambda: {k: v for k, v in snapshot(game).items() if k.startswith(("Asset/mod/skin_", "Asset/mod/eyes_"))}  # noqa: E731
    active = lambda: json.loads((prev / "backup/mods/active-mods.json").read_text(encoding="utf-8"))  # noqa: E731
    art0, act0, cfg0 = art(), active(), engine_text(prev, game)[2]
    expect("[사] 앞 판에 모드가 켜져 있어요", act0["mode"] == "modded" and cfg0["theme"] == previous_theme and (cfg0["textSpeed"], cfg0["textColor"]) == ("fast", "warm")
           and cfg0["dim"] == 20 and len(art0) > 800, (len(art0), cfg0["textColor"]))
    run(sys.executable, "-B", "-c", OLD_UPDATE, prev, a.zip.resolve(), game, version)
    here = prev / "updates" / f"v{version}"
    text, _, cfg1 = engine_text(here, game)
    added = {k: v for k, v in cfg1.items() if k not in cfg0}
    code = "import json, sys; sys.path.insert(0, sys.argv[1]); from ingame import settings; print(json.dumps(settings.default_cfg()))"
    first = json.loads(run(sys.executable, "-B", "-W", "ignore", "-X", "utf8", "-c", code, here / "mods").strip().splitlines()[-1])
    skin = {"v": first["v"], "theme": "meok", "shape": "maedan", "font": first["font"], "softDots": "off"}  # 옛 스킨 이름과 따로 안 고른 글꼴 · 점무늬만 새 값으로 읽어요
    want_cfg = {**first, **{k: v for k, v in cfg0.items() if k in first}, **skin}
    kept = lambda cfg: cfg == want_cfg  # noqa: E731
    off = lambda cfg: {k: (cfg.get(k), want_cfg.get(k)) for k in cfg.keys() | want_cfg.keys() if cfg.get(k) != want_cfg.get(k)}  # noqa: E731
    expect("[사] 업데이트해도 고른 값은 그대로이고, 새 항목은 처음 값이에요", kept(cfg1), (added, off(cfg1)))
    act1 = active()
    expect("[사] 업데이트해도 고른 옵션이 이어지고 옛 스킨 그림은 사라져요", act1["mode"] == "modded" and act1["options"] == act0["options"] and not old_looks(game), (act1["options"], old_looks(game)[:3]))
    expect("[사] 바깥 창에서 고른 색이 게임 안 창으로 이어져요", 'var WINDOW_HUE = "ikki";' in text)
    looks_of = lambda: {k: v for k, v in snapshot(game).items() if k.startswith("Asset/mod/preview/look-")}  # noqa: E731
    pictures = looks_of()
    expect("[사] 게임 안 창 그림이 깔려요", bool(pictures), len(pictures))
    code = "import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import mod_manager as mm; print(json.dumps(mm.new_skins(Path(sys.argv[2]))))"
    new_skins = lambda: json.loads(run(sys.executable, "-B", "-W", "ignore", "-X", "utf8", "-c", code, here / "mods", game).strip().splitlines()[-1])  # noqa: E731
    found = new_skins()
    if has_meok:
        expect("[사] 이미 깔린 두칠 테마는 그대로 남고 설치 안내가 없어요", found == [] and art() == art0, found)
    else:
        expect("[사] 새 스킨이 아직 안 깔린 것을 알아봐요", found == ["두칠 테마 스킨"], found)
    copy_caches(box / "fresh" / f"touqi-ko-patch-v{version}" / "mods", here / "mods")
    py(here / "mods/mod_manager.py", "apply", "--game-dir", game, *MOD_ARGS)
    text, _, cfg2 = engine_text(here, game)
    expect("[사] 새 판에서 다시 적용해도 고른 스킨 · 창 색 · 도장 그림이 그대로예요", kept(cfg2) and 'var WINDOW_HUE = "ikki";' in text and looks_of() == pictures, off(cfg2))
    found = new_skins()
    expect("[사] 다시 적용하면 새 스킨 그림이 깔리고 알림이 없어져요", not found and sum(k.startswith("Asset/mod/skin_meok/") for k in art()) > 150, found)
    print(f"       스킨 · 눈알 그림: {len(art0):,}개 → {len(art()):,}개 · Asset/mod {size():,}B")
    py(here / "mods/mod_manager.py", "apply", "--game-dir", game, "--theme", "original", "--replace-eyes")
    now = engine_text(here, game)[2]
    expect("[사] 원작을 고르면 스킨이 꺼져요", (now["theme"], now["shape"]) == ("original", "original"), now)
    bat(prev / "restore.bat", "--game-dir", game)
    d = diff(base, snapshot(game))
    expect("[사] 원작 복구 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")

    # ---- 마. 옛 모드팩을 팩에 굽는 방식으로 쓰던 사용자
    baked = "--no-ingame-menu --theme pastel --ribbon auto --horror-calm zero --replace-eyes".split()
    game, base, root = old_setup("baked", baked)
    mods = box / "baked" / "touqi-mods"
    away = box / "away"
    away.mkdir()
    mods.rename(away / "touqi-mods")
    before = snapshot(game)
    out = py(unzip(a.zip, box / "baked" / "new") / "scripts/install.py", "--yes", "--no-update", "--game-dir", game,
             "--backup-dir", root / "backup", want=1)
    expect("[마] 옛 모드팩 폴더가 없으면 아무것도 안 바꾸고 안내해요", not diff(before, snapshot(game))
           and str(root.parent) in out and "무결성 검사" in out)
    (away / "touqi-mods").rename(box / "baked" / "이름 바꾼 모드 폴더")
    py(box / "baked/new/scripts/install.py", "--yes", "--no-update", "--game-dir", game, "--backup-dir", root / "backup")
    expect("[마] 이름을 바꾼 옛 모드팩 폴더도 찾아 이어받아요", packs_ok(game) and all(snapshot(game)[k] == ko[k] for k in packs))
    bat(box / "baked/new/restore.bat", "--game-dir", game, "--backup-dir", root / "backup")
    d = diff(base, snapshot(game))
    expect("[마] 복구 뒤 원본과 다른 파일 0개", not d, d or f"{len(base)}개 비교")

    print("[ALL PASS] 한패 + 모드팩 시험을 모두 통과했어요." if not fails else f"[실패] {fails}")
    return not fails


if __name__ == "__main__":
    raise SystemExit(main())
