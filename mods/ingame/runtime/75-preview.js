  // =========================================================================
  // 75. 설정 창 오른쪽 견본. 「적용」 전에 고른 값(draft)을 보여 줘요
  //   여기서 그리는 것: 스킨과 부분별 색 · 글자 색 · 자간 · 줄 간격 · 외곽선 · 그림자 · 대화 창 진하기 · 글꼴 견본 그림 ·
  //   화면 어둡게 · 노란 기 · 번쩍임 색 · 대사 속도. 더 그릴 것은 addPreview(fn(box)) 로 등록하면 이 위에 얹혀요.
  //   box = { x, y, w, h, tab, draft, pal, add(그림 조각) }. 좌표는 화면 기준이고, 「잠깐 끄기」 면 draft 가 원작이에요
  // =========================================================================
  var FLASH_ORIGINAL = [255, 0, 0]; // 원작 번쩍임은 거의 순적색이에요
  var SAMPLE_LINES = ["견본 대사예요.", "편히 읽혀요?"];
  var typing = null; // 색·효과 탭: 대사 속도대로 견본 글자를 찍어요

  function setNodeVisible(node, flag) {
    if (!node) return;
    try {
      if (typeof node.setVisible === "function") {
        node.setVisible(Boolean(flag));
      } else {
        node.visible = Boolean(flag);
        if (node.element && typeof root.SAL_setElementVisible === "function") {
          root.SAL_setElementVisible(node.element, Boolean(flag));
        }
      }
    } catch (_e) {}
  }

  function setSpriteDirectPath(bmp, path) {
    if (!bmp || !path) return;
    try {
      if (bmp.imageUrl !== path) {
        bmp.url = path;
        bmp.imageUrl = path;
        if (typeof root.SAL_resetElement === "function") {
          root.SAL_resetElement(bmp.element, path);
        }
      }
    } catch (_e) {}
  }

  // 판의 색 자리가 비어 있으면(공주풍 · 햇살 · 파스텔) 설정 창 색으로 대신해요
  function dialogColors(pal) {
    var c = pal.colors;
    return { bg: c.dialogBg || pal.modal.headerBg, fg: c.dialogText || pal.modal.text };
  }

  // 게임 글꼴로 적은 견본 한 줄. 자간이 있으면 한 글자씩 놓아요. 놓은 글자 묶음을 순서대로 돌려줘요
  function drawSampleLine(box, str, x, y, rgb) {
    var sys = root.tv && root.tv.data && root.tv.data.System;
    var size = Number(sys && sys.FontSize) || 26;
    var spacing = shrinkWidth(size, spacingFor(box.draft, box.draft.font, box.draft.fontSize)) - size;
    var units = spacing || box.tab === "effect" ? str.split("") : [str];
    var cells = [];
    var at = x;
    units.forEach(function (ch) {
      if (spacing > 0 && at + size > box.x + box.w - 14) return; // 넓힌 자간이 견본 창을 넘으면 거기서 끊어 보여 줘요
      if (ch === " ") {
        at += Math.round(size * 0.3) + spacing;
        return;
      }
      function put(dx, dy, color, alpha) {
        var lbl = new root.OText(ch, true, size);
        lbl._touqiModUiText = true;
        if (typeof root.SAL_setTextColor === "function") root.SAL_setTextColor(lbl.element, rgbCol(color, alpha));
        lbl.setPosition(at + dx, y + dy);
        return box.add(lbl);
      }
      var cell = [];
      var shadow = SHADOW_ALPHA[box.draft.textShadow];
      if (shadow) cell.push(put(SHADOW_SHIFT, SHADOW_SHIFT, [0, 0, 0], shadow));
      var main = put(0, 0, rgb, getTextOutlineAlphaByte(box.draft));
      cell.push(main);
      cells.push(cell);
      at += (Number(main.textWidth) || size) + spacing;
    });
    return cells;
  }

  function drawSampleImage(box, path, x, y, w, h) {
    if (!path || typeof root.OBitmap !== "function") return;
    var bmp = new root.OBitmap("", function () {
      try {
        var s = Math.min(1, w / bmp.width, h / bmp.height);
        if (s > 0) bmp.setScale(s, s);
      } catch (_e) {}
    });
    bmp.setPosition(x, y);
    setSpriteDirectPath(bmp, path);
    box.add(bmp);
  }

  function fontSamplePath(c) {
    return probeModFile("preview/font-" + (c.font === "pixel" ? "pixel" : c.font + "-" + fontVariant(c)) + ".png");
  }

  // look: 창과 같은 색(lookOf 의 colors). 틀에만 쓰고, 안의 견본은 고른 스킨 색이에요
  function drawPreviewBase(box, look) {
    var c = box.draft;
    var graphic = typeof root.SALGraphic === "function";
    function rect(x, y, w, h, rgb, alpha, r) {
      if (graphic) box.add(root.SALGraphic(r ? 4 : 0, r ? [x, y, w, h, r] : [x, y, w, h], rgbCol(rgb, alpha == null ? 255 : alpha)));
    }
    function label(str, size, rgb, x, y) {
      var lbl = makeUiText(str, size, rgb);
      lbl.setPosition(x, y);
      box.add(lbl);
    }
    function partPal(part) { return paletteOf(partPaletteId(c, part)); }

    rect(box.x + 3, box.y + 4, box.w, box.h, look.drop, 255, 10);
    rect(box.x, box.y, box.w, box.h, look.edge, 255, 10);
    rect(box.x + 2, box.y + 2, box.w - 4, box.h - 4, look.paper, 255, 8);
    label("견본", 15, look.title, box.x + 14, box.y + 7);
    [15, 19].forEach(function (dy) { rect(box.x + 56, box.y + dy, box.w - 72, 1, look.mainIcon); });
    rect(box.x + 2, box.y + 31, box.w - 4, 1, look.edge);

    // 뒤 그림: 진하기와 덮는 색이 보이게 밝고 어두운 것을 섞어요
    var sx = box.x + 10;
    var sy = box.y + 40;
    var sw = box.w - 20;
    var sh = box.h - 50;
    rect(sx, sy, sw, sh, [38, 40, 48]);
    rect(sx, sy + 96, sw, sh - 96, [70, 72, 80]);
    [[14, 30, 40, 150], [62, 52, 52, 100], [122, 18, 46, 190], [178, 44, 62, 120]].forEach(function (b) {
      rect(sx + b[0], sy + b[1], b[2], sh - b[1], [b[3], b[3], b[3]]);
    });

    if (box.tab === "screen") {
      [["선택지", "choice", 14], ["메뉴", "menu", 134]].forEach(function (b) {
        var m = partPal(b[1]).modal;
        rect(sx + b[2], sy + 40, 106, 36, m.btnBorder, 255, 8);
        rect(sx + b[2] + 2, sy + 42, 102, 32, m.btnBg, 255, 6);
        label(b[0], 16, m.btnText, sx + b[2] + 30, sy + 47);
      });
    }

    var dialog = dialogColors(partPal("dialog"));
    var namePal = partPal("name");
    var name = dialogColors(namePal);
    var nameBg = namePal.colors.nameBg || name.bg;
    var nameFg = namePal.colors.nameText || name.fg;
    if (shapeOf(c)) { // 꼴 스킨의 창은 같은 색 스킨에서 뽑은 제 색을 써요
      dialog = { bg: shapeColor(c, "dialog", "paper"), fg: shapeColor(c, "dialog", "text") };
      nameBg = shapeColor(c, "name", "soft");
      nameFg = shapeColor(c, "name", "text");
    }
    var dy = sy + sh - 100;
    // 게임에서는 이름표가 대화 창 그림에 붙어 있어서 같이 옅어져요(59-dialog-fade.js)
    var keep = Math.round((Number(c.dialogOpacity) || 100) * 2.55);
    rect(sx + 4, dy, sw - 8, 96, dialog.bg, keep, 8);
    rect(sx + 12, dy - 26, 84, 32, nameBg, keep, 6);
    label("이름", 17, nameFg, sx + 36, dy - 21);

    typing = null;
    var fontPic = box.tab === "text" ? fontSamplePath(c) : "";
    if (fontPic) {
      // 글꼴은 다시 켜야 바뀌어서, 미리 그려 둔 한 줄을 위에 따로 보여 줘요
      // 견본 그림의 글자는 밝은색으로 구워져 있어요. 대화 창이 밝은 스킨(공주풍 등)에서는 어두운 바탕을 깔아야 보여요
      rect(sx + 4, sy + 6, sw - 8, 38, lumaOf(dialog.bg) > 0.4 ? [38, 40, 48] : dialog.bg, 255, 8);
      drawSampleImage(box, fontPic, sx + 14, sy + 12, sw - 28, 26);
    }
    var rgb = dialogRgb(c) || dialog.fg;
    var gap = Math.min(Number(c.lineHeight) || 39, 52);
    var cells = drawSampleLine(box, SAMPLE_LINES[0], sx + 14, dy + 12, rgb)
      .concat(drawSampleLine(box, SAMPLE_LINES[1], sx + 14, dy + 12 + gap, rgb));
    if (box.tab === "effect") typing = { cells: cells, speed: c.textSpeed, at: 0 };

    if (box.tab === "effect") {
      label("번쩍임", 14, [255, 255, 255], sx + 14, sy + 8);
      if (c.flashCalm === "zero") label("안 나와요", 14, [255, 255, 255], sx + 70, sy + 8);
      else rect(sx + 70, sy + 8, 60, 18, c.flashCalm === "soft" ? paletteOf(c.theme).flash.split(",").map(Number) : FLASH_ORIGINAL, 255, 4);
    }
    // 게임에 덮는 것과 같은 색 · 같은 상한(55-overlay.js)이에요
    SKIN_VEILS.forEach(function (veil) {
      var pct = skinVeilPercent(veil.key, c);
      if (pct > 0) rect(sx, sy, sw, sh, veil.rgb, Math.round(pct * 2.55));
    });
  }

  // 원작은 한 장면에 한 글자예요. 다 찍으면 1초 쉬고 다시 찍어요
  function tickTyping() {
    if (!typing || !activeModModal) return;
    var speed = FX_SPEED[typing.speed];
    var perTick = !speed ? 1 : speed.type === 1 ? typing.cells.length : speed.gap ? 1 / (speed.gap + 1) : 1 + speed.extra;
    var shown = Math.floor(typing.at * perTick);
    typing.cells.forEach(function (cell, i) {
      cell.forEach(function (node) { setNodeVisible(node, i < shown); });
    });
    typing.at = shown >= typing.cells.length + 60 * perTick ? 0 : typing.at + 1;
  }
  onTick(tickTyping);

  function renderPreview(add, x, y, w, h, tab, draft, look) {
    var shown = draft.paused ? FACTORY : draft;
    var box = {
      x: x, y: y, w: w, h: h, tab: tab, draft: shown, pal: paletteOf(partPaletteId(shown, "dialog")),
      add: function (node) {
        add(node);
        return node;
      }
    };
    drawPreviewBase(box, look);
    runHook("preview", box);
  }
