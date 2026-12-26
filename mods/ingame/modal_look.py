"""게임 안 [모드 설정] 창의 색. 원본은 게임 밖 창과 같은 `mods/look/look.json` 하나예요(여기에는 색을 적지 않아요).

엔진은 비치는 선을 겹쳐 그리면 색이 달라 보여서, 비치는 값은 바탕 위에 미리 섞어 불투명한 색으로 넘겨요.
파이썬 기본 기능만 써요(한패 설치기도 이 파일을 거쳐요).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from look import look

FOLLOW = "auto"  # 「바깥 창」 — 모드-설정 창에서 고른 색을 따라가요
TONES = ("day", "night")
# 창이 쓰는 이름 → (look.json 이름, 섞을 바탕). 바탕은 비치는 값일 때만 먹어요
PLAIN: dict[str, tuple[str, str]] = {
    "drop": ("drop", "paper"), "edge": ("edge", "paper"), "desk": ("desk", "desk"), "paper": ("paper", "paper"),
    "soft": ("soft", "paper"), "field": ("field", "paper"), "tint": ("tint", "paper"),
    "strip": ("strip", "strip"), "stripText": ("strip-text", "strip"), "stripMuted": ("strip-muted", "strip"),
    "stripIcon": ("strip-icon", "strip"), "stripPair": ("strip-pair", "strip"),
    "title": ("title", "paper"), "text": ("text", "paper"), "muted": ("muted", "paper"),
    "line": ("line", "paper"), "line2": ("line2", "paper"),
    "main": ("main", "paper"), "onMain": ("on-main", "main"), "mainIcon": ("main-icon", "paper"), "focus": ("main-text", "paper"),
    "sel": ("sel", "paper"), "stamp": ("stamp", "sel"), "pair": ("pair", "paper"), "pairText": ("pair-text", "paper"),
    "swOn": ("sw-on", "paper"), "knob": ("knob", "sw-on"), "icon": ("icon", "paper"),
    "warn": ("warn", "warn-face"), "warnFace": ("warn-face", "paper"), "warnLine": ("warn-line", "paper"),
    "bad": ("bad", "paper"), "ok": ("ok", "paper"),
}
# 두 색을 섞은 것: 이름 → (위, 바탕, 위 색의 몫 — look.json 의 mix 이름)
MIXED: dict[str, tuple[str, str, str]] = {
    "innerLine": ("edge", "paper", "inner-line"),  # 이중 테두리의 안쪽 가는 줄
    "closeLine": ("stripText", "strip", "close-line"),
    "tabOn": ("stripIcon", "strip", "tab-on"),
}
_RGBA = re.compile(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)")


def _rgb(color: str) -> tuple[int, ...]:
    if re.fullmatch(r"#[0-9a-fA-F]{3}", color):
        color = "#" + "".join(c * 2 for c in color[1:])
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError(f"look.json: #rgb · #rrggbb · rgba() 만 쓸 수 있어요: {color}")
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _mix(top: tuple[int, ...], base: tuple[int, ...], share: float) -> str:
    return "#" + "".join(f"{int(t * share + b * (1 - share) + .5):02x}" for t, b in zip(top, base))


def solid(color: str, base: str) -> str:
    """불투명한 `#rrggbb`. 비치는 값이면 (불투명한) 바탕 위에 섞어요."""
    m = _RGBA.fullmatch(color)
    if not m:
        return _mix(_rgb(color), (0, 0, 0), 1)
    return _mix(tuple(int(m[i]) for i in (1, 2, 3)), _rgb(base), float(m[4]))


def veil(hue: str, tone: str) -> dict[str, Any]:
    """창 뒤를 덮는 막. 뒤의 게임 화면이 비쳐야 해서 섞지 않고 색과 진하기(0~255)로 나눠 넘겨요."""
    m = _RGBA.fullmatch(look.colors(hue, tone)["veil"])
    if not m:
        raise ValueError(f"look.json: {tone} 의 veil 은 rgba() 로 적어요.")
    return {"veil": "#" + "".join(f"{int(m[i]):02x}" for i in (1, 2, 3)), "veilAlpha": int(float(m[4]) * 255 + .5)}


def colors(hue: str, tone: str) -> dict[str, str]:
    src, mix = look.colors(hue, tone), look.source()["mix"]
    out = {name: solid(src[key], src[base]) for name, (key, base) in PLAIN.items()}
    out.update({name: _mix(_rgb(out[top]), _rgb(out[base]), mix[share] / 100) for name, (top, base, share) in MIXED.items()})
    return out


def control_source() -> dict[str, int]:
    """게임 밖과 같은 치수예요. 게임은 글자 윤곽과 직각 스킨을 그대로 써요."""
    values = json.loads((look.LOOK_DIR / "design-shared.json").read_text(encoding="utf-8"))["values"]
    return {"height": values["size.control"], "text": values["text.body"], "minText": values["text.min"],
            "pad": values["space.gap"],
            "row": values["space.row"], "gap": values["space.sm"],
            "switchW": values["parts.switch.width"], "switchH": values["parts.switch.height"]}


def window_source() -> dict[str, Any]:
    """게임에 끼워 넣는 색 여섯 벌: `{default, hues: {색: {day, night}}}`."""
    src = look.source()
    return {"default": src["default"]["hue"], "hues": {h["id"]: {t: {**colors(h["id"], t), **veil(h["id"], t)} for t in TONES} for h in src["hues"]}}


def hue_values() -> list[dict[str, str]]:
    """항목 「창 색」의 고를 값(`@hues`)."""
    return [{"value": FOLLOW, "text": "바깥 창"}, *({"value": h["id"], "text": h["name"]} for h in look.source()["hues"])]


def picked_hue(state_dir: str | Path) -> str:
    """모드-설정 창에서 고른 색. 고른 적이 없거나 모르는 값이면 처음 색이에요."""
    return look.read(Path(state_dir))["hue"]
