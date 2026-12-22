"""《두칠(頭七)》 귀염 모드팩 오디오 경로 분류 매핑 (`audio_map.py`).

원작 `filemap.bin` 실존 경로(`Audio/SE/*.mp3`, `Audio/BGS/*.mp3`)를
소문자 슬래시 정규화(`audio/se/...`, `audio/bgs/...`)하여 4개 범주로 분류합니다:
- 공포 SE 20종 (`horror_se`)
- 공포 BGS 3종 (`horror_bgs`)
- UI SE 6종 (`ui_se`, 대체 효과음 매핑 포함)
- 강충격 SE 36종 (`impact_se`)

`cute/cache/audio/audio_map.json`으로 내보내 `ingame/` 패처가 바로 임베드할 수 있습니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
from pathlib import Path
from typing import Any, Final

CUTE_DIR = Path(__file__).resolve().parent
DEFAULT_AUDIO_DIR = CUTE_DIR / "cache" / "audio"
DEFAULT_AUDIO_MAP_PATH = DEFAULT_AUDIO_DIR / "audio_map.json"


def norm_audio_path(path: str) -> str:
    return path.replace("\\", "/").replace("//", "/").lstrip("/").lower()


# 1) 공포 SE 20종 (점프스케어 · 비명 · 심전도 · 이명 · 글리치 노이즈 · 고어 절단/파열 · 기괴 아기 울음/웃음)
HORROR_SE: Final[tuple[str, ...]] = (
    "audio/se/尖叫.mp3",
    "audio/se/恐怖的一击.mp3",
    "audio/se/悬疑单音 - 2_爱给网_aigei_com.mp3",
    "audio/se/心脏检测1.mp3",
    "audio/se/心脏检测2.mp3",
    "audio/se/耳鸣5.mp3",
    "audio/se/电视雪花.mp3",
    "audio/se/稍长杂音.mp3",
    "audio/se/结束时 屏蔽脏话的节目没有信号.mp3",
    "audio/se/婴儿 哭 不舒服.mp3",
    "audio/se/婴儿笑.mp3",
    "audio/se/惊慌喘气 男性.mp3",
    "audio/se/人群 叫喊 恐惧 逃跑 混乱.mp3",
    "audio/se/物体 刀划 潮湿.mp3",
    "audio/se/物体 刀扎 来回 切割 潮湿.mp3",
    "audio/se/硬物 蔬菜 骨头 折断 快速.mp3",
    "audio/se/硬物 蔬菜 骨头 撕裂 潮湿.mp3",
    "audio/se/寒风呼啸.mp3",
    "audio/se/狗低吼.mp3",
    "audio/se/大钟.mp3",
)

# 2) 공포 BGS 3종 (반복 비명 · 심전도 · 심장박동)
HORROR_BGS: Final[tuple[str, ...]] = (
    "audio/bgs/尖叫.mp3",
    "audio/bgs/心脏检测1.mp3",
    "audio/bgs/心跳 (2).mp3",
)

# 3) UI SE 6종 (클릭 · 호버 · 알림 · 정답) → 귀염 효과음 키 매핑
UI_SE_MAP: Final[dict[str, str]] = {
    "audio/se/click-3.mp3": "ui_click",
    "audio/se/move-1.mp3": "ui_hover",
    "audio/se/信息通知.mp3": "chat_ping",
    "audio/se/滴滴声.mp3": "chat_ping",
    "audio/se/手机 电话 铃声 提示音 哔哔裁剪.mp3": "chat_ping",
    "audio/se/正确.mp3": "mascot_boop",
}

UI_SE: Final[tuple[str, ...]] = tuple(UI_SE_MAP.keys())

# 4) 강충격 SE 36종 (총성 · 유리파쇄 · 강한 충돌 · 철문 쾅 · 격투 · 급브레이크 · 사이렌 · 폭죽 등)
IMPACT_SE: Final[tuple[str, ...]] = (
    "audio/se/武器 枪 12码短枪单发射击室内靶场 03.mp3",
    "audio/se/武器 刀落下 01.mp3",
    "audio/se/战斗-刀剑碰撞(6).mp3",
    "audio/se/战斗-搏击拳脚(1).mp3",
    "audio/se/战斗-搏击拳脚(10).mp3",
    "audio/se/战斗-搏击拳脚(7).mp3",
    "audio/se/搏斗声.mp3",
    "audio/se/人体倒地.mp3",
    "audio/se/玻璃 打碎 破碎 掉落.mp3",
    "audio/se/碰撞 玻璃窗 粉碎 01.mp3",
    "audio/se/碰撞 岩石 砸破塑料电视机 03.mp3",
    "audio/se/碰撞 陶瓷 瓷砖砸水泥 01.mp3",
    "audio/se/碰撞 门 倒塌 01.mp3",
    "audio/se/碰撞 人 推撞 01.mp3",
    "audio/se/碰撞 身体 掌掴 01.mp3",
    "audio/se/碰撞 锤 打金属架.mp3",
    "audio/se/碰撞 手 用手拍木门 01.mp3",
    "audio/se/碰撞 手 用手拍门 一声 01.mp3",
    "audio/se/打棒球 击中墙面.mp3",
    "audio/se/金属物体 撞击 (13).mp3",
    "audio/se/厚重的门 关.mp3",
    "audio/se/敲铁门3.mp3",
    "audio/se/敲铁门4.mp3",
    "audio/se/敲铁门四声.mp3",
    "audio/se/断裂.mp3",
    "audio/se/撕.mp3",
    "audio/se/撕开布料.mp3",
    "audio/se/刹车.mp3",
    "audio/se/警笛声.mp3",
    "audio/se/火车鸣笛.mp3",
    "audio/se/烟花 烟火 炸裂 02.mp3",
    "audio/se/鞭炮.mp3",
    "audio/se/礼花砰.mp3",
    "audio/se/闹钟响.mp3",
    "audio/se/杜宾犬叫.mp3",
    "audio/se/人落水声.mp3",
)

AUDIO_KEYS: Final[tuple[str, ...]] = (
    "ui_click",
    "ui_hover",
    "chat_ping",
    "mascot_boop",
    "horror_soft_chime",
    "silence",
)


def build_audio_map_payload(audio_ext: str = ".mp3") -> dict[str, Any]:
    """`ingame/` 패처가 그대로 임베드할 수 있는 오디오 분류 JSON 구조를 반환합니다."""
    ext = audio_ext if audio_ext.startswith(".") else f".{audio_ext}"
    files = {k: f"{k}{ext}" for k in AUDIO_KEYS}
    return {
        "version": 1,
        "format": ext.lstrip("."),
        "files": files,
        "counts": {
            "horror_se": len(HORROR_SE),
            "horror_bgs": len(HORROR_BGS),
            "ui_se": len(UI_SE),
            "impact_se": len(IMPACT_SE),
        },
        "horror_se": list(HORROR_SE),
        "horror_bgs": list(HORROR_BGS),
        "ui_se": list(UI_SE),
        "ui_se_map": {k: f"{v}{ext}" for k, v in UI_SE_MAP.items()},
        "impact_se": list(IMPACT_SE),
        "replacements": {
            "horror_soft": {
                "se": files["horror_soft_chime"],
                "bgs": files["silence"],
            },
            "horror_mute": {
                "se": files["silence"],
                "bgs": files["silence"],
            },
            "mascot_boop": files["mascot_boop"],
        },
    }


def write_audio_map_json(
    out_path: Path = DEFAULT_AUDIO_MAP_PATH,
    audio_ext: str = ".mp3",
) -> dict[str, Any]:
    payload = build_audio_map_payload(audio_ext=audio_ext)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload
