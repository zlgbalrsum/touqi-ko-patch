"""대사 줄 높이에서 인물 그림의 왼쪽 · 오른쪽 끝을 재서 `translations/portrait-edges.json` 에 적어요.

    python tools/measure_portraits.py [--check] [--work-dir 재료를-갖춘-작업-폴더]

`tools/apply_translations.py` 가 이 표를 보고 대사를 인물 옆 빈 자리에 놓아요. 그림 이름은 해시로만 적어요.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from apply_translations import portrait_id
from pack import default_work_dir, load_index_and_map, read_entry_bytes, shareres_url

TEXT_TOP, TEXT_BOTTOM = 420, 536  # 세 줄 대사가 놓이는 높이(화면 540)
OUT = default_work_dir() / "translations" / "portrait-edges.json"


def measure(originals: Path) -> dict[str, list[int]]:
    entries, _, maps = load_index_and_map(originals)
    by_url = {e.url: e for e in entries}
    edges: dict[str, list[int]] = {}
    for m in maps:
        if "立绘/" not in m.path:
            continue
        alpha = np.asarray(Image.open(io.BytesIO(read_entry_bytes(by_url[shareres_url(m.hash_str)], originals))).convert("RGBA"))[:, :, 3]
        cols = np.flatnonzero((alpha[TEXT_TOP:TEXT_BOTTOM] > 40).any(axis=0))
        if alpha.shape != (540, 960) or not len(cols):
            continue
        # 같은 이름이 인물 폴더마다 있어요(게임이 폴더를 변수로 골라요). 가장 넓은 쪽에 맞춰요
        lo, hi = edges.get(portrait_id(m.path), (960, 0))
        edges[portrait_id(m.path)] = [min(lo, int(cols[0])), max(hi, int(cols[-1]))]
    return dict(sorted(edges.items()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--work-dir", type=Path, default=Path(os.environ.get("TOUQI_KO_DIR") or default_work_dir()))
    a = ap.parse_args()
    rows = measure(a.work_dir / "backups" / "original")
    text = '{"edges": {\n' + ",\n".join(f'"{k}": {json.dumps(v)}' for k, v in rows.items()) + "\n}}\n"
    if a.check:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("인물 그림 표가 맞아요" if same else "인물 그림 표가 낡았어요 — python tools/measure_portraits.py 를 돌려 주세요")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"인물 그림 {len(rows)}장을 쟀어요")
    return 0


if __name__ == "__main__":
    sys.exit(main())
