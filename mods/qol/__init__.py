"""《두칠(頭七)》 QoL(편의 기능) 및 폰트 프리셋 패키지."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from qol.font_preset import (
    FONT_PRESETS,
    build_font_preset,
    detect_system_font,
    get_font_overrides,
)
from qol.patch_qol import (
    CAUTION_SUFFIX,
    CAUTION_TARGETS,
    DEFAULT_QOL_OPTS,
    QTE_BAR_IMAGE,
    REVERSED_QTE_CAUTION_SUFFIX,
    REVERSED_QTE_TARGET,
    apply_qol_to_orgdat,
)

__all__ = [
    "CAUTION_SUFFIX",
    "CAUTION_TARGETS",
    "DEFAULT_QOL_OPTS",
    "FONT_PRESETS",
    "QTE_BAR_IMAGE",
    "REVERSED_QTE_CAUTION_SUFFIX",
    "REVERSED_QTE_TARGET",
    "apply_qol_to_orgdat",
    "build_font_preset",
    "detect_system_font",
    "get_font_overrides",
]
