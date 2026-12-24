"""찍어 둔 시험 무늬 사진에서 그리기 배율과 또렷함을 재요. 게임을 켜지 않아요.

    python measure.py <items.json> <사진.png> [창 가로 창 세로]

창 크기는 게임을 켤 때의 안쪽 화소예요(처음 값 1722x966). 960x540 이 그 안에 비율대로 가운데 놓인다고 보고 자리를 셈해요."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

items = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["items"]
a = np.asarray(Image.open(sys.argv[2]).convert("L")).astype(float)
W, H = map(int, sys.argv[3:5]) if len(sys.argv) > 4 else (1722, 966)
S = min(W / 960, H / 540)
ox, oy = (W - 960 * S) / 2, (H - 540 * S) / 2
print(f"배율 {S:.4f} · 밀림 {ox:.2f}, {oy:.2f}")


def crop(i):
    x0, x1 = (round(v * S + ox) for v in (i["x"], i["x"] + i["w"]))
    y0, y1 = (round(v * S + oy) for v in (i["y"], i["y"] + i["h"]))
    return a[y0 + 3:y1 - 3, x0 + 3:x1 - 3]


for i in items:
    name, c = i["id"], crop(i)
    if min(c.shape) < 4:
        continue
    if name.startswith("모서리"):
        x = (i["x"] + 30) * S + ox
        row = a[round((i["y"] + 15) * S + oy), int(x) - 8:int(x) + 9]
        print(f"{name}: 있어야 할 자리 {x:.1f} · 잰 자리 {int(x) - 8 + int(np.argmax(row >= 128))}")
    elif name.startswith(("가는", "한칸", "반투명", "자르기", "효과판", "축소")):
        print(f"{name}: 줄 대비(흩어짐) {c.std():.0f} · 평균 {c.mean():.0f}")
    elif name.startswith(("글자그림", "엔진글꼴")):
        gx, ink = np.abs(np.diff(c, axis=1)), c > 20
        print(f"{name}: 가장자리 기울기 {np.percentile(gx[gx > 8], 90):.0f} · 흐린 화소 {100 * ((c > 25) & (c < 230)).sum() / max(1, ink.sum()):.0f}%")
