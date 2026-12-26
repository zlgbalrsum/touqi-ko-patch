#!/usr/bin/env python3
"""꼴 스킨 미리보기 — 게임을 켜지 않고, 진짜 엔진 대본이 놓은 자리에 구운 그림과 글자를 그려요. 만드는 사람만 써요.

  python -B tools/preview_shapes.py --out 폴더                       # 꼴마다 「원작 자리 / 스킨」 한 장씩
  python -B tools/preview_shapes.py --out 폴더 --colors              # 꼴 × 색 스킨
  python -B tools/preview_shapes.py --out 폴더 --tune                # 자간 · 줄 간격의 처음 값과 끝 값
  python -B tools/preview_shapes.py --out 폴더 --edge                # 끝자리 대사 · 긴 이름
  (더하기) --shape realna   --scale 1.196

원본 백업(`TOUQI_KO_DIR` 이나 저장소의 `backups/original`)의 엔진 대본이 있어야 해요. 원작 그림은 싣지 않고 자리만 칸으로 보여 줘요.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MODS = ROOT / "mods"
sys.path[:0] = [str(MODS), str(ROOT / "tools")]
from ingame import settings, xor_codec  # noqa: E402
from skins import screens, shapes  # noqa: E402

FONTS = MODS / "assets" / "fonts"
ORIGINALS = Path(os.environ.get("TOUQI_KO_DIR") or ROOT) / "backups" / "original"
BEST = {"realga": "original", "realna": "jijeon", "realda": "jijeon"}
TITLES = {"short": "짧은 대사", "three": "세 줄 대사", "four": "네 줄 대사", "fourwide": "네 줄 대사(오른쪽)", "name12": "가장 긴 이름", "name8": "여덟 자 이름", "farleft": "왼쪽에서 시작하는 대사",
          "wide": "넓은 해설", "narrow": "이름 없는 해설", "live": "생방송", "ghost": "귀왕 장면", "choice2": "선택지 · 남은 시간 절반", "choice4": "선택지 넷", "log": "대사 기록",
          "menu": "메뉴", "save": "저장", "setting": "설정"}
LOW = ("short", "three", "four", "fourwide", "name12", "name8", "farleft", "wide", "narrow", "live", "ghost")


def ui(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", size)


def scenes(jobs: list[dict]) -> dict:
    with tempfile.TemporaryDirectory(prefix="touqi_preview_") as tmp:
        t = Path(tmp)
        (t / "e.js").write_text(xor_codec.decrypt_engine_cg((ORIGINALS / "engine.cg").read_bytes())[0], encoding="utf-8", newline="")
        (t / "r.js").write_text(settings.load_runtime_js(), encoding="utf-8")
        (t / "jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
        env = os.environ | {"REAL_ENGINE": str(t / "e.js"), "ENGINE_HARNESS_RUNTIME": str(t / "r.js"), "FONT_ROOT": str(FONTS), "JOBS": str(t / "jobs.json"), "OUT": str(t / "o.json"),
                            "SHAPES": json.dumps(shapes.runtime_source(), ensure_ascii=False)}
        p = subprocess.run(["node", str(MODS / "tests" / "shape_scenes.js")], capture_output=True, text=True, encoding="utf-8", env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.returncode:
            raise SystemExit("장면을 못 만들었어요:\n" + "\n".join(line[:300] for line in p.stderr.splitlines()[-25:]))
        return json.loads((t / "o.json").read_text(encoding="utf-8"))


class Letters:
    def __init__(self, xfi: Path, pages: str, cell: int):
        raw = xfi.read_bytes()
        cols, rows, _, _, count = struct.unpack_from("<5i", raw)
        self.cells, self.pages, self.path, self.cell = {}, {}, pages, cell
        for i in range(count):
            idx, w, _h, cp = struct.unpack_from("<iiiH", raw, 20 + 14 * i)
            page, rest = divmod(idx, cols * rows)
            self.cells[chr(cp)] = (page, rest % cols * cell, rest // cols * cell, w)

    def get(self, ch: str):
        if ch not in self.cells:
            return None
        page, x, y, w = self.cells[ch]
        if page not in self.pages:
            im = Image.open(self.path.format(page + 1))
            self.pages[page] = im.convert("RGBA").getchannel("A") if im.mode in ("RGBA", "LA", "P") else im.convert("L")
        return self.pages[page].crop((x, y, x + self.cell, y + self.cell)), w


class Painter:
    def __init__(self, data: dict, scale: float):
        self.data, self.k = data, scale
        self.files = {n: p for files in shapes.build(MODS / "skins" / "cache").values() for n, p in files.items()}
        self.fonts = {n: Letters(FONTS / n / "52.xfi", str(FONTS / n / "52-{}.png"), 52) for n in ("notosanshd", "notoserifhd")}
        self.fonts["game"] = Letters(FONTS / "notosans" / "26.xfi", str(FONTS / "notosans" / "regular" / "26-{}.png"), 26)
        self.missing: set[str] = set()

    def put(self, canvas, im: Image.Image, x: float, y: float, sx: float, sy: float, alpha: float = 1.0, box=None) -> None:
        k = self.k
        fx, fy = sx * k, sy * k
        if not (0 < fx < float("inf") and 0 < fy < float("inf") and alpha > 0 and im.width and im.height):
            return
        x0, y0 = int(np.floor(x * k)) - 1, int(np.floor(y * k)) - 1
        w, h = int(np.ceil(im.width * fx)) + 3, int(np.ceil(im.height * fy)) + 3
        pad = Image.new("RGBA", (im.width + 2, im.height + 2), 0)
        pad.paste(im, (1, 1))
        pre = np.asarray(pad, dtype=np.float32).copy()
        pre[..., :3] *= pre[..., 3:] / 255
        turn = (1 / fx, 0, (x0 - x * k) / fx + 1, 0, 1 / fy, (y0 - y * k) / fy + 1)
        got = np.dstack([np.asarray(Image.fromarray(pre[..., c]).transform((w, h), Image.Transform.AFFINE, turn, Image.Resampling.BILINEAR)) for c in range(4)]) * alpha
        high, wide = canvas.shape[:2]
        a, b, c, d = max(0, x0), max(0, y0), min(wide, x0 + w), min(high, y0 + h)
        if box:
            a, b, c, d = max(a, int(box[0] * k)), max(b, int(box[1] * k)), min(c, int(box[2] * k)), min(d, int(box[3] * k))
        if c > a and d > b:
            part = got[b - y0:d - y0, a - x0:c - x0]
            canvas[b:d, a:c] = canvas[b:d, a:c] * (1 - part[..., 3:] / 255) + part[..., :3]

    def words(self, canvas, it: dict, box=None) -> None:
        letters = self.fonts["notoserifhd" if "notoserif" in it["face"] else "notosanshd" if it["face"] else "game"]
        shrink = 1 if it["face"] else min(1, it["size"] / 26)  # 게임 글꼴은 부른 크기(18 · 26)대로 놓아요
        x, color = it["x"], (it["c"]["r"], it["c"]["g"], it["c"]["b"])
        for ch in it["text"]:
            got = letters.get(ch)
            if got is None:
                if ch != " ":
                    self.missing.add(ch)
                x += 13 * it["sx"] * shrink
                continue
            im = Image.new("RGBA", got[0].size, color + (0,))
            im.putalpha(got[0])
            self.put(canvas, im, x, it["y"], it["sx"] * shrink, it["sy"] * shrink, it["a"], box)
            x += got[1] * it["sx"] * shrink

    def holder(self, canvas, it: dict) -> None:
        """원작 그림은 싣지 않아요. 놓이는 자리와 붉은 색감만 칸으로 보여 줘요."""
        name = it["url"].split("/")[-1].lower()
        w, h = it["w"] or 100, it["h"] or 50
        im = Image.new("RGBA", (w, h), 0)
        d = ImageDraw.Draw(im)
        dark, red, wall = (0, 0, 0, 255), (92, 14, 14, 255), (120, 6, 0, 230)
        label = it.get("label", "")
        if "鬼王" in it["url"]:
            d.rectangle((0, 393, 960, 444), fill=(0, 0, 0, 128))
        elif "对话框" in name and "直播" in name:
            d.rectangle((20, 0, 939, 161), fill=(16, 5, 2, 255))
            d.rectangle((20, 0, 939, 41), fill=wall)
        elif "对话框" in name:
            d.rectangle((124, 36, 836, h), fill=wall)
            if name[3:4] in "12":
                nx = 232 if name[3] == "1" else 555
                d.rectangle((nx, 4, nx + 157, 54), fill=(90, 4, 0, 255))
        elif name == "菜单.png":
            d.rectangle((29, 59, 916, 481), fill=dark), d.rectangle((29, 59, 916, 102), fill=wall), d.rectangle((34, 110, 902, 472), outline=wall, width=4)
        elif name == "档案.png":
            d.rectangle((26, 30, 936, 509), fill=dark), d.rectangle((26, 30, 936, 89), fill=wall)
        elif name == "设置.png":
            d.rectangle((31, 27, 932, 388), fill=dark), d.rectangle((47, 40, 916, 376), fill=wall)
            d.ellipse((755, 180, 920, 352), outline=(210, 170, 160, 210), width=2)
        elif name == "回顾.png":
            d.rectangle((240, 31, 714, 508), fill=wall), d.rectangle((253, 47, 700, 492), fill=dark)
        elif "档案按钮" in name:
            d.rectangle((0, 0, 203, 114), outline=wall), d.rectangle((0, 118, 203, 140), fill=wall), d.rectangle((0, 144, 203, 164), fill=wall)
        elif "限时条" in name or "滚动条" in name:
            for n in range(6):
                x = 18 + n * 49.6
                d.ellipse((x - 17, 1, x + 17, 35), outline=(10, 0, 0, 255) if "a." in name else None, fill=(10, 0, 0, 255) if "b." in name else None, width=3)
        elif "__shot" in it["url"]:
            return
        else:
            for off, on, words, *_ in screens.MENU:
                if name in (off.lower() + ".png", on.lower() + ".png"):
                    label = words
            d.rectangle((0, 0, min(w, 217) - 1, min(h, 64) - 1 if w == 222 else h - 1), fill=red if w == 222 else wall)
        if it.get("clip"):
            cw, ch, cx, cy = it["clip"]
            im = im.crop((round(cx), round(cy), round(cx + cw), round(cy + ch)))
        self.put(canvas, im, it["x"], it["y"], it["sx"], it["sy"], it["a"])
        if label:
            glyphs = [self.fonts["game"].get(c) for c in label]
            wide = sum(g[1] if g else 13 for g in glyphs)
            grey = 20 if w == 222 else 255
            self.words(canvas, {"face": "", "size": 26, "text": label, "x": it["x"] + (min(w, 217) - wide) / 2, "y": it["y"] + ((64 if w == 222 else h) - 26) / 2 - 2, "sx": 1, "sy": 1, "a": 1, "c": {"r": grey, "g": grey, "b": grey}})

    def draw(self, job: str, name: str) -> Image.Image:
        got, k = self.data[job][name], self.k
        w, h = round(960 * k), round(540 * k)
        y = np.linspace(0, 1, h)[:, None, None]
        ground = (np.array((112, 118, 128)) * (1 - y) + np.array((70, 72, 84)) * y).repeat(w, 1).astype(np.uint8)
        im = Image.fromarray(ground)
        d = ImageDraw.Draw(im)
        for x in (150, 660):
            d.ellipse([x * k, 120 * k, (x + 120) * k, 250 * k], fill=(150, 150, 158))
            d.rounded_rectangle([(x - 50) * k, 255 * k, (x + 170) * k, 620 * k], 60 * k, fill=(150, 150, 158))
        canvas = np.asarray(im.filter(ImageFilter.GaussianBlur(2 * k)), dtype=np.float32).copy()
        view = got.get("view")
        box = (view[0], view[1], view[0] + view[2], view[1] + view[3]) if view else None
        for it in got["parts"]:
            if it.get("clip") and any(round(v) <= 0 for v in it["clip"][:2]):
                continue
            if it["k"] == "text":
                self.words(canvas, it, box)
            elif it["k"] == "graphic":
                gw, gh = max(1, round(it["w"])), max(1, round(it["h"]))
                col = it["c"]
                ga = round(col.get("a", 255) * it["a"])
                gim = Image.new("RGBA", (gw, gh), 0)
                if it.get("r", 0) > 0:
                    ImageDraw.Draw(gim).rounded_rectangle((0, 0, gw - 1, gh - 1), radius=it["r"], fill=(col["r"], col["g"], col["b"], ga))
                else:
                    ImageDraw.Draw(gim).rectangle((0, 0, gw - 1, gh - 1), fill=(col["r"], col["g"], col["b"], ga))
                self.put(canvas, gim, it["x"], it["y"], 1, 1, 1.0, box)
            elif "shape_" in it["url"]:
                pic = Image.open(self.files[it["url"].split("Asset/mod/")[-1]]).convert("RGBA")
                if it.get("clip"):
                    cw, ch, cx, cy = it["clip"]
                    if round(cx) >= pic.width or round(cy) >= pic.height:
                        continue
                    pic = pic.crop((round(cx), round(cy), min(pic.width, round(cx + cw)), min(pic.height, round(cy + ch))))
                self.put(canvas, pic, it["x"], it["y"], it["sx"], it["sy"], it["a"])
            elif "__shot" in it["url"]:
                cw, ch = (it.get("clip") or [201, 113])[:2]
                self.put(canvas, Image.new("RGBA", (round(cw), round(ch)), (96, 100, 110, 255)),
                         it["x"], it["y"], it["sx"], it["sy"], it["a"])
            else:
                self.holder(canvas, it)
        out = Image.fromarray(np.clip(np.rint(canvas), 0, 255).astype(np.uint8))
        return out.crop((0, round(290 * k), w, h)) if name in LOW else out


def label(im: Image.Image, words: str, size: int = 18) -> Image.Image:
    out = Image.new("RGB", (im.width, im.height + size + 12), (245, 242, 236))
    out.paste(im, (0, size + 12))
    ImageDraw.Draw(out).text((8, 4), words, font=ui(size), fill=(40, 30, 30))
    return out


def grid(cells: list[Image.Image], cols: int, gap: int = 10) -> Image.Image:
    rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
    out = Image.new("RGB", (max(sum(c.width + gap for c in r) for r in rows) + gap, sum(max(c.height for c in r) + gap for r in rows) + gap), (245, 242, 236))
    y = gap
    for r in rows:
        x = gap
        for c in r:
            out.paste(c, (x, y))
            x += c.width + gap
        y += max(c.height for c in r) + gap
    return out


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="꼴 스킨 미리보기(게임을 안 켜요)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--shape", action="append")
    ap.add_argument("--scale", type=float, default=1.196)
    ap.add_argument("--scenes", nargs="*")
    ap.add_argument("--colors", action="store_true")
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--edge", action="store_true")
    a = ap.parse_args(argv)
    if not (ORIGINALS / "engine.cg").is_file():
        ap.error("원본 엔진을 찾지 못했어요. 재료가 든 작업 폴더를 TOUQI_KO_DIR로 지정해 주세요.")
    if not np.isfinite(a.scale) or a.scale <= 0:
        ap.error("미리보기 배율은 0보다 큰 수여야 해요.")
    a.out.mkdir(parents=True, exist_ok=True)
    names = {k: s["name"] for k, s in shapes.load().items() if s["status"] == "ready"}
    ids = a.shape or list(names)

    def run(jobs: list[tuple[str, dict]], wanted: list[str]) -> Painter:
        p = Painter(scenes([{"id": i, "cfg": c, "scenes": wanted} for i, c in jobs]), a.scale)
        for job, got in p.data.items():
            for name, s in got.items():
                if s["errors"]:
                    print(f"  오류 {job} {name}: {s['errors']}")
        return p

    def save(im: Image.Image, name: str) -> None:
        im.save(a.out / name, optimize=True)
        print(f"  {a.out / name} {im.width}×{im.height}")

    if a.colors:
        colors = list(shapes.runtime_source()["colors"])
        wanted = a.scenes or ["three", "choice4", "menu", "save"]
        for sid in ids:
            p = run([(c, {"shape": sid, "theme": c}) for c in colors], wanted)
            save(grid([label(p.draw(c, s), f"{names.get(sid, sid)} × {c} · {TITLES[s]}", 15) for c in colors for s in wanted], len(wanted)), f"색-{names.get(sid, sid)}.png")
    elif a.tune:
        tunes = (("자간 -4", {"letterSpacing": -4}), ("처음 값", {}), ("자간 10", {"letterSpacing": 10}), ("줄 간격 32", {"lineHeight": 32}), ("줄 간격 60", {"lineHeight": 60}))
        wanted = a.scenes or ["three", "name8", "choice4", "log"]
        for sid in ids:
            p = run([(t, {"shape": sid, "theme": BEST.get(sid, "original")} | c) for t, c in tunes], wanted)
            save(grid([label(p.draw(t, s), f"{t} · {TITLES[s]}", 15) for s in wanted for t, _ in tunes], len(tunes)), f"자간-줄간격-{names.get(sid, sid)}.png")
    else:
        wanted = a.scenes or (["four", "fourwide", "name12", "name8", "farleft", "wide", "narrow", "live", "ghost"] if a.edge else ["three", "choice2", "choice4", "menu", "save", "setting", "log"])
        p = run([("original", {"theme": "original"})] + [(s, {"shape": s, "theme": BEST.get(s, "original")}) for s in ids], wanted)
        for sid in ids:
            save(grid([im for s in wanted for im in (label(p.draw("original", s), f"원작(자리만 표시) · {TITLES[s]}"), label(p.draw(sid, s), f"{names.get(sid, sid)} · {TITLES[s]}"))], 2),
                 f"{'끝자리' if a.edge else '견줌'}-{names.get(sid, sid)}.png")
        if p.missing:
            print("  글꼴에 없는 글자: " + "".join(sorted(p.missing)))
    return 0


if __name__ == "__main__":
    os.environ["TOUQI_SHAPE_SAMPLES"] = "1"
    raise SystemExit(main())
