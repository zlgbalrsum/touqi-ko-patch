  // =========================================================================
  // 75. 안 B 상단 초대형 실시간 미리보기 무대 (~884x192, 가로 전체 폭)
  //   5개 탭 35개 옵션을 누르는 즉시 실시간 반영해요.
  //   - 스킨: 꼴(중복 가짜 대화창 0) · 색 스킨 · 창 색/낮밤 · 잠깐 끄기
  //   - 글자: 글꼴 샘플 띠(어두운 바탕) · 선택지 · 실제 게임 비율(26px) 전체 폭 대화창(자간 -4~10 · 줄 간격 32~60 무클램프 · 자동 줄바꿈)
  //   - 화면: 메뉴 바 · 선택지 2줄 · 이름표 · 대화창 4부위 개별 색/꼴 + 대화 창 진하기
  //   - 색·효과: 번쩍임(flashCalm*flashLimit) · 흔들림(0.5초 시연) · 일그러짐 · 대사 속도 · 메뉴 페이드 · 움직임 줄이기 정지 · 어둡게 · 노란기 · 채도 · 붉은창 · 잔점무늬
  //   - 편의: QTE 게이지(원작 1배 기준선) · 선택지 [신중] 배지 · 퍼즐 5/5↔9/9 핍 · 스킨 색 눈알 · 무서운 소리
  // =========================================================================
  var FLASH_ORIGINAL = [255, 0, 0];
  var PREVIEW_TEXT_LINES = [
    "8. 그저 관찰 기록자일 뿐이라는 점을 꼭 명심해 주십시오.",
    "사건과 얽힌 일이 생기면 본부에 연락해 처리를 맡기세요."
  ];
  var PREVIEW_SHORT_LINES = [
    "어젯밤 복도 끝에서 발소리가 들렸어요.",
    "문틈으로 붉은 종이가 들어온 것도 그때였죠."
  ];
  var FONT_LABELS = {
    pixel: "도트", notosans: "Noto Sans KR", presentation: "프리젠테이션",
    notoserif: "Noto Serif KR", gowunbatang: "고운바탕", gowundodum: "고운돋움",
    jua: "주아", gaegu: "개구", gamjaflower: "감자꽃"
  };
  var SHAPE_LABELS = { original: "기본", realga: "또렷하게", realna: "종이와 패", realda: "자막 띠" };

  var typing = null;
  var previewAnim = null; // { shake, menu, loop }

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

  function setNodeOpacity(node, alpha01) {
    if (!node) return;
    try {
      if (typeof node.setAlpha === "function") node.setAlpha(alpha01);
      else if (node.element && typeof root.SAL_setElementOpacity === "function") root.SAL_setElementOpacity(node.element, alpha01);
      else if (typeof root.SAL_setElementOpacity === "function") root.SAL_setElementOpacity(node, alpha01);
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

  function dialogColors(pal) {
    var c = pal.colors;
    return { bg: c.dialogBg || pal.modal.headerBg, fg: c.dialogText || pal.modal.text };
  }

  function desatRgb(rgb, pct) {
    var k = Math.min(1, Math.max(0, (Number(pct) || 0) / 100));
    if (!k) return rgb;
    var g = Math.round(0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]);
    return [
      Math.round(rgb[0] + (g - rgb[0]) * k),
      Math.round(rgb[1] + (g - rgb[1]) * k),
      Math.round(rgb[2] + (g - rgb[2]) * k)
    ];
  }

  function darkenRgb(rgb, pct) {
    var k = Math.min(0.85, Math.max(0, (Number(pct) || 0) / 100));
    if (!k) return rgb;
    return [
      Math.max(0, Math.round(rgb[0] * (1 - k))),
      Math.max(0, Math.round(rgb[1] * (1 - k))),
      Math.max(0, Math.round(rgb[2] * (1 - k)))
    ];
  }

  function previewSpacing(c) {
    var fid = faceIdOf(c);
    var useFace = Boolean(fid && (!faces[fid] || faces[fid].state !== "bad"));
    return effectiveSpacing(c, c.font, c.fontSize, useFace);
  }

  // 게임 기준 26px 글자로 한 줄 폭과 자동 줄바꿈(wrapLine)을 셈해요(-4 == -3 양자화 버그 없음)
  function planPreviewRows(rawLines, size, spacing, room, maxLines) {
    var look = { face: null, size: size, spacing: spacing };
    var out = [];
    rawLines.forEach(function (str) {
      var line = str.split("").map(function (ch) { return { ch: ch }; });
      var wrapped = wrapLine(line, look, room);
      wrapped.forEach(function (row) { out.push(row.map(function (g) { return g.ch; }).join("")); });
    });
    return maxLines && out.length > maxLines ? out.slice(0, maxLines) : out;
  }

  // 게임 글꼴로 적은 견본 한 줄. size=26 기준으로 자간을 셈해 -4~10 모든 단계가 구별돼요
  function drawSampleLine(box, str, x, y, rgb, optSize, maxRight) {
    var size = optSize || GAME_CELL;
    var sp = previewSpacing(box.draft);
    var look = { face: null, size: size, spacing: sp };
    var limitX = maxRight || (box.x + box.w - 16);
    var units = sp || box.tab === "effect" ? str.split("") : [str];
    var cells = [];
    var at = x;
    for (var i = 0; i < units.length; i++) {
      var ch = units[i];
      if (units.length > 1) {
        var adv = glyphAdvance(ch, look);
        if (ch !== " " && at + Math.min(size, adv) > limitX + 2) break;
        if (ch === " ") {
          at += adv;
          continue;
        }
      }
      var px = Math.round(at);
      var put = function (dx, dy, color, alpha) {
        var lbl = new root.OText(ch, true, size);
        lbl._touqiModUiText = true;
        if (typeof root.SAL_setTextColor === "function") root.SAL_setTextColor(lbl.element, rgbCol(color, alpha));
        lbl.setPosition(px + dx, y + dy);
        return box.add(lbl);
      };
      var cell = [];
      var shadow = SHADOW_ALPHA[box.draft.textShadow];
      if (shadow) cell.push(put(SHADOW_SHIFT, SHADOW_SHIFT, [0, 0, 0], shadow));
      var main = put(0, 0, rgb, getTextOutlineAlphaByte(box.draft));
      cell.push(main);
      cells.push(cell);
      if (units.length > 1) {
        at += glyphAdvance(ch, look);
      } else {
        at += Number(main.textWidth) || guessTextWidth(ch, size);
      }
    }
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

  // 서봉 실내 / 창살 격자 분위기 바탕 + 유채색 소품(desat 실시간 반영)
  function drawStageBackdrop(box, sx, sy, sw, sh, desatPct, quiet) {
    var graphic = typeof root.SALGraphic === "function";
    if (!graphic) return;
    function r(x, y, w, h, rgb, a) {
      box.add(root.SALGraphic(0, [x, y, w, h], rgbCol(desatRgb(rgb, desatPct), a == null ? 255 : a)));
    }
    // 어두운 서봉 벽면과 상·하 몰딩
    r(sx, sy, sw, sh, [22, 13, 14]);
    r(sx, sy, sw, 14, [30, 17, 18]);
    r(sx, sy + sh - 34, sw, 34, [15, 9, 10]);
    r(sx, sy + sh - 35, sw, 1, [54, 28, 28]);

    // 좌우 서봉 창살 격자(승인 시안 분위기)
    [sx + 68, sx + sw - 224].forEach(function (wx) {
      var wy = sy + 12;
      var ww = 156;
      var wh = 104;
      r(wx, wy, ww, wh, [36, 16, 18]);
      // 창 안쪽 은은한 밤빛
      r(wx + 4, wy + 4, ww - 8, wh - 8, [48, 20, 22], quiet ? 110 : 170);
      // 세로 창살 5줄
      for (var vx = 0; vx <= 4; vx++) r(wx + Math.round(vx * (ww - 2) / 4), wy, 2, wh, [24, 12, 13]);
      // 가로 창살 4줄
      for (var hy = 0; hy <= 3; hy++) r(wx, wy + Math.round(hy * (wh - 2) / 3), ww, 2, [24, 12, 13]);
    });

    if (quiet) return;

    // 채도 변화(desat)를 한눈에 체감할 절제된 유채색 소품(부적 · 청록 옥패 · 등불 기운)
    // 좌측 붉은 부적 + 금빛 글귀
    r(sx + 258, sy + 20, 20, 56, [156, 36, 30], 215);
    r(sx + 260, sy + 22, 16, 52, [196, 148, 56], 90);
    r(sx + 265, sy + 28, 6, 38, [226, 186, 86], 200);
    // 우측 청록 옥패 / 화병 실루엣 + 등불 온기
    r(sx + sw - 278, sy + 36, 26, 40, [42, 132, 122], 205);
    r(sx + sw - 274, sy + 28, 18, 10, [68, 166, 152], 210);
    r(sx + sw - 318, sy + 22, 24, 24, [206, 138, 46], 65);
    r(sx + sw - 312, sy + 28, 12, 12, [238, 186, 84], 120);
  }

  function dialogStyleOf(c, partPal) {
    var shape = shapeOf(c);
    var dPal = partPal("dialog");
    var nPal = partPal("name");
    var d = dialogColors(dPal);
    var n = dialogColors(nPal);
    var nBg = nPal.colors.nameBg || n.bg;
    var nFg = nPal.colors.nameText || n.fg;
    var border = dPal.modal.border;
    var line = dPal.colors.line || dPal.modal.border;
    var accent = dPal.colors.accentText || dPal.modal.pillActiveBorder;
    if (shape) {
      d = { bg: shapeColor(c, "dialog", "paper"), fg: shapeColor(c, "dialog", "text") };
      nBg = shapeColor(c, "name", "soft");
      nFg = shapeColor(c, "name", "text");
      border = shapeColor(c, "dialog", "line");
      line = shapeColor(c, "dialog", "pair");
      accent = shapeColor(c, "dialog", "accentText");
    }
    // 붉은 창 낮추기(redCalm)는 원작 대화창 · 이름표에만 적용해요(57-skin-tone.js 와 같은 규칙)
    if (!shape && c.redCalm > 0) {
      if (partPaletteId(c, "dialog") === "original") d.bg = darkenRgb(d.bg, c.redCalm);
      if (partPaletteId(c, "name") === "original") nBg = darkenRgb(nBg, c.redCalm);
    }
    return { bg: d.bg, fg: d.fg, nameBg: nBg, nameFg: nFg, border: border, line: line, accent: accent, shape: shape };
  }

  function drawPreviewBase(box, look) {
    var c = box.draft;
    var graphic = typeof root.SALGraphic === "function";
    function rect(x, y, w, h, rgb, alpha, r) {
      if (!graphic || w <= 0 || h <= 0) return null;
      return box.add(root.SALGraphic(r ? 4 : 0, r ? [x, y, w, h, r] : [x, y, w, h], rgbCol(rgb, alpha == null ? 255 : alpha)));
    }
    function frameRect(x, y, w, h, fill, border, alpha, bw) {
      var b = bw || 1;
      if (alpha != null && alpha < 255) {
        rect(x + b, y + b, w - b * 2, h - b * 2, fill, alpha);
        if (border) {
          rect(x, y, w, b, border, 255);
          rect(x, y + h - b, w, b, border, 255);
          rect(x, y + b, b, h - b * 2, border, 255);
          rect(x + w - b, y + b, b, h - b * 2, border, 255);
        }
      } else {
        if (border) rect(x, y, w, h, border, 255);
        rect(x + b, y + b, w - b * 2, h - b * 2, fill, 255);
      }
    }
    function label(str, size, rgb, x, y, maxW) {
      var s = maxW ? fitFontSize(str, size, maxW, 10) : size;
      var lbl = makeUiText(str, s, rgb);
      lbl.setPosition(x, y);
      return box.add(lbl);
    }
    function partPal(part) { return paletteOf(partPaletteId(c, part)); }

    // 외곽 1px 단선 무대 틀
    rect(box.x, box.y, box.w, box.h, look.line2);
    var sx = box.x + 1;
    var sy = box.y + 1;
    var sw = box.w - 2;
    var sh = box.h - 2;

    drawStageBackdrop(box, sx, sy, sw, sh, box.tab === "ease" ? 0 : c.desat, box.tab === "ease");

    typing = null;
    previewAnim = null;

    var dStyle = dialogStyleOf(c, partPal);
    var keep = Math.round((Number(c.dialogOpacity) || 100) * 2.55);
    var textRgb = dialogRgb(c) || dStyle.fg;

    // 공통: 하단 대화창 + 이름표 그리기(꼴 스타일 반영, 중복 가짜 창 0)
    function drawDialogBox(dx, dy, dw, dh, speaker, lines, opts) {
      opts = opts || {};
      var sid = dStyle.shape ? dStyle.shape.id : "original";
      var useShapeArt = Boolean(opts.useShapeArt && dStyle.shape && typeof root.OBitmap === "function");
      var artDrawn = false;
      if (useShapeArt) {
        var norm = Object.keys(dStyle.shape.files).filter(function (n) { return dStyle.shape.files[n].window; }).sort()[0];
        var artPath = norm && probeModFile("shape_" + dStyle.shape.id + "/" + partPaletteId(c, "dialog") + "/" + dStyle.shape.files[norm].file);
        if (artPath) {
          var f = dStyle.shape.files[norm];
          var k = Math.min(dw / f.w, dh / Math.min(f.h, 180));
          var bmp = new root.OBitmap("");
          setSpriteDirectPath(bmp, artPath);
          bmp.setScale(k, k);
          bmp.setPosition(dx + Math.round((dw - f.w * k) / 2), dy + Math.round((dh - Math.min(f.h, 180) * k) / 2));
          box.add(bmp);
          artDrawn = true;
        }
      }
      if (!artDrawn) {
        if (sid === "realda") {
          // 자막 띠: 상자 테두리 없이 어두운 하단 띠 + 왼쪽 가로 강조선
          rect(dx, dy, dw, dh, shapeColor(c, "dialog", "desk"), Math.round(keep * 0.92));
          rect(dx + 16, dy + 2, dw - 32, 1, dStyle.border, 190);
          rect(dx + 16, dy + 1, 96, 2, dStyle.accent, 255);
        } else if (sid === "realga") {
          // 또렷하게: 2중 선 대화창
          frameRect(dx, dy, dw, dh, dStyle.bg, dStyle.border, keep, 2);
          frameRect(dx + 5, dy + 5, dw - 10, dh - 10, dStyle.bg, dStyle.border, Math.round(keep * 0.3), 1);
        } else {
          // 원작 / 종이와 패: 깔끔한 직각 대화창
          frameRect(dx, dy, dw, dh, dStyle.bg, dStyle.border, keep, 1);
          if (sid === "realna") rect(dx + 4, dy + 4, dw - 8, 1, dStyle.line, 180);
        }
      }

      // 이름표
      var textX = dx + 18;
      if (speaker) {
        if (sid === "realna") {
          // 종이와 패: 좌측 세로 이름패 느낌
          frameRect(dx + 10, dy - 12, 40, dh + 2, dStyle.nameBg, dStyle.line, keep, 1);
          var baseSpeaker = speaker.split("·")[0].trim();
          var vchars = baseSpeaker.replace(/[^\uAC00-\uD7A3]/g, "").slice(0, 4).split("");
          var vStep = vchars.length <= 3 ? 26 : 22;
          var vTop = dy - 12 + Math.max(6, Math.floor((dh + 2 - vchars.length * vStep) / 2));
          vchars.forEach(function (ch, idx) {
            label(ch, 15, dStyle.nameFg, dx + 22, vTop + idx * vStep);
          });
          textX = dx + 62;
        } else if (sid === "realda") {
          // 자막 띠: 대화창 상단 인라인 이름 줄
          label(speaker, 15, dStyle.nameFg, dx + 18, dy - 22);
        } else {
          var tagW = Math.min(200, Math.max(106, Math.round(guessTextWidth(speaker, 14)) + 28));
          frameRect(dx + 12, dy - 20, tagW, 24, dStyle.nameBg, dStyle.border, keep, 1);
          rect(dx + 12, dy - 20, 2, 24, dStyle.accent);
          label(speaker, 14, dStyle.nameFg, dx + 22, dy - 16, tagW - 16);
        }
      }

      // 진행 마크 ▼
      label("▼", 11, dStyle.accent, dx + dw - 22, dy + dh - 18);

      // 대사 줄 배치 (글자 탭 2줄은 32~60 무클램프, 3줄이나 낮은 창에서만 하단 넘침 방지)
      var size = opts.fontSize || GAME_CELL;
      var room = dx + dw - textX - 24;
      var rows = planPreviewRows(lines, size, previewSpacing(c), room, opts.maxLines || 3);
      var textY = dy + (rows.length >= 3 ? 6 : (dh >= 110 ? 10 : 8));
      var wantGap = Number(c.lineHeight) || FONT_LINE_STEP;
      var gap = wantGap;
      if (rows.length > 1) {
        var glyphH = Math.ceil(size * 1.24);
        var avail = dh - (textY - dy) - glyphH - 4;
        var maxFit = Math.floor(avail / (rows.length - 1));
        if (rows.length >= 3 || wantGap > maxFit) gap = Math.max(size + 2, Math.min(wantGap, maxFit));
      }
      var cells = [];
      rows.forEach(function (rowStr, idx) {
        var ly = textY + idx * gap;
        if (ly + size > dy + dh) return;
        cells = cells.concat(drawSampleLine(box, rowStr, textX, ly, textRgb, size, dx + dw - 20));
      });
      return cells;
    }

    // ---- 탭 1: 스킨 --------------------------------------------------------
    if (box.tab === "skin") {
      var sid = dStyle.shape ? dStyle.shape.id : "original";
      var themeLabel = paletteOf(c.theme).label || c.theme;
      var hueItem = (OPTION_BY_KEY.modalHue && OPTION_BY_KEY.modalHue.values || []).filter(function (v) { return v.value === box.rawDraft.modalHue; })[0];
      var toneLabel = windowTone(box.rawDraft) === "day" ? "낮" : "밤";
      var summary = box.rawDraft.paused
        ? "모드 잠깐 끄기 중 — 원작 화면이 보여요"
        : "꼴: " + (SHAPE_LABELS[sid] || sid) + "  ·  색: " + themeLabel + "  ·  창: " + (hueItem ? hueItem.text : "바깥 창") + " " + toneLabel;
      frameRect(sx + 14, sy + 10, 444, 34, look.strip, look.line2, 235, 1);
      rect(sx + 14, sy + 10, 3, 34, look.stripIcon);
      label(summary, 13, look.stripText, sx + 26, sy + 18, 422);

      // 우상단 선택지 1줄(현재 꼴/색 반영)
      var cPal = partPal("choice").modal;
      var chBg = dStyle.shape ? shapeColor(c, "choice", "soft") : cPal.btnBg;
      var chBorder = dStyle.shape ? shapeColor(c, "choice", "line") : cPal.btnBorder;
      var chAccent = dStyle.shape ? shapeColor(c, "choice", "accentText") : cPal.primaryBg;
      var chFg = dStyle.shape ? shapeColor(c, "choice", "text") : cPal.btnText;
      frameRect(sx + 520, sy + 10, 348, 34, chBg, chBorder, 235, 1);
      rect(sx + 520, sy + 10, 3, 34, chAccent);
      label((sid === "realna" ? "一  " : "") + "복도 끝의 불빛을 확인한다", 14, chFg, sx + 534, sy + 17, 326);

      // 하단 큰 대화창(단일, 중복 가짜 창 없음)
      drawDialogBox(sx + 14, sy + 72, sw - 28, 108, "서봉 편집장·풍", PREVIEW_SHORT_LINES, { fontSize: 22, useShapeArt: false, maxLines: 2 });
    }

    // ---- 탭 2: 글자 (승인 시안 컷 1) ---------------------------------------
    else if (box.tab === "text") {
      // 좌상단 큰 글꼴 샘플 띠 (밝은 글꼴 PNG 라 항상 어두운 바탕 luma < 0.4 보장!)
      var stripBg = lumaOf(dStyle.bg) > 0.35 ? [28, 16, 17] : dStyle.bg;
      frameRect(sx + 14, sy + 8, 476, 32, stripBg, look.line2, 245, 1);
      rect(sx + 14, sy + 8, 3, 32, look.stripIcon);
      var fName = FONT_LABELS[c.font] || c.font;
      var fMeta = c.font === "pixel"
        ? "도트 · 굵기·크기 고정"
        : fName + " · " + (c.fontWeight === "bold" ? "굵게" : "보통") + (c.fontSize === "large" ? "·크게" : "");
      label(fMeta, 12, readableOn(look.stripIcon, stripBg, 4.5), sx + 26, sy + 16, 134);
      var fontPic = fontSamplePath(c);
      if (fontPic) {
        drawSampleImage(box, fontPic, sx + 166, sy + 11, 221, 26);
      } else {
        label("어두운 밤길 12시!", 16, readableOn(look.stripText, stripBg, 4.5), sx + 168, sy + 14, 215);
      }
      var statStr = "자간 " + c.letterSpacing + " · 줄 " + c.lineHeight;
      label(statStr, 11, readableOn(look.stripMuted, stripBg, 4.5), sx + 394, sy + 17, 92);

      // 우상단 선택지 미리보기(자간/그림자/색 반영)
      var tcPal = partPal("choice").modal;
      var tcBg = dStyle.shape ? shapeColor(c, "choice", "soft") : tcPal.btnBg;
      var tcBorder = dStyle.shape ? shapeColor(c, "choice", "line") : tcPal.btnBorder;
      var tcAccent = dStyle.shape ? shapeColor(c, "choice", "accentText") : tcPal.primaryBg;
      var tcFg = dStyle.shape ? shapeColor(c, "choice", "text") : tcPal.btnText;
      frameRect(sx + 566, sy + 8, 302, 32, tcBg, tcBorder, 235, 1);
      rect(sx + 566, sy + 8, 3, 32, tcAccent);
      label("복도 끝의 불빛을 확인한다", 14, tcFg, sx + 580, sy + 15, 278);

      // 하단 실제 게임 비율 전체 폭 대화창(size=26 기준, 2줄 고정으로 줄 간격 32~60 무클램프 · 자동 줄바꿈)
      drawDialogBox(sx + 14, sy + 68, sw - 28, 114, "서봉 편집장·풍", PREVIEW_TEXT_LINES, { fontSize: GAME_CELL, maxLines: 2 });
    }

    // ---- 탭 3: 화면 --------------------------------------------------------
    else if (box.tab === "screen") {
      // 좌상단 메뉴 바 (partMenu)
      var mPal = partPal("menu").modal;
      var mBg = dStyle.shape ? shapeColor(c, "menu", "paper") : mPal.panelBg;
      var mBtn = dStyle.shape ? shapeColor(c, "menu", "soft") : mPal.btnBg;
      var mBorder = dStyle.shape ? shapeColor(c, "menu", "line") : mPal.btnBorder;
      var mFg = dStyle.shape ? shapeColor(c, "menu", "text") : mPal.btnText;
      var mAcc = dStyle.shape ? shapeColor(c, "menu", "accentText") : mPal.primaryBg;
      frameRect(sx + 14, sy + 8, 376, 48, mBg, mBorder, 240, 1);
      rect(sx + 14, sy + 8, 3, 48, mAcc);
      label("메뉴 · " + partPal("menu").label, 11, mFg, sx + 26, sy + 11, 160);
      ["저장", "불러오기", "대사 기록", "설정"].forEach(function (nm, i) {
        var bx = sx + 26 + i * 88;
        frameRect(bx, sy + 28, 82, 22, mBtn, mBorder, 255, 1);
        label(nm, 12, mFg, bx + Math.max(4, Math.floor((82 - guessTextWidth(nm, 12)) / 2)), sy + 31, 74);
      });

      // 우상단 선택지 2줄 (partChoice)
      var scPal = partPal("choice").modal;
      var scBg = dStyle.shape ? shapeColor(c, "choice", "paper") : scPal.btnBg;
      var scSel = dStyle.shape ? shapeColor(c, "choice", "soft") : scPal.pillActiveBg;
      var scBorder = dStyle.shape ? shapeColor(c, "choice", "line") : scPal.btnBorder;
      var scFg = dStyle.shape ? shapeColor(c, "choice", "text") : scPal.btnText;
      var scSelFg = dStyle.shape ? shapeColor(c, "choice", "text") : scPal.pillActiveText;
      var scAcc = dStyle.shape ? shapeColor(c, "choice", "accentText") : scPal.primaryBg;
      ["복도 끝을 확인한다", "방으로 돌아간다"].forEach(function (txt, idx) {
        var cy = sy + 8 + idx * 26;
        frameRect(sx + 404, cy, 464, 22, idx === 1 ? scSel : scBg, scBorder, 240, 1);
        rect(sx + 404, cy, 3, 22, idx === 1 ? scAcc : scBorder);
        label(txt, 13, idx === 1 ? scSelFg : scFg, sx + 418, cy + 3, 330);
        if (idx === 0) label("선택지 · " + partPal("choice").label, 11, scFg, sx + 756, cy + 4, 106);
      });

      // 하단 이름표(partName) + 대화창(partDialog) + 대화 창 진하기(dialogOpacity)
      drawDialogBox(sx + 14, sy + 84, sw - 28, 96, "이름표 · " + partPal("name").label, [
        "대화 창(" + partPal("dialog").label + ")과 진하기(" + c.dialogOpacity + "%)가 바로 비쳐 보여요.",
        "뒤쪽 서봉 창살이 비치는 정도로 읽힘을 확인해요."
      ], { fontSize: 21, maxLines: 2 });
      frameRect(sx + sw - 126, sy + 90, 104, 22, look.strip, look.line2, 225, 1);
      label("진하기 " + c.dialogOpacity + "%", 12, look.stripText, sx + sw - 116, sy + 94, 90);
    }

    // ---- 탭 4: 색·효과 (12항목 전체 실시간 표현!) --------------------------
    else if (box.tab === "effect") {
      // 일그러짐·잡음(effectCalm): 스캔라인 & RGB 어긋남 바(이름표와 겹치지 않게 우측 배치)
      if (c.effectCalm !== "zero") {
        var scanA = c.effectCalm === "soft" ? 26 : 64;
        for (var syLine = sy + 4; syLine < sy + sh - 4; syLine += 8) {
          rect(sx, syLine, sw, 1, [0, 0, 0], scanA);
        }
        var shiftA = c.effectCalm === "soft" ? 40 : 105;
        rect(sx + 460, sy + 72, 390, 2, [220, 48, 48], shiftA);
        rect(sx + 466, sy + 74, 390, 2, [48, 190, 220], shiftA);
      }

      // 좌상단 카드: 번쩍임(flashCalm * flashLimit) · 흔들림 · 일그러짐 상태
      var shakeNodes = [];
      function addShakeRect(x, y, w, h, rgb, a) {
        var g = rect(x, y, w, h, rgb, a);
        if (g) shakeNodes.push({ node: g, kind: "graphic", x: x, y: y, w: w, h: h, rgb: rgb, a: a == null ? 255 : a });
        return g;
      }
      function addShakeLabel(str, sz, rgb, x, y, maxW) {
        var n = label(str, sz, rgb, x, y, maxW);
        if (n) shakeNodes.push({ node: n, kind: "text", x: x, y: y });
        return n;
      }

      addShakeRect(sx + 14, sy + 8, 412, 52, look.line2, 255);
      addShakeRect(sx + 15, sy + 9, 410, 50, look.strip, 238);
      // 번쩍임 막: flashCalm 색 * (1 - flashLimit/100)
      addShakeLabel("번쩍임", 12, look.stripMuted, sx + 26, sy + 13);
      var flashKeep = 1 - (Number(c.flashLimit) || 0) / 100;
      if (c.flashCalm === "zero") {
        addShakeLabel("없음 (안 나와요)", 12, look.stripText, sx + 74, sy + 13);
      } else {
        var fRgb = c.flashCalm === "soft" ? paletteOf(c.theme).flash.split(",").map(Number) : FLASH_ORIGINAL;
        var fAlpha = Math.round((c.flashCalm === "soft" ? 185 : 235) * flashKeep);
        addShakeRect(sx + 74, sy + 12, 86, 15, [28, 22, 24], 255);
        addShakeRect(sx + 74, sy + 12, 86, 15, fRgb, Math.max(12, fAlpha));
        addShakeLabel((c.flashCalm === "soft" ? "부드럽게" : "원작") + (c.flashLimit ? " -" + c.flashLimit + "%" : ""), 11, look.stripText, sx + 168, sy + 13, 110);
      }
      var effMap = { off: "원작", soft: "부드럽게", zero: "없음" };
      addShakeLabel("흔들림: " + effMap[c.shakeCalm] + "  ·  일그러짐: " + effMap[c.effectCalm], 12, look.stripText, sx + 26, sy + 35, 380);
      if (c.redCalm > 0) {
        addShakeLabel("붉은 창 -" + c.redCalm + "%", 11, look.stripPair, sx + 306, sy + 13, 110);
      }

      // 우상단 카드: 메뉴 나타나기(menuMotion) · 움직임 줄이기(reduceMotion) · 구석 점무늬(softDots)
      frameRect(sx + 436, sy + 8, 326, 52, look.strip, look.line2, 238, 1);
      var menuNodes = [];
      var motionMap = { original: "즉시", soft: "부드럽게(200ms)", slow: "천천히(450ms)" };
      label("메뉴: " + (motionMap[c.menuMotion] || c.menuMotion), 11, look.stripMuted, sx + 448, sy + 12, 180);
      ["저장", "설정", "닫기"].forEach(function (nm, idx) {
        var mxCard = sx + 448 + idx * 62;
        var card = new root.OContainer(56, 22);
        card.setPosition(mxCard, sy + 31);
        if (graphic) {
          card.addChild(root.SALGraphic(0, [0, 0, 56, 22], rgbCol(look.line2, 255)));
          card.addChild(root.SALGraphic(0, [1, 1, 54, 20], rgbCol(look.sel, 255)));
          card.addChild(root.SALGraphic(0, [0, 0, 2, 22], rgbCol(look.stripIcon, 255)));
        }
        var tNode = makeUiText(nm, 12, look.title);
        tNode.setPosition(Math.max(4, Math.floor((56 - guessTextWidth(nm, 12)) / 2)), 3);
        card.addChild(tNode);
        box.add(card);
        menuNodes.push(card);
      });
      // 움직임 줄이기(reduceMotion) 반복 애니 인디케이터
      label(c.reduceMotion ? "움직임 정지됨" : "반복 움직임", 11, c.reduceMotion ? look.stripPair : look.stripMuted, sx + 644, sy + 12, 112);
      rect(sx + 644, sy + 38, 104, 6, look.line2);
      var loopDotX = sx + 644;
      var loopDot = rect(loopDotX + (c.reduceMotion ? 44 : 0), sy + 34, 16, 14, c.reduceMotion ? look.stripMuted : look.stripIcon);

      // 구석 잔 점무늬 패치(softDots)
      var dotX = sx + 772;
      var dotY = sy + 8;
      frameRect(dotX, dotY, 96, 52, [24, 22, 24], look.line2, 255, 1);
      var dotEff = c.softDots === "auto"
        ? (c.theme === "night" ? "strong" : c.theme === "eyeease" ? "soft" : "off")
        : c.softDots;
      var dotHi = dotEff === "strong" ? [98, 96, 98] : dotEff === "soft" ? [146, 142, 146] : [224, 222, 226];
      var dotLo = dotEff === "strong" ? [64, 62, 64] : dotEff === "soft" ? [46, 44, 46] : [18, 18, 20];
      for (var dr = 0; dr < 4; dr++) {
        for (var dc = 0; dc < 12; dc++) {
          rect(dotX + 6 + dc * 7, dotY + 22 + dr * 6, 5, 4, (dr + dc) % 2 ? dotHi : dotLo, 255);
        }
      }
      var dotLabelMap = { auto: "점: 자동", off: "점: 원작", soft: "점: 부드럽", strong: "점: 더부드럽" };
      label(dotLabelMap[c.softDots] || "점무늬", 11, look.stripText, dotX + 6, dotY + 5, 84);

      // 하단 대화창 + 대사 속도(textSpeed) 실시간 타이핑
      var cells = drawDialogBox(sx + 14, sy + 86, sw - 28, 94, "서봉 편집장·풍", PREVIEW_SHORT_LINES, { fontSize: 21, maxLines: 2 });
      var startAt = box.prevTyping && box.prevTyping.speed === c.textSpeed ? box.prevTyping.at : 0;
      typing = { cells: cells, speed: c.textSpeed, at: startAt };
      if (startAt > 0) {
        var spdNow = FX_SPEED[typing.speed];
        var perNow = !spdNow ? 1 : spdNow.type === 1 ? typing.cells.length : spdNow.gap ? 1 / (spdNow.gap + 1) : 1 + spdNow.extra;
        var visNow = Math.floor(startAt * perNow);
        typing.cells.forEach(function (cell, i) {
          cell.forEach(function (node) { setNodeVisible(node, i < visNow); });
        });
      }

      // 번쩍임 무대 전체 은은한 시연 막(flashCalm != zero)
      if (c.flashCalm !== "zero") {
        var veilFlashRgb = c.flashCalm === "soft" ? paletteOf(c.theme).flash.split(",").map(Number) : FLASH_ORIGINAL;
        rect(sx, sy, sw, sh, veilFlashRgb, Math.round((c.flashCalm === "soft" ? 18 : 34) * flashKeep));
      }

      // 틱 애니메이션 상태 등록
      var trig = box.trigger || {};
      var shakeAmp = c.reduceMotion || c.shakeCalm === "zero" ? 0 : c.shakeCalm === "soft" ? 2 : 6;
      var menuDur = c.menuMotion === "slow" ? 27 : c.menuMotion === "soft" ? 12 : 0;
      previewAnim = {
        shake: trig.kind === "shake" && shakeAmp > 0 ? { nodes: shakeNodes, amp: shakeAmp, frame: 0, total: 30 } : null,
        menu: trig.kind === "menu" && menuDur > 0 ? { nodes: menuNodes, frame: 0, total: menuDur } : null,
        loop: !c.reduceMotion && loopDot ? { node: loopDot, baseX: loopDotX, y: sy + 34, col: look.stripIcon, frame: 0 } : null
      };
      if (previewAnim.menu) {
        previewAnim.menu.nodes.forEach(function (n) { setNodeOpacity(n, 0.05); });
      }
    }

    // ---- 탭 5: 편의 (승인 시안 컷 2) ---------------------------------------
    else if (box.tab === "ease") {
      // 좌측 상단: QTE 제한 시간 게이지
      frameRect(sx + 16, sy + 12, 424, 58, look.strip, look.line2, 240, 1);
      label("QTE 제한 시간 게이지", 12, look.stripMuted, sx + 28, sy + 17);
      var qteInfo = c.qteMult === 0 ? { title: "무제한 · 시간 제한 없음", frac: 1, sub: "시간이 줄어들지 않아요", base: false }
        : c.qteMult === 3 ? { title: "3배 · 넉넉", frac: 1, sub: "원작 1배 기준선 → 여유 3배", base: true }
        : c.qteMult === 2 ? { title: "2배 · 여유", frac: 0.67, sub: "원작 1배 기준선 → 여유 2배", base: true }
        : { title: "1배 · 원작", frac: 0.33, sub: "원작 기본 제한 시간 그대로", base: true };
      var qtW = guessTextWidth(qteInfo.title, 12);
      label(qteInfo.title, 12, c.qteMult === 1 ? look.stripMuted : look.stripIcon, sx + 428 - Math.ceil(qtW), sy + 17, 190);
      var barX = sx + 28;
      var barY = sy + 38;
      var barW = 400;
      frameRect(barX, barY, barW, 10, [26, 16, 16], look.line2, 255, 1);
      rect(barX + 1, barY + 1, Math.max(2, Math.round((barW - 2) * qteInfo.frac)), 8, c.qteMult === 0 ? look.ok : look.stripIcon);
      if (qteInfo.base) {
        var markX = barX + Math.round(barW / 3);
        rect(markX, barY - 3, 2, 16, look.stripPair);
      }
      label(qteInfo.sub, 11, look.stripMuted, sx + 124, sy + 52, 280);

      // 좌측 하단: 선택지 표시 실물 미리보기 + [신중] 배지 실시간 토글
      label("선택지 표시 실물 미리보기", 11, look.stripMuted, sx + 16, sy + 78);
      frameRect(sx + 16, sy + 96, 424, 34, look.strip, look.line2, 230, 1);
      label("복도 끝을 살펴본다", 14, look.stripText, sx + 30, sy + 104, 380);
      frameRect(sx + 16, sy + 136, 424, 38, look.sel, look.mainIcon, 245, 1);
      rect(sx + 16, sy + 136, 4, 38, look.pair);
      label("문을 연다", 15, look.title, sx + 32, sy + 145, 280);
      if (c.cautionHints) {
        frameRect(sx + 370, sy + 143, 58, 24, look.warnFace, look.warnLine, 255, 1);
        label("[신중]", 12, look.warn, sx + 381, sy + 147, 46);
      }

      // 우측 통합 카드: 퍼즐 남은 횟수 · 스킨 색 눈알 · 무서운 소리
      frameRect(sx + 456, sy + 12, 410, 162, look.strip, look.line2, 240, 1);

      // 우상 좌: 퍼즐 남은 횟수
      label("퍼즐 남은 횟수", 11, look.stripMuted, sx + 472, sy + 20);
      var moves = c.puzzleMoves ? 9 : 5;
      label(moves + " / " + moves, 24, look.stripText, sx + 472, sy + 38);
      label(c.puzzleMoves ? "+4회 여유" : "원작 5회", 12, c.puzzleMoves ? look.stripPair : look.stripMuted, sx + 544, sy + 46);
      for (var pi = 0; pi < moves; pi++) {
        rect(sx + 472 + pi * 17, sy + 76, 12, 10, pi < 5 ? look.stripIcon : look.stripPair);
      }

      // 세로 분할선
      rect(sx + 654, sy + 22, 1, 72, look.line2);

      // 우상 우: 스킨 색 눈알
      label("스킨 색 눈알", 11, look.stripMuted, sx + 670, sy + 20);
      var eyeOrig = !c.replaceEyes || c.theme === "original";
      var eyePal = paletteOf(c.theme);
      var eyeCol = eyeOrig ? [196, 36, 32] : (eyePal.colors.eye || eyePal.colors.accentText || eyePal.modal.pillActiveBg);
      var eyeTextCol = readableOn(eyeCol, look.strip, 4.5);
      // 아몬드형 눈알 그래픽(5단 윤곽 + 흰자 + 홍채 + 동공 + 반짝임)
      var ex = sx + 672;
      var ey = sy + 44;
      rect(ex, ey + 9, 52, 4, eyeCol, 230);
      rect(ex + 4, ey + 6, 44, 10, eyeCol, 240);
      rect(ex + 9, ey + 3, 34, 16, eyeCol, 245);
      rect(ex + 15, ey + 1, 22, 20, eyeCol, 255);
      rect(ex + 10, ey + 6, 32, 10, [242, 234, 230], 245);
      rect(ex + 15, ey + 4, 22, 14, [242, 234, 230], 250);
      rect(ex + 19, ey + 4, 14, 14, eyeCol, 255);
      rect(ex + 23, ey + 8, 6, 6, [18, 10, 10], 255);
      rect(ex + 27, ey + 6, 2, 2, [255, 255, 255], 235);
      var eyeTitle = eyeOrig ? (c.replaceEyes ? "원작 스킨 유지" : "원작 붉은 눈") : eyePal.label + " 톤";
      label(eyeTitle, 13, eyeOrig ? look.stripText : eyeTextCol, sx + 732, sy + 42, 124);
      label(eyeOrig ? "기본 상태" : "즉시 반영", 11, look.stripMuted, sx + 732, sy + 60, 120);
      label("모양·깜빡임 유지", 11, look.stripMuted, sx + 670, sy + 80, 180);

      // 우측 하단: 무서운 소리
      rect(sx + 470, sy + 104, 382, 1, look.line2);
      var mutedHorror = c.cuteAudio === "mute_horror";
      // 스피커 아이콘 도형
      var spX = sx + 476;
      var spY = sy + 126;
      var spCol = mutedHorror ? look.stripMuted : look.stripIcon;
      rect(spX, spY + 4, 6, 10, spCol);
      rect(spX + 6, spY + 1, 5, 16, spCol);
      if (mutedHorror) {
        rect(spX + 15, spY + 8, 10, 2, look.stripPair);
      } else {
        rect(spX + 14, spY + 5, 2, 8, spCol);
        rect(spX + 18, spY + 2, 2, 14, spCol);
      }
      label("무서운 소리", 13, look.stripText, sx + 506, sy + 118);
      label(mutedHorror ? "비명·심장음 무음 · 충격음 25%" : "공포 효과음 그대로 재생", 11, look.stripMuted, sx + 506, sy + 138, 226);
      frameRect(sx + 748, sy + 120, 104, 28, mutedHorror ? look.sel : look.strip, mutedHorror ? look.mainIcon : look.closeLine, 255, 1);
      var sndBadge = mutedHorror ? "공포음 무음" : "원작 재생";
      label(sndBadge, 12, mutedHorror ? look.title : look.stripText, sx + 748 + Math.max(4, Math.floor((104 - guessTextWidth(sndBadge, 12)) / 2)), sy + 126, 96);
    }

    // 공통: 화면 덮개(warm · dim — 게임 55-overlay.js 와 같은 색 · 같은 상한)
    if (box.tab !== "ease") {
      SKIN_VEILS.forEach(function (veil) {
        var pct = skinVeilPercent(veil.key, c);
        if (pct > 0) rect(sx, sy, sw, sh, veil.rgb, Math.round(pct * 2.55));
      });
    }
  }

  // 매 프레임 미리보기 애니메이션: 대사 타이핑 · 0.5초 흔들림 · 메뉴 페이드인 · 움직임 줄이기 표시기
  function tickPreviewAnimations() {
    if (!activeModModal) return;
    if (typing) {
      var speed = FX_SPEED[typing.speed];
      var perTick = !speed ? 1 : speed.type === 1 ? typing.cells.length : speed.gap ? 1 / (speed.gap + 1) : 1 + speed.extra;
      var shown = Math.floor(typing.at * perTick);
      typing.cells.forEach(function (cell, i) {
        cell.forEach(function (node) { setNodeVisible(node, i < shown); });
      });
      typing.at = shown >= typing.cells.length + 60 * perTick ? 0 : typing.at + 1;
    }
    if (!previewAnim) return;
    if (previewAnim.shake) {
      var s = previewAnim.shake;
      s.frame += 1;
      var decay = s.frame >= s.total ? 0 : (1 - s.frame / s.total);
      var dx = s.frame >= s.total ? 0 : Math.round(Math.sin(s.frame * 1.4) * s.amp * decay);
      s.nodes.forEach(function (it) {
        if (it.kind === "text" && typeof it.node.setPosition === "function") {
          it.node.setPosition(it.x + dx, it.y);
        } else if (it.kind === "graphic" && typeof root.SAL_resetElement === "function") {
          root.SAL_resetElement(it.node, { type: 0, info: [it.x + dx, it.y, it.w, it.h], color: rgbCol(it.rgb, it.a) });
        }
      });
      if (s.frame >= s.total) previewAnim.shake = null;
    }
    if (previewAnim.menu) {
      var m = previewAnim.menu;
      m.frame += 1;
      var alpha = Math.min(1, m.frame / m.total);
      m.nodes.forEach(function (n) { setNodeOpacity(n, alpha); });
      if (m.frame >= m.total) previewAnim.menu = null;
    }
    if (previewAnim.loop) {
      var lp = previewAnim.loop;
      lp.frame = (lp.frame + 1) % 120;
      var phase = lp.frame < 60 ? lp.frame / 60 : (120 - lp.frame) / 60;
      var lx = lp.baseX + Math.round(phase * 88);
      if (typeof root.SAL_resetElement === "function") {
        root.SAL_resetElement(lp.node, { type: 0, info: [lx, lp.y, 16, 14], color: rgbCol(lp.col, 255) });
      }
    }
  }
  onTick(tickPreviewAnimations);

  function renderPreview(add, x, y, w, h, tab, draft, look, trigger, prevTyping) {
    var shown = draft.paused ? FACTORY : draft;
    var box = {
      x: x, y: y, w: w, h: h, tab: tab, draft: shown, rawDraft: draft,
      pal: paletteOf(partPaletteId(shown, "dialog")),
      trigger: trigger || null,
      prevTyping: prevTyping || null,
      add: function (node) {
        add(node);
        return node;
      }
    };
    drawPreviewBase(box, look);
    runHook("preview", box);
  }
