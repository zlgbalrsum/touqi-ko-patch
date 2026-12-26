"""번역문·화자 용어집 기준 비트맵 폰트(.xfi) 글리프 누락(두부 위험) 검사 도구.

translations/done/batch_*.json(.error.json/.tmp 제외), translations/glossary.json,
선택적 미번역 원문(--include-untranslated)에서 제어코드를 제외한 실제 출력 고유 문자를
수집하고, .xfi 비트맵 폰트($26/$18)와 대조해 누락 문자와 빈도를 보고합니다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import struct
from collections import Counter
from pathlib import Path

from check_batches import load_done_items, load_speaker_glossary
from make_batches import CTRL_RE
from pack import default_work_dir

XFI_FILES = (
    ("26", "Fusion Pixel monospaced$26.xfi"),
    ("18", "Fusion Pixel monospaced$18.xfi"),
)


def parse_xfi_codepoints(path: Path) -> tuple[dict, set[int]]:
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"XFI 헤더가 너무 짧습니다: {path.name} ({len(data)} B)")
    cols, rows, cw, ch, count = struct.unpack_from("<5I", data, 0)
    expected = 20 + count * 14
    if len(data) != expected:
        raise ValueError(f"XFI 크기 불일치: {path.name} (actual={len(data)}, expected={expected})")
    cps: set[int] = set()
    for i in range(count):
        _, _, _, code = struct.unpack_from("<IIIH", data, 20 + i * 14)
        cps.add(code)
    meta = {"file": path.name, "cols": cols, "rows": rows, "cell_w": cw, "cell_h": ch, "count": count}
    return meta, cps


def _classify_cp(cp: int) -> str:
    if cp == 0x20:
        return "space"
    if 0x21 <= cp <= 0x7E:
        return "ascii"
    if 0xAC00 <= cp <= 0xD7A3:
        return "hangul"
    if (0x1100 <= cp <= 0x11FF) or (0x3130 <= cp <= 0x318F):
        return "jamo"
    if (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0xF900 <= cp <= 0xFAFF):
        return "cjk"
    if (0x3040 <= cp <= 0x30FF):
        return "kana"
    if (0x2000 <= cp <= 0x206F) or (0x3000 <= cp <= 0x303F) or (0xFF00 <= cp <= 0xFFEF):
        return "punct_fullwidth"
    if cp > 0xFFFF:
        return "non_bmp"
    return "other"


def _add_text(text: str, bmp_counts: Counter[int], non_bmp_counts: Counter[int]) -> None:
    cleaned = CTRL_RE.sub("", text)
    for ch in cleaned:
        cp = ord(ch)
        if cp < 0x20 or cp == 0x7F or (0x80 <= cp <= 0x9F):
            continue
        if cp > 0xFFFF:
            non_bmp_counts[cp] += 1
        else:
            bmp_counts[cp] += 1


def _is_done_batch_file(fp: Path) -> bool:
    name = fp.name
    if not fp.is_file():
        return False
    if name.startswith(".") or name.endswith(".error.json") or ".tmp" in name:
        return False
    return name.startswith("batch_") and name.endswith(".json")


def collect_characters(
    done_dir: Path,
    input_dir: Path,
    glossary_path: Path,
    include_untranslated: bool,
) -> tuple[Counter[int], Counter[int], dict]:
    bmp_counts: Counter[int] = Counter()
    non_bmp_counts: Counter[int] = Counter()

    done_batches = 0
    done_items = 0
    skipped_unreadable: list[str] = []
    translated_ids: set[str] = set()

    if done_dir.is_dir():
        for fp in sorted(done_dir.glob("batch_*.json")):
            if not _is_done_batch_file(fp):
                continue
            try:
                mapping, errs = load_done_items(fp)
            except (FileNotFoundError, PermissionError, OSError) as exc:
                skipped_unreadable.append(f"{fp.name}: {exc}")
                continue
            if errs and not mapping:
                skipped_unreadable.append(f"{fp.name}: {errs[0]}")
                continue
            done_batches += 1
            for rid, val in mapping.items():
                if isinstance(val, str) and val.strip():
                    translated_ids.add(rid)
                    _add_text(val, bmp_counts, non_bmp_counts)
                    done_items += 1

    # glossary.json 화자 ko
    glossary_exists = glossary_path.is_file()
    spk_map = load_speaker_glossary(glossary_path) if glossary_exists else {}
    for ko in spk_map.values():
        _add_text(ko, bmp_counts, non_bmp_counts)

    # 헤더 기본 타이틀('두칠')도 항상 포함
    _add_text("두칠", bmp_counts, non_bmp_counts)

    untranslated_items = 0
    if include_untranslated and input_dir.is_dir():
        index_path = input_dir / "index.json"
        if index_path.is_file():
            index = json.loads(index_path.read_text(encoding="utf-8"))
            batch_files = [input_dir / b["file"] for b in index.get("batches", [])]
        else:
            batch_files = [
                fp for fp in sorted(input_dir.glob("batch_*.json")) if _is_done_batch_file(fp)
            ]
        for bf in batch_files:
            if not bf.is_file():
                continue
            data = json.loads(bf.read_text(encoding="utf-8"))
            for it in data.get("items", []):
                rid = str(it["id"])
                if rid in translated_ids:
                    continue
                text = it.get("text")
                if isinstance(text, str) and text:
                    _add_text(text, bmp_counts, non_bmp_counts)
                    untranslated_items += 1

    stats = {
        "done_batches": done_batches,
        "done_items": done_items,
        "glossary_exists": glossary_exists,
        "glossary_speakers": len(spk_map),
        "include_untranslated": include_untranslated,
        "untranslated_items": untranslated_items,
        "skipped_unreadable": skipped_unreadable,
        "unique_bmp_chars": len(bmp_counts),
        "unique_bmp_nonspace": len([cp for cp in bmp_counts if cp != 0x20]),
        "total_bmp_occurrences": sum(bmp_counts.values()),
        "unique_non_bmp_chars": len(non_bmp_counts),
    }
    return bmp_counts, non_bmp_counts, stats


def compare_with_xfi(xfi_path: Path, bmp_counts: Counter[int], top_n: int) -> dict:
    meta, xfi_cps = parse_xfi_codepoints(xfi_path)
    missing_all = [(cp, cnt) for cp, cnt in bmp_counts.items() if cp not in xfi_cps]
    missing_all.sort(key=lambda x: (-x[1], x[0]))
    missing_nonspace = [(cp, cnt) for cp, cnt in missing_all if cp != 0x20]
    by_cat: Counter[str] = Counter()
    for cp, _ in missing_nonspace:
        by_cat[_classify_cp(cp)] += 1
    return {
        "meta": meta,
        "has_ascii_space": 0x20 in xfi_cps,
        "covered_unique": len(bmp_counts) - len(missing_all),
        "missing_unique_incl_space": len(missing_all),
        "missing_unique": len(missing_nonspace),
        "missing_occurrences": sum(cnt for _, cnt in missing_nonspace),
        "missing_by_category": dict(by_cat),
        "missing_top": [
            {"char": chr(cp), "code": f"U+{cp:04X}", "count": cnt, "category": _classify_cp(cp)}
            for cp, cnt in missing_nonspace[:top_n]
        ],
    }


def write_chars_file(path: Path, bmp_counts: Counter[int]) -> int:
    """build_font.py --chars-file 입력용 UTF-8(no BOM) 고유 문자 파일을 빈도순으로 저장합니다."""
    ordered = [cp for cp, _ in sorted(bmp_counts.items(), key=lambda x: (-x[1], x[0])) if cp >= 0x20]
    path.parent.mkdir(parents=True, exist_ok=True)
    chars = "".join(chr(cp) for cp in ordered)
    lines = [chars[i : i + 64] for i in range(0, len(chars), 64)]
    with path.open("w", encoding="utf-8", newline="\n") as f:
        if lines:
            f.write("\n".join(lines) + "\n")
    return len(ordered)


def main() -> int:
    work = default_work_dir()
    parser = argparse.ArgumentParser(description="頭七 비트맵 폰트(.xfi) 누락 글리프 검사")
    parser.add_argument("--work-dir", type=Path, default=work)
    parser.add_argument("--done-dir", type=Path, default=None)
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--glossary", type=Path, default=None)
    parser.add_argument("--font-dir", type=Path, default=None, help="기본: fonts/built-size24")
    parser.add_argument("--include-untranslated", action="store_true", help="미번역 잔여 원문 포함")
    parser.add_argument(
        "--write-chars",
        type=Path,
        default=None,
        help="build_font.py --chars-file용 고유 문자 파일 저장 경로 (빈도순, UTF-8 no BOM)",
    )
    parser.add_argument("--top", type=int, default=100, help="출력할 누락 문자 최대 개수")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    w = args.work_dir
    done_dir = args.done_dir or (w / "translations" / "done")
    input_dir = args.input_dir or (w / "translations" / "input")
    glossary_path = args.glossary or (w / "translations" / "glossary.json")
    font_dir = args.font_dir or (w / "fonts" / "built-size24")

    bmp_counts, non_bmp_counts, stats = collect_characters(
        done_dir=done_dir,
        input_dir=input_dir,
        glossary_path=glossary_path,
        include_untranslated=args.include_untranslated,
    )

    xfi_reports: dict[str, dict] = {}
    for size_key, fn in XFI_FILES:
        xp = font_dir / fn
        if xp.is_file():
            xfi_reports[size_key] = compare_with_xfi(xp, bmp_counts, top_n=max(0, args.top))
        else:
            xfi_reports[size_key] = {"missing_file": fn}

    incomplete = bool(stats["skipped_unreadable"]) or not (stats["done_items"] or stats["untranslated_items"])
    written_chars = 0
    if args.write_chars is not None and not incomplete:
        written_chars = write_chars_file(args.write_chars, bmp_counts)

    non_bmp_list = [
        {"char": chr(cp), "code": f"U+{cp:04X}", "count": cnt}
        for cp, cnt in sorted(non_bmp_counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    out = {
        "stats": stats,
        "font_dir": font_dir.name,
        "xfi": xfi_reports,
        "non_bmp_chars": non_bmp_list,
        "written_chars": written_chars if args.write_chars is not None else None,
    }

    if args.as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(
            f"[COLLECT] done배치={stats['done_batches']}, 번역항목={stats['done_items']:,}, "
            f"미번역포함={stats['untranslated_items']:,}, glossary화자={stats['glossary_speakers']}, "
            f"고유BMP={stats['unique_bmp_chars']:,} (공백제외 {stats['unique_bmp_nonspace']:,}), "
            f"비BMP={stats['unique_non_bmp_chars']}"
        )
        if stats["skipped_unreadable"]:
            print(f"[WARN] 읽기 건너뜀: {stats['skipped_unreadable']}")
        if non_bmp_list:
            preview = ", ".join(f"{x['char']}({x['code']})x{x['count']}" for x in non_bmp_list[:20])
            print(f"[WARN] XFI(UTF-16LE u16) 미지원 비BMP 문자: {preview}")
        for size_key, rep in xfi_reports.items():
            if "missing_file" in rep:
                print(f"[XFI ${size_key}] 파일 없음: {rep['missing_file']}")
                continue
            m = rep["meta"]
            sp_note = "" if rep["has_ascii_space"] else " (참고: U+0020 미수록)"
            print(
                f"[XFI ${size_key}] 수록={m['count']:,}, 충족={rep['covered_unique']:,}, "
                f"누락(공백제외)={rep['missing_unique']:,}자 ({rep['missing_occurrences']:,}회) "
                f"분류={rep['missing_by_category']}{sp_note}"
            )
            if rep["missing_top"]:
                items_str = " ".join(
                    f"{x['char']}({x['code']})x{x['count']}" for x in rep["missing_top"]
                )
                more = (
                    f" ... 외 {rep['missing_unique'] - len(rep['missing_top'])}자"
                    if rep["missing_unique"] > len(rep["missing_top"])
                    else ""
                )
                print(f"  누락 상위: {items_str}{more}")
        if args.write_chars is not None and not incomplete:
            print(f"[WRITE] {written_chars:,}자 저장 완료 -> {args.write_chars}")
    if incomplete:
        print("확인할 번역이 비었거나 일부를 읽지 못했어요. 기존 글자표는 그대로예요.", file=sys.stderr)
    no_font = any("missing_file" in r or r.get("missing_unique", 0) for r in xfi_reports.values())
    return int(incomplete or bool(non_bmp_list) or (args.write_chars is None and no_font))


if __name__ == "__main__":
    raise SystemExit(main())
