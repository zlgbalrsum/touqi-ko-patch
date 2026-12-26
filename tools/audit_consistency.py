"""번역 일관성·제어코드·줄길이·용어집 일치 읽기 전용 감사 도구.

사용법:
  python -B tools/audit_consistency.py
  python -B tools/audit_consistency.py --json
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from check_batches import DOUBLE_BS_RE, NEWLINE_CODES, load_done_items
from make_batches import CTRL_RE
from pack import default_work_dir

CONSEC_CJK_2_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
STRICT_CTRL_RE = re.compile(r"\\[ctv]\[[^\]]*\]|\\n\[\d+\]")
SPLIT_NL_RE = re.compile(r"\\n|\\N")

PRIORITY_TERMS = ("西封杂志社", "头七", "頭七", "帖子", "彩门")


def _visual_width(line: str) -> int:
    """전각(한글·한자·전각기호)=2, 반각(ASCII·공백)=1 기준 시각 폭을 계산합니다."""
    w = 0
    for ch in line:
        eaw = unicodedata.east_asian_width(ch)
        w += 2 if eaw in ("W", "F") else 1
    return w


def _strict_codes(text: str) -> Counter[str]:
    return Counter(m.group(0) for m in STRICT_CTRL_RE.finditer(text) if m.group(0) not in NEWLINE_CODES)


def _strip_ctrl_for_width(text: str) -> str:
    return STRICT_CTRL_RE.sub("", text)


def _is_done_file(fp: Path) -> bool:
    name = fp.name
    if not fp.is_file() or name.startswith("."):
        return False
    if name.endswith(".error.json") or ".tmp" in name:
        return False
    return name.startswith("batch_") and name.endswith(".json")


def _load_input_index(input_dir: Path) -> dict[str, dict]:
    """translations/input/batch_*.json의 모든 항목 메타를 id 기준으로 모읍니다."""
    meta: dict[str, dict] = {}
    if not input_dir.is_dir():
        return meta
    for fp in sorted(input_dir.glob("batch_*.json")):
        if not fp.is_file():
            continue
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for row in data.get("items") or []:
            rid = str(row.get("id", ""))
            if rid:
                meta[rid] = row
    return meta


def _load_term_rules(glossary_path: Path, max_terms: int = 80, max_speakers: int = 30) -> list[dict]:
    """glossary.json에서 상위 빈도 핵심 용어와 주요 인물명 검사 규칙을 로드합니다."""
    if not glossary_path.is_file():
        return []
    try:
        gl = json.loads(glossary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    rules_by_zh: dict[str, dict] = {}
    terms = gl.get("terms") or []
    sorted_terms = sorted(
        (t for t in terms if isinstance(t, dict) and t.get("zh") and t.get("ko")),
        key=lambda t: (-int(t.get("count") or 0), str(t.get("zh"))),
    )
    for t in sorted_terms:
        zh = str(t["zh"]).strip()
        ko = str(t["ko"]).strip()
        if len(zh) < 2 or not ko or zh == ko:
            continue
        if len(rules_by_zh) < max_terms or zh in PRIORITY_TERMS:
            rules_by_zh[zh] = {"zh": zh, "ko": ko, "kind": "term", "count": int(t.get("count") or 0)}

    # 頭七/头七 별칭 보강
    if "头七" in rules_by_zh and "頭七" not in rules_by_zh:
        rules_by_zh["頭七"] = {**rules_by_zh["头七"], "zh": "頭七"}
    elif "頭七" in rules_by_zh and "头七" not in rules_by_zh:
        rules_by_zh["头七"] = {**rules_by_zh["頭七"], "zh": "头七"}

    speakers = gl.get("speakers") or {}
    if isinstance(speakers, dict):
        spk_list = []
        for zh, v in speakers.items():
            if not isinstance(v, dict):
                continue
            cat = str(v.get("category") or "")
            if cat not in ("person", "nickname"):
                continue
            ko = str(v.get("ko") or "").strip()
            if len(zh) < 2 or not ko or zh == ko:
                continue
            if not CTRL_RE.sub("", zh).strip():
                continue
            if "(" in zh or "（" in zh or " " in zh:
                continue
            spk_list.append((int(v.get("count") or 0), str(zh), ko))
        spk_list.sort(key=lambda x: (-x[0], x[1]))
        added = 0
        for cnt, zh, ko in spk_list:
            if added >= max_speakers:
                break
            if zh not in rules_by_zh:
                rules_by_zh[zh] = {"zh": zh, "ko": ko, "kind": "speaker", "count": cnt}
                added += 1

    return list(rules_by_zh.values())


def _term_present(ko_text: str, expected_ko: str, zh: str) -> bool:
    if expected_ko in ko_text:
        return True
    # 공백 차이 허용
    compact_ko = re.sub(r"\s+", "", ko_text)
    compact_exp = re.sub(r"\s+", "", expected_ko)
    if compact_exp and compact_exp in compact_ko:
        return True
    # 帖子 -> '글' 병용 허용(style-guide 명시)
    if zh == "帖子" and "글" in ko_text:
        return True
    return False


def audit(
    work_dir: Path,
    done_dir: Path | None = None,
    input_dir: Path | None = None,
    glossary_path: Path | None = None,
    width_warn: int = 56,
    width_hard: int = 64,
    top_n: int = 20,
) -> dict:
    done_dir = done_dir or (work_dir / "translations" / "done")
    input_dir = input_dir or (work_dir / "translations" / "input")
    glossary_path = glossary_path or (work_dir / "translations" / "glossary.json")

    input_meta = _load_input_index(input_dir)
    term_rules = _load_term_rules(glossary_path)

    scanned_batches = 0
    scanned_items = 0
    skipped_concurrent: list[str] = []

    double_bs: list[dict] = []
    consec_cjk2: list[dict] = []
    raw_crlf: list[dict] = []
    ctrl_mismatch: list[dict] = []

    op100_lines_total = 0
    op100_over_warn = 0
    op100_over_hard = 0
    op100_max_width = 0
    op100_buckets: Counter[str] = Counter()
    op100_longest: list[tuple[int, str, str]] = []

    term_miss_counts: Counter[str] = Counter()
    term_miss_samples: dict[str, list[dict]] = defaultdict(list)

    if done_dir.is_dir():
        for fp in sorted(done_dir.glob("batch_*.json")):
            if not _is_done_file(fp):
                continue
            bid = fp.stem
            try:
                items, errs = load_done_items(fp)
            except OSError:
                skipped_concurrent.append(fp.name)
                continue
            if errs:
                skipped_concurrent.append(fp.name)
                continue
            scanned_batches += 1

            for rid, ko in items.items():
                if not isinstance(ko, str):
                    continue
                scanned_items += 1
                meta = input_meta.get(rid) or {}
                src = str(meta.get("text") or "")
                op = meta.get("op")

                if DOUBLE_BS_RE.search(ko):
                    double_bs.append({"batch": bid, "id": rid})
                if "\r" in ko or "\n" in ko:
                    raw_crlf.append({"batch": bid, "id": rid})
                cjk_hits = CONSEC_CJK_2_RE.findall(ko)
                if cjk_hits:
                    consec_cjk2.append({"batch": bid, "id": rid, "matches": cjk_hits[:5]})

                if src:
                    sc = _strict_codes(src)
                    kc = _strict_codes(ko)
                    if sc != kc:
                        ctrl_mismatch.append({"batch": bid, "id": rid, "src": dict(sc), "ko": dict(kc)})

                    for rule in term_rules:
                        zh = rule["zh"]
                        if zh in src and not _term_present(ko, rule["ko"], zh):
                            term_miss_counts[zh] += 1
                            if len(term_miss_samples[zh]) < 5:
                                term_miss_samples[zh].append({"batch": bid, "id": rid})

                if op == 100:
                    cleaned = _strip_ctrl_for_width(ko)
                    for ln in SPLIT_NL_RE.split(cleaned):
                        w = _visual_width(ln)
                        op100_lines_total += 1
                        if w > op100_max_width:
                            op100_max_width = w
                        if w > width_warn:
                            op100_over_warn += 1
                            if len(op100_longest) < 100:
                                op100_longest.append((w, bid, rid))
                            else:
                                op100_longest.sort(key=lambda x: -x[0])
                                if w > op100_longest[-1][0]:
                                    op100_longest[-1] = (w, bid, rid)
                        if w > width_hard:
                            op100_over_hard += 1
                        if w <= 40:
                            op100_buckets["<=40"] += 1
                        elif w <= width_warn:
                            op100_buckets[f"41..{width_warn}"] += 1
                        elif w <= width_hard:
                            op100_buckets[f"{width_warn + 1}..{width_hard}"] += 1
                        else:
                            op100_buckets[f">{width_hard}"] += 1

    op100_longest.sort(key=lambda x: -x[0])
    rule_lookup = {r["zh"]: r for r in term_rules}
    top_term_misses = [
        {
            "zh": zh,
            "expected_ko": rule_lookup[zh]["ko"],
            "kind": rule_lookup[zh]["kind"],
            "suspect_count": cnt,
            "sample_refs": term_miss_samples[zh],
        }
        for zh, cnt in term_miss_counts.most_common(top_n)
    ]

    return {
        "scanned_batches": scanned_batches,
        "scanned_items": scanned_items,
        "skipped_concurrent_count": len(skipped_concurrent),
        "skipped_concurrent": skipped_concurrent,
        "issues": {
            "double_backslash": len(double_bs),
            "consec_cjk_2plus": len(consec_cjk2),
            "raw_crlf": len(raw_crlf),
            "strict_ctrl_mismatch": len(ctrl_mismatch),
        },
        "issue_samples": {
            "double_backslash": double_bs[:top_n],
            "consec_cjk_2plus": consec_cjk2[:top_n],
            "raw_crlf": raw_crlf[:top_n],
            "strict_ctrl_mismatch": ctrl_mismatch[:top_n],
        },
        "op100_line_width": {
            "total_lines": op100_lines_total,
            "max_width": op100_max_width,
            f"over_{width_warn}": op100_over_warn,
            f"over_{width_hard}": op100_over_hard,
            "buckets": dict(op100_buckets),
            "longest_top": [{"width": w, "batch": b, "id": r} for w, b, r in op100_longest[:top_n]],
        },
        "glossary_audit": {
            "rules_checked": len(term_rules),
            "total_suspects": sum(term_miss_counts.values()),
            "top_suspects": top_term_misses,
        },
    }


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="번역 일관성·제어코드·줄길이·용어집 읽기 전용 감사")
    parser.add_argument("--work-dir", type=Path, default=work)
    parser.add_argument("--done-dir", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--glossary", type=Path, default=None)
    parser.add_argument("--width-warn", type=int, default=56)
    parser.add_argument("--width-hard", type=int, default=64)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--json", action="store_true", dest="as_json", help="JSON 형식으로 출력")
    args = parser.parse_args()

    report = audit(
        work_dir=args.work_dir,
        done_dir=args.done_dir,
        input_dir=args.input_dir,
        glossary_path=args.glossary,
        width_warn=args.width_warn,
        width_hard=args.width_hard,
        top_n=args.top,
    )

    incomplete = not report["scanned_items"] or report["skipped_concurrent_count"] > 0
    status = int(incomplete or any(report["issues"].values()))
    if incomplete:
        print("확인할 번역이 비었거나 읽지 못한 묶음이 있어요. 번역 원고가 완성됐는지 확인해 주세요.", file=sys.stderr)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return status

    iss = report["issues"]
    lw = report["op100_line_width"]
    ga = report["glossary_audit"]
    print(
        f"[AUDIT] 배치={report['scanned_batches']}, 항목={report['scanned_items']:,}, "
        f"동시쓰기스킵={report['skipped_concurrent_count']}"
    )
    print(
        f"[ISSUES] 이중백슬래시={iss['double_backslash']}, "
        f"한자2자+={iss['consec_cjk_2plus']}, "
        f"실제CRLF={iss['raw_crlf']}, "
        f"제어코드불일치={iss['strict_ctrl_mismatch']}"
    )
    print(
        f"[OP100 WIDTH] 총줄={lw['total_lines']:,}, 최대폭={lw['max_width']}, "
        f">{args.width_warn}={lw[f'over_{args.width_warn}']}, "
        f">{args.width_hard}={lw[f'over_{args.width_hard}']}, "
        f"분포={lw['buckets']}"
    )
    print(f"[GLOSSARY] 검사규칙={ga['rules_checked']}, 의심합계={ga['total_suspects']:,}")
    for row in ga["top_suspects"]:
        print(f"  - {row['zh']} -> {row['expected_ko']} ({row['kind']}): {row['suspect_count']}건")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
