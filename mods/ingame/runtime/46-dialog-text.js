  // =========================================================================
  // 46. 대사의 글자 색 · 자간 · 줄 간격 · 그림자
  //   엔진은 updateMessage 안에서 글자를 하나씩 만들어 놓아요. 그래서 updateMessage 가 도는 동안만 글자가 놓이는 자리를 바꿔요.
  //   자리는 대사가 시작될 때 47-dialog-plan.js 가 한꺼번에 셈해 둬요(줄 수와 상관없이 먹고, 창을 넘지 않아요).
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

  // 바꿀 대사 색. 원작 그대로면 null. 스킨의 창 위라면 그 창 색에서 읽히는 색이에요
  function dialogRgb(c, noWindow) {
    var shape = noWindow ? null : shapeOf(c);
    if (shape) {
      var ground = shapeColor(c, "paper");
      if (hasOwn(TEXT_COLORS, c.textColor) && contrastOf(TEXT_COLORS[c.textColor], ground) >= 4.5) return TEXT_COLORS[c.textColor];
      var tone = shapeColor(c, shape.text.color);
      return lumaOf(ground) < 0.4 ? brightEnough(tone) : tone;
    }
    if (hasOwn(TEXT_COLORS, c.textColor)) return TEXT_COLORS[c.textColor];
    var id = c.theme;
    if (id === "original") return null;
    var own = PALETTES[id].colors.dialogText;
    return own ? brightEnough(own) : null;
  }

  var DOT_TIGHTEST = -3; // 도트는 칸을 거의 채워서 더 좁히면 옆 글자(외곽선)에 닿아요

  function shrinkWidth(w, spacing) {
    var d = spacing * w / 26;
    return Math.max(1, w + (d < 0 ? -Math.round(-d) : Math.round(d)));
  }

  var FACE_TIGHTEST = -2; // 제 폭 글꼴(52칸 · 한글 여백 4px)에서 겹치지 않는 한계예요

  // 제 폭 글꼴과 도트 글꼴의 실제 자간 환산(게임과 미리보기가 같이 써요)
  function effectiveSpacing(c, useFace) {
    if (useFace) return c.letterSpacing < 0 ? Math.max(FACE_TIGHTEST, c.letterSpacing * (-FACE_TIGHTEST / 4)) : c.letterSpacing;
    return Math.max(c.letterSpacing, DOT_TIGHTEST);
  }

  // 사용자가 고른 자간. 지금 화면에 쓰는 글꼴에 맞춰 너무 좁아지지 않게 해요
  function pickedSpacing(c) {
    return effectiveSpacing(c, Boolean(readyFace(c)));
  }

  // 꼴이 이미 좁혀 둔 자간에 고른 자간을 더해도 글자가 겹치지 않는 데서 멈춰요
  // 글자 폭을 줄였으면 좁히는 양도 그 비율로 줄여요
  function joinSpacing(picked, own, engine, c) {
    var most = engine ? FACE_TIGHTEST - 1 : FACE_TIGHTEST;
    var sum = picked < 0 && own < 0 ? Math.max(Math.min(own, most), picked + own) : picked + own;
    return engine && sum < 0 ? sum * Math.min(1, dotWideOf(c)) : sum;
  }

  // 글 한 갈래(이름 · 선택지 · 대사 기록)를 만들 때 쓸 모습. 원래대로면 null
  function inkFor(c, part) {
    var shape = shapeOf(c);
    var own = shape ? shape[part] : null;
    var face = readyFace(c);
    var spacing = joinSpacing(pickedSpacing(c), face && own && !face.slots ? own.spacing : 0, face && face.engine, c);
    var wide = face ? 1 : dotWideOf(c);
    if (!face && !spacing && wide === 1) return null;
    return { wide: wide, face: face, size: face ? faceSize(c, (own && own.size) || textLookOf(c).size) : GAME_CELL, spacing: spacing };
  }

  // 아래 창에 놓인 글인지. 화면 위쪽이나 오른쪽 구석의 알림 글(퍼즐 안내 등)은 창 그림이 떠 있어도 원작 자리에 둬요
  function inShapeWindow(box, x0, y0) {
    return y0 >= 340 && x0 < box.right - 100;
  }

  // 꼴의 창에서 대사 첫 글자가 놓일 자리(start 는 이름 줄에 맞춘 들여쓰기). 원작이 창보다 왼쪽이나 위에서 시작하는 대사도 창 안으로 들여요
  // back 은 글이 길 때 왼쪽으로 물러날 수 있는 끝이에요. 원작 자리까지이고, 왼쪽에 선 인물(left 는 그 오른쪽 끝) 안으로는 안 들어가요
  function dialogStart(box, x0, y0, left) {
    var back = Math.max(x0 + box.shift[0], box.left);
    var x = Math.max(back, box.start || 0);
    if (left && x >= left - PORTRAIT_GAP) back = Math.max(back, left - PORTRAIT_GAP);
    return { x: x, back: back, y: Math.max(y0 + box.shift[1], box.top) };
  }

  function parseLooseLines(text) {
    try {
      var parsed = root.utils.TextAnalysis(root.utils.madeString(text, 0, 210));
      var cut = parsed.indexOf(String.fromCharCode(206));
      if (cut !== -1) parsed = parsed.slice(0, cut);
      var out = [""];
      var left = parsed;
      for (var guard = 0; left.length && guard < 4000; guard++) {
        var ch = left.charAt(0);
        var code = ch.charCodeAt(0);
        left = left.slice(1);
        if (code === 200) {
          out.push("");
        } else if (code >= 201 && code <= 211) {
          if (code >= 204 && code <= 207) continue;
          var m = /^\[([0-9, ]+)\]/.exec(left);
          if (!m) continue;
          left = left.slice(m[0].length);
          var n = parseInt(m[1], 10);
          if (code === 211 && n > 0) {
            left = left.slice(n);
            for (var r = 0; r < n; r++) out[out.length - 1] += "□";
          } else if (code === 208 && root.tv && root.tv.system && root.tv.system.vars) {
            left = root.tv.system.vars.getVar(n - 1) + left;
          } else if (code === 209 && root.tv && root.tv.system && root.tv.system.varsEx) {
            left = root.tv.system.varsEx.getVar(n - 1) + left;
          } else if (code === 210 && root.tv && root.tv.system && root.tv.system.string) {
            left = root.utils.madeString(root.tv.system.string.getVar(n - 1), 0, 210) + left;
          }
        } else {
          out[out.length - 1] += ch;
        }
      }
      return out;
    } catch (_e) {
      return null;
    }
  }

  function countLines(text) {
    var lines = parseLooseLines(text);
    return lines ? lines.length : Infinity; // 모르면 원래 간격으로 둬요
  }

  function messageFaceWidth(msg) {
    if (msg && msg._touqiFaceEl && typeof root.SAL_getElementWidth === "function") {
      var w = Number(root.SAL_getElementWidth(msg._touqiFaceEl)) || 0;
      if (w > 0) return w;
    }
    var kids = msg && msg.view && msg.view.childList;
    if (!Array.isArray(kids)) return 0;
    for (var i = 0; i < kids.length; i++) {
      var ch = kids[i];
      var url = ch && (ch._touqiLogicalUrl || ch.url);
      if (ch && ch.visible !== false && typeof url === "string" && /^graphics\/face\//i.test(normLogicalPath(url))) {
        return Number(ch.width) || 0;
      }
    }
    return 0;
  }

  // plan 이 없는 대사(얼굴 그림 · \k[n] · \>)가 넓은 자간으로 창을 넘지 않게 가장 긴 줄 기준으로 자간을 줄여요
  function fitLooseSpacing(lines, startX, right, look, baseSpacing) {
    if (!lines || look.spacing <= baseSpacing) return look.spacing;
    var room = right - startX;
    if (room <= 0) return baseSpacing;
    var plain = { face: look.face, size: look.size, spacing: baseSpacing };
    var widestPlain = 0;
    var rowObjs = lines.map(function (str) {
      var arr = str.split("").map(function (ch) { return { ch: ch }; });
      widestPlain = Math.max(widestPlain, lineWidth(arr, plain));
      return arr;
    });
    var allow = Math.max(room, widestPlain);
    for (var sp = look.spacing; sp > baseSpacing; sp--) {
      var test = { face: look.face, size: look.size, spacing: sp };
      var wide = 0;
      for (var i = 0; i < rowObjs.length; i++) wide = Math.max(wide, lineWidth(rowObjs[i], test));
      if (wide <= allow + 0.5) return sp;
    }
    return baseSpacing;
  }

  // 대사 하나가 시작될 때 정해요. 찍히는 도중에 설정이 바뀌어도 한 대사 안에서는 안 섞여요
  function styleForMessage(msg, boxX, boxY) {
    var shape = shapeOf(cfg);
    var words = textLookOf(cfg);
    var framed = shape ? shapeWindowShown(shape, msg) : false;
    var face = readyFace(cfg);
    if (msg.isRoll && !(face && face.slots)) face = null;
    var spacing = msg.isRoll ? 0 : joinSpacing(pickedSpacing(cfg), face ? words.spacing : 0, face && face.engine, cfg);
    var wide = face || msg.isRoll ? 1 : dotWideOf(cfg);
    // 줄 간격을 안 건드렸으면 꼴이 정한 값, 건드렸으면 고른 값이에요
    var step = msg.isRoll ? FONT_LINE_STEP : cfg.lineHeight !== FONT_LINE_STEP ? cfg.lineHeight : face || framed ? words.line : FONT_LINE_STEP;
    var talk = root.tv && root.tv.data && root.tv.data.System && root.tv.data.System.MessageBox && root.tv.data.System.MessageBox.Talk;
    var x0 = talk ? parseInt(Number(boxX) + Number(talk.textX), 10) : 0;
    var y0 = talk ? parseInt(Number(boxY) + Number(talk.textY), 10) : 0;
    var low = Boolean(framed && talk && inShapeWindow(shape.dialog, x0, y0));
    var baseY = low ? Math.max(y0 + shape.dialog.shift[1], shape.dialog.top) : y0;
    var size = face ? faceSize(cfg, words.size) : GAME_CELL;
    var st = {
      rgb: dialogRgb(cfg, !framed),
      ground: framed ? shapeColor(cfg, "paper") : null,
      ink: face ? { face: face, size: size, spacing: 0 } : null,
      plan: null,
      spacing: spacing,
      wide: wide,
      extraLine: 0,
      shiftX: low && !msg.isRoll ? shape.dialog.shift[0] : 0,
      shiftY: low && !msg.isRoll ? baseY - y0 : 0,
      top: y0,
      shadow: SHADOW_ALPHA[cfg.textShadow] ? { alpha: SHADOW_ALPHA[cfg.textShadow], x: SHADOW_SHIFT, y: SHADOW_SHIFT, rgb: [0, 0, 0] } : null
    };
    if (framed && !st.shadow && shape.text.shadow) {
      var own = shape.text.shadow;
      st.shadow = { alpha: own.alpha, x: own.x, y: own.y, rgb: shapeColor(cfg, own.color) };
    }
    var standardStep = Math.floor(msg.lineHeight * 1.5) === FONT_LINE_STEP;
    if (standardStep && !msg.isRoll && step !== FONT_LINE_STEP) {
      var nLines = countLines(msg._touqiTalkText);
      var cellSize = size;
      var bottom = low ? shape.dialog.bottom : 540;
      if (step < FONT_LINE_STEP || nLines <= 1) {
        st.extraLine = step - FONT_LINE_STEP;
      } else {
        var maxStep = Math.floor((bottom - cellSize - (y0 + st.shiftY)) / (nLines - 1));
        st.extraLine = Math.max(FONT_LINE_STEP, Math.min(step, maxStep)) - FONT_LINE_STEP;
      }
    }
    var usual = standardStep && !msg.isRoll && !msg._touqiHasFace;
    if (usual && talk && (face || framed || spacing || wide !== 1 || step !== FONT_LINE_STEP)) {
      try {
        var free = portraitLimits();
        var place = low ? dialogStart(shape.dialog, x0, y0, free.left) : { x: x0, y: y0 };
        st.plan = planDialog(msg._touqiTalkText, {
          x0: x0, y0: y0, left: free.left,
          x: place.x, y: place.y, back: place.back, boxed: low,
          look: { face: face, size: size, spacing: spacing, wide: wide }, step: step,
          right: low ? shape.dialog.right : PLAN_RIGHT, top: low ? shape.dialog.top : PLAN_TOP, bottom: low ? shape.dialog.bottom : PLAN_BOTTOM,
          limit: free.right - (spacing > 0 || low ? 8 : 0), reflow: Boolean(spacing || wide !== 1 || (face && words.reflow))
        });
        // 줄이 많아 창에 안 들어가면 글자를 조금 줄여서 놓아요
        if (st.plan) {
          st.spacing = st.plan.spacing;
          if (st.ink) st.ink = { face: face, size: st.plan.look.size, spacing: 0 };
        }
      } catch (_e) {} // 셈을 못 하면 엔진이 놓는 자리 그대로예요
    }
    if (!st.plan) st.wide = Math.min(1, wide); // 자리를 미리 셈하지 못한 대사는 창을 넘지 않게 넓히지는 않아요
    if (!st.plan && !msg.isRoll && st.spacing > 0) {
      var baseSp = face ? Math.min(0, words.spacing) : 0;
      var loose = parseLooseLines(msg._touqiTalkText);
      if (!loose) {
        st.spacing = baseSp;
      } else if (talk) {
        var freeLoose = portraitLimits();
        var right = Math.min(low ? shape.dialog.right : PLAN_RIGHT, freeLoose.right - 8);
        var startX = x0 + st.shiftX;
        if (msg._touqiHasFace) {
          var fw = messageFaceWidth(msg);
          var fs = root.tv && root.tv.data && root.tv.data.System && root.tv.data.System.MessageBox && root.tv.data.System.MessageBox.FaceStyle;
          if (fw > 0 && msg._touqiFaceSide === "1") right = Math.min(right, 960 - fw);
          else if (fw > 0 && (!fs || fs === 0)) startX += fw;
        }
        st.spacing = fitLooseSpacing(loose, startX, right, { face: face, size: size, spacing: st.spacing }, baseSp);
      }
    }
    return st.rgb || st.ink || st.plan || st.spacing || st.wide !== 1 || st.extraLine || st.shiftX || st.shiftY || st.shadow || st.ground ? st : null;
  }

  var drawing = null; // 지금 updateMessage 가 돌고 있는 대사

  function clearShadows(msg) {
    var list = msg._touqiShadows || [];
    msg._touqiShadows = [];
    list.forEach(function (el) {
      try { root.SAL_destroyElement(el); } catch (_e) {}
    });
  }

  // 도트(26칸)로 놓는 긴 대사를 셈이 줄였으면 글자도 그만큼 줄여요. 꼴의 글꼴은 만들 때 이미 그 크기예요
  function fitGlyph(d, el) {
    var look = d.style.plan && !d.style.plan.dead && d.style.plan.look;
    var k = look && !look.face ? look.size / GAME_CELL : 1;
    var wide = d.style.ink ? 1 : look ? look.wide || 1 : d.style.wide;
    if (k !== 1 || wide !== 1) root.SAL_setElementScale(el, k * wide, k);
  }

  function addShadow(d, x, y) {
    var look = d.style.shadow;
    if (!look || d.glyph !== d.found || typeof root.SALText !== "function") return;
    var el = root.SALText(d.ch, null, !root.systemFont);
    root.SAL_setTextFontSize(el, root.tv.data.System.FontSize);
    root.SAL_setTextColor(el, makeSALColor(look.rgb[0], look.rgb[1], look.rgb[2], look.alpha));
    d.msg._touqiShadows.push(el);
    fitGlyph(d, el);
    d.setChildIndex.call(d.msg.view, el, 41); // 글자는 42 라서 옆 글자를 덮지 않아요
    origSetPosition(el, x + look.x, y + look.y);
  }

  var origSetPosition = root.SAL_setPosition;
  if (typeof origSetPosition === "function") {
    root.SAL_setPosition = function (el, x, y) {
      var d = drawing;
      if (!d || !el || el !== d.glyph || d.msg.isRoll) return origSetPosition.apply(this, arguments);
      var plan = d.style.plan;
      if (plan && !plan.dead) {
        var i = d.msg.bitMapFontArr.length; // 지금 놓는 글자의 번호(빈칸도 세요)
        // 예상과 다른 글자가 나오면(변수가 그새 바뀐 경우 등) 그 뒤로는 엔진 자리를 써요
        if (!plan.at[i] || (el === d.found && plan.chars[i] !== d.ch)) plan.dead = true;
        else {
          x = plan.at[i][0];
          y = plan.at[i][1];
          fitGlyph(d, el);
        }
      }
      if (!plan || plan.dead) {
        var rawY = y;
        fitGlyph(d, el);
        if (d.style.shiftX) x += d.style.shiftX;
        if (d.style.shiftY) y += d.style.shiftY;
        if (d.style.extraLine) {
          var line = Math.round((rawY - d.style.top) / FONT_LINE_STEP);
          if (line > 0) y += line * d.style.extraLine;
        }
      }
      var ret = origSetPosition.call(this, el, x, y);
      try { addShadow(d, x, y); } catch (_e) {}
      return ret;
    };
  }

  var origGetTextSize = root.SAL_getTextSize;
  if (typeof origGetTextSize === "function") {
    root.SAL_getTextSize = function (el) {
      var size = origGetTextSize.apply(this, arguments);
      var d = drawing;
      if (!d || !el || el !== d.glyph || d.msg.isRoll || !size) return size;
      var activePlan = d.style.plan && !d.style.plan.dead ? d.style.plan : null;
      var sp = activePlan ? activePlan.spacing : d.style.spacing;
      if (d.style.ink && faceEls.get(el)) {
        return [glyphAdvance(d.ch, { face: d.style.ink.face, size: d.style.ink.size, spacing: sp }), size[1]];
      }
      var wide = activePlan ? activePlan.look.wide || 1 : d.style.wide;
      if (!sp && wide === 1) return size;
      return [(sp ? shrinkWidth(size[0], sp) : size[0]) * wide, size[1]];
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
      if (d.style.rgb || d.style.ground) {
        // 대사 기본색만 바꿔요. 글 안에서 따로 칠한 색은 그대로예요
        var now = lookupColorMeta(color);
        var base = root.tv.data.System.FontTalkColor;
        if (now && d.style.rgb && now.r === base.R && now.g === base.G && now.b === base.B) {
          use = makeSALColor(d.style.rgb[0], d.style.rgb[1], d.style.rgb[2], 255);
        } else if (now && d.style.ground) {
          var told = readableOn([now.r, now.g, now.b], d.style.ground, 4.5);
          use = makeSALColor(told[0], told[1], told[2], now.a);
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
    var boxX = box && box.Talk ? box.Talk.backX : 0;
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

    around("setHightMessagePosition", function (x, y) {
      boxX = x;
      boxY = y;
    });
    around("Talk", function (t) {
      msg._touqiTalkText = t && t[2];
      msg._touqiHasFace = Boolean(t && t[3]); // 얼굴 그림이 붙는 대사는 엔진이 옆으로 더 밀어요
      msg._touqiFaceSide = t && t[4] != null ? String(t[4]) : "0";
      msg._touqiOwnWindow = Boolean(t && t[7] == "1");
    });
    around("setFacePos", null, function () {
      if (msg._touqiStyle && !msg._touqiStyle.plan) msg._touqiStyle = styleForMessage(msg, boxX, boxY);
    });
    around("refresh", function () {
      if (drawing && drawing.font) drawing.font.blankSpaceW = drawing.blank;
    }, function () {
      msg._touqiStyle = styleForMessage(msg, boxX, boxY);
    });
    around("clearTextBitmapFont", function () { clearShadows(msg); });
    around("dispose", function () { clearShadows(msg); });
    around("setFontVisible", null, function (on) {
      msg._touqiShadows.forEach(function (el) { root.SAL_setElementVisible(el, on); });
    });

    var plainUpdate = msg.updateMessage;
    function origUpdate() {
      var self = this;
      var args = arguments;
      var style = msg._touqiStyle;
      return withInk(style ? style.ink : null, function () {
        return plainUpdate.apply(self, args);
      });
    }
    msg.updateMessage = function () {
      var style = msg._touqiStyle;
      if (!style || !msg.view) return origUpdate.apply(this, arguments);
      var font = root.BitmapFont.getInstance();
      patchFindForDialog(font);
      var view = msg.view;
      var setChildIndex = view.setChildIndex;
      var ownIndex = hasOwn(view, "setChildIndex");
      var blank = font.blankSpaceW;
      if (!msg.isRoll) {
        if (style.ink) font.blankSpaceW = glyphAdvance(" ", { face: style.ink.face, size: style.ink.size, spacing: style.spacing });
        else if (style.spacing || style.wide !== 1) font.blankSpaceW = shrinkWidth(blank || 6, style.spacing) * style.wide;
      }
      var outer = drawing;
      var d = { msg: msg, style: style, glyph: null, found: null, ch: "", setChildIndex: setChildIndex, font: font, blank: blank };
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
      var faceEl = null;
      var origIdx = root.SAL_setElementIndex;
      if (typeof origIdx === "function") {
        root.SAL_setElementIndex = function (parent, el, z) {
          if (z === 3 && el) faceEl = el;
          return origIdx.apply(this, arguments);
        };
      }
      try {
        OrigDialogMessage.apply(this, arguments);
      } finally {
        if (typeof origIdx === "function") root.SAL_setElementIndex = origIdx;
      }
      this._touqiFaceEl = faceEl;
      try { patchDialog(this); } catch (_e) {}
    };
    root.CMessage.prototype = OrigDialogMessage.prototype;
  }
