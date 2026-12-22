  // =========================================================================
  // 75. 설정 창 오른쪽 견본. 「적용」 전에 고른 값(draft)을 보여 줘요
  //   더 그릴 것은 addPreview(fn(box)) 로 등록해요.
  //   box = { x, y, w, h, tab, draft, pal, add(그림 조각) }. 좌표는 화면 기준이에요
  // =========================================================================
  function renderPreview(overlay, x, y, w, h, tab, draft) {
    var palette = paletteOf(draft.paused ? "original" : draft.theme);
    var box = {
      x: x, y: y, w: w, h: h, tab: tab, draft: draft, pal: palette,
      add: function (node) {
        overlay.addChild(node);
        return node;
      }
    };
    runHook("preview", box);
  }

  // 밑그림: 이름표와 대사 두 줄
  addPreview(function (box) {
    var modal = paletteOf(box.draft.theme).modal;
    var c = box.pal.colors;
    var bg = c.dialogBg || box.pal.modal.headerBg;
    var fg = c.dialogText || box.pal.modal.text;
    if (typeof root.SALGraphic === "function") {
      box.add(root.SALGraphic(4, [box.x, box.y, box.w, box.h, 12], rgbCol(modal.border, 255)));
      box.add(root.SALGraphic(4, [box.x + 2, box.y + 2, box.w - 4, box.h - 4, 10], rgbCol(modal.headerBg, 255)));
      box.add(root.SALGraphic(4, [box.x + 14, box.y + 92, box.w - 28, 116, 8], rgbCol(bg, 255)));
      box.add(root.SALGraphic(4, [box.x + 24, box.y + 72, 92, 34, 6], rgbCol(c.nameBg || bg, 255)));
    }
    [
      ["견본", 15, modal.text, 14, 14],
      ["이름", 17, c.nameText || fg, 50, 78],
      ["견본 대사예요. 이렇게 보여요.", 16, fg, 28, 122],
      ["눈이 편한지 봐 주세요.", 16, fg, 28, 122 + (box.draft.lineHeight - 39) + 30]
    ].forEach(function (t) {
      var lbl = makeUiText(t[0], t[1], t[2]);
      lbl.setPosition(box.x + t[3], box.y + t[4]);
      box.add(lbl);
    });
  });
