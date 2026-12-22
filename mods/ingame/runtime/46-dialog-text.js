  // =========================================================================
  // 46. 대사의 글자 색 · 자간 · 줄 간격 · 그림자
  //   엔진은 updateMessage 안에서 글자를 하나씩 만들어 놓고, 글자 너비만큼 옆으로 가요.
  //   그래서 updateMessage 가 도는 동안만 「글자 자리」 와 「글자 너비」 를 바꿔 답해요.
  //   처음 값이면 아무것도 안 바꿔요. 화면을 굴러가는 글(isRoll)은 색만 바꿔요
  // =========================================================================
  var TEXT_COLORS = {
    white: [255, 255, 255],
    warm: [255, 238, 214],
    paper: [240, 226, 196],
    cool: [222, 236, 255],
    pink: [255, 214, 226],
    mint: [206, 246, 226]
  };
  var SHADOW_ALPHA = { soft: 120, strong: 200 };
  var SHADOW_SHIFT = 2;
  var OUTLINE_LUMA = 0.745; // 외곽선 셰이더는 이보다 어두운 글자에 외곽선을 안 그려요

  function lumaOf(rgb) {
    return (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
  }

  function brightEnough(rgb) {
    var l = lumaOf(rgb);
    if (l >= OUTLINE_LUMA) return rgb;
    var k = (OUTLINE_LUMA + 0.004 - l) / (1 - l);
    return rgb.map(function (v) { return Math.min(255, Math.ceil(v + (255 - v) * k)); });
  }

  // 바꿀 대사 색. 원작 그대로면 null
  function dialogRgb(c) {
    if (hasOwn(TEXT_COLORS, c.textColor)) return TEXT_COLORS[c.textColor];
    var id = partPaletteId(c, "dialog"); // 대화 창만 따로 고른 판도 따라가요
    if (id === "original") return null;
    var own = PALETTES[id].colors.dialogText;
    return own ? brightEnough(own) : null;
  }

  // 큰 글자와 도트는 칸을 거의 채워서 2 넘게 좁히면 옆 글자에 닿아요
  function spacingFor(c, font, size) {
    return Math.max(c.letterSpacing, font === "pixel" || size === "large" ? -2 : -4);
  }

  function shrinkWidth(w, spacing) {
    return Math.max(1, w + Math.round(spacing * w / 26));
  }

  function countLines(text) {
    try {
      return root.utils.TextAnalysis(root.utils.madeString(text, 0, 210)).split(String.fromCharCode(200)).length;
    } catch (_e) {
      return 3; // 모르면 원래 간격으로 둬요
    }
  }

  // 대사 하나가 시작될 때 정해요. 찍히는 도중에 설정이 바뀌어도 한 대사 안에서는 안 섞여요
  function styleForMessage(msg) {
    var loaded = fontPick && fontPick.files && !fontPick.unread["26"];
    var st = {
      rgb: dialogRgb(cfg),
      spacing: spacingFor(cfg, loaded ? fontPick.font : "pixel", loaded ? fontPick.fontSize : "normal"),
      extraLine: 0,
      shadow: SHADOW_ALPHA[cfg.textShadow] || 0
    };
    if (cfg.lineHeight !== FONT_LINE_STEP && Math.floor(msg.lineHeight * 1.5) === FONT_LINE_STEP && countLines(msg._touqiTalkText) <= 2) {
      st.extraLine = cfg.lineHeight - FONT_LINE_STEP;
    }
    return st.rgb || st.spacing || st.extraLine || st.shadow ? st : null;
  }

  var drawing = null; // 지금 updateMessage 가 돌고 있는 대사
  var dialogInk = false; // 지금 칠하는 글자가 대사인지. 56-skin-text.js 가 대화 창 판과 스킨 가운데 무엇을 볼지 정해요

  function paintingDialog(fn) {
    var before = dialogInk;
    dialogInk = true;
    try {
      return fn();
    } finally {
      dialogInk = before;
    }
  }

  function clearShadows(msg) {
    var list = msg._touqiShadows || [];
    msg._touqiShadows = [];
    list.forEach(function (el) {
      try { root.SAL_destroyElement(el); } catch (_e) {}
    });
  }

  function addShadow(d, x, y) {
    if (!d.style.shadow || d.glyph !== d.found || typeof root.SALText !== "function") return;
    var el = root.SALText(d.ch, null, !root.systemFont);
    root.SAL_setTextFontSize(el, root.tv.data.System.FontSize);
    root.SAL_setTextColor(el, makeSALColor(0, 0, 0, d.style.shadow));
    d.msg._touqiShadows.push(el);
    d.setChildIndex.call(d.msg.view, el, 41); // 글자는 42 라서 옆 글자를 덮지 않아요
    origSetPosition(el, x + SHADOW_SHIFT, y + SHADOW_SHIFT);
  }

  var origSetPosition = root.SAL_setPosition;
  var origGetTextSize = root.SAL_getTextSize;
  if (typeof origSetPosition === "function" && typeof origGetTextSize === "function") {
    root.SAL_setPosition = function (el, x, y) {
      var d = drawing;
      if (!d || !el || el !== d.glyph || d.msg.isRoll) return origSetPosition.apply(this, arguments);
      if (d.style.extraLine) {
        var line = Math.round((y - d.top) / FONT_LINE_STEP);
        if (line === 1) y += d.style.extraLine;
      }
      var ret = origSetPosition.call(this, el, x, y);
      try { addShadow(d, x, y); } catch (_e) {}
      return ret;
    };
    root.SAL_getTextSize = function (el) {
      var size = origGetTextSize.apply(this, arguments);
      var d = drawing;
      if (!d || !el || el !== d.glyph || d.msg.isRoll || !d.style.spacing || !size) return size;
      return [shrinkWidth(size[0], d.style.spacing), size[1]];
    };
  }

  function patchFindForDialog(font) {
    if (!font || font._touqiDialogPatched || typeof font.findBitmapTxt !== "function") return;
    font._touqiDialogPatched = true;
    var find = font.findBitmapTxt;
    font.findBitmapTxt = function (ch, color) {
      var d = drawing;
      if (!d) return find.apply(this, arguments);
      var use = color;
      if (d.style.rgb) {
        // 대사 기본색만 바꿔요. 글 안에서 따로 칠한 색은 그대로예요
        var now = lookupColorMeta(color);
        var base = root.tv.data.System.FontTalkColor;
        if (now && now.r === base.R && now.g === base.G && now.b === base.B) {
          use = makeSALColor(d.style.rgb[0], d.style.rgb[1], d.style.rgb[2], 255);
        }
      }
      d.ch = ch;
      d.found = find.call(this, ch, use);
      return d.found;
    };
  }

  function patchDialog(msg) {
    if (typeof msg.updateMessage !== "function" || typeof msg.refresh !== "function" || !msg.view) return;
    msg._touqiShadows = [];
    var box = root.tv.data.System.MessageBox;
    var boxY = box && box.Talk ? box.Talk.backY : 0;

    function around(name, before, after) {
      var orig = msg[name];
      if (typeof orig !== "function") return;
      msg[name] = function () {
        if (before) before.apply(msg, arguments);
        var ret = orig.apply(this, arguments);
        if (after) after.apply(msg, arguments);
        return ret;
      };
    }

    around("setHightMessagePosition", function (_x, y) { boxY = y; });
    around("Talk", function (t) { msg._touqiTalkText = t && t[2]; });
    around("refresh", null, function () { msg._touqiStyle = styleForMessage(msg); });
    around("clearTextBitmapFont", function () { clearShadows(msg); });
    around("dispose", function () { clearShadows(msg); });
    around("setFontVisible", null, function (on) {
      msg._touqiShadows.forEach(function (el) { root.SAL_setElementVisible(el, on); });
    });

    var plainUpdate = msg.updateMessage;
    function origUpdate() {
      var self = this;
      var args = arguments;
      return paintingDialog(function () { return plainUpdate.apply(self, args); });
    }
    msg.updateMessage = function () {
      var style = msg._touqiStyle;
      if (!style || !msg.view) return origUpdate.apply(this, arguments);
      var font = root.BitmapFont.getInstance();
      patchFindForDialog(font);
      var view = msg.view;
      var setChildIndex = view.setChildIndex;
      var ownIndex = hasOwn(view, "setChildIndex");
      var outer = drawing;
      var d = { msg: msg, style: style, glyph: null, found: null, ch: "", setChildIndex: setChildIndex, top: 0 };
      d.top = parseInt(Number(boxY) + Number(root.tv.data.System.MessageBox.Talk.textY), 10);
      var blank = font.blankSpaceW;
      if (blank && style.spacing && !msg.isRoll) font.blankSpaceW = shrinkWidth(blank, style.spacing);
      view.setChildIndex = function (el, z) {
        var ret = setChildIndex.apply(this, arguments);
        if (z === 42) d.glyph = el;
        return ret;
      };
      drawing = d;
      try {
        return origUpdate.apply(this, arguments);
      } finally {
        drawing = outer;
        font.blankSpaceW = blank;
        if (ownIndex) view.setChildIndex = setChildIndex;
        else delete view.setChildIndex;
      }
    };
  }

  if (typeof root.CMessage === "function") {
    var OrigDialogMessage = root.CMessage;
    root.CMessage = function () {
      OrigDialogMessage.apply(this, arguments);
      try { patchDialog(this); } catch (_e) {}
    };
    root.CMessage.prototype = OrigDialogMessage.prototype;
  }
