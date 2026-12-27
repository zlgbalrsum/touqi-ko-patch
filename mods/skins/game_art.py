"""꼴 그림에 들어가는 게임 자신의 그림. 저장소에는 그림을 넣지 않고, 스킨을 만드는 PC 의 게임 파일에서 읽어 물들여요.

`skin.json` 에는 `{"draw": "game", "pic": 이름, …}` 으로만 적어요. 게임 파일을 못 읽으면 그 겹의 `else` 를 대신 그려요.
"""

from __future__ import annotations

import hashlib
import io
from collections.abc import Callable
from typing import Any

VERSION = 2  # 물들이는 법이 바뀌면 올려요
Reader = Callable[[str], "bytes | None"]

_COVER, _FOREST, _TITLE = "Graphics/Other/封面/3.jpg", "Graphics/Background/2/洸磨村村南林子2.jpg", "Graphics/Other/图鉴/頭七.png"
# 이름 → (게임 파일, 갈래). color = 제 색 그대로 · tone = 밝기만 써서 두 색 이름 사이로 · mask = 글자 모양만
PICS = {"incense": (_COVER, "color"), "incense-gray": (_COVER, "tone"),
        "wood-a": (_FOREST, "tone"), "wood-b": (_FOREST, "tone"), "wood-c": (_FOREST, "tone"),
        "title": (_TITLE, "mask"), "title-edge": (_TITLE, "mask")}
_WOOD = {"wood-a": (872, 40, 972, 420), "wood-b": (690, 30, 790, 440), "wood-c": (505, 40, 590, 400)}


def _incense(raw: bytes) -> Any:
    """향을 든 손. 점무늬 면은 매끈하게, 붉은 선은 또렷하게, 자줏빛은 주홍으로."""
    import numpy as np
    from PIL import Image, ImageFilter

    c = Image.open(io.BytesIO(raw)).convert("RGB").crop((322, 36, 642, 432))
    soft = c.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(2.6))
    line = c.filter(ImageFilter.GaussianBlur(0.7))
    a, b = (np.asarray(i.resize((960, 1188), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(1.3)), np.float32) for i in (line, soft))
    hot = np.clip((a[..., 0] - np.maximum(a[..., 1], a[..., 2] * 0.55) - 70) / 70, 0, 1)[..., None]
    cold = np.clip((a[..., 2] - a[..., 0] * 0.75 - 38) / 40, 0, 1)[..., None] * (1 - hot)
    red = np.stack([np.clip(a[..., 0] * 1.08, 0, 236), a[..., 0] * 0.35, a[..., 0] * 0.11], -1)
    face = np.clip((b - [16, 30, 32]) * [2.3, 1.15, 2.7], 0, 255)
    out = np.clip(face * (1 - np.maximum(hot, cold)) + red * hot + np.clip((a - 20) * [0.75, 0.8, 1.25], 0, 255) * cold, 0, 255)
    warm = out[..., 0] > out[..., 2] * 0.9
    out[..., 1] = np.where(warm, np.maximum(out[..., 1], out[..., 0] * 0.2), out[..., 1])
    out[..., 2] = np.where(warm, np.minimum(out[..., 2] * 0.4, out[..., 0] * 0.2), out[..., 2] * 0.9 + 6)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def _wood(raw: bytes) -> Any:
    """안개 낀 숲. 점무늬를 지우고 줄기를 목판처럼 눌러요."""
    import numpy as np
    from PIL import Image, ImageFilter

    g = Image.open(io.BytesIO(raw)).convert("L").filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(1.1))
    g = g.resize((2880, 1620), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(1.8))
    v = (np.asarray(g, np.float32) - np.asarray(g.filter(ImageFilter.GaussianBlur(160)), np.float32)) / 255
    tree = Image.fromarray(np.clip(1 / (1 + np.exp(-(v + 0.10) / 0.045)) * (0.86 + 0.5 * v) * 255, 0, 255).astype(np.uint8))
    # 나뭇결은 남기고 점무늬만 눌러요. 너무 높은 문턱은 줄기와 안개를 두 색으로 갈라요.
    return tree.filter(ImageFilter.GaussianBlur(5)).point(lambda p: max(0, min(255, int((p - 72) * 2.4))))


def _title(raw: bytes) -> dict[str, Any]:
    """게임 제목 글자의 모양과, 그 둘레를 두른 테."""
    import numpy as np
    from PIL import Image, ImageFilter

    a = np.asarray(Image.open(io.BytesIO(raw)).convert("RGBA"), np.float32)
    m = Image.fromarray((np.clip((a[..., 0] - 70) / 120, 0, 1) * a[..., 3]).astype(np.uint8))
    box = m.point(lambda v: 255 if v > 90 else 0).getbbox()
    if box is None:
        raise ValueError("제목 글자가 비어 있어요")
    m, pad = m.crop(box), 14
    big = Image.new("L", (m.width * 4 + 8 * pad, m.height * 4 + 8 * pad))
    big.paste(m.resize((m.width * 4, m.height * 4), Image.Resampling.BICUBIC), (4 * pad, 4 * pad))
    big = big.filter(ImageFilter.GaussianBlur(2.2)).point(lambda v: max(0, min(255, int((v - 95) * 5))))
    edge = big.resize((big.width // 4, big.height // 4)).filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(1.5))
    return {"title": big, "title-edge": edge.resize(big.size, Image.Resampling.BICUBIC).point(lambda v: max(0, min(255, (v - 100) * 5)))}


def read(names: set[str], reader: Reader | None) -> dict[str, bytes]:
    """겹이 쓰는 게임 파일. 하나라도 못 읽으면 빈 표예요 — 절반만 게임 그림인 화면을 만들지 않아요."""
    if reader is None or not names:
        return {}
    got = {fp: reader(fp) for fp in sorted({PICS[n][0] for n in names})}
    return got if all(got.values()) else {}  # type: ignore[return-value]


def stamp(raws: dict[str, bytes]) -> str:
    """게임이 업데이트돼 그림이 바뀌면 다시 만들게 하는 지문. 게임 그림이 없으면 빈칸이에요."""
    if not raws:
        return ""
    h = hashlib.sha256(str(VERSION).encode())
    for name, raw in sorted(raws.items()):
        h.update(name.encode() + hashlib.sha256(raw).digest())
    return h.hexdigest()


def paint(names: set[str], raws: dict[str, bytes]) -> dict[str, Any]:
    """이름 → 물들인 그림(color 는 RGB, 나머지는 L)."""
    if not raws:
        return {}
    out: dict[str, Any] = {}
    if names & {"incense", "incense-gray"}:
        out["incense"] = _incense(raws[_COVER])
        out["incense-gray"] = out["incense"].convert("L").point(lambda v: min(255, int(v * 1.7)))
    if names & set(_WOOD):
        tree = _wood(raws[_FOREST])
        out |= {n: tree.crop([int(v * 2.7) for v in box]) for n, box in _WOOD.items()}
    if names & {"title", "title-edge"}:
        out |= _title(raws[_TITLE])
    return out
