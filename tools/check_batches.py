"""번역 배치(translations/done/batch_XXXX.json) 품질·스키마·제어코드·진행률 검증 도구."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from make_batches import CJK_RE, CTRL_RE, SYSTEM_SENTINELS
from pack import default_work_dir

CONSEC_CJK_RE = re.compile(r"[\u4e00-\u9fff]{4,}")
DOUBLE_BS_RE = re.compile(r"\\{2,}")
NEWLINE_CODES = {"\\n", "\\N"}
SKIP_GLOSSARY_KEYS = {"schema_version", "version", "notes", "note", "updated_at", "meta"}


def load_done_items(done_path: Path) -> tuple[dict[str, object], list[str]]:
    """done/batch_XXXX.json에서 {id: ko} 딕셔너리와 파싱 오류 목록을 반환합니다."""
    errors: list[str] = []
    try:
        data = json.loads(done_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {}, [f"JSON 파싱 실패: {exc}"]

    mapping: dict[str, object] = {}
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        for i, row in enumerate(data["items"]):
            if not isinstance(row, dict) or "id" not in row:
                errors.append(f"items[{i}]에 id가 없습니다.")
                continue
            rid = str(row["id"])
            val = None
            for k in ("ko", "text_ko", "translation", "tr"):
                if k in row:
                    val = row[k]
                    break
            if rid in mapping:
                errors.append(f"중복 id: {rid}")
            mapping[rid] = val
    elif isinstance(data, dict) and isinstance(data.get("translations"), dict):
        for k, v in data["translations"].items():
            mapping[str(k)] = v
    elif isinstance(data, dict):
        for k, v in data.items():
            if k in ("batch_id", "schema_version", "kind"):
                continue
            mapping[str(k)] = v
    else:
        errors.append("최상위 JSON 구조가 객체가 아닙니다.")
    return mapping, errors


def load_speaker_glossary(glossary_path: Path) -> dict[str, str]:
    """translations/glossary.json에서 화자/발신자/프로필 치환 맵을 유연하게 읽습니다."""
    if not glossary_path.is_file():
        return {}
    data = json.loads(glossary_path.read_text(encoding="utf-8"))
    result: dict[str, str] = {}

    def ingest_dict(d: dict) -> None:
        for k, v in d.items():
            if k in SKIP_GLOSSARY_KEYS or str(k).startswith("_"):
                continue
            if isinstance(v, str) and v.strip():
                result[str(k)] = v
            elif isinstance(v, dict):
                for fk in ("ko", "text_ko", "translation", "tr"):
                    if isinstance(v.get(fk), str) and v[fk].strip():
                        result[str(k)] = v[fk]
                        break

    def ingest_list(lst: list) -> None:
        for row in lst:
            if not isinstance(row, dict):
                continue
            orig = row.get("orig") or row.get("zh") or row.get("source") or row.get("text")
            ko = row.get("ko") or row.get("text_ko") or row.get("translation") or row.get("tr")
            if isinstance(orig, str) and isinstance(ko, str) and orig and ko.strip():
                result[orig] = ko

    if isinstance(data, dict):
        matched_section = False
        for sec in ("speakers", "chat_senders", "characters", "names"):
            val = data.get(sec)
            if isinstance(val, dict):
                ingest_dict(val)
                matched_section = True
            elif isinstance(val, list):
                ingest_list(val)
                matched_section = True
        if not matched_section:
            if isinstance(data.get("entries"), list):
                ingest_list(data["entries"])
            elif isinstance(data.get("terms"), dict):
                ingest_dict(data["terms"])
            else:
                ingest_dict(data)
    elif isinstance(data, list):
        ingest_list(data)
    return result


def _split_codes(codes: list[str]) -> tuple[Counter[str], int]:
    strict = Counter(c for c in codes if c not in NEWLINE_CODES)
    nl_cnt = sum(1 for c in codes if c in NEWLINE_CODES)
    return strict, nl_cnt


def check_one_batch(input_path: Path, done_path: Path) -> dict:
    inp = json.loads(input_path.read_text(encoding="utf-8"))
    bid = inp["batch_id"]
    if not done_path.is_file():
        return {
            "batch_id": bid,
            "status": "PENDING",
            "errors": [],
            "warnings": [],
            "item_count": inp["item_count"],
            "cjk_chars": inp["cjk_chars"],
        }

    done_map, parse_errs = load_done_items(done_path)
    errors: list[str] = list(parse_errs)
    warnings: list[str] = []

    inp_ids = {it["id"] for it in inp["items"]}
    done_ids = set(done_map.keys())
    missing = sorted(inp_ids - done_ids)
    extra = sorted(done_ids - inp_ids)
    if missing:
        errors.append(f"누락 id {len(missing)}건 (예: {missing[:5]})")
    if extra:
        errors.append(f"초과 id {len(extra)}건 (예: {extra[:5]})")

    for it in inp["items"]:
        rid = it["id"]
        if rid not in done_map:
            continue
        ko = done_map[rid]
        orig = it["text"]
        if ko is None or not isinstance(ko, str) or not ko.strip():
            errors.append(f"[{rid}] 빈 문자열/null")
            continue

        for sentinel in SYSTEM_SENTINELS:
            if sentinel in orig and ko != orig:
                errors.append(f"[{rid}] 시스템 마커 변경 금지: {sentinel}")

        # 원문에 없는 이중 백슬래시(\\) 검사 (JSON 이중 이스케이프 방지)
        if "\\\\" not in orig and "\\\\" in ko:
            dbl_cnt = len(DOUBLE_BS_RE.findall(ko))
            errors.append(f"[{rid}] double_backslash: 원문에 없는 이중 백슬래시 {dbl_cnt}건")

        # 기존 입력 배치의 구 codes 필드 대신 최신 CTRL_RE로 orig를 직접 재스캔(\n[중국어] 오탐 방지)
        orig_codes = CTRL_RE.findall(orig)
        ko_codes = CTRL_RE.findall(ko)
        o_strict, o_nl = _split_codes(orig_codes)
        k_strict, k_nl = _split_codes(ko_codes)
        if o_strict != k_strict:
            errors.append(f"[{rid}] 제어코드 불일치: orig={dict(o_strict)} vs ko={dict(k_strict)}")
        if o_nl != k_nl:
            warnings.append(f"[{rid}] \\n 개수 차이: orig={o_nl} vs ko={k_nl}")

        # 미번역 한자 잔존 검사
        orig_cjk = len(CJK_RE.findall(orig))
        ko_cjk = len(CJK_RE.findall(ko))
        if ko_cjk > 0:
            body = re.sub(r"\s+", "", CTRL_RE.sub("", ko))
            ratio = ko_cjk / max(1, len(body))
            if ko.strip() == orig.strip() and orig_cjk >= 2:
                errors.append(f"[{rid}] 원문 미번역 그대로 잔존 (한자 {ko_cjk}자)")
            elif ratio >= 0.30 and ko_cjk >= 2:
                errors.append(f"[{rid}] 한자 비율 높음 ({ko_cjk}자, {ratio * 100:.0f}%)")
            elif CONSEC_CJK_RE.search(ko):
                warnings.append(f"[{rid}] 연속 한자 4자 이상 잔존 ({ko_cjk}자)")

    status = "ERROR" if errors else ("WARN" if warnings else "OK")
    return {
        "batch_id": bid,
        "status": status,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors[:50],
        "warnings": warnings[:50],
        "item_count": inp["item_count"],
        "cjk_chars": inp["cjk_chars"],
    }


def _normalize_batch_name(name: str) -> str:
    return name[:-5] if name.endswith(".json") else name


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 번역 배치 검증 및 진행률 확인")
    parser.add_argument("--input-dir", type=Path, default=work / "translations" / "input")
    parser.add_argument("--done-dir", type=Path, default=work / "translations" / "done")
    parser.add_argument("--glossary", type=Path, default=work / "translations" / "glossary.json")
    parser.add_argument("--extract-dir", type=Path, default=work / "extract")
    parser.add_argument("--batch", type=str, default=None, help="단일 배치 검증 (예: batch_0001)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="JSON 출력")
    parser.add_argument("--strict", action="store_true", help="WARN도 실패(exit 1) 처리")
    args = parser.parse_args()

    if args.batch:
        bid = _normalize_batch_name(args.batch)
        inp_path = args.input_dir / f"{bid}.json"
        done_path = args.done_dir / f"{bid}.json"
        if not inp_path.is_file():
            print(f"[ERROR] 입력 배치 없음: {inp_path}")
            return 1
        res = check_one_batch(inp_path, done_path)
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[{res['status']}] {bid}: items={res['item_count']}, cjk={res['cjk_chars']}, "
                f"errors={res.get('error_count', 0)}, warnings={res.get('warning_count', 0)}"
            )
            for e in res["errors"][:20]:
                print(f"  ERR : {e}")
            for w in res["warnings"][:10]:
                print(f"  WARN: {w}")
        if res["status"] in ("PENDING", "ERROR"):
            return 1
        if args.strict and res["status"] == "WARN":
            return 1
        return 0

    index_path = args.input_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    batches = index["batches"]

    done_batches = 0
    done_items = 0
    done_cjk = 0
    ok_cnt = 0
    warn_cnt = 0
    err_cnt = 0
    err_list: list[dict] = []
    warn_list: list[str] = []

    for meta in batches:
        bid = meta["batch_id"]
        res = check_one_batch(args.input_dir / meta["file"], args.done_dir / f"{bid}.json")
        st = res["status"]
        if st == "PENDING":
            continue
        done_batches += 1
        if st == "OK":
            ok_cnt += 1
            done_items += res["item_count"]
            done_cjk += res["cjk_chars"]
        elif st == "WARN":
            warn_cnt += 1
            done_items += res["item_count"]
            done_cjk += res["cjk_chars"]
            warn_list.append(bid)
        else:
            err_cnt += 1
            err_list.append(
                {
                    "batch_id": bid,
                    "errors": res["error_count"],
                    "warnings": res["warning_count"],
                    "sample": res["errors"][:3],
                }
            )

    tot_batches = len(batches)
    tot_items = index["summary"]["total_items"]
    tot_cjk = index["summary"]["total_cjk"]

    # 화자/선택지/동적 문구 커버리지
    glossary_exists = args.glossary.is_file()
    spk_map = load_speaker_glossary(args.glossary)
    spk_total = 0
    spk_covered = 0
    spk_path = args.extract_dir / "speakers.json"
    if spk_path.is_file():
        spks = json.loads(spk_path.read_text(encoding="utf-8"))["speakers"]
        cjk_spks = [s["text"] for s in spks if s["has_cjk"]]
        spk_total = len(cjk_spks)
        spk_covered = sum(1 for s in cjk_spks if s in spk_map)

    meta_done_path = args.done_dir / "batch_0000.json"
    choice_cov = {"done": 0, "total": 0}
    dyn_cov = {"done": 0, "total": 0}
    meta_inp_path = args.input_dir / "batch_0000.json"
    if meta_inp_path.is_file():
        minp = json.loads(meta_inp_path.read_text(encoding="utf-8"))
        mdone = load_done_items(meta_done_path)[0] if meta_done_path.is_file() else {}
        for it in minp["items"]:
            ok_v = isinstance(mdone.get(it["id"]), str) and bool(str(mdone[it["id"]]).strip())
            if it["kind"] == "choice":
                choice_cov["total"] += 1
                choice_cov["done"] += int(ok_v)
            else:
                dyn_cov["total"] += 1
                dyn_cov["done"] += int(ok_v)

    report = {
        "batches": {"done": done_batches, "ok": ok_cnt, "warn": warn_cnt, "error": err_cnt, "total": tot_batches},
        "items": {"done_valid": done_items, "total": tot_items, "pct": round(done_items / max(1, tot_items) * 100, 2)},
        "cjk": {"done_valid": done_cjk, "total": tot_cjk, "pct": round(done_cjk / max(1, tot_cjk) * 100, 2)},
        "coverage": {
            "glossary_exists": glossary_exists,
            "speakers_cjk": {"covered": spk_covered, "total": spk_total},
            "choices": choice_cov,
            "dynamic_strings": dyn_cov,
        },
        "error_batches": err_list,
        "warn_batches": warn_list[:30],
    }

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[PROGRESS] 배치 {done_batches}/{tot_batches} (OK={ok_cnt}, WARN={warn_cnt}, ERR={err_cnt}) | "
            f"고유 줄 {done_items:,}/{tot_items:,} ({report['items']['pct']:.2f}%) | "
            f"한자 {done_cjk:,}/{tot_cjk:,} ({report['cjk']['pct']:.2f}%)"
        )
        gl_state = "있음" if glossary_exists else "미존재"
        print(
            f"[COVERAGE] glossary({gl_state}) 화자(한자) {spk_covered}/{spk_total} | "
            f"선택지 {choice_cov['done']}/{choice_cov['total']} | "
            f"동적문구 {dyn_cov['done']}/{dyn_cov['total']}"
        )
        for eb in err_list[:20]:
            print(f"  [ERR] {eb['batch_id']}: {eb['errors']}건 ({eb['sample']})")

    if err_cnt > 0:
        return 1
    if args.strict and warn_cnt > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
