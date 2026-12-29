"""`[모드 설정]` 창을 게임 없이 그림으로 그려 봐요. 자리 · 겹침 · 색을 볼 때 써요(글자 모양은 게임과 달라요).

  python -B mods/tests/draw_window.py --out 폴더 [--cfg '{"shape":"maedan"}'] [--no-assets] [--all] [--keys down,down]

--all 은 아직 못 고르는 항목(ready:false)까지 다 켜서 그려요. --keys 는 탭마다 그 키를 누른 뒤의 모습이에요.
--skins 는 스킨이 그만큼일 때의 줄 배치를 봐요(모자라는 만큼 밤 판을 이름만 바꿔 더해요).
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingame import settings  # noqa: E402
from skins import shapes  # noqa: E402
from tests.node_suite import run_node_suite  # noqa: E402

PREVIEWS = Path(__file__).resolve().parent.parent / "assets" / "preview"
DUMP = r"""
const fs = require("fs");
const { buildHarness, openTab } = require(process.env.HARNESS);
const none = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
const before = (c) => {
  c.OnKeyDown = () => {};
  c.SAL_setElementScale = (item, sx, sy) => { item.sx = sx; item.sy = sy; };
};
const diskList = process.env.NO_ASSETS ? [] : JSON.parse(fs.readFileSync(process.env.WINDOW_DISK_FILE, "utf8"));
const ctx = buildHarness({ touqi_mod_cfg: process.env.WINDOW_CFG }, diskList, process.env.NO_ASSETS ? none : null, { before });
if (process.env.SHOW_ALL) {
  for (const o of ctx.__TOUQI_MODS__.schema.options) {
    delete o.ready;
    for (const v of o.values || []) if (!String(v.value).startsWith("mine")) delete v.ready;
  }
  ctx.__TOUQI_MODS__.loadCfg();
}
const CODE = { up: 265, down: 264, left: 263, right: 262, ok: 257 };
const tap = (name) => { for (const status of [1, 0]) ctx.OnKeyDown(JSON.stringify({ data: [{ key: CODE[name], status }] })); };
ctx.oaudio.update(); // 재료 자리(Asset/mod)는 첫 장면에 찾아요
const ui = openTab(ctx);
const flat = (list, dx, dy, alpha = 1) => list.filter((c) => c.visible !== false).flatMap((c) => {
  const ca = alpha * (c.alpha === undefined ? 1 : c.alpha);
  if (c._kind === "graphic") {
    const now = c.url ? { rect: c.url.info, shape: c.url.type, color: c.url.color } : c;
    const col = { r: now.color.r, g: now.color.g, b: now.color.b, a: Math.round(now.color.a * ca) };
    return [{ rect: [now.rect[0] + dx + (c.x || 0), now.rect[1] + dy + (c.y || 0), now.rect[2] * (c.sx || 1), now.rect[3] * (c.sy || 1)], r: now.shape === 4 ? now.rect[4] : 0, color: col }];
  }
  if (c.childList) return flat(c.childList, dx + c.x, dy + c.y, ca);
  if (c.text !== undefined) return [{ text: c.text, x: c.x + dx, y: c.y + dy, size: c.size, color: c.element.color, a: ca }];
  return c.imageUrl ? [{ image: c.imageUrl, x: c.x + dx, y: c.y + dy, scale: c.scale_x, grid: c.grid && [c.width, c.height] }] : [];
});
const out = {};
for (const t of ctx.__TOUQI_MODS__.schema.tabs) {
  ui.press(ui.btn("tab:" + t.id) ? "tab:" + t.id : t.label);
  (process.env.WINDOW_KEYS || "").split(",").filter(Boolean).forEach(tap);
  for (let i = 0; i < 40; i++) ctx.oaudio.update();
  const subtabs = ["공포·속도", "밝기·색조", "subtab:fx", "subtab:tone"].filter((lbl) => ui.btn(lbl));
  if (subtabs.length > 1) {
    subtabs.forEach((lbl, idx) => {
      ui.press(lbl);
      for (let i = 0; i < 40; i++) ctx.oaudio.update();
      out[`${t.id}-${idx + 1}`] = flat(ui.sys._touqiModal.childList, 0, 0);
    });
  } else {
    const pages = ui.texts().map((s) => /^1 \/ (\d+)$/.exec(s)).find(Boolean);
    for (let p = 1; p <= (pages ? Number(pages[1]) : 1); p++) {
      if (p > 1) ui.btns("▶").at(-1)._touqiClick();
      out[`${t.id}-${p}`] = flat(ui.sys._touqiModal.childList, 0, 0);
    }
  }
}
const errors = ctx.__TOUQI_MODS__.getStatus().errors;
if (errors.length) throw new Error(errors.join("\n"));
fs.writeFileSync(process.env.WINDOW_OUT, JSON.stringify(out));
console.log("{}");
"""


def paint(nodes: list[dict], art: dict[str, Image.Image], ground: Image.Image | None = None, font: str = "malgun.ttf") -> Image.Image:
    """무대가 적어 둔 것을 차례로 그려요."""
    img = ground.convert("RGB") if ground else Image.new("RGB", (960, 540), (90, 20, 16))
    for n in nodes:
        if "rect" in n:
            x, y, w, h = n["rect"]
            if w < 1 or h < 1:
                continue
            layer = Image.new("RGBA", img.size)
            box = (x, y, x + w - 1, y + h - 1)
            c = n["color"]
            ImageDraw.Draw(layer).rounded_rectangle(box, n["r"], fill=(c["r"], c["g"], c["b"], c["a"]))
            img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
        elif "text" in n:
            c = n["color"] or {"r": 255, "g": 0, "b": 255}
            # 게임은 창 화소로 또렷하게 그려요. 네 배로 적어 줄이고, 잰 너비(w)가 있으면 스킨의 장평까지 거기에 맞춰요
            face = ImageFont.truetype(font, n["size"] * 4)
            box = face.getbbox(n["text"] or " ")
            ink = Image.new("L", (max(4, int(box[2]) + 8), max(4, int(box[3]) + 8)))
            ImageDraw.Draw(ink).text((0, 0), n["text"], fill=255, font=face)
            wide = n["w"] * 4 / face.getlength(n["text"]) if n.get("w") and n["text"].strip() else 1
            ink = ink.resize((max(1, round(ink.width * wide / 4)), -(-ink.height // 4)), Image.Resampling.BOX)
            img.paste((c["r"], c["g"], c["b"]), (round(n["x"]), round(n["y"])), ink)
        elif (key := n["image"].split("Asset/mod/")[-1]) in art:
            src = art[key]
            k = n["scale"] / shapes.load()[key.split("/")[0][6:]]["density"]  # 게임에서는 22-density.js 가 나눠요
            size = tuple(n["grid"]) if n.get("grid") else (round(src.width * k), round(src.height * k))
            src = src.resize(size, Image.Resampling.LANCZOS)
            img.paste(src, (round(n["x"]), round(n["y"])), src)
        elif (pic := PREVIEWS / Path(n["image"]).name).is_file():
            src = Image.open(pic).convert("RGBA")
            if n["scale"] != 1:
                src = src.resize((round(src.width * n["scale"]), round(src.height * n["scale"])), Image.Resampling.BOX)
            img.paste(src, (round(n["x"]), round(n["y"])), src)
    return img


def main() -> int:
    ap = argparse.ArgumentParser(description="설정 창 그려 보기")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cfg", default="{}")
    ap.add_argument("--no-assets", action="store_true", help="그림 재료가 하나도 없는 PC 처럼")
    ap.add_argument("--all", action="store_true", help="아직 준비 중인 항목까지 다 켜서")
    ap.add_argument("--keys", default="", help="탭마다 누를 키(up,down,left,right,ok)")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="touqi_draw_") as tmp:
        js, dump, disk_fp = Path(tmp) / "dump.js", Path(tmp) / "dump.json", Path(tmp) / "disk.json"
        made = shapes.build(Path(tmp) / "cache")
        art = {n: Image.open(p).convert("RGBA") for m in made.values() for n, p in m.items()}
        js.write_text(DUMP, encoding="utf-8")
        disk_fp.write_text(json.dumps([f"Asset/mod/preview/{p.name}" for p in PREVIEWS.glob("*.png")] + sorted({f"Asset/mod/{n}" for m in made.values() for n in m})), encoding="utf-8")
        os.environ["WINDOW_DISK_FILE"] = str(disk_fp)
        os.environ.update(HARNESS=str(Path(__file__).with_name("engine_harness.js")), WINDOW_CFG=a.cfg, WINDOW_OUT=str(dump),
                          NO_ASSETS="1" if a.no_assets else "", SHOW_ALL="1" if a.all else "", WINDOW_KEYS=a.keys)
        run_node_suite(js)
        pages = json.loads(dump.read_text(encoding="utf-8"))
    for name, nodes in pages.items():
        paint(nodes, art).save(a.out / f"{name}.png")
    print(f"{len(pages)}장을 그렸어요: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
