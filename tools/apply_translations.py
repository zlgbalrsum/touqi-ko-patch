"""번역 결과(glossary.json + translations/done/batch_*.json)를 Data/Game.bin에 반영하는 도구.

- 미번역 항목은 원문 중국어를 그대로 유지(부분 패치 가능).
- 헤더 타이틀은 CRC32 오프셋(0x4c) 고정을 위해 항상 6바이트 '두칠'로 유지.
- 기본 동작은 드라이런(--out-dir build/patched)이며, --apply 시에만 백업 선검증 후 스팀 폴더 복사.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from pathlib import Path

from check_batches import load_done_items, load_speaker_glossary
from make_batches import (
    CJK_RE,
    CTRL_RE,
    PATH_RE,
    SYSTEM_SENTINELS,
    choice_id,
    dialogue_id,
    dyn_id,
)
from orgdat import OrgDat
from restore import _atomic_copy2, resolve_safe_rel
from pack import (
    GAME_BIN_PATH,
    check_pack_contiguity,
    default_work_dir,
    ensure_backup,
    extract_logical_file,
    load_index_and_map,
    repack_entries,
    resolve_data_file,
    sha256_file,
    shareres_url,
)

HEADER_TITLE_KO = "두칠"  # 정확히 6바이트 UTF-8 (원문 '頭七' 6B, CRC32 0x4c 고정)
BITMAP_FONT_FILES = (
    "Fusion Pixel monospaced$18.xfi",
    "Fusion Pixel monospaced$18$1.png",
    "Fusion Pixel monospaced$26.xfi",
    "Fusion Pixel monospaced$26$1.png",
    "Fusion Pixel monospaced$26$2.png",
    "Fusion Pixel monospaced$26$3.png",
)


# StoryBlock/SystemBlock에서 리소스 경로 문자열 내 \t[N] 세그먼트로 보간되는 텍스트 변수(0-based var_id = N - 1).
# 이 변수의 값(예: 族谱/选项/\t[125]/... 의 '姓名'·'八字'·'物品', 赌大小/\t[180]/... 의 '大'·'小'·'豹子')을
# 번역하면 런타임 파일 경로가 깨져 이미지·클릭 라벨이 통째로 사라지므로 원문 중국어를 그대로 유지합니다.
_T_VAR_REF_RE = re.compile(r"\\t\[(\d+)\]")
PROTECTED_PATH_DYN_VARS: frozenset[str] = frozenset({"51", "64", "124", "179"})


def collect_path_t_var_ids(doc: OrgDat) -> set[str]:
    """리소스 경로(PATH_RE 일치) 안에서 \\t[N]으로 보간되는 모든 텍스트 변수(0-based var_id = N-1)를 수집합니다."""
    protected: set[str] = set(PROTECTED_PATH_DYN_VARS)
    for st in doc.stories:
        for ev in st.events:
            for arg in ev.args:
                if "\\t[" in arg and PATH_RE.search(arg):
                    for m in _T_VAR_REF_RE.finditer(arg):
                        n = int(m.group(1))
                        if n >= 1:
                            protected.add(str(n - 1))
    return protected


# CustomUI (SystemBlock.buttons_and_custom_ui_raw) Δ=0 안전 치환 테이블.
# (slot_id, var_id, old_text, new_text, expected_count)
# 주의: var=64(도감 파일명 스템 114건)와 var=51(10건)은 이미지 경로 깨짐 방지를 위해 절대 건드리지 않음.
CUSTOM_UI_FIXED_SAME_LEN: tuple[tuple[int, str, str, str, int], ...] = (
    (31, "130", "剩余行动次数：\\v[813]", "남은 행동 횟수:\\v[813]", 6),
    (23, "0", "佚名", "익명", 1),
    (24, "29", "离宇亭", "리위팅", 1),
    (24, "29", "离雨婷", "리위팅", 1),
    (25, "30", "阿宇", "아위", 1),
    (25, "30", "阿雨", "아위", 1),
    # '[ 蘑菇先生 ]'(16B): glossary '[ 버섯 선생 ]'은 17B(+1B)라 띄어쓰기 제거로 Δ=0 대칭 유지
    (28, "66", "[ 蘑菇先生 ]", "[ 버섯선생 ]", 1),
)
# 독음 모드(name_mode == "hanja") 전용 CustomUI Δ=0 치환 테이블.
# 슬롯 24: 离宇亭/离雨婷(9B) -> 이우정(9B), 슬롯 25: 阿宇/阿雨(6B) -> 아우(6B) — 모두 정확히 Δ=0.
CUSTOM_UI_FIXED_SAME_LEN_HANJA: tuple[tuple[int, str, str, str, int], ...] = (
    (31, "130", "剩余行动次数：\\v[813]", "남은 행동 횟수:\\v[813]", 6),
    (23, "0", "佚名", "익명", 1),
    (24, "29", "离宇亭", "이우정", 1),
    (24, "29", "离雨婷", "이우정", 1),
    (25, "30", "阿宇", "아우", 1),
    (25, "30", "阿雨", "아우", 1),
    (28, "66", "[ 蘑菇先生 ]", "[ 버섯선생 ]", 1),
)
# var=66 포럼 프로필 상단 ID ([ <닉네임> ]) — speaker_map에서 변환 후 좌우 공백 패딩이
# 원문 바이트 길이와 같아질 때(대칭 1칸 이상)만 Δ=0 치환, 초과 시 원문 유지.
CUSTOM_UI_BRACKET_SPEAKER_SLOTS: tuple[tuple[int, str, str, int], ...] = (
    (19, "66", "铃铃铃", 1),
    (30, "66", "走仙人", 1),
)


def _replace_op215_in_slot_same_len(
    slot_bytes: bytes,
    var_id: str,
    old_text: str,
    new_text: str,
) -> tuple[bytes, int]:
    """단일 CustomUI 슬롯 내부의 op=215(var_id, old_text)만 정확히 Δ=0 치환합니다."""
    old_b = old_text.encode("utf-8")
    new_b = new_text.encode("utf-8")
    assert len(new_b) == len(old_b), (
        f"CustomUI Δ=0 위반: {old_text!r} ({len(old_b)}B) -> {new_text!r} ({len(new_b)}B)"
    )
    if old_b == new_b or not slot_bytes:
        return slot_bytes, 0

    var_b = var_id.encode("ascii")
    ev_len = 12 + 4 + len(var_b) + 4 + len(old_b)
    # depth(0..31)만 가변; event_len/opcode(215)/argc(2)/var_len/var/str_len/str 정확 일치 검증
    buf = bytearray(slot_bytes)
    tail_old = struct.pack("<I", len(var_b)) + var_b + struct.pack("<I", len(old_b)) + old_b
    tail_new = struct.pack("<I", len(var_b)) + var_b + struct.pack("<I", len(new_b)) + new_b
    replaced = 0
    pos = 0
    while True:
        idx = buf.find(tail_old, pos)
        if idx < 0:
            break
        if idx >= 16:
            rec_len, op, depth, argc = struct.unpack_from("<IIII", buf, idx - 16)
            if rec_len == ev_len and op == 215 and argc == 2 and depth <= 32:
                buf[idx : idx + len(tail_old)] = tail_new
                replaced += 1
                pos = idx + len(tail_new)
                continue
        pos = idx + 1
    return bytes(buf), replaced


def apply_custom_ui_same_len(
    doc: OrgDat,
    speaker_map: dict[str, str],
    name_mode: str = "pinyin",
) -> dict[str, int]:
    """SystemBlock CustomUI의 검증된 Δ=0 안전 항목만 슬롯 단위로 치환합니다."""
    raw = doc.system.buttons_and_custom_ui_raw
    cu_start, cu_end = doc.system.custom_ui_range
    cu_slice = raw[cu_start:cu_end]

    # 슬롯별 (orig_offset, payload) 분해
    slots: list[bytes] = []
    pos = 0
    while pos < len(cu_slice):
        (clen,) = struct.unpack_from("<I", cu_slice, pos)
        slots.append(cu_slice[pos + 4 : pos + 4 + clen])
        pos += 4 + clen
    if pos != len(cu_slice):
        raise ValueError(f"CustomUI 슬롯 경계 불일치: {pos} != {len(cu_slice)}")

    applied = 0
    applied_fixed = 0
    applied_bracket = 0
    skipped_overflow = 0

    fixed_table = CUSTOM_UI_FIXED_SAME_LEN_HANJA if name_mode == "hanja" else CUSTOM_UI_FIXED_SAME_LEN
    for sid, var_id, old_text, new_text, expected_cnt in fixed_table:
        if sid >= len(slots):
            raise IndexError(f"CustomUI 슬롯 범위 초과: {sid}")
        updated, cnt = _replace_op215_in_slot_same_len(slots[sid], var_id, old_text, new_text)
        if cnt != expected_cnt:
            # 이미 치환된 상태가 아니라면 예상 개수 불일치 경고
            already = slots[sid].count(new_text.encode("utf-8"))
            if already < expected_cnt:
                raise AssertionError(
                    f"CustomUI slot={sid} var={var_id} {old_text!r} 치환 수 불일치: {cnt} != {expected_cnt}"
                )
        slots[sid] = updated
        applied += cnt
        applied_fixed += cnt

    for sid, var_id, spk_zh, expected_cnt in CUSTOM_UI_BRACKET_SPEAKER_SLOTS:
        ko_name = speaker_map.get(spk_zh)
        if not ko_name or not ko_name.strip():
            continue
        old_text = f"[ {spk_zh} ]"
        base_new = f"[ {ko_name.strip()} ]"
        old_len = len(old_text.encode("utf-8"))
        base_len = len(base_new.encode("utf-8"))
        if base_len > old_len:
            skipped_overflow += 1
            continue
        pad_total = old_len - base_len
        pad_left = pad_total // 2
        pad_right = pad_total - pad_left
        new_text = f"[{' ' * (1 + pad_left)}{ko_name.strip()}{' ' * (1 + pad_right)}]"
        updated, cnt = _replace_op215_in_slot_same_len(slots[sid], var_id, old_text, new_text)
        if cnt != expected_cnt:
            already = slots[sid].count(new_text.encode("utf-8"))
            if already < expected_cnt:
                raise AssertionError(
                    f"CustomUI slot={sid} var={var_id} {old_text!r} 치환 수 불일치: {cnt} != {expected_cnt}"
                )
        slots[sid] = updated
        applied += cnt
        applied_bracket += cnt

    new_cu_slice = b"".join(struct.pack("<I", len(s)) + s for s in slots)
    assert len(new_cu_slice) == len(cu_slice), "CustomUI 전체 바이트 길이가 변경되었습니다."
    doc.system.buttons_and_custom_ui_raw = raw[:cu_start] + new_cu_slice + raw[cu_end:]
    return {
        "custom_ui_applied": applied,
        "custom_ui_fixed_applied": applied_fixed,
        "custom_ui_bracket_applied": applied_bracket,
        "custom_ui_skipped_overflow": skipped_overflow,
    }


# 상점 보조 .bin 3종(Data/Mall*.bin, data04.bin) Δ=0 안전 치환 테이블.
# (logical_path, offset_of_u32_len, old_text, new_text)
# 3개 파일 모두 CRC32/최상위 total_len이 없는 순차 스트림이며, 미확인 하위 길이 필드에 영향이 없도록
# 반드시 [u32 len][UTF-8] 정확 오프셋 일치 + Δ=0(동일 바이트 길이)으로만 교체.
MALL_DESC_ZH = "朋友怎么能骗朋友（1包里面有2点自由分配点，好感不影响剧情，仅能解锁【资料】中的语录）"
MALL_DESC_KO = "친구끼리 어찌 속이나요 (1팩당 자유 2포인트, 호감도 스토리 무관, 【자료】 어록만 해금)      "
MALL_BIN_SAME_LEN: tuple[tuple[str, int, str, str], ...] = (
    ("Data/Mall.bin", 325, "好感包", "호감팩"),
    ("Data/Mall.bin", 457, MALL_DESC_ZH, MALL_DESC_KO),
    ("Data/MallNew.bin", 504, "好感包", "호감팩"),
    ("Data/MallNew.bin", 619, MALL_DESC_ZH, MALL_DESC_KO),
    ("Data/MallNew.bin", 1108, "作品商城", "작품상점"),
    ("Data/MallLimite.bin", 595, "限时商品", "한정상품"),
    ("Data/MallLimite.bin", 709, "商品简介", "상품소개"),
)


def build_mall_bin_overrides(
    backup_orig_dir: Path,
    fallback_src_dir: Path | None = None,
) -> tuple[dict[str, bytes], int]:
    """Data/Mall.bin, MallNew.bin, MallLimite.bin의 지정 오프셋 문자열 7곳을 Δ=0 치환합니다."""
    grouped: dict[str, list[tuple[int, str, str]]] = {}
    for lp, off, old_t, new_t in MALL_BIN_SAME_LEN:
        grouped.setdefault(lp, []).append((off, old_t, new_t))

    overrides: dict[str, bytes] = {}
    applied = 0
    for lp, entries in grouped.items():
        raw, _, _ = extract_logical_file(lp, backup_orig_dir, fallback_dir=fallback_src_dir)
        buf = bytearray(raw)
        for off, old_t, new_t in entries:
            old_b = old_t.encode("utf-8")
            new_b = new_t.encode("utf-8")
            assert len(new_b) == len(old_b), (
                f"{lp} @{off} Δ=0 위반: {len(old_b)}B -> {len(new_b)}B ({new_t!r})"
            )
            if off + 4 + len(old_b) > len(buf):
                raise AssertionError(f"{lp} @{off} 오프셋 범위 초과 (len={len(buf)})")
            (stored_len,) = struct.unpack_from("<I", buf, off)
            stored_bytes = bytes(buf[off + 4 : off + 4 + stored_len])
            if stored_len != len(old_b) or stored_bytes != old_b:
                raise AssertionError(
                    f"{lp} @{off} 원문 불일치: stored_len={stored_len} != {len(old_b)}"
                )
            buf[off + 4 : off + 4 + len(old_b)] = new_b
            applied += 1
        assert len(buf) == len(raw), f"{lp} 전체 바이트 길이가 변경되었습니다."
        overrides[lp] = bytes(buf)
    return overrides, applied


def _verify_backup_manifest(backup_root: Path) -> None:
    manifest_path = resolve_safe_rel(backup_root, "manifest.json", "백업 표")
    if not manifest_path.is_file():
        raise FileNotFoundError(f"백업 manifest.json이 없습니다: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list) or not manifest["files"]:
        raise ValueError("대조할 원본 백업 목록이 비어 있거나 올바르지 않아요.")
    seen = set()
    for entry in manifest["files"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]:
            raise ValueError("백업 목록에 이름이 없거나 항목이 손상됐어요.")
        if type(entry.get("size")) is not int or entry["size"] <= 0 or not isinstance(entry.get("sha256"), str):
            raise ValueError("백업 확인값이나 크기가 잘못됐어요.")
        fp = resolve_safe_rel(backup_root, entry.get("backup_rel_path"), "원본 백업")
        if fp.name != entry["name"] or fp in seen:
            raise ValueError("백업 파일 이름이 다르거나 중복됐어요.")
        seen.add(fp)
        if not fp.is_file() or fp.stat().st_size != entry["size"] or sha256_file(fp) != entry["sha256"]:
            raise ValueError(f"백업 무결성 검증 실패: {entry['name']}")


def load_all_done(done_dir: Path) -> tuple[dict[str, str], dict[str, str], dict[str, str], int]:
    dlg_map: dict[str, str] = {}
    ch_map: dict[str, str] = {}
    dyn_map: dict[str, str] = {}
    loaded_files = 0
    if not done_dir.is_dir():
        return dlg_map, ch_map, dyn_map, 0
    for fp in sorted(done_dir.glob("batch_*.json")):
        if fp.name.endswith(".error.json") or ".tmp" in fp.name:
            continue
        items, errs = load_done_items(fp)
        if errs:
            raise ValueError(f"{fp.name} 파싱 오류: {errs}")
        loaded_files += 1
        for rid, val in items.items():
            if not isinstance(val, str) or not val.strip():
                continue
            if rid.startswith("d_"):
                dlg_map[rid] = val
            elif rid.startswith("c_"):
                ch_map[rid] = val
            elif rid.startswith("v_"):
                dyn_map[rid] = val
    return dlg_map, ch_map, dyn_map, loaded_files


# op=100 동적 대사 자동 줄바꿈 및 args[16](tx, ty) 보정 상수.
# v100r-04-dlg-02/03 실측 기준: x0 = 260 + tx, y0 = 55 + ty,
# 전각 26px / 반각 13px. 빈칸도 게임 글꼴 표($26.xfi)의 값인 13px 이에요(엔진의 blankSpaceW).
_OP100_CTRL_RE = re.compile(r"\\(?:[a-mo-zA-MO-Z][a-zA-Z]*\[[^\]]*\]|[nN]\[\d+\]|[.|!^${}<>\\])")
# 글꼴 표에서 26px 가 아닌 글자(가운뎃점 · 따옴표 · 얼굴 문자의 조각 등)
_OP100_ODD_WIDTH = {ch: w for w, chars in {
    5: "\u055e",
    7: "\u02cd",
    8: "\u0f40\u1d54",
    9: "\u01aa\u02d9\u0648\u1422",
    10: "\u09f9\u22c6",
    11: "\u02d8\u0665\u0669\u06f6\u0e01\u0e50\u0e53\u0eb4\u0eb5",
    12: "\u02c2\u02c3\u02c5\u0a6d\u0e51",
    13: "\u00a0\u00af\u00b0\u00b4\u00b7\u00ba\u00d7\u0283\u02c9\u02ca\u02cb\u0394\u03a3\u03b5\u03c3\u03c8\u03c9\u0414\u0434\u0437\u1d25\u2018\u2019\u201d\u2032\u2035\u2038\u208d\u208e\uff61\uff65\uff6a\uff70\uff89\uff8f\uff9e\uff9f",
    14: "\u0b18\u0f3e\u0f3f\u1555\u1f62\u1f64",
    15: "\u025e\u029a\u02c7\u0c6a",
    16: "\u141b\u2718\u2727",
    17: "\u028b\u1557\u1566\u159b\u2212\u2741",
    18: "\u0505\ua1f4\ua20d\ua4a6\ua4aa\ua4ab\ua4b0\ua4b1\ua4b3",
}.items() for ch in chars}
_OP100_NO_START = frozenset(".,!?;:)]}」』》〉】”’。，！？、；：…—~")
_OP100_NO_REFLOW_PREFIXES = ("*", "-", "•", "·", "※", "\\c[")
_OP100_NO_REFLOW_NUM_RE = re.compile(r"^\d+[.)]\s*")
_OP100_DOC_SPEAKER_RE = re.compile(r"^(?:\\c\[[^\]]*\])*[가-힣A-Za-z0-9\s\-]{1,14}:\s")
_OP100_DOC_PARA_START = ('"', "“", "「", "『", "-", "*", "•", "·", "※")
_OP100_DOC_SENT_END = (".", "?", "!", '"', "”", "」", "』", "…")
_OP100_BASE_X = 260
_OP100_CENTER_X = 480
_OP100_NAR_MAX_W = 676
_OP100_LSPK_MAX_W = 546
_OP100_BOX_RIGHT = 806  # 대사 창(x=124..835) 안쪽 오른쪽 끝
_OP100_AVATAR_FRAME = "对话头像框"  # 동그란 초상화 틀. 오른쪽(x=700)에 있으면 글은 그 앞에서 끊어요
_OP100_PORTRAIT_GAP = 8  # 원작도 옷자락 끝과 글 첫 자를 이만큼은 겹쳐 놓아요
_OP100_AVATAR_SKIRT = 8  # 동그라미라서 세 줄째 대사의 첫 줄 높이에서는 그림 자리보다 이만큼 안쪽에서 시작해요
_OP100_PORTRAIT_FALLBACK = 330  # 표에 없는 그림의 왼쪽 끝(원작 그림은 320~400)
_OP100_NAR_MIN_TX = -120  # x0 >= 140
_OP100_NAR_MAX_TX = 220
_OP100_BOTTOM_TY_MIN = 340
_OP100_BOTTOM_TY_MAX = 460
_OP100_TY_FLOOR = 350
# 화면 아래 검은 띠(y=452~540)에 놓이는 해설은 두 줄(줄 간격 39px)까지만 들어갑니다.
# 세 줄로 늘어나면 첫 줄이 배경 그림 위로 올라가므로, 화면 폭 안에서 넓은 두 줄로 먼저 담아 봅니다.
_OP100_BAND_TY_MIN = 395  # 원문이 검은 띠 안에 놓은 해설(y0 >= 450)
_OP100_BAND_TWO_LINE_TY = 405
_OP100_BAND_MAX_W = 900  # x0 = 30 ~ 930


def story_name_id(name: str) -> str:
    return "s_" + hashlib.sha1(("story\x1f" + name).encode("utf-8")).hexdigest()[:16]


def load_story_names(tr_dir: Path, name_mode: str) -> dict[str, str]:
    """저장 칸에 나오는 장소 이름(`story-names.json`). 파일이 없는 옛 자료면 빈 표예요."""
    path = Path(tr_dir) / "story-names.json"
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))["names"]
    return {r["key"]: (r.get("ko_hanja") if name_mode == "hanja" else None) or r["ko"] for r in rows}


def portrait_id(path: str) -> str:
    """인물 그림 이름표. 게임이 인물 폴더를 변수로 고르기도 해서 파일 이름만 써요."""
    return "p_" + hashlib.sha1(re.split(r"[\\/]", path)[-1].lower().encode("utf-8")).hexdigest()[:12]


def load_portrait_edges(tr_dir: Path) -> dict[str, list[int]]:
    """대사 줄 높이에서 잰 인물 그림의 왼쪽 · 오른쪽 끝(`tools/measure_portraits.py`). 없는 옛 자료면 빈 표예요."""
    path = Path(tr_dir) / "portrait-edges.json"
    return json.loads(path.read_text(encoding="utf-8"))["edges"] if path.is_file() else {}


class PortraitStage:
    """그림 명령(400 보이기 · 402 옮기기 · 401 지우기)을 따라가며, 지금 서 있는 인물이 비워 둔 글 자리를 알려 줘요.

    조건(200 · 217 ~ 211 ~ 201)과 선택지(101 · 1010 · 1011 ~ 108 ~ 102) 갈래가 끝나면 어느 쪽을 지나왔는지 모르니
    모든 쪽의 그림을 기억해요(주인공이 남자 · 여자인 갈래 등).
    """

    def __init__(self, edges: dict[str, list[int]]) -> None:
        self.edges = edges
        self.names: dict[str, frozenset] = {}  # 문자 변수 → 그림 경로들
        self.pics: dict[str, frozenset] = {}  # 칸 → {(경로, x, 가로 배율, 투명도)}
        self.forks: list[list] = []  # 열린 갈래마다 [들어갈 때 모습, 갈래마다 끝난 모습 …]

    def feed(self, op: int, args: list[str]) -> None:
        if op in (200, 217, 101, 1010, 1011):
            self.forks.append([(dict(self.names), dict(self.pics))])
        elif op in (211, 108) and self.forks:
            if op == 211 or self.pics != self.forks[-1][0][1]:  # 선택지는 첫 갈래 앞이 비어 있어요
                self.forks[-1].append((self.names, self.pics))
            self.names, self.pics = map(dict, self.forks[-1][0])
        elif op in (201, 102) and self.forks:
            begin, *ends = self.forks.pop()
            for end in ends or [begin]:  # 「아니면」 이 없는 조건은 안 들어갔을 수도 있어요
                for mine, other in zip((self.names, self.pics), end):
                    for k, v in other.items():
                        mine[k] = mine.get(k, frozenset()) | v
        elif op == 215 and len(args) > 1:
            self.names[args[0]] = frozenset({args[1]})
        elif op == 400 and len(args) > 12:
            paths = {args[1]} if args[1] else self.names.get(args[12], {""})
            self.pics[args[0]] = frozenset((p, *self._place(args)) for p in paths)
        elif op == 402 and len(args) > 7 and args[0] in self.pics:
            self.pics[args[0]] = frozenset((p, *self._place(args)) for p, *_ in self.pics[args[0]])
        elif op == 401 and args:
            self.pics.pop(args[0], None)

    @staticmethod
    def _place(args: list[str]) -> list[float]:
        return [float(args[i] or 0) for i in (3, 5, 7)]

    def round_frame(self) -> int | None:
        """오른쪽에 뜬 동그란 초상화 틀의 왼쪽 끝. 오른쪽에 인물도 서 있거나 틀이 없으면 None."""
        frames = []
        for path, x, _scale, alpha in (v for variants in self.pics.values() for v in variants):
            if not alpha or not x:
                continue
            if _OP100_AVATAR_FRAME in path:
                if x >= 500:
                    frames.append(int(x))
            elif "立绘" in path and x > 0:
                return None
        return min(frames, default=None)

    def free(self) -> tuple[int | None, int | None]:
        """(왼쪽 인물의 오른쪽 끝, 오른쪽 인물 · 초상화 틀의 왼쪽 끝). 없으면 None."""
        left: list[int] = []
        right: list[int] = []
        for path, x, scale, alpha in (v for variants in self.pics.values() for v in variants):
            if not alpha or not x:
                continue
            if _OP100_AVATAR_FRAME in path:
                if x >= 500:
                    right.append(int(x))
            elif "立绘" in path:
                lo, hi = self.edges.get(portrait_id(path), (_OP100_PORTRAIT_FALLBACK, 0))
                if x > 0:
                    right.append(int(x + lo * scale / 100))
                elif hi:
                    left.append(int(x + hi * scale / 100))
        return max(left, default=None), min(right, default=None)


def _op100_keep_spaces(lines: list[str], source: str) -> str:
    """줄을 `\\n` 으로 이어요. 대사 기록 화면은 `\\n` 을 그냥 지워서 앞뒤 말이 붙으니, 띄어 쓴 자리였으면 줄 끝에 빈칸을 남겨요."""
    gaps: set[int] = set()
    n = 0
    for ch in source.replace("\\n", " "):
        if ch == " ":
            gaps.add(n)
        else:
            n += 1
    out, n = [], 0
    for i, line in enumerate(lines):
        n += len(line.replace(" ", ""))
        after = next((x for x in lines[i + 1 :] if x), "")
        out.append(line + " " if line and after and n in gaps and not line.endswith(" ") and not after.startswith(" ") else line)
    return "\\n".join(out)


def _op100_char_width(ch: str) -> int:
    if ch in ("\n", "\r"):
        return 0
    return 13 if ord(ch) < 128 else _OP100_ODD_WIDTH.get(ch, 26)


def _op100_line_width(line: str) -> int:
    cleaned = _OP100_CTRL_RE.sub("", line)
    return sum(_op100_char_width(ch) for ch in cleaned)


def _op100_tokenize(line: str) -> list[tuple[str, int, bool, bool]]:
    """단일 행을 (텍스트, 폭px, 제어코드여부, 공백여부) 단위로 분해합니다."""
    units: list[tuple[str, int, bool, bool]] = []
    pos = 0
    for m in _OP100_CTRL_RE.finditer(line):
        if m.start() > pos:
            for ch in line[pos : m.start()]:
                units.append((ch, _op100_char_width(ch), False, ch == " "))
        units.append((m.group(0), 0, True, False))
        pos = m.end()
    if pos < len(line):
        for ch in line[pos:]:
            units.append((ch, _op100_char_width(ch), False, ch == " "))
    return units


def _op100_flush_line(cur: list[tuple[str, int, bool, bool]]) -> str:
    # 행 끝 공백만 제거하고 제어코드는 절대 버리지 않음
    trimmed = list(cur)
    while trimmed and trimmed[-1][3]:
        trimmed.pop()
    return "".join(u[0] for u in trimmed)


def _op100_wrap_single_line(line: str, max_w: int) -> list[str]:
    if max_w <= 0 or _op100_line_width(line) <= max_w:
        return [line]
    units = _op100_tokenize(line)
    out: list[str] = []
    cur: list[tuple[str, int, bool, bool]] = []
    cur_w = 0
    i = 0
    n = len(units)
    while i < n:
        u = units[i]
        if u[3]:
            if cur:
                cur.append(u)
                cur_w += u[1]
            i += 1
            continue
        # 공백 전까지의 1어절(부착된 제어코드·닫는 문장부호 포함)을 한 덩어리로 수집
        j = i
        ww = 0
        while j < n and not units[j][3]:
            ww += units[j][1]
            j += 1
        word = units[i:j]
        if cur_w == 0 and ww <= max_w:
            cur.extend(word)
            cur_w += ww
        elif cur_w > 0 and cur_w + ww <= max_w:
            cur.extend(word)
            cur_w += ww
        elif cur_w > 0 and ww <= max_w:
            out.append(_op100_flush_line(cur))
            cur = list(word)
            cur_w = ww
        else:
            # 단일 어절이 max_w를 넘는 경우에만 글자 단위 폴백(제어코드·행두 금지 문장부호 보호)
            for wu in word:
                if (
                    cur_w > 0
                    and not wu[2]
                    and wu[1] > 0
                    and cur_w + wu[1] > max_w
                ):
                    if wu[0] in _OP100_NO_START and cur_w + wu[1] <= max_w + 13:
                        cur.append(wu)
                        cur_w += wu[1]
                        continue
                    out.append(_op100_flush_line(cur))
                    cur = []
                    cur_w = 0
                cur.append(wu)
                cur_w += wu[1]
        i = j
    if cur:
        flushed = _op100_flush_line(cur)
        if flushed or _OP100_CTRL_RE.search("".join(u[0] for u in cur)):
            out.append(flushed)
    return out or [line]


def _op100_wrap_balanced(line: str, max_w: int) -> list[str]:
    """줄 수는 그대로 두고, 끝줄에 한두 글자만 남지 않게 줄 길이를 고르게 나눕니다."""
    out = _op100_wrap_single_line(line, max_w)
    n = len(out)
    if n < 2:
        return out
    widths = [_op100_line_width(x) for x in out]
    if widths[-1] * 2 >= max(widths):
        return out
    lo, hi = max(1, sum(widths) // n), max_w  # hi 는 항상 n줄에 담기는 폭
    while lo < hi:
        mid = (lo + hi) // 2
        if len(_op100_wrap_single_line(line, mid)) <= n:
            hi = mid
        else:
            lo = mid + 1
    even = _op100_wrap_single_line(line, hi)
    # 어절 안에서 끊기면(띄어쓰기 없는 긴 말) 원래 나눈 대로 둡니다
    if len(even) != n or "".join(even).replace(" ", "") != "".join(out).replace(" ", ""):
        return out
    words = set(_OP100_CTRL_RE.sub("", line).split())
    if not all(w in words for x in even for w in _OP100_CTRL_RE.sub("", x).split()):
        return out
    return even


def _op100_wrap_under_frame(line: str, first: int, rest: int) -> list[str] | None:
    """동그란 초상화 틀은 첫 줄만 가려요. 첫 줄은 틀 앞에서, 다음 두 줄은 창 끝까지 써서 세 줄로 나눠요. 안 되면 None."""
    head, *tail = _op100_wrap_single_line(line, first)
    lines = [head, *_op100_wrap_balanced(" ".join(x.strip(" ") for x in tail), rest)] if tail else [head]
    same = " ".join(x.strip(" ") for x in lines).split() == line.split()
    return lines if same and len(lines) <= 3 and _op100_line_width(head) <= first else None


def _op100_can_reflow(parts: list[str]) -> bool:
    if len(parts) <= 1 or len(parts) > 3:
        return False
    for idx, p in enumerate(parts):
        if p == "":
            return False
        if idx > 0:
            ls = p.lstrip(" ")
            if ls.startswith(_OP100_NO_REFLOW_PREFIXES) or _OP100_NO_REFLOW_NUM_RE.match(ls):
                return False
    return True


def _op100_reflow_doc_lines(lines_in: list[str], max_w: int) -> list[str]:
    """전면 문서/녹취록(tx <= -100, ty <= 0)에서 문장 중간 강제 개행만 문단 단위로 합쳐 재줄바꿈합니다."""
    paragraphs: list[list[str]] = []
    for ln in lines_in:
        s = ln.strip(" ")
        if s == "":
            paragraphs.append([""])
            continue
        if not paragraphs or paragraphs[-1] == [""]:
            paragraphs.append([s])
            continue
        prev = paragraphs[-1][-1]
        prev_plain = _OP100_CTRL_RE.sub("", prev).rstrip(" ")
        cur_plain = _OP100_CTRL_RE.sub("", s).lstrip(" ")
        starts_new = (
            bool(_OP100_DOC_SPEAKER_RE.match(s))
            or cur_plain.startswith(_OP100_DOC_PARA_START)
            or bool(_OP100_NO_REFLOW_NUM_RE.match(cur_plain))
            or (bool(prev_plain) and prev_plain.endswith(_OP100_DOC_SENT_END))
        )
        if starts_new:
            paragraphs.append([s])
        else:
            paragraphs[-1].append(s)

    out: list[str] = []
    for para in paragraphs:
        if para == [""]:
            out.append("")
        else:
            joined = " ".join(para)
            out.extend(_op100_wrap_single_line(joined, max_w))
    return out or list(lines_in)


def _op100_two_wide_lines(lines_in: list[str]) -> list[str] | None:
    """해설 본문을 검은 띠 안의 고른 두 줄로 담습니다. 안 담기거나 합치면 안 되는 글이면 None."""
    if len(lines_in) > 1 and not _op100_can_reflow(lines_in):
        return None
    joined = " ".join(ln.strip(" ") for ln in lines_in if ln.strip(" ") != "")
    if len(_op100_wrap_single_line(joined, _OP100_BAND_MAX_W)) != 2:
        return None
    lo, hi = max(1, _op100_line_width(joined) // 2), _OP100_BAND_MAX_W
    while lo < hi:
        mid = (lo + hi) // 2
        if len(_op100_wrap_single_line(joined, mid)) <= 2:
            hi = mid
        else:
            lo = mid + 1
    out = _op100_wrap_single_line(joined, hi)
    # 어절 안에서 끊기면 쓰지 않습니다
    words = set(_OP100_CTRL_RE.sub("", joined).split())
    if len(out) != 2 or not all(w in words for x in out for w in _OP100_CTRL_RE.sub("", x).split()):
        return None
    return out


def _layout_op100(
    orig_spk: str,
    ko_text: str,
    args16: str,
    free: tuple[int | None, int | None] = (None, None),
    frame: int | None = None,
) -> tuple[str, str, bool, bool, bool, bool]:
    """번역된 op=100 대사의 줄바꿈과 args[16](tx, ty)을 보정합니다.

    free 는 `PortraitStage.free()` 예요. 말하는 대사는 원작이 정한 시작 자리에서 왼쪽으로 당기지 않고, 서 있는 인물 사이에만 놓아요.
    frame 은 `PortraitStage.round_frame()` 이에요.

    반환: (새 본문, 새 args16, wrapped, reflowed, tx_changed, ty_changed)
    """
    te = tx = ty = ne = nx = 0
    parts16: list[str] | None = None
    t_parts: list[str] | None = None
    if args16:
        parts16 = args16.split("|")
        if len(parts16) >= 6:
            cand_t = parts16[1].split(",")
            cand_n = parts16[5].split(",")
            if len(cand_t) == 3 and len(cand_n) == 3:
                try:
                    te, tx, ty = int(cand_t[0]), int(cand_t[1]), int(cand_t[2])
                    ne, nx = int(cand_n[0]), int(cand_n[1])
                    t_parts = cand_t
                except ValueError:
                    t_parts = None

    # 말미 실제 개행(0x0a/0x0d, 원문 3건 존재)은 그대로 분리·보존
    stripped_core = ko_text.rstrip("\r\n")
    trailing_nl = ko_text[len(stripped_core) :]
    lines_in = stripped_core.split("\\n")
    orig_lines = len(lines_in)
    orig_x0 = (_OP100_BASE_X + tx) if te else _OP100_BASE_X
    is_bottom = (te == 0) or (_OP100_BOTTOM_TY_MIN <= ty <= _OP100_BOTTOM_TY_MAX)
    is_nar = not orig_spk
    is_special_right = (te == 1) and (orig_x0 >= 540)
    is_special_left = (te == 1) and (tx < -130)
    # 인물이 말하는 창의 글 자리: 왼쪽 인물 옷자락 뒤 ~ 오른쪽 인물(초상화 틀) 앞
    left, right = free
    talk_x0 = max(orig_x0, left - _OP100_PORTRAIT_GAP) if left is not None else orig_x0
    talk_w = min(_OP100_LSPK_MAX_W, min(_OP100_BOX_RIGHT, right if right is not None else _OP100_BOX_RIGHT) - talk_x0)
    is_talk = not is_nar and not is_special_right and not is_special_left

    if is_talk:
        max_w = talk_w
    elif te == 0:
        max_w = _OP100_LSPK_MAX_W
    elif is_special_right:
        max_w = max(104, 940 - orig_x0)
    elif is_special_left:
        max_w = _OP100_LSPK_MAX_W if not is_nar else _OP100_NAR_MAX_W
    elif is_bottom:
        max_w = _OP100_NAR_MAX_W
    else:
        # ty < 340 또는 ty > 460 (화면 중앙 안내·주석 등)
        max_w = _OP100_NAR_MAX_W

    is_fullpage_doc = (te == 1) and is_nar and (tx <= -100) and (ty <= 0) and (orig_lines >= 6)
    if is_fullpage_doc:
        # 资料背景.png(x=120..840, 폭 720px) 기준 x0=140 -> 692px(우측 끝 832px)까지 안전 사용
        max_w = 692
    has_overflow = any(_op100_line_width(ln) > max_w for ln in lines_in)
    reflowed = False
    if has_overflow:
        if is_bottom and not is_special_right and not is_special_left and _op100_can_reflow(lines_in):
            joined = " ".join(ln.strip(" ") for ln in lines_in if ln.strip(" ") != "")
            lines_out = _op100_wrap_balanced(joined, max_w)
            under = None
            if is_talk and frame is not None and len(lines_out) > 3:
                under = _op100_wrap_under_frame(joined, frame + _OP100_AVATAR_SKIRT - talk_x0, _OP100_BOX_RIGHT - talk_x0)
            lines_out = under or lines_out
            reflowed = True
        elif is_fullpage_doc:
            lines_out = _op100_reflow_doc_lines(lines_in, max_w)
            reflowed = True
        else:
            lines_out = []
            for ln in lines_in:
                lines_out.extend(_op100_wrap_balanced(ln, max_w))
    else:
        lines_out = lines_in

    band_two_lines = False
    if (
        te == 1
        and is_nar
        and is_bottom
        and ty >= _OP100_BAND_TY_MIN
        and orig_lines <= 2
        and len(lines_out) >= 3
        and not is_special_right
        and not is_special_left
    ):
        wide = _op100_two_wide_lines(lines_in)
        if wide is not None:
            lines_out = wide
            reflowed = True
            band_two_lines = True

    new_text = _op100_keep_spaces(lines_out, stripped_core) + trailing_nl
    wrapped = new_text != ko_text
    new_lines = len(lines_out)
    max_line_w = max((_op100_line_width(ln) for ln in lines_out), default=0)

    new_tx = tx
    new_ty = ty
    if te == 0 and is_talk and (new_lines > 2 or talk_x0 != orig_x0):
        # 자리를 안 적은 대사는 엔진 기본(x=260, y=450 · 이름표 230, 365)에 놓여 세 줄째가 화면 밖으로 나가요. 같은 자리를 적어 주고 옮겨요
        te, ty = 1, 395
        parts16 = parts16 if t_parts is not None else "0,0|0,0,0|0,0,0|0,1,0|0,|1,230,365".split("|")
        t_parts = ["1", "0", "395"]
        new_ty = 368 if new_lines > 2 else ty
    if te == 1 and t_parts is not None and parts16 is not None:
        if is_bottom:
            if is_special_right or is_special_left:
                pass
            elif is_nar:
                new_tx = max(
                    (_OP100_CENTER_X - _OP100_BAND_MAX_W // 2 - _OP100_BASE_X) if band_two_lines else _OP100_NAR_MIN_TX,
                    min(_OP100_NAR_MAX_TX, round(_OP100_CENTER_X - _OP100_BASE_X - max_line_w / 2)),
                )
            else:
                new_tx = talk_x0 - _OP100_BASE_X

            if band_two_lines:
                new_ty = min(ty, _OP100_BAND_TWO_LINE_TY)
            elif new_lines > orig_lines:
                if new_lines >= 4:
                    # 4줄 이상 하단 장문은 하단(y=540) 초과 방지를 위해 ty=340(y0=395)으로 보정
                    new_ty = min(ty, 340)
                elif new_lines == 3:
                    shifted = ty - min(28, (new_lines - orig_lines) * 14)
                    # ty=405/425에서 3줄로 늘어난 경우 하단(y=540) 잘림 방지 (원작 3줄 기준 ty=355)
                    new_ty = max(_OP100_TY_FLOOR, min(shifted, 368 if is_talk else 365))  # 말하는 창은 이름표(y=422)와 안 닿게
                elif new_lines == 2 and ty > 405:
                    # 원작 2줄 기준 ty=405에 맞춤 (ty=425/435 하단 쏠림 완화)
                    new_ty = max(_OP100_TY_FLOOR, 405)
        else:
            # 비하단(ty < 340 또는 ty > 460): 기존 좌표 우선, 우측 경계(816) 또는 하단 경계(520) 초과 시 보정
            if not is_special_right and not is_special_left:
                if is_talk:
                    new_tx = talk_x0 - _OP100_BASE_X
                elif is_nar and (_OP100_BASE_X + tx + max_line_w > 816):
                    new_tx = max(_OP100_NAR_MIN_TX, min(tx, 816 - _OP100_BASE_X - max_line_w))
            if new_lines > orig_lines:
                orig_y_bot = 55 + ty + orig_lines * 32
                cur_y_bot = 55 + new_ty + new_lines * 32
                # 우측 특수 안내문(예: 관계도 복기 튜토리얼)은 하단 '返回' 버튼(y>=485) 침범도 방지
                y_limit = 485 if (is_special_right and orig_y_bot <= 485) else 525
                if cur_y_bot > y_limit:
                    new_ty = max(-40, new_ty - (cur_y_bot - y_limit))

    tx_changed = new_tx != tx
    ty_changed = new_ty != ty
    new_args16 = args16
    if (tx_changed or ty_changed) and parts16 is not None and t_parts is not None:
        new_parts16 = list(parts16)
        new_parts16[1] = f"{t_parts[0]},{new_tx},{new_ty}"
        new_args16 = "|".join(new_parts16)
    return new_text, new_args16, wrapped, reflowed, tx_changed, ty_changed


def apply_maps_to_orgdat(
    doc: OrgDat,
    speaker_map: dict[str, str],
    dlg_map: dict[str, str],
    ch_map: dict[str, str],
    dyn_map: dict[str, str],
    story_title: str = HEADER_TITLE_KO,
    name_mode: str = "pinyin",
    story_names: dict[str, str] | None = None,
    portrait_edges: dict[str, list[int]] | None = None,
) -> dict:
    if len(HEADER_TITLE_KO.encode("utf-8")) != 6:
        raise ValueError("HEADER_TITLE_KO는 정확히 6바이트여야 합니다.")
    doc.title = HEADER_TITLE_KO
    doc.story_title = story_title

    def map_speaker(name: str) -> str | None:
        if not name or not CTRL_RE.sub("", name).strip():
            return None
        return speaker_map.get(name)

    stats: Counter[str] = Counter()

    # 1) ChatProfiles 이름
    for prof in doc.system.chat_profiles:
        if prof.name:
            rep = map_speaker(prof.name)
            if rep is not None and rep != prof.name:
                prof.name = rep
                stats["chat_profile_applied"] += 1

    # 1-b) CustomUI Δ=0 안전 치환 (slot/op=215/var 정확 일치만)
    cu_stats = apply_custom_ui_same_len(doc, speaker_map, name_mode=name_mode)
    for k, v in cu_stats.items():
        stats[k] += v

    # 2) StoryBlock
    protected_dyn_vars = collect_path_t_var_ids(doc)
    for st in doc.stories:
        if CJK_RE.search(st.name):  # 저장 칸의 장소 이름. 엔진은 이야기를 번호로만 찾아서 이름은 바꿔도 돼요
            ko_name = (story_names or {}).get(story_name_id(st.name))
            stats["story_name_applied" if ko_name else "story_name_untranslated"] += 1
            st.name = ko_name or st.name
        stage = PortraitStage(portrait_edges or {})
        for ev in st.events:
            op, args = ev.opcode, ev.args
            stage.feed(op, args)
            if op == 100 and len(args) > 2:
                orig_spk = args[0]
                body = args[2]
                if body.strip() and CJK_RE.search(body):
                    did = dialogue_id(100, orig_spk, body)
                    if did in dlg_map:
                        ko_body = dlg_map[did]
                        orig_a16 = args[16] if len(args) > 16 else ""
                        new_body, new_a16, wrapped, reflowed, tx_chg, ty_chg = _layout_op100(
                            orig_spk, ko_body, orig_a16, stage.free(), stage.round_frame()
                        )
                        args[2] = new_body
                        if len(args) > 16 and new_a16 != orig_a16:
                            args[16] = new_a16
                        if wrapped:
                            stats["op100_wrapped"] += 1
                        if reflowed:
                            stats["op100_reflowed"] += 1
                        if tx_chg:
                            stats["op100_tx_adjusted"] += 1
                        if ty_chg:
                            stats["op100_ty_adjusted"] += 1
                        stats["dialogue_applied"] += 1
                    else:
                        stats["dialogue_untranslated"] += 1
                if orig_spk:
                    rep = map_speaker(orig_spk)
                    if rep is not None:
                        args[0] = rep
                        stats["speaker_applied"] += 1
            elif op == 221 and len(args) > 6:
                orig_snd = args[4]
                body = args[6]
                if body.strip() and not PATH_RE.search(body) and CJK_RE.search(body):
                    did = dialogue_id(221, orig_snd, body)
                    if did in dlg_map:
                        args[6] = dlg_map[did]
                        stats["chat_body_applied"] += 1
                    else:
                        stats["chat_body_untranslated"] += 1
                if orig_snd:
                    rep = map_speaker(orig_snd)
                    if rep is not None:
                        args[4] = rep
                        stats["chat_sender_applied"] += 1
            elif op == 101:
                for ai, a in enumerate(args):
                    if a in SYSTEM_SENTINELS or not CJK_RE.search(a):
                        continue
                    cid = choice_id(a)
                    if cid in ch_map:
                        args[ai] = ch_map[cid]
                        stats["choice_applied"] += 1
                    else:
                        stats["choice_untranslated"] += 1
            elif op == 1010:
                for ai in range(9, len(args), 2):
                    a = args[ai]
                    if a in SYSTEM_SENTINELS or not CJK_RE.search(a):
                        continue
                    cid = choice_id(a)
                    if cid in ch_map:
                        args[ai] = ch_map[cid]
                        stats["choice_applied"] += 1
                    else:
                        stats["choice_untranslated"] += 1
            elif op == 1011:
                for ai in range(7, len(args)):
                    a = args[ai]
                    if a in SYSTEM_SENTINELS or not CJK_RE.search(a):
                        continue
                    cid = choice_id(a)
                    if cid in ch_map:
                        args[ai] = ch_map[cid]
                        stats["choice_applied"] += 1
                    else:
                        stats["choice_untranslated"] += 1
            elif op == 215 and len(args) > 1:
                var_id = args[0]
                val = args[1]
                if var_id in protected_dyn_vars:
                    if val and val not in SYSTEM_SENTINELS and not PATH_RE.search(val) and CJK_RE.search(val):
                        stats["dyn_protected_path_var"] += 1
                elif val and val not in SYSTEM_SENTINELS and not PATH_RE.search(val) and CJK_RE.search(val):
                    vid = dyn_id(val)
                    if vid in dyn_map:
                        args[1] = dyn_map[vid]
                        stats["dyn_applied"] += 1
                    else:
                        stats["dyn_untranslated"] += 1

    return dict(stats)


def collect_font_overrides(font_dir: Path | None) -> dict[str, bytes]:
    """--font-dir에서 존재하는 비트맵 폰트(.xfi/.png) 6종을 Font/<파일명>으로 수집합니다."""
    if font_dir is None:
        return {}
    if not font_dir.is_dir():
        raise FileNotFoundError(f"폰트 폴더를 찾을 수 없습니다: {font_dir}")
    overrides: dict[str, bytes] = {}
    for fn in BITMAP_FONT_FILES:
        cand = font_dir / fn
        if cand.is_file():
            overrides[f"Font/{fn}"] = cand.read_bytes()
    return overrides


def collect_image_overrides(image_dir: Path | None) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """--image-dir에서 Graphics/... 및 선택적 manifest.json 매핑을 수집합니다."""
    if image_dir is None:
        return {}, {}
    if not image_dir.is_dir():
        raise FileNotFoundError(f"이미지 폴더를 찾을 수 없습니다: {image_dir}")
    logical: dict[str, bytes] = {}
    urls: dict[str, bytes] = {}

    gfx_root = image_dir if image_dir.name.lower() == "graphics" else (image_dir / "Graphics")
    if gfx_root.is_dir():
        for fp in sorted(gfx_root.rglob("*")):
            if fp.is_file():
                rel = fp.relative_to(gfx_root).as_posix()
                logical[f"Graphics/{rel}"] = fp.read_bytes()

    manifest_path = image_dir / "manifest.json"
    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))

        def add_pair(target: str, rel_file: str) -> None:
            fp = image_dir / Path(rel_file)
            if not fp.is_file():
                raise FileNotFoundError(f"이미지 manifest 대상 파일 누락: {fp}")
            raw = fp.read_bytes()
            if target.startswith("https://") or target.startswith("http://"):
                urls[target] = raw
            else:
                norm = target.replace("\\", "/").lstrip("/")
                logical[norm] = raw

        if isinstance(data, dict) and isinstance(data.get("files"), dict):
            for k, v in data["files"].items():
                add_pair(str(k), str(v))
        elif isinstance(data, dict):
            for k, v in data.items():
                if str(k).startswith("_") or k in ("schema_version", "version", "notes"):
                    continue
                add_pair(str(k), str(v))
        elif isinstance(data, list):
            for row in data:
                if isinstance(row, dict) and "file" in row and ("path" in row or "url" in row):
                    add_pair(str(row.get("path") or row["url"]), str(row["file"]))
    return logical, urls


def build_patched(
    backup_orig_dir: Path,
    out_dir: Path,
    speaker_map: dict[str, str],
    dlg_map: dict[str, str],
    ch_map: dict[str, str],
    dyn_map: dict[str, str],
    story_title: str = HEADER_TITLE_KO,
    include_text: bool = True,
    extra_logical_overrides: dict[str, bytes] | None = None,
    extra_url_overrides: dict[str, bytes] | None = None,
    fallback_src_dir: Path | None = None,
    name_mode: str = "pinyin",
    story_names: dict[str, str] | None = None,
    portrait_edges: dict[str, list[int]] | None = None,
) -> dict:
    logical: dict[str, bytes] = {}
    urls: dict[str, bytes] = dict(extra_url_overrides or {})
    if extra_logical_overrides:
        logical.update(extra_logical_overrides)

    old_gb_size: int | None = None
    new_gb_size: int | None = None
    old_crc_hex: str | None = None
    new_crc_hex: str | None = None
    mall_bin_applied = 0
    stats: dict = {}

    if include_text:
        game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, backup_orig_dir, fallback_dir=fallback_src_dir)
        doc = OrgDat.from_bytes(game_raw, verify_crc=True)
        old_crc = doc.stored_crc32

        stats = apply_maps_to_orgdat(
            doc, speaker_map, dlg_map, ch_map, dyn_map, story_title=story_title, name_mode=name_mode,
            story_names=story_names,
            portrait_edges=portrait_edges,
        )
        new_gb = doc.to_bytes()
        new_crc = doc.stored_crc32

        crc_at_4c = struct.unpack_from("<I", new_gb, 0x4C)[0]
        if crc_at_4c != new_crc:
            raise AssertionError(f"CRC32가 0x4c에 위치하지 않습니다: 0x{crc_at_4c:08x} != 0x{new_crc:08x}")
        logical[GAME_BIN_PATH] = new_gb
        mall_ov, mall_bin_applied = build_mall_bin_overrides(backup_orig_dir, fallback_src_dir=fallback_src_dir)
        logical.update(mall_ov)
        stats["mall_bin_applied"] = mall_bin_applied
        old_gb_size = len(game_raw)
        new_gb_size = len(new_gb)
        old_crc_hex = f"0x{old_crc:08x}"
        new_crc_hex = f"0x{new_crc:08x}"

    repack = repack_entries(
        src_dir=backup_orig_dir,
        out_dir=out_dir,
        logical_overrides=logical,
        url_overrides=urls,
        fallback_src_dir=fallback_src_dir,
        verify_after=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 2,
        "include_text": include_text,
        "header_title": HEADER_TITLE_KO if include_text else None,
        "story_title": story_title if include_text else None,
        "old_game_bin_size": old_gb_size,
        "new_game_bin_size": new_gb_size,
        "delta_bytes": (new_gb_size - old_gb_size) if (include_text and old_gb_size is not None and new_gb_size is not None) else 0,
        "old_crc32": old_crc_hex,
        "new_crc32": new_crc_hex,
        "crc32_offset": "0x4c" if include_text else None,
        "mall_bin_applied": mall_bin_applied,
        "extra_logical_keys": sorted((extra_logical_overrides or {}).keys()),
        "extra_url_count": len(extra_url_overrides or {}),
        "stats": stats,
        "repack": repack,
    }
    with (out_dir / "apply-report.json").open("w", encoding="utf-8", newline="") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return report


def _verify_output(backup_orig_dir: Path, out_dir: Path, report: dict) -> OrgDat:
    fm_entries, _, map_entries = load_index_and_map(out_dir, fallback_dir=backup_orig_dir)
    assert len(fm_entries) == 4838
    assert [(e.pack_idx, e.offset) for e in fm_entries] == sorted((e.pack_idx, e.offset) for e in fm_entries)
    d4 = resolve_data_file("data04.bin", out_dir, backup_orig_dir)
    d5 = resolve_data_file("data05.bin", out_dir, backup_orig_dir)
    check_pack_contiguity(fm_entries, 4, d4.stat().st_size)
    check_pack_contiguity(fm_entries, 5, d5.stat().st_size)
    assert len(map_entries) == 5617
    by_url = {e.url: e for e in fm_entries}
    for me in map_entries:
        assert by_url[shareres_url(me.hash_str)].size == me.size

    gb, fe, me = extract_logical_file(GAME_BIN_PATH, out_dir, fallback_dir=backup_orig_dir)
    assert len(gb) == report["new_game_bin_size"] == fe.size == me.size
    doc = OrgDat.from_bytes(gb, verify_crc=True)
    assert struct.unpack_from("<I", gb, 0x4C)[0] == doc.stored_crc32
    assert gb[0x42:0x48] == HEADER_TITLE_KO.encode("utf-8")
    assert len(doc.stories) == 512 and doc.total_events() == 462425
    # 시스템 마커 822건 보존 확인
    sent = sum(
        1
        for st in doc.stories
        for ev in st.events
        if ev.opcode in (1010, 1011)
        for a in ev.args
        if a in SYSTEM_SENTINELS
    )
    assert sent == 822, f"시스템 마커 수 변경됨: {sent}"
    # 경로 보간용 op=215 변수(족보 \t[125]=var 124, 赌大小 \t[180]=var 179) 원문 보존 확인
    zupu_vals = {
        ev.args[1]
        for st in doc.stories
        for ev in st.events
        if ev.opcode == 215 and len(ev.args) > 1 and ev.args[0] == "124"
    }
    assert zupu_vals == {"姓名", "八字", "物品"}, f"족보 경로 변수(var=124) 오염 감지: {zupu_vals}"
    dice_vals = {
        ev.args[1]
        for st in doc.stories
        for ev in st.events
        if ev.opcode == 215 and len(ev.args) > 1 and ev.args[0] == "179"
    }
    assert dice_vals == {"大", "小", "豹子"}, f"赌大小 경로 변수(var=179) 오염 감지: {dice_vals}"
    return doc


def run_self_test(work_dir: Path, backup_orig_dir: Path) -> int:
    # 멱등성을 위해 빈 번역 / 샘플 번역 출력 폴더를 분리 (build/ 아래, [a-z0-9-]+)
    empty_dir = work_dir / "build" / "self-test-empty"
    sample_dir = work_dir / "build" / "self-test-sample"

    # Pass 1: 빈 번역 (헤더 타이틀 '두칠' 6B + CustomUI 고정 Δ=0 11건)
    orig_gb_raw, _, _ = extract_logical_file(GAME_BIN_PATH, backup_orig_dir)
    orig_doc = OrgDat.from_bytes(orig_gb_raw, verify_crc=False)
    orig_cu = orig_doc.system.get_custom_ui_slice()
    orig_slots: list[bytes] = []
    _p = 0
    while _p < len(orig_cu):
        (_cl,) = struct.unpack_from("<I", orig_cu, _p)
        orig_slots.append(orig_cu[_p + 4 : _p + 4 + _cl])
        _p += 4 + _cl

    rep1 = build_patched(backup_orig_dir, empty_dir, {}, {}, {}, {}, story_title=HEADER_TITLE_KO)
    assert rep1["delta_bytes"] == 0, f"빈 번역 delta != 0: {rep1['delta_bytes']}"
    assert rep1["repack"]["written_files"] == ["data04.bin"]
    doc1 = _verify_output(backup_orig_dir, empty_dir, rep1)
    assert doc1.title == HEADER_TITLE_KO and doc1.story_title == HEADER_TITLE_KO
    assert rep1["stats"].get("dialogue_applied", 0) == 0
    assert rep1["stats"].get("custom_ui_applied", 0) == 12, rep1["stats"]
    assert rep1["stats"].get("custom_ui_fixed_applied", 0) == 12
    cu1 = doc1.system.get_custom_ui_slice()
    assert len(cu1) == len(orig_cu)
    assert "남은 행동 횟수:\\v[813]".encode("utf-8") in cu1
    assert "剩余行动次数：\\v[813]".encode("utf-8") not in cu1
    # var=64(slot 8)와 var=51(slot 10, 26) 슬롯 바이트 100% 무변경 검증
    slots1: list[bytes] = []
    _p = 0
    while _p < len(cu1):
        (_cl,) = struct.unpack_from("<I", cu1, _p)
        slots1.append(cu1[_p + 4 : _p + 4 + _cl])
        _p += 4 + _cl
    for protected_sid in (8, 10, 26):
        assert slots1[protected_sid] == orig_slots[protected_sid], f"보호 슬롯 {protected_sid} 변경됨!"
    assert rep1["mall_bin_applied"] == 7 and rep1["stats"]["mall_bin_applied"] == 7
    for lp, expected_sz, must_have, must_not in (
        ("Data/Mall.bin", 725, ("호감팩", MALL_DESC_KO), ("好感包",)),
        ("Data/MallNew.bin", 1170, ("호감팩", "작품상점", MALL_DESC_KO), ("好感包", "作品商城")),
        ("Data/MallLimite.bin", 1131, ("한정상품", "상품소개"), ("限时商品", "商品简介")),
    ):
        mb_new, _, _ = extract_logical_file(lp, empty_dir, fallback_dir=backup_orig_dir)
        assert len(mb_new) == expected_sz, f"{lp} 크기 변경됨: {len(mb_new)} != {expected_sz}"
        for tok in must_have:
            assert tok.encode("utf-8") in mb_new, f"{lp} 누락: {tok}"
        for tok in must_not:
            assert tok.encode("utf-8") not in mb_new, f"{lp} 잔여 원문: {tok}"
    print(
        f"[SELF-TEST 1/3 PASS] 빈 번역(타이틀 6B + CustomUI 12건 + Mall*.bin 7건 Δ=0): "
        f"delta={rep1['delta_bytes']:+d}B, crc@0x4c={rep1['new_crc32']}, "
        f"custom_ui={rep1['stats'].get('custom_ui_applied', 0)}, "
        f"mall_bin={rep1['mall_bin_applied']}, "
        f"files={rep1['repack']['written_files']}"
    )

    # Pass 2: 가짜 번역 5줄 + 화자 4(var=66 3건 포함) + 선택지 1 + 동적 문구 1 (길이 증가 검증)
    sample_dlg = {
        dialogue_id(100, "", "检测到您上周目的记忆备份——"): "지난 회차 기억 백업 감지 테스트——",
        dialogue_id(100, "你", "「暂时还没有想发的内容。」"): "「아직 올릴 내용이 없습니다. [테스트]」",
        dialogue_id(100, "你", "「暂时还没有要查看的内容。」"): "「아직 확인할 내용이 없습니다. [테스트]」",
        dialogue_id(100, "你", "「这篇已经全部看过了，还要重温一遍吗？」"): "「이 글은 이미 다 읽었습니다. 다시 볼까요?」",
        dialogue_id(221, "\\t[1]", "\\t[46]你好。"): "\\t[46]안녕하세요. [채팅 테스트]",
    }
    sample_spk = {
        "你": "나",
        "版主-砂砂": "운영자-사사",
        "\\t[1]": "무시되어야함",
        "铃铃铃": "링링링",
        "走仙人": "주선인",
        "蘑菇先生": "버섯 선생",  # '[ 버섯 선생 ]' 17B > '[ 蘑菇先生 ]' 16B -> 스킵 확인
    }
    sample_ch = {choice_id("继续剧情"): "스토리 계속 진행하기 [테스트]"}
    sample_dyn = {
        dyn_id("用户：未登录  UID：0000000"): "사용자：미로그인  UID：0000000 [테스트]",
        # 경로 보간 변수(var=124, 179)가 번역 맵에 있어도 절대 오염되지 않아야 함
        dyn_id("姓名"): "성명",
        dyn_id("八字"): "사주팔자",
        dyn_id("物品"): "물품",
        dyn_id("大"): "대",
        dyn_id("小"): "소",
        dyn_id("豹子"): "트리플",
    }

    rep2 = build_patched(
        backup_orig_dir,
        sample_dir,
        sample_spk,
        sample_dlg,
        sample_ch,
        sample_dyn,
        story_title="두칠 [테스트]",
    )
    assert rep2["delta_bytes"] > 0
    assert set(rep2["repack"]["written_files"]) == {"data04.bin", "filemap.bin", "data05.bin"}
    doc2 = _verify_output(backup_orig_dir, sample_dir, rep2)
    assert doc2.get_story_by_id(2).events[10].args[1] == "스토리 계속 진행하기 [테스트]"
    assert doc2.get_story_by_id(2).events[16].args[2] == "지난 회차 기억 백업 감지 테스트——"
    assert doc2.get_story_by_id(5).events[282].args[0] == "나"
    assert doc2.get_story_by_id(5).events[282].args[2] == "「아직 올릴 내용이 없습니다. [테스트]」"
    assert doc2.get_story_by_id(2).events[51].args[1] == "사용자：미로그인  UID：0000000 [테스트]"
    assert doc2.get_story_by_id(129).events[1182].args[1] == "姓名"
    assert doc2.get_story_by_id(129).events[1204].args[1] == "八字"
    assert doc2.get_story_by_id(129).events[1228].args[1] == "物品"
    assert doc2.get_story_by_id(364).events[86].args[1] == "小"
    assert doc2.get_story_by_id(364).events[89].args[1] == "大"
    assert doc2.get_story_by_id(364).events[91].args[1] == "豹子"
    assert doc2.get_story_by_id(7).events[29].args[4] == "\\t[1]"  # 제어코드 전용 화자 보존 확인
    assert doc2.get_story_by_id(7).events[29].args[6] == "\\t[46]안녕하세요. [채팅 테스트]"
    assert rep2["stats"].get("dialogue_applied", 0) >= 7  # 중복 포함
    assert rep2["stats"].get("chat_body_applied", 0) >= 1
    assert rep2["stats"].get("dyn_applied", 0) == 6
    assert rep2["stats"].get("dyn_protected_path_var", 0) == 93, rep2["stats"]
    assert rep2["stats"].get("custom_ui_applied", 0) == 14, rep2["stats"]
    assert rep2["stats"].get("custom_ui_bracket_applied", 0) == 2
    assert rep2["stats"].get("custom_ui_skipped_overflow", 0) == 0
    cu2 = doc2.system.get_custom_ui_slice()
    assert "[ 링링링 ]".encode("utf-8") in cu2
    assert "[ 주선인 ]".encode("utf-8") in cu2
    assert "[ 버섯선생 ]".encode("utf-8") in cu2
    assert "[ 蘑菇先生 ]".encode("utf-8") not in cu2
    print(
        f"[SELF-TEST 2/3 PASS] 샘플 번역(가변 길이 + CustomUI 14건): "
        f"delta={rep2['delta_bytes']:+d}B, crc@0x4c={rep2['new_crc32']}, "
        f"applied_dlg={rep2['stats'].get('dialogue_applied', 0)}, "
        f"applied_chat={rep2['stats'].get('chat_body_applied', 0)}, "
        f"applied_ch={rep2['stats'].get('choice_applied', 0)}, "
        f"applied_dyn={rep2['stats'].get('dyn_applied', 0)}, "
        f"applied_cu={rep2['stats'].get('custom_ui_applied', 0)} (skip_ovf={rep2['stats'].get('custom_ui_skipped_overflow', 0)}), "
        f"applied_spk={rep2['stats'].get('speaker_applied', 0)}, "
        f"applied_prof={rep2['stats'].get('chat_profile_applied', 0)}"
    )

    # Pass 3: 멀티팩 (Game.bin + Font/Fusion Pixel monospaced$18.xfi 가짜 크기 변동 + Map.bin 오프셋 시프트)
    mp_dir = work_dir / "build" / "self-test-multipack"
    font_key = "Font/Fusion Pixel monospaced$18.xfi"
    orig_xfi, _, _ = extract_logical_file(font_key, backup_orig_dir)
    # 10개 더미 글리프 레코드(10 * 14 = 140B) 추가
    dummy_pad = b"\x00" * 140
    fake_xfi = orig_xfi + dummy_pad
    rep3 = build_patched(
        backup_orig_dir,
        mp_dir,
        sample_spk,
        sample_dlg,
        sample_ch,
        sample_dyn,
        story_title="두칠 [테스트]",
        extra_logical_overrides={font_key: fake_xfi},
    )
    rp3 = rep3["repack"]
    assert set(rp3["written_files"]) == {"data04.bin", "data05.bin", "filemap.bin"}
    assert rp3["map_bin_updated"] is True
    assert rp3["map_bin_new_offset"] - rp3["map_bin_old_offset"] == 140, (
        f"Map.bin 오프셋 시프트 불일치: {rp3['map_bin_old_offset']} -> {rp3['map_bin_new_offset']}"
    )
    assert rp3["pack_changes"]["data05.bin"]["delta_bytes"] == 140
    _verify_output(backup_orig_dir, mp_dir, rep3)
    got_xfi, got_fe, got_me = extract_logical_file(font_key, mp_dir, fallback_dir=backup_orig_dir)
    assert got_xfi == fake_xfi and got_fe.size == len(fake_xfi) == got_me.size

    # 안전 가드 검증: 1) 크기 0 오버라이드 거부, 2) 같은 해시 서로 다른 바이트 충돌 거부
    zero_ok = False
    try:
        repack_entries(backup_orig_dir, mp_dir, logical_overrides={font_key: b""})
    except ValueError:
        zero_ok = True
    assert zero_ok, "크기 0 오버라이드가 차단되지 않았습니다."

    _, _, all_map = load_index_and_map(backup_orig_dir)
    seen_h: dict[str, str] = {}
    dup_pair: tuple[str, str] | None = None
    for me in all_map:
        if me.hash_str in seen_h:
            dup_pair = (seen_h[me.hash_str], me.path)
            break
        seen_h[me.hash_str] = me.path
    assert dup_pair is not None, "공유 해시 테스트 쌍을 찾지 못했습니다."
    conflict_ok = False
    try:
        repack_entries(
            backup_orig_dir,
            mp_dir,
            logical_overrides={dup_pair[0]: b"AAA", dup_pair[1]: b"BBB"},
        )
    except ValueError:
        conflict_ok = True
    assert conflict_ok, "공유 해시 충돌이 차단되지 않았습니다."

    print(
        f"[SELF-TEST 3/3 PASS] 멀티팩(Game.bin + .xfi +140B): "
        f"data04 delta={rp3['pack_changes']['data04.bin']['delta_bytes']:+d}B, "
        f"data05 delta={rp3['pack_changes']['data05.bin']['delta_bytes']:+d}B, "
        f"Map.bin offset {rp3['map_bin_old_offset']}->{rp3['map_bin_new_offset']} (+140B), "
        f"0B/해시충돌 가드 통과"
    )
    return 0


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 번역 결과 반영 및 팩 빌드")
    parser.add_argument("--backup-dir", type=Path, default=work / "backups" / "original")
    parser.add_argument("--done-dir", type=Path, default=work / "translations" / "done")
    parser.add_argument("--glossary", type=Path, default=work / "translations" / "glossary.json")
    parser.add_argument("--out-dir", type=Path, default=work / "build" / "patched")
    parser.add_argument("--story-title", type=str, default=HEADER_TITLE_KO)
    parser.add_argument("--font-dir", type=Path, default=None, help="교체할 비트맵 폰트(.xfi/.png) 폴더")
    parser.add_argument("--image-dir", type=Path, default=None, help="교체할 이미지(Graphics/ 또는 manifest.json) 폴더")
    parser.add_argument("--no-text", action="store_true", help="텍스트(Data/Game.bin) 수정 없이 폰트/이미지만 반영")
    parser.add_argument("--ensure-backup", action="store_true", help="--apply 시 미백업 data00~03.bin 자동 추가 백업")
    parser.add_argument("--game-dir", type=Path, default=None, help="스팀 게임 폴더 (--apply 또는 미백업 팩 읽기 시 필요)")
    parser.add_argument("--apply", action="store_true", help="주의: --game-dir에 실제 복사")
    parser.add_argument("--self-test", action="store_true", help="빈 번역/샘플/멀티팩 왕복 자체 검증 실행")
    args = parser.parse_args()

    if args.self_test:
        if args.apply:
            parser.error("--self-test와 --apply는 함께 쓸 수 없습니다.")
        return run_self_test(work, args.backup_dir)

    if args.apply and args.game_dir is None:
        parser.error("--apply에는 --game-dir가 필요합니다.")
    if args.apply:
        _verify_backup_manifest(args.backup_dir.parent)

    font_ov = collect_font_overrides(args.font_dir)
    img_logical_ov, img_url_ov = collect_image_overrides(args.image_dir)
    extra_logical: dict[str, bytes] = {}
    extra_logical.update(font_ov)
    for k, v in img_logical_ov.items():
        if k in extra_logical and extra_logical[k] != v:
            raise ValueError(f"폰트/이미지 오버라이드 경로 충돌: {k}")
        extra_logical[k] = v

    include_text = not args.no_text
    if not include_text and not extra_logical and not img_url_ov:
        parser.error("--no-text 모드에서는 --font-dir 또는 --image-dir에 적용할 파일이 있어야 합니다.")

    speaker_map: dict[str, str] = {}
    dlg_map: dict[str, str] = {}
    ch_map: dict[str, str] = {}
    dyn_map: dict[str, str] = {}
    if include_text:
        speaker_map = load_speaker_glossary(args.glossary)
        if not args.glossary.is_file():
            print("[INFO] glossary.json 없음 — 화자/프로필 치환을 건너뜁니다.")
        dlg_map, ch_map, dyn_map, n_files = load_all_done(args.done_dir)
        print(
            f"[LOAD] done={n_files}개 배치 (dlg={len(dlg_map)}, choice={len(ch_map)}, dyn={len(dyn_map)}), "
            f"speakers={len(speaker_map)}"
        )
    if font_ov or img_logical_ov or img_url_ov:
        print(f"[ASSETS] font={len(font_ov)}개, image_logical={len(img_logical_ov)}개, image_url={len(img_url_ov)}개")

    fallback_src = (args.game_dir / "Asset" / "data") if args.game_dir is not None else None
    report = build_patched(
        args.backup_dir,
        args.out_dir,
        speaker_map,
        dlg_map,
        ch_map,
        dyn_map,
        story_title=args.story_title,
        include_text=include_text,
        extra_logical_overrides=extra_logical,
        extra_url_overrides=img_url_ov,
        fallback_src_dir=fallback_src,
        story_names=load_story_names(args.glossary.parent, "pinyin"),
        portrait_edges=load_portrait_edges(args.glossary.parent),
    )
    if include_text:
        print(
            f"[BUILD] Game.bin={report['old_game_bin_size']}->{report['new_game_bin_size']} "
            f"(delta={report['delta_bytes']:+d}B), crc@0x4c={report['new_crc32']}, "
            f"files={report['repack']['written_files']}"
        )
    else:
        print(
            f"[BUILD --no-text] files={report['repack']['written_files']}, "
            f"map_offset={report['repack']['map_bin_old_offset']}->{report['repack']['map_bin_new_offset']}"
        )
    if args.apply:
        asset_data = args.game_dir / "Asset" / "data"
        if not (asset_data / "filemap.bin").is_file():
            raise FileNotFoundError(f"유효한 게임 폴더가 아닙니다: {args.game_dir}")
        written = report["repack"]["written_files"]
        manifest = json.loads((args.backup_dir.parent / "manifest.json").read_text(encoding="utf-8"))
        backed = {e["name"] for e in manifest["files"]}
        missing_bk = [fn for fn in written if fn not in backed]
        if missing_bk:
            if args.ensure_backup:
                added = ensure_backup(args.backup_dir.parent, args.game_dir, missing_bk)
                print(f"[BACKUP] 추가 백업 완료: {added}")
            else:
                raise RuntimeError(
                    f"백업되지 않은 파일({missing_bk})이 포함돼 있습니다. --ensure-backup을 함께 지정하세요."
                )
        for fn in written:
            _atomic_copy2(args.out_dir / fn, asset_data / fn)
            print(f"APPLIED: {fn} -> Asset/data/{fn}")
    else:
        print(f"[DRY-RUN] 스팀 폴더는 수정하지 않았습니다. 출력: {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
