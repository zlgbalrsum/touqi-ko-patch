"""병렬 번역용 배치 생성 도구 (translations/input/batch_XXXX.json).

- batch_0000.json (+ meta-choices-dyn.json 참조 사본): 선택지(op=101/1010/1011) + 동적 문구(op=215)
- batch_0001.json ~ : 본문 대사(op=100 arg[2]) + 채팅 본문(op=221 arg[6])
  * 화자(op=100 arg[0])·채팅 발신자(op=221 arg[4])는 glossary.json에서 별도 매핑하므로 제외
  * 말투 일관성을 위해 (op, speaker, text) 조합을 고유 키로 중복 제거
  * 스토리 진행 순서(기본 story_id 오름차순)로 정렬하고 배치 시작에 prev_context(최대 3줄) 첨부
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import math
import re
import statistics
from pathlib import Path

from orgdat import OrgDat
from pack import GAME_BIN_PATH, default_work_dir, extract_logical_file

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PATH_RE = re.compile(
    r"^(?:Background|Half|Other|UI|Button|Face|BGM|BGS|SE|Voice|Chat|Oafs|System)[\\/]"
    r"|(?:\.(?:png|jpg|jpeg|mp3|ogg|wav|oaf2|gif|mp4))$",
    re.I,
)
# \n[숫자]만 이름 치환 제어코드로 인정하고, \n[중국어]는 줄바꿈(\n) + 일반 대괄호 인용문으로 분리
CTRL_RE = re.compile(r"\\(?:[a-mo-zA-MO-Z][a-zA-Z]*\[[^\]]*\]|[nN]\[\d+\]|[nN])")
SYSTEM_SENTINELS = {"ORGTIMEOVER|结束项"}


def dialogue_id(op: int, speaker: str, text: str) -> str:
    raw = f"{op}\x1f{speaker}\x1f{text}".encode("utf-8")
    return "d_" + hashlib.sha1(raw).hexdigest()[:16]


def choice_id(text: str) -> str:
    raw = f"choice\x1f{text}".encode("utf-8")
    return "c_" + hashlib.sha1(raw).hexdigest()[:16]


def dyn_id(text: str) -> str:
    raw = f"dyn\x1f{text}".encode("utf-8")
    return "v_" + hashlib.sha1(raw).hexdigest()[:16]


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _cjk_count(text: str) -> int:
    return len(CJK_RE.findall(text))


def _build_meta_batch(extract_dir: Path) -> dict:
    choices_data = json.loads((extract_dir / "choices.json").read_text(encoding="utf-8"))
    dyn_data = json.loads((extract_dir / "dynamic-strings.json").read_text(encoding="utf-8"))

    items: list[dict] = []
    seen_keys: dict[str, tuple[str, str]] = {}

    for ch in choices_data["choices"]:
        text = ch["text"]
        if text in SYSTEM_SENTINELS:
            continue
        cid = choice_id(text)
        if cid in seen_keys:
            assert seen_keys[cid] == ("choice", text), f"해시 충돌: {cid}"
            continue
        seen_keys[cid] = ("choice", text)
        items.append(
            {
                "id": cid,
                "kind": "choice",
                "op": ch["opcodes"][0] if ch["opcodes"] else 101,
                "opcodes": ch["opcodes"],
                "sid": 0,
                "speaker": "",
                "count": ch["count"],
                "text": text,
                "codes": CTRL_RE.findall(text),
            }
        )

    for ds in dyn_data["items"]:
        text = ds["text"]
        if text in SYSTEM_SENTINELS:
            continue
        vid = dyn_id(text)
        if vid in seen_keys:
            assert seen_keys[vid] == ("dyn", text), f"해시 충돌: {vid}"
            continue
        seen_keys[vid] = ("dyn", text)
        items.append(
            {
                "id": vid,
                "kind": "dynamic_str",
                "op": 215,
                "var_ids": ds["var_ids"],
                "sid": 0,
                "speaker": "",
                "count": ds["count"],
                "text": text,
                "codes": CTRL_RE.findall(text),
            }
        )

    total_cjk = sum(_cjk_count(it["text"]) for it in items)
    return {
        "schema_version": 1,
        "batch_id": "batch_0000",
        "kind": "meta-choices-dyn",
        "story_ids": [],
        "item_count": len(items),
        "choice_count": sum(1 for it in items if it["kind"] == "choice"),
        "dynamic_str_count": sum(1 for it in items if it["kind"] == "dynamic_str"),
        "cjk_chars": total_cjk,
        "prev_context": [],
        "items": items,
    }


def _split_large_story(
    entries: list[tuple[dict, list[dict]]],
    target_cjk: int,
    max_cjk: int,
    max_items: int,
) -> list[list[tuple[dict, list[dict]]]]:
    """큰 스토리를 균형 있게 연속 분할합니다."""
    tot_cjk = sum(it["_cjk"] for it, _ in entries)
    tot_cnt = len(entries)
    n_chunks = max(1, math.ceil(tot_cjk / target_cjk), math.ceil(tot_cnt / max_items))
    goal_cjk = tot_cjk / n_chunks

    chunks: list[list[tuple[dict, list[dict]]]] = []
    cur: list[tuple[dict, list[dict]]] = []
    cur_cjk = 0
    for idx, pair in enumerate(entries):
        ic = pair[0]["_cjk"]
        rem_chunks = n_chunks - len(chunks)
        if cur and (
            cur_cjk + ic > max_cjk
            or len(cur) >= max_items
            or (rem_chunks > 1 and cur_cjk >= goal_cjk and cur_cjk + ic > target_cjk * 0.9)
        ):
            chunks.append(cur)
            cur = []
            cur_cjk = 0
            rem_total_cjk = sum(x[0]["_cjk"] for x in entries[idx:])
            rem_c = max(1, n_chunks - len(chunks))
            goal_cjk = rem_total_cjk / rem_c
        cur.append(pair)
        cur_cjk += ic
    if cur:
        chunks.append(cur)
    return chunks


def make_batches(
    backup_orig_dir: Path,
    extract_dir: Path,
    out_dir: Path,
    order: str = "sid",
    target_cjk: int = 3200,
    max_cjk: int = 3800,
    max_items: int = 180,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    # 빈 done/ 폴더도 함께 보장 (glossary.json/style-guide.md는 절대 건드리지 않음)
    (out_dir.parent / "done").mkdir(parents=True, exist_ok=True)

    # 1) 우선 배치 batch_0000.json + meta-choices-dyn.json
    meta_batch = _build_meta_batch(extract_dir)
    _write_json(out_dir / "batch_0000.json", meta_batch)
    _write_json(out_dir / "meta-choices-dyn.json", meta_batch)

    # 2) Data/Game.bin에서 스토리 순서대로 (op, speaker, text) 고유 수집
    game_raw, _, _ = extract_logical_file(GAME_BIN_PATH, backup_orig_dir)
    doc = OrgDat.from_bytes(game_raw, verify_crc=True)

    if order == "sid":
        ordered_stories = sorted(doc.stories, key=lambda s: s.story_id)
    elif order == "tree":
        ordered_stories = list(doc.stories)
    else:
        raise ValueError(f"지원하지 않는 정렬 방식: {order}")

    seen_ids: dict[str, tuple[int, str, str]] = {}
    story_buckets: list[tuple[int, list[tuple[dict, list[dict]]]]] = []
    skipped_dups = 0

    for st in ordered_stories:
        recent: list[dict] = []
        bucket: list[tuple[dict, list[dict]]] = []
        for ev in st.events:
            op, args = ev.opcode, ev.args
            speaker = ""
            text = ""
            if op == 100 and len(args) > 2:
                speaker = args[0]
                text = args[2]
                if not text.strip() or not CJK_RE.search(text):
                    continue
            elif op == 221 and len(args) > 6:
                speaker = args[4]
                text = args[6]
                if not text.strip() or PATH_RE.search(text) or not CJK_RE.search(text):
                    continue
            else:
                continue

            key_tuple = (op, speaker, text)
            did = dialogue_id(op, speaker, text)
            if did in seen_ids:
                assert seen_ids[did] == key_tuple, f"해시 충돌: {did}"
                skipped_dups += 1
            else:
                seen_ids[did] = key_tuple
                item = {
                    "id": did,
                    "op": op,
                    "sid": st.story_id,
                    "speaker": speaker,
                    "text": text,
                    "codes": CTRL_RE.findall(text),
                    "_cjk": _cjk_count(text),
                }
                bucket.append((item, list(recent[-3:])))
            recent.append({"sid": st.story_id, "op": op, "speaker": speaker, "text": text})
        if bucket:
            story_buckets.append((st.story_id, bucket))

    # 3) 스토리 경계 우선 배치 패킹
    raw_batches: list[list[tuple[dict, list[dict]]]] = []
    cur: list[tuple[dict, list[dict]]] = []
    cur_cjk = 0

    for _, bucket in story_buckets:
        scjk = sum(it["_cjk"] for it, _ in bucket)
        scnt = len(bucket)
        if scjk <= max_cjk and scnt <= max_items:
            if cur and (cur_cjk + scjk > max_cjk or len(cur) + scnt > max_items or cur_cjk >= target_cjk):
                raw_batches.append(cur)
                cur = []
                cur_cjk = 0
            cur.extend(bucket)
            cur_cjk += scjk
        else:
            if cur:
                raw_batches.append(cur)
                cur = []
                cur_cjk = 0
            chunks = _split_large_story(bucket, target_cjk, max_cjk, max_items)
            for ch in chunks[:-1]:
                raw_batches.append(ch)
            # 마지막 분할 청크는 작으면 다음 인접 소형 스토리와 합칠 수 있도록 유지
            last = chunks[-1]
            last_cjk = sum(it["_cjk"] for it, _ in last)
            if last_cjk < target_cjk * 0.55 and len(last) < max_items * 0.6:
                cur = last
                cur_cjk = last_cjk
            else:
                raw_batches.append(last)
    if cur:
        raw_batches.append(cur)

    # 4) 배치 파일 저장
    index_batches: list[dict] = [
        {
            "batch_id": "batch_0000",
            "file": "batch_0000.json",
            "kind": "meta-choices-dyn",
            "story_ids": [],
            "item_count": meta_batch["item_count"],
            "cjk_chars": meta_batch["cjk_chars"],
        }
    ]

    dlg_cjk_list: list[int] = []
    dlg_cnt_list: list[int] = []
    for bi, pairs in enumerate(raw_batches, start=1):
        bid = f"batch_{bi:04d}"
        prev_ctx = pairs[0][1] if pairs else []
        story_ids: list[int] = []
        clean_items: list[dict] = []
        bcjk = 0
        for it, _ in pairs:
            if it["sid"] not in story_ids:
                story_ids.append(it["sid"])
            bcjk += it["_cjk"]
            clean_items.append(
                {
                    "id": it["id"],
                    "op": it["op"],
                    "sid": it["sid"],
                    "speaker": it["speaker"],
                    "text": it["text"],
                    "codes": it["codes"],
                }
            )
        obj = {
            "schema_version": 1,
            "batch_id": bid,
            "kind": "dialogue",
            "story_ids": story_ids,
            "item_count": len(clean_items),
            "cjk_chars": bcjk,
            "prev_context": prev_ctx,
            "items": clean_items,
        }
        _write_json(out_dir / f"{bid}.json", obj)
        index_batches.append(
            {
                "batch_id": bid,
                "file": f"{bid}.json",
                "kind": "dialogue",
                "story_ids": story_ids,
                "item_count": len(clean_items),
                "cjk_chars": bcjk,
            }
        )
        dlg_cjk_list.append(bcjk)
        dlg_cnt_list.append(len(clean_items))

    all_cjk_list = [meta_batch["cjk_chars"]] + dlg_cjk_list
    all_cnt_list = [meta_batch["item_count"]] + dlg_cnt_list
    index = {
        "schema_version": 1,
        "order": order,
        "target_cjk": target_cjk,
        "max_cjk": max_cjk,
        "max_items": max_items,
        "done_schema_hint": {
            "batch_id": "batch_0001",
            "items": [{"id": "d_0123456789abcdef", "ko": "한국어 번역"}],
        },
        "meta_copy_file": "meta-choices-dyn.json",
        "summary": {
            "total_batches": len(index_batches),
            "meta_batches": 1,
            "dialogue_batches": len(raw_batches),
            "total_items": sum(all_cnt_list),
            "meta_items": meta_batch["item_count"],
            "dialogue_items": sum(dlg_cnt_list),
            "skipped_duplicate_dialogue_rows": skipped_dups,
            "stories_with_new_items": len(story_buckets),
            "total_cjk": sum(all_cjk_list),
            "meta_cjk": meta_batch["cjk_chars"],
            "dialogue_cjk": sum(dlg_cjk_list),
            "dialogue_cjk_min": min(dlg_cjk_list) if dlg_cjk_list else 0,
            "dialogue_cjk_median": int(statistics.median(dlg_cjk_list)) if dlg_cjk_list else 0,
            "dialogue_cjk_max": max(dlg_cjk_list) if dlg_cjk_list else 0,
            "dialogue_items_min": min(dlg_cnt_list) if dlg_cnt_list else 0,
            "dialogue_items_median": int(statistics.median(dlg_cnt_list)) if dlg_cnt_list else 0,
            "dialogue_items_max": max(dlg_cnt_list) if dlg_cnt_list else 0,
        },
        "batches": index_batches,
    }
    _write_json(out_dir / "index.json", index)
    return index


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 병렬 번역용 배치 생성")
    parser.add_argument("--backup-dir", type=Path, default=work / "backups" / "original")
    parser.add_argument("--extract-dir", type=Path, default=work / "extract")
    parser.add_argument("--out-dir", type=Path, default=work / "translations" / "input")
    parser.add_argument("--order", choices=["sid", "tree"], default="sid")
    parser.add_argument("--target-cjk", type=int, default=3200)
    parser.add_argument("--max-cjk", type=int, default=3800)
    parser.add_argument("--max-items", type=int, default=180)
    args = parser.parse_args()

    idx = make_batches(
        backup_orig_dir=args.backup_dir,
        extract_dir=args.extract_dir,
        out_dir=args.out_dir,
        order=args.order,
        target_cjk=args.target_cjk,
        max_cjk=args.max_cjk,
        max_items=args.max_items,
    )
    print(json.dumps(idx["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
