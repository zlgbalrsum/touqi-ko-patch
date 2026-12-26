  // =========================================================================
  // 70. 화면 부품 — 글자 · 직각 단추 · 토글 스위치. 창에 넣는 것은 모두 여기서 만들어요
  //   색 리터럴은 절대 적지 않고, 호출 쪽(lookOf · shapeColor · paletteOf)에서 받아서 그려요
  // =========================================================================
  // 모드 창과 컴패니언이 쓰는 공통 치수예요. 원작 화면의 조작부에는 적용하지 않아요.
  var MOD_CONTROL = /*__TOUQI_MOD_CONTROLS__*/null;
  function rgbCol(rgb, alpha) {
    return makeSALColor(rgb[0], rgb[1], rgb[2], alpha == null ? 255 : alpha);
  }

  function playUiClickSE() {
    try {
      if (
        root.oaudio &&
        typeof root.oaudio.playSE === "function" &&
        root.tv &&
        root.tv.data &&
        root.tv.data.System &&
        root.tv.data.System.SEClick &&
        typeof root.fileListFato === "function"
      ) {
        var se = root.tv.data.System.SEClick;
        var sePath = root.fileListFato("audio/se/" + se.FileName.name);
        if (sePath) {
          root.oaudio.playSE(sePath, se.Volume);
        }
      }
    } catch (_e) {}
  }

  function makeUiText(text, fontSize, rgb) {
    var lbl = new root.OText(String(text), false, fontSize);
    lbl._touqiModUiText = true;
    if (typeof lbl.setColor === "function") {
      lbl.setColor(rgbCol(rgb, 255));
    }
    return lbl;
  }

  // 글자를 만들기 전에 어림한 너비. 게임이 쓰는 맑은 고딕에서 한글은 한 칸, 띄어쓰기는 0.36칸, 그 밖은 반 칸 남짓이에요
  function guessTextWidth(text, fontSize) {
    var units = 0;
    for (var i = 0; i < text.length; i++) units += text.charCodeAt(i) > 0x2000 ? 1 : text.charAt(i) === " " ? 0.36 : 0.56;
    return units * fontSize;
  }

  function fitFontSize(text, fontSize, maxW, minSize) {
    var floor = minSize || 11;
    var size = fontSize;
    while (size > floor && guessTextWidth(String(text), size) > maxW) size -= 1;
    return size;
  }

  // 창에 놓는 우리 그림(tools/build_modal_icons.py 가 2배로 구워 둔 것). 없으면 "" — 그 자리는 비우지 않아요
  var LOOK_PICTURE_SCALE = 0.5;
  var foundPictures = {};
  function lookPicture(lookId, name) {
    var sub = "preview/look-" + lookId + "-" + name + ".png";
    if (!lookId) return "";
    if (!hasOwn(foundPictures, sub)) {
      var path = probeModFile(sub);
      if (!path) return "";
      foundPictures[sub] = path;
    }
    return foundPictures[sub];
  }

  function makeLookPicture(path, x, y) {
    var bmp = new root.OBitmap("");
    setSpriteDirectPath(bmp, path);
    bmp.setScale(LOOK_PICTURE_SCALE, LOOK_PICTURE_SCALE);
    bmp.setPosition(x, y);
    return bmp;
  }

  // 단추 하나. 직각(r=0) · 1px 단선 · 왼쪽 강조선(leftBar) · 하단 밑줄(bottomBar) · 왼쪽 색 띠(swatch) 지원
  // o = { x, y, w, h, inset, padX, r, outerFill, outerAlpha, outerInset, border, borderW, fill, fillAlpha,
  //       leftBar, leftBarW, bottomBar, bottomBarH, bottomBarPad, swatch, swatchW, swatchEdge,
  //       ink, label, displayLabel, size, minSize, align, onClick, icon }
  function makeButton(o) {
    var btn = new root.OContainer(o.w, o.h);
    var inset = o.inset || 0;
    var r = o.r || 0;
    var bx = inset;
    // 진입 단추는 원작의 누름 상자와 위치를 지키면서 보이는 면만 가운데에 놓아요.
    var faceY = o.faceHeight ? Math.floor((o.h - o.faceHeight) / 2) : 0;
    var by = o.faceHeight ? faceY + (o.outerFill ? inset - (o.outerInset || 0) : 0) : inset;
    var bw = o.w - inset * 2;
    var bh = o.faceHeight ? o.faceHeight - (by - faceY) * 2 : o.h - inset * 2;
    var fillAlpha = o.fillAlpha == null ? 255 : o.fillAlpha;
    var shown = o.displayLabel != null ? String(o.displayLabel) : String(o.label);
    btn.setPosition(o.x, o.y);
    if (typeof root.SALGraphic === "function") {
      var plate = function (px, py, pw, ph, rad, rgb, alpha) {
        if (pw <= 0 || ph <= 0 || !rgb) return;
        btn.addChild(root.SALGraphic(rad ? 4 : 0, rad ? [px, py, pw, ph, rad] : [px, py, pw, ph], rgbCol(rgb, alpha)));
      };
      if (o.faceHeight || (inset && !o.outerFill)) plate(0, 0, o.w, o.h, 0, o.fill || o.border || o.ink, 1);
      if (o.outerFill) {
        var oi = o.outerInset || 0;
        plate(oi, o.faceHeight ? faceY : oi, o.w - oi * 2, o.faceHeight || o.h - oi * 2, r, o.outerFill, o.outerAlpha == null ? 255 : o.outerAlpha);
      }
      var b = o.border ? (o.borderW || 1) : 0;
      if (b && fillAlpha < 255) {
        // 반투명 면일 때 테두리 4변만 따로 그려 안쪽 투명도가 탁해지지 않게 해요
        plate(bx + b, by + b, bw - b * 2, bh - b * 2, 0, o.fill, fillAlpha);
        plate(bx, by, bw, b, 0, o.border, 255);
        plate(bx, by + bh - b, bw, b, 0, o.border, 255);
        plate(bx, by + b, b, bh - b * 2, 0, o.border, 255);
        plate(bx + bw - b, by + b, b, bh - b * 2, 0, o.border, 255);
      } else {
        if (b) plate(bx, by, bw, bh, r, o.border, 255);
        if (o.fill) plate(bx + b, by + b, bw - b * 2, bh - b * 2, r ? Math.max(1, r - b) : 0, o.fill, fillAlpha);
      }
      if (o.swatch) {
        var sw = o.swatchW || 4;
        var swX = bx + b + (o.swatchGap != null ? o.swatchGap : 0);
        var swY = by + b + (o.swatchPadY || 0);
        var swH = bh - b * 2 - (o.swatchPadY || 0) * 2;
        if (o.swatchEdge) plate(swX - 1, swY - 1, sw + 2, swH + 2, 0, o.swatchEdge, 255);
        plate(swX, swY, sw, swH, 0, o.swatch, 255);
      }
      if (o.leftBar) {
        var lw = o.leftBarW || 2;
        plate(bx, by, lw, bh, 0, o.leftBar, 255);
      }
      if (o.bottomBar) {
        var bbH = o.bottomBarH || 2;
        var bbPad = o.bottomBarPad || 0;
        plate(bx + bbPad, by + bh - bbH, bw - bbPad * 2, bbH, 0, o.bottomBar, 255);
      }
    }

    var lead = o.icon ? o.icon.size + o.icon.gap : 0;
    var leftExtra = (o.swatch ? (o.swatchW || 4) + (o.swatchGap || 0) + 4 : 0) + (o.leftBar ? (o.leftBarW || 2) : 0);
    var padX = o.padX != null ? o.padX : (o.align === "left" ? 10 : 6);
    // 긴 이름은 글자 최소 크기부터 지키고 안쪽 여백을 남는 자리 안에서 맞춰요.
    if (o.minSize && o.align !== "left") {
      var room = bw - lead - leftExtra - guessTextWidth(shown, o.minSize);
      padX = Math.min(padX, Math.max(1, Math.floor(room / 2)));
    }
    var maxTextW = Math.max(16, bw - padX * 2 - lead - (o.align === "left" ? 0 : leftExtra));
    if (o.align === "left" && o.padX == null) maxTextW = Math.max(16, bw - padX - leftExtra - 6 - lead);
    var size = fitFontSize(shown, o.size || 14, maxTextW, o.minSize || 10);
    var lbl = makeUiText(shown, size, o.ink);
    var tw = Number(lbl.textWidth) || guessTextWidth(shown, size);
    var th = Number(lbl.textHeight) || size + 3;
    var left;
    if (o.align === "left") {
      left = bx + (o.padX != null ? o.padX : padX + leftExtra);
    } else {
      var usableLeft = bx + leftExtra;
      var usableW = bw - leftExtra;
      left = Math.max(usableLeft + 3, Math.floor(usableLeft + (usableW - lead - tw) / 2));
    }
    var topY = by + Math.max(1, Math.floor((bh - th) / 2));
    if (o.icon) btn.addChild(makeLookPicture(o.icon.path, left, by + Math.round((bh - o.icon.size) / 2)));
    lbl.setPosition(left + lead, topY);
    btn.addChild(lbl);
    btn._touqiLabel = o.label;
    btn._touqiClick = function () {
      try {
        playUiClickSE();
        if (typeof o.onClick === "function") o.onClick();
      } catch (_e) {}
    };
    if (typeof root.SAL_addClick === "function") root.SAL_addClick(btn.element, btn._touqiClick);
    return btn;
  }

  // 직각 토글 스위치(2지선다). 왼쪽에 켜짐/꺼짐 글자, 오른쪽에 직각 트랙과 놉을 놓아요
  function makeToggle(o) {
    var btn = new root.OContainer(o.w, o.h);
    var on = Boolean(o.on);
    var tw = o.trackW || MOD_CONTROL.switchW;
    var th = o.trackH || MOD_CONTROL.switchH;
    var tx = o.w - tw;
    var ty = Math.floor((o.h - th) / 2);
    var stateText = o.stateText || (on ? "켜짐" : "꺼짐");
    btn.setPosition(o.x, o.y);
    if (typeof root.SALGraphic === "function") {
      var box = function (px, py, pw, ph, rgb, alpha) {
        if (pw <= 0 || ph <= 0 || !rgb) return;
        btn.addChild(root.SALGraphic(0, [px, py, pw, ph], rgbCol(rgb, alpha == null ? 255 : alpha)));
      };
      // 클릭 영역 전체가 눌리게 아주 투명한 바닥
      box(0, 0, o.w, o.h, o.trackOff, 1);
      // 트랙 외곽 1px + 트랙 면
      box(tx, ty, tw, th, on ? o.borderOn : o.borderOff);
      box(tx + 1, ty + 1, tw - 2, th - 2, on ? o.trackOn : o.trackOff);
      // 놉(직각 사각형): 켜짐은 밝은 knob, 꺼짐은 바탕과 대비되는 knobOff
      var kw = th - 6;
      var kx = on ? tx + tw - kw - 3 : tx + 3;
      box(kx, ty + 3, kw, kw, on ? o.knob : (o.knobOff || o.borderOff));
    }
    var lbl = makeUiText(stateText, o.size || 13, on ? o.inkOn : o.inkOff);
    var lw = Number(lbl.textWidth) || guessTextWidth(stateText, o.size || 13);
    var lh = Number(lbl.textHeight) || (o.size || 13) + 3;
    lbl.setPosition(Math.max(2, tx - lw - 8), Math.max(1, Math.floor((o.h - lh) / 2)));
    btn.addChild(lbl);
    btn._touqiLabel = stateText;
    btn._touqiToggle = true;
    btn._touqiOn = on;
    btn._touqiClick = function () {
      try {
        playUiClickSE();
        if (typeof o.onClick === "function") o.onClick();
      } catch (_e) {}
    };
    if (typeof root.SAL_addClick === "function") root.SAL_addClick(btn.element, btn._touqiClick);
    return btn;
  }

  // 호환용 단추 생성기
  function makeRoundButton(x, y, w, h, radius, label, fontSize, fillRgb, borderRgb, textRgb, onClick) {
    return makeButton({ x: x, y: y, w: w, h: h, r: radius, border: borderRgb, borderW: 1, fill: fillRgb, ink: textRgb, label: label, size: fontSize, onClick: onClick });
  }
