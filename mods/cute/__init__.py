"""《두칠(頭七)》 귀염 모드팩 독립 에셋·파이프라인 모듈 (`mods/cute`).

구성:
- `cutout_cute`: 귀염 스프라이트 크로마키 누끼 + 표정 스티커 + 화자 이름표 미니 심볼 25종 + `symbol_map.json`
- `build_blush`: 718장 스탠딩 말랑 볼터치 + 표정 스티커 2벌 캐시 (`blush/`, `ribbon_blush/`) + QA 시트
- `build_audio`: 100% 오리지널 귀여운 오르골/마림바/방울 효과음 MP3 6종 합성
- `audio_map`: 공포 SE 20종 + 공포 BGS 3종 + UI SE 6종 + 강충격 SE 36종 정규화 경로 매핑
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

__all__ = [
    "audio_map",
    "build_audio",
    "build_blush",
    "cutout_cute",
]
