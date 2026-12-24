"""컴패니언의 인물 설명 · 용어 풀이(`translations/companion-notes.json`)를 만들어요.

- 글의 원본은 `tools/companion_notes.json` 이에요. 번역하면서 적은 메모(`glossary.json` 의 note)는 배포하지 않아요.
- 이름 · 갈래는 `glossary.json` 에서 가져와요. 이름을 바꾸면 이 도구만 다시 돌리면 돼요.
- 적지 않은 인물이나 용어가 있거나 작업용 말이 섞이면 멈춰요. 그래서 새 메모가 모르는 사이에 나가지 않아요.

    python tools/build_companion_notes.py            # 만들기
    python tools/build_companion_notes.py --check    # 그대로인지만 보기
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path

import mods_link
from pack import default_work_dir

SOURCE = Path(__file__).with_name("companion_notes.json")
NAME = "companion-notes.json"
CATEGORIES = {"person", "nickname", "role", "unknown", "system", "folklore", "place", "org", "forum", "item", "title", "ui"}   # 컴패니언 app.js 의 이름표와 같아요
SLOT_RE = re.compile(r"\{([^{}]+)\}")
# 번역하는 사람끼리만 쓰는 말. 하나라도 있으면 내보내지 않아요
INTERNAL_RE = re.compile(
    r"번역|통일|표기|병용|혼용|고정|유지|구분|허용|금지|적용|일치|주의|해요체|합쇼체|반말|존댓말|동음이의|성씨|표준음|"
    r"금칙어|플랫폼|제어코드|비화자|화자|축약|약칭|유저|원문|반각|전각|구어체|동적|띄어쓰기|문맥|오타|미확인|확인 필요|TODO|FIXME|"
    r"\\[a-z]\[|\.(?:json|py|md|png|jpe?g|webp|txt|js|html|css|bat|zip|log|csv)\b|https?:|@|[A-Za-z]:[/\\]|\\\\|[A-Za-z_.-]*/[A-Za-z_]|[a-zü]*[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]",
    re.I,
)


def build(work_dir: Path) -> dict:
    glossary = json.loads((work_dir / "translations" / "glossary.json").read_text(encoding="utf-8"))
    notes = json.loads(SOURCE.read_text(encoding="utf-8"))
    speakers = {zh: row for zh, row in glossary["speakers"].items() if row.get("category") != "code"}
    terms = {row["zh"]: row for row in glossary["terms"]}
    problems: list[str] = []
    for kind, want, have in (("인물", speakers, notes["speakers"]), ("용어", terms, notes["terms"])):
        problems += [f"{kind} 설명이 아직 없어요(없으면 빈 글로 적어요): {zh}" for zh in want if zh not in have]
        problems += [f"용어집에 없는 {kind}이에요: {zh}" for zh in have if zh not in want]
        for zh, text in have.items():
            hit = INTERNAL_RE.search(text)
            if re.search(r"[{}]", SLOT_RE.sub("", text)):
                problems.append(f"중괄호 짝이 안 맞아요: {zh} — {text}")
            if hit:
                problems.append(f"작업용 말이 섞였어요({hit.group()}): {zh} — {text}")
            problems += [f"모르는 인물을 가리켜요: {zh} → {ref}" for ref in SLOT_RE.findall(text) if ref not in speakers]
    problems += [f"용어 풀이가 비었어요: {zh}" for zh, text in notes["terms"].items() if not text.strip()]
    problems += [f"모르는 갈래예요: {zh} — {row['category']}" for zh, row in [*speakers.items(), *terms.items()] if row["category"] not in CATEGORIES]
    if len(terms) != len(glossary["terms"]):
        problems.append("용어집에 같은 용어가 두 번 있어요")
    if problems:
        raise ValueError("\n".join(problems))
    return {
        "schema_version": 1,
        "speakers": {zh: {"category": row["category"], "note": notes["speakers"][zh]} for zh, row in speakers.items()},
        "terms": [
            {"zh": zh, "ko": row["ko"], "ko_hanja": row.get("ko_hanja") or row["ko"], "category": row["category"], "note": notes["terms"][zh]}
            for zh, row in terms.items()
        ],
    }


def render(work_dir: Path) -> bytes:
    return (json.dumps(build(work_dir), ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--work-dir", type=Path, default=default_work_dir())
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    out = args.work_dir / "translations" / NAME
    try:
        raw = render(args.work_dir)
    except ValueError as exc:
        print(f"[오류] {exc}", file=sys.stderr)
        return 1
    if args.check:
        if not out.is_file() or out.read_bytes().replace(b"\r\n", b"\n") != raw:
            print(f"[오류] {NAME} 이 낡았어요 — python tools/build_companion_notes.py 를 돌려 주세요.", file=sys.stderr)
            return 1
    else:
        mods_link.write_atomic(out, raw)
    obj = json.loads(raw)
    print(f"[PASS] 인물 설명 {sum(bool(r['note']) for r in obj['speakers'].values())}/{len(obj['speakers'])}명 · 용어 풀이 {len(obj['terms'])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
