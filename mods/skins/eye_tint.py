"""눈알 그림을 스킨 색으로 칠해요. 모양 · 투명도 · 깜빡임은 원작 그대로 두고 색만 바꿔요.

원작 눈알은 두 색뿐이에요: 붉은색과 검은색. 붉은 만큼 스킨의 강조 색으로, 검은 만큼 어두운 색으로 섞어요.
장마다 따로 정하는 값이 없어서 여러 장이 같은 규칙으로 칠해져요. 색은 `calm_skins.eye_colors` 가 스킨 색표에서 골라 줘요.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

# 주인공 머리 그림으로 고를 수 있는 「눈」. 대화창 오른쪽 동그라미 · 인물 상세 · 쪽지 단추에 나와요.
# 이 둘은 붉은 바탕까지 한 장에 있어요. 나머지는 검은 선뿐이고 붉은 바탕은 뒤에 깔린 다른 그림이에요
AVATAR_EYE_WITH_BG = ("Graphics/Button/眼.png", "Graphics/Face/眼.png")
AVATAR_EYE_PATHS = AVATAR_EYE_WITH_BG + (
    "Graphics/Half/头像/眼.png",
    "Graphics/Half/头像/眼-90%.png",
    *(f"Graphics/Other/头像详情/眼{i}.png" for i in range(1, 5)),
    *(f"Graphics/Oafs/{g}/{i}.png" for g in ("眼", "眼-80%", "眼-90%") for i in range(1, 5)),
    *(f"Graphics/Oafs/{g}_容错.png" for g in ("眼", "眼-80%", "眼-90%")),
)
EYE_PREFIXES = tuple(f"Graphics/Oafs/{g}{end}" for g in ("对话框眼睛", "背景眼", "直播眼", "番外眼") for end in ("/", "_"))

# 붉은 정도: 이 아래는 검정, 이 위는 붉은색으로 봐요(원작 붉은색은 103~183, 검은색은 0~18)
RED_LO, RED_HI = 18.0, 100.0


def is_eye(lpath: str) -> bool:
    return lpath in AVATAR_EYE_PATHS or (lpath.startswith(EYE_PREFIXES) and lpath.endswith(".png"))


def _redness(rgb: np.ndarray) -> np.ndarray:
    return np.clip((rgb[:, :, 0].astype(np.float32) - RED_LO) / (RED_HI - RED_LO), 0.0, 1.0)


def _pack(rgb: np.ndarray, alpha: np.ndarray) -> Image.Image:
    out = np.dstack([rgb, alpha])
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), mode="RGBA")


def tint_eye(img: Image.Image, lpath: str, col: dict[str, np.ndarray]) -> Image.Image:
    """`col`: accent(붉은 자리) · ink(검은 선) · ground(눈 뒤의 검은 판) · mark(생방송 제목 줄 위의 작은 눈)."""
    src = np.array(img.convert("RGBA"))
    alpha = src[:, :, 3].astype(np.float32)
    if "/直播眼" in lpath:  # 제목 글자와 나란히 놓여서 글자와 같은 색이에요
        return _pack(np.broadcast_to(col["mark"], src[:, :, :3].shape), alpha)
    red = _redness(src)
    if (alpha > 0).any() and (alpha == 0).any():
        red[alpha == 0] = np.median(red[alpha > 0])  # 안 보이는 화소도 같은 색이어야 줄여 그릴 때 테두리에 때가 안 껴요
    dark = col["ground"] if "/背景眼" in lpath else col["ink"]
    rgb = dark + (col["accent"] - dark) * red[:, :, None]
    # 사원증(-80%)에는 원래 검붉은 종이가 있고 대화창(-90%)에는 어긋난 달이 있어요.
    # 눈에만 동그라미를 더하면 사원증 바탕이 달라지고 대화창의 틈은 메워져요.
    if lpath not in AVATAR_EYE_PATHS or lpath in AVATAR_EYE_WITH_BG or "-90%" in lpath or "-80%" in lpath:
        return _pack(rgb, alpha)
    # 붉은 바탕이 다른 그림에 있는 눈: 강조 색 동그라미를 뒤에 깔아요
    h, w = alpha.shape
    yy, xx = np.mgrid[0:h, 0:w]
    disc = np.clip(83.5 - np.hypot(xx - (w - 1) / 2.0, yy - (h - 1) / 2.0), 0.0, 1.0)
    line = alpha / 255.0
    total = line + disc * (1.0 - line)
    share = np.divide(line, total, out=np.zeros_like(line), where=total > 0)[:, :, None]
    return _pack(col["accent"] * (1.0 - share) + rgb * share, total * 255.0)


def tint_disc(img: Image.Image, col: dict[str, np.ndarray]) -> Image.Image:
    """`我的头像遮挡`: 「내 정보」 의 머리 그림 뒤에 깔린 붉은 동그라미."""
    src = np.array(img.convert("RGBA"))
    return _pack(np.broadcast_to(col["accent"], src[:, :, :3].shape), src[:, :, 3].astype(np.float32))


def tint_spot(drawn: Image.Image, col: dict[str, np.ndarray]) -> Image.Image:
    """포럼 홈(로그인한 뒤): 배경에 박힌 머리 그림 자리의 동그라미. 귀 · 코 · 입은 검은 선이라 어두운 동그라미 위에서는 안 보여요."""
    out = np.array(drawn.convert("RGB")).astype(np.float32)
    yy, xx = np.mgrid[0:out.shape[0], 0:out.shape[1]]
    # 게임이 얼굴을 (689, 70)에 놓아요. 배경에 박힌 회색 테는 위로 2칸 치우쳐서 중심에서 85.2칸까지 닿아요.
    disc = np.clip(86.5 - np.hypot(xx - 772.5, yy - 152.5), 0.0, 1.0)[:, :, None]
    return Image.fromarray((out * (1.0 - disc) + col["accent"] * disc).round().astype(np.uint8))


def tint_frame(drawn: Image.Image, original: Image.Image, col: dict[str, np.ndarray]) -> Image.Image:
    """`对话头像框`: 이미 칠한 테두리(`drawn`)에서 원작이 붉던 가운데만 강조 색으로 바꿔요."""
    out = np.array(drawn.convert("RGBA")).astype(np.float32)
    red = _redness(np.array(original.convert("RGBA")))[:, :, None]
    return _pack(out[:, :, :3] * (1.0 - red) + col["accent"] * red, out[:, :, 3])
