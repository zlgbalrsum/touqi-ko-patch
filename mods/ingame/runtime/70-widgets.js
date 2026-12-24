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

  // 글자를 만들기 전에 어림한 너비. 게임이 쓰는 맑은 고딕에서 한글은 한 칸, 띄어쓰기는 0.35칸, 그 밖은 반 칸 남짓이에요
  function guessTextWidth(text, fontSize) {
    var units = 0;
    for (var i = 0; i < text.length; i++) units += text.charCodeAt(i) > 0x2000 ? 1 : text.charAt(i) === " " ? 0.36 : 0.56;
    return units * fontSize;
  }

  function fitFontSize(text, fontSize, maxW) {
    var size = fontSize;
    while (size > 11 && guessTextWidth(String(text), size) > maxW) size -= 1;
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

  // 단추 하나. o = { x, y, w, h(누르는 칸), inset(보이는 칸을 위아래로 줄일 만큼), r, border, borderW, fill, drop, ink, label, size, onClick,
  //   icon: { path, size, gap }(글자 바로 앞 · 글자와 한 덩이로 가운데), chips: 아래쪽 색 띠 [[R,G,B], …], chipEdge: 색 띠의 가는 테 }
  function makeButton(o) {
    var btn = new root.OContainer(o.w, o.h);
    var inset = o.inset || 0;
    var chips = o.chips || [];
    var h = o.h - inset * 2;
    btn.setPosition(o.x, o.y);
    if (typeof root.SALGraphic === "function") {
      var plate = function (x, y, w, ph, r, rgb, alpha) {
        btn.addChild(root.SALGraphic(r ? 4 : 0, r ? [x, y, w, ph, r] : [x, y, w, ph], rgbCol(rgb, alpha)));
      };
      if (inset) plate(0, 0, o.w, o.h, 0, o.fill, 1); // 안 보이는 칸까지 눌려요(아주 투명하면 엔진이 건너뛸 수 있어서 1 이에요)
      if (o.drop) plate(0, inset + 2, o.w, h, o.r, o.drop);
      if (o.border) plate(0, inset, o.w, h, o.r, o.border);
      var b = o.border ? o.borderW : 0;
      plate(b, inset + b, o.w - b * 2, h - b * 2, Math.max(1, o.r - b), o.fill);
      if (chips.length) {
        var chipW = Math.floor((o.w - 24) / chips.length);
        if (o.chipEdge) plate(11, inset + h - 14, chipW * chips.length + 2, 9, 0, o.chipEdge); // 바탕과 비슷한 색 띠도 보이게요
        chips.forEach(function (rgb, i) { plate(12 + i * chipW, inset + h - 13, chipW, 7, 0, rgb); });
      }
    }
    var lead = o.icon ? o.icon.size + o.icon.gap : 0;
    var size = fitFontSize(o.label, o.size, o.w - (lead ? 10 : 12) - lead);
    var lbl = makeUiText(o.label, size, o.ink);
    var room = chips.length ? h - 10 : h;
    var tw = Number(lbl.textWidth) || guessTextWidth(o.label, size);
    var th = Number(lbl.textHeight) || size + 4;
    var left = Math.max(4, Math.floor((o.w - lead - tw) / 2));
    if (o.icon) btn.addChild(makeLookPicture(o.icon.path, left, inset + Math.round((room - o.icon.size) / 2)));
    lbl.setPosition(left + lead, inset + Math.max(2, Math.floor((room - th) / 2)));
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

  // 게임 설정 화면에 얹는 단추(85-system.js). 게임 그림 위라 스킨 색 그대로예요
  function makeRoundButton(x, y, w, h, radius, label, fontSize, fillRgb, borderRgb, textRgb, onClick) {
    return makeButton({ x: x, y: y, w: w, h: h, r: radius, border: borderRgb, borderW: 2, fill: fillRgb, ink: textRgb, label: label, size: fontSize, onClick: onClick });
  }
