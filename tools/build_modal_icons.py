"""게임 안 [모드 설정] 창의 도장 · 아이콘 그림을 구워요. 게임 엔진은 선을 못 그려서 PNG 로 놓아요.

  python -B tools/build_modal_icons.py          # mods/assets/preview/look-<색>-<이름>.png 를 다시 만들어요
  python -B tools/build_modal_icons.py --check  # 바꾸지 않고, 원본과 어긋났거나 그림이 빠졌으면 실패

재료는 게임 밖 창과 같아요: 색 `mods/look/look.json` · 아이콘 `icons.json` · 七 도장 `look.SEAL` · 고른 표시 `base.css` 의 `--m-stamp`.
이 넷을 바꾸면 한 번 돌려요. 원작 그림은 쓰지 않아요. 굽기에만 fonttools · Pillow 가 필요하고, 구운 그림은 커밋해요.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import io
import json
import math
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mods"))
from ingame import modal_look  # noqa: E402
from look import look  # noqa: E402
from build_look import write_outputs  # noqa: E402

OUT = ROOT / "mods" / "assets" / "preview"
STATE = ROOT / "tools" / "modal-icons.json"  # 구울 때의 재료 지문과 그림 해시
SCALE = 2        # 화면에 놓을 크기의 몇 배로 구울지. 런타임의 LOOK_PICTURE_SCALE 과 짝이에요
FINE = 8         # 이만큼 크게 그려 줄여요
RECIPE = 2       # 굽는 셈을 바꾸면 올려요
ICON_STROKE, SEAL_STROKE = 1.9, 2.6  # base.css 와 같은 값
TABS = ("brush", "book", "blind", "lantern", "incense")

Points = list[tuple[float, float]]


def _paths(svg: str) -> list[dict[str, str]]:
    return [{k: v for k, v in re.findall(r"([\w-]+)=[\"']([^\"']*)[\"']", tag)} for tag in re.findall(r"<path ([^>]*)/>", svg)]


def still(svg: str) -> list[tuple[str, str]]:
    """가만히 있을 때 보이는 획들: (종류, 길)."""
    out: list[tuple[str, str]] = []

    def walk(node: ET.Element) -> None:
        if "data-t" in node.attrib:
            return
        if node.tag == "path":
            out.append((node.attrib["class"], node.attrib["d"]))
        for child in node:
            walk(child)

    walk(ET.fromstring(f"<svg>{svg}</svg>"))
    return out


def jobs() -> dict[str, dict[str, Any]]:
    """그림 이름 → 그릴 것. 층은 [무엇(fill · line · cut), 길, 색, 선 굵기]."""
    icons = look.icons()
    seal = {p["class"]: p["d"] for p in _paths(look.SEAL)}
    css = (look.LOOK_DIR / "base.css").read_text(encoding="utf-8")
    stamp = re.search(r'--m-stamp:url\("data:image/svg\+xml,([^"]+)"\)', css)
    if not stamp:
        raise ValueError("base.css에서 도장 그림을 찾지 못했어요.")
    mark = urllib.parse.unquote(stamp[1])
    angle = re.search(r"rotate\((-?[\d.]+) 11 11\)", mark)
    paths = _paths(mark)
    if not angle or not paths or not paths[0].get("d"):
        raise ValueError("base.css에서 도장 각도나 선을 읽지 못했어요.")
    mark_turn = float(angle[1])
    out: dict[str, dict[str, Any]] = {}
    for hue in look.source()["hues"]:
        for tone in ("day", "night"):
            c = modal_look.colors(hue["id"], tone)
            out[f"look-{hue['id']}-stamp-{tone}.png"] = {"size": 18, "box": 22, "turn": mark_turn, "layers": [["fill", paths[0]["d"], c["stamp"], 0]]}
        if any(hue["day"][k] != hue["night"][k] for k in ("strip-text", "strip-icon")):
            raise ValueError(f"look.json: {hue['id']} 의 strip-text · strip-icon 은 낮밤이 같아야 해요(머리띠 그림을 한 장으로 써요)")
        ink, dot = c["stripText"], c["stripIcon"]
        # 七 도장: 획은 뚫어 두면 뒤의 머리띠가 비쳐서 낮밤에 한 장으로 돼요
        out[f"look-{hue['id']}-seal.png"] = {"size": 30, "box": 24, "turn": -3, "layers": [["fill", seal["b"], dot, 0], ["cut", seal["c"], dot, SEAL_STROKE]]}
        baked = {tuple(modal_look.solid(raw[k], raw["strip"]) for k in ("strip-ember", "strip-ember-gold")) for raw in (look.colors(hue["id"], tone) for tone in ("day", "night"))}
        if len(baked) != 1:
            raise ValueError(f"look.json: {hue['id']} 머리띠의 불씨색 · 금빛은 낮밤이 같아야 해요(머리띠 그림을 한 장으로 써요)")
        ember, gold = baked.pop()
        kinds = {"l": ("round", ink), "f": ("fill", ink), "d": ("fill", ember), "dl": ("round", ember), "g": ("fill", gold), "gl": ("round", gold)}  # icons.json 의 class
        for name in ("close", *TABS):
            layers = [[kinds[c][0], d, kinds[c][1], ICON_STROKE if kinds[c][0] == "round" else 0] for c, d in still(icons[name])]
            if not layers:
                raise ValueError(f"{name} 아이콘의 선이 비었어요.")
            out[f"look-{hue['id']}-{'close' if name == 'close' else 'tab-' + name}.png"] = {"size": 20, "box": 24, "turn": 0, "layers": layers}
    return out


def _outlines(d: str, box: int, turn: float, px: int) -> list[tuple[Points, bool]]:
    """길을 잘게 나눈 점 묶음으로(그릴 크기 · 돌린 뒤 자리). (점, 닫힌 길인지)"""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    pen = RecordingPen()
    parse_path(d, pen)
    out: list[tuple[Points, bool]] = []
    cos, sin, k, mid = math.cos(math.radians(turn)), math.sin(math.radians(turn)), px / box, box / 2

    def place(p: tuple[float, float]) -> tuple[float, float]:
        x, y = p[0] - mid, p[1] - mid
        return (x * cos - y * sin + mid) * k, (x * sin + y * cos + mid) * k

    for op, args in pen.value:
        pts = [place(p) for p in args]
        if op == "moveTo":
            out.append(([pts[0]], False))
        elif op == "lineTo":
            out[-1][0].append(pts[0])
        elif op in ("curveTo", "qCurveTo"):
            ctrl = [out[-1][0][-1], *pts]
            for i in range(1, 25):
                level, t = ctrl, i / 24
                while len(level) > 1:
                    level = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(level, level[1:])]
                out[-1][0].append(level[0])
        elif op == "closePath":
            out[-1] = (out[-1][0], True)
    return out


def _stroke(draw: Any, pts: Points, closed: bool, width: float) -> None:
    """끝이 반듯하고 모서리가 뾰족한 선(miter)."""
    line: Points = []
    for p in pts:
        if not line or math.dist(p, line[-1]) > 1e-6:
            line.append(p)
    if closed and math.dist(line[0], line[-1]) <= 1e-6:
        line.pop()
    r = width / 2
    pairs = list(zip(line, line[1:] + line[:1] if closed else line[1:]))
    dirs = [((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)) for a, b in pairs]
    for (a, b), (dx, dy) in zip(pairs, dirs):
        nx, ny = -dy * r, dx * r
        draw.polygon([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)], fill=255)
    for i in range(0 if closed else 1, len(pairs)):
        (ax, ay), (bx, by), p = dirs[i - 1], dirs[i], pairs[i][0]
        turn, along = ax * by - ay * bx, ax * bx + ay * by
        if abs(turn) < 1e-6:
            continue
        side = -r if turn > 0 else r
        one, two = (p[0] - ay * side, p[1] + ax * side), (p[0] - by * side, p[1] + bx * side)
        corner = [p, one, two]
        if (1 + along) / 2 >= 1 / 16:  # 뾰족한 끝이 선 굵기의 네 배를 넘으면 잘라요(SVG 처음 값)
            tip = side / (1 + along)
            corner.insert(2, (p[0] - (ay + by) * tip, p[1] + (ax + bx) * tip))
        draw.polygon(corner, fill=255)


def _round_stroke(draw: Any, pts: Points, closed: bool, width: float) -> None:
    """끝과 이음이 둥근 선."""
    r = width / 2
    for a, b in zip(pts, pts[1:] + pts[:1] if closed else pts[1:]):
        if (long := math.dist(a, b)) > 1e-6:
            nx, ny = -(b[1] - a[1]) / long * r, (b[0] - a[0]) / long * r
            draw.polygon([(a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny), (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny)], fill=255)
    for x, y in pts:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=255)


def paint(job: dict[str, Any]) -> Any:
    from PIL import Image, ImageChops, ImageDraw

    size = job["size"] * SCALE
    big = size * FINE
    img = None
    for kind, d, color, width in job["layers"]:
        rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        mask = Image.new("L", (big, big), 0)
        for pts, closed in _outlines(d, job["box"], job["turn"], big):
            if kind == "fill":  # 겹친 안쪽 길은 구멍이에요
                one = Image.new("L", (big, big), 0)
                ImageDraw.Draw(one).polygon(pts, fill=255)
                mask = ImageChops.difference(mask, one)
            elif kind == "round":
                _round_stroke(ImageDraw.Draw(mask), pts, closed, width * big / job["box"])
            else:
                _stroke(ImageDraw.Draw(mask), pts, closed, width * big / job["box"])
        mask = mask.resize((size, size), Image.Resampling.BOX)
        if img is None:
            img = Image.new("RGBA", (size, size), (*rgb, 0))  # 비치는 가장자리에 검은 때가 안 끼게 같은 색으로 깔아요
        if kind == "cut":
            img.putalpha(ImageChops.multiply(img.getchannel("A"), ImageChops.invert(mask)))
            continue
        layer = Image.new("RGBA", (size, size), (*rgb, 0))
        layer.putalpha(mask)
        clear = img.getchannel("A").point(lambda a: 0 if a else 255)
        img = Image.composite(layer, Image.alpha_composite(img, layer), clear)
    return img


def lanterns(all_jobs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """모드 창과 컴패니언에서 쓸 작은 등롱이에요. 어두운 탭·밝은 탭에서 모두 보이도록 바탕을 받쳐요."""
    out = {}
    for hue in look.source()["hues"]:
        name, color = hue["id"], hue["day"]["strip"]
        lamp = all_jobs[f"look-{name}-tab-lantern.png"]
        back = ["fill", "M3 0H21L24 3V21L21 24H3L0 21V3Z", color, 0]
        out[f"lantern-{name}.ico"] = {**lamp, "size": 32, "layers": [back, *lamp["layers"]]}
    return out


def fingerprint(all_jobs: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([RECIPE, SCALE, FINE, all_jobs, lanterns(all_jobs)], sort_keys=True).encode()).hexdigest()


def png_size(data: bytes) -> tuple[int, int]:
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def problems(out: Path = OUT, state_path: Path = STATE) -> list[str]:
    try:
        all_jobs = jobs()
        state = json.loads(state_path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        return [f"아이콘 원본이나 제작 기록을 확인해 주세요. {exc}"]
    if not all_jobs:
        return ["확인할 아이콘 목록이 비었어요."]
    if not isinstance(state, dict) or not isinstance(state.get("files"), dict):
        return ["아이콘 제작 기록의 파일 목록이 없거나 잘못됐어요."]
    bad = [] if state.get("source") == fingerprint(all_jobs) else ["색 · 아이콘 원본이 바뀌었는데 그림을 다시 굽지 않았어요"]
    for name, job in all_jobs.items():
        try:
            data = (out / name).read_bytes() if (out / name).is_file() else b""
        except OSError:
            bad.append(f"그림을 읽지 못했어요. {name}")
            continue
        if not data:
            bad.append(f"없어요: {name}")
        elif png_size(data) != (job["size"] * SCALE,) * 2:
            bad.append(f"크기가 달라요: {name}")
        elif hashlib.sha256(data).hexdigest() != state["files"].get(name):
            bad.append(f"구운 그림과 달라요: {name}")
    for name in lanterns(all_jobs):
        fp = look.LOOK_DIR / name
        if not fp.is_file() or hashlib.sha256(fp.read_bytes()).hexdigest() != state["files"].get(name):
            bad.append(f"탭 아이콘이 없거나 구운 그림과 달라요: {name}")
    return bad + [f"안 쓰는 그림이 남았어요: {p.name}" for p in sorted(out.glob("look-*.png")) if p.name not in all_jobs]


def main() -> int:
    ap = argparse.ArgumentParser(description="게임 안 창의 도장 · 아이콘 굽기")
    ap.add_argument("--check", action="store_true", help="바꾸지 않고 원본과 같은지만 봐요")
    if not ap.parse_args().check:
        try:
            all_jobs = jobs()
            if not all_jobs:
                raise ValueError("만들 아이콘이 비었어요.")
            outputs = {}
            for name, job in all_jobs.items():
                buffer = io.BytesIO()
                paint(job).save(buffer, format="PNG", optimize=True)
                outputs[OUT / name] = buffer.getvalue()
            for name, job in lanterns(all_jobs).items():
                buffer = io.BytesIO()
                paint(job).save(buffer, format="ICO", sizes=[(n, n) for n in (16, 24, 32, 48, 64)])
                outputs[look.LOOK_DIR / name] = buffer.getvalue()
            files = {path.name: hashlib.sha256(data).hexdigest() for path, data in sorted(outputs.items())}
            outputs[STATE] = (json.dumps({"source": fingerprint(all_jobs), "files": files}, indent=1) + "\n").encode()
            write_outputs(outputs)
            print(f"게임 안 그림 {len(all_jobs)}장과 탭 아이콘 {len(files) - len(all_jobs)}개를 구웠어요.")
        except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, ImportError) as exc:
            print(f"아이콘을 만들지 못했어요. 원본과 출력 폴더를 확인해 주세요. {exc}", file=sys.stderr)
            return 1
    bad = problems()
    print("\n".join(bad + ["python -B tools/build_modal_icons.py 를 돌려 주세요"]) if bad else "게임 안 그림과 탭 아이콘이 모두 맞아요.")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
