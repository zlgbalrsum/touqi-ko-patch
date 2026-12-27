#!/usr/bin/env python3
"""두칠(頭七) 로컬 웹 컴패니언 정적 데이터 빌더.

원본 백업(touqi/backups/original)과 한글패치 번역(touqi/translations/)을 읽기 전용으로
파싱하여 companion/data/ 아래 5종 JSON을 생성합니다:
  - forum.json          : op=221 전 150개 스토리(포럼 80 / 개인 DM 57 / 특수채팅 10 / 편지 3)
  - graph.json          : 전 512개 스토리 트리·분기·선택지·조건·BGM 메타
  - endings_codex.json  : 엔딩 19종(EX[25..43]) + CG 도감 125종(EX[50..273])
  - glossary.json       : 화자 404명(스탠딩 매칭 포함) + 용어 148개
  - audio.json          : BGM 71곡 + BGS 12 + Voice 11 및 스토리 역인덱스
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import re
import struct
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

COMPANION_DIR = Path(__file__).resolve().parent
MODS_ROOT = COMPANION_DIR.parent


sys.path.insert(0, str(MODS_ROOT))
import ko_patch  # noqa: E402

_env_path = ko_patch.env_path


def _touqi_dir_problem(touqi_dir: Path) -> str | None:
    """한패 폴더를 쓸 수 없으면 첫 실행 안내문을, 괜찮으면 None을 반환합니다."""
    message = ko_patch.problem(touqi_dir)
    return f"[오류] {message}" if message else None


def _harden_stdio() -> None:
    """출력이 cp949 파이프·파일로 나가도 못 적는 글자 때문에 죽지 않게 합니다."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[union-attr]
        except Exception:
            pass


_discover_default_touqi_dir = ko_patch.discover_touqi_dir


# touqi/tools(또는 scripts) 읽기 전용 임포트 (sys.dont_write_bytecode=True 유지로 __pycache__ 생성 방지)
DEFAULT_TOUQI_DIR = _discover_default_touqi_dir()


_ensure_touqi_tools = ko_patch.ensure_tools_on_path


def _resolve_backup_or_steam_data(touqi_dir: Path, steam_dir: Path | None = None) -> Path:
    candidates: list[Path] = [
        ko_patch.original_dir(touqi_dir),
    ]
    if steam_dir is not None:
        candidates.extend([steam_dir / "Asset" / "data", steam_dir])
    sp = _env_path("TOUQI_STEAM_DIR")
    if sp is not None:
        candidates.extend([sp / "Asset" / "data", sp])
    for root in (
        Path("C:/Program Files (x86)/Steam"),
        Path("C:/Program Files/Steam"),
        Path("D:/SteamLibrary"),
        Path("E:/SteamLibrary"),
        Path("F:/SteamLibrary"),
    ):
        candidates.append(root / "steamapps" / "common" / "頭七" / "Asset" / "data")
    try:
        import winreg  # type: ignore

        for hive, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "SteamPath")
                    if val:
                        sp = Path(val)
                        candidates.append(sp / "steamapps" / "common" / "頭七" / "Asset" / "data")
                        vdf = sp / "steamapps" / "libraryfolders.vdf"
                        if vdf.is_file():
                            text = vdf.read_text(encoding="utf-8", errors="ignore")
                            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                                lib = Path(m.group(1).replace("\\\\", "/"))
                                candidates.append(lib / "steamapps" / "common" / "頭七" / "Asset" / "data")
            except OSError:
                continue
    except ImportError:
        pass
    for cand in candidates:
        if cand.is_dir() and (cand / "filemap.bin").is_file():
            return cand
    return ko_patch.original_dir(touqi_dir)


# ---------------------------------------------------------------------------
# 제어코드 안전 파서 (XSS 방어: 구조화 토큰 출력 -> 프론트엔드에서 textContent DOM 렌더)
# ---------------------------------------------------------------------------
# \n[숫자]만 이름 치환 코드, \n[한글/한자]는 줄바꿈 + 일반 대괄호 인용문
_TOKEN_RE = re.compile(
    r"\\c\[(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\]"
    r"|\\t\[(\d+)\]"
    r"|\\v\[(\d+)\]"
    r"|\\n\[(\d+)\]"
    r"|\\[nN]"
)


def parse_control_runs(text: str, name_mode: str = "hanja") -> tuple[str, list[list[Any]]]:
    """게임 제어코드를 안전한 구조화 런(runs)과 검색용 평문으로 변환합니다.

    런 형식:
      - 일반 텍스트: [text]
      - 색상 지정:   [text, "r,g,b"]
      - 변수 칩:     [label, color_or_null, var_kind]  (var_kind: "nick"|"full"|"short"|"var")
      - 줄바꿈:      ["\n"]
    """
    if not text:
        return "", []

    protag_full = "이우정" if name_mode == "hanja" else "리위팅"
    protag_short = "아우" if name_mode == "hanja" else "아위"

    runs: list[list[Any]] = []
    plain_parts: list[str] = []
    cur_color: str | None = None

    def push_text(seg: str, var_kind: str | None = None) -> None:
        if not seg:
            return
        plain_parts.append(seg)
        if var_kind is not None:
            runs.append([seg, cur_color, var_kind])
        elif cur_color is not None:
            if runs and len(runs[-1]) == 2 and runs[-1][1] == cur_color and runs[-1][0] != "\n":
                runs[-1][0] += seg
            else:
                runs.append([seg, cur_color])
        else:
            if runs and len(runs[-1]) == 1 and runs[-1][0] != "\n":
                runs[-1][0] += seg
            else:
                runs.append([seg])

    pos = 0
    for m in _TOKEN_RE.finditer(text):
        if m.start() > pos:
            chunk = text[pos : m.start()]
            # 실제 개행 문자가 섞여 있으면 분리
            sub_lines = chunk.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for li, sl in enumerate(sub_lines):
                if li > 0:
                    runs.append(["\n"])
                    plain_parts.append("\n")
                push_text(sl)

        tok = m.group(0)
        if m.group(1) is not None:
            # \c[r,g,b]
            r = max(0, min(255, int(m.group(1))))
            g = max(0, min(255, int(m.group(2))))
            b = max(0, min(255, int(m.group(3))))
            cur_color = f"{r},{g},{b}"
        elif m.group(4) is not None:
            tid = int(m.group(4))
            if tid == 46:
                # 채팅 버블 기본 스타일/인덴트용 빈 플레이스홀더
                pass
            elif tid == 1:
                push_text("주인공", "nick")
            elif tid == 30:
                push_text(protag_full, "full")
            elif tid == 31:
                push_text(protag_short, "short")
            elif tid == 158:
                cur_color = "220,45,45"
            elif tid == 159:
                cur_color = "45,115,225"
            else:
                push_text(f"[이름#{tid}]", "var")
        elif m.group(5) is not None:
            vid = int(m.group(5))
            push_text(f"[수치#{vid}]", "var")
        elif m.group(6) is not None:
            nid = int(m.group(6))
            push_text(f"[인물#{nid}]", "var")
        else:
            # \n or \N
            runs.append(["\n"])
            plain_parts.append("\n")
        pos = m.end()

    if pos < len(text):
        tail = text[pos:].replace("\r\n", "\n").replace("\r", "\n")
        sub_lines = tail.split("\n")
        for li, sl in enumerate(sub_lines):
            if li > 0:
                runs.append(["\n"])
                plain_parts.append("\n")
            push_text(sl)

    plain = "".join(plain_parts).strip()
    return plain, runs


# ---------------------------------------------------------------------------
# 포럼 게시글 시리즈 매칭 (story name prefix -> render_posts.py post-XX.png)
# ---------------------------------------------------------------------------
FORUM_PREFIX_TO_POST: dict[str, tuple[str, str]] = {
    # prefix: (post_file, banner_logical_path)
    "奇怪的神": ("post-01.png", "Graphics/Other/帖子/0/1/1-1.png"),
    "错位的脸": ("post-02.png", "Graphics/Other/帖子/0/1/1-2.png"),
    "姐姐死了": ("post-03.png", "Graphics/Other/帖子/0/1/1-3.png"),
    "祖先的事": ("post-04.png", "Graphics/Other/帖子/0/1/2-1.png"),
    "芳华大剧院": ("post-05.png", "Graphics/Other/帖子/2/0/1/1-2.png"),
    "芳华大剧场": ("post-19.png", "Graphics/Other/帖子/1/15/1/1-1.png"),
    "神龛妹妹": ("post-06.png", "Graphics/Other/帖子/2/0/1/1-3.png"),
    "街边马戏": ("post-07.png", "Graphics/Other/帖子/2/0/1/2-1.png"),
    "童年女孩": ("post-08.png", "Graphics/Other/帖子/2/0/1/2-2.png"),
    "一家三口": ("post-09.png", "Graphics/Other/帖子/2/0/1/2-3.png"),
    "民俗怪谈": ("post-10.png", "Graphics/Other/帖子/1/21/1/1-1.png"),
    "阴桃花": ("post-14.png", "Graphics/Other/帖子/2/1/1/1-1.png"),
    "电子宠物": ("post-15.png", "Graphics/Other/帖子/3/10/1/1-3.png"),
    "偏方": ("post-16.png", "Graphics/Other/帖子/2/10/1/2-1.png"),
    "床下的人": ("post-18.png", "Graphics/Other/帖子/2/10/1/1-1.png"),
    "妈妈": ("post-20.png", "Graphics/Other/帖子/2/10/1/1-3.png"),
    "朋友有点奇怪": ("post-21.png", "Graphics/Other/帖子/2/10/1/1-2.png"),
    "黑井绳": ("post-22.png", "Graphics/Other/帖子/2/11/1/1-1.png"),
    "乐园": ("post-23.png", "Graphics/Other/帖子/3/1/1/1-2.png"),
    "神像": ("post-25.png", "Graphics/Other/帖子/3/10/1/1-2.png"),
    "王小明": ("post-27.png", "Graphics/Other/帖子/3/2/1/1-2.png"),
    "福田百货": ("post-28.png", "Graphics/Other/帖子/2/24/1/1-1-1.png"),
    "捉迷藏": ("post-32.png", "Graphics/Other/帖子/3/10/1/1-1.png"),
    "我的日记": ("post-33.png", "Graphics/Other/帖子/3/13/1/1-1.png"),
}

# ---------------------------------------------------------------------------
# 스토리 이름 / 챕터 / CG / BGM 한국어 사전 (완벽한 한국어 표기 보장)
# ---------------------------------------------------------------------------
STORY_PHRASE_MAP_COMMON: list[tuple[str, str]] = [
    ("2024新春番外", "2024 신춘 번외편"),
    ("天灵灵地灵灵三坑妹别显灵", "천령령 지령령 삼갱매여 나타나지 마소서"),
    ("最烦装13的人", "잘난 척하는 사람이 제일 싫어"),
    ("芳华大剧院线下探索后续", "방화 대극장 오프라인 탐색 이후"),
    ("樱桃小姐事件导入", "체리 아가씨 사건 도입"),
    ("大剧院探险后续", "대극장 탐험 이후"),
    ("电视台探险邀请后续", "방송국 탐험 초대 이후"),
    ("电视台探险邀请", "방송국 탐험 초대"),
    ("蓝屏电视-邀请游玩", "블루스크린TV - 나들이 초대"),
    ("三·樱桃小姐·下", "3장 · 체리 아가씨 (하)"),
    ("二·樱桃小姐", "2장 · 체리 아가씨"),
    ("一·阿娣", "1장 · 아제"),
    ("芳华大剧院邀请", "방화 대극장 초대"),
    ("再探芳华大剧院", "방화 대극장 재탐험"),
    ("拒绝动物表演", "동물 공연 거부"),
    ("保护个人隐私", "개인정보 보호"),
    ("东城探险邀请", "동성 탐험 초대"),
    ("福田百货摇人", "복전 백화점 인원 모집"),
    ("报名探险后续", "탐험 신청 이후"),
    ("童年女孩后续", "어린 시절 소녀 이후"),
    ("青城文化传媒", "청성문화미디어"),
    ("剧院外的疯子", "극장 밖의 미치광이"),
    ("剧院暗门内-左", "극장 비밀문 안쪽 (좌)"),
    ("剧院暗门内-中", "극장 비밀문 안쪽 (중)"),
    ("剧院暗门内-右", "극장 비밀문 안쪽 (우)"),
    ("富阳路73号后", "부양로 73호 이후"),
    ("富阳路73号", "부양로 73호"),
    ("送缘夫人庙", "송연부인묘"),
    ("芳华大剧院", "방화 대극장"),
    ("芳华大剧场", "방화 대극장"),
    ("朋友有点奇怪", "친구가 좀 이상해요"),
    ("奉言村后续", "봉언촌 이후"),
    ("西封杂志社", "서봉잡지사"),
    ("论坛主页-登出", "포럼 홈 (로그아웃)"),
    ("论坛主页", "포럼 홈"),
    ("杂技班后台", "서커스단 무대 뒤"),
    ("杂技班帐篷", "서커스단 천막"),
    ("异常档检测", "이상 세이브 감지"),
    ("异常档提示", "이상 세이브 안내"),
    ("剧院杂物间", "극장 창고"),
    ("右边卧室", "오른쪽 침실"),
    ("左边卧室", "왼쪽 침실"),
    ("卧室左", " 침실 (좌)"),
    ("卧室右", " 침실 (우)"),
    ("东卧房", "동쪽 침실"),
    ("西卧房", "서쪽 침실"),
    ("待客室", "응접실"),
    ("衣帽间", "드레스룸"),
    ("教学楼", "교학동"),
    ("图书馆", "도서관"),
    ("演播厅", "스튜디오"),
    ("电视台", "방송국"),
    ("游乐园", "놀이공원"),
    ("福田百货", "복전 백화점"),
    ("东城中学", "동성중학교"),
    ("青浦大学", "청포대학교"),
    ("乘风剧院", "승풍극장"),
    ("茶餐厅", "차찬텡"),
    ("我的界面", "내 프로필 화면"),
    ("我的日记", "나의 일기"),
    ("日记选项", "일기 선택지"),
    ("返回界面", "복귀 화면"),
    ("的界面", "의 계정 화면"),
    ("鬼王归来", "귀왕 귀환"),
    ("转正考核", "정직원 평가"),
    ("工作总群", "업무 단체방"),
    ("帮忙摇人", "인원 모집 부탁"),
    ("入职介绍", "입사 안내"),
    ("入职欢迎", "입사 환영"),
    ("入群欢迎", "단톡방 환영"),
    ("初次沟通", "첫 대화"),
    ("停更后续", "연재 중단 이후"),
    ("帖子消失", "게시글 사라짐"),
    ("帖子计数", "게시글 카운트"),
    ("论坛变化", "포럼 변화"),
    ("电子宠物", "전자 펫"),
    ("一家三口", "옆집 세 식구"),
    ("奇怪的神", "이상한 신"),
    ("错位的脸", "어긋난 얼굴"),
    ("姐姐死了", "언니가 죽었어요"),
    ("祖先的事", "조상님 이야기"),
    ("神龛妹妹", "신감 속 여동생"),
    ("街边马戏", "길거리 서커스"),
    ("童年女孩", "어린 시절 소녀"),
    ("民俗怪谈", "민속 괴담"),
    ("床下的人", "침대 밑의 사람"),
    ("神像背后", "신상 뒤편"),
    ("如实回答", "사실대로 답하기"),
    ("集合地点", "집합 장소"),
    ("阅后即焚", "열람 후 파기"),
    ("其他npc", "기타 NPC"),
    ("列表", "목록 "),
    ("私聊", "개인 DM"),
    ("私信", "쪽지"),
    ("迎新会", "신입 환영회"),
    ("奉言村", "봉언촌"),
    ("山清市", "산청시"),
    ("洸磨村", "광마촌"),
    ("关明山", "관명산"),
    ("春江湖", "춘강호"),
    ("器官仙", "기관선"),
    ("鱼儿谣", "물고기 노래"),
    ("阴桃花", "음도화"),
    ("黑井绳", "검은 우물 밧줄"),
    ("捉迷藏", "숨바꼭질"),
    ("赌大小", "주사위 대소 놀이"),
    ("全调查", "전체 조사"),
    ("屠户家", "도살꾼의 집"),
    ("村长家", "촌장의 집"),
    ("剧院外", "극장 밖"),
    ("剧院门口", "극장 입구"),
    ("剧院一楼", "극장 1층"),
    ("剧院二楼", "극장 2층"),
    ("幕布房", "커튼실"),
    ("哥哥卧室", "오빠 방"),
    ("妹妹卧室", "여동생 방"),
    ("交流后续", "대화 이후"),
    ("的回忆", "의 기억"),
    ("回忆", " 회상"),
    ("宅邸", " 저택"),
    ("视角", " 시점"),
    ("客厅", " 거실"),
    ("卧室", " 침실"),
    ("院子", " 마당"),
    ("书房", " 서재"),
    ("餐厅", " 식당"),
    ("主卧", " 안방"),
    ("二楼", " 2층"),
    ("一楼", " 1층"),
    ("房间", " 방"),
    ("后续", " 이후"),
    ("邀请", " 초대"),
    ("幕安", "막안"),
    ("松禹", "송우"),
    ("封面", "타이틀 커버"),
    ("番外", "번외편"),
    ("地图", "지도"),
    ("线下", "오프라인"),
    ("直播", "생방송"),
    ("探索", "탐색"),
    ("调查", "조사"),
    ("过渡", "전환 구간"),
    ("休息", "휴식"),
    ("外出", "외출"),
    ("回程", "돌아오는 길"),
    ("路上", "길 위"),
    ("日常", "일상"),
    ("火车", "기차"),
    ("洞穴", "동굴"),
    ("夜市", "야시장"),
    ("戏台", "무대"),
    ("祖宅", "본가 옛집"),
    ("学校", "학교"),
    ("小区", "아파트 단지"),
    ("楼栋", "건물 동"),
    ("自宅", "자택"),
    ("村子", "마을"),
    ("村东", "마을 동쪽"),
    ("村西", "마을 서쪽"),
    ("村南", "마을 남쪽"),
    ("村北", "마을 북쪽"),
    ("面馆", "국숫집"),
    ("饭店", "식당"),
    ("乐园", "낙원"),
    ("神像", "신상"),
    ("偏方", "민간요법"),
    ("妈妈", "엄마"),
    ("说谎", "거짓말하기"),
    ("版主", "관리자"),
    ("主编", "편집장"),
    ("村长", "촌장"),
    ("红花女", "홍화녀"),
    ("与", ""),
]

# 인명/고유명사: (zh, hanja, pinyin)
STORY_NAME_PAIRS: list[tuple[str, str, str]] = [
    ("束兄妹", "속 씨 남매", "수 씨 남매"),
    ("束家", "속 씨 집", "수 씨 집"),
    ("朱耀星", "주요성", "주야오싱"),
    ("朱五明", "주오명", "주우밍"),
    ("刘箐橙", "유정등", "류징청"),
    ("刘衾之", "유금지", "류친즈"),
    ("刘井", "유정", "류징"),
    ("张明陵", "장명릉", "장밍링"),
    ("怀蕴清", "회운청", "화이윈칭"),
    ("岳芳茗", "악방명", "웨팡밍"),
    ("江佑珠", "강우주", "장유주"),
    ("木镜理", "목경리", "무징리"),
    ("木镜绾", "목경완", "무징완"),
    ("钟梦", "종몽", "중멍"),
    ("孟医生", "맹 의사", "멍 의사"),
    ("陈香茹", "진향여", "천샹루"),
    ("方小琴", "방소금", "팡샤오친"),
    ("连荞莺", "연교앵", "롄차오잉"),
    ("芳蘋儿", "방빈아", "팡핑얼"),
    ("宓成舟", "복성주", "미청저우"),
    ("米知远", "미지원", "미즈위안"),
    ("田学然", "전학연", "톈쉐란"),
    ("蒋呈", "장정", "장청(呈)"),
    ("蒋承", "장승", "장청(承)"),
    ("余平", "여평", "위핑"),
    ("白苑", "백원", "바이위안"),
    ("管珉", "관민", "관민"),
    ("花堇", "화근", "화진"),
    ("王小明", "왕소명", "왕샤오밍"),
    ("子车", "자거", "즈처"),
    ("九九", "구구", "구구"),
    ("阿芳", "아방", "아팡"),
    ("阿鱼", "아어", "아위"),
    ("狄", "적 선배", "디 선배"),
    ("蘑菇先生", "버섯 선생", "버섯 선생"),
    ("走仙人", "주선인", "주선인"),
    ("铃铃铃", "링링링", "링링링"),
    ("摇篮曲", "자장가", "자장가"),
    ("涅老师312", "녜선생312", "녜선생312"),
    ("白玉盘", "백옥반", "백옥반"),
    ("血疫", "혈역", "혈역"),
]


def translate_story_name(name_zh: str, mode: str) -> str:
    s = name_zh
    # 먼저 인명 치환 (긴 문자열 우선)
    for zh, hj, py in sorted(STORY_NAME_PAIRS, key=lambda x: -len(x[0])):
        s = s.replace(zh, hj if mode == "hanja" else py)
    # 일반 구문 치환 (긴 문자열 우선)
    for zh, ko in sorted(STORY_PHRASE_MAP_COMMON, key=lambda x: -len(x[0])):
        s = s.replace(zh, ko)
    s = s.replace("家", " 집")
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


# ---------------------------------------------------------------------------
# 125종 CG 도감 한국어 이름 테이블 (ex_id -> (hanja_ko, pinyin_ko))
# ---------------------------------------------------------------------------
CG_TITLES: dict[int, tuple[str, str]] = {
    50: ("수양부모님 (남성 주인공)", "수양부모님 (남성 주인공)"),
    51: ("수양부모님 (여성 주인공)", "수양부모님 (여성 주인공)"),
    52: ("수양부모님 (생방송)", "수양부모님 (생방송)"),
    53: ("낡은 집의 환상", "낡은 집의 환상"),
    54: ("목 의사", "무 의사"),
    55: ("삼선귀동", "삼선귀동"),
    56: ("목 맨 유정", "목 맨 류징"),
    57: ("도살꾼의 시신", "도살꾼의 시신"),
    58: ("칼을 휘두른 청성", "칼을 휘두른 칭청"),
    59: ("초음동자", "초음동자"),
    60: ("어깨 위의 아이", "어깨 위의 아이"),
    61: ("아이의 미라", "아이의 미라"),
    62: ("미라를 안은 맹 의사", "미라를 안은 멍 의사"),
    63: ("우물가의 아이", "우물가의 아이"),
    64: ("촌장의 범행을 목격한 청성", "촌장의 범행을 목격한 칭청"),
    65: ("우물 속 평자", "우물 속 핑즈"),
    66: ("원숭이", "원숭이"),
    67: ("원숭이 인간", "원숭이 인간"),
    68: ("둘째", "둘째"),
    69: ("인형", "인형"),
    70: ("미녀뱀", "미녀뱀"),
    71: ("귀뚜라미를 보는 아백", "귀뚜라미를 보는 아보"),
    72: ("형제의 다툼", "형제의 다툼"),
    73: ("뒤바뀐 몸", "뒤바뀐 몸"),
    74: ("벗어날 수 없는 굴레", "벗어날 수 없는 굴레"),
    75: ("백 감독의 살인", "바이 감독의 살인"),
    76: ("아방의 어머니", "아팡의 어머니"),
    77: ("어린 막승위", "어린 모청웨이"),
    78: ("일그러진 엄마의 문자", "일그러진 엄마의 문자"),
    79: ("청성의 발", "칭청의 발"),
    80: ("칠흑 같은 두 눈", "칠흑 같은 두 눈"),
    81: ("문을 여는 청성 형", "문을 여는 칭청 형"),
    82: ("동동의 발", "퉁퉁의 발"),
    83: ("어깨에 올라탄 아이 (남성 주인공)", "어깨에 올라탄 아이 (남성 주인공)"),
    84: ("어깨에 올라탄 아이 (여성 주인공)", "어깨에 올라탄 아이 (여성 주인공)"),
    85: ("박수 치는 막 의사", "박수 치는 모 의사"),
    86: ("종몽의 어머니", "중멍의 어머니"),
    87: ("기대어 선 종몽과 유정", "기대어 선 중멍과 류징"),
    88: ("물에 빠진 자매", "물에 빠진 자매"),
    89: ("잘린 손가락", "잘린 손가락"),
    90: ("깨진 도자기 인형", "깨진 도자기 인형"),
    91: ("거울 속의 나", "거울 속의 나"),
    92: ("머리맡의 일곱째", "머리맡의 일곱째"),
    93: ("장효", "장샤오"),
    94: ("목경리의 기억 속 어린 막승위", "무징리의 기억 속 어린 모청웨이"),
    95: ("유정등", "류징청"),
    96: ("동동", "퉁퉁"),
    97: ("유정등의 기억", "류징청의 기억"),
    98: ("주요성 회상의 시작", "주야오싱 회상의 시작"),
    99: ("거울을 보는 주요성", "거울을 보는 주야오싱"),
    100: ("설탕 용 (2024 신춘 번외)", "설탕 용 (2024 신춘 번외)"),
    150: ("깜짝 놀란 주요성", "깜짝 놀란 주야오싱"),
    151: ("변해 가는 주요성", "변해 가는 주야오싱"),
    152: ("소주의 죽음", "샤오주의 죽음"),
    153: ("경비원", "경비원"),
    154: ("망령", "망령"),
    155: ("붉은 아이", "붉은 아이"),
    156: ("살덩이", "살덩이"),
    157: ("잘린 머리", "잘린 머리"),
    158: ("아귀의 먹이", "아귀의 먹이"),
    159: ("하얀 얼굴의 인형", "하얀 얼굴의 인형"),
    160: ("대사형", "대사형"),
    161: ("신감 속의 남자", "신감 속의 남자"),
    162: ("창백한 귀신의 얼굴", "창백한 귀신의 얼굴"),
    163: ("돈을 토하는 귀신", "돈을 토하는 귀신"),
    164: ("주오명의 죽음", "주우밍의 죽음"),
    165: ("연교앵의 인터뷰", "롄차오잉의 인터뷰"),
    166: ("개업 기념", "개업 기념"),
    167: ("책장 너머의 그림자", "책장 너머의 그림자"),
    168: ("물귀신 어린 맹원언", "물귀신 어린 멍위안옌"),
    169: ("막 의사와 매 선생", "모 의사와 메이 선생"),
    170: ("신혼", "신혼"),
    171: ("벽화", "벽화"),
    172: ("흐릿한 그림자 (남성 주인공)", "흐릿한 그림자 (남성 주인공)"),
    173: ("흐릿한 그림자 (여성 주인공)", "흐릿한 그림자 (여성 주인공)"),
    174: ("백령의 사진", "바이링의 사진"),
    225: ("영화 관람", "영화 관람"),
    226: ("아이를 안은 진향여", "아이를 안은 천샹루"),
    227: ("병의 원인", "병의 원인"),
    228: ("장승", "장청"),
    229: ("물고기 밥 주기", "물고기 밥 주기"),
    230: ("주요성", "주야오싱"),
    231: ("첫 번째 영화", "첫 번째 영화"),
    232: ("두 번째 영화", "두 번째 영화"),
    233: ("세 번째 영화", "세 번째 영화"),
    234: ("비디오방", "비디오방"),
    235: ("아봉", "아펑"),
    236: ("막 의사와 주요성의 대화", "모 의사와 주야오싱의 대화"),
    237: ("호성목과 아봉", "하오청무와 아펑"),
    238: ("네 번째 영화", "네 번째 영화"),
    239: ("대립", "대립"),
    240: ("풍선", "풍선"),
    241: ("주막성", "주모싱"),
    242: ("막이 내리다", "막이 내리다"),
    243: ("마지막 사진", "마지막 사진"),
    244: ("귀왕", "귀왕"),
    245: ("여동생의 귀신 그림자", "여동생의 귀신 그림자"),
    246: ("오빠의 귀신 그림자", "오빠의 귀신 그림자"),
    247: ("전자 펫 (여동생)", "전자 펫 (여동생)"),
    248: ("전자 펫 (오빠)", "전자 펫 (오빠)"),
    249: ("초대", "초대"),
    250: ("주요성의 사진", "주야오싱의 사진"),
    251: ("계단 선생", "계단 선생"),
    252: ("양안매", "량옌메이"),
    253: ("상삼 낭랑", "상삼 낭랑"),
    254: ("쪽지를 토하다", "쪽지를 토하다"),
    255: ("사당의 환상", "사당의 환상"),
    256: ("거울 속 동동", "거울 속 퉁퉁"),
    257: ("천장 위의 엄마", "천장 위의 엄마"),
    258: ("속우안의 어머니", "수위안의 어머니"),
    259: ("복성주의 목을 조르는 방숙영", "미청저우의 목을 조르는 팡수잉"),
    260: ("복성주", "미청저우"),
    261: ("시조영의 인터뷰", "스자오잉의 인터뷰"),
    262: ("백원", "바이위안"),
    263: ("방빈아", "팡핑얼"),
    264: ("귀신의 얼굴", "귀신의 얼굴"),
    265: ("인형상 (오빠)", "인형상 (오빠)"),
    266: ("인형상 (여동생)", "인형상 (여동생)"),
    267: ("오빠 속우안", "오빠 수위안"),
    268: ("여동생 속우안", "여동생 수위안"),
    269: ("동령신", "동령신"),
    270: ("가시 피에로", "가시 피에로"),
    271: ("회상", "회상"),
    272: ("장로", "장루"),
    273: ("적홍하", "디훙샤"),
}

# ---------------------------------------------------------------------------
# 오디오(BGM 71 / BGS 12 / Voice 11) 한국어 제목 사전
# ---------------------------------------------------------------------------
AUDIO_TITLES_KO: dict[str, str] = {
    # BGM 71
    "一个人的华尔兹": "혼자 추는 왈츠",
    "亲密的背叛": "친밀한 배신",
    "人群里的一张脸剪辑": "인파 속의 얼굴 (편집판)",
    "低吟浅唱": "낮은 읊조림",
    "内心戏": "속마음",
    "冰冷的面具": "차가운 가면",
    "剥离真相": "벗겨지는 진실",
    "动机是什么": "동기는 무엇인가",
    "去往回忆的方向": "기억이 향하는 곳으로",
    "双子座的两面派": "쌍둥이자리의 두 얼굴",
    "口供": "진술",
    "古都怪谈": "고도 괴담",
    "命案": "살인 사건",
    "回忆": "회상",
    "失去的艾维拉": "잃어버린 에비라",
    "季节（自裁剪）": "계절 (편집판)",
    "孤独": "고독",
    "安静的房间": "고요한 방",
    "实施阴谋": "음모의 실행",
    "富家小公主": "부잣집 작은 공주",
    "小星星高八度": "작은 별 (높은 옥타브)",
    "小相册": "작은 사진첩",
    "小酌一杯": "가벼운 한 잔",
    "巧克力曲奇": "초콜릿 쿠키",
    "巴拉莱卡蓝调": "발랄라이카 블루스",
    "平静的表象": "평온한 겉모습",
    "幽灵的八音盒": "유령의 오르골",
    "废旧仓库": "버려진 창고",
    "忧伤的谜底": "슬픈 수수께끼의 답",
    "悲伤故事": "슬픈 이야기",
    "我的故事": "나의 이야기",
    "文艺的定格": "서정적인 정지 화면",
    "斯德哥尔摩的晚上": "스톡홀름의 밤",
    "无言": "침묵",
    "无限回廊": "무한 회랑",
    "朦胧": "몽롱함",
    "极度恐怖": "극도의 공포",
    "模糊的背影": "흐릿한 뒷모습",
    "海岛风情": "바닷가 섬의 정취",
    "深入心灵的诡异": "마음 깊이 스미는 기괴함",
    "深情": "깊은 애정",
    "潜藏的不安": "숨어 있는 불안",
    "灵异气氛": "심령의 기운",
    "爱的价值": "사랑의 가치",
    "犯罪计划": "범죄 계획",
    "珍贵的回忆": "소중한 추억",
    "直到死亡将我们分开": "죽음이 우리를 갈라놓을 때까지",
    "神秘商店": "신비한 상점",
    "神隐之神": "신은의 신",
    "秋天的宝物": "가을의 보물",
    "罪人的十字架": "죄인의 십자가",
    "背后的阴谋": "등 뒤의 음모",
    "舒草": "고요한 풀빛",
    "苍蓝月光": "푸른 달빛",
    "记忆片段": "기억의 조각",
    "许个愿吧": "소원을 빌어 봐요",
    "诡地": "기이한 땅",
    "调皮鬼": "장난꾸러기",
    "谜团": "수수께끼",
    "这是人性": "이것이 인간성",
    "迷雾": "안개 속",
    "逐渐清晰": "점점 선명해지는 윤곽",
    "邂逅": "우연한 만남",
    "都市物语-悲伤（八音盒版）": "도시 이야기 - 슬픔 (오르골판)",
    "醒不来的迷梦": "깨지 않는 꿈",
    "隧道深入": "깊어지는 터널",
    "风险行动": "위험한 행동",
    "飘远的思绪": "멀어지는 상념",
    "骗局": "속임수",
    "黑影人": "검은 그림자 인간",
    "黑暗": "어둠",
    # BGS 12
    "尖叫": "비명 소리",
    "心脏检测1": "심박 모니터 1",
    "心跳 (2)": "심장 박동 (2)",
    "漏水。滴水": "물방울 떨어지는 소리",
    "火车行驶3": "달리는 기차 소리 3",
    "烧的很旺的炉火": "활활 타오르는 난로 불",
    "笔 在木头案上写字": "나무 책상 위 필기 소리",
    "脚步 - 沙地走路 可循环": "모래 위 걷는 발걸음 (반복)",
    "脚步 - 沙地跑步 可循环": "모래 위 뛰는 발걸음 (반복)",
    "脚步 - 石地跑步 可循环": "돌바닥 뛰는 발걸음 (반복)",
    "脚步声 板材地面": "나무 바닥 발걸음 소리",
    "警笛声": "사이렌 소리",
    # Voice 11
    "报幕1": "무대 안내 방송 1",
    "报幕2": "무대 안내 방송 2",
    "报幕3": "무대 안내 방송 3",
    "时兆缨1": "시조영(스자오잉) 음성 1",
    "时兆缨2": "시조영(스자오잉) 음성 2",
    "樱桃小姐1": "체리 아가씨 음성 1",
    "樱桃小姐2": "체리 아가씨 음성 2",
    "樱桃小姐3": "체리 아가씨 음성 3",
    "樱桃小姐4": "체리 아가씨 음성 4",
    "蘑菇先生1": "버섯 선생 음성 1",
    "蘑菇先生2": "버섯 선생 음성 2",
}

# ---------------------------------------------------------------------------
# 화자 -> 대표 스탠딩 매칭 별칭 (Graphics/Other/立绘/ 스템 접두사)
# ---------------------------------------------------------------------------
SPEAKER_SPRITE_ALIASES: dict[str, list[str]] = {
    "你": ["女主", "男主"],
    "\\t[1]": ["女主", "男主"],
    "子车": ["子车正常", "子车"],
    "子车甫昭": ["子车正常", "子车"],
    "莫医生": ["莫医生正常", "莫医生"],
    "朱耀星": ["小朱正常", "小朱"],
    "朱老板": ["小朱正常", "小朱"],
    "时兆缨": ["嘤嘤正常", "嘤嘤"],
    "时兆缨？": ["嘤嘤正常", "嘤嘤"],
    "怀蕴清": ["老怀正常", "老怀"],
    "怀蕴清？": ["老怀正常", "老怀"],
    "怀蕴清（右）": ["老怀正常", "老怀"],
    "狄姐": ["狄姐正常", "狄姐"],
    "狄姐？": ["狄姐正常", "狄姐"],
    "狄红霞": ["狄姐正常", "狄姐"],
    "红花女(狄)": ["狄姐正常", "狄姐"],
    "束宇桉": ["桉正常1", "桉正常原", "幼桉正常", "连生桉正常"],
    "束雨安": ["安正常1", "安正常原", "校服安正常", "少年安正常"],
    "佴和": ["佴和正常", "佴和"],
    "刘箐橙": ["青城2正常", "青城3正常", "青城正常", "小青城正常"],
    "刘箐橙？": ["青城2正常", "青城正常"],
    "刘青城": ["青城2正常", "青城正常", "小青城正常"],
    "青城": ["青城2正常", "青城正常"],
    "白岭": ["白岭正常", "白导正常", "白岭"],
    "白岭？": ["白岭正常", "白导正常"],
    "九生有幸": ["九九正常", "九九"],
    "九九": ["九九正常", "九九"],
    "九九？": ["九九正常", "九九"],
    "贝俸陵": ["贝贝正常", "贝贝"],
    "蒋乘": ["蒋乘正常", "蒋乘1正常", "蒋乘"],
    "疏南风": ["主编正常", "主编"],
    "疏南风？": ["主编正常", "主编"],
    "主编": ["主编正常", "主编"],
    "西封主编-風": ["主编正常", "主编"],
    "符顺": ["顺子正常", "顺子"],
    "顺子": ["顺子正常", "顺子"],
    "莫承威": ["小莫正常", "小莫"],
    "小莫": ["小莫正常", "小莫"],
    "方宿影": ["方宿影2正常", "方宿影正常", "方宿影"],
    "影儿": ["方宿影2正常", "方宿影"],
    "老四": ["老四正常", "老四冬装正常", "老四"],
    "魍魉": ["魍魉正常", "魍魉"],
    "孟元彦": ["孟医生正常", "小孟正常", "孟医生"],
    "孟医生": ["孟医生正常", "孟医生"],
    "跳棋先生": ["跳棋正常", "跳棋"],
    "阿帛": ["阿帛正常", "阿帛"],
    "刘靖平": ["小刘井正常", "刘井娘正常", "刘井"],
    "刘井": ["小刘井正常", "刘井娘正常", "刘井"],
    "刘井？": ["小刘井正常", "刘井"],
    "花堇": ["小花正常戴墨镜", "小花"],
    "沈袖袖": ["袖袖正常", "袖袖"],
    "寿千秽": ["秽秽正常", "秽秽"],
    "钟梦": ["钟梦正常", "钟梦"],
    "木镜理": ["木镜理正常", "小木镜理", "木镜理"],
    "陈香茹": ["陈香茹正常", "小陈香茹正常", "陈香茹"],
    "昊成木": ["昊成木正常", "昊成木工作正常", "昊成木"],
    "连荞莺": ["莺莺正常", "莺莺"],
    "芳蘋儿": ["芳蘋儿正常", "芳蘋儿"],
    "巫家慧": ["巫姐正常", "巫姐"],
    "金逢缘": ["金姐正常", "金姐"],
    "白苑": ["白苑正常", "白苑"],
    "宓成舟": ["宓成舟正常", "宓成舟"],
    "余平": ["余平女正常", "余平男正常", "余平"],
    "严礼": ["严礼正常", "严礼"],
    "亓海楼": ["亓海楼正常", "亓海楼"],
    "张晓": ["张晓正常", "张晓"],
    "毋颂": ["毋颂正常", "毋颂"],
    "毋颂？": ["毋颂正常", "毋颂"],
    "版主-砂砂": ["砂砂正常", "砂砂"],
    "砂砂": ["砂砂正常", "砂砂"],
    "蘑菇先生": ["蘑菇先生"],
    "剪刀小姐": ["剪刀正常", "剪刀"],
    "樱桃小姐": ["樱桃小姐正常", "樱桃小姐"],
    "尖刺小丑": ["尖刺小丑"],
    "国王": ["国王正常", "国王"],
    "七七": ["七七正常", "七七"],
    "阿鱼": ["阿鱼正常", "阿鱼"],
    "小芝": ["小芝正常", "小芝"],
    "王.晨育": ["小王开心", "小王委屈", "小王"],
    "小王": ["小王开心", "小王委屈", "小王"],
    "小薛": ["小薛正常", "小薛"],
    "小花袄": ["小花袄"],
    "梅先生": ["梅先生正常带灰", "梅先生小正常", "梅梅正常"],
    "梅黎阳": ["梅梅正常", "梅先生正常带灰"],
    "老二": ["老二"],
    "老三": ["老三正常", "老三"],
    "耍猴人": ["猴哥正常", "猴哥"],
    "耍猴人（猴）": ["猴哥正常", "猴哥"],
    "预言的戴米": ["戴米正常", "戴米"],
    "赶尸人甲": ["赶尸人"],
    "赶尸人乙": ["赶尸人"],
    "赶尸人丁": ["赶尸人"],
    "糖儿": ["糖豆正常", "糖豆"],
    "糖糖": ["糖豆正常", "糖豆"],
    "白月光": ["白月光正常", "白月光"],
}


def parse_custom_ui_events(slot_bytes: bytes) -> list[tuple[int, int, int, list[str]]]:
    """CustomUI 슬롯 바이트열에서 이벤트 레코드를 순차 파싱합니다."""
    events: list[tuple[int, int, int, list[str]]] = []
    pos = 0
    n = len(slot_bytes)
    while pos + 16 <= n:
        elen, op, indent, argc = struct.unpack_from("<IiiI", slot_bytes, pos)
        if (
            12 <= elen <= 8192
            and pos + 4 + elen <= n
            and 0 <= op <= 5000
            and 0 <= indent <= 64
            and 0 <= argc <= 64
        ):
            p = pos + 16
            end = pos + 4 + elen
            args: list[str] = []
            ok = True
            for _ in range(argc):
                if p + 4 > end:
                    ok = False
                    break
                slen = struct.unpack_from("<I", slot_bytes, p)[0]
                p += 4
                if p + slen > end:
                    ok = False
                    break
                try:
                    args.append(slot_bytes[p : p + slen].decode("utf-8"))
                except UnicodeDecodeError:
                    ok = False
                    break
                p += slen
            if ok and p == end:
                events.append((pos, op, indent, args))
                pos = end
                continue
        pos += 1
    return events


def parse_story_bin(raw: bytes) -> dict[int, tuple[int, int]]:
    """Data/Story.bin -> {story_id: (parent_id, tree_order)}."""
    total_len, count = struct.unpack_from("<II", raw, 0)
    if 4 + total_len != len(raw):
        raise ValueError(f"Story.bin 길이 불일치: 4+{total_len} != {len(raw)}")
    out: dict[int, tuple[int, int]] = {}
    for i in range(count):
        sid, pid, order = struct.unpack_from("<III", raw, 8 + i * 12)
        out[sid] = (pid, order)
    return out


def assign_chapters(doc) -> dict[int, tuple[str, str]]:
    """doc.stories 순서(에디터 트리 순서)의 챕터 마커를 기준으로 전 512개 스토리의 소속 챕터를 결정합니다."""
    cur_cid = "sys"
    cur_title = "프롤로그 · 시스템 · 포럼"
    result: dict[int, tuple[str, str]] = {}

    for st in doc.stories:
        sid = st.story_id
        nm = st.name
        if sid == 214:
            cur_cid, cur_title = "extra", "번외편"
        elif sid == 2:
            cur_cid, cur_title = "sys", "프롤로그 · 시스템 · 포럼"
        elif sid == 22 and nm == "一·阿娣":
            cur_cid, cur_title = "ch1_intro", "1장 · 아제 — 도입"
        elif sid == 53 and nm == "芳华大剧院":
            cur_cid, cur_title = "ch1_theater", "1장 · 아제 — 방화 대극장"
        elif sid == 95 and nm == "奉言村":
            cur_cid, cur_title = "ch1_fengyan", "1장 · 아제 — 봉언촌"
        elif sid == 194 and nm == "山清市":
            cur_cid, cur_title = "ch1_shanqing", "1장 · 아제 — 산청시"
        elif sid == 252 and nm == "二·樱桃小姐":
            cur_cid, cur_title = "ch2_cherry", "2장 · 체리 아가씨"
        elif sid == 409 and nm == "三·樱桃小姐·下":
            cur_cid, cur_title = "ch3_cherry2", "3장 · 체리 아가씨 (하)"
        elif sid == 444 and nm == "如实回答":
            cur_cid, cur_title = "ch3_truth", "3장 · 체리 아가씨 (하) — 사실대로 답하기"
        elif sid == 445 and nm == "说谎":
            cur_cid, cur_title = "ch3_lie", "3장 · 체리 아가씨 (하) — 거짓말 분기"
        elif sid == 512 and nm == "芳华大剧院":
            cur_cid, cur_title = "ch3_finale", "3장 · 체리 아가씨 (하) — 최종장"
        result[sid] = (cur_cid, cur_title)

    return result


def simplify_condition_comment(raw: str, mode: str) -> str:
    """op=200 / op=217 중국어 조건 주석을 읽기 쉬운 한국어 힌트로 정리합니다."""
    if not raw:
        return ""
    s = raw.strip()
    # 불필요한 에디터 접두사 제거
    s = re.sub(r"^高级条件分歧\s*[:：]\s*", "", s)
    s = s.replace("二周目数值：", "회차 플래그 ")
    s = s.replace("二周目数值:", "회차 플래그 ")
    s = s.replace("数值：", "플래그 ")
    s = s.replace("数值:", "플래그 ")
    s = s.replace("并且", "그리고")
    s = s.replace("或者", "또는")
    # 대괄호 내부 번호·이름 일부 한국어화
    for zh, hj, py in sorted(STORY_NAME_PAIRS, key=lambda x: -len(x[0])):
        s = s.replace(zh, hj if mode == "hanja" else py)
    for zh, ko in (
        ("性别（1男2女）", "성별(1남/2여)"),
        ("发觉老怀异常", "회운청의 이상함 눈치챔" if mode == "hanja" else "화이윈칭의 이상함 눈치챔"),
        ("打开了书房的神龛（慎选选项）", "서재의 신감을 열었음(주의 선택)"),
        ("拼图小游戏", "퍼즐 미니게임"),
        ("转正考核选择准备好了", "정직원 평가에서 준비 완료 선택"),
        ("转正考核", "정직원 평가"),
        ("喜欢童童", "동동을 좋아함" if mode == "hanja" else "퉁퉁을 좋아함"),
        ("走的是实话线", "사실대로 답하기 루트 진행"),
        ("相信小莫（死亡标记", "막승위를 믿음(사망 플래그)" if mode == "hanja" else "모청웨이를 믿음(사망 플래그)"),
        ("相信小莫", "막승위를 믿음" if mode == "hanja" else "모청웨이를 믿음"),
        ("错误选择", "잘못된 선택"),
        ("被击中", "피격 횟수"),
        ("撬棍", "빠루"),
        ("洗劫进度", "수색 진행도"),
        ("分页（1主页2精品3直播4我的）", "탭 구분"),
        ("主编", "편집장"),
        ("老怀", "회운청" if mode == "hanja" else "화이윈칭"),
        ("小莫", "막승위" if mode == "hanja" else "모청웨이"),
        ("童童", "동동" if mode == "hanja" else "퉁퉁"),
        ("书房", "서재"),
        ("神龛", "신감"),
        ("好感", "호감도"),
        ("询问", "질문 "),
        ("获得", "획득 "),
        ("查看", "열람 "),
        ("完成", "완료 "),
        ("死亡", "사망 "),
        ("线索", "단서 "),
        ("账号", "계정 "),
        ("触发", "발동 "),
        ("点击次数", "클릭 횟수"),
        ("探索进度", "탐색 진행도"),
        ("剩余行动次数", "남은 행동 횟수"),
        ("如实告知", "사실대로 알림"),
        ("说谎", "거짓말"),
        ("结局", "엔딩"),
        ("开启", "해금"),
        ("已阅过", "열람 완료 "),
        ("重开", "재시작"),
    ):
        s = s.replace(zh, ko)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def is_meaningful_condition(cond_raw: str) -> bool:
    """UI 좌표 클릭·페이지 번호·아바타 분기 같은 잡음 조건을 걸러냅니다."""
    if not cond_raw:
        return False
    noise = (
        "鼠标按下",
        "主页当前页",
        "主页最大页",
        "当前页",
        "最大页",
        "头像",
        "性别（1男2女）",
        "立绘版本",
        "当前单元",
        "主页状态",
        "私聊页",
        "私聊列表",
        "用户UID",
        "分页（",
        "位于安全存档点",
        "骰子",
    )
    return not any(w in cond_raw for w in noise)


def _write_json(path: Path, obj: Any) -> int:
    """JSON을 임시 파일에 쓴 뒤 원자적으로 교체합니다(빌드가 끊겨도 반쯤 쓰인 파일이 남지 않게)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    try:
        with tmp.open("wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return len(raw)


def companion_speakers(touqi_dir: Path, notes: dict) -> dict:
    """배포판의 치환표에 빠지는 같은 이름과 주인공도 인물 목록에는 남겨요."""
    speakers = {zh: {} for zh in notes["speakers"]}
    speakers.update(ko_patch.load_glossary(touqi_dir)["speakers"])
    speakers.setdefault(r"\t[1]", {})
    return speakers


def build_all(touqi_dir: Path, out_dir: Path, steam_dir: Path | None = None) -> dict[str, Any]:
    _ensure_touqi_tools(touqi_dir)
    from check_batches import load_done_items
    from make_batches import CJK_RE, PATH_RE, SYSTEM_SENTINELS, choice_id, dialogue_id
    from orgdat import OrgDat
    from pack import GAME_BIN_PATH, extract_logical_file, load_index_and_map

    try:
        from render_posts import POST_TRANSLATIONS
    except ImportError:
        POST_TRANSLATIONS = {}

    backup_orig = _resolve_backup_or_steam_data(touqi_dir, steam_dir=steam_dir)
    translations_dir = ko_patch.translations_dir(touqi_dir)
    done_dir = translations_dir / "done"

    # 1) 원본 팩 데이터 로드 (읽기 전용)
    fm_entries, _, map_entries = load_index_and_map(backup_orig)
    map_by_path = {m.path: m for m in map_entries}
    map_paths_set = set(map_by_path.keys())
    map_paths_lower = {m.path.lower(): m.path for m in map_entries}

    game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, backup_orig)
    doc = OrgDat.from_bytes(game_raw, verify_crc=True)

    story_bin_raw, _, _ = extract_logical_file("Data/Story.bin", backup_orig)
    story_tree = parse_story_bin(story_bin_raw)

    # Project.bin 존재/헤더 무결성 확인 (읽기 전용)
    proj_raw, _, _ = extract_logical_file("Data/Project.bin", backup_orig)
    project_magic_ok = b"ORGPRO" in proj_raw[:32]

    # 2) 번역 데이터 로드 (병음판 + 한자 독음 델타 + 용어집 양 모드)
    dlg_pinyin: dict[str, str] = {}
    ch_pinyin: dict[str, str] = {}
    dyn_pinyin: dict[str, str] = {}
    if done_dir.is_dir():
        for fp in sorted(done_dir.glob("batch_*.json")):
            if fp.name.endswith(".error.json") or ".tmp" in fp.name:
                continue
            items, errs = load_done_items(fp)
            if errs:
                raise ValueError(f"{fp.name} 파싱 오류: {errs}")
            for rid, val in items.items():
                if not isinstance(val, str) or not val.strip():
                    continue
                if rid.startswith("d_"):
                    dlg_pinyin[rid] = val
                elif rid.startswith("c_"):
                    ch_pinyin[rid] = val
                elif rid.startswith("v_"):
                    dyn_pinyin[rid] = val
    elif (translations_dir / "translations.json").is_file():
        tr_items = json.loads((translations_dir / "translations.json").read_text(encoding="utf-8")).get("items") or {}
        for rid, val in tr_items.items():
            if not isinstance(val, str) or not val.strip():
                continue
            if rid.startswith("d_"):
                dlg_pinyin[rid] = val
            elif rid.startswith("c_"):
                ch_pinyin[rid] = val
            elif rid.startswith("v_"):
                dyn_pinyin[rid] = val
    else:
        raise FileNotFoundError(f"한패 번역 데이터를 찾을 수 없습니다: {translations_dir}")

    hanja_delta = json.loads((translations_dir / "translations-hanja-delta.json").read_text(encoding="utf-8"))["items"]
    dlg_hanja = dict(dlg_pinyin)
    ch_hanja = dict(ch_pinyin)
    dyn_hanja = dict(dyn_pinyin)
    for rid, val in hanja_delta.items():
        if rid.startswith("d_"):
            dlg_hanja[rid] = val
        elif rid.startswith("c_"):
            ch_hanja[rid] = val
        elif rid.startswith("v_"):
            dyn_hanja[rid] = val

    notes = ko_patch.load_companion_notes(touqi_dir)
    speakers = companion_speakers(touqi_dir, notes)
    glossary_hanja_raw = json.loads((translations_dir / "glossary-hanja.json").read_text(encoding="utf-8"))
    hanja_spk_override: dict[str, str] = glossary_hanja_raw.get("speakers", {})

    spk_hanja_map: dict[str, str] = {}
    spk_pinyin_map: dict[str, str] = {}
    for zh, meta in speakers.items():
        ko_pin = (meta.get("ko") or zh).strip()
        if zh in hanja_spk_override and hanja_spk_override[zh].strip():
            ko_han = hanja_spk_override[zh].strip()
        elif meta.get("ko_hanja") and str(meta["ko_hanja"]).strip():
            ko_han = str(meta["ko_hanja"]).strip()
        else:
            ko_han = ko_pin
        spk_pinyin_map[zh] = ko_pin
        spk_hanja_map[zh] = ko_han

    def map_sender(zh: str, mode: str) -> str:
        if not zh:
            return ""
        if zh == "\\t[1]":
            return "주인공"
        m = spk_hanja_map if mode == "hanja" else spk_pinyin_map
        if zh in m:
            return m[zh]
        return translate_story_name(zh, mode)

    def resolve_asset_path(rel_path: str, prefix: str = "") -> str:
        if not rel_path:
            return ""
        norm = rel_path.replace("\\", "/").lstrip("/")
        cands = [norm]
        if prefix and not norm.startswith(prefix):
            cands.insert(0, f"{prefix}{norm}")
        for c in cands:
            if c in map_paths_set:
                return c
            low = c.lower()
            if low in map_paths_lower:
                return map_paths_lower[low]
        return ""

    chapters = assign_chapters(doc)
    story_by_id = {st.story_id: st for st in doc.stories}

    # -----------------------------------------------------------------------
    # A. 엔딩 19종(EX[25..43]) & CG 도감 125종(EX[50..273]) 추출
    # -----------------------------------------------------------------------
    cu_raw = doc.system.get_custom_ui_slice()
    cu_slots: list[bytes] = []
    pos = 0
    while pos < len(cu_raw):
        clen = struct.unpack_from("<I", cu_raw, pos)[0]
        cu_slots.append(cu_raw[pos + 4 : pos + 4 + clen])
        pos += 4 + clen

    # Slot 6: 엔딩 카드 매핑
    ev6 = parse_custom_ui_events(cu_slots[6])
    slot6_cards: dict[int, tuple[int, str, str]] = {}
    cur_pg = 1
    for idx, (_, op, _, args) in enumerate(ev6):
        if op == 200 and args and args[0] == "5" and len(args) > 3 and args[3].isdigit():
            cur_pg = int(args[3])
        elif op == 200 and args and args[0].startswith("EX|"):
            ek = int(args[0].split("|")[1])
            card_rel = ""
            for j in range(idx + 1, min(len(ev6), idx + 4)):
                if ev6[j][1] == 215 and len(ev6[j][3]) > 1 and "结局" in ev6[j][3][1]:
                    card_rel = ev6[j][3][1].replace("\\v[6]", str(cur_pg)).replace("\\", "/")
                    break
            m = re.search(r"\[0*\d+[:：]([^\]]*)\]", args[5] if len(args) > 5 else "")
            slot6_cards[ek] = (cur_pg, m.group(1) if m else "", f"Graphics/Other/{card_rel}" if card_rel else "")

    # Slot 8: CG 도감 썸네일/원본 매핑
    ev8 = parse_custom_ui_events(cu_slots[8])
    cg_thumb_map: dict[int, tuple[int, int, str]] = {}
    cg_full_stem: dict[int, str] = {}
    cur_pg = 1
    for idx, (_, op, ind, args) in enumerate(ev8):
        if op == 200 and args and args[0] == "5" and len(args) > 3 and args[3].isdigit():
            cur_pg = int(args[3])
        elif op == 200 and args and args[0].startswith("EX|"):
            ek = int(args[0].split("|")[1])
            for j in range(idx + 1, min(len(ev8), idx + 5)):
                jop, jind, jargs = ev8[j][1], ev8[j][2], ev8[j][3]
                if jind <= ind and jop in (200, 201, 211, 217):
                    break
                if jop == 215 and len(jargs) > 1:
                    if jargs[0] in ("11", "12", "13", "14", "15", "16") and "图鉴/" in jargs[1]:
                        tpath = "Graphics/Other/" + jargs[1].replace("\\v[6]", str(cur_pg)).replace("\\", "/")
                        cg_thumb_map[ek] = (cur_pg, int(jargs[0]) - 10, tpath)
                    elif jargs[0] == "64":
                        cg_full_stem[ek] = jargs[1]
        elif op == 217 and len(args) > 4:
            eks = [int(m.group(1)) for a in args[4:] for m in [re.match(r"EX\|(\d+)&", a)] if m]
            if eks:
                for j in range(idx + 1, min(len(ev8), idx + 5)):
                    jop, jind, jargs = ev8[j][1], ev8[j][2], ev8[j][3]
                    if jind <= ind and jop in (200, 201, 211, 217):
                        break
                    if jop == 215 and len(jargs) > 1:
                        if jargs[0] in ("11", "12", "13", "14", "15", "16") and "图鉴/" in jargs[1]:
                            tpath = "Graphics/Other/" + jargs[1].replace("\\v[6]", str(cur_pg)).replace("\\", "/")
                            for ek in eks:
                                cg_thumb_map[ek] = (cur_pg, int(jargs[0]) - 10, tpath)
                        elif jargs[0] == "64":
                            for ek in eks:
                                cg_full_stem.setdefault(ek, jargs[1])

    # 스토리 전체에서 op=213 (EX 플래그 설정) 수집
    op213_by_ex: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode == 213 and ev.args and ev.args[0].isdigit():
                ek = int(ev.args[0])
                lbl = ev.args[4] if len(ev.args) > 4 else ""
                op213_by_ex[ek].append((st.story_id, ei, lbl))

    def backtrack_ending_hint(sid: int, ei: int, mode: str) -> str:
        """엔딩 트리거(op=213) 직전 분기·선택지·경고 대사를 역추적해 도달 힌트를 생성합니다."""
        st = story_by_id[sid]
        evs = st.events
        tr_dlg = dlg_hanja if mode == "hanja" else dlg_pinyin
        tr_ch = ch_hanja if mode == "hanja" else ch_pinyin

        cur_ind = evs[ei].indent
        hints: list[str] = []
        # 1) 현재 indent보다 얕은 직전 분기/선택지 역추적
        target_ind = cur_ind
        for j in range(ei - 1, max(-1, ei - 450), -1):
            ev = evs[j]
            if ev.indent < target_ind:
                if ev.opcode == 102 and ev.args:
                    # 선택지 분기 라벨 (op=102 arg[0] = 선택지 번호/텍스트)
                    opt_txt = ev.args[1] if len(ev.args) > 1 and ev.args[1] else ev.args[0]
                    cid = choice_id(opt_txt)
                    ko_opt = tr_ch.get(cid)
                    if not ko_opt:
                        # 직전 op=101/1010/1011에서 인덱스 조회
                        for k in range(j - 1, max(-1, j - 60), -1):
                            if evs[k].opcode == 101 and ev.args[0].isdigit():
                                idx_opt = int(ev.args[0])
                                if 0 <= idx_opt < len(evs[k].args):
                                    raw_o = evs[k].args[idx_opt]
                                    ko_opt = tr_ch.get(choice_id(raw_o), raw_o)
                                break
                    if ko_opt and ko_opt not in SYSTEM_SENTINELS:
                        clean_o, _ = parse_control_runs(ko_opt, mode)
                        hints.append(f"선택지 「{clean_o}」 선택")
                elif ev.opcode == 200 and len(ev.args) > 5 and is_meaningful_condition(ev.args[5]):
                    hints.append(f"조건: {simplify_condition_comment(ev.args[5], mode)}")
                elif ev.opcode == 217 and len(ev.args) > 2 and is_meaningful_condition(ev.args[2]):
                    hints.append(f"조건: {simplify_condition_comment(ev.args[2], mode)}")
                target_ind = ev.indent
                if len(hints) >= 2 or target_ind == 0:
                    break

        # 2) 직전 게임 내 빨간 경고 힌트(예: *在该场景点击次数≥5次...) 또는 직전 핵심 대사
        for j in range(ei - 1, max(-1, ei - 250), -1):
            ev = evs[j]
            if ev.opcode == 100 and len(ev.args) > 2 and ("触发结局" in ev.args[2] or "倒计时" in ev.args[2] or "累计" in ev.args[2]):
                did = dialogue_id(100, ev.args[0], ev.args[2])
                ko_line = tr_dlg.get(did, ev.args[2])
                clean_l, _ = parse_control_runs(ko_line, mode)
                clean_l = clean_l.replace("\n", " ")
                if clean_l and clean_l not in hints:
                    hints.append(clean_l)
                    break

        # 3) 직전 마지막 내레이션/대사 한 줄 보강
        if not hints:
            for j in range(ei - 1, max(-1, ei - 35), -1):
                ev = evs[j]
                if ev.opcode == 100 and len(ev.args) > 2 and ev.args[2].strip() and "End " not in ev.args[2]:
                    did = dialogue_id(100, ev.args[0], ev.args[2])
                    ko_line = tr_dlg.get(did, "")
                    if ko_line:
                        clean_l, _ = parse_control_runs(ko_line, mode)
                        clean_l = clean_l.replace("\n", " ")
                        if len(clean_l) > 90:
                            clean_l = clean_l[:87] + "…"
                        hints.append(f"직전 상황: {clean_l}")
                        break

        if not hints:
            sname_ko = translate_story_name(st.name, mode)
            hints.append(f"「{sname_ko}」 구간의 특정 분기에서 도달")
        return " · ".join(hints)

    endings_list: list[dict[str, Any]] = []
    story_endings_map: dict[int, list[int]] = defaultdict(list)
    for num, ex_id in enumerate(range(25, 44), start=1):
        hits = op213_by_ex.get(ex_id, [])
        if not hits:
            raise AssertionError(f"엔딩 EX[{ex_id}] 트리거를 찾지 못했습니다.")
        sid, ei, lbl = hits[0]
        st = story_by_id[sid]
        m_lbl = re.search(r"\[0*\d+[:：]([^\]]*)\]", lbl)
        name_zh = m_lbl.group(1) if m_lbl and m_lbl.group(1) else slot6_cards.get(ex_id, (0, "", ""))[1]

        # 인근 op=100에서 공식 End N【...】 한국어 번역 추출 (hanja/pinyin 각각)
        name_hanja = ""
        name_pinyin = ""
        for j in range(max(0, ei - 15), min(len(st.events), ei + 25)):
            ev2 = st.events[j]
            if ev2.opcode == 100 and len(ev2.args) > 2 and ("End " in ev2.args[2] or "【" in ev2.args[2]):
                did = dialogue_id(100, ev2.args[0], ev2.args[2])
                kh = dlg_hanja.get(did, "")
                kp = dlg_pinyin.get(did, "")
                mh = re.search(r"【([^】]+)】", kh)
                mp = re.search(r"【([^】]+)】", kp)
                if mh:
                    name_hanja = mh.group(1).strip()
                if mp:
                    name_pinyin = mp.group(1).strip()
                if name_hanja and name_pinyin:
                    break
        if not name_hanja:
            name_hanja = translate_story_name(name_zh, "hanja")
        if not name_pinyin:
            name_pinyin = translate_story_name(name_zh, "pinyin")

        page = (num - 1) // 4 + 1
        slot = (num - 1) % 4 + 1
        card_path = slot6_cards.get(ex_id, (page, "", f"Graphics/Other/结局/{page}-{slot}.png"))[2]
        if not card_path or card_path not in map_paths_set:
            card_path = f"Graphics/Other/结局/{page}-{slot}.png"

        cid, ctitle = chapters[sid]
        all_triggers = [{"story_id": h_sid, "event_index": h_ei} for h_sid, h_ei, _ in hits]
        for h_sid, _, _ in hits:
            if num not in story_endings_map[h_sid]:
                story_endings_map[h_sid].append(num)

        endings_list.append(
            {
                "num": num,
                "ex_id": ex_id,
                "name_zh": name_zh,
                "name_hanja": name_hanja,
                "name_pinyin": name_pinyin,
                "story_id": sid,
                "event_index": ei,
                "story_name_zh": st.name,
                "story_name_hanja": translate_story_name(st.name, "hanja"),
                "story_name_pinyin": translate_story_name(st.name, "pinyin"),
                "chapter_id": cid,
                "chapter_title": ctitle,
                "card_path": card_path,
                "hint_hanja": backtrack_ending_hint(sid, ei, "hanja"),
                "hint_pinyin": backtrack_ending_hint(sid, ei, "pinyin"),
                "trigger_count": len(all_triggers),
                "all_triggers": all_triggers,
            }
        )

    # CG 도감 125종(EX[50..273] 중 立绘版本·已阅过 제외)
    tujian_cg_by_stem = {Path(p).stem: p for p in map_paths_set if p.startswith("Graphics/Other/图鉴/CG/")}
    bg_cg_by_stem = {Path(p).stem: p for p in map_paths_set if p.startswith("Graphics/Background/CG/")}
    half_cg_by_stem = {Path(p).stem: p for p in map_paths_set if p.startswith("Graphics/Half/CG/")}

    cgs_list: list[dict[str, Any]] = []
    story_cgs_map: dict[int, list[int]] = defaultdict(list)
    cg_num = 0
    for ex_id in sorted(k for k in op213_by_ex if 50 <= k <= 273):
        hits = op213_by_ex[ex_id]
        lbl = hits[0][2]
        if "立绘版本" in lbl or "已阅过" in lbl:
            continue
        cg_num += 1
        sid, ei, _ = hits[0]
        st = story_by_id[sid]
        m_lbl = re.search(r"\[0*\d+[:：]([^\]]*)\]", lbl)
        name_zh = m_lbl.group(1) if m_lbl else lbl
        name_hanja, name_pinyin = CG_TITLES.get(
            ex_id, (translate_story_name(name_zh, "hanja"), translate_story_name(name_zh, "pinyin"))
        )

        # 원본 CG 경로 해석: 1) Slot 8 var=64 스템 -> 图鉴/CG -> Background/CG  2) 이벤트 주변 op=400/402 CG 이미지
        stem = cg_full_stem.get(ex_id, "")
        full_path = ""
        if stem:
            full_path = tujian_cg_by_stem.get(stem) or bg_cg_by_stem.get(stem) or half_cg_by_stem.get(stem) or ""

        # 주변 op=400/402에서 추가/폴백 CG 프레임 수집
        nearby_imgs: list[str] = []
        for j in range(max(0, ei - 18), min(len(st.events), ei + 18)):
            ev2 = st.events[j]
            if ev2.opcode in (400, 402) and len(ev2.args) > 1:
                rel = ev2.args[1].replace("\\", "/").lstrip("/")
                if "CG/" in rel or "干爹干妈" in rel:
                    cand = resolve_asset_path(rel, "Graphics/")
                    if cand and cand not in nearby_imgs:
                        nearby_imgs.append(cand)
        if not full_path and nearby_imgs:
            full_path = nearby_imgs[0]
        if not full_path:
            # 이름 기준 스템 검색
            for cand_stem in (name_zh, name_zh + "1"):
                if cand_stem in tujian_cg_by_stem:
                    full_path = tujian_cg_by_stem[cand_stem]
                    break
                if cand_stem in bg_cg_by_stem:
                    full_path = bg_cg_by_stem[cand_stem]
                    break

        page, slot_no, thumb_path = cg_thumb_map.get(ex_id, (0, 0, ""))
        if not thumb_path or thumb_path not in map_paths_set:
            thumb_path = full_path

        cid, ctitle = chapters[sid]
        for h_sid, _, _ in hits:
            if ex_id not in story_cgs_map[h_sid]:
                story_cgs_map[h_sid].append(ex_id)

        cgs_list.append(
            {
                "num": cg_num,
                "ex_id": ex_id,
                "name_zh": name_zh,
                "name_hanja": name_hanja,
                "name_pinyin": name_pinyin,
                "story_id": sid,
                "event_index": ei,
                "story_name_zh": st.name,
                "story_name_hanja": translate_story_name(st.name, "hanja"),
                "story_name_pinyin": translate_story_name(st.name, "pinyin"),
                "chapter_id": cid,
                "chapter_title": ctitle,
                "page": page,
                "slot": slot_no,
                "thumb_path": thumb_path,
                "full_path": full_path,
                "extra_paths": [p for p in nearby_imgs if p != full_path][:4],
            }
        )

    endings_codex_obj = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "ending_count": len(endings_list),
            "cg_count": len(cgs_list),
        },
        "endings": endings_list,
        "cgs": cgs_list,
    }

    # -----------------------------------------------------------------------
    # B. 포럼 / DM / 특수채팅 / 편지 (op=221 전 150개 스토리)
    # -----------------------------------------------------------------------
    speaker_chat_avatar: dict[str, Counter[str]] = defaultdict(Counter)
    forum_stories: list[dict[str, Any]] = []
    forum_story_ids: set[int] = set()
    kind_counter: Counter[str] = Counter()
    total_raw_msgs = 0
    total_dedup_msgs = 0

    def match_post_meta(story_name_zh: str) -> tuple[str | None, str, str, str, str | None, str, str]:
        """win='4' 스토리 이름을 POST_TRANSLATIONS에 매칭합니다."""
        matched_prefix = ""
        for pref in sorted(FORUM_PREFIX_TO_POST.keys(), key=len, reverse=True):
            if story_name_zh == pref or story_name_zh.startswith(pref + "-"):
                matched_prefix = pref
                break
        if not matched_prefix:
            return None, "", translate_story_name(story_name_zh, "hanja"), translate_story_name(story_name_zh, "pinyin"), None, "", ""

        post_file, banner_lp = FORUM_PREFIX_TO_POST[matched_prefix]
        if post_file in POST_TRANSLATIONS:
            tag, title_base, badge = POST_TRANSLATIONS[post_file]
            title_pinyin = title_base
            title_hanja = title_base.replace("왕샤오밍", "왕소명")
        else:
            tag, badge = "", None
            title_hanja = translate_story_name(matched_prefix, "hanja")
            title_pinyin = translate_story_name(matched_prefix, "pinyin")
        suffix = story_name_zh[len(matched_prefix) :].lstrip("-")
        part_label = ""
        if suffix:
            if "阅后即焚" in suffix:
                part_num = suffix.split("-")[0]
                part_label = f"{part_num}부 · 열람 후 파기" if part_num.isdigit() else "열람 후 파기"
            elif re.fullmatch(r"\d+", suffix):
                part_label = f"{suffix}부"
            elif re.fullmatch(r"\d+-\d+", suffix):
                a, b = suffix.split("-")
                part_label = f"{a}-{b}부"
            else:
                part_label = translate_story_name(suffix, "hanja")
        return post_file, (tag or ""), title_hanja, title_pinyin, badge, part_label, banner_lp

    for st in doc.stories:
        ev221 = [(ei, ev) for ei, ev in enumerate(st.events) if ev.opcode == 221 and len(ev.args) >= 13]
        if not ev221:
            continue
        forum_story_ids.add(st.story_id)
        win_set = sorted({ev.args[0] for _, ev in ev221})

        if "4" in win_set:
            kind = "forum"
        elif "7" in win_set:
            kind = "special"
        elif "8" in win_set or "22" in win_set:
            kind = "letter"
        else:
            kind = "dm"
        kind_counter[kind] += 1

        messages: list[dict[str, Any]] = []
        participants_seen: dict[str, dict[str, str]] = {}
        partner_votes: Counter[str] = Counter()

        i = 0
        n_ev = len(ev221)
        total_raw_msgs += n_ev
        while i < n_ev:
            ei, ev = ev221[i]
            a = ev.args
            win = a[0]
            align_code = a[1]
            align = "right" if align_code == "3" else ("center" if align_code == "2" else "left")
            msg_type = "image" if a[3] == "2" else "text"
            sender_zh = a[4]
            avatar_raw = a[5]
            body_raw = a[6]
            thumb_raw = a[12]

            # 연속된 주인공(\t[1]) 아바타 4종(耳/鼻/嘴/眼.png) 중복 분기 병합
            avatar_variants = 1
            if sender_zh == "\\t[1]":
                j = i + 1
                while (
                    j < n_ev
                    and ev221[j][1].args[0] == win
                    and ev221[j][1].args[1] == align_code
                    and ev221[j][1].args[3] == a[3]
                    and ev221[j][1].args[4] == "\\t[1]"
                    and ev221[j][1].args[6] == body_raw
                    and ev221[j][1].args[12] == thumb_raw
                ):
                    avatar_variants += 1
                    j += 1
                i = j
            else:
                i += 1

            sender_hanja = map_sender(sender_zh, "hanja")
            sender_pinyin = map_sender(sender_zh, "pinyin")

            avatar_lp = resolve_asset_path(avatar_raw, "Graphics/Chat/") if avatar_raw and avatar_raw != "空.png" else ""
            if sender_zh and avatar_lp and sender_zh not in ("\\t[1]", "提示"):
                speaker_chat_avatar[sender_zh][avatar_lp] += 1

            if sender_zh and sender_zh != "提示":
                participants_seen.setdefault(
                    sender_zh,
                    {"zh": sender_zh, "ko_hanja": sender_hanja, "ko_pinyin": sender_pinyin},
                )
                if sender_zh != "\\t[1]":
                    partner_votes[sender_zh] += 1

            thumb_lp = ""
            img_lp = ""
            if msg_type == "image" and thumb_raw:
                thumb_lp = resolve_asset_path(thumb_raw, "Graphics/Chat/")
                # 원본 고해상도 이미지 추정 (_s 제거)
                full_guess = re.sub(r"_s(\.[^.]+)$", r"\1", thumb_raw)
                img_lp = resolve_asset_path(full_guess, "Graphics/Chat/")
                if not img_lp:
                    # 员工证_s.jpg -> Graphics/Half/员工证.jpg 등 폴백
                    img_lp = resolve_asset_path(full_guess, "Graphics/Half/") or thumb_lp

            ko_hanja_raw = body_raw
            ko_pinyin_raw = body_raw
            if msg_type == "text" and body_raw.strip() and not PATH_RE.search(body_raw) and CJK_RE.search(body_raw):
                did = dialogue_id(221, sender_zh, body_raw)
                ko_hanja_raw = dlg_hanja.get(did, body_raw)
                ko_pinyin_raw = dlg_pinyin.get(did, body_raw)

            plain_hanja, runs_hanja = parse_control_runs(ko_hanja_raw, "hanja")
            plain_pinyin, runs_pinyin = parse_control_runs(ko_pinyin_raw, "pinyin")

            messages.append(
                {
                    "ei": ei,
                    "win": win,
                    "align": align,
                    "type": msg_type,
                    "sender_zh": sender_zh,
                    "sender_hanja": sender_hanja,
                    "sender_pinyin": sender_pinyin,
                    "avatar": avatar_lp,
                    "text_hanja": plain_hanja,
                    "text_pinyin": plain_pinyin,
                    "runs_hanja": runs_hanja,
                    "runs_pinyin": runs_pinyin,
                    "thumb": thumb_lp,
                    "img": img_lp,
                }
            )

        total_dedup_msgs += len(messages)
        cid, ctitle = chapters[st.story_id]
        partner_zh = partner_votes.most_common(1)[0][0] if partner_votes else ""
        partner_hanja = map_sender(partner_zh, "hanja") if partner_zh else ""
        partner_pinyin = map_sender(partner_zh, "pinyin") if partner_zh else ""

        if kind == "forum":
            post_key, tag, title_hanja, title_pinyin, badge, part_label, banner_lp = match_post_meta(st.name)
        else:
            post_key = None
            badge = None
            part_label = ""
            banner_lp = ""
            tag = "개인 DM" if kind == "dm" else ("특수 채팅" if kind == "special" else "편지")
            title_hanja = translate_story_name(st.name, "hanja")
            title_pinyin = translate_story_name(st.name, "pinyin")
            if kind == "dm" and partner_hanja and partner_hanja not in title_hanja:
                part_label = f"{partner_hanja}"

        forum_stories.append(
            {
                "story_id": st.story_id,
                "name_zh": st.name,
                "kind": kind,
                "win_ids": win_set,
                "chapter_id": cid,
                "chapter_title": ctitle,
                "post_key": post_key,
                "tag": tag,
                "badge": badge,
                "part_label": part_label,
                "banner": banner_lp,
                "title_hanja": title_hanja,
                "title_pinyin": title_pinyin,
                "partner_hanja": partner_hanja,
                "partner_pinyin": partner_pinyin,
                "participants": list(participants_seen.values()),
                "message_count": len(messages),
                "raw_message_count": n_ev,
                "messages": messages,
            }
        )

    forum_obj = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_stories": len(forum_stories),
            "by_kind": dict(kind_counter),
            "total_raw_messages": total_raw_msgs,
            "total_messages": total_dedup_msgs,
        },
        "stories": forum_stories,
    }

    # -----------------------------------------------------------------------
    # C. 오디오(BGM 71 / BGS 12 / Voice 11) + 스토리 역인덱스
    # -----------------------------------------------------------------------
    bgm_stories_idx: dict[str, Counter[int]] = defaultdict(Counter)
    bgs_stories_idx: dict[str, Counter[int]] = defaultdict(Counter)
    voice_stories_idx: dict[str, Counter[int]] = defaultdict(Counter)
    story_bgms_map: dict[int, list[str]] = defaultdict(list)

    for st in doc.stories:
        seen_bgm: set[str] = set()
        for ev in st.events:
            if ev.opcode == 501 and ev.args:
                lp = resolve_asset_path(ev.args[0], "Audio/")
                if lp:
                    bgm_stories_idx[lp][st.story_id] += 1
                    if lp not in seen_bgm:
                        seen_bgm.add(lp)
                        story_bgms_map[st.story_id].append(lp)
            elif ev.opcode == 504 and ev.args:
                lp = resolve_asset_path(ev.args[0], "Audio/")
                if lp:
                    bgs_stories_idx[lp][st.story_id] += 1
            elif ev.opcode == 503 and ev.args:
                lp = resolve_asset_path(ev.args[0], "Audio/")
                if lp:
                    voice_stories_idx[lp][st.story_id] += 1

    def build_audio_list(prefix: str, idx_map: dict[str, Counter[int]]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        paths = sorted(p for p in map_paths_set if p.startswith(prefix))
        for i, lp in enumerate(paths, start=1):
            stem = Path(lp).stem
            st_counter = idx_map.get(lp, Counter())
            story_refs = []
            for sid, cnt in sorted(st_counter.items(), key=lambda x: (-x[1], x[0])):
                st_obj = story_by_id[sid]
                story_refs.append(
                    {
                        "story_id": sid,
                        "name_hanja": translate_story_name(st_obj.name, "hanja"),
                        "name_pinyin": translate_story_name(st_obj.name, "pinyin"),
                        "chapter_title": chapters[sid][1],
                        "count": cnt,
                    }
                )
            rows.append(
                {
                    "num": i,
                    "path": lp,
                    "filename": Path(lp).name,
                    "title_zh": stem,
                    "title_ko": AUDIO_TITLES_KO.get(stem, stem),
                    "size": map_by_path[lp].size,
                    "story_count": len(story_refs),
                    "stories": story_refs,
                }
            )
        return rows

    audio_bgm = build_audio_list("Audio/BGM/", bgm_stories_idx)
    audio_bgs = build_audio_list("Audio/BGS/", bgs_stories_idx)
    audio_voice = build_audio_list("Audio/Voice/", voice_stories_idx)

    audio_obj = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "bgm_count": len(audio_bgm),
            "bgs_count": len(audio_bgs),
            "voice_count": len(audio_voice),
        },
        "bgm": audio_bgm,
        "bgs": audio_bgs,
        "voice": audio_voice,
    }

    # -----------------------------------------------------------------------
    # D. 분기 지도 & 스토리 그래프 (512개 스토리 전체)
    # -----------------------------------------------------------------------
    # 부모 트리: Story.bin(394) + 나머지 118개는 직전 챕터 폴더 마커에 연결
    parent_map: dict[int, int] = {}
    children_map: dict[int, list[int]] = defaultdict(list)
    cur_section_folder = 0
    for st in doc.stories:
        sid = st.story_id
        if sid in story_tree:
            pid = story_tree[sid][0]
            parent_map[sid] = pid
        else:
            if len(st.events) == 0 and sid in (409, 444, 445, 512, 480):
                pid = 409 if sid in (444, 445, 512) else (4 if sid == 480 else 0)
            else:
                pid = cur_section_folder
            parent_map[sid] = pid
        if len(st.events) == 0 and sid in (22, 53, 95, 194, 252, 409, 444, 445, 512):
            cur_section_folder = sid
        if parent_map[sid] != 0:
            children_map[parent_map[sid]].append(sid)

    # 점프(op=206) 및 호출(op=251) 양방향 수집
    jumps_by_story: dict[int, Counter[int]] = defaultdict(Counter)
    calls_by_story: dict[int, Counter[int]] = defaultdict(Counter)
    incoming_by_story: dict[int, dict[tuple[int, str], int]] = defaultdict(lambda: defaultdict(int))

    for st in doc.stories:
        for ev in st.events:
            if ev.opcode == 206 and ev.args and ev.args[0].isdigit():
                tid = int(ev.args[0])
                if tid in story_by_id and tid != st.story_id:
                    jumps_by_story[st.story_id][tid] += 1
                    incoming_by_story[tid][(st.story_id, "jump")] += 1
            elif ev.opcode == 251 and ev.args and ev.args[0].isdigit():
                tid = int(ev.args[0])
                if tid in story_by_id and tid != st.story_id:
                    calls_by_story[st.story_id][tid] += 1
                    incoming_by_story[tid][(st.story_id, "call")] += 1

    graph_stories: list[dict[str, Any]] = []
    chapters_order: list[dict[str, Any]] = []
    seen_ch: dict[str, dict[str, Any]] = {}

    for order_idx, st in enumerate(doc.stories):
        sid = st.story_id
        cid, ctitle = chapters[sid]
        if cid not in seen_ch:
            ch_entry = {"id": cid, "title": ctitle, "count": 0}
            seen_ch[cid] = ch_entry
            chapters_order.append(ch_entry)
        seen_ch[cid]["count"] += 1

        dlg_cnt = 0
        chat_cnt = 0
        choices: list[dict[str, Any]] = []
        conds_seen: set[str] = set()
        conditions: list[dict[str, str]] = []

        for ei, ev in enumerate(st.events):
            op, args = ev.opcode, ev.args
            if op == 100 and len(args) > 2 and args[2].strip():
                dlg_cnt += 1
            elif op == 221:
                chat_cnt += 1
            elif op == 101:
                opts = []
                for a in args:
                    if not a.strip() or a in SYSTEM_SENTINELS:
                        continue
                    c_id = choice_id(a)
                    th = ch_hanja.get(c_id, a) if CJK_RE.search(a) else a
                    tp = ch_pinyin.get(c_id, a) if CJK_RE.search(a) else a
                    ph, _ = parse_control_runs(th, "hanja")
                    pp, _ = parse_control_runs(tp, "pinyin")
                    opts.append({"zh": a, "hanja": ph, "pinyin": pp, "cond": ""})
                if opts:
                    choices.append({"ei": ei, "op": 101, "options": opts})
            elif op == 1010:
                opts = []
                for ai in range(9, len(args), 2):
                    a = args[ai]
                    if not a.strip() or a in SYSTEM_SENTINELS:
                        continue
                    cond_raw = args[ai + 1] if ai + 1 < len(args) else ""
                    cond_clean = ""
                    if cond_raw:
                        parts = cond_raw.split(",")
                        cond_clean = simplify_condition_comment(parts[-1], "hanja") if parts else ""
                    c_id = choice_id(a)
                    th = ch_hanja.get(c_id, a) if CJK_RE.search(a) else a
                    tp = ch_pinyin.get(c_id, a) if CJK_RE.search(a) else a
                    ph, _ = parse_control_runs(th, "hanja")
                    pp, _ = parse_control_runs(tp, "pinyin")
                    opts.append({"zh": a, "hanja": ph, "pinyin": pp, "cond": cond_clean})
                if opts:
                    choices.append({"ei": ei, "op": 1010, "options": opts})
            elif op == 1011:
                opts = []
                for ai in range(7, len(args)):
                    a = args[ai]
                    if not a.strip() or a in SYSTEM_SENTINELS or not CJK_RE.search(a) or PATH_RE.search(a):
                        continue
                    c_id = choice_id(a)
                    th = ch_hanja.get(c_id, a)
                    tp = ch_pinyin.get(c_id, a)
                    ph, _ = parse_control_runs(th, "hanja")
                    pp, _ = parse_control_runs(tp, "pinyin")
                    opts.append({"zh": a, "hanja": ph, "pinyin": pp, "cond": ""})
                if opts:
                    choices.append({"ei": ei, "op": 1011, "options": opts})
            elif op == 200 and len(args) > 5 and is_meaningful_condition(args[5]):
                raw_c = args[5].strip()
                if raw_c not in conds_seen and len(conditions) < 25:
                    conds_seen.add(raw_c)
                    conditions.append(
                        {
                            "op": 200,
                            "zh": raw_c,
                            "hanja": simplify_condition_comment(raw_c, "hanja"),
                            "pinyin": simplify_condition_comment(raw_c, "pinyin"),
                        }
                    )
            elif op == 217 and len(args) > 2 and is_meaningful_condition(args[2]):
                raw_c = args[2].strip()
                if raw_c not in conds_seen and len(conditions) < 25:
                    conds_seen.add(raw_c)
                    conditions.append(
                        {
                            "op": 217,
                            "zh": raw_c,
                            "hanja": simplify_condition_comment(raw_c, "hanja"),
                            "pinyin": simplify_condition_comment(raw_c, "pinyin"),
                        }
                    )

        jumps_to = [
            {"story_id": tid, "count": cnt}
            for tid, cnt in sorted(jumps_by_story[sid].items(), key=lambda x: (-x[1], x[0]))
        ]
        calls_to = [
            {"story_id": tid, "count": cnt}
            for tid, cnt in sorted(calls_by_story[sid].items(), key=lambda x: (-x[1], x[0]))
        ]
        incoming = [
            {"story_id": src_id, "kind": knd, "count": cnt}
            for (src_id, knd), cnt in sorted(incoming_by_story[sid].items(), key=lambda x: (-x[1], x[0][0]))
        ]

        graph_stories.append(
            {
                "story_id": sid,
                "order": order_idx,
                "name_zh": st.name,
                "name_hanja": translate_story_name(st.name, "hanja"),
                "name_pinyin": translate_story_name(st.name, "pinyin"),
                "chapter_id": cid,
                "chapter_title": ctitle,
                "parent_id": parent_map.get(sid, 0),
                "from_story_bin": sid in story_tree,
                "children": children_map.get(sid, []),
                "is_folder": len(st.events) == 0,
                "event_count": len(st.events),
                "dialogue_count": dlg_cnt,
                "chat_count": chat_cnt,
                "choice_count": len(choices),
                "jumps_to": jumps_to,
                "calls_to": calls_to,
                "incoming": incoming,
                "choices": choices,
                "conditions": conditions,
                "bgms": story_bgms_map.get(sid, []),
                "endings": story_endings_map.get(sid, []),
                "cgs": story_cgs_map.get(sid, []),
                "has_forum": sid in forum_story_ids,
            }
        )

    graph_obj = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_stories": len(graph_stories),
            "story_bin_entries": len(story_tree),
            "project_bin_verified": project_magic_ok,
        },
        "chapters": chapters_order,
        "stories": graph_stories,
    }

    # -----------------------------------------------------------------------
    # E. 인물(404) & 용어(148) 사전 + 대표 스탠딩 매칭
    # -----------------------------------------------------------------------
    lihui_files = sorted(
        p for p in map_paths_set if p.startswith("Graphics/Other/立绘/") or p.startswith("Graphics/Half/鬼王立绘/")
    )
    lihui_by_stem: dict[str, list[str]] = defaultdict(list)
    for lp in lihui_files:
        lihui_by_stem[Path(lp).stem].append(lp)

    def match_speaker_sprites(zh: str) -> list[str]:
        candidates: list[str] = []
        search_keys: list[str] = []
        if zh in SPEAKER_SPRITE_ALIASES:
            search_keys.extend(SPEAKER_SPRITE_ALIASES[zh])
        clean_zh = zh.strip("“”\"'？?（）()")
        if clean_zh and len(clean_zh) >= 2 and clean_zh not in search_keys:
            search_keys.append(clean_zh + "正常")
            search_keys.append(clean_zh)

        # 1) 정확 스템 매칭
        for key in search_keys:
            if key in lihui_by_stem:
                for p in lihui_by_stem[key]:
                    if p not in candidates:
                        candidates.append(p)
        # 2) 접두사 매칭 (정상 우선, 그 다음 표정 바리에이션)
        pref_hits: list[str] = []
        for key in search_keys:
            base = key.replace("正常", "")
            if len(base) < 2 and base not in ("桉", "安"):
                continue
            for lp in lihui_files:
                stem = Path(lp).stem
                if stem.startswith(base):
                    if lp not in candidates and lp not in pref_hits:
                        pref_hits.append(lp)
        # '正常' 포함 우선 정렬 + Other/立绘/1 우선
        pref_hits.sort(
            key=lambda p: (
                0 if "正常" in Path(p).stem else 1,
                0 if "/立绘/1/" in p else (1 if "/立绘/" in p else 2),
                len(Path(p).stem),
                p,
            )
        )
        candidates.extend(pref_hits)
        return candidates[:8]

    def note_text(text: str, names: dict[str, str]) -> str:
        """설명 속 `{원문 이름}` 을 고른 이름 표기로 바꿔요."""
        return re.sub(r"\{([^{}]+)\}", lambda m: names.get(m.group(1), m.group(1)), text)

    speakers_list: list[dict[str, Any]] = []
    matched_sprite_speakers = 0
    for zh in speakers:
        sprites = match_speaker_sprites(zh)
        if sprites:
            matched_sprite_speakers += 1
        av = speaker_chat_avatar[zh].most_common(1)[0][0] if zh in speaker_chat_avatar else ""
        extra = notes["speakers"].get(zh) or {}
        speakers_list.append(
            {
                "zh": zh,
                "ko_hanja": map_sender(zh, "hanja"),
                "ko_pinyin": map_sender(zh, "pinyin"),
                "category": extra.get("category", ""),
                "note_hanja": note_text(extra.get("note", ""), spk_hanja_map),
                "note_pinyin": note_text(extra.get("note", ""), spk_pinyin_map),
                "sprite": sprites[0] if sprites else "",
                "sprite_variants": sprites,
                "avatar": av,
            }
        )

    terms_list: list[dict[str, Any]] = []
    for row in notes["terms"]:
        ko_pin = (row.get("ko") or row.get("zh") or "").strip()
        ko_han = (row.get("ko_hanja") or "").strip() or ko_pin
        terms_list.append(
            {
                "zh": row["zh"],
                "ko_hanja": ko_han,
                "ko_pinyin": ko_pin,
                "category": row.get("category", ""),
                "note_hanja": note_text(row.get("note", ""), spk_hanja_map),
                "note_pinyin": note_text(row.get("note", ""), spk_pinyin_map),
            }
        )

    glossary_obj = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "speaker_count": len(speakers_list),
            "speaker_with_sprite": matched_sprite_speakers,
            "term_count": len(terms_list),
            "note_count": sum(bool(r["note_hanja"]) for r in speakers_list),
            "source_sha256": ko_patch.companion_source_sha(touqi_dir),
        },
        "speakers": speakers_list,
        "terms": terms_list,
    }

    # -----------------------------------------------------------------------
    # F. JSON 저장
    # -----------------------------------------------------------------------
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = {
        "forum.json": _write_json(out_dir / "forum.json", forum_obj),
        "graph.json": _write_json(out_dir / "graph.json", graph_obj),
        "endings_codex.json": _write_json(out_dir / "endings_codex.json", endings_codex_obj),
        "glossary.json": _write_json(out_dir / "glossary.json", glossary_obj),
        "audio.json": _write_json(out_dir / "audio.json", audio_obj),
    }

    return {
        "forum": forum_obj["meta"],
        "graph": graph_obj["meta"],
        "endings_codex": endings_codex_obj["meta"],
        "glossary": glossary_obj["meta"],
        "audio": audio_obj["meta"],
        "sizes_bytes": sizes,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="두칠 컴패니언 정적 JSON 데이터 빌드")
    ap.add_argument("--touqi-dir", type=Path, default=DEFAULT_TOUQI_DIR, help="touqi 한글패치 작업 폴더(읽기 전용)")
    ap.add_argument("--steam-dir", type=Path, default=None, help="스팀 頭七 폴더(미지정 시 자동 탐지)")
    ap.add_argument("--out-dir", type=Path, default=COMPANION_DIR / "data", help="JSON 출력 폴더")
    args = ap.parse_args()
    _harden_stdio()

    problem = _touqi_dir_problem(args.touqi_dir)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    try:
        summary = build_all(args.touqi_dir, args.out_dir, steam_dir=args.steam_dir)
    except FileNotFoundError as exc:
        print(f"[오류] 컴패니언 데이터를 만들 원본을 찾지 못했어요: {exc}", file=sys.stderr)
        print(
            "  - Steam 《頭七》와 한국어 패치가 설치되어 있는지 확인해 주세요 "
            "(다른 드라이브라면 환경변수 TOUQI_STEAM_DIR · TOUQI_KO_DIR 로 지정).",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
