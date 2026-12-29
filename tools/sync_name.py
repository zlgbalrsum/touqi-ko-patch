"""제품 이름을 `config/brand.json` 한 곳에서 읽어 화면 · 문서 · 그림에 맞춰 넣어요.

  python tools/sync_name.py          # nameKo 를 고친 뒤 한 번 돌려요
  python tools/sync_name.py --check  # 바꾸지 않고, 어긋났거나 버린 이름이 남았으면 실패

`stamped` 는 지금 파일들에 들어가 있는 이름이에요. 이 도구가 적으니 손으로 고치지 않아요.
여러 제품의 이름표를 함께 두는 작업 폴더에서는 그쪽 검사도 이어 불러요. 없으면 `gone` 만 봐요.
게임 속 글자처럼 그대로 둘 자리는 까닭과 함께 `config/brand-allow.json` 에 적어요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND, ALLOW = "config/brand.json", "config/brand-allow.json"
TEXT_EXTS = {".py", ".json", ".txt", ".md", ".bat", ".cmd", ".js", ".css", ".html", ".svg", ".xml", ".yml", ".yaml", ""}
ART = "docs/play-on-phone/"
# 사람이 이름을 보는 자리. 다른 이름이 손으로 들어오면 여기서 걸려요
SHOWN = {
    "README.md": ">《{}(頭七)》<br>비공식 한국어 패치</h1>",
    "docs/head.svg": 'aria-label="{} 한국어 패치"',
    "mods/gui/index.html": "<title>{} 한국어 패치</title>",
    "mods/companion/web/index.html": "<title>{} 컴패니언</title>",
    "mods/companion/server.py": "  {} 로컬 컴패니언 서버가 켜졌어요!",
    "mods/assets/phone/guide.html": "<title>{}",
    "mods/모드-설정.bat": "title {} 모드 설정",
    "mods/컴패니언-열기.bat": "title {} 컴패니언",
    "mods/원복.bat": "title {} 되돌리기",
    "tools/build_release.py": "《{}(頭七)》 비공식 한국어 팬 패치 v",
}
JOSA = (("이에요", "예요"), ("으로", "로"), ("을", "를"), ("은", "는"), ("이", "가"), ("과", "와"))


def load(root: Path, rel: str) -> dict:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _files(root: Path) -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotepath=off", "-C", str(root), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True, check=True).stdout
    return sorted({n for n in out.decode("utf-8").split("\0") if n and Path(n).suffix.lower() in TEXT_EXTS and (root / n).is_file()})


def _kept(root: Path):
    rules = [(r["file"], re.compile(r["line"]) if r.get("line") else None) for r in load(root, ALLOW)["allow"]]

    def kept(rel: str, line: str) -> bool:
        return any((rel.startswith(f[:-1]) if f.endswith("*") else rel == f) and (rx is None or rx.search(line)) for f, rx in rules)

    return kept


def _josa(name: str, tail: str) -> str:
    """이름 바로 뒤(닫는 따옴표는 건너뛰고)의 조사를 받침에 맞춰요. 조사가 아니면 그대로 둬요."""
    close = re.match(r"[」』》”’]*", tail)[0]
    tail = tail[len(close):]
    last = (ord(name[-1]) - 0xAC00) % 28 if "가" <= name[-1] <= "힣" else 0
    for with_final, without in JOSA:
        m = re.match(rf"(?:{with_final}|{without})(?![가-힣])", tail)
        if m:
            return close + (without if last == 0 or (last == 8 and without == "로") else with_final) + tail[m.end():]
    return close + tail


def rename(line: str, old: str, new: str, gone: tuple[str, ...] = ()) -> str:
    """새 이름 안에 옛 이름이 들어 있어도 두 번 바뀌지 않게, 긴 쪽부터 찾아요. 옛 이름을 품은 버린 이름은 반만 바꾸지 않고 검사에 남겨요."""
    rx, out = re.compile("|".join(map(re.escape, sorted({old, new, *gone}, key=len, reverse=True)))), ""
    while m := rx.search(line):
        out += line[:m.start()] + (new if m[0] in (old, new) else m[0])
        line = _josa(new, line[m.end():]) if m[0] == old else line[m.end():]
    return out + line


def _word(word: str) -> str:
    return rf"(?<![가-힣]){re.escape(word)}" if re.search("[가-힣]", word) else rf"(?<![A-Za-z0-9_-]){re.escape(word)}(?![A-Za-z0-9_-])"


def _shared_check() -> Path | None:
    """작업 폴더의 공용 이름 검사. 저장소만 받은 PC 에는 없어요."""
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
    told = os.environ.get("WORK_HUB")
    hubs = [Path(told)] if told else [p / "hub" for p in (*ROOT.parents, *(Path(git).parents if git else ()))]
    return next((f for h in hubs if (f := h / "tools/names/old-names.mjs").is_file()), None)


def _shared_problems(root: Path) -> list[str]:
    """띄어쓰기 · 대소문자가 다른 꼴과 다른 제품의 버린 이름까지 공용 검사에 맡겨요."""
    tool = _shared_check()
    if not tool:
        return []
    try:
        r = subprocess.run(["node", str(tool), "--path", str(root)], capture_output=True, text=True, encoding="utf-8", timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"공용 이름 검사를 못 돌렸어요: {exc}"]
    return [] if r.returncode == 0 else (r.stdout + r.stderr).strip().splitlines() or [f"공용 이름 검사가 {r.returncode} 로 끝났어요"]


def problems(root: Path = ROOT) -> list[str]:
    """어긋난 자리들. 비어 있으면 모두 같아요."""
    brand, kept = load(root, BRAND), _kept(root)
    name = brand["nameKo"]
    out = [] if brand["stamped"] == name else [f"{BRAND}: 이름은 「{name}」인데 파일에는 아직 「{brand['stamped']}」이에요"]
    for rel, shape in SHOWN.items():
        if shape.format(name) not in (root / rel).read_bytes().decode("utf-8"):
            out.append(f"{rel}: 「{shape.format(name)}」이 없어요")
    gone = [w for w in {*brand["gone"], brand["stamped"]} if w not in (name, brand["name"], brand["short"])]
    if gone:
        # 지금 이름도 함께 찾아 건너뛰어요. 먼저 지우면 지금 이름을 품은 버린 이름을 놓쳐요
        rx = re.compile("|".join(re.escape(w) if w == name else _word(w) for w in sorted({*gone, name}, key=len, reverse=True)))
        for rel in _files(root):
            if rel in (BRAND, ALLOW):
                continue
            for no, line in enumerate((root / rel).read_bytes().decode("utf-8", "replace").split("\n"), 1):
                word = next((m[0] for m in rx.finditer(line) if m[0] != name), None)
                if word and not kept(rel, line):
                    out.append(f"{rel}:{no}: 버린 이름 「{word}」이 남았어요")
    return out + _shared_problems(root)


def _browser() -> str | None:
    spots = [Path(os.environ.get(k, "")) / p for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe") for k in ("ProgramFiles", "ProgramFiles(x86)")]
    return next((str(p) for p in spots if p.is_file()), None)


def _redraw(root: Path, stems: list[str]) -> None:
    """GitHub 에서 보이는 PNG 를 SVG 원고에서 다시 찍어요(창은 안 떠요)."""
    exe = _browser()
    if not exe:
        raise RuntimeError(f"그림을 찍을 Edge · Chrome 이 없어요: {stems}")
    sys.path.insert(0, str(root / "tools"))
    import build_phone_guide

    # Each invocation owns a fresh profile. Never reuse or clear a user's cache folder.
    with tempfile.TemporaryDirectory(prefix="tq-", ignore_cleanup_errors=True) as tmp:
        box = Path(tmp)
        for i, stem in enumerate(stems):
            raw = build_phone_guide.picture(stem)
            w, h = re.search(rb'viewBox="0 0 (\d+) (\d+)"', raw).groups()
            page, shot = box / f"{i}.html", box / f"{i}.png"
            page.write_bytes(b'<!doctype html><meta charset="utf-8"><style>body{margin:0}svg{display:block}</style>' + raw)
            subprocess.run([exe, "--headless=new", "--mute-audio", "--disable-background-networking", "--disable-sync",
                            "--noerrdialogs", "--no-first-run", "--hide-scrollbars", "--force-color-profile=srgb", f"--user-data-dir={box / 'profile'}",
                            "--force-device-scale-factor=1.5", f"--window-size={int(w)},{int(h)}", f"--screenshot={shot}", page.as_uri()],
                           check=True, capture_output=True, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for _ in range(100):  # 브라우저가 먼저 끝났다고 하고 그림을 뒤늦게 쓰기도 해요
                data = shot.read_bytes() if shot.is_file() else b""
                if data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"):
                    break
                time.sleep(.2)
            else:
                raise RuntimeError(f"Could not capture a complete PNG for {stem}.")
            (root / ART / f"{stem}.png").write_bytes(data)


def sync(root: Path = ROOT) -> list[str]:
    """바뀐 파일 이름들을 돌려줘요. 도중에 멈추면 다시 돌리면 돼요(`stamped` 는 맨 끝에 적어요)."""
    brand, kept, touched = load(root, BRAND), _kept(root), []
    old, new = brand["stamped"], brand["nameKo"]
    if old == new:
        return []
    gone = tuple(w for w in brand["gone"] if w not in (old, new))
    for rel in _files(root):
        if rel in (BRAND, ALLOW):
            continue
        raw = (root / rel).read_bytes()
        if old.encode("utf-8") not in raw:
            continue
        lines = raw.decode("utf-8").split("\n")
        fresh = "\n".join(x if kept(rel, x) else rename(x, old, new, gone) for x in lines).encode("utf-8")
        if fresh != raw:
            (root / rel).write_bytes(fresh)
            touched.append(rel)
    subprocess.run([sys.executable, "-B", str(root / "tools" / "build_look.py")], check=True, stdout=subprocess.DEVNULL)
    drawn = [Path(r).stem for r in _files(root) if r.startswith(ART) and r.endswith(".svg") and re.search(rf"<text[^>]*>[^<]*{re.escape(new)}", (root / r).read_text(encoding="utf-8"))]
    if drawn:
        _redraw(root, drawn)
    brand["stamped"] = new
    (root / BRAND).write_bytes((json.dumps(brand, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return touched + [f"{ART}{s}.png" for s in drawn]


def main() -> int:
    ap = argparse.ArgumentParser(description="제품 이름 맞추기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 검사만 해요")
    check = ap.parse_args().check
    sys.stdout.reconfigure(errors="replace")  # type: ignore[union-attr]  # 콘솔이 못 찍는 글자가 섞인 줄에서도 멈추지 않게
    if not check:
        print(f"고친 파일: {sync() or '없음'}")
    bad = problems()
    print("\n".join(bad) or "이름이 모두 원본과 같아요.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
