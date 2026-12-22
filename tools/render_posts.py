#!/usr/bin/env python3
"""두칠괴담(頭七) 게시글 배너(Graphics/Other/帖子/, 960×76 투명 PNG) 일괄 한국어 식자 스크립트.

- 좌측 아이콘 영역(x=0..104)은 1픽셀도 건드리지 않고 원본 그대로 보존한다.
- 우측 텍스트 영역(x=105..959)을 투명 처리한 뒤, 각 원본에서 직접 샘플링한
  텍스트 색상(회분홍 비활성 vs 빨강 활성)과 크기에 맞춰 TTF로 렌더링한다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 기본 아이콘/텍스트 분할 X 좌표 (원작 35장 검증: 아이콘 max_x=89, 텍스트 min_x=110)
ICON_SPLIT_X = 105
TAG_FONT_PX = 24
TITLE_FONT_PX = 18
BADGE_FONT_PX = 18

# 고유 35장(post-01..post-35) 번역 테이블 — glossary.json 준수, 원문 직접 육안 확인
# 값: (말머리_또는_None, 제목, 배지_텍스트_또는_None)
POST_TRANSLATIONS: Dict[str, Tuple[Optional[str], str, Optional[str]]] = {
    "post-01.png": ("「토론」", "여러분 동네에도 이상한 신이 있나요?", None),
    "post-02.png": ("「심령 탐사」", "어긋난 얼굴", None),
    "post-03.png": ("「■■」", "우리 언니가 죽었어요", None),
    "post-04.png": ("「이야기」", "오늘은 조상님에 관한 이야기를 해 드릴게요", None),
    "post-05.png": ("「모집」", "7월 13일 폐허가 된 방화 대극장 탐험", None),
    "post-06.png": ("「도움」", "신감 속의 여동생", None),
    "post-07.png": ("「이야기」", "어릴 때 길거리 서커스를 본 적 있나요?", None),
    "post-08.png": ("「이야기」", "내 어린 시절의 그 소녀", None),
    "post-09.png": ("「도움」", "옆집에 사는 세 식구가 좀 이상해요…… (생방송)", None),
    "post-10.png": ("「토론」", "민속 괴담 정리", None),
    "post-11.png": ("「도움」", "옆집에 사는 세 식구가 좀 이상해요…… (생방송)", None),
    "post-12.png": ("「이야기」", "내 어린 시절의 그 소녀", None),
    "post-13.png": ("「이야기」", "어릴 때 길거리 서커스를 본 적 있나요?", None),
    "post-14.png": ("「도움」", "저 음도화를 만났는데 어떡하죠?", None),
    "post-15.png": ("「도움」", "여러분 전자 펫 게임기 해 보셨나요?", None),
    "post-16.png": ("「이야기」", "고향의 눈병 치료 민간요법", None),
    "post-17.png": ("「도움」", "신감 속의 여동생", None),
    "post-18.png": ("「공유」", "침대 밑에 있는 사람, 누구죠?", None),
    "post-19.png": ("「모집」", "7월 13일 폐허가 된 방화 대극장 탐험", "생방송"),
    "post-20.png": ("「이야기」", "천장 위의 엄마", None),
    "post-21.png": ("「도움」", "제 친구가 요즘 좀 이상해요……", None),
    "post-22.png": ("「이야기」", "검은 우물 밧줄", None),
    "post-23.png": ("「이야기」", "낙원", None),
    "post-24.png": ("「이야기」", "낙원", None),
    "post-25.png": ("「이야기」", "당신 눈에 비친 신상은 어떤 모습인가요", None),
    "post-26.png": ("「모집」", "7월 13일 폐허가 된 방화 대극장 탐험", None),
    "post-27.png": ("「도움」", "왕샤오밍이 두 번 죽었어요", None),
    "post-28.png": ("「토론」", "괴담 친구분들, 복전 백화점에 대해 아시나요?", None),
    "post-29.png": ("「토론」", "괴담 친구분들, 복전 백화점에 대해 아시나요?", None),
    "post-30.png": ("「토론」", "괴담 친구분들, 복전 백화점에 대해 아시나요?", None),
    "post-31.png": ("「토론」", "괴담 친구분들, 복전 백화점에 대해 아시나요?", None),
    "post-32.png": ("「이야기」", "숨바꼭질", None),
    "post-33.png": (None, "나의 일기", None),
    "post-34.png": (None, "숨바꼭질", None),
    "post-35.png": ("「도움」", "여러분 전자 펫 게임기 해 보셨나요?", None),
}


def sample_text_rgb(arr: np.ndarray, has_badge: bool) -> Tuple[int, int, int]:
    """원본 우측 텍스트 영역에서 대표 RGB를 직접 샘플링."""
    x_end = 540 if has_badge else arr.shape[1]
    sub = arr[:, ICON_SPLIT_X:x_end]
    mask = (sub[:, :, 3] >= 180) & (sub[:, :, 0] > 40)
    if not np.any(mask):
        mask = sub[:, :, 3] >= 80
    if not np.any(mask):
        return (176, 130, 125)
    rgb = np.percentile(sub[mask][:, :3], 90, axis=0)
    return (int(round(rgb[0])), int(round(rgb[1])), int(round(rgb[2])))


def render_alpha(font: ImageFont.FreeTypeFont, text: str, bold_x: int = 0) -> np.ndarray:
    pad = 12
    w = max(16, int(font.getlength(text)) + bold_x * len(text) + pad * 3)
    h = int(font.size) + pad * 2
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    cx = float(pad)
    for ch in text:
        for bx in range(bold_x + 1):
            d.text((cx + bx, pad), ch, font=font, fill=255)
        cx += font.getlength(ch) + (bold_x if ord(ch) > 127 else 0)
    arr = np.array(im, dtype=np.uint8)
    ys, xs = np.where(arr > 0)
    if len(xs) == 0:
        return np.zeros((1, 1), dtype=np.uint8)
    return arr[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]


def blit_alpha(canvas: Image.Image, alpha: np.ndarray, rgb: Tuple[int, int, int], x: int, y: int) -> None:
    h, w = alpha.shape
    g = np.empty((h, w, 4), dtype=np.uint8)
    g[:, :, 0] = rgb[0]
    g[:, :, 1] = rgb[1]
    g[:, :, 2] = rgb[2]
    g[:, :, 3] = alpha
    canvas.alpha_composite(Image.fromarray(g, mode="RGBA"), (x, y))


def draw_live_badge(canvas: Image.Image, font: ImageFont.FreeTypeFont, label: str, x: int, cy: int) -> int:
    """post-19 원작 미니 배지 스타일(검정 2px 테두리, (158,17,0) 바탕, (246,53,0) 글씨)."""
    alpha = render_alpha(font, label, bold_x=0)
    th, tw = alpha.shape
    bw = max(70, tw + 16)
    bh = 29
    y0 = cy - bh // 2
    d = ImageDraw.Draw(canvas)
    d.rectangle([x, y0, x + bw - 1, y0 + bh - 1], fill=(158, 17, 0, 255), outline=(0, 0, 0, 250), width=2)
    tx = x + (bw - tw) // 2
    ty = y0 + (bh - th) // 2
    blit_alpha(canvas, alpha, (246, 53, 0), tx, ty)
    return bw


def process_all(src_dir: str, dst_dir: str, ttf_path: str) -> List[Dict[str, object]]:
    os.makedirs(dst_dir, exist_ok=True)
    f_tag = ImageFont.truetype(ttf_path, TAG_FONT_PX)
    f_title = ImageFont.truetype(ttf_path, TITLE_FONT_PX)
    f_badge = ImageFont.truetype(ttf_path, BADGE_FONT_PX)

    manifest_path = os.path.join(src_dir, "manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as f:
        src_list = json.load(f)

    report: List[Dict[str, object]] = []
    for item in src_list:
        fn = item["file"]
        if fn not in POST_TRANSLATIONS:
            raise KeyError(f"번역 테이블에 누락된 게시글 파일: {fn}")
        tag, title, badge = POST_TRANSLATIONS[fn]

        orig = Image.open(os.path.join(src_dir, fn)).convert("RGBA")
        oarr = np.array(orig, dtype=np.uint8)
        h, w, _ = oarr.shape
        if (w, h) != (960, 76):
            raise ValueError(f"{fn}: 예상 해상도 960x76과 다름 ({w}x{h})")

        rgb = sample_text_rgb(oarr, has_badge=badge is not None)
        # 활성 빨강 계열과 비활성 회분홍 계열 구분 (빨강은 1px 볼드로 원작 굵기 유지)
        is_active = rgb[0] >= 220 and rgb[1] <= 40

        out_arr = oarr.copy()
        out_arr[:, ICON_SPLIT_X:, :] = 0
        canvas = Image.fromarray(out_arr, mode="RGBA")

        # 원작 기준: 말머리 y_mid ≈ 37, 제목 y_mid ≈ 38.5
        cur_x = 112 if tag else 120
        if tag:
            ta = render_alpha(f_tag, tag, bold_x=1 if is_active else 0)
            ty = int(round(37.5 - ta.shape[0] / 2.0))
            blit_alpha(canvas, ta, rgb, cur_x, ty)
            cur_x += ta.shape[1] + 14

        tia = render_alpha(f_title, title, bold_x=0)
        tiy = int(round(38.5 - tia.shape[0] / 2.0))
        blit_alpha(canvas, tia, rgb, cur_x, tiy)
        cur_x += tia.shape[1]

        if badge:
            cur_x += 18
            bw = draw_live_badge(canvas, f_badge, badge, cur_x, 37)
            cur_x += bw

        if cur_x > 940:
            raise ValueError(f"{fn}: 렌더된 텍스트 너비 초과 (end_x={cur_x})")

        final_arr = np.array(canvas, dtype=np.uint8)
        # 좌측 아이콘 영역 100% 보존 검증
        if not np.array_equal(final_arr[:, :ICON_SPLIT_X], oarr[:, :ICON_SPLIT_X]):
            raise AssertionError(f"{fn}: 좌측 아이콘 영역 변형 감지")

        out_path = os.path.join(dst_dir, fn)
        canvas.save(out_path, format="PNG", compress_level=9)
        report.append({
            "file": fn,
            "dup_path_count": item["dup_path_count"],
            "rgb": list(rgb),
            "active": is_active,
            "end_x": cur_x,
            "bytes": os.path.getsize(out_path),
            "has_badge": badge is not None,
        })
    return report


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="게시글 배너(帖子) 35장 일괄 한국어 식자")
    ap.add_argument("--src-dir", required=True, help="원본 고유 posts/ 폴더 (manifest.json 포함)")
    ap.add_argument("--dst-dir", required=True, help="출력 폴더")
    ap.add_argument("--ttf", required=True, help="렌더링할 TTF 경로")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    rep = process_all(args.src_dir, args.dst_dir, args.ttf)
    total_paths = sum(int(r["dup_path_count"]) for r in rep)
    total_bytes = sum(int(r["bytes"]) for r in rep)
    max_x = max(int(r["end_x"]) for r in rep)
    active_cnt = sum(1 for r in rep if r["active"])
    print(json.dumps({
        "count": len(rep),
        "active_red": active_cnt,
        "inactive_gray": len(rep) - active_cnt,
        "total_mapped_paths": total_paths,
        "total_bytes": total_bytes,
        "max_end_x": max_x,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
