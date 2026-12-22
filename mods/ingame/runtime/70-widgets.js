  // =========================================================================
  // 70. 화면 부품 — 글자 · 둥근 단추. 창에 넣는 것은 모두 여기서 만들어요
  // =========================================================================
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

  // 글자를 만들기 전에 어림한 너비. 한글은 한 칸, 그 밖은 반 칸 남짓으로 봐요
  function guessTextWidth(text, fontSize) {
    var units = 0;
    for (var i = 0; i < text.length; i++) units += text.charCodeAt(i) > 0x2000 ? 1 : 0.56;
    return units * fontSize;
  }

  function fitFontSize(text, fontSize, maxW) {
    var size = fontSize;
    while (size > 11 && guessTextWidth(String(text), size) > maxW) size -= 1;
    return size;
  }

  function centerTextInBox(lbl, boxW, boxH, fontSize) {
    var tw = Number(lbl.textWidth) || String(lbl.text || "").length * fontSize * 0.65;
    var th = Number(lbl.textHeight) || fontSize + 4;
    var tx = Math.max(4, Math.floor((boxW - tw) / 2));
    var ty = Math.max(2, Math.floor((boxH - th) / 2));
    lbl.setPosition(tx, ty);
  }

  // extra.chips: 단추 아래쪽에 깔 색 띠 [[R,G,B], …]
  function makeRoundButton(x, y, w, h, radius, label, fontSize, fillRgb, borderRgb, textRgb, onClick, extra) {
    var btn = new root.OContainer(w, h);
    var chips = (extra && extra.chips) || [];
    btn.setPosition(x, y);
    if (typeof root.SALGraphic === "function") {
      var borderG = root.SALGraphic(4, [0, 0, w, h, radius], rgbCol(borderRgb, 255));
      var fillG = root.SALGraphic(4, [2, 2, w - 4, h - 4, Math.max(0, radius - 2)], rgbCol(fillRgb, 255));
      btn.addChild(borderG);
      btn.addChild(fillG);
      var chipW = Math.floor((w - 24) / Math.max(1, chips.length));
      chips.forEach(function (rgb, i) {
        btn.addChild(root.SALGraphic(0, [12 + i * chipW, h - 13, chipW, 7], rgbCol(rgb, 255)));
      });
    }
    var size = fitFontSize(label, fontSize, w - 10);
    var lbl = makeUiText(label, size, textRgb);
    centerTextInBox(lbl, w, chips.length ? h - 10 : h, size);
    btn.addChild(lbl);
    btn._touqiLabel = label;

    var wrappedClick = function () {
      try {
        playUiClickSE();
        if (typeof onClick === "function") {
          onClick();
        }
      } catch (_e) {}
    };
    if (typeof root.SAL_addClick === "function") {
      root.SAL_addClick(btn.element, wrappedClick);
    }
    btn._touqiClick = wrappedClick;
    return btn;
  }
