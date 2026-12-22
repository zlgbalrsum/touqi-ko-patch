"""《두칠(頭七)》 인게임 모드 설정 메뉴 · 런타임 패처 패키지.

게임 안 설정창(`SSystem`)에 `[모드 설정]` 버튼과 실시간 토글 모달 UI를 추가하고,
`Asset/script/engine.cg` 핑퐁 XOR 복호화·주입·검증 및 느슨한 모드 에셋 배치를 제공합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from .patch_ingame_menu import (
    DEFAULT_MOD_CFG,
    MARKER_BEGIN,
    MARKER_END,
    deploy_loose_assets,
    generate_dynamic_bitmap_shader,
    inject_mod_runtime,
    install_ingame_runtime,
    restore_ingame_runtime,
    strip_mod_runtime,
    verify_dynamic_bitmap_shader,
)
from .xor_codec import (
    ENGINE_ANCHOR_0_32,
    ENGINE_ANCHOR_32_64,
    PINGPONG_CYCLE_LEN,
    PINGPONG_KEY_LEN,
    NodeUnavailableError,
    decrypt_config_bin,
    decrypt_engine_cg,
    derive_key_from_config,
    derive_key_from_engine,
    derive_key_from_paths,
    encrypt_engine_cg,
    pingpong_xor,
    verify_engine_js_syntax,
)

__all__ = [
    "DEFAULT_MOD_CFG",
    "ENGINE_ANCHOR_0_32",
    "ENGINE_ANCHOR_32_64",
    "MARKER_BEGIN",
    "MARKER_END",
    "NodeUnavailableError",
    "PINGPONG_CYCLE_LEN",
    "PINGPONG_KEY_LEN",
    "decrypt_config_bin",
    "decrypt_engine_cg",
    "deploy_loose_assets",
    "derive_key_from_config",
    "derive_key_from_engine",
    "derive_key_from_paths",
    "encrypt_engine_cg",
    "generate_dynamic_bitmap_shader",
    "inject_mod_runtime",
    "install_ingame_runtime",
    "pingpong_xor",
    "restore_ingame_runtime",
    "strip_mod_runtime",
    "verify_dynamic_bitmap_shader",
    "verify_engine_js_syntax",
]
