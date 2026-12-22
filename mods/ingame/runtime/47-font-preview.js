  // =========================================================================
  // 47. 「글자」 탭 견본 — 고른 글꼴 그림 한 줄, 색 · 자간 · 그림자 한 줄
  //   글꼴은 다시 켜야 바뀌어서, 미리 그려 둔 그림(preview/font-*.png)으로 보여 줘요
  // =========================================================================
  var FONT_PREVIEW_TOP = 212; // 75-preview.js 의 밑그림이 여기까지 와요

  function drawFontPreview(box) {
    var d = box.draft;
    if (box.tab !== "text" || d.paused) return;
    if (typeof root.SALGraphic === "function") {
      box.add(root.SALGraphic(4, [box.x + 14, box.y + FONT_PREVIEW_TOP, box.w - 28, 56, 8],
        rgbCol(box.pal.colors.dialogBg || box.pal.modal.headerBg, 255)));
    }
    var url = probeModFile("preview/font-" + (d.font === "pixel" ? "pixel" : d.font + "-" + fontVariant(d)) + ".png");
    if (url && typeof root.OBitmap === "function") {
      var img = new root.OBitmap(url);
      img.setPosition(box.x + 24, box.y + FONT_PREVIEW_TOP + 3);
      box.add(img);
    }
    var rgb = dialogRgb(d) || [192, 192, 192];
    var gap = shrinkWidth(22, spacingFor(d, d.font, d.fontSize));
    var glyphs = "글자 색과 사이".split("");
    function line(color, alpha, shift) {
      var x = box.x + 28 + shift;
      glyphs.forEach(function (ch) {
        if (ch === " ") {
          x += Math.round(gap / 2);
          return;
        }
        var t = makeUiText(ch, 20, color);
        if (alpha !== 255) t.setColor(rgbCol(color, alpha));
        t.setPosition(x, box.y + FONT_PREVIEW_TOP + 29 + shift);
        box.add(t);
        x += gap;
      });
    }
    if (SHADOW_ALPHA[d.textShadow]) line([0, 0, 0], SHADOW_ALPHA[d.textShadow], SHADOW_SHIFT);
    line(rgb, 255, 0);
  }

  // 견본은 등록한 순서대로 그려져요. 밑그림(75번) 위에 얹히게 첫 화면이 돈 뒤에 등록해요
  var fontPreviewReady = false;
  onTick(function () {
    if (fontPreviewReady) return;
    fontPreviewReady = true;
    addPreview(drawFontPreview);
  });
