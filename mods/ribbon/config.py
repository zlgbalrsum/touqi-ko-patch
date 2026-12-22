"""두칠(頭七) V2 26종 캐릭터 캐해 맞춤 리본 매핑 및 메타데이터 설정.

- 전 캐릭터(718장 / 71명) 100% 캐해 매핑:
  파일명 전체 및 폴더 경로를 기준으로 긴 키워드 우선 + 파일명 경계 안전 규칙을 적용하여
  `小小朱`/`小小青城`/`小小莫`, `少年朱`/`少年缨`/`少年安`/`少年桉`,
  `老怀正常保安`/`袖袖正常保安`(뒤의 '安' 오매칭 방지),
  `子车男主`/`子车女主`(`jache` 우선), `刘井娘`(`jache` 우선) 등을 정확히 분기합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class RibbonV2Spec:
    ribbon_id: str
    label_ko: str
    preferred_side: int  # -1=좌, +1=우 (리본 자체 기울기와 자연스럽게 어울리는 쪽)
    natural_tilt: float  # 원본 이미지 자체의 대략적 기울기(도, 양수=반시계 /, 음수=시계 \)
    size_bias: float = 1.0  # 세로 꼬리가 길거나 부피가 큰 리본의 시각 크기 균형 보정


# 26종 V2 리본 메타데이터
RIBBON_V2_SPECS: Final[dict[str, RibbonV2Spec]] = {
    "soju": RibbonV2Spec("soju", "소주(주요성)", preferred_side=-1, natural_tilt=15.0, size_bias=0.92),
    "jache": RibbonV2Spec("jache", "자거/민속(A2)", preferred_side=-1, natural_tilt=18.0, size_bias=1.02),
    "cheongseong": RibbonV2Spec("cheongseong", "유청성", preferred_side=1, natural_tilt=0.0, size_bias=1.00),
    "an_sister": RibbonV2Spec("an_sister", "속우안(여동생)/학원(A4)", preferred_side=-1, natural_tilt=0.0, size_bias=0.98),
    "ahn_brother": RibbonV2Spec("ahn_brother", "속우안(오빠)", preferred_side=1, natural_tilt=0.0, size_bias=0.98),
    "somo": RibbonV2Spec("somo", "모 의사(소모)", preferred_side=1, natural_tilt=0.0, size_bias=1.02),
    "naeha": RibbonV2Spec("naeha", "내하", preferred_side=-1, natural_tilt=0.0, size_bias=1.00),
    "nohwe": RibbonV2Spec("nohwe", "노회/당두", preferred_side=1, natural_tilt=-10.0, size_bias=1.00),
    "yujeong": RibbonV2Spec("yujeong", "유정평(유정)", preferred_side=-1, natural_tilt=0.0, size_bias=0.96),
    "baekryeong": RibbonV2Spec("baekryeong", "백령/백 감독", preferred_side=1, natural_tilt=0.0, size_bias=1.02),
    "aengaeng": RibbonV2Spec("aengaeng", "앵앵(시조영)", preferred_side=1, natural_tilt=0.0, size_bias=0.96),
    "gugu": RibbonV2Spec("gugu", "구구", preferred_side=1, natural_tilt=0.0, size_bias=1.00),
    "protagonist": RibbonV2Spec("protagonist", "남주/여주", preferred_side=1, natural_tilt=8.0, size_bias=0.98),
    "shunzi": RibbonV2Spec("shunzi", "순자", preferred_side=1, natural_tilt=0.0, size_bias=0.92),
    "fang_suying": RibbonV2Spec("fang_suying", "방숙영/민국(A3)", preferred_side=-1, natural_tilt=0.0, size_bias=0.98),
    "jubyeon": RibbonV2Spec("jubyeon", "편집장(소남풍)", preferred_side=1, natural_tilt=0.0, size_bias=0.98),
    "di_senior": RibbonV2Spec("di_senior", "디 선배(적홍하)", preferred_side=1, natural_tilt=0.0, size_bias=0.96),
    "sasa": RibbonV2Spec("sasa", "사사", preferred_side=1, natural_tilt=0.0, size_bias=0.98),
    "beibei": RibbonV2Spec("beibei", "베베(패봉릉)", preferred_side=-1, natural_tilt=0.0, size_bias=0.98),
    "wusong": RibbonV2Spec("wusong", "무송", preferred_side=-1, natural_tilt=0.0, size_bias=1.02),
    "xiaozhi": RibbonV2Spec("xiaozhi", "소지", preferred_side=1, natural_tilt=0.0, size_bias=0.98),
    "daimi": RibbonV2Spec("daimi", "대미", preferred_side=-1, natural_tilt=0.0, size_bias=0.98),
    "bai_wuchang": RibbonV2Spec("bai_wuchang", "백무상", preferred_side=1, natural_tilt=-12.0, size_bias=1.05),
    "hei_wuchang": RibbonV2Spec("hei_wuchang", "흑무상", preferred_side=-1, natural_tilt=12.0, size_bias=1.05),
    "office_a1": RibbonV2Spec("office_a1", "잡지사/오피스(A1)", preferred_side=1, natural_tilt=0.0, size_bias=1.00),
    "doll_lace_a5": RibbonV2Spec("doll_lace_a5", "동화/괴담인형(A5)", preferred_side=1, natural_tilt=0.0, size_bias=1.00),
}

DEFAULT_FALLBACK_V2: Final[str] = "office_a1"

# 우선순위 1: 파일명 시작(startswith) 전용 특수 분기
#   - 冲天辫小女孩子车版* -> doll_lace_a5 (뒤에 子车가 있어도 본체는 冲天辫小女孩)
#   - 嘤嘤子车* -> aengaeng (뒤에 子车가 있어도 본체는 嘤嘤)
#   - 子车男主* / 子车女主* -> jache (뒤에 男主/女主가 있어도 子车 버전 우선)
#   - 安* / 桉* -> 단어 끝의 保安('안')과 절대 섞이지 않도록 시작 매칭
PREFIX_PRIORITY_RULES: Final[tuple[tuple[str, str], ...]] = (
    # 길이가 긴 것부터 매칭하도록 정렬해서 사용
    ("冲天辫小女孩", "doll_lace_a5"),
    ("冲天辫", "doll_lace_a5"),
    ("嘤嘤子车", "aengaeng"),
    ("子车男主", "jache"),
    ("子车女主", "jache"),
    ("主角用刘井娘", "jache"),
    ("主角用刘井", "yujeong"),
    ("刘井娘", "jache"),
    ("小小小朱", "soju"),
    ("小小青城", "cheongseong"),
    ("小青城", "cheongseong"),
    ("小小朱", "soju"),
    ("小小莫", "somo"),
    ("小刘井", "yujeong"),
    ("小子车", "jache"),
    ("小陈香茹", "fang_suying"),
    ("小木镜理", "fang_suying"),
    ("少年朱", "soju"),
    ("少年缨", "aengaeng"),
    ("少年安", "an_sister"),
    ("少年桉", "ahn_brother"),
    ("校服安", "an_sister"),
    ("校服桉", "ahn_brother"),
    ("公主安", "an_sister"),
    ("连生桉", "ahn_brother"),
    ("幼安", "an_sister"),
    ("幼桉", "ahn_brother"),
    ("幼缨", "aengaeng"),
    ("中学莫", "somo"),
    ("莫医生", "somo"),
    ("莫医", "somo"),
    ("孟医生", "jache"),
    ("尖刺小丑", "doll_lace_a5"),
    ("樱桃小姐", "doll_lace_a5"),
    ("蘑菇先生", "somo"),
    ("梅先生", "jache"),
    ("白月光", "office_a1"),
    ("快快兔", "doll_lace_a5"),
    ("白无常", "bai_wuchang"),
    ("黑无常", "hei_wuchang"),
    ("方宿影", "fang_suying"),
    ("木镜理", "fang_suying"),
    ("木镜绾", "fang_suying"),
    ("陈香茹", "fang_suying"),
    ("昊成木", "fang_suying"),
    ("宓成舟", "fang_suying"),
    ("芳蘋儿", "fang_suying"),
    ("褚毓青", "fang_suying"),
    ("褚毓君", "fang_suying"),
    ("赶尸人", "jache"),
    ("亓海楼", "jache"),
    ("程sir", "office_a1"),
    ("安", "an_sister"),
    ("桉", "ahn_brother"),
)

# 우선순위 2: 전체 파일명(및 资料/立绘/<폴더명>) 기준 키워드 테이블 (긴 키워드 우선 매칭)
_RAW_KEYWORD_GROUPS: Final[dict[str, tuple[str, ...]]] = {
    "soju": ("小小小朱", "小小朱", "少年朱", "朱耀星", "小朱", "假朱"),
    "jache": (
        "子车男主",
        "子车女主",
        "小子车",
        "子车",
        "刘井娘",
        "孟医生",
        "亓海楼",
        "梅先生",
        "老四",
        "小孟",
        "魍魉",
        "袖袖",
        "猴哥",
        "阿帛",
        "老二",
        "老三",
        "梅梅",
        "秽秽",
        "赶尸",
    ),
    "cheongseong": ("小小青城", "小青城", "刘青城", "刘箐橙", "刘衾之", "青城"),
    "an_sister": ("校服安", "少年安", "公主安", "束雨安", "幼安", "钟梦", "莺莺", "小王", "阿鱼", "尤阙"),
    "ahn_brother": ("校服桉", "少年桉", "连生桉", "束宇桉", "幼桉"),
    "somo": ("莫医生", "中学莫", "小小莫", "莫承威", "小莫", "莫医", "蘑菇"),
    "naeha": ("佴和",),
    "nohwe": ("怀蕴清", "老怀", "糖豆"),
    "yujeong": ("小刘井", "刘靖平", "刘井"),
    "baekryeong": ("白岭", "白导"),
    "aengaeng": ("少年缨", "时兆缨", "嘤嘤", "幼缨"),
    "gugu": ("九生有幸", "九九"),
    "protagonist": ("离宇亭", "离雨婷", "男主", "女主"),
    "shunzi": ("顺子", "符顺"),
    "fang_suying": (
        "木镜理",
        "陈香茹",
        "昊成木",
        "宓成舟",
        "芳蘋儿",
        "木镜绾",
        "褚毓青",
        "褚毓君",
        "方宿",
        "小木",
        "小陈",
        "蒋乘",
        "严礼",
        "张晓",
    ),
    "jubyeon": ("疏南风", "主编"),
    "di_senior": ("狄红霞", "狄姐"),
    "sasa": ("砂砂",),
    "beibei": ("贝俸陵", "贝贝"),
    "wusong": ("毋颂",),
    "xiaozhi": ("小芝",),
    "daimi": ("戴米",),
    "bai_wuchang": ("白无常",),
    "hei_wuchang": ("黑无常",),
    "office_a1": ("白月光", "程sir", "巫姐", "花堇", "小花", "金姐", "余平", "白苑", "小薛"),
    "doll_lace_a5": ("樱桃小姐", "尖刺小丑", "冲天辫", "快快兔", "白兔", "七七", "跳棋", "国王", "剪刀"),
}

# (keyword, ribbon_id)를 길이 내림차순으로 정렬해 긴 키워드가 항상 우선 매칭되게 구성
KEYWORD_RULES_SORTED: Final[tuple[tuple[str, str], ...]] = tuple(
    sorted(
        [(kw, rid) for rid, kws in _RAW_KEYWORD_GROUPS.items() for kw in kws],
        key=lambda x: (-len(x[0]), x[0]),
    )
)


def extract_v2_name_target(logical_path: str) -> str:
    """논리 경로에서 캐릭터 판별용 핵심 이름(资料/立绘는 폴더명, 그 외는 확장자 제외 파일명)을 추출합니다."""
    parts = logical_path.split("/")
    if logical_path.startswith("Graphics/Other/资料/立绘/") and len(parts) >= 6:
        return parts[4]
    return parts[-1].rsplit(".", 1)[0]


def resolve_v2_ribbon_id(logical_path: str) -> tuple[str, str, bool]:
    """논리 경로를 V2 26종 리본 ID로 매핑합니다.

    Returns:
        (ribbon_id, matched_keyword, is_fallback)
    """
    target = extract_v2_name_target(logical_path)

    # 1) 파일명 접두 우선 규칙 (긴 접두 우선)
    for pref, rid in sorted(PREFIX_PRIORITY_RULES, key=lambda x: -len(x[0])):
        if target.startswith(pref):
            return rid, pref, False

    # 2) 전체 파일명/폴더명 긴 키워드 우선 매칭
    for kw, rid in KEYWORD_RULES_SORTED:
        if kw in target:
            return rid, kw, False

    # 3) 최후 fallback: office_a1
    return DEFAULT_FALLBACK_V2, "(fallback)", True
