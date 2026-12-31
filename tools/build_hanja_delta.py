"""《두칠(頭七)》 한국 한자 독음 선택 모드 델타 생성 및 검증 도구.

- 입력:
  - translations/glossary.json (원본 화자/용어집)
  - translations/input/batch_*.json (원문 zh 게이트 확인용)
  - translations/done/batch_*.json (중국어 발음판 번역 ko)
  - 선택적 matched-hanja-map.json (화이트리스트 통과 독음 우선 참조)
- 출력:
  - translations/hanja-map.json (표시용 인명·호칭 매핑표, 로컬 전용)
  - translations/translations-hanja-delta.json (변경된 d_/c_/v_ 키만, 원문 zh 미포함)
  - translations/glossary-hanja.json (독음판 최소 화자 맵)
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import datetime
import json
import re
import struct
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from apply_translations import load_all_done
from check_batches import load_speaker_glossary
from make_batches import CTRL_RE
from sync_version import load_release
from pack import default_work_dir


def _now_utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_hangul(ch: str) -> bool:
    return "\uac00" <= ch <= "\ud7a3"


def _jongseong(ch: str) -> int:
    return (ord(ch) - 0xAC00) % 28


@dataclass(frozen=True)
class NameRule:
    zh_gates: tuple[str, ...]  # 원문 zh에 이 중 하나 이상 포함 시에만 적용
    ko_pinyin: str  # 번역 ko에서 찾을 문자열
    ko_hanja: str  # 치환할 한국 한자 독음 문자열
    kind: str  # full_name | title | given | affix | homophone
    source: str  # matched | glossary | derived
    zh_exclude: tuple[str, ...] = ()  # 원문 zh에 이 중 하나라도 포함 시 제외 (동음이의 보호)
    require_word_end: bool = False  # 직후가 한글이면 제외 (조사 제외)
    allow_without_zh: bool = False  # 일반어/동명이인 모호성이 없는 고유 병음 표기 한정 zh 게이트 완화


# 1) 핵심 83+ 순수 인명·호칭 매핑 규칙.
#    - matched-hanja-map.json(41+46인) 우선 채택, 띄어쓰기/직함은 기존 패치 기준 통일.
#    - 어두 두음법칙 적용(이·유·임·양·연·나·노·여), 어중 ㄹ 유지.
#    - 기관명·지명·민속 의역(강시몰이 등)·기본 ID(익명)·의역된 별명/역할은 제외.
RAW_RULES: list[NameRule] = [
    # --- 풀네임 (matched-hanja-map.json 우선) ---
    NameRule(("子车甫昭",), "즈처 푸자오", "자거보소", "full_name", "matched"),
    NameRule(("子车甫昭",), "즈처푸자오", "자거보소", "full_name", "matched"),
    NameRule(("亓海楼",), "치하이러우", "기해루", "full_name", "matched"),
    NameRule(("刘衾之",), "류친즈", "유금지", "full_name", "matched"),
    NameRule(("刘青城",), "류칭청", "유청성", "full_name", "matched"),
    NameRule(("孟元彦",), "멍위안옌", "맹원언", "full_name", "matched"),
    NameRule(("岳芳茗",), "웨팡밍", "악방명", "full_name", "matched"),
    NameRule(("巫家慧",), "우자후이", "무가혜", "full_name", "matched"),
    NameRule(("束宇桉", "束雨安", "束母", "宇桉", "雨安", "束yu an", "束兄妹"), "수위안", "속우안", "full_name", "matched"),
    NameRule(("怀蕴清", "蕴清", "老怀", "怀先生"), "화이윈칭", "회운청", "full_name", "matched"),
    NameRule(("朱耀星", "耀星"), "주야오싱", "주요성", "full_name", "matched"),
    NameRule(("时兆缨", "兆缨", "缨缨"), "스자오잉", "시조영", "full_name", "matched"),
    NameRule(("莫承威", "承威"), "모청웨이", "막승위", "full_name", "matched"),
    NameRule(("刘箐橙", "箐橙", "橙哥"), "류징청", "유정등", "full_name", "matched"),
    NameRule(("木镜理", "镜理"), "무징리", "목경리", "full_name", "glossary"),
    NameRule(("疏南风", "南风"), "수난펑", "소남풍", "full_name", "matched"),
    NameRule(("陈香茹", "香茹"), "천샹루", "진향여", "full_name", "glossary"),
    NameRule(("贝俸陵", "俸陵"), "베이펑링", "패봉릉", "full_name", "matched"),
    NameRule(("狄红霞", "红霞"), "디훙샤", "적홍하", "full_name", "matched"),
    NameRule(("子车", "车哥", "车先生"), "즈처", "자거", "full_name", "matched"),
    NameRule(("张路", "张璐"), "장루", "장로", "full_name", "matched"),
    NameRule(("张成良",), "장청량", "장성량", "full_name", "derived"),
    NameRule(("方园",), "팡위안", "방원", "full_name", "derived"),
    NameRule(("秋娥",), "추어", "추아", "full_name", "derived"),
    NameRule(("褚毓君",), "추위쥔", "저육군", "full_name", "derived"),
    NameRule(("朱升泰",), "주성타이", "주승태", "full_name", "derived"),
    NameRule(("于忠",), "위중", "우충", "full_name", "derived"),
    NameRule(("祝家瑜", "家瑜"), "주자위", "축가유", "full_name", "derived"),
    NameRule(("祝家枰",), "주자핑", "축가평", "full_name", "derived"),
    NameRule(("小莫", "小漠"), "샤오모", "소막", "full_name", "matched"),
    NameRule(("陈君玲",), "천쥔링", "진군령", "full_name", "derived"),
    NameRule(("阿娣", "阿di", "阿蒂"), "아디", "아제", "affix", "derived"),
    NameRule(("方宿影",), "팡수잉", "방숙영", "full_name", "matched"),
    NameRule(("朱五明",), "주우밍", "주오명", "full_name", "matched"),
    NameRule(("朱漠星",), "주모싱", "주막성", "full_name", "matched"),
    # (중복 제거된 束宇桉/朱耀星/时兆缨/莫承威/刘箐橙/疏南风/贝俸陵/狄红霞/子车/张路/小莫는 상단 통합 규칙 사용)
    NameRule(("江佑珠",), "장여우주", "강우주", "full_name", "matched"),
    NameRule(("江清鲤", "江请鲤"), "장칭리", "강청리", "full_name", "matched"),
    NameRule(("沈袖袖",), "선슈슈", "침수수", "full_name", "matched"),
    NameRule(("袁新梅",), "위안신메이", "원신매", "full_name", "matched"),
    NameRule(("金逢缘",), "진펑위안", "금봉연", "full_name", "matched"),
    NameRule(("离宇亭", "离雨婷"), "리위팅", "이우정", "full_name", "matched"),
    NameRule(("余平",), "위핑", "여평", "full_name", "matched"),
    NameRule(("佴和",), "나이허", "내하", "full_name", "matched"),
    NameRule(("毋颂",), "우쑹", "무송", "full_name", "matched"),
    NameRule(("白岭",), "바이링", "백령", "full_name", "matched"),
    NameRule(("符顺",), "푸순", "부순", "full_name", "matched"),
    NameRule(("花堇",), "화진", "화근", "full_name", "matched"),
    NameRule(("新梅",), "신메이", "신매", "full_name", "matched"),
    NameRule(("青城",), "칭청", "청성", "full_name", "matched"),
    NameRule(("顺子",), "순즈", "순자", "full_name", "matched"),
    NameRule(("影儿",), "잉얼", "영아", "full_name", "matched"),
    NameRule(("袖袖",), "슈슈", "수수", "full_name", "matched"),
    # --- 동명이인 蒋乘/蒋承/蒋呈/蒋诚/蒋成/蒋城/蒋澄 ---
    NameRule(("蒋乘",), "장청(乘)", "장승(乘)", "homophone", "matched"),
    NameRule(("蒋承",), "장청(承)", "장승(承)", "homophone", "matched"),
    NameRule(("蒋呈", "呈现的呈"), "장청(呈)", "장정(呈)", "homophone", "matched"),
    NameRule(("蒋诚",), "장청(诚)", "장성(诚)", "homophone", "matched"),
    NameRule(("蒋诚",), "장청(誠)", "장성(誠)", "homophone", "matched"),
    NameRule(("蒋成",), "장청(成)", "장성(成)", "homophone", "glossary"),
    NameRule(("蒋城",), "장청(城)", "장성(城)", "homophone", "glossary"),
    NameRule(("蒋澄",), "장청(澄)", "장징(澄)", "homophone", "glossary"),
    # 단독 '장청'은 원문에 하나의 독음 계열만 있을 때만 치환
    NameRule(("蒋乘", "蒋承"), "장청", "장승", "homophone", "matched", zh_exclude=("蒋呈", "蒋诚", "蒋成", "蒋城", "蒋澄")),
    NameRule(("蒋呈",), "장청", "장정", "homophone", "matched", zh_exclude=("蒋乘", "蒋承", "蒋诚", "蒋成", "蒋城", "蒋澄")),
    NameRule(("蒋诚",), "장청", "장성", "homophone", "matched", zh_exclude=("蒋乘", "蒋承", "蒋呈", "蒋澄")),
    # --- 풀네임 (glossary 보충: 누락 42명 + 주요 단역) ---
    NameRule(("刘靖平",), "류징핑", "유정평", "full_name", "glossary"),
    NameRule(("刘沣军",), "류펑쥔", "유풍군", "full_name", "glossary"),
    NameRule(("刘建隆",), "류젠룽", "유건륭", "full_name", "glossary"),
    NameRule(("连荞莺",), "롄차오잉", "연교앵", "full_name", "glossary"),
    NameRule(("芳蘋儿",), "팡핑얼", "방빈아", "full_name", "glossary"),
    # 예명과 본명을 떠올릴 때 같은 소리로 읽히는 두 글자를 차례로 구별해요.
    NameRule(("苹果，苹花",), "핑궈", "평과", "homophone", "derived"),
    NameRule(("苹花",), "핑화", "평화", "given", "derived"),
    NameRule(("苹儿，蘋儿",), "핑얼…… 핑얼", "평아…… 빈아", "homophone", "derived"),
    NameRule(("蘋儿",), "핑얼", "빈아", "given", "derived"),
    NameRule(("昊成木",), "하오청무", "호성목", "full_name", "glossary"),
    NameRule(("木镜绾",), "무징완", "목경완", "full_name", "glossary"),
    NameRule(("宓成舟",), "미청저우", "복성주", "full_name", "glossary"),
    NameRule(("钟梦",), "중멍", "종몽", "full_name", "glossary"),
    NameRule(("张明陵",), "장밍링", "장명릉", "full_name", "glossary"),
    NameRule(("田学然",), "톈쉐란", "전학연", "full_name", "glossary"),
    NameRule(("高凡易",), "가오판이", "고범이", "full_name", "glossary"),
    NameRule(("米知远",), "미즈위안", "미지원", "full_name", "glossary"),
    NameRule(("白苑",), "바이위안", "백원", "full_name", "glossary"),
    NameRule(("蒋阳阁",), "장양거", "장양각", "full_name", "glossary"),
    NameRule(("方小琴",), "팡샤오친", "방소금", "full_name", "glossary"),
    NameRule(("邹白",), "저우바이", "추백", "full_name", "glossary", zh_exclude=("周白",)),
    NameRule(("周白",), "저우바이", "주백", "full_name", "derived", zh_exclude=("邹白",)),
    NameRule(("张锋",), "장펑", "장봉", "full_name", "glossary"),
    NameRule(("张晓",), "장샤오", "장효", "full_name", "glossary"),
    NameRule(("寿千秽",), "서우첸후이", "수천예", "full_name", "glossary"),
    NameRule(("王.晨育", "王晨育"), "왕천위", "왕신육", "full_name", "glossary"),
    NameRule(("陈.云", "陈云"), "천윈", "진운", "full_name", "glossary"),
    NameRule(("梅黎阳",), "메이리양", "매려양", "full_name", "glossary"),
    NameRule(("严礼", "礼哥"), "옌리", "엄례", "full_name", "glossary"),
    NameRule(("刘井",), "류징", "유정", "full_name", "glossary"),
    NameRule(("吉天照",), "지톈자오", "길천조", "full_name", "glossary"),
    NameRule(("梁颜梅",), "량옌메이", "양안매", "full_name", "glossary"),
    NameRule(("陈平",), "천핑", "진평", "full_name", "derived"),
    NameRule(("陈兔",), "천투", "진토", "full_name", "derived"),
    NameRule(("昊天佑",), "하오톈여우", "호천우", "full_name", "derived"),
    NameRule(("仇鸿",), "추훙", "구홍", "full_name", "derived"),
    NameRule(("钟素梅",), "중쑤메이", "종소매", "full_name", "derived"),
    NameRule(("闾厮年",), "뤼쓰녠", "여사년", "full_name", "derived"),
    NameRule(("七七",), "치치", "칠칠", "full_name", "glossary", zh_exclude=("欺欺",)),
    # --- 아(阿) / 소(小) / 노(老) 애칭 ---
    NameRule(("阿帛",), "아보", "아백", "affix", "glossary"),
    NameRule(("阿芳",), "아팡", "아방", "affix", "glossary"),
    NameRule(("阿鱼",), "아위", "아어", "affix", "glossary", zh_exclude=("阿宇", "阿雨")),
    NameRule(("阿宇", "阿雨"), "아위", "아우", "affix", "glossary", zh_exclude=("阿鱼",)),
    NameRule(("阿泰",), "아타이", "아태", "affix", "glossary"),
    NameRule(("阿水",), "아수이", "아수", "affix", "glossary"),
    NameRule(("阿逢", "阿锋", "阿峰", "阿feng"), "아펑", "아봉", "affix", "derived"),
    NameRule(("阿云",), "아윈", "아운", "affix", "derived"),
    NameRule(("阿平",), "아핑", "아평", "affix", "derived"),
    NameRule(("阿莲",), "아롄", "아련", "affix", "derived"),
    NameRule(("阿青",), "아칭", "아청", "affix", "derived"),
    NameRule(("阿锁",), "아숴", "아쇄", "affix", "derived"),
    NameRule(("井子",), "징즈", "정자", "affix", "derived"),
    NameRule(("小花",), "샤오화", "소화", "affix", "derived"),
    NameRule(("小路",), "샤오루", "소로", "affix", "derived"),
    NameRule(("小梅",), "샤오메이", "소매", "affix", "derived"),
    NameRule(("小朱",), "샤오주", "소주", "affix", "glossary", zh_exclude=("小洙",)),
    NameRule(("小芝",), "샤오즈", "소지", "affix", "glossary"),
    NameRule(("小琴",), "샤오친", "소금", "affix", "glossary"),
    NameRule(("小王",), "샤오왕", "소왕", "affix", "glossary"),
    NameRule(("小薛",), "샤오쉐", "소설", "affix", "glossary"),
    NameRule(("小米",), "샤오미", "소미", "affix", "derived"),
    NameRule(("小刘",), "샤오류", "소유", "affix", "derived"),
    NameRule(("小李",), "샤오리", "소리", "affix", "derived"),
    NameRule(("小孟",), "샤오멍", "소맹", "affix", "derived"),
    NameRule(("小田",), "샤오톈", "소전", "affix", "derived"),
    NameRule(("平子",), "핑즈", "평자", "affix", "derived"),
    NameRule(("老怀",), "라오화이", "노회", "affix", "derived"),
    NameRule(("老怀",), "화이 아저씨", "회 아저씨", "affix", "derived"),
    NameRule(("老怀",), "화이 녀석", "회 녀석", "affix", "derived"),
    NameRule(("老刘",), "라오류", "노유", "affix", "derived"),
    NameRule(("老刘",), "류 영감", "유 영감", "affix", "derived"),
    NameRule(("老刘",), "류 형", "유 형", "affix", "derived"),
    NameRule(("老宋",), "라오쑹", "노송", "affix", "derived"),
    NameRule(("老宋", "宋老头"), "쑹 영감", "송 영감", "affix", "derived"),
    NameRule(("老宋",), "쑹 씨", "송 씨", "title", "derived"),
    NameRule(("卞家", "老卞", "卞丫头"), "볜 씨", "변 씨", "title", "derived"),
    NameRule(("卞姨",), "볜 아줌마", "변 아줌마", "title", "derived"),
    NameRule(("卞……",), "볜……", "변……", "title", "derived"),
    # --- 성 + 직함 (띄어쓰기·직함은 기존 패치 기준) ---
    NameRule(("束兄妹", "束父", "束母", "束家"), "수 씨 남매", "속 씨 남매", "title", "derived"),
    NameRule(("束兄妹",), "수씨 남매", "속씨 남매", "title", "derived"),
    NameRule(("束兄妹", "束父", "束母", "束家"), "수 남매", "속 남매", "title", "derived"),
    NameRule(("白父",), "바이 가문 아버지", "백 가문 아버지", "title", "derived"),
    NameRule(("白父",), "바이 아버지", "백 아버지", "title", "derived"),
    NameRule(("白先生", "姓白", "白姓", "白父"), "바이 씨", "백 씨", "title", "derived"),
    NameRule(("姓白",), "바이씨", "백씨", "title", "derived"),
    NameRule(("白老爷",), "바이 어르신", "백 어르신", "title", "derived"),
    NameRule(("小白导演",), "샤오바이 감독", "소백 감독", "title", "derived"),
    NameRule(("刘老二",), "류 씨네 둘째", "유 씨네 둘째", "title", "derived"),
    NameRule(("刘家", "刘姓", "姓刘", "刘老二", "刘老七", "刘先生", "老刘"), "류 씨", "유 씨", "title", "derived"),
    NameRule(("刘叔",), "류 아저씨", "유 아저씨", "title", "derived"),
    NameRule(("姓莫",), "모 씨", "막 씨", "title", "derived"),
    NameRule(("姓莫",), "모씨", "막씨", "title", "derived"),
    NameRule(("姓孟",), "멍씨", "맹씨", "title", "derived"),
    NameRule(("姓“孟”",), '"멍"', '"맹"', "title", "derived"),
    NameRule(("姓孟", "孟老大", "孟老二", "老孟", "孟家"), "멍 씨", "맹 씨", "title", "derived"),
    NameRule(("姓梅",), "메이 씨", "매 씨", "title", "derived"),
    NameRule(("姓梅",), "메이씨", "매씨", "title", "derived"),
    NameRule(("姓褚",), "추 씨", "저 씨", "title", "derived"),
    NameRule(("姓陈", "陈婆婆", "陈家", "老陈", "陈先生"), "천 씨", "진 씨", "title", "derived"),
    NameRule(("姓陈",), "천씨", "진씨", "title", "derived"),
    NameRule(("田家", "姓田"), "톈 씨", "전 씨", "title", "derived"),
    NameRule(("姓昊",), "하오 씨", "호 씨", "title", "derived"),
    NameRule(("方先生",), "팡 선생", "방 선생", "title", "derived"),
    NameRule(("姓方", "方家", "方老爷"), "팡 씨", "방 씨", "title", "derived"),
    NameRule(("方家",), "팡가", "방가", "title", "derived"),
    NameRule(("方姑娘",), "팡 아가씨", "방 아가씨", "title", "derived"),
    NameRule(("吉先生", "吉天照"), "지 씨", "길 씨", "title", "derived"),
    NameRule(("严老板",), "옌 사장", "엄 사장", "title", "derived"),
    NameRule(("姓余",), "위 씨", "여 씨", "title", "derived"),
    NameRule(("怀哥",), "화이 형", "회 형", "title", "derived"),
    NameRule(("姓钟",), "중 씨", "종 씨", "title", "derived"),
    # 성과 이름을 따로 풀이하는 일기에서 따옴표 안의 글자만 바꿔요.
    NameRule(("姓钟",), "'중'", "'종'", "title", "derived"),
    NameRule(("单一个梦字",), "'멍'", "'몽'", "given", "derived"),
    NameRule(("“漠”", "“莫”"), '"모"', '"막"', "given", "derived"),
    NameRule(("哪个“feng",), '"펑"', '"봉"', "given", "derived"),
    NameRule(("连先生",), "롄 선생", "연 선생", "title", "derived"),
    NameRule(("姓木", "木家"), "무 씨", "목 씨", "title", "derived"),
    NameRule(("姓梁", "梁老四", "梁家"), "량 씨", "양 씨", "title", "derived"),
    NameRule(("花堇",), "화진 씨", "화근 씨", "title", "derived", allow_without_zh=True),
    NameRule(("孟父",), "멍 씨 아버지", "맹 씨 아버지", "title", "glossary"),
    NameRule(("刘老二",), "류 씨 둘째", "유 씨 둘째", "title", "glossary"),
    NameRule(("刘老二",), "류 둘째", "유 둘째", "title", "glossary"),
    NameRule(("刘屠户",), "류 도살꾼", "유 도살꾼", "title", "glossary"),
    NameRule(("方少爷",), "팡 도련님", "방 도련님", "title", "glossary"),
    NameRule(("方老爷",), "팡 나리", "방 나리", "title", "glossary"),
    NameRule(("陈叔",), "천 아저씨", "진 아저씨", "title", "glossary"),
    NameRule(("陈婆",), "천 할머니", "진 할머니", "title", "glossary"),
    NameRule(("陈婆",), "천 할멈", "진 할멈", "title", "glossary"),
    NameRule(("莫医生", "莫承威", "小莫"), "모 의사", "막 의사", "title", "glossary"),
    NameRule(("莫医生", "莫承威", "小莫"), "모의사", "막의사", "title", "glossary"),
    NameRule(("孟医生", "孟元彦", "孟大夫"), "멍 의사", "맹 의사", "title", "glossary"),
    NameRule(("孟医生", "孟元彦"), "멍의사", "맹의사", "title", "glossary"),
    NameRule(("木医生", "木镜理"), "무 의사", "목 의사", "title", "glossary"),
    NameRule(("木医生", "木镜理"), "무의사", "목의사", "title", "glossary"),
    NameRule(("白导演", "白导"), "바이 감독", "백 감독", "title", "matched"),
    NameRule(("白导演", "白导"), "바이감독", "백감독", "title", "matched"),
    NameRule(("梅先生",), "메이 선생", "매 선생", "title", "matched"),
    NameRule(("梅先生",), "메이선생", "매선생", "title", "matched"),
    NameRule(("梅先生",), "메이 씨", "매 씨", "title", "matched"),
    NameRule(("狄姐",), "디 선배", "적 선배", "title", "glossary"),
    NameRule(("狄姐",), "디 언니", "적 언니", "title", "glossary"),
    NameRule(("狄姐",), "디 누나", "적 누나", "title", "glossary"),
    NameRule(("狄小姐",), "디 아가씨", "적 아가씨", "title", "glossary"),
    NameRule(("狄小姐",), "디 씨", "적 씨", "title", "glossary"),
    NameRule(("红花女(狄)", "红花女（狄）"), "홍화녀(디)", "홍화녀(적)", "title", "glossary"),
    NameRule(("李姐",), "리 언니", "이 언니", "title", "glossary"),
    NameRule(("李姐",), "리 누나", "이 누나", "title", "glossary"),
    NameRule(("怀先生",), "화이 선생", "회 선생", "title", "derived"),
    NameRule(("怀先生",), "화이 씨", "회 씨", "title", "derived"),
    NameRule(("连小姐",), "롄 아가씨", "연 아가씨", "title", "derived"),
    NameRule(("连小姐",), "롄 씨", "연 씨", "title", "derived"),
    NameRule(("宓先生",), "미 선생", "복 선생", "title", "derived"),
    NameRule(("宓先生",), "미 씨", "복 씨", "title", "derived"),
    NameRule(("刘先生", "老刘"), "류 선생", "유 선생", "title", "derived"),
    NameRule(("严先生",), "옌 선생", "엄 선생", "title", "glossary"),
    NameRule(("严先生", "姓严"), "옌 씨", "엄 씨", "title", "glossary"),
    # 글자색이 성 뒤에서 끝나 ‘씨’와 떨어져 있어요. 다른 이름의 첫 글자는 그대로 둬요.
    NameRule(("姓严",), "옌", "엄", "title", "derived", require_word_end=True),
    NameRule(("褚先生",), "추 선생", "저 선생", "title", "glossary"),
    NameRule(("褚先生",), "추 씨", "저 씨", "title", "glossary"),
    NameRule(("余老师",), "위 선생", "여 선생", "title", "derived"),
    NameRule(("钟小姐",), "중 아가씨", "종 아가씨", "title", "derived"),
    NameRule(("钟小姐",), "중 씨", "종 씨", "title", "derived"),
    NameRule(("陈先生",), "천 선생", "진 선생", "title", "derived"),
    NameRule(("疏先生",), "수 선생", "소 선생", "title", "derived"),
    NameRule(("疏先生",), "수 씨", "소 씨", "title", "derived"),
    NameRule(("橙哥",), "징청 형", "정등 형", "title", "derived"),
    NameRule(("橙哥",), "징청 오빠", "정등 오빠", "title", "derived"),
    # --- 이름 단독 (풀네임/호칭 이후 적용, strict zh 게이트) ---
    NameRule(("甫昭",), "푸자오", "보소", "given", "derived"),
    NameRule(("蕴清",), "윈칭", "운청", "given", "derived"),
    NameRule(("耀星",), "야오싱", "요성", "given", "derived"),
    NameRule(("五明",), "우밍", "오명", "given", "derived"),
    NameRule(("兆缨",), "자오잉", "조영", "given", "derived"),
    NameRule(("缨缨",), "잉잉", "영영", "given", "derived"),
    NameRule(("箐橙",), "징청", "정등", "given", "derived"),
    NameRule(("衾之",), "친즈", "금지", "given", "derived"),
    NameRule(("宿影",), "수잉", "숙영", "given", "derived"),
    NameRule(("香茹",), "샹루", "향여", "given", "derived"),
    NameRule(("荞莺",), "차오잉", "교앵", "given", "derived"),
    NameRule(("佑珠",), "여우주", "우주", "given", "derived"),
    NameRule(("清鲤",), "칭리", "청리", "given", "derived"),
    NameRule(("镜理",), "징리", "경리", "given", "derived"),
    NameRule(("镜绾",), "징완", "경완", "given", "derived"),
    NameRule(("成舟",), "청저우", "성주", "given", "derived"),
    NameRule(("成木",), "청무", "성목", "given", "derived"),
    NameRule(("芳茗",), "팡밍", "방명", "given", "derived"),
    NameRule(("承威",), "청웨이", "승위", "given", "derived"),
    NameRule(("元彦",), "위안옌", "원언", "given", "derived"),
    NameRule(("学然",), "쉐란", "학연", "given", "derived"),
    NameRule(("知远",), "즈위안", "지원", "given", "derived"),
    NameRule(("明陵",), "밍링", "명릉", "given", "derived"),
    NameRule(("俸陵",), "펑링", "봉릉", "given", "derived"),
    NameRule(("南风",), "난펑", "남풍", "given", "derived"),
    NameRule(("逢缘",), "펑위안", "봉연", "given", "derived"),
    NameRule(("凡易",), "판이", "범이", "given", "derived"),
    NameRule(("宇桉", "雨安"), "위안", "우안", "given", "derived", zh_exclude=("束宇桉", "束雨安", "米知远", "白苑")),
    # --- 같은 사람 · 집안이 두 가지로 적히던 자리(1.5.6). 다른 줄에서 이미 쓰는 독음에 맞춰요 ---
    NameRule(("莺莺",), "잉잉", "앵앵", "given", "derived"),
    NameRule(("xx莺",), "○○잉", "○○앵", "given", "derived"),
    NameRule(("xx茗",), "○○밍", "○○명", "given", "derived"),
    NameRule(("茗茗",), "밍밍", "명명", "given", "derived"),
    NameRule(("阿苑",), "아위안", "아원", "affix", "derived"),
    NameRule(("陈菟",), "천투", "진토", "full_name", "derived"),
    NameRule(("蒋成",), "장청", "장성", "homophone", "derived", zh_exclude=("蒋乘", "蒋承", "蒋呈", "蒋诚", "蒋城", "蒋澄")),
    NameRule(("怀老弟",), "화이 아우", "회 아우", "affix", "derived"),
    NameRule(("老怀",), "화이", "노회", "affix", "derived"),
    NameRule(("怀……",), "화이……", "회……", "given", "derived"),
    NameRule(("靖平",), "징핑", "정평", "given", "derived"),
    NameRule(("子车甫磬",), "즈처 푸칭", "자거보경", "full_name", "derived"),
    NameRule(("袖儿",), "슈얼", "수아", "given", "derived"),
    NameRule(("秋儿",), "추얼", "추아", "given", "derived"),
    NameRule(("井儿", "井啊"), "징아", "정아", "given", "derived"),
    NameRule(("平哥",), "핑 형", "평 형", "affix", "derived"),
    NameRule(("我们家平", "平才几岁", "带着平"), "핑이", "평이", "given", "derived"),
    NameRule(("米远山",), "미위안산", "미원산", "full_name", "derived"),
    NameRule(("巫華本名",), "팡시밍", "방석명", "full_name", "derived"),
    NameRule(("方琴",), "팡친", "방금", "full_name", "derived"),
    NameRule(("连郡之",), "롄쥔즈", "연군지", "full_name", "derived"),
    NameRule(("朱星耀",), "주싱야오", "주성요", "full_name", "derived"),
    NameRule(("钟美琪",), "중메이치", "종미기", "full_name", "derived"),
    NameRule(("汤华容",), "탕화룽", "탕화용", "full_name", "derived"),
    NameRule(("陈明德",), "천밍더", "진명덕", "full_name", "derived"),
    NameRule(("天佑",), "톈여우", "천우", "given", "derived", zh_exclude=("昊天佑",)),
    NameRule(("孟燕雪",), "멍옌쉐", "맹연설", "full_name", "derived"),
    NameRule(("白悦光",), "바이웨광", "백열광", "full_name", "derived"),
    NameRule(("悦光",), "웨광", "열광", "given", "derived"),
    NameRule(("吉先生",), "샤오지", "소길", "affix", "derived"),
    NameRule(("白家",), "바이 가문", "백 가문", "title", "derived"),
    NameRule(("白大导演",), "바이 대감독", "백 대감독", "title", "derived"),
    NameRule(("白先生",), "바이 선생", "백 선생", "title", "derived"),
    NameRule(("白姓",), "바이 모", "백 모", "title", "derived"),
    NameRule(("姓白",), "바이란 놈", "백이란 놈", "title", "derived"),
    NameRule(("方家",), "팡 가문", "방 가문", "title", "derived"),
    NameRule(("方家",), "팡씨", "방씨", "title", "derived"),
    NameRule(("方大姐",), "팡 아주머니", "방 아주머니", "title", "derived"),
    NameRule(("束家",), "수 씨", "속 씨", "title", "derived"),
    NameRule(("褚家",), "추 씨", "저 씨", "title", "derived"),
    NameRule(("刘老头",), "류 영감", "유 영감", "title", "derived"),
    NameRule(("连学姐",), "롄 선배", "연 선배", "title", "derived"),
    NameRule(("江婶",), "장 아줌마", "강 아줌마", "title", "derived"),
    NameRule(("老江家",), "장 씨", "강 씨", "title", "derived"),
    NameRule(("李婶", "李大娘"), "리 아주머니", "이 아주머니", "title", "derived"),
    NameRule(("李婶",), "리 아줌마", "이 아줌마", "title", "derived"),
    NameRule(("李二哥",), "리 아저씨", "이 아저씨", "title", "derived"),
    NameRule(("老李家",), "리 씨", "이 씨", "title", "derived"),
    # 말을 더듬거나 글자 뜻을 풀며 이름을 끊어 적은 자리
    NameRule(("子，车，甫，昭",), "즈, 처, 푸, 자, 오", "자, 거, 보, 소", "given", "derived"),
    NameRule(("子……车",), "즈……처", "자……거", "given", "derived"),
    NameRule(("子……",), "즈……", "자……", "given", "derived", zh_exclude=("子……车……甫",)),
    NameRule(("“逢”", "“逢”字"), '"펑"', '"봉"', "given", "derived"),
    NameRule(("阿……逢",), "아……펑", "아……봉", "given", "derived"),
    NameRule(("严……礼",), "옌…… 리", "엄…… 례", "given", "derived"),
    NameRule(("“严”字", "「严？」"), "옌", "엄", "title", "derived", require_word_end=True),
    NameRule(("青……城",), "칭…… 청", "청…… 성", "given", "derived"),
    NameRule(("青……城",), "바이……", "백……", "title", "derived"),
    NameRule(("方……宿影", "姓方"), "팡", "방", "title", "derived", require_word_end=True),
    NameRule(("姓方",), "팡, 이름", "방, 이름", "title", "derived"),
    NameRule(("孟……",), "멍……", "맹……", "title", "derived"),
    NameRule(("是孟燕雪",), "멍……", "맹……", "title", "derived"),
    NameRule(("束……",), "수……", "속……", "title", "derived"),
    NameRule(("疏……",), "수……", "소……", "title", "derived"),
    NameRule(("苹……花",), "핑……화", "평……화", "given", "derived"),
    NameRule(("井……",), "징……", "정……", "given", "derived"),
    NameRule(("连，连小姐",), "롄, 롄 씨", "연, 연 씨", "title", "derived"),
    NameRule(("叫什么梁",), "량……", "양……", "title", "derived"),
    NameRule(("什么晓的",), "샤오랬어요", "효랬어요", "given", "derived"),
    NameRule(("束【yu an】",), "수【위안】", "속【우안】", "full_name", "derived"),
    NameRule(("孟是孟子",), "멍은", "맹은", "title", "derived"),
    NameRule(("孟是孟子",), "위안은", "원은", "given", "derived"),
    NameRule(("孟是孟子",), "옌은", "언은", "given", "derived"),
    # 한 글자씩 떼어 적은 이름. 일기의 【晓】【梦】 는 장효와 종몽, 쪽지와 팔찌의 束 은 속우안이에요. 흔한 이름을 늘어놓은 萍 · 娟 · 玲 은 이름 끝 글자라 두음법칙을 안 써요(관령처럼)
    NameRule(("【晓】",), "【샤오】", "【효】", "given", "derived"),
    NameRule(("【梦】",), "【멍】", "【몽】", "given", "derived"),
    NameRule(("【束】",), "【수】", "【속】", "title", "derived"),
    NameRule(("“束”字",), '"수" 자', '"속" 자', "title", "derived"),
    NameRule(("“萍”",), '"핑"', '"평"', "given", "derived"),
    NameRule(("“娟”",), '"쥐안"', '"연"', "given", "derived"),
    NameRule(("“玲”",), '"링"', '"령"', "given", "derived"),
    # --- 애칭과 단역 이름(1.5.6). 규칙에 없어서 중국어 발음으로 남아 있던 이름이에요 ---
    #     한자음이 다른 낱말로 읽히는 애칭은 「이름 + 이 · 아」 로 불러요(예예 → 천예, 월월 → 월이, 단자 → 단이)
    NameRule(("亭亭哥",), "팅팅 형", "정정 형", "given", "derived"),
    NameRule(("婷婷姐",), "팅팅 누나", "정정 누나", "given", "derived"),
    NameRule(("亭亭", "婷婷"), "팅팅", "정정", "given", "derived"),
    NameRule(("芳芳",), "팡팡?", "방방아?", "given", "derived"),
    NameRule(("芳芳",), "팡팡!", "방방아!", "given", "derived"),
    NameRule(("芳芳",), "팡팡……", "방방아……", "given", "derived"),
    NameRule(("芳芳",), "팡팡 좀", "방방이 좀", "given", "derived"),
    NameRule(("芳芳",), "팡팡", "방방", "given", "derived"),
    NameRule(("贝贝",), "베이베이", "패패", "given", "derived"),
    NameRule(("贝……",), "베이", "패", "given", "derived", require_word_end=True),
    NameRule(("陵子",), "링쯔", "능자", "affix", "derived"),
    NameRule(("阿梦",), "아멍,", "아몽아,", "affix", "derived"),
    NameRule(("城儿",), "청얼", "성아", "given", "derived"),
    NameRule(("绳儿",), "성얼", "승아", "given", "derived"),
    NameRule(("秽秽",), "후이후이, ", "천예야, ", "given", "derived"),
    NameRule(("秽秽",), "후이후이", "천예", "given", "derived"),
    NameRule(("慧慧",), "후이후이", "가혜", "given", "derived"),
    NameRule(("巫姐",), "우 언니", "가혜 언니", "title", "derived"),
    NameRule(("巫姐",), "우 누나", "가혜 누나", "title", "derived"),
    NameRule(("巫小姐",), "우 씨", "가혜 씨", "title", "derived"),
    NameRule(("金姐",), "진 누나", "금 누나", "title", "derived"),
    NameRule(("金小姐",), "진 씨", "금 씨", "title", "derived"),
    NameRule(("蛋子",), "단즈, ", "단이야, ", "affix", "derived"),
    NameRule(("蛋子",), "단즈", "단이", "affix", "derived"),
    NameRule(("路路",), "루루", "로로", "given", "derived", allow_without_zh=True),
    NameRule(("隆隆",), "룽룽", "륭륭", "given", "derived"),
    NameRule(("月月",), "웨웨", "월이", "given", "derived"),
    NameRule(("萱萱",), "쉬안쉬안이 ", "훤훤이가 ", "given", "derived"),
    NameRule(("萱萱",), "쉬안쉬안을 ", "훤훤이를 ", "given", "derived"),
    NameRule(("萱萱",), "쉬안쉬안", "훤훤이", "given", "derived"),
    NameRule(("琪琪",), "치치", "기기", "given", "derived"),
    # 처음 자기를 부르는 말이라 기계로 읽히지 않게 이름에 낫표를 둘러요
    NameRule(("欺欺我啊",), "저, 치치는요. 안면", "저 「기기」는요, 안면", "given", "derived"),
    NameRule(("欺欺",), "치치", "기기", "given", "derived"),
    NameRule(("陶哥",), "타오 형", "도 형", "title", "derived"),
    NameRule(("淘淘",), "타오타오", "도도", "given", "derived"),
    NameRule(("瑶瑶",), "야오야오", "요요", "given", "derived"),
    NameRule(("苏苏",), "수수", "소소", "given", "derived"),
    NameRule(("睇睇",), "디디", "제제", "given", "derived"),
    NameRule(("涅老师",), "녜선생", "열선생", "title", "derived"),
    NameRule(("水妹妹",), "수이 동생", "아수 동생", "affix", "derived"),
    NameRule(("阿寿",), "아서우", "아수", "affix", "derived"),
    NameRule(("阿贵",), "아구이가", "아귀란 애가", "affix", "derived"),  # 「아귀가 먹던」 은 귀신으로 읽혀요
    NameRule(("小b",), "샤오비", "소B", "affix", "derived", allow_without_zh=True),
    NameRule(("小明",), "샤오밍", "소명", "affix", "derived"),
    NameRule(("小美",), "샤오메이", "소미", "affix", "derived"),
    NameRule(("小蓝",), "샤오란", "소람", "affix", "derived"),
    NameRule(("小曼",), "샤오만", "소만", "affix", "derived"),
    NameRule(("小孙",), "샤오쑨", "소손", "affix", "derived"),
    NameRule(("小杞",), "샤오치", "소기", "affix", "derived"),
    NameRule(("小陶",), "샤오타오도", "소도 걔도", "affix", "derived"),  # 「소도도」 는 조사와 붙어 안 읽혀요
    NameRule(("小陶",), "샤오타오", "소도", "affix", "derived"),
    NameRule(("小建",), "샤오젠", "소건", "affix", "derived"),
    NameRule(("小洙",), "샤오주", "소수", "affix", "derived"),
    NameRule(("王小明",), "왕샤오밍", "왕소명", "full_name", "derived", allow_without_zh=True),
    NameRule(("文灵",), "원링", "문령", "full_name", "derived"),
    NameRule(("笼竹",), "룽주", "농죽", "full_name", "derived"),
    NameRule(("牧成霖",), "무청린", "목성림", "full_name", "derived"),
    NameRule(("月朋",), "웨펑", "월붕", "full_name", "derived"),
    NameRule(("陈词",), "천츠", "진사", "full_name", "derived"),
    NameRule(("廖惜禄",), "랴오시루", "요석록", "full_name", "derived"),
    NameRule(("岑驳遥",), "천보야오", "잠박요", "full_name", "derived"),
    NameRule(("路融画",), "루룽화", "노융화", "full_name", "derived"),
    NameRule(("殷承秋",), "인청추", "은승추", "full_name", "derived"),
    NameRule(("连生",), "롄성", "연생", "full_name", "derived"),
    NameRule(("李庵",), "리안", "이암", "full_name", "derived"),
    NameRule(("王鬼",), "왕구이", "왕귀", "full_name", "derived"),
    NameRule(("王辛丞",), "왕신청", "왕신승", "full_name", "derived"),
    NameRule(("王执孝",), "왕즈샤오", "왕집효", "full_name", "derived"),
    NameRule(("王子宁",), "왕즈닝", "왕자녕", "full_name", "derived"),
    NameRule(("李安定",), "리안딩", "이안정", "full_name", "derived"),
    # wang qiao ming은 세 군데 모두 병음뿐이라 한자를 짐작하지 않고 두 판에서 왕차오밍으로 읽어요.
    NameRule(("xx明",), "○○밍", "○○명", "given", "derived"),
    NameRule(("xx明",), "××밍", "××명", "given", "derived"),
    NameRule(("汪司成",), "왕쓰청", "왕사성", "full_name", "derived"),
    NameRule(("巩白薇",), "궁바이웨이", "공백미", "full_name", "derived"),
    NameRule(("南宫",), "난궁", "남궁", "title", "derived"),
    NameRule(("南……南宫",), "난…… 난궁", "남…… 남궁", "title", "derived"),
    NameRule(("梁树章",), "량수장", "양수장", "full_name", "derived"),
    NameRule(("高至平",), "가오즈핑", "고지평", "full_name", "derived"),
    NameRule(("高子炎",), "가오쯔옌", "고자염", "full_name", "derived"),
    NameRule(("罗原",), "뤄위안", "나원", "full_name", "derived"),
    NameRule(("周至名",), "저우즈밍", "주지명", "full_name", "derived"),
    NameRule(("刘光庆",), "류광칭", "유광경", "full_name", "derived"),
    NameRule(("管玲",), "관링", "관령", "full_name", "derived"),
    NameRule(("相明",), "샹밍", "상명", "full_name", "derived"),
    NameRule(("徐佳茗",), "쉬자밍", "서가명", "full_name", "derived"),
    NameRule(("樊秀娟",), "판슈쥐안", "번수연", "full_name", "derived"),
    NameRule(("姜巧",), "장차오", "강교", "full_name", "derived"),
    NameRule(("邱福臻",), "추푸전", "구복진", "full_name", "derived"),
    NameRule(("兰琇",), "란슈", "란수", "full_name", "derived"),
    NameRule(("耿竹",), "겅주", "경죽", "full_name", "derived"),
    NameRule(("祝瞳",), "주퉁", "축동", "full_name", "derived"),
    NameRule(("文乐家",), "원러자", "문락가", "full_name", "derived"),
    NameRule(("闵井",), "민징", "민정", "full_name", "derived"),
    NameRule(("山念",), "산녠", "산념", "full_name", "derived"),
    NameRule(("巴珩",), "바헝", "파형", "full_name", "derived"),
    NameRule(("童夏",), "퉁샤", "동하", "full_name", "derived"),
    NameRule(("玉影",), "위잉", "옥영", "full_name", "derived"),
    NameRule(("巫華",), "우화", "무화", "full_name", "derived"),
    NameRule(("方渗",), "팡선", "방삼", "full_name", "derived"),
    NameRule(("活得",), "훠더셴", "활득선", "full_name", "derived"),
    NameRule(("活得",), "훠더톈", "활득전", "full_name", "derived"),
    NameRule(("活得",), "훠더펀", "활득분", "full_name", "derived"),
    NameRule(("活得",), "훠더강", "활득강", "full_name", "derived"),
    NameRule(("活得",), "훠더추이", "활득추", "full_name", "derived"),
    NameRule(("活得",), "훠더주", "활득구", "full_name", "derived"),
    NameRule(("活得",), "훠더수이", "활득수", "full_name", "derived"),
    NameRule(("活得",), "훠더", "활득", "full_name", "derived"),
    NameRule(("姓活", "姓‘活’"), "훠", "활", "title", "derived", require_word_end=True),
    NameRule(("孟兄弟",), "멍 형제", "맹 형제", "title", "derived"),
    NameRule(("冯老三",), "펑 셋째", "풍 셋째", "title", "derived"),
    NameRule(("冯叔",), "펑 아저씨", "풍 아저씨", "title", "derived"),
    NameRule(("吴哥",), "우 형", "오 형", "title", "derived"),
    NameRule(("老于",), "위 씨", "우 씨", "title", "derived"),
    NameRule(("老项",), "샹 씨", "항 씨", "title", "derived"),
    NameRule(("宓老板",), "미 사장", "복 사장", "title", "derived"),
    NameRule(("亓先生",), "치 선생", "기 선생", "title", "derived"),
    NameRule(("曲老师",), "취 선생", "곡 선생", "title", "derived"),
    NameRule(("楚道长",), "추 도사", "초 도사", "title", "derived"),
    NameRule(("李经理",), "리 매니저", "이 매니저", "title", "derived"),
    NameRule(("李伯",), "리 아저씨", "이 아저씨", "title", "derived"),
    NameRule(("陈太太",), "천 부인", "진 부인", "title", "derived"),
    NameRule(("龙家",), "룽 가문", "용 가문", "title", "derived"),
    NameRule(("冷家军",), "렁가군", "냉가군", "title", "derived"),
]

# 원문이 이름 대신 「그 · 너」 로 적은 줄이에요. 번역은 이름을 살려 적어서 원문만으로는 못 찾아요. 앞뒤 줄에서 가리키는 사람을 적어 둬요
IMPLIED_ZH: dict[str, str] = {
    **dict.fromkeys((
        "d_69605eb1136fee9e", "d_e7fcd9ca0fe54a2c", "d_f3135bebf1578b83", "d_17872e6402005cbf", "d_203683143a731c0a",
        "d_3995edc1c02f7dcd", "d_59479152dbd9d397", "d_d117298f40463761", "d_b7ebf8325d3013b8", "d_6ca2650ef81fcc47",
        "d_da8080dfd4b356a6", "d_a458bde71860414b", "d_3e15c93460f55c2b",
    ), "阿鱼"),
    **dict.fromkeys(("d_08794fe694e1a26a", "d_483982455c2f1881", "d_5ef1cabfd6270a8f"), "宓先生"),
    **dict.fromkeys((
        "d_499f0cb6d8d38181", "d_f03c2135b53f1fd3", "d_8dc71e042bb71071", "d_73035eeac4a977eb", "d_7d67efd7bc902b7b",
        "d_4670a9ff432e116c",
    ), "刘先生"),
    **dict.fromkeys(("d_67d9345510c9cf9b", "d_9dd0ffea83fee26b", "d_1863858b9e510372", "d_32875f7464760c5c", "d_ae69ebb967da8d14"), "茗茗"),
    "d_3639a5d3531e7bd0": "缨缨",
    "d_6cfc8207d6832650": "陈词",
    "d_559a1ac2fdf713d0": "芳芳",
    "d_f1b48e81c3317290": "吉先生",
}

# 일반 한국어 단어와 절대 겹치지 않고 동명이인 모호성도 없는 고유 병음 표기만 선별 (대명사 풀어쓰기 대응).
# 주의: 아보/판이/아위/장청/치치/위안/리 언니/이/리/류/수 씨 등 짧거나 모호한 이름은 절대 포함하지 않음.
#       저우바이(邹白 vs 周白)도 동명이인이라 제외, 샤오주는 zh_exclude=("小洙",)로 책 제목 보호.
_UNAMBIGUOUS_NO_ZH: frozenset[str] = frozenset({
    "즈처 푸자오", "즈처푸자오", "치하이러우", "류징청", "류친즈", "류칭청", "류징핑",
    "류펑쥔", "류젠룽", "멍위안옌", "웨팡밍", "우자후이", "화이윈칭", "팡수잉", "스자오잉", "주우밍",
    "주야오싱", "주모싱", "수위안", "장여우주", "장칭리", "선슈슈", "디훙샤",
    "수난펑", "모청웨이", "위안신메이", "베이펑링", "진펑위안", "리위팅", "천샹루",
    "롄차오잉", "팡핑얼", "하오청무", "무징리", "무징완", "미청저우", "장밍링",
    "톈쉐란", "가오판이", "미즈위안", "바이위안", "장양거", "팡샤오친",
    "서우첸후이", "왕천위", "메이리양", "지톈자오", "량옌메이", "천쥔링", "라오화이",
    "샤오모", "샤오주", "샤오즈", "샤오친", "샤오쉐", "샤오왕", "샤오미",
    "샤오류", "샤오리", "샤오멍", "샤오톈", "아타이", "아수이", "아펑",
    "아팡", "아롄", "아윈", "아핑", "순즈", "핑즈", "즈처", "나이허", "바이링",
    "모 의사", "모의사", "멍 의사", "멍의사", "무 의사", "무의사",
    "바이 감독", "바이감독", "바이 아버지", "메이 선생", "메이선생", "류 씨",
    "디 선배", "디 언니", "디 누나", "디 씨", "디 아가씨",
    "화이 선생", "화이 씨", "롄 씨", "류 도살꾼", "류 둘째", "류 씨 둘째",
    "팡 나리", "팡 도련님", "천 할멈", "천 할머니", "천 아저씨",
    "옌 선생", "추 선생", "멍 씨 아버지", "홍화녀(디)",
    "칭청", "징청", "중멍", "류징", "푸순", "우쑹", "장펑", "장샤오", "옌리", "위핑", "장루",
})


def _apply_no_zh_flags(rules: list[NameRule]) -> list[NameRule]:
    out: list[NameRule] = []
    for r in rules:
        if r.ko_pinyin in _UNAMBIGUOUS_NO_ZH and not r.allow_without_zh:
            out.append(
                NameRule(
                    zh_gates=r.zh_gates,
                    ko_pinyin=r.ko_pinyin,
                    ko_hanja=r.ko_hanja,
                    kind=r.kind,
                    source=r.source,
                    zh_exclude=r.zh_exclude,
                    require_word_end=r.require_word_end,
                    allow_without_zh=True,
                )
            )
        else:
            out.append(r)
    return out


# 화자창(glossary-hanja.json) 전용 명시 오버라이드 (원문 zh가 정확히 일치하는 화자 키)
SPEAKER_EXACT_OVERRIDES: dict[str, str] = {
    "束母": "속우안의 어머니",
    "孟父": "맹 씨 아버지",
    "江佑珠丈夫": "강우주의 남편",
    "红花女(狄)": "홍화녀(적)",
    "怀蕴清（右）": "회운청(오른쪽)",
    "时兆缨？": "시조영?",
    "白岭？": "백령?",
    "狄姐？": "적 선배?",
    "刘箐橙？": "유정등?",
    "怀蕴清？": "회운청?",
    "刘井？": "유정?",
    "疏南风？": "소남풍?",
    "朱五明？": "주오명?",
    "毋颂？": "무송?",
    "“高凡易”": '"고범이"',
    "“方少爷”": '"방 도련님"',
    "蒋乘": "장승",
    "蒋承": "장승",
    "蒋呈": "장정",
    "蒋诚": "장성",
}

# 조사 뒤 경계(일반 단어 앞 오보정 방지): 줄끝, 공백, \n, 제어코드, 문장부호·따옴표
_PARTICLE_END_RE = re.compile(r'^(?:$|[\s.,!?;:)\]}」』》〉】”’"\'~…—·\-/]|\\n|\\[a-zA-Z]+\[)')
_PAST_VERB_NEXT_RE = re.compile(r'^(?:다|어|었|고|지|네|을|나|으|습|겠|던|죠|군|구|니|라|려|면|자|야|요|까|$)')
_OPT_COLOR_RE = re.compile(r'^(?:\\c\[[^\]]*\]|["\'”’」』》】〉\]])*')  # 색이 끝나거나 따옴표가 닫힌 뒤의 조사도 봐요

# (받침 있음, 받침 없음, '으로/로' ㄹ예외 여부, 과거어미 여부) — 긴 조사 우선
_PARTICLES: tuple[tuple[str, str, bool, bool], ...] = (
    ("이에요", "예요", False, False),
    ("이라고", "라고", False, False),
    ("이라는", "라는", False, False),
    ("이었", "였", False, True),
    ("이랑", "랑", False, False),
    ("이야", "야", False, False),
    ("이나", "나", False, False),
    ("이고", "고", False, False),
    ("이어야", "여야", False, False),
    ("이면", "면", False, False),
    ("이다", "다", False, False),
    ("이요", "요", False, False),
    ("으로", "로", True, False),
    ("이라", "라", False, False),
    ("이든", "든", False, False),
    ("이란", "란", False, False),
    ("이던", "던", False, False),
    ("과도", "와도", False, False),
    ("은", "는", False, False),
    ("이", "가", False, False),
    ("을", "를", False, False),
    ("과", "와", False, False),
    ("아", "야", False, False),
)

# 오탐 회귀 감시 문자열 (정상 치환에서는 나타나면 안 되는 조합)
_FALSE_POS_WATCH = (
    "돌아백",
    "알아백",
    "돌아보백",
    "철범이",
    "우이 언니",
    "소령통",
)


def _select_particle(jong: int, with_b: str, without_b: str, is_euro: bool) -> str:
    if is_euro:
        return with_b if (jong != 0 and jong != 8) else without_b
    return with_b if jong != 0 else without_b


def _fix_following_particle(
    old_name: str,
    new_name: str,
    rest: str,
    *,
    is_sentence_start: bool = False,
) -> tuple[str, tuple[str, str] | None]:
    """치환 직후 문자열 `rest`의 선두 조사를 받침 변화에 맞춰 보정합니다."""
    if not old_name or not new_name or not rest:
        return rest, None
    c_old = old_name[-1]
    c_new = new_name[-1]
    if not (_is_hangul(c_old) and _is_hangul(c_new)):
        return rest, None
    j_old = _jongseong(c_old)
    j_new = _jongseong(c_new)
    if (j_old == 0) == (j_new == 0) and (j_old == 8) == (j_new == 8):
        return rest, None

    cm = _OPT_COLOR_RE.match(rest)
    prefix_ctrl = cm.group(0) if cm else ""
    tail = rest[len(prefix_ctrl) :]
    if not tail:
        return rest, None

    for with_b, without_b, is_euro, is_past in _PARTICLES:
        expected_old = _select_particle(j_old, with_b, without_b, is_euro)
        expected_new = _select_particle(j_new, with_b, without_b, is_euro)
        if expected_old == expected_new:
            continue
        if not tail.startswith(expected_old):
            continue
        if with_b == "이고" and prefix_ctrl[-1:] not in ("", "]"):
            continue  # 「"…"고 말했다」 의 「고」 는 남의 말을 옮기는 조사예요
        after = tail[len(expected_old) :]
        if is_past:
            if not _PAST_VERB_NEXT_RE.match(after):
                continue
        else:
            if not _PARTICLE_END_RE.match(after):
                continue
        # 문두 호격 "<이름>야,"는 서술격 "이야"가 아니라 호격 "아"로 보정
        if (
            with_b == "이야"
            and without_b == "야"
            and expected_old == "야"
            and is_sentence_start
            and after.startswith(",")
        ):
            continue
        return prefix_ctrl + expected_new + after, (expected_old, expected_new)
    return rest, None


def _sorted_rules(rules: list[NameRule]) -> list[NameRule]:
    # 긴 ko_pinyin 우선, 동률이면 full_name/homophone/title/affix/given 순
    order = {"homophone": 0, "full_name": 1, "title": 2, "affix": 3, "given": 4}
    return sorted(rules, key=lambda r: (-len(r.ko_pinyin), order.get(r.kind, 9), r.ko_pinyin))


def _ctrl_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in CTRL_RE.finditer(text)]


def _overlaps(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    for a, b in spans:
        if start < b and end > a:
            return True
    return False


def convert_text(
    zh: str,
    ko: str,
    rules: list[NameRule],
    *,
    allow_no_zh_fallback: bool = True,
) -> tuple[str, int, list[tuple[str, str, str, str]], list[str]]:
    """원문 zh 게이트를 통과한 규칙(및 allow_without_zh 고유 규칙)만 적용해 ko를 독음판으로 변환합니다.

    반환: (새 ko, 조사 보정 횟수, [(old_name, new_name, old_p, new_p), ...], no_zh로 발동된 ko_pinyin 목록)
    """
    if not zh or not ko:
        return ko, 0, [], []

    # 원문 zh 내부의 수동 줄바꿈(\n) 및 제어코드를 제거한 평탄 문자열로 게이트 판정 (예: 怀蕴\n清 -> 怀蕴清)
    zh_flat = CTRL_RE.sub("", zh).replace("\\n", "").replace("\r", "").replace("\n", "")

    active: list[tuple[NameRule, bool]] = []
    # 「바이\\n대감독」 처럼 호칭 가운데에서 줄이 넘어간 자리도 같은 이름이에요
    split = [replace(r, ko_pinyin=r.ko_pinyin.replace(" ", "\\n"), ko_hanja=r.ko_hanja.replace(" ", "\\n")) for r in rules if " " in r.ko_pinyin.strip()] if "\\n" in ko else []
    for r in sorted([*rules, *split], key=lambda r: -len(r.ko_pinyin)) if split else rules:
        if r.ko_pinyin == r.ko_hanja or r.ko_pinyin not in ko:
            continue
        if any(ex in zh_flat for ex in r.zh_exclude):
            continue
        if any(g in zh_flat for g in r.zh_gates):
            active.append((r, False))
        elif allow_no_zh_fallback and r.allow_without_zh:
            active.append((r, True))
    if not active:
        return ko, 0, [], []

    locked = _ctrl_spans(ko)
    # (start, end, rule, via_no_zh)
    planned: list[tuple[int, int, NameRule, bool]] = []
    for r, via_no_zh in active:
        needle = r.ko_pinyin
        nlen = len(needle)
        pos = 0
        while True:
            idx = ko.find(needle, pos)
            if idx < 0:
                break
            end = idx + nlen
            pos = idx + 1
            if _overlaps([x for x in locked if ko[x[0]:x[1]] != "\\n"] if "\\n" in needle else locked, idx, end):
                continue
            # 직전 글자가 한글이면 오탐 차단 (예: 돌아보며, 알아보며, 철판이, 우리 언니)
            if idx > 0 and _is_hangul(ko[idx - 1]):
                continue
            if r.require_word_end and end < len(ko) and _is_hangul(ko[end]):
                continue
            planned.append((idx, end, r, via_no_zh))
            locked.append((idx, end))

    if not planned:
        return ko, 0, [], []

    planned.sort(key=lambda x: x[0])
    out_parts: list[str] = []
    cursor = 0
    particle_fixes = 0
    fix_logs: list[tuple[str, str, str, str]] = []
    no_zh_used: list[str] = []
    for i, (s, e, r, via_no_zh) in enumerate(planned):
        if s > cursor:
            out_parts.append(ko[cursor:s])
        out_parts.append(r.ko_hanja)
        if via_no_zh:
            no_zh_used.append(f"{r.ko_pinyin}->{r.ko_hanja}")
        next_s = planned[i + 1][0] if i + 1 < len(planned) else len(ko)
        gap = ko[e:next_s]
        new_gap, pfix = _fix_following_particle(
            r.ko_pinyin, r.ko_hanja, gap, is_sentence_start=(s == 0)
        )
        if pfix is not None:
            particle_fixes += 1
            fix_logs.append((r.ko_pinyin, r.ko_hanja, pfix[0], pfix[1]))
        out_parts.append(new_gap)
        cursor = next_s
    if cursor < len(ko):
        out_parts.append(ko[cursor:])
    return "".join(out_parts), particle_fixes, fix_logs, no_zh_used


def build_speaker_hanja_map(
    glossary_path: Path,
    rules: list[NameRule],
) -> tuple[dict[str, str], int]:
    """전체 화자 맵(glossary.json 기준)의 독음판을 생성합니다."""
    full_map = load_speaker_glossary(glossary_path)
    out: dict[str, str] = {}
    changed = 0
    for zh, ko in sorted(full_map.items()):
        if not zh or not ko.strip() or not CTRL_RE.sub("", zh).strip():
            continue
        if zh in SPEAKER_EXACT_OVERRIDES:
            new_ko = SPEAKER_EXACT_OVERRIDES[zh]
        else:
            new_ko, _, _, _ = convert_text(zh, ko, rules, allow_no_zh_fallback=False)
        if new_ko != ko:
            changed += 1
        if zh != new_ko:
            out[zh] = new_ko
    return out, changed


def _read_xfi_codepoints(path: Path) -> set[int]:
    if not path.is_file():
        return set()
    b = path.read_bytes()
    if len(b) < 20:
        return set()
    _, _, _, _, cnt = struct.unpack_from("<5I", b, 0)
    return {struct.unpack_from("<H", b, 20 + i * 14 + 12)[0] for i in range(cnt)}


def _atomic_write_json(path: Path, obj: object, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        txt = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    import os
    import time

    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}.{time.time_ns()}"
    try:
        tmp.write_bytes(txt.encode("utf-8"))
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="《두칠》 한국 한자 독음 델타 생성기")
    parser.add_argument("--work-dir", type=Path, default=work)
    parser.add_argument("--matched-json", type=Path, default=None, help="화이트리스트 통과 matched-hanja-map.json(선택 검증용)")
    parser.add_argument("--version", type=str, default=load_release(default_work_dir())["version"])
    parser.add_argument("--verify", action="store_true", help="생성 후 오탐·제어코드·폰트 누락 자동 검증")
    parser.add_argument("--report-out", type=Path, default=None, help="상세 검증 JSON 저장 경로(선택)")
    parser.add_argument("--no-zh-samples-out", type=Path, default=None, help="allow_without_zh 발동 전수 샘플 텍스트 경로(선택)")
    args = parser.parse_args()

    tr_dir = args.work_dir / "translations"
    rules = _sorted_rules(_apply_no_zh_flags(RAW_RULES))

    # 0) 선택: matched-hanja-map.json과 인물 항목 일치 확인
    matched_checked = 0
    matched_diffs: list[dict] = []
    if args.matched_json and args.matched_json.is_file():
        mobj = json.loads(args.matched_json.read_text(encoding="utf-8"))
        rule_by_zh: dict[str, list[NameRule]] = {}
        for r in rules:
            for g in r.zh_gates:
                rule_by_zh.setdefault(g, []).append(r)
        for row in mobj.get("matched") or []:
            if row.get("category") not in ("person", "title"):
                continue
            zh = row["zh"]
            kp = row["ko_pinyin"]
            kh = row["ko_hanja_from_file"]
            if kp == kh:
                continue
            matched_checked += 1
            cands = [r.ko_hanja.replace(" ", "") for r in rule_by_zh.get(zh, [])]
            if kh.replace(" ", "") not in cands:
                matched_diffs.append({"zh": zh, "file_hanja": kh, "rule_cands": cands})

    # 1) translations/hanja-map.json 저장 (로컬 전용, 깡캐 0건)
    hanja_map_payload = {
        "schema_version": 1,
        "version": args.version,
        "generated_at_utc": _now_utc(),
        "policy": "pure_person_names_and_titles_only",
        "dueum_beopchik": {"initial": True, "medial_r_preserved": True},
        "rule_count": len(rules),
        "rules": [
            {
                "zh_gates": list(r.zh_gates),
                "zh_exclude": list(r.zh_exclude),
                "ko_pinyin": r.ko_pinyin,
                "ko_hanja": r.ko_hanja,
                "kind": r.kind,
                "source": r.source,
                "allow_without_zh": r.allow_without_zh,
            }
            for r in rules
        ],
        "speaker_exact_overrides": SPEAKER_EXACT_OVERRIDES,
    }
    _atomic_write_json(tr_dir / "hanja-map.json", hanja_map_payload, compact=False)

    # 2) input (zh) + done (ko) 로드 및 델타 생성
    inp_by_id: dict[str, dict] = {}
    for fp in sorted((tr_dir / "input").glob("batch_*.json")):
        b = json.loads(fp.read_text(encoding="utf-8"))
        for it in b["items"]:
            inp_by_id[it["id"]] = it
    dm, cm, vm, n_files = load_all_done(tr_dir / "done")
    ko_by_id = {**dm, **cm, **vm}

    delta_items: dict[str, str] = {}
    kind_counts: Counter[str] = Counter()
    total_particle_fixes = 0
    particle_samples: list[dict] = []
    line_samples: list[dict] = []
    ctrl_errors = 0
    fp_hits: list[dict] = []
    no_zh_lines: list[str] = []

    for rid in sorted(ko_by_id.keys()):
        ko = ko_by_id[rid]
        it = inp_by_id.get(rid)
        if not it:
            continue
        zh = (it.get("text") or "") + IMPLIED_ZH.get(rid, "")
        new_ko, pcnt, plogs, no_zh_used = convert_text(zh, ko, rules)
        if new_ko == ko:
            continue
        if no_zh_used:
            no_zh_lines.append(
                f"[{rid}] ({', '.join(no_zh_used)})\n"
                f"  ZH: {zh}\n"
                f"  KO: {ko}\n"
                f"  ->: {new_ko}\n"
            )
        # 제어코드(종류·순서·개수) 무변경 검증 (\n 포함)
        if CTRL_RE.findall(new_ko) != CTRL_RE.findall(ko):
            ctrl_errors += 1
        delta_items[rid] = new_ko
        kind_counts[rid[:2]] += 1
        total_particle_fixes += pcnt
        if plogs and len(particle_samples) < 30:
            particle_samples.append({"id": rid, "fixes": plogs})
        if len(line_samples) < 20:
            line_samples.append({"id": rid, "before": ko, "after": new_ko})
        for w in _FALSE_POS_WATCH:
            if w in new_ko and w not in ko:
                fp_hits.append({"id": rid, "word": w, "after": new_ko[:80]})

    # 3) translations/translations-hanja-delta.json 저장 (원문 zh 미포함)
    delta_payload = {
        "meta": {
            "schema_version": 1,
            "patch_version": args.version,
            "built_at_utc": _now_utc(),
            "source_text_included": False,
            "done_batches": n_files,
            "total_base_items": len(ko_by_id),
            "changed_items": len(delta_items),
            "counts": dict(sorted(kind_counts.items())),
            "particle_fixes": total_particle_fixes,
        },
        "items": delta_items,
    }
    _atomic_write_json(tr_dir / "translations-hanja-delta.json", delta_payload, compact=True)

    # 4) translations/glossary-hanja.json 저장
    spk_hanja, spk_changed = build_speaker_hanja_map(tr_dir / "glossary.json", rules)
    glossary_payload = {
        "schema_version": 1,
        "patch_version": args.version,
        "name_mode": "hanja",
        "changed_speakers": spk_changed,
        "speakers": spk_hanja,
    }
    _atomic_write_json(tr_dir / "glossary-hanja.json", glossary_payload, compact=False)

    summary: dict = {
        "rules": len(rules),
        "matched_checked": matched_checked,
        "matched_diffs_expected_title_only": matched_diffs,
        "base_items": len(ko_by_id),
        "changed_items": len(delta_items),
        "counts": dict(sorted(kind_counts.items())),
        "particle_fixes": total_particle_fixes,
        "speaker_total": len(spk_hanja),
        "speaker_changed": spk_changed,
        "ctrl_errors": ctrl_errors,
        "false_positive_hits": len(fp_hits),
        "no_zh_fallback_lines": len(no_zh_lines),
        "delta_bytes": (tr_dir / "translations-hanja-delta.json").stat().st_size,
        "glossary_bytes": (tr_dir / "glossary-hanja.json").stat().st_size,
    }

    if args.verify:
        cps26 = _read_xfi_codepoints(args.work_dir / "fonts/built-size24/Fusion Pixel monospaced$26.xfi")
        cps18 = _read_xfi_codepoints(args.work_dir / "fonts/built-size24/Fusion Pixel monospaced$18.xfi")
        used_h: set[str] = set()
        for txt in list(delta_items.values()) + list(spk_hanja.values()):
            for ch in CTRL_RE.sub("", txt):
                if _is_hangul(ch):
                    used_h.add(ch)
        miss26 = sorted(c for c in used_h if cps26 and ord(c) not in cps26)
        miss18 = sorted(c for c in used_h if cps18 and ord(c) not in cps18)
        summary["used_hangul_unique"] = len(used_h)
        summary["missing_in_26"] = len(miss26)
        summary["missing_in_18"] = len(miss18)
        if miss26:
            summary["missing_26_chars"] = "".join(miss26)
        if miss18:
            summary["missing_18_chars"] = "".join(miss18)
        # 멱등성 검사: 델타 결과를 다시 convert_text해도 변경 없음 확인
        idem_err = 0
        for rid, new_ko in delta_items.items():
            zh = inp_by_id[rid]["text"] + IMPLIED_ZH.get(rid, "")
            again, _, _, _ = convert_text(zh, new_ko, rules)
            if again != new_ko:
                idem_err += 1
        summary["idempotency_errors"] = idem_err
        summary["particle_samples"] = particle_samples[:15]
        summary["line_samples"] = line_samples[:10]
        summary["fp_hit_samples"] = fp_hits[:10]

    if args.no_zh_samples_out is not None:
        args.no_zh_samples_out.parent.mkdir(parents=True, exist_ok=True)
        args.no_zh_samples_out.write_text("\n".join(no_zh_lines), encoding="utf-8")

    if args.report_out is not None:
        _atomic_write_json(args.report_out, summary, compact=False)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if (
        ctrl_errors > 0
        or fp_hits
        or summary.get("missing_in_26", 0) > 0
        or summary.get("missing_in_18", 0) > 0
        or summary.get("idempotency_errors", 0) > 0
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
