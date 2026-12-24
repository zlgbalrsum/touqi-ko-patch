"""《두칠(頭七)》 공주풍·밝은 멀티 UI/UX 스킨 및 셰이더 보정 패키지."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

_SHADERS = ("HORROR_CALM_LEVELS", "TEXT_OUTLINE_MODES", "apply_shaders", "restore_shaders", "verify_all_shader_variants")
_SKINS = ("THEMES", "build_skin_overrides", "extract_all_ornaments")


def __getattr__(name: str):
    # 쓰는 순간에 읽어요. 설정 화면만 얹을 때는 그림 부품(cv2 등)이 없는 PC 에서도 꼴 값(shapes.py)을 읽어야 해요
    if name not in _SHADERS + _SKINS:
        raise AttributeError(name)
    from importlib import import_module

    return getattr(import_module(".patch_shaders" if name in _SHADERS else ".build_skins", __name__), name)


__all__ = [
    "THEMES",
    "HORROR_CALM_LEVELS",
    "TEXT_OUTLINE_MODES",
    "build_skin_overrides",
    "extract_all_ornaments",
    "apply_shaders",
    "restore_shaders",
    "verify_all_shader_variants",
]
