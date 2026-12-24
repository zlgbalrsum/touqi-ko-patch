"""배포 ZIP 설치·재설치·실패·복구를 가짜 게임 폴더에서 끝까지 돌려 보는 시험.

진짜 Steam 폴더는 건드리지 않아요. backups/ 의 원본으로 `--sandbox` 안에 게임 폴더를 흉내 내고,
ZIP 안의 설치 스크립트를 그대로 실행해요.
통과하면 시험 폴더를 스스로 지우고, 실패하면 가장 최근 것 하나만 남겨요.

  python tools/e2e_install.py --zip build/release/새.zip --sandbox build/e2e/1 [--old-zip 이전.zip]
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import os
import shutil
import stat
import subprocess
import zipfile
from collections.abc import Callable
from pathlib import Path

from orgdat import OrgDat
from pack import GAME_BIN_PATH, check_pack_contiguity, default_work_dir, extract_logical_file, load_index_and_map, sha256_file

INJECT = """
import runpy, sys
sys.argv = [sys.argv[1]] + sys.argv[2:]
import pathlib
sys.path.insert(0, str(pathlib.Path(sys.argv[0]).resolve().parent))
src = pathlib.Path(sys.argv[0]).read_text(encoding="utf-8")
src = src.replace('if __name__ == "__main__":', '''
def _apply_bitmap_shader(plan):
    raise OSError("시험용으로 일부러 낸 오류")
if __name__ == "__main__":''')
exec(compile(src, sys.argv[0], "exec"), {"__name__": "__main__", "__file__": sys.argv[0]})
"""


FAILED_MARK = "이-시험은-실패했어요.txt"  # 이 표가 있는 폴더만 우리가 남긴 실패 상자예요


def _drop(box: Path) -> None:
    def unlock(func: Callable, path: str, _exc: object) -> None:  # 읽기 전용으로 바꿔 본 파일도 지워요
        os.chmod(path, stat.S_IWRITE)
        func(path)

    try:
        shutil.rmtree(box, onerror=unlock)
    except OSError as exc:
        print(f"[알림] 시험 폴더를 다 지우지 못했어요: {box} ({exc})")


def in_box(box: Path, test: Callable[[], bool]) -> bool:
    """상자 하나에 게임 사본이 수백 MB 예요. 통과하면 상자를 지우고, 실패하면 옆의 옛 실패 상자를 지우고 이번 것만 남겨요."""
    ok = False
    try:
        ok = test()
    except KeyboardInterrupt:
        ok = True  # 손으로 멈춘 것은 볼 것이 없어요
        raise
    finally:
        if ok:
            _drop(box)
        elif box.is_dir():
            (box / FAILED_MARK).write_text("까닭을 보고 나면 이 폴더는 지워도 돼요.\n", encoding="utf-8")
            for old in box.parent.iterdir():
                if old != box and (old / FAILED_MARK).is_file():
                    _drop(old)
            print(f"[알림] 실패한 시험 폴더를 남겨 뒀어요: {box}")
    return ok


def box_env(box: Path) -> dict[str, str]:
    """시험이 띄우는 프로세스의 환경. 임시 파일(한 번에 350MB)도 시험 상자 안에 만들어서 상자와 함께 없어지게 해요."""
    temp = box / "temp"
    temp.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("TOUQI_")}
    return env | {"PYTHONUTF8": "1", "TEMP": str(temp), "TMP": str(temp), "TMPDIR": str(temp)}


def snapshot(game: Path) -> dict[str, str]:
    return {p.relative_to(game).as_posix(): sha256_file(p) for p in sorted(game.rglob("*")) if p.is_file()}


def make_game(work: Path, game: Path) -> None:
    orig = work / "backups" / "original"
    for sub, names in {
        "data": ["filemap.bin", "data02.bin", "data03.bin", "data04.bin", "data05.bin"],
        "script": ["engine.cg"],
        "font": ["msyh.ttc"],
        "shader": ["bitmap.cmgl"],
    }.items():
        (game / "Asset" / sub).mkdir(parents=True, exist_ok=True)
        for n in names:
            shutil.copyfile(orig / n, game / "Asset" / sub / n)
    (game / "Asset" / "font" / "malgun.ttf").write_bytes(b"fake malgun for e2e" * 100)


def check_packs(game: Path) -> OrgDat:
    """위치표와 팩이 서로 맞는지 봐요(어긋나면 게임이 깨져요)."""
    data = game / "Asset" / "data"
    entries, _, _ = load_index_and_map(data)
    for i in (2, 3, 4, 5):
        check_pack_contiguity(entries, i, (data / f"data{i:02d}.bin").stat().st_size)
    raw, _, _ = extract_logical_file(GAME_BIN_PATH, data)
    return OrgDat.from_bytes(raw, verify_crc=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="배포 ZIP 설치 시험(가짜 게임 폴더)")
    ap.add_argument("--zip", type=Path, required=True)
    ap.add_argument("--old-zip", type=Path, default=None, help="먼저 깔아 둘 이전 배포본")
    ap.add_argument("--sandbox", type=Path, required=True, help="비어 있는 시험 폴더")
    ap.add_argument("--work-dir", type=Path, default=default_work_dir())
    a = ap.parse_args()
    box = a.sandbox.resolve()
    if box.exists() and any(box.iterdir()):
        ap.error("시험 폴더가 비어 있지 않아요. 새 이름을 주세요.")
    return 0 if in_box(box, lambda: check(a, box)) else 1


def check(a: argparse.Namespace, box: Path) -> bool:
    game, new, old = box / "game", box / "new", box / "old"
    make_game(a.work_dir, game)
    with zipfile.ZipFile(a.zip) as z:
        z.extractall(new)
    backup = box / "backup"
    base = snapshot(game)
    fails: list[str] = []

    def run(root: Path, *args: str, inject: bool = False, want: int = 0) -> str:
        script = root / "scripts" / "install.py"
        cmd = [sys.executable, "-B"] + (["-c", INJECT] if inject else []) + [str(script)]
        cmd += ["--game-dir", str(game), "--backup-dir", str(backup), *args]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
                           env=box_env(box), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != want:
            fails.append(f"{args}: 종료 코드 {r.returncode}(기대 {want})")
            print(r.stdout[-1500:], r.stderr[-1500:])
        return r.stdout + r.stderr

    def expect(name: str, ok: bool, detail: str = "") -> None:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}{' — ' + detail if detail else ''}")
        if not ok:
            fails.append(name)

    def diff(x: dict[str, str], y: dict[str, str]) -> list[str]:
        return sorted(k for k in x.keys() | y.keys() if x.get(k) != y.get(k))

    quiet = ("--yes", "--no-update")
    run(new, "--dry-run", *quiet)
    expect("검사만(--dry-run)은 아무것도 안 바꿔요", not diff(base, snapshot(game)) and not backup.exists())

    if a.old_zip:
        with zipfile.ZipFile(a.old_zip) as z:
            z.extractall(old)
        run(old, *quiet)
        check_packs(game)
        before = snapshot(game)
        out = run(new, *quiet, inject=True, want=1)
        d = diff(before, snapshot(game))
        expect("이전 판 위 업데이트가 도중에 실패하면 이전 판 그대로예요", not d, str(d) if d else "")
        expect("실패 안내가 나와요", "되돌립니다" in out)

    out = run(new, *quiet, "--name-mode", "hanja")
    hanja = snapshot(game)
    doc = check_packs(game)
    expect("설치(한자 독음) 뒤 팩과 위치표가 맞아요", doc.title == "두칠", f"바뀐 파일 {len(diff(base, hanja))}개")
    run(new, *quiet, "--name-mode", "hanja")
    expect("다시 설치해도 결과가 같아요", not diff(hanja, snapshot(game)))
    run(new, *quiet, "--name-mode", "pinyin")
    check_packs(game)
    d = diff(hanja, snapshot(game))
    expect("중국어 발음으로 바꿔 설치돼요", bool(d), str(d))
    out = run(new, *quiet, "--no-images", "--no-fonts")
    check_packs(game)
    now = snapshot(game)
    expect("--no-images 재설치 뒤 묵은 팩이 안 남아요", now["Asset/data/data02.bin"] == base["Asset/data/data02.bin"],
           "원본으로 되돌림" if "원본으로 되돌림" in out else "")
    run(new, "--restore")
    d = diff(base, snapshot(game))
    expect("복구하면 원본과 한 바이트도 안 달라요", not d, str(d) if d else f"{len(base)}개 파일")
    print("[ALL PASS] 설치 시험을 모두 통과했어요." if not fails else f"[실패] {fails}")
    return not fails


if __name__ == "__main__":
    raise SystemExit(main())
