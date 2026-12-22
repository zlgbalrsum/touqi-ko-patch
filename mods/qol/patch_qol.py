"""《두칠(頭七)》 Data/Game.bin (OrgDat) QoL(편의 기능) 패처.

`apply_translations.apply_maps_to_orgdat` 직후 메모리 상의 `OrgDat` 인스턴스에
안전하게 QoL 옵션을 적용합니다.

- QTE 제한시간 연장: `arg[5] == '限时条A.png'`인 진짜 QTE만 대상,
  포럼 자동재생(`arg[5] == ''`)과 반전 QTE(`st=510 ev=5906`)는 엄격히 제외.
- 화면 흔들기(`op=302`) / 플래시(`op=303`) 완화: `"off"` | `"soft"` | `"zero"`.
- 죽음(BE)/사망 플래그 선택지 10곳 경고 표식 추가 (중복 방지, 반전 QTE 전용 표식).
- 오장 퍼즐 이동 횟수(CustomUI 슬롯 31, `v[813]`/`0-based 812`) Δ=0 정확 2곳 치환 (`5 -> 9`).
- 정품 DLC 인증(`op=107 dlc@@...`) 및 업적 로직은 절대 건드리지 않습니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import struct
from typing import Any

QTE_BAR_IMAGE = "限时条A.png"
REVERSED_QTE_TARGET: tuple[int, int] = (510, 5906)
REVERSED_QTE_MARKERS: tuple[str, ...] = ("奔跑", "달리기")

# 원작에 （慎选）/（重要抉择） 표식이 없는 죽음(BE)/사망 플래그 선택지 10곳
CAUTION_TARGETS: tuple[tuple[int, int], ...] = (
    (30, 100),
    (39, 151),
    (139, 126),
    (211, 1180),
    (399, 988),
    (450, 1635),
    (501, 2975),
    (505, 795),
    (507, 69),
    (510, 5906),
)

CAUTION_SUFFIX = " [신중]"
REVERSED_QTE_CAUTION_SUFFIX = " [주의! 누르지 마세요]"

EXISTING_CAUTION_MARKERS: tuple[str, ...] = (
    "[신중]",
    "(신중",
    "（신중",
    "[주의",
    "(주의",
    "（慎选",
    "（重要抉择",
)

SYSTEM_SENTINELS: frozenset[str] = frozenset(
    {
        "ORGTIMEOVER|结束项",
        "ORGTEXT|2",
        "ORGTEXT|3",
    }
)

PUZZLE_SLOT_ID = 31
VALID_CALM_MODES: frozenset[str] = frozenset({"off", "soft", "zero"})

FLASH_RGB_SOFT_PRINCESS = "210,150,175"
FLASH_RGB_SOFT_DEFAULT = "120,105,115"
FLASH_RGB_ZERO = "18,16,20"

DEFAULT_QOL_OPTS: dict[str, Any] = {
    "timeout_mult": 1.0,
    "calm_events": "off",
    "caution_hints": False,
    "puzzle_moves": False,
    "theme": "dark",
}


def _pack_event_bytes(opcode: int, indent: int, args: list[str]) -> bytes:
    """`orgdat.Event.to_bytes()`와 바이트 단위로 동일한 이벤트 청크를 직렬화합니다."""
    parts = [struct.pack("<iiI", opcode, indent, len(args))]
    for arg in args:
        raw = arg.encode("utf-8")
        parts.append(struct.pack("<I", len(raw)))
        parts.append(raw)
    payload = b"".join(parts)
    return struct.pack("<I", len(payload)) + payload


# CustomUI 슬롯 31 (v[813], 0-based 812) 정확 2곳 Δ=0 바이트 시그니처
_PUZZLE_INIT_OLD = _pack_event_bytes(
    207, 0, ["812", "0", "0", "5", "[813：拼图剩余次数]=5", "0"]
)
_PUZZLE_INIT_NEW = _pack_event_bytes(
    207, 0, ["812", "0", "0", "9", "[813：拼图剩余次数]=9", "0"]
)
_PUZZLE_CHECK_OLD = _pack_event_bytes(
    200, 0, ["812", "0", "0", "5", "1", "数值：[813：拼图剩余次数] = 5"]
)
_PUZZLE_CHECK_NEW = _pack_event_bytes(
    200, 0, ["812", "0", "0", "9", "1", "数值：[813：拼图剩余次数] = 9"]
)
assert len(_PUZZLE_INIT_OLD) == len(_PUZZLE_INIT_NEW)
assert len(_PUZZLE_CHECK_OLD) == len(_PUZZLE_CHECK_NEW)


def _is_reversed_qte(story_id: int, ev_idx: int, ev: Any) -> bool:
    """st=510 ev=5906 반전 QTE('奔跑'/'달리기' 누르면 즉사)를 이중 검증합니다."""
    is_coord = (story_id, ev_idx) == REVERSED_QTE_TARGET
    is_struct = (
        ev.opcode == 1010
        and len(ev.args) >= 12
        and ev.args[0] == "ORGTEXT|2"
        and ev.args[5] == QTE_BAR_IMAGE
        and any(tok in ev.args[9] for tok in REVERSED_QTE_MARKERS)
    )
    if is_coord and not is_struct:
        raise ValueError(
            f"반전 QTE 대상(st={story_id} ev={ev_idx})의 이벤트 구조가 예상과 다릅니다: "
            f"op={ev.opcode}, args={ev.args[:12]!r}"
        )
    return is_coord and is_struct


def _apply_qte_timeout(doc: Any, timeout_mult: float) -> dict[str, int]:
    """진짜 QTE(arg[5] == '限时条A.png')의 제한시간만 안전하게 연장합니다."""
    if timeout_mult < 1.0:
        raise ValueError(f"timeout_mult는 1.0 이상이어야 합니다: {timeout_mult}")

    changed = 0
    excluded = 0
    skipped_non_qte = 0

    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode not in (1010, 1011) or len(ev.args) <= 5:
                continue
            if ev.args[5] != QTE_BAR_IMAGE:
                skipped_non_qte += 1
                continue
            if _is_reversed_qte(st.story_id, ei, ev):
                excluded += 1
                continue
            if timeout_mult == 1.0:
                continue
            raw_sec = ev.args[4]
            if not raw_sec.isdigit():
                raise ValueError(
                    f"QTE 제한시간(arg[4])이 정수가 아닙니다: st={st.story_id} ev={ei} arg4={raw_sec!r}"
                )
            orig_val = int(raw_sec)
            scaled = int(round(orig_val * timeout_mult))
            new_val = min(30, max(orig_val + 1, scaled))
            ev.args[4] = str(new_val)
            changed += 1

    return {
        "qte_changed": changed,
        "qte_excluded": excluded,
        "qte_skipped_non_qte": skipped_non_qte,
    }


def _apply_calm_events(doc: Any, mode: str, theme: str) -> dict[str, int]:
    """op=302(화면 흔들기)와 op=303(화면 플래시) 강도·지속시간을 완화합니다."""
    if mode not in VALID_CALM_MODES:
        raise ValueError(f"지원하지 않는 calm_events 모드입니다: {mode!r} (허용: off, soft, zero)")
    if mode == "off":
        return {
            "shake_processed": 0,
            "shake_modified": 0,
            "flash_processed": 0,
            "flash_modified": 0,
        }

    shake_processed = 0
    shake_modified = 0
    flash_processed = 0
    flash_modified = 0

    soft_flash_rgb = (
        FLASH_RGB_SOFT_PRINCESS if theme.strip().lower() == "princess" else FLASH_RGB_SOFT_DEFAULT
    )

    for st in doc.stories:
        for ei, ev in enumerate(st.events):
            if ev.opcode == 302 and len(ev.args) >= 5:
                shake_processed += 1
                before = list(ev.args)
                a0, a1, a2, a3 = ev.args[0], ev.args[1], ev.args[2], ev.args[3]
                if not (a0.lstrip("-").isdigit() and a3.lstrip("-").isdigit()):
                    raise ValueError(
                        f"op=302 인자 형식이 예상과 다릅니다: st={st.story_id} ev={ei} args={ev.args!r}"
                    )
                if mode == "soft":
                    new_power = 1 if int(a0) > 1 else int(a0)
                    new_frames = 30 if int(a3) > 60 else int(a3)
                    ev.args[0] = str(new_power)
                    ev.args[3] = str(new_frames)
                    if a2 == "1":
                        ev.args[4] = f"{ev.args[0]},{a1},循环"
                    else:
                        ev.args[4] = f"{ev.args[0]},{a1},@{ev.args[3]}"
                else:  # zero
                    # 원본 Game.bin에서도 arg[2]='0', arg[3]='0' 정지 이벤트가 8건 사용되어 안전함
                    ev.args[0] = "0"
                    ev.args[2] = "0"
                    ev.args[3] = "0"
                    ev.args[4] = f"0,{a1},@0"
                if ev.args != before:
                    shake_modified += 1

            elif ev.opcode == 303 and len(ev.args) >= 3:
                flash_processed += 1
                before = list(ev.args)
                frames_str = ev.args[1]
                if not frames_str.lstrip("-").isdigit():
                    raise ValueError(
                        f"op=303 지속프레임 형식이 예상과 다릅니다: st={st.story_id} ev={ei} args={ev.args!r}"
                    )
                orig_frames = int(frames_str)
                if mode == "soft":
                    new_rgb = soft_flash_rgb
                    new_frames = min(10, max(1, orig_frames // 2))
                else:  # zero (원본에 0프레임 플래시가 없어 0 나눗셈 방지용 최소 안전값 '1' + 무해 어두운 RGB)
                    new_rgb = FLASH_RGB_ZERO
                    new_frames = 1
                ev.args[0] = new_rgb
                ev.args[1] = str(new_frames)
                ev.args[2] = f"({new_rgb}),@{new_frames}"
                if ev.args != before:
                    flash_modified += 1

    return {
        "shake_processed": shake_processed,
        "shake_modified": shake_modified,
        "flash_processed": flash_processed,
        "flash_modified": flash_modified,
    }


def _choice_arg_indices(ev: Any) -> list[int]:
    if ev.opcode == 101:
        return list(range(len(ev.args)))
    if ev.opcode == 1010:
        return list(range(9, len(ev.args), 2))
    if ev.opcode == 1011:
        return list(range(7, len(ev.args)))
    raise ValueError(f"선택지 경고 대상이 선택지 opcode가 아닙니다: op={ev.opcode}")


def _apply_caution_hints(doc: Any) -> dict[str, int]:
    """죽음(BE)/사망 플래그 선택지 10곳에 중복 없이 경고 표식을 덧붙입니다."""
    events_checked = 0
    events_tagged = 0
    choices_tagged = 0
    choices_skipped_existing = 0

    for sid, ei in CAUTION_TARGETS:
        story = doc.get_story_by_id(sid)
        if not (0 <= ei < len(story.events)):
            raise IndexError(f"경고 대상 이벤트 인덱스 초과: st={sid} ev={ei}")
        ev = story.events[ei]
        events_checked += 1
        suffix = REVERSED_QTE_CAUTION_SUFFIX if (sid, ei) == REVERSED_QTE_TARGET else CAUTION_SUFFIX

        event_changed = False
        for ai in _choice_arg_indices(ev):
            text = ev.args[ai]
            if not text or not text.strip():
                continue
            if text in SYSTEM_SENTINELS or text.startswith(("ORGTIMEOVER|", "ORGTEXT|")):
                continue
            if any(marker in text for marker in EXISTING_CAUTION_MARKERS):
                choices_skipped_existing += 1
                continue
            ev.args[ai] = text + suffix
            choices_tagged += 1
            event_changed = True

        if event_changed:
            events_tagged += 1

    return {
        "caution_events_checked": events_checked,
        "caution_events_tagged": events_tagged,
        "caution_choices_tagged": choices_tagged,
        "caution_choices_skipped_existing": choices_skipped_existing,
    }


def _apply_puzzle_moves(doc: Any) -> dict[str, int]:
    """CustomUI 슬롯 31(v[813], 0-based 812)의 퍼즐 이동 횟수 2곳을 Δ=0으로 '5'->'9' 치환합니다."""
    raw = doc.system.buttons_and_custom_ui_raw
    cu_start, cu_end = doc.system.custom_ui_range
    cu_slice = raw[cu_start:cu_end]

    slots: list[bytes] = []
    pos = 0
    while pos < len(cu_slice):
        if pos + 4 > len(cu_slice):
            raise ValueError("CustomUI 슬롯 길이 헤더를 읽을 수 없습니다.")
        (clen,) = struct.unpack_from("<I", cu_slice, pos)
        end = pos + 4 + clen
        if end > len(cu_slice):
            raise ValueError(f"CustomUI 슬롯 범위 초과: pos={pos}, len={clen}")
        slots.append(cu_slice[pos + 4 : end])
        pos = end
    if pos != len(cu_slice):
        raise ValueError(f"CustomUI 슬롯 경계 불일치: {pos} != {len(cu_slice)}")
    if PUZZLE_SLOT_ID >= len(slots):
        raise IndexError(f"CustomUI 슬롯 {PUZZLE_SLOT_ID}을(를) 찾을 수 없습니다(총 {len(slots)}개).")

    slot31 = slots[PUZZLE_SLOT_ID]
    orig_len = len(slot31)

    c_init = slot31.count(_PUZZLE_INIT_OLD)
    c_check = slot31.count(_PUZZLE_CHECK_OLD)
    if c_init != 1 or c_check != 1:
        raise ValueError(
            "CustomUI 슬롯 31 퍼즐 횟수 바이트 시그니처가 정확히 2곳 매치되지 않았습니다 "
            f"(초기화={c_init}건, 초기상태체크={c_check}건; 예상: 각 1건)."
        )

    new_slot31 = slot31.replace(_PUZZLE_INIT_OLD, _PUZZLE_INIT_NEW, 1).replace(
        _PUZZLE_CHECK_OLD, _PUZZLE_CHECK_NEW, 1
    )
    if len(new_slot31) != orig_len:
        raise AssertionError(
            f"CustomUI 슬롯 31 바이트 길이 Δ=0 위반: {orig_len} -> {len(new_slot31)}"
        )

    slots[PUZZLE_SLOT_ID] = new_slot31
    new_cu_slice = b"".join(struct.pack("<I", len(s)) + s for s in slots)
    if len(new_cu_slice) != len(cu_slice):
        raise AssertionError(
            f"CustomUI 전체 바이트 길이 Δ=0 위반: {len(cu_slice)} -> {len(new_cu_slice)}"
        )

    doc.system.buttons_and_custom_ui_raw = raw[:cu_start] + new_cu_slice + raw[cu_end:]
    return {
        "puzzle_moves_replaced": 2,
        "puzzle_slot31_len": orig_len,
        "puzzle_slot31_delta": len(new_slot31) - orig_len,
    }


def apply_qol_to_orgdat(doc: Any, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """메모리 상의 `OrgDat` 인스턴스에 선택된 QoL 옵션을 적용하고 리포트를 반환합니다.

    지원 옵션 (`opts`):
      - `timeout_mult` (float, 기본 1.0): `1.0` 초과 시 진짜 QTE(`限时条A.png`) 제한시간 연장
      - `calm_events` (`"off"` | `"soft"` | `"zero"`, 기본 `"off"`): 흔들림/플래시 완화
      - `caution_hints` (bool, 기본 False): BE/사망 플래그 10곳 경고 표식 추가
      - `puzzle_moves` (bool, 기본 False): 오장 퍼즐 이동 횟수 5 -> 9 (CustomUI 슬롯 31 Δ=0)
      - `theme` (str, 기본 `"dark"`): `"princess"`일 때 soft 플래시를 로즈 핑크로 조정
    """
    cfg = dict(DEFAULT_QOL_OPTS)
    if opts:
        cfg.update(opts)

    timeout_mult = float(cfg.get("timeout_mult", 1.0))
    calm_events = str(cfg.get("calm_events", "off") or "off").strip().lower()
    caution_hints = bool(cfg.get("caution_hints", False))
    puzzle_moves = bool(cfg.get("puzzle_moves", False))
    theme = str(cfg.get("theme", "dark") or "dark").strip().lower()

    report: dict[str, Any] = {
        "opts": {
            "timeout_mult": timeout_mult,
            "calm_events": calm_events,
            "caution_hints": caution_hints,
            "puzzle_moves": puzzle_moves,
            "theme": theme,
        }
    }

    report.update(_apply_qte_timeout(doc, timeout_mult))
    report.update(_apply_calm_events(doc, calm_events, theme))

    if caution_hints:
        report.update(_apply_caution_hints(doc))
    else:
        report.update(
            {
                "caution_events_checked": 0,
                "caution_events_tagged": 0,
                "caution_choices_tagged": 0,
                "caution_choices_skipped_existing": 0,
            }
        )

    if puzzle_moves:
        report.update(_apply_puzzle_moves(doc))
    else:
        report.update(
            {
                "puzzle_moves_replaced": 0,
                "puzzle_slot31_len": 0,
                "puzzle_slot31_delta": 0,
            }
        )

    return report
