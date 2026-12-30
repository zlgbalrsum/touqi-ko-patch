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
  var INK_TONES = {
    ink: [0, 0, 0], umber: [63, 38, 21], indigo: [25, 36, 66], wine: [73, 22, 36]
  };
  function markingColor(name) {
    return hasOwn(INK_TONES, name) ? INK_TONES[name] : INK_TONES.ink;
  }

  function inkDensity(alpha, percent) {
    return Math.min(255, Math.round(alpha * (percent == null ? 100 : percent) / 100));
  }

  function dialogShadow(c, framed) {
    var alpha = SHADOW_ALPHA[c.textShadow];
    if (alpha) {
      alpha = inkDensity(alpha, c.shadowDensity);
      return alpha ? { alpha: alpha, x: c.shadowX, y: c.shadowY, rgb: markingColor(c.shadowTint) } : null;
    }
    // 스킨 고유 그림자에는 사용자 그림자 조정을 덧씌우지 않아요.
    var shape = framed && shapeOf(c);
    var own = shape && shape.text.shadow;
    return own ? { alpha: own.alpha, x: own.x, y: own.y, rgb: shapeColor(c, own.color) } : null;
  }

  function letterSize(size, c) {
    // 글자 하나를 먼저 반올림하면 99%와 101%가 같아져요. 화면에 놓는 자리만 나중에 맞춰요.
    return !c.dialogScale || c.dialogScale === 100 ? size : size * c.dialogScale / 100;
  }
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

  // 원작 글자(26칸)로 놓였을 때의 가장 긴 줄
  function plainWidth(text) {
    var plain = { face: null, size: GAME_CELL, spacing: 0 };
    return Math.max.apply(null, (parseLooseLines(text) || [""]).map(function (line) {
      return lineWidth(line.split("").map(function (ch) { return { ch: ch }; }), plain);
    }));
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
    var film = talk && !low && !msg.isRoll ? captionFrame(x0, y0, plainWidth(msg._touqiTalkText)) : null;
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
      shadow: dialogShadow(cfg, framed)
    };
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
    var tuned = letterSize(size, cfg) !== size || cfg.dialogAlign !== "left" || cfg.dialogInset || cfg.wordGap || cfg.paragraphGap;
    if (usual && talk && (face || framed || spacing || wide !== 1 || step !== FONT_LINE_STEP || tuned)) {
      try {
        var free = portraitLimits();
        var place = low ? dialogStart(shape.dialog, x0, y0, free.left) : { x: x0, y: y0 };
        st.plan = planDialog(msg._touqiTalkText, {
          x0: x0, y0: y0, left: free.left,
          x: place.x, y: place.y, back: place.back, boxed: low,
          look: { face: face, size: letterSize(size, cfg), spacing: spacing, wide: wide, wordGap: cfg.wordGap }, step: step,
          align: cfg.dialogAlign, inset: cfg.dialogInset, paragraphGap: cfg.paragraphGap, originalSize: size,
          right: low ? shape.dialog.right : film ? film.right : PLAN_RIGHT, top: low ? shape.dialog.top : film ? film.top : PLAN_TOP,
          bottom: low ? shape.dialog.bottom : film ? 0 : PLAN_BOTTOM, // 자막은 줄이 늘면 영상 안쪽(위)으로 올려요
          limit: free.right - (spacing > 0 || low || tuned ? 8 : 0), reflow: Boolean(spacing || wide !== 1 || (face && words.reflow))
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
        var right = Math.min(low ? shape.dialog.right : film ? film.right : PLAN_RIGHT, freeLoose.right - 8);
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
  var plainLayout = { spacing: 0, wide: 1 }; // 원작 글자도 원래 위치와 색만 따로 기억해요.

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
    if ((k !== 1 || wide !== 1) && typeof root.SAL_setElementScale === "function") root.SAL_setElementScale(el, k * wide, k);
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
      if (el === d.found && d.msg.bitMapFontArr) {
        d.msg._touqiPrinted[d.msg.bitMapFontArr.length] = {
          ch: d.ch, color: d.originalColor, x: x, y: y,
          measured: Boolean(d.style.ink || d.style.spacing || d.style.wide !== 1)
        };
      }
      if (d.style === plainLayout) return origSetPosition.apply(this, arguments);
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

  function dialogGlyphColor(style, color) {
    if (!style.rgb && !style.ground) return color;
    var now = lookupColorMeta(color);
    var base = root.tv.data.System.FontTalkColor;
    if (now && style.rgb && now.r === base.R && now.g === base.G && now.b === base.B) {
      return makeSALColor(style.rgb[0], style.rgb[1], style.rgb[2], 255);
    }
    if (now && style.ground) {
      var told = readableOn([now.r, now.g, now.b], style.ground, 4.5);
      return makeSALColor(told[0], told[1], told[2], now.a);
    }
    return color;
  }

  function patchFindForDialog(font) {
    if (!font || font._touqiDialogPatched || typeof font.findBitmapTxt !== "function") return;
    font._touqiDialogPatched = true;
    var find = font.findBitmapTxt;
    font.findBitmapTxt = function (ch, color) {
      var d = drawing;
      if (!d) return find.apply(this, arguments);
      d.originalColor = color;
      d.ch = ch;
      d.found = find.call(this, ch, dialogGlyphColor(d.style, color));
      return d.found;
    };
  }

  // 설정을 열 때 그려져 있던 부분만 바꿔요. Talk · updateMessage를 호출하지 않아서
  // 대사가 밀리거나 음성·시간·이야기 효과가 처음부터 다시 시작하지 않아요.
  function letterRun(msg) {
    return { glyphs: msg.bitMapFontArr.slice(), shadows: msg._touqiShadows, style: msg._touqiStyle };
  }

  function showRun(run, visible) {
    run.glyphs.concat(run.shadows).forEach(function (el) {
      if (el) root.SAL_setElementVisible(el, visible);
    });
  }

  function disposeRun(msg, run) {
    run.glyphs.concat(run.shadows).forEach(function (el) {
      if (!el) return;
      try {
        var view = msg.view;
        if (view && Array.isArray(view.childList) && view.childList.indexOf(el) >= 0 && typeof view.removeChild === "function")
          view.removeChild(el);
        else root.SAL_destroyElement(el);
      } catch (_e) {}
    });
  }

  function swapRun(msg, run) {
    // 엔진이 들고 있는 목록과 글자 번호는 바꾸지 않아요. 빈칸은 0 그대로예요.
    run.glyphs.forEach(function (el, i) { msg.bitMapFontArr[i] = el; });
    msg._touqiShadows = run.shadows;
    msg._touqiStyle = run.style;
  }

  function settleLiveLetters(msg, restore) {
    var old = msg._touqiOriginalLetters;
    if (!old) return false;
    var firstFace = old.style && old.style.ink && old.style.ink.face;
    var canReturn = restore && (firstFace || null) === readyFace(cfg) && old.glyphs.length === msg.bitMapFontArr.length;
    if (canReturn) {
      showRun(old, msg._touqiLettersVisible);
      var current = letterRun(msg);
      swapRun(msg, old);
      disposeRun(msg, current);
    } else disposeRun(msg, old);
    msg._touqiOriginalLetters = null;
    return canReturn;
  }

  // 원래 자리에서 시작해야 하는 얼굴 대사·변수 대사는 새 변수값으로 전체 폭을 짐작할 수 없어요.
  // 이미 찍힌 줄을 직접 재서 자간을 먼저 양보하고, 그래도 길 때만 글자 자체를 줄여요.
  function fitPrintedRows(msg, glyphs, letters, style, look) {
    var shape = style.ground && shapeOf(cfg);
    var edge = shape ? shape.dialog.right : PLAN_RIGHT;
    var right = Math.min(edge, portraitLimits().right - 8);
    if (msg._touqiHasFace && msg._touqiFaceSide === "1") right = Math.min(right, 960 - messageFaceWidth(msg));
    var lines = [], row;
    glyphs.forEach(function (el, i) {
      if (!el) {
        if (row) row.cells.push({ ch: " " });
        return;
      }
      var p = letters[i];
      if (!row || row.y !== p.y) {
        var x = p.x + (style.shiftX || 0);
        var bound = right > x + GAME_CELL ? right : edge > x + GAME_CELL ? edge : 960;
        row = { y: p.y, room: Math.max(1, bound - x), cells: [] };
        lines.push(row);
      }
      row.cells.push(p);
    });
    function fit() {
      var ratio = 1;
      lines.forEach(function (line) {
        var width = lineWidth(line.cells, look);
        if (width > line.room) ratio = Math.min(ratio, (line.room - 0.5) / width);
      });
      return ratio;
    }
    var scale = fit();
    while (scale < 1 && look.spacing > 0) {
      look.spacing = Math.max(0, look.spacing - 1);
      scale = fit();
    }
    style.spacing = look.spacing;
    if (scale < 1) {
      if (style.ink) style.ink.size = look.size *= scale;
      else style.wide = look.wide *= scale;
    }
  }

  function refreshPrinted(msg, boxX, boxY) {
    if (drawing || typeof origSetPosition !== "function" || typeof msg.view.setChildIndex !== "function" ||
      typeof root.SAL_setElementVisible !== "function" || typeof root.SALText !== "function" ||
      !Array.isArray(msg.bitMapFontArr) || !msg.bitMapFontArr.length) return false;
    var visible = msg._touqiLettersVisible;
    var current = letterRun(msg);
    var style = styleForMessage(msg, boxX, boxY) || plainLayout;
    var plan = style.plan;
    var letters = msg._touqiPrinted;
    // 그림 문자를 추측하지 않아요. 직전 시험판을 남기지 않고 가능한 원래 모습으로 돌려요.
    if (current.glyphs.some(function (el, i) { return el && !letters[i]; })) {
      settleLiveLetters(msg, true);
      return false;
    }
    // 표시 중에 변수가 바뀌면 새 값이나 다음 대사를 끌어오지 않고 보이는 줄만 다시 재요.
    if (plan && current.glyphs.some(function (el, i) {
      return el && (plan.chars[i] !== letters[i].ch || !plan.at[i]);
    })) {
      plan = style.plan = null;
      style.wide = Math.min(1, style.wide);
    }
    var remeasure = !plan && (style.ink || style.spacing || style.wide !== 1 || letters.some(function (p) { return p && p.measured; }));
    var loose = { face: style.ink && style.ink.face, size: style.ink ? style.ink.size : GAME_CELL,
      spacing: style.spacing, wide: style.wide };
    if (remeasure) {
      if (style === plainLayout) style = { spacing: 0, wide: 1 };
      fitPrintedRows(msg, current.glyphs, letters, style, loose);
    }
    var row, cursor;
    var next = { glyphs: [], shadows: [], style: style === plainLayout ? null : style };
    var d = { style: style, msg: { view: msg.view, _touqiShadows: next.shadows }, setChildIndex: msg.view.setChildIndex };
    try {
      withInk(style.ink || null, function () {
        current.glyphs.forEach(function (el, i) {
          if (!el) {
            if (!plan && row !== undefined) cursor += glyphAdvance(" ", loose);
            next.glyphs.push(el);
            return;
          }
          var p = letters[i];
          var x = plan ? plan.at[i][0] : p.x + (style.shiftX || 0);
          var y = plan ? plan.at[i][1] : p.y + (style.shiftY || 0);
          // 얼굴을 끼운 대사는 엔진이 밀어 둔 첫 자리에서 시작하고 바뀐 폭과 빈칸을 더해요.
          if (remeasure) {
            if (row !== p.y) { row = p.y; cursor = x; }
            x = Math.round(cursor);
            cursor += glyphAdvance(p.ch, loose);
          }
          if (!plan && style.extraLine) y += Math.max(0, Math.round((p.y - style.top) / FONT_LINE_STEP)) * style.extraLine;
          var color = dialogGlyphColor(style, p.color);
          var fresh = root.SALText(p.ch, null, !root.systemFont);
          if (!fresh) throw new Error("대사 글자를 준비할 수 없어요");
          next.glyphs.push(fresh);
          root.SAL_setTextFontSize(fresh, root.tv.data.System.FontSize);
          root.SAL_setTextColor(fresh, encodeOpaqueTextColor(color));
          var meta = lookupColorMeta(color);
          if (meta && glyphColorMeta && typeof fresh === "object") glyphColorMeta.set(fresh, meta);
          d.ch = p.ch;
          d.glyph = d.found = fresh;
          fitGlyph(d, fresh);
          msg.view.setChildIndex(fresh, 42);
          origSetPosition(fresh, x, y);
          addShadow(d, x, y);
        });
      });
      if (!visible) showRun(next, false);
      if (!msg._touqiOriginalLetters) {
        showRun(current, false);
        msg._touqiOriginalLetters = current;
      } else disposeRun(msg, current);
      swapRun(msg, next);
      return true;
    } catch (err) {
      disposeRun(msg, next);
      showRun(current, visible);
      throw err;
    }
  }

  function patchDialog(msg) {
    if (typeof msg.updateMessage !== "function" || typeof msg.refresh !== "function" || !msg.view) return;
    msg._touqiShadows = [];
    msg._touqiPrinted = [];
    msg._touqiLettersVisible = true;
    var box = root.tv.data.System.MessageBox;
    var boxX = box && box.Talk ? box.Talk.backX : 0;
    var boxY = box && box.Talk ? box.Talk.backY : 0;
    var unseenSave = false;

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
      msg._touqiLettersVisible = true;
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
    function clearPrinted() {
      msg._touqiPrinted = [];
      msg._touqiInkPending = false;
      unseenSave = false;
      settleLiveLetters(msg, false);
      clearShadows(msg);
    }
    around("clearTextBitmapFont", clearPrinted);
    around("dispose", clearPrinted);
    function finishHiddenLetters() {
      if (!msg._touqiInkPending || !msg._touqiLettersVisible || !msg.view || msg.view.visible === false ||
        (msg.isShowing && !msg.isShowing()) || drawing) return;
      try {
        msg._touqiRestyle(liveOwner ? "preview" : "commit", true);
        refreshName(msg);
      } catch (err) {
        if (hookErrors.length < 20) hookErrors.push("글자 표시: " + err.message);
      } finally {
        // 아직 못 읽는 특수 글자가 있어도 매 프레임 다시 그리지는 않아요.
        msg._touqiInkPending = false;
      }
    }
    around("setFontVisible", null, function (on) {
      msg._touqiLettersVisible = Boolean(on);
      msg._touqiShadows.forEach(function (el) { root.SAL_setElementVisible(el, on); });
      if (on) finishHiddenLetters();
    });
    var setViewVisible = msg.view.setVisible;
    if (typeof setViewVisible === "function") msg.view.setVisible = function (on) {
      var result = setViewVisible.apply(this, arguments);
      if (on) finishHiddenLetters();
      return result;
    };
    msg._touqiRestyle = function (phase, changed) {
      if (phase === "restore" && (msg._touqiOriginalLetters || unseenSave)) {
        msg._touqiInkPending = false;
        // 감춘 채로 저장하면 첫 그림이 마지막 저장값보다 오래됐을 수 있어요.
        if (!unseenSave && settleLiveLetters(msg, true)) return;
        changed = true;
      }
      try {
        if ((changed || msg._touqiInkPending) && !msg.isRoll && msg._touqiTalkText) {
          msg._touqiInkPending = true;
          if (visibleDialog(msg)) {
            msg._touqiInkPending = !refreshPrinted(msg, boxX, boxY);
          }
        }
      } finally {
        if (phase !== "preview") {
          settleLiveLetters(msg, false);
          unseenSave = Boolean(msg._touqiInkPending);
        }
      }
    };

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
      if (msg._touqiInkPending) finishHiddenLetters();
      var style = msg._touqiStyle || plainLayout;
      if (!msg.view || typeof msg.view.setChildIndex !== "function" || !msg.bitMapFontArr || !root.BitmapFont ||
        typeof root.BitmapFont.getInstance !== "function")
        return origUpdate.apply(this, arguments);
      var font = root.BitmapFont.getInstance();
      if (!font) return origUpdate.apply(this, arguments);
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
