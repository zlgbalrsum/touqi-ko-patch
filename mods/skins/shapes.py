"""「두칠 테마 스킨」의 꼴(모양 · 자리 · 글자) — `mods/skins/maedan/skin.json` 한 폴더예요.

그림에는 색을 박지 않고 색 이름(ROLES)만 적어요. 색은 `ingame/palettes.json` 의 meok 에서 받아요. 적는 법은 `mods/skins/README.md` 에 있어요.

  python -B mods/skins/shapes.py            # 꼴을 검사해요
  python -B mods/skins/shapes.py --sheet 폴더  # 그림을 모두 그려 봐요
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parent))
from skins import game_art  # noqa: E402

ONLY = ("maedan",)  # 옛 판 위에 덮어 풀면 없앤 꼴의 폴더가 남아 있어서, 이 이름만 읽어요
VERSION = 4  # 그리는 법이 바뀌면 올려요. 만들어 둔 그림을 다시 만들어요
ROLES = ("paper", "soft", "desk", "line", "text", "muted", "accent", "onAccent", "pair", "accentText")
PARTS = ("dialog", "name", "menu", "choice")
STATUS = ("ready", "making")
SCREENS = ("save", "log", "menu")  # 자리를 바꿔 읽을 수 있는 엔진 화면(runtime/48-shape-layout.js)
SMOOTH = 4  # 모서리를 매끈하게 하려고 이만큼 크게 그려서 줄여요
_ID = re.compile(r"[a-z]+")
_ART = re.compile(r"[a-z0-9-]+")
_FACE = ("", "notosans", "notoserif")
_ART_FACE = ("notosans", "notoserif", "gowunbatang", "kiranghaerang")  # 그림 속 글자(draw: text)의 글꼴
# 묶음마다 적을 수 있는 칸. 오타가 조용히 묻히지 않게 여기 없는 칸은 멈춰요
_KEYS = {
    "": {"name", "about", "status", "order", "density", "art", "images", "text", "dialog", "name_tag", "choice", "log", "motion", "screens"},
    "art": {"size", "layers"},
    "images": {"art", "part", "at", "window", "roles"},
    "text": {"face", "engine", "wide", "size", "spacing", "line", "color", "shadow", "reflow"},
    "dialog": {"shift", "left", "start", "right", "top", "bottom"},
    "name_tag": {"size", "least", "spacing", "color", "ground", "vertical", "align", "left", "right"},
    "choice": {"size", "spacing", "color", "x", "top", "bottom", "gap", "align", "pad", "tail", "prefix", "number", "timebar", "row", "rows"},
    "log": {"size", "spacing", "line", "color"},
    "motion": {"choice"},
}
_DRAW = {
    "box": {"rect", "round", "cut"},
    "frame": {"rect", "round", "cut", "width"},
    "gradient": {"rect", "to", "dir"},
    "mask": {"rect", "file", "grid"},
    "text": {"text", "font", "weight", "size", "center", "spacing", "anchor", "turn", "tall", "edge", "seed"},
    "game": {"pic", "rect", "file", "at", "roles", "else"},
}


def _bad(where: str, msg: str) -> None:
    raise ValueError(f"꼴 스킨 {where}: {msg}")


def _number(value: Any) -> bool:
    # 큰 정수를 실수로 바꾸면 검사 도중에 멈춰요. 게임에서도 쓸 수 있는 유한한 수만 받아요.
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _numbers(value: Any, count: int) -> bool:
    return isinstance(value, list) and len(value) == count and all(_number(v) for v in value)


def _list_of(value: Any, count: int) -> bool:
    return isinstance(value, list) and len(value) == count and all(isinstance(v, str) for v in value)


def flat_layers(layers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """겹과, 게임 그림이 없을 때 대신 그릴 겹까지 한 줄로."""
    return [one for layer in layers for one in (layer, *layer.get("else", []))]


def _check_layer(where: str, layer: dict[str, Any]) -> None:
    if not isinstance(layer, dict):
        _bad(where, "겹은 { } 꼴이어야 해요")
    kind = layer.get("draw")
    if kind not in _DRAW:
        _bad(where, f"모르는 그리기예요: {kind}")
    extra = set(layer) - _DRAW[kind] - {"draw", "role", "alpha", "erase"}
    if extra:
        _bad(where, f"{kind} 에 없는 칸이에요: {sorted(extra)}")
    pic = game_art.PICS.get(layer.get("pic")) if kind == "game" else None
    if kind == "game" and pic is None:
        _bad(where, f"모르는 게임 그림이에요: {layer.get('pic')}")
    if not layer.get("erase") and layer.get("role") not in ROLES and (pic is None or pic[1] == "mask"):
        _bad(where, f"role 은 색 이름이어야 해요(색을 박지 않아요): {layer.get('role')}")
    if kind == "game":
        if pic[1] != "mask" and not (isinstance(layer.get("file"), str) and layer["file"] and _numbers(layer.get("at"), 4)):
            _bad(where, "game 에는 가림판 file 과 그림이 놓일 at 이 있어야 해요")
        if pic[1] == "tone" and not (_list_of(layer.get("roles"), 2) and set(layer["roles"]) <= set(ROLES)):
            _bad(where, "game 의 roles 는 [어두운 색 이름, 밝은 색 이름] 이에요")
        if not isinstance(layer.get("else", []), list):
            _bad(where, "game 의 else 는 겹 목록이에요")
        for other in layer.get("else", []):
            if isinstance(other, dict) and other.get("draw") == "game":
                _bad(where, "else 에는 게임 그림을 못 써요")
            _check_layer(where, other)
    if (kind in ("box", "frame", "gradient", "game") or "rect" in layer) and not _numbers(layer.get("rect"), 4):
        _bad(where, f"{kind} 의 rect 는 [x, y, 너비, 높이] 예요")
    if any(not _number(layer[k]) for k in ("alpha", "round", "cut", "width", "size", "spacing", "turn", "tall", "edge", "seed") if k in layer):
        _bad(where, f"{kind} 의 진하기 · 크기 · 간격은 숫자예요")
    if not 0 <= layer.get("alpha", 1) <= 1:
        _bad(where, f"{kind} 의 alpha 는 0~1 이에요")
    if kind == "gradient":
        to = layer.get("to", [0, 1])
        if not _numbers(to, 2) or not all(0 <= v <= 1 for v in to):
            _bad(where, "gradient 의 to 는 진하기 0~1 두 개예요")
        if layer.get("dir", "down") not in ("down", "up", "right", "left"):
            _bad(where, "gradient 의 dir 은 down · up · right · left 예요")
    if kind == "mask" and not (isinstance(layer.get("file"), str) and layer["file"]):
        _bad(where, "mask 에는 file 이 있어야 해요")
    if kind == "mask" and "grid" in layer and not (_numbers(layer["grid"], 4) and _numbers(layer.get("rect"), 4)):
        _bad(where, "grid 는 [왼쪽, 오른쪽, 위, 아래] 이고 rect 와 같이 적어요")
    if kind == "text" and not (layer.get("text") and _numbers(layer.get("center"), 2) and layer.get("font") in _ART_FACE):
        _bad(where, f"text 에는 text · center · font({" · ".join(_ART_FACE)})가 있어야 해요")
    if kind == "text" and layer.get("anchor", "center") not in ("left", "center", "right"):
        _bad(where, "text 의 anchor 는 left · center · right 예요")


def _warn(msg: str) -> None:
    stream = sys.stderr
    if stream is None:
        return
    enc = getattr(stream, "encoding", None) or "utf-8"
    try:
        stream.write(msg + "\n")
    except UnicodeEncodeError:
        stream.write(msg.encode(enc, errors="backslashreplace").decode(enc) + "\n")
    except OSError:
        pass


def check(shape_id: str, raw: dict[str, Any]) -> dict[str, Any]:
    """skin.json 한 장을 검사하고 빈칸을 처음 값으로 채워 돌려줘요."""
    if not _ID.fullmatch(shape_id) or shape_id == "original":
        _bad(shape_id, "폴더 이름은 영문 소문자만 돼요(original 은 원작 자리예요)")
    if not isinstance(raw, dict):
        _bad(shape_id, "맨 바깥이 { } 꼴이어야 해요")
    out = {"about": "", "status": "making", "order": 99, "density": 2, "art": {}, "images": {}, "motion": {}, "screens": {}, **raw}
    for group, keys in _KEYS.items():
        if group in ("art", "images"):
            if not isinstance(out[group], dict):
                _bad(shape_id, f"{group} 는 {{ }} 꼴이어야 해요")
            rows = list(out[group].values())
        else:
            val = out if not group else out.get(group)
            if val is not None and not isinstance(val, dict):
                _bad(shape_id, f"{group} 는 {{ }} 꼴이어야 해요")
            rows = [val or {}]
        for row in rows:
            if not isinstance(row, dict):
                _bad(shape_id, f"{group or 'skin.json'} 의 항목이 {{ }} 꼴이 아니에요")
            extra = set(row) - keys
            if extra:
                _bad(shape_id, f"{group or 'skin.json'} 에 없는 칸이에요: {sorted(extra)}")
    if not isinstance(out.get("name"), str) or not out["name"].strip() or out["status"] not in STATUS:
        _bad(shape_id, "name 과 status(ready · making)를 적어 주세요")
    if not _number(out["order"]):
        _bad(shape_id, "order 는 숫자여야 해요")
    if type(out["density"]) is not int or out["density"] not in (1, 2, 3):
        _bad(shape_id, "density 는 1 · 2 · 3 이에요(4 는 가는 선이 끊겨요)")
    text = out["text"] = {"face": "", "engine": False, "wide": 1, "size": 26, "spacing": 0, "line": 39, "color": "text", "shadow": None, "reflow": False, **(out.get("text") or {})}
    if text["face"] not in _FACE:
        _bad(shape_id, f"text.face 는 {_FACE[1:]} 또는 빈칸이에요")
    if type(text["engine"]) is not bool or not _number(text["wide"]) or not 0.7 <= text["wide"] <= 1.1:
        _bad(shape_id, "text.engine 은 true · false, wide 는 0.7~1.1 이에요")
    out["dialog"] = {"shift": [0, 0], "left": 0, "right": 806, "top": 405, "bottom": 534, **(out.get("dialog") or {})}
    tag = out["name_tag"] = {"size": 0, "least": 16, "align": "center", "spacing": 0, "color": "text", "ground": "soft", "vertical": False, "left": None, "right": None, **(out.get("name_tag") or {})}
    pick = out["choice"] = {"size": 0, "spacing": 0, "color": "text", "x": None, "top": 24, "bottom": 488, "gap": 10, "align": "center",
                            "pad": 24, "tail": None, "prefix": "", "number": None, "timebar": None, "row": 0, "rows": [], **(out.get("choice") or {})}
    log = out["log"] = {"size": 0, "spacing": 0, "line": 0, "color": "", **(out.get("log") or {})}
    for where, row in (("text", text), ("name_tag", tag), ("choice", pick), ("log", log)):
        for key in ("size", "spacing", "line", "least", "top", "bottom", "gap", "pad"):
            if key in row and not _number(row[key]):
                _bad(shape_id, f"{where}.{key} 는 숫자여야 해요")
        if row["color"] and row["color"] not in ROLES:
            _bad(shape_id, f"{where}.color 는 색 이름이에요: {row['color']}")
        if row["size"] and not 14 <= row["size"] <= 32:
            _bad(shape_id, f"{where}.size 는 14~32 예요")
    if text["shadow"] is not None and (set(text["shadow"]) != {"color", "alpha", "x", "y"} or text["shadow"]["color"] not in ROLES):
        _bad(shape_id, "text.shadow 는 {color, alpha, x, y} 예요")
    if pick["align"] not in ("left", "center") or (pick["timebar"] is not None and not _numbers(pick["timebar"], 2)):
        _bad(shape_id, "choice.align 은 left · center, timebar 는 [x, y] 예요")
    if not _number(pick["row"]) or not isinstance(pick["rows"], list) or any(set(r) != {"art", "long", "pad", "room"} for r in pick["rows"]):
        _bad(shape_id, "choice.row 는 줄 높이, rows 는 {art, long, pad, room} 목록이에요")
    number = pick["number"]
    if number is not None and (set(number) != {"glyphs", "x", "size", "color"} or number["color"] not in ROLES):
        _bad(shape_id, 'choice.number 는 {"glyphs": "一二三…", "x": 번호 칸 가운데, "size", "color"} 예요')
    if tag["ground"] not in ROLES:
        _bad(shape_id, f"name_tag.ground 는 이름이 놓이는 바탕의 색 이름이에요: {tag['ground']}")
    if tag["align"] not in ("left", "center") or not 14 <= tag["least"] <= 32:
        _bad(shape_id, "name_tag.align 은 left · center, least 는 14~32 예요")
    for side in ("left", "right"):
        if tag[side] is not None and not _numbers(tag[side], 4):
            _bad(shape_id, f"name_tag.{side} 는 [x, y, 너비, 높이] 예요")
    if not _numbers(out["dialog"]["shift"], 2):
        _bad(shape_id, "dialog.shift 는 [x, y] 예요")
    motion = out["motion"].get("choice")
    if motion is not None and set(motion) != {"ms", "step", "from"}:
        _bad(shape_id, "motion.choice 는 {ms, step, from:[x, y]} 예요")
    if set(out["screens"]) - set(SCREENS):
        _bad(shape_id, f"screens 는 {SCREENS} 만 돼요")
    for name, art in out["art"].items():
        if not _ART.fullmatch(name) or not _numbers(art.get("size"), 2) or not isinstance(art.get("layers"), list):
            _bad(shape_id, f"art.{name}: 이름은 영문 소문자 · 숫자 · - 이고, size 와 layers 가 있어야 해요")
        if any(v != int(v) or not 1 <= v <= 1920 for v in art["size"]):
            _bad(shape_id, f"art.{name}: size 는 1~1920 정수예요")
        for layer in art["layers"]:
            _check_layer(f"{shape_id} art.{name}", layer)
    seen: set[str] = set()
    for path, image in out["images"].items():
        norm = path.replace("\\", "/").lower()
        if norm in seen or not norm.startswith("graphics/") or not norm.endswith((".png", ".jpg")):
            _bad(shape_id, f"images 의 이름은 겹치지 않는 Graphics/….png · jpg 예요: {path}")
        seen.add(norm)
        if image.get("art") not in out["art"] or image.get("part") not in PARTS:
            _bad(shape_id, f"{path}: art 는 위에 적은 그림, part 는 {PARTS} 예요")
        if not _numbers(image.get("at", [0, 0]), 2):
            _bad(shape_id, f"{path}: at 은 [x, y] 예요")
        roles = image.get("roles", {})
        if not {*roles, *roles.values()} <= set(ROLES):
            _bad(shape_id, f"{path}: roles 는 색 이름끼리 바꿔요")
    return out


def load(root: Path = HERE, *, strict: bool = False) -> dict[str, dict[str, Any]]:
    """모든 꼴. 순서(order)대로예요. `strict=False` 면 깨진 skin.json 하나만 경고하고 건너뛰어요."""
    found: dict[str, dict[str, Any]] = {}
    for fp in sorted(root.glob("*/skin.json")):
        shape_id = fp.parent.name
        if root == HERE and shape_id not in ONLY:
            continue
        try:
            raw = json.loads(fp.read_text(encoding="utf-8-sig"))
            found[shape_id] = check(shape_id, raw)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            if strict:
                raise
            _warn(f"[경고] 꼴 스킨 '{shape_id}' 을 읽지 못해 건너뛰었어요: {exc}")
    return dict(sorted(found.items(), key=lambda kv: (kv[1]["order"], kv[0])))


def usable(root: Path = HERE) -> dict[str, dict[str, Any]]:
    """설정 창에 내놓는 꼴."""
    return {k: s for k, s in load(root).items() if s["status"] == "ready"}


# ---- 색 -------------------------------------------------------------------

def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def contrast(a: str, b: str) -> float:
    def light(color: str) -> float:
        ch = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in _rgb(color)]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _readable(color: str, *grounds: str, least: float = 4.5) -> str:
    """바탕 위에서 읽힐 때까지 흰색이나 검정 쪽으로 조금씩 옮겨요. 새 색 스킨이 와도 글자가 묻히지 않아요."""
    worst = lambda c: min(contrast(c, g) for g in grounds)  # noqa: E731
    if worst(color) >= least:
        return color
    end = max(((255,) * 3, (0,) * 3), key=lambda e: worst("#%02x%02x%02x" % e))
    for k in range(1, 21):
        moved = "#%02x%02x%02x" % tuple(round(v + (e - v) * k / 20) for v, e in zip(_rgb(color), end))
        if worst(moved) >= least:
            return moved
    return "#%02x%02x%02x" % end


def colors(palette: dict[str, Any]) -> dict[str, str]:
    """색 스킨 하나에서 꼴이 쓰는 색 열 가지를 뽑아요. 색을 따로 정하고 싶은 판만 palettes.json 에 shape 를 적어요."""
    c, m, own = palette["colors"], palette["modal"], palette.get("shape", {})
    calm = "paperBg" in c
    out = {
        "paper": c["dialogBg"] if calm else m["panelBg"],
        "soft": c["nameBg"] if calm else m["headerBg"],
        "desk": c["inkBg"] if calm else m["pillBg"],
        "line": m["border"], "text": c["dialogText"] if calm else m["text"], "muted": m["muted"],
        "accent": m["primaryBg"], "onAccent": m["primaryText"], "pair": c.get("pair", m["primaryBorder"]),
        "accentText": c.get("accentText", m["pillActiveBg"]),
        **own,
    }
    if set(out) != set(ROLES):
        raise ValueError(f"palettes.json: {palette['id']} 의 shape 에 모르는 색 이름이 있어요: {sorted(set(out) - set(ROLES))}")
    for name, grounds in (("text", ("paper", "soft", "desk")), ("muted", ("paper",)), ("accentText", ("paper",)), ("onAccent", ("accent",))):
        out[name] = _readable(out[name], *(out[g] for g in grounds))
    return out


# ---- 그리기 ---------------------------------------------------------------

def text_file(layer: dict[str, Any], density: int) -> str:
    """그림 속 글자(text)를 미리 구워 둔 가림판 이름. 글꼴 원본은 만드는 PC 에만 있어서 tools/bake_shapes.py 가 구워 둬요."""
    own = [layer.get(k) for k in ("text", "font", "weight", "size", "spacing")] + [density]
    if more := [[k, layer[k]] for k in ("turn", "tall", "edge", "seed") if layer.get(k)]:
        own.append(more)
    key = json.dumps(own, ensure_ascii=False)
    return f"text-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]}.png"


def _outline(draw: Any, rect: list[float], k: float, round_: float, cut: float, fill: int) -> None:
    x0, y0, x1, y1 = rect[0] * k, rect[1] * k, (rect[0] + rect[2]) * k - 1, (rect[1] + rect[3]) * k - 1
    if x1 < x0 or y1 < y0:
        return
    if cut:
        c = cut * k
        draw.polygon([(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)], fill=fill)
    elif round_:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=round_ * k, fill=fill)
    else:
        draw.rectangle((x0, y0, x1, y1), fill=fill)


def _nine(mask: Any, size: tuple[int, int], grid: list[int]) -> Any:
    from PIL import Image

    left, right, top, bottom = grid
    w, h = mask.size
    if left + right > min(w, size[0]) or top + bottom > min(h, size[1]):
        raise ValueError(f"9조각 테두리 {grid} 가 그림({w}×{h})이나 놓을 크기 {size} 보다 커요.")
    xs, ys = ((0, left), (left, w - right), (w - right, w)), ((0, top), (top, h - bottom), (h - bottom, h))
    tx, ty = ((0, left), (left, size[0] - right), (size[0] - right, size[0])), ((0, top), (top, size[1] - bottom), (size[1] - bottom, size[1]))
    out = Image.new("L", size, 0)
    for (sy0, sy1), (dy0, dy1) in zip(ys, ty):
        for (sx0, sx1), (dx0, dx1) in zip(xs, tx):
            if sx1 > sx0 and sy1 > sy0 and dx1 > dx0 and dy1 > dy0:
                piece = mask.crop((sx0, sy0, sx1, sy1))
                if piece.size != (dx1 - dx0, dy1 - dy0):
                    piece = piece.resize((dx1 - dx0, dy1 - dy0), Image.Resampling.BILINEAR)
                out.paste(piece, (dx0, dy0))
    return out


def _layer_mask(folder: Path, layer: dict[str, Any], d: int) -> tuple[Any, int, int]:
    """겹 하나의 가림판과 그것이 놓이는 왼쪽 위 자리. 화면만 한 그림도 겹이 덮는 곳만 셈해요."""
    from PIL import Image, ImageDraw

    kind = layer["draw"]
    if kind in ("box", "frame"):
        x, y, w, h = layer["rect"]
        x0, y0 = math.floor(x * d), math.floor(y * d)
        full = (max(1, math.ceil((x + w) * d) - x0), max(1, math.ceil((y + h) * d) - y0))
        big = Image.new("L", (full[0] * SMOOTH, full[1] * SMOOTH), 0)
        draw, k = ImageDraw.Draw(big), d * SMOOTH
        x, y = x - x0 / d, y - y0 / d
        round_, cut = layer.get("round", 0), layer.get("cut", 0)
        _outline(draw, [x, y, w, h], k, round_, cut, 255)
        if kind == "frame":
            b = layer.get("width", 1)
            inner_cut = max(0.0, cut - b * 0.586)  # 비스듬한 변도 곧은 변과 굵기가 같게요(2 - √2)
            _outline(draw, [x + b, y + b, w - b * 2, h - b * 2], k, max(0, round_ - b), inner_cut, 0)
        return big.resize(full, Image.Resampling.BOX), x0, y0
    if kind == "gradient":
        x, y, w, h = (round(v * d) for v in layer["rect"])
        ramp = Image.linear_gradient("L")  # 위 0 → 아래 255
        turn = {"down": 0, "up": 180, "right": 90, "left": 270}[layer.get("dir", "down")]
        return ramp.rotate(turn).resize((w, h), Image.Resampling.BILINEAR), x, y
    name = layer["file"] if kind == "mask" else text_file(layer, d)
    fp = folder / "art" / name
    if not fp.is_file():
        raise ValueError(f"그림이 없어요: {fp.name}" + (" — python tools/bake_shapes.py 를 돌려 주세요" if kind == "text" else ""))
    try:
        with Image.open(fp) as im:
            got = im.getchannel("A") if im.mode in ("RGBA", "LA") else im.convert("L")
    except (SyntaxError, EOFError, zlib.error, Image.DecompressionBombError) as exc:
        raise ValueError(f"{fp.name}: 그림을 읽지 못했어요") from exc
    if kind == "text":
        cx, cy = layer["center"]
        left = {"left": 2, "center": got.width / 2, "right": got.width - 2}[layer.get("anchor", "center")]  # 가림판 양옆에는 두 점씩 비어 있어요
        return got, round(cx * d - left), round(cy * d - got.height / 2)
    x, y, w, h = (round(v * d) for v in layer["rect"])
    if kind == "mask" and "grid" in layer:
        got = _nine(got, (w, h), [round(v * d) for v in layer["grid"]])
    elif got.size != (w, h):
        raise ValueError(f"{fp.name}: {got.width}×{got.height} 인데 {w}×{h} 여야 해요(놓을 크기 × density {d})")
    return got, x, y


Mix = tuple[dict[str, Any], Any]  # 색 이름마다 점마다의 몫(합이 1), 진하기(0~1). 게임 그림의 제 색은 OWN 이름으로 색째 들어 있어요
OWN = "own"


def _game_layer(folder: Path, layer: dict[str, Any], d: int, pic: Any) -> tuple[Any, int, int, dict[str, Any]]:
    """게임 그림 겹: (가림판, x, y, 색 이름마다의 몫)."""
    import numpy as np
    from PIL import Image

    kind = game_art.PICS[layer["pic"]][1]
    if kind == "mask":
        x, y, w, h = (round(v * d) for v in layer["rect"])
        return np.asarray(pic.resize((w, h), Image.Resampling.LANCZOS), np.float32) / 255, x, y, {layer["role"]: 1}
    mask, x, y = _layer_mask(folder, {**layer, "draw": "mask"}, d)
    # 가림판이 덮는 곳에 놓일 만큼만 줄여요
    ax, ay, aw, ah = (v * d for v in layer["at"])
    kx, ky = pic.width / aw, pic.height / ah
    box = ((x - ax) * kx, (y - ay) * ky, (x + mask.width - ax) * kx, (y + mask.height - ay) * ky)
    safe = (max(0.0, box[0]), max(0.0, box[1]), min(float(pic.width), box[2]), min(float(pic.height), box[3]))
    size = (max(1, round((safe[2] - safe[0]) / kx)), max(1, round((safe[3] - safe[1]) / ky)))
    part = np.asarray(pic.resize(size, Image.Resampling.LANCZOS, box=safe), np.float32)
    left, top = round((safe[0] - box[0]) / kx), round((safe[1] - box[1]) / ky)
    pads = ((top, max(0, mask.height - top - part.shape[0])), (left, max(0, mask.width - left - part.shape[1])))
    part = np.pad(part, pads + ((0, 0),) * (part.ndim - 2), mode="edge")[:mask.height, :mask.width]
    a = np.asarray(mask, np.float32) / 255
    if kind == "color":
        return a, x, y, {OWN: part}
    dark, light = layer["roles"]
    return a, x, y, {dark: 1 - part / 255, light: part / 255}


def mix(folder: Path, shape: dict[str, Any], art_name: str, pics: dict[str, Any] | None = None) -> Mix:
    """겹을 다 겹친 뒤 점마다 어느 색이 얼마나 남는지. 색 스킨과 상관없어서 한 번만 셈하고, 색은 `render` 가 곱해요."""
    import numpy as np

    art, d = shape["art"][art_name], shape["density"]
    wide, high = int(art["size"][0]) * d, int(art["size"][1]) * d
    part: dict[str, Any] = {}
    alpha = np.zeros((high, wide), dtype=np.float32)
    layers = [one for layer in art["layers"] for one in ([layer] if layer["draw"] != "game" or pics else layer.get("else", []))]
    for layer in layers:
        whole = layer if layer["draw"] != "mask" or layer.get("rect") else {**layer, "rect": [0, 0, *art["size"]]}
        if layer["draw"] == "game":
            a, x, y, share = _game_layer(folder, layer, d, pics[layer["pic"]])
        else:
            mask, x, y = _layer_mask(folder, whole, d)
            a, share = np.asarray(mask, dtype=np.float32) / 255, {layer.get("role"): 1}
        x0, y0, x1, y1 = max(0, x), max(0, y), min(wide, x + a.shape[1]), min(high, y + a.shape[0])
        if x1 <= x0 or y1 <= y0:
            continue
        cut, at = np.s_[y0 - y:y1 - y, x0 - x:x1 - x], np.s_[y0:y1, x0:x1]
        a = a[cut]
        if layer["draw"] == "gradient":
            lo, hi = layer.get("to", [0, 1])
            a = lo + (hi - lo) * a
        a = a * np.float32(layer.get("alpha", 1))
        if layer.get("erase"):
            alpha[at] *= 1 - a
            continue
        total = a + alpha[at] * (1 - a)
        k = np.divide(a, total, out=np.zeros_like(a), where=total > 0)
        for old in part.values():
            old[at] *= (1 - k)[..., None] if old.ndim == 3 else 1 - k
        for role, much in share.items():
            if role == OWN:
                part.setdefault(OWN, np.zeros((high, wide, 3), dtype=np.float32))[at] += k[..., None] * much[cut]
            else:
                part.setdefault(role, np.zeros_like(alpha))[at] += k * (much[cut] if hasattr(much, "shape") else much)
        alpha[at] = total
    return part, alpha


def render(folder: Path, shape: dict[str, Any], art_name: str, palette: dict[str, str], roles: dict[str, str] | None = None, mixed: Mix | None = None) -> Any:
    """그림 한 장을 색을 입혀 그려요. 크기는 놓을 크기 × density 예요."""
    import numpy as np
    from PIL import Image

    part, alpha = mixed or mix(folder, shape, art_name)
    out = np.zeros((*alpha.shape, 4), dtype=np.uint8)
    tones = {r: _rgb(palette[(roles or {}).get(r, r)]) for r in part if r != OWN}
    for c in range(3):
        one = np.full(alpha.shape, 0.5, dtype=np.float32)
        for r, share in part.items():
            one += share[..., c] if r == OWN else share * np.float32(tones[r][c])
        out[..., c] = np.minimum(one, 255)
    out[..., 3] = np.minimum(alpha * 255 + 0.5, 255)
    return Image.fromarray(out, "RGBA")


def _file_of(image: dict[str, Any]) -> str:
    own = [image.get("roles") or {}, image.get("at", [0, 0])]  # 게임은 파일 이름으로 옮길 만큼을 알아봐서, 자리가 다르면 이름도 달라야 해요
    tail = "-" + hashlib.sha1(json.dumps(own, sort_keys=True).encode()).hexdigest()[:8] if own != [{}, [0, 0]] else ""
    return f"{image['art']}{tail}.png"


def _palettes() -> list[dict[str, Any]]:
    from ingame import settings

    return [p for p in settings.palettes()["palettes"] if p["status"] == "ready" and p["id"] != "original"]  # 원작 색으로는 꼴을 안 써요


def _intact_png(path: Path) -> bool:
    """그림 부품을 설치하지 않은 PC에서도 잘린 그림과 중간이 바뀐 그림을 걸러요."""
    raw = memoryview(path.read_bytes())
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        return False
    pos, painted = 8, False
    while pos + 12 <= len(raw):
        end = pos + 8 + int.from_bytes(raw[pos:pos + 4], "big")
        if end + 4 > len(raw) or zlib.crc32(raw[pos + 4:end]) != int.from_bytes(raw[end:end + 4], "big"):
            return False
        kind = raw[pos + 4:pos + 8]
        if kind == b"IEND":
            return painted and end == pos + 8 and end + 4 == len(raw)
        painted = painted or kind == b"IDAT"
        pos = end + 4
    return False


def _cache_ready(out: Path, mark: str, files: dict[str, Any]) -> bool:
    try:
        stamp = out / "made.txt"
        if not stamp.is_file() or stamp.is_symlink() or stamp.read_bytes() != mark.encode("ascii"):
            return False
        with os.scandir(out) as rows:
            return files.keys() <= {r.name for r in rows if r.name in files and r.is_file(follow_symlinks=False) and _intact_png(out / r.name)}
    except OSError:
        return False


def _source_stamp(folder: Path, shape: dict[str, Any], files: dict[str, Any]) -> str:
    src = hashlib.sha256(json.dumps([VERSION, shape["art"], shape["density"], files], sort_keys=True).encode())
    for fp in sorted((folder / "art").glob("*.png")):
        src.update(fp.name.encode() + fp.read_bytes())
    return src.hexdigest()


def _swap_colors(stage: Path, dest: Path, colors: list[str]) -> None:
    """한 꼴의 바뀐 색을 함께 교체해요. 뒤의 색이 잠겨 있으면 앞의 색도 원래대로 돌려요."""
    if not dest.exists():
        stage.rename(dest)
        return
    # 배포기가 읽는 꼴 폴더 밖에서 보관해요. 복구가 막힌 사본은 임시 그림과 함께 지우지 않아요.
    old = Path(tempfile.mkdtemp(prefix=f".{dest.name}.old.", dir=dest.parent))
    moved: list[tuple[Path, Path, Path | None]] = []
    try:
        for name in colors:
            src, dst = stage / name, dest / name
            backup = dst.rename(old / name) if dst.exists() else None
            moved.append((src, dst, backup))
            src.rename(dst)
    except BaseException:
        for src, dst, backup in reversed(moved):
            try:
                if not src.exists():
                    dst.rename(src)
                if backup is not None:
                    backup.rename(dst)
            except OSError as exc:
                _warn(f"[경고] 꼴 스킨의 {dst.name} 색 복구가 막혔어요: {exc}")
        try:
            old.rmdir()
        except OSError:
            _warn(f"[경고] 되돌리지 못한 색의 원본은 여기에 있어요: {old}")
        raise
    shutil.rmtree(old, ignore_errors=True)


def _pics_of(shape: dict[str, Any]) -> set[str]:
    return {layer["pic"] for art in shape["art"].values() for layer in art["layers"] if layer["draw"] == "game"}


def _game_mark(out: Path) -> str:
    """만들어 둔 그림이 어느 게임 그림으로 만든 것인지. 적힌 것이 없으면 빈칸이에요."""
    try:
        return (out / "game.txt").read_text(encoding="ascii")
    except (OSError, UnicodeError):
        return ""


def verified_cache(cache_dir: Path, root: Path = HERE) -> dict[str, dict[str, Path]]:
    """지금 쓰는 색과 꼴에 맞고 모든 그림이 온전한 묶음만 골라요. 설치 중에는 새로 굽지 않아요."""
    if not cache_dir.is_dir():
        return {}
    return build(cache_dir, root, check_only=True)


def build(cache_dir: Path, root: Path = HERE, only: list[str] | None = None, *, check_only: bool = False, game: game_art.Reader | None = None) -> dict[str, dict[str, Path]]:
    """고를 수 있는 꼴 × 색 그림을 만들어요. `{shape_<꼴>/<색>/<파일>: 만든 파일}` 이에요. 바뀐 것이 없으면 그대로 써요.

    `game` 은 게임 그림을 이름으로 읽어 주는 함수예요. 없거나 못 읽으면 게임 그림 자리에 `else` 를 그려요."""
    made: dict[str, dict[str, Path]] = {}
    for shape_id, shape in usable(root).items():
        if only and shape_id not in only:
            continue
        folder = root / shape_id
        files = {_file_of(i): i for i in shape["images"].values()}
        try:
            source = _source_stamp(folder, shape, files)
            shape_made: dict[str, Path] = {}
            stale: list[tuple[str, Path, dict[str, str], str]] = []
            palettes = _palettes()
            pic_names = _pics_of(shape)
            raws = game_art.read(pic_names, game)
            fresh = game_art.stamp(raws)
            for pal in palettes:
                tone = colors(pal)
                out = cache_dir / f"shape_{shape_id}" / pal["id"]
                own = fresh or (_game_mark(out) if pic_names and game is None else "")  # 게임을 못 보는 자리에서는 만들어 둔 것을 믿어요
                mark = hashlib.sha256((source + json.dumps(tone, sort_keys=True) + own).encode()).hexdigest()
                if own and not fresh and not _cache_ready(out, mark, files):
                    mark = hashlib.sha256((source + json.dumps(tone, sort_keys=True)).encode()).hexdigest()
                if not _cache_ready(out, mark, files):
                    stale.append((pal["id"], out, tone, mark))
                shape_made.update({f"shape_{shape_id}/{pal['id']}/{n}": out / n for n in files})
            if check_only:
                if not stale:
                    made[shape_id] = shape_made
                continue
            same: dict[str, list[str]] = {}  # 자리만 다른 그림은 한 번만 그려서 베껴요
            for name, image in files.items():
                same.setdefault(json.dumps([image["art"], image.get("roles")], sort_keys=True), []).append(name)

            if stale:
                import numpy  # noqa: F401
                from PIL import Image  # noqa: F401

                cache_dir.mkdir(parents=True, exist_ok=True)
                pics = game_art.paint(pic_names, raws)
                stage = Path(tempfile.mkdtemp(prefix=f".shape_{shape_id}.tmp.", dir=cache_dir))
                try:
                    for pal_id, _, _, _ in stale:
                        (stage / pal_id).mkdir(parents=True, exist_ok=True)

                    def paint(names: list[str]) -> None:
                        image = files[names[0]]
                        mixed = mix(folder, shape, image["art"], pics)
                        for pal_id, _, tone, _ in stale:
                            dst_dir = stage / pal_id
                            render(folder, shape, image["art"], tone, image.get("roles"), mixed).save(dst_dir / names[0], compress_level=6)
                            for other in names[1:]:
                                shutil.copyfile(dst_dir / names[0], dst_dir / other)

                    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:  # 화면만 한 그림이 많아서 넷씩 나눠 구워요
                        list(pool.map(paint, same.values()))
                    current = json.loads((folder / "skin.json").read_text(encoding="utf-8-sig"))
                    if check(shape_id, current) != shape or _source_stamp(folder, shape, files) != source or palettes != _palettes():
                        raise ValueError("그리는 동안 꼴이나 색 자료가 바뀌었어요. 다시 적용해 주세요.")
                    for pal_id, _, _, mark in stale:
                        (stage / pal_id / "made.txt").write_text(mark, encoding="ascii")
                        if pics:
                            (stage / pal_id / "game.txt").write_text(fresh, encoding="ascii")
                    _swap_colors(stage, cache_dir / f"shape_{shape_id}", [pal_id for pal_id, *_ in stale])
                finally:
                    shutil.rmtree(stage, ignore_errors=True)
            made[shape_id] = shape_made
        except (ValueError, OSError) as exc:
            _warn(f"[경고] 꼴 스킨 '{shape_id}' 그림을 만들지 못해 건너뛰었어요: {exc}")
    return made


# ---- 게임 안 코드에 넘기는 값 ------------------------------------------------

def option_values() -> list[dict[str, Any]]:
    return [{"value": "original", "text": "원작 그대로"},
            *({"value": k, "text": s["name"], "needs": f"shape_{k}"} for k, s in usable().items())]


def runtime_source() -> dict[str, Any]:
    """`runtime/21-shape.js` 가 쓰는 한 덩어리. 꼴이 하나도 없으면 빈 표라 게임 안에서 아무 일도 안 해요."""
    shapes: dict[str, Any] = {}
    for shape_id, s in usable().items():
        files = {}
        for path, image in s["images"].items():
            w, h = s["art"][image["art"]]["size"]
            row = {"file": _file_of(image), "part": image["part"], "w": int(w), "h": int(h), "at": image.get("at", [0, 0])}
            if image.get("window"):
                row["window"] = True
            files[path.replace("\\", "/").lower()] = row
        shapes[shape_id] = {"density": s["density"], "files": files,
                            **{k: s[k] for k in ("text", "dialog", "name_tag", "choice", "log", "motion", "screens")}}
    if not shapes:
        return {"shapes": {}, "colors": {}, "edges": {}}
    import ko_patch
    from ingame import settings

    edges_fp = ko_patch.translations_dir(HERE.parent.parent) / "portrait-edges.json"
    edges = json.loads(edges_fp.read_text(encoding="utf-8-sig"))["edges"] if edges_fp.is_file() else {}
    return {"shapes": shapes, "colors": {p["id"]: colors(p) for p in settings.palettes()["palettes"]},
            "edges": {k[2:10]: v for k, v in edges.items()}}


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(errors="backslashreplace")
    shapes = load(strict=True)
    for k, s in shapes.items():
        print(f"  {k}: {s['name']} · {s['status']} · 그림 {len(s['images'])}장 · {s['density']}배")
    if argv[:1] == ["--sheet"]:
        made = build(Path(argv[1]))
        print(f"  그림 {sum(map(len, made.values()))}장을 만들었어요")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
