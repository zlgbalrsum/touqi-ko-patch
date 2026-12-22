"""1차 번역 대상 텍스트 · 용어집 후보 · 이미지 인벤토리 추출 도구.

백업본(backups/original)에서 Data/Game.bin과 Map.bin을 읽어 extract/ 폴더에 저장합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

from orgdat import OrgDat
from pack import (
    GAME_BIN_PATH,
    default_work_dir,
    extract_logical_file,
    load_index_and_map,
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PATH_RE = re.compile(
    r"^(?:Background|Half|Other|UI|Button|Face|BGM|BGS|SE|Voice|Chat|Oafs|System)[\\/]"
    r"|(?:\.(?:png|jpg|jpeg|mp3|ogg|wav|oaf2|gif|mp4))$",
    re.I,
)
# \n[숫자]만 제어코드로 인정하고, \n[중국어]는 줄바꿈(\n) + 일반 대괄호 인용문으로 분리
CTRL_RE = re.compile(r"\\(?:[a-mo-zA-MO-Z][a-zA-Z]*\[[^\]]*\]|[nN]\[\d+\]|[nN])")
SYSTEM_SENTINELS = {"ORGTIMEOVER|结束项"}


def _write_json(path: Path, obj: object) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _unique_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _scan_custom_ui_events(cu_bytes: bytes) -> list[tuple[int, list[str]]]:
    """SystemBlock CustomUI 원시 슬롯 영역에서 유효한 이벤트(op=100/101/200/215/217/221)를 스캔합니다."""
    found: list[tuple[int, list[str]]] = []
    seen_pos: set[int] = set()
    n = len(cu_bytes)
    for op in (100, 101, 200, 215, 217, 221):
        pat = struct.pack("<I", op)
        idx = 4
        while True:
            idx = cu_bytes.find(pat, idx)
            if idx == -1 or idx + 12 > n:
                break
            if idx in seen_pos:
                idx += 1
                continue
            elen = struct.unpack_from("<I", cu_bytes, idx - 4)[0]
            indent = struct.unpack_from("<I", cu_bytes, idx + 4)[0]
            argc = struct.unpack_from("<I", cu_bytes, idx + 8)[0]
            if 0 <= indent < 30 and 1 <= argc <= 40 and 12 <= elen <= 50000 and idx + elen <= n:
                q = idx + 12
                args: list[str] = []
                ok = True
                for _ in range(argc):
                    if q + 4 > idx + elen:
                        ok = False
                        break
                    sln = struct.unpack_from("<I", cu_bytes, q)[0]
                    q += 4
                    if q + sln > idx + elen:
                        ok = False
                        break
                    try:
                        args.append(cu_bytes[q : q + sln].decode("utf-8", errors="strict"))
                    except UnicodeDecodeError:
                        ok = False
                        break
                    q += sln
                if ok and q == idx + elen:
                    seen_pos.add(idx)
                    found.append((op, args))
                    idx = q + 4
                    continue
            idx += 1
    return found


def _build_image_inventory(fm_entries, map_entries) -> dict:
    groups = [
        "Graphics/Button",
        "Graphics/UI",
        "Graphics/Chat",
        "Graphics/System",
        "Graphics/Other",
        "Graphics/Background",
        "Graphics/Half",
        "Graphics/Face",
    ]
    map_summary: dict[str, dict] = {}
    for grp in groups:
        prefix = grp + "/"
        items = [me for me in map_entries if me.path.startswith(prefix)]
        uniq: dict[str, int] = {}
        for me in items:
            uniq[me.hash_str] = me.size
        map_summary[grp] = {
            "entries": len(items),
            "unique_files": len(uniq),
            "logical_bytes": sum(me.size for me in items),
            "unique_bytes": sum(uniq.values()),
        }

    other_subs: dict[str, dict] = {}
    for me in map_entries:
        if not me.path.startswith("Graphics/Other/"):
            continue
        rel = me.path[len("Graphics/Other/") :]
        sub = rel.split("/", 1)[0] if "/" in rel else "(root)"
        slot = other_subs.setdefault(sub, {"entries": 0, "_uniq": {}})
        slot["entries"] += 1
        slot["_uniq"][me.hash_str] = me.size
    other_sub_list = []
    for sub, info in sorted(other_subs.items(), key=lambda kv: (-len(kv[1]["_uniq"]), kv[0])):
        other_sub_list.append(
            {
                "folder": sub,
                "entries": info["entries"],
                "unique_files": len(info["_uniq"]),
                "unique_bytes": sum(info["_uniq"].values()),
            }
        )

    hf_subs: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    hf_total_files = 0
    hf_total_bytes = 0
    marker = "/website/hfplayer/v3/bin/res/"
    for fe in fm_entries:
        if marker not in fe.url:
            continue
        rel = fe.url.split(marker, 1)[1]
        sub = rel.split("/", 1)[0] if "/" in rel else "(root)"
        hf_subs[sub][0] += 1
        hf_subs[sub][1] += fe.size
        hf_total_files += 1
        hf_total_bytes += fe.size
    hf_list = [
        {"folder": k, "files": v[0], "bytes": v[1]}
        for k, v in sorted(hf_subs.items(), key=lambda kv: (-kv[1][0], kv[0]))
    ]

    return {
        "schema_version": 1,
        "map_graphics_groups": map_summary,
        "graphics_other_subfolders": other_sub_list,
        "hfplayer_v3_res": {
            "total_files": hf_total_files,
            "total_bytes": hf_total_bytes,
            "subfolders": hf_list,
        },
    }


def extract_all(src_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    fm_entries, _, map_entries = load_index_and_map(src_dir)
    game_bytes, _, _ = extract_logical_file(GAME_BIN_PATH, src_dir)
    doc = OrgDat.from_bytes(game_bytes, verify_crc=True)

    # 조건식 실제 피연산자 vs 에디터 주석 수집 (StoryBlock + CustomUI)
    cond_operands: list[str] = []
    cond_comments: list[str] = []
    for st in doc.stories:
        for ev in st.events:
            op, args = ev.opcode, ev.args
            if op == 200:
                cond_operands.extend(args[:5])
                if len(args) > 5:
                    cond_comments.append(args[5])
            elif op == 217:
                if len(args) > 2:
                    cond_comments.append(args[2])
                cond_operands.extend(args[:2])
                if len(args) > 3:
                    cond_operands.append(args[3])
                for a in args[4:]:
                    if "&&" in a:
                        head, tail = a.split("&&", 1)
                        cond_operands.append(head)
                        cond_comments.append(tail)
                    else:
                        cond_operands.append(a)
            elif op == 211:
                cond_comments.extend(args)
            elif op == 204:
                # 204는 클릭 버튼/핫스팟 목록 (btn_id,x,y,var_id,op,val,type,flag,에디터설명)
                for a in args:
                    parts = a.split(",", 8)
                    if len(parts) > 3:
                        cond_operands.extend(parts[3 : min(8, len(parts))])
                    if len(parts) == 9 and parts[8]:
                        cond_comments.append(parts[8])
            elif op == 1010:
                for ai in range(10, len(args), 2):
                    cond_comments.append(args[ai])

    cu_events = _scan_custom_ui_events(doc.system.get_custom_ui_slice())
    cu_non_ime: Counter[str] = Counter()
    cu_ime_single_cjk = 0
    for op, args in cu_events:
        if op == 200:
            cond_operands.extend(args[:5])
            if len(args) > 5:
                cond_comments.append(args[5])
        elif op == 217:
            for a in args[4:]:
                head = a.split("&&", 1)[0]
                cond_operands.append(head)
        elif op == 215 and len(args) > 1:
            val = args[1]
            if CJK_RE.search(val) and not PATH_RE.search(val):
                if len(val) == 1:
                    cu_ime_single_cjk += 1
                else:
                    cu_non_ime[val] += 1

    # 메인 추출
    stories_out: list[dict] = []
    speaker_op100: Counter[str] = Counter()
    speaker_op221: Counter[str] = Counter()
    speaker_prof: Counter[str] = Counter()
    for prof in doc.system.chat_profiles:
        if prof.name:
            speaker_prof[prof.name] += 1

    choice_counts: Counter[str] = Counter()
    choice_ops: dict[str, set[int]] = defaultdict(set)
    dyn_counts: Counter[str] = Counter()
    dyn_var_ids: dict[str, set[str]] = defaultdict(set)
    excluded_path_215 = 0
    excluded_path_221 = 0
    excluded_sentinels = 0
    skipped_non_cjk_rows = 0

    cat_rows: Counter[str] = Counter()
    cat_cjk: Counter[str] = Counter()
    unique_texts: set[str] = set()
    total_bytes = 0
    seq_id = 0

    jsonl_path = out_dir / "strings.jsonl"
    with jsonl_path.open("w", encoding="utf-8", newline="") as jf:

        def emit(story_id: int, ei: int, op: int, ai: int, cat: str, text: str) -> None:
            nonlocal seq_id, total_bytes
            ctrls = CTRL_RE.findall(text)
            cjk_n = len(CJK_RE.findall(text))
            blen = len(text.encode("utf-8"))
            rec = {
                "id": seq_id,
                "story_id": story_id,
                "event_index": ei,
                "opcode": op,
                "arg_index": ai,
                "category": cat,
                "text": text,
                "byte_len": blen,
                "cjk_chars": cjk_n,
                "control_codes": ctrls,
                "unique_key": _unique_key(text),
            }
            jf.write(json.dumps(rec, ensure_ascii=False))
            jf.write("\n")
            seq_id += 1
            cat_rows[cat] += 1
            cat_cjk[cat] += cjk_n
            unique_texts.add(text)
            total_bytes += blen

        for idx, st in enumerate(doc.stories):
            d_rows = 0
            c_rows = 0
            ch_rows = 0
            st_cjk = 0
            for ei, ev in enumerate(st.events):
                op, args = ev.opcode, ev.args
                if op == 100:
                    if len(args) > 0 and args[0]:
                        speaker_op100[args[0]] += 1
                        if CJK_RE.search(args[0]):
                            emit(st.story_id, ei, op, 0, "speaker", args[0])
                        else:
                            skipped_non_cjk_rows += 1
                    if len(args) > 2 and args[2].strip():
                        if CJK_RE.search(args[2]):
                            emit(st.story_id, ei, op, 2, "dialogue", args[2])
                            d_rows += 1
                            st_cjk += len(CJK_RE.findall(args[2]))
                        else:
                            skipped_non_cjk_rows += 1
                elif op == 221:
                    if len(args) > 4 and args[4]:
                        speaker_op221[args[4]] += 1
                        if CJK_RE.search(args[4]):
                            emit(st.story_id, ei, op, 4, "chat_sender", args[4])
                        else:
                            skipped_non_cjk_rows += 1
                    if len(args) > 6 and args[6].strip():
                        if PATH_RE.search(args[6]):
                            excluded_path_221 += 1
                        elif CJK_RE.search(args[6]):
                            emit(st.story_id, ei, op, 6, "chat_body", args[6])
                            c_rows += 1
                            st_cjk += len(CJK_RE.findall(args[6]))
                        else:
                            skipped_non_cjk_rows += 1
                elif op == 101:
                    for ai, a in enumerate(args):
                        if not a.strip():
                            continue
                        if a in SYSTEM_SENTINELS:
                            excluded_sentinels += 1
                        elif CJK_RE.search(a):
                            emit(st.story_id, ei, op, ai, "choice", a)
                            choice_counts[a] += 1
                            choice_ops[a].add(op)
                            ch_rows += 1
                        else:
                            skipped_non_cjk_rows += 1
                elif op == 1010:
                    for ai in range(9, len(args), 2):
                        a = args[ai]
                        if not a.strip():
                            continue
                        if a in SYSTEM_SENTINELS:
                            excluded_sentinels += 1
                        elif CJK_RE.search(a):
                            emit(st.story_id, ei, op, ai, "choice_adv", a)
                            choice_counts[a] += 1
                            choice_ops[a].add(op)
                            ch_rows += 1
                elif op == 1011:
                    for ai in range(7, len(args)):
                        a = args[ai]
                        if not a.strip():
                            continue
                        if a in SYSTEM_SENTINELS:
                            excluded_sentinels += 1
                        elif CJK_RE.search(a):
                            emit(st.story_id, ei, op, ai, "choice_img", a)
                            choice_counts[a] += 1
                            choice_ops[a].add(op)
                            ch_rows += 1
                elif op == 215 and len(args) > 1:
                    val = args[1]
                    if not val:
                        continue
                    if PATH_RE.search(val):
                        excluded_path_215 += 1
                    elif CJK_RE.search(val):
                        emit(st.story_id, ei, op, 1, "dynamic_str", val)
                        dyn_counts[val] += 1
                        dyn_var_ids[val].add(args[0])
            stories_out.append(
                {
                    "index": idx,
                    "story_id": st.story_id,
                    "name": st.name,
                    "event_count": len(st.events),
                    "dialogue_rows": d_rows,
                    "chat_rows": c_rows,
                    "choice_rows": ch_rows,
                    "cjk_chars": st_cjk,
                }
            )

    # 동적 문자열 조건식 비교 여부 판정
    dyn_items: list[dict] = []
    operand_hit_unique = 0
    comment_hit_unique = 0
    # 문자열 변수 값의 비-공백 원문이 실제 피연산자에 등장하는지 확인
    cond_operands_nonempty = [c for c in cond_operands if c and not c.isdigit()]
    cond_comments_nonempty = [c for c in cond_comments if c]
    for text, cnt in dyn_counts.most_common():
        op_hit = sum(1 for c in cond_operands_nonempty if text in c)
        cm_hit = sum(1 for c in cond_comments_nonempty if text in c)
        if op_hit:
            operand_hit_unique += 1
        if cm_hit:
            comment_hit_unique += 1
        dyn_items.append(
            {
                "text": text,
                "count": cnt,
                "var_ids": sorted(dyn_var_ids[text], key=lambda v: int(v) if v.isdigit() else 99999),
                "cjk_chars": len(CJK_RE.findall(text)),
                "control_codes": CTRL_RE.findall(text),
                "used_in_condition_operand": op_hit > 0,
                "condition_operand_hits": op_hit,
                "mentioned_in_editor_comment": cm_hit > 0,
                "editor_comment_hits": cm_hit,
            }
        )

    # 화자 통합 목록
    all_speakers = set(speaker_op100) | set(speaker_op221) | set(speaker_prof)
    speaker_items: list[dict] = []
    for name in all_speakers:
        c100 = speaker_op100[name]
        c221 = speaker_op221[name]
        cprof = speaker_prof[name]
        total = c100 + c221
        stripped = CTRL_RE.sub("", name).strip()
        speaker_items.append(
            {
                "text": name,
                "total_count": total,
                "op100_count": c100,
                "op221_count": c221,
                "profile_count": cprof,
                "has_cjk": bool(CJK_RE.search(name)),
                "is_control_only": len(stripped) == 0,
            }
        )
    speaker_items.sort(key=lambda x: (-x["total_count"], -x["profile_count"], x["text"]))

    choice_items = [
        {
            "text": text,
            "count": cnt,
            "opcodes": sorted(choice_ops[text]),
            "cjk_chars": len(CJK_RE.findall(text)),
            "control_codes": CTRL_RE.findall(text),
        }
        for text, cnt in choice_counts.most_common()
    ]

    summary = {
        "schema_version": 1,
        "total_stories": len(doc.stories),
        "total_events": doc.total_events(),
        "emitted_rows": seq_id,
        "unique_texts": len(unique_texts),
        "total_cjk_chars": sum(cat_cjk.values()),
        "unique_cjk_chars": sum(len(CJK_RE.findall(t)) for t in unique_texts),
        "total_utf8_bytes": total_bytes,
        "category_rows": dict(cat_rows),
        "category_cjk": dict(cat_cjk),
        "excluded": {
            "op215_path_rows": excluded_path_215,
            "op221_path_rows": excluded_path_221,
            "system_sentinels": excluded_sentinels,
            "skipped_non_cjk_rows": skipped_non_cjk_rows,
        },
    }

    _write_json(out_dir / "stories.json", {"summary": summary, "stories": stories_out})
    _write_json(
        out_dir / "speakers.json",
        {
            "schema_version": 1,
            "total_unique": len(speaker_items),
            "speakers": speaker_items,
        },
    )
    _write_json(
        out_dir / "choices.json",
        {
            "schema_version": 1,
            "total_unique": len(choice_items),
            "total_occurrences": sum(choice_counts.values()),
            "choices": choice_items,
        },
    )
    _write_json(
        out_dir / "dynamic-strings.json",
        {
            "schema_version": 1,
            "summary": {
                "total_unique": len(dyn_items),
                "total_occurrences": sum(dyn_counts.values()),
                "condition_operand_unique": operand_hit_unique,
                "editor_comment_mention_unique": comment_hit_unique,
                "excluded_path_rows": excluded_path_215,
                "custom_ui_excluded_single_cjk_rows": cu_ime_single_cjk,
                "custom_ui_non_ime_unique": len(cu_non_ime),
            },
            "custom_ui_non_ime": [
                {"text": t, "count": c} for t, c in cu_non_ime.most_common()
            ],
            "items": dyn_items,
        },
    )
    _write_json(out_dir / "image-inventory.json", _build_image_inventory(fm_entries, map_entries))
    return summary


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 1차 번역 대상 텍스트 추출")
    parser.add_argument(
        "--src-dir",
        type=Path,
        default=work / "backups" / "original",
        help="원본 백업 폴더 (기본: backups/original)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=work / "extract",
        help="추출 결과 폴더 (기본: extract)",
    )
    args = parser.parse_args()
    summary = extract_all(args.src_dir, args.out_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
