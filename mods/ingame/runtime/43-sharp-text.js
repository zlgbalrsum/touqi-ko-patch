  // =========================================================================
  // 43. 선명한 글자 — 글꼴 파일로 그리는 글자(대화방 · 설정 창 · 안내 글)를 창 화소 크기로 만들어서 놓아요
  //   엔진은 이 글자를 960×540 크기로 만든 다음 창 크기만큼 늘려요. 그래서 창이 크면 획이 뭉개져요.
  //   여기서는 처음부터 창에 보일 크기로 만들고 그만큼 줄여서 놓아요. 크기를 물으면 원래 크기로 답해요.
  //   대화방은 말풍선을 효과판(960×540 으로 먼저 그리는 판)에 그려서, 만드는 동안만 보통 판으로 바꿔요.
  //   장평(글자의 가로 폭)도 여기서 먹여요
  // =========================================================================
  var SHARP_GUESS = 2; // 창 크기를 못 읽었을 때의 배율
  var SHARP_MOST = 4;
  var SHARP_DOTS = 180; // 이보다 큰 글자는 엔진이 못 만들어요(256점 판에 그려요)
  var CONFIG_HEAD = '{\n  "gameName": "Touqi",\n  "debugL'; // 게임 설정 파일이 늘 이 글로 시작해요. 앞 32바이트의 가림을 벗길 때 써요
  var MOD_INDEX = getModIndex();
  var sharpK = SHARP_GUESS;
  var sharpWindow = null; // { full, width }
  var sharpEls = makeElementStore();
  var sharpLive = false;
  var BOLD_DOTS = 60; // 테두리는 몇 점짜리 글자든 굵기가 같아요. 작은 창에서 획이 뭉치지 않게 이보다 작게는 안 만들어요(원래 굵은 주아는 더 크게)
  var EDGE_ALPHA = { standard: 170, strong: 255 };
  var pickedInk = false; // 고른 글꼴로 적는 글자(대사 · 이름 · 말풍선 등)를 만드는 동안만 참이에요. 설정 창의 글은 안 굵어져요

  // 켤 때의 창 너비와 전체 화면 여부로 960 한 칸이 화면 몇 점인지 셈해요. 화면 배율과 크기는 설치할 때 적어 둔 값이에요
  function sharpScale(win, screen) {
    var s = screen || {};
    var k = win.full ? Math.min((s.w || 2560) / 960, (s.h || 1440) / 540) : win.width * (s.dpi || 1.5) / 960;
    return isFinite(k) && k > 0 ? Math.min(SHARP_MOST, Math.max(1, k)) : SHARP_GUESS;
  }

  function readGameConfig(buf) {
    var b = new Uint8Array(buf);
    if (b.length < 64) return null;
    var heads = [CONFIG_HEAD, CONFIG_HEAD.replace(/\n/g, "\r\n").slice(0, 32)];
    for (var h = 0; h < heads.length; h++) {
      var text = "";
      for (var i = 0; i < b.length; i++) {
        var at = i % 64;
        if (at > 31) at = 63 - at;
        text += String.fromCharCode(b[i] ^ b[at] ^ heads[h].charCodeAt(at));
      }
      var width = /"winWidth":\s*(\d+)/.exec(text);
      var full = /"fullScreen":\s*(true|false)/.exec(text);
      if (width) return { width: Number(width[1]), full: Boolean(full && full[1] === "true") };
    }
    return null;
  }

  try {
    if (typeof root.SAL_request === "function") {
      root.SAL_request("Asset/config.bin", "get", "arraybuffer", function (status, buf) {
        try {
          sharpWindow = status === 200 && buf && buf.byteLength ? readGameConfig(buf) : null;
          if (sharpWindow) sharpK = sharpScale(sharpWindow, MOD_INDEX.screen);
        } catch (_e) {}
      });
    }
  } catch (_e) {}

  // 설정 창의 견본은 아직 적용하지 않은 값으로 그려요
  var textDraft = null;
  function textCfg() { return textDraft || cfg; }
  function withTextCfg(c, fn) {
    var before = textDraft;
    textDraft = c;
    try {
      return fn();
    } finally {
      textDraft = before;
    }
  }

  // 지금 장평. 100 이 고른 꼴의 기본 폭이에요. 꼴이 좁혀 둔 폭은 조선굴림에 맞춘 값이라 글꼴 모음에는 안 먹여요
  function wideOf(c, face) {
    var shape = shapeOf(c);
    return (shape && !(face && face.slots) && shape.text.wide || 1) * c.textWide / 100;
  }

  // 글꼴 모음(screen-fonts/faces). 아홉 글꼴의 글자가 빈 유니코드 자리에 옮겨 담겨 있어서, 그릴 때만 글자를 그 자리로 바꿔요.
  // 엔진에 넘기는 글만 바뀌고 text 같은 바깥 값은 원래 글자 그대로예요
  var fileFace = null; // 지금 만드는 글자를 그릴 모음 글꼴. 없으면 화면 글꼴(msyh.ttc 자리)이에요
  function withFileFace(face, fn) {
    var before = fileFace;
    fileFace = face && face.slots ? face : null;
    try {
      return fn();
    } finally {
      fileFace = before;
    }
  }

  // 한 자라도 없으면 "". 엔진은 두 글꼴이 섞인 글을 못 그려요
  function slotText(face, text) {
    var out = "";
    for (var i = 0; i < text.length; i++) {
      if (!hasOwn(face.slots, text.charAt(i))) return "";
      out += face.slots[text.charAt(i)];
    }
    return out;
  }

  // 구운 글꼴(도트 등)의 장평. 꼴이 정한 폭은 그 꼴의 글꼴에만 먹어서 사용자가 고른 값만 써요
  function dotWideOf(c) { return c.textWide / 100; }

  (function () {
    var need = ["SALText", "SAL_setTextFontSize", "SAL_getTextSize", "SAL_setElementScale"];
    if (!need.every(function (n) { return typeof root[n] === "function"; })) return;
    sharpLive = true;
    var text = root.SALText;
    var setSize = root.SAL_setTextFontSize;
    var textSize = root.SAL_getTextSize;
    var setScale = root.SAL_setElementScale;

    function put(el, st) { setScale(el, st.sx * st.wide / st.r, st.sy / st.r); }
    // 글자를 넣을 칸. 엔진은 줄여 놓기 전의 크기로 칸을 재서, 크게 만든 글자는 칸도 그만큼 키워야 보이는 폭이 같아요
    var setBox = root.SAL_setElementSize;
    function putBox(el, st) {
      if (!st.box || typeof setBox !== "function") return undefined;
      function up(v, k) { return typeof v === "number" && isFinite(v) ? Math.ceil(v * k - 1e-6) : v; }
      return st.size ? setBox(el, up(st.box[0], st.r / st.wide), up(st.box[1], st.r)) : setBox(el, st.box[0], st.box[1]);
    }
    if (typeof setBox === "function") {
      root.SAL_setElementSize = function (el, w, h) {
        var st = sharpEls.get(el);
        if (!st) return setBox.apply(this, arguments);
        st.box = [w, h];
        return putBox(el, st);
      };
    }
    function fit(el, st, size, line) {
      st.size = size;
      st.line = line;
      if (st.dots) {
        st.r = 26 / size;
        put(el, st);
        return putBox(el, st);
      }
      var dots = st.sharp ? Math.max(1, Math.round(Math.min(size * sharpK, Math.max(size, SHARP_DOTS)))) : size;
      if (st.bold) dots = Math.max(dots, st.face && st.face.id === "jua" ? BOLD_DOTS * 1.5 : BOLD_DOTS);
      st.r = dots / size;
      var res = line == null ? setSize(el, size * st.r) : setSize(el, size * st.r, line * st.r);
      put(el, st);
      putBox(el, st);
      return res;
    }
    // 화면 글꼴에 없는 글자(줄표 · 얼굴 문자 등)는 한 글자씩일 때 도트 글꼴로 메워요
    // 맑은 고딕일 때는 게임의 다른 글꼴에도 없는 글자(gaps)만 메워요
    var lacks = String((MOD_INDEX.engineFont ? MOD_INDEX.engineFont.lacks : MOD_INDEX.gaps) || "");
    function patched(ch) {
      if (ch.length !== 1 || !lacks || lacks.indexOf(ch) === -1) return false;
      var font = root.BitmapFont && root.BitmapFont.getInstance();
      return Boolean(font && font.bitMapDataArr && font.bitMapDataArr[encodeURIComponent(ch)]);
    }
    var style = root.SAL_setTextStyle;
    root.SALText = function (_text, _font, useBitmap) {
      var face = useBitmap || cfg.paused ? null : fileFace;
      var slots = face ? slotText(face, String(_text)) : "";
      if (!useBitmap && !cfg.paused && !slots && patched(String(_text))) {
        var dots = text.call(this, _text, null, true);
        setSize(dots, 26);
        sharpEls.set(dots, { sharp: false, dots: true, wide: wideOf(textCfg(), face), size: 26, line: null, r: 1, sx: 1, sy: 1 });
        return dots;
      }
      var el = slots ? text.call(this, slots, _font, useBitmap) : text.apply(this, arguments);
      sharpEls.drop(el);
      var bold = (pickedInk || face) && textCfg().fontWeight === "bold" && typeof style === "function";
      // 화면 글꼴은 별도 글자표(face)가 없어요. 실제로 고른 글을 그릴 때만 먹선을 써요.
      var edge = pickedInk && !bold && typeof style === "function";
      if (!useBitmap && !cfg.paused && (face || bold || edge || textCfg().sharpText || wideOf(textCfg()) !== 1)) {
        sharpEls.set(el, { sharp: textCfg().sharpText, wide: wideOf(textCfg(), face), size: 0, line: null, r: 1, sx: 1, sy: 1, face: face, bold: bold, edge: edge });
      }
      return el;
    };
    var reset = root.SAL_resetElement;
    if (typeof reset === "function") {
      root.SAL_resetElement = function (el, next) {
        var st = typeof next === "string" ? sharpEls.get(el) : null;
        var slots = st && st.face ? slotText(st.face, next) : "";
        return slots ? reset.call(this, el, slots) : reset.apply(this, arguments);
      };
    }
    // 도트 글자는 셰이더가 외곽선을 그려요. 모음 글꼴의 글자는 여기서 같은 규칙(밝은 글자에만)으로 둘러요
    function edgeText(self, el, color) {
      var c = lookupColorMeta(color);
      var values = textCfg();
      var hue = markingColor(values.edgeTint);
      var weight = values.edgeWidth;
      var alpha = inkDensity(EDGE_ALPHA[values.textOutline] || 0, values.edgeDensity);
      if (!c || c.a < 40 || lumaOf([c.r, c.g, c.b]) < OUTLINE_LUMA) alpha = 0;
      style.call(self, el, { style: alpha ? 1 : 0, color: makeSALColor(hue[0], hue[1], hue[2], alpha), offsetX: weight, offsetY: weight });
    }
    // 「굵게」 는 글자색 그대로인 테두리를 둘러서 만들어요. 글자색이 바뀌면 테두리도 같이 바꿔요
    var setColor = root.SAL_setTextColor;
    if (typeof setColor === "function" && typeof style === "function") {
      root.SAL_setTextColor = function (el, color) {
        var res = setColor.apply(this, arguments);
        var st = sharpEls.get(el);
        if (st && st.bold) style.call(this, el, { style: 1, color: color, offsetX: 1, offsetY: 1 });
        else if (st && st.edge) edgeText(this, el, color);
        return res;
      };
    }
    root.SAL_setTextFontSize = function (el, size, line) {
      var st = sharpEls.get(el);
      return st && size > 0 ? fit(el, st, Number(size), line) : setSize.apply(this, arguments);
    };
    root.SAL_setElementScale = function (el, x, y) {
      var st = sharpEls.get(el);
      if (!st) return setScale.apply(this, arguments);
      st.sx = Number(x);
      st.sy = Number(y);
      return put(el, st);
    };
    root.SAL_getTextSize = function (el) {
      var got = textSize.apply(this, arguments);
      var st = sharpEls.get(el);
      return st && got ? [got[0] * st.wide / st.r, got[1] / st.r] : got;
    };
    [["SAL_getElementWidth", true], ["SAL_getElementHeight", false]].forEach(function (g) {
      var orig = root[g[0]];
      if (typeof orig !== "function") return;
      root[g[0]] = function (el) {
        var got = orig.apply(this, arguments);
        var st = sharpEls.get(el);
        return st ? got * (g[1] ? st.wide : 1) / st.r : got;
      };
    });
    if (typeof style === "function") {
      root.SAL_setTextStyle = function (el, spec) {
        var st = sharpEls.get(el);
        if (st && (st.bold || st.edge)) return undefined; // 외곽선 자리는 하나뿐이에요
        if (!st || !spec || typeof spec !== "object") return style.apply(this, arguments);
        var next = {};
        for (var k in spec) if (hasOwn(spec, k)) next[k] = spec[k];
        if (typeof spec.offsetX === "number") next.offsetX = spec.offsetX * st.r;
        if (typeof spec.offsetY === "number") next.offsetY = spec.offsetY * st.r;
        return style.call(this, el, next);
      };
    }
    var setFont = root.SAL_setTextFont;
    if (typeof setFont === "function") {
      root.SAL_setTextFont = function (el) {
        var st = sharpEls.get(el);
        return st && st.dots ? undefined : setFont.apply(this, arguments); // 메운 글자의 도트 글꼴을 지우지 않게 해요
      };
    }
    // 커지거나 줄어드는 움직임은 끝 배율을 그대로 받아요. 그런 글자는 원래 크기로 돌려놓아요
    var run = root.SAL_runAction;
    if (typeof run === "function" && denseSpecs) {
      var zooms = function (act) {
        var spec = denseSpecs.get(act);
        return Boolean(spec) && (/^(?:zoom|scale)/i.test(String(spec.type)) || (Array.isArray(spec.actions) && spec.actions.some(zooms)));
      };
      root.SAL_runAction = function (el, act) {
        var st = sharpEls.get(el);
        if (st && !st.dots && zooms(act)) {
          st.sharp = false;
          st.wide = 1;
          if (st.size) fit(el, st, st.size, st.line);
          sharpEls.drop(el);
        }
        return run.apply(this, arguments);
      };
    }
    // 전체 화면을 켜고 끄면 그다음에 만드는 글자부터 맞춰요
    var full = root.SAL_exitOrFullScreen;
    if (typeof full === "function") {
      root.SAL_exitOrFullScreen = function (on) {
        if (sharpWindow) {
          sharpWindow.full = Boolean(on);
          sharpK = sharpScale(sharpWindow, MOD_INDEX.screen);
        }
        return full.apply(this, arguments);
      };
    }

    // 대화방 말풍선. 효과판의 함수(effectFadeIn 등)를 쓰니 물건은 그대로 두고 속 판만 바꿔요
    if (typeof root.CChatItem === "function" && typeof root.SALShowContainer === "function" && typeof root.SALContainer === "function") {
      var Bubble = root.CChatItem;
      root.CChatItem = function () {
        var self = this;
        var args = arguments;
        var face = cfg.paused ? null : fileFaceOf(cfg); // 말풍선 하나는 끝까지 같은 글꼴이에요
        if (!face || !face.slots) face = null;
        withFileFace(face, function () { Bubble.apply(self, args); });
        if (face) Object.keys(self).forEach(function (key) { // 말풍선의 크기 · 이름 · 글을 모두 그 글꼴로 재고 만들어요
          var fn = self[key];
          if (typeof fn !== "function" || key === "update" || key === "dispose") return;
          self[key] = function () {
            var me = this;
            var a = arguments;
            return withFileFace(face, function () { return fn.apply(me, a); });
          };
        });
        var make = this.createElements;
        if (typeof make !== "function") return;
        this.createElements = function () {
          if (cfg.paused || !cfg.sharpText && !face) return make.apply(this, arguments);
          var effect = root.SALShowContainer;
          root.SALShowContainer = root.SALContainer;
          try {
            return make.apply(this, arguments);
          } finally {
            root.SALShowContainer = effect;
          }
        };
      };
      root.CChatItem.prototype = Bubble.prototype;
    }
  })();

  // ---- 글꼴 파일로 그리는 여러 글자(대화방 · 안내 글)의 자간과 줄바꿈 ----
  // 자간. 26칸 글자를 1 로 본 값이라 글자 크기가 달라도 비율이 같아요
  function flowGap(c, size) {
    var own = !fileFace && faceIdOf(c) === "engine" ? textLookOf(c).spacing : 0;
    var gap = (c.letterSpacing < 0 ? c.letterSpacing / 2 : c.letterSpacing) + own;
    return (gap < 0 ? gap * Math.min(1, dotWideOf(c)) : gap) * size / 26; // 폭을 줄인 글자는 그만큼 덜 좁혀요
  }

  // 좁힐 때 빈칸은 그대로 두고, 폭이 좁은 숫자 · 영문 · 문장부호는 덜 좁혀요. 안 그러면 서로 겹쳐요
  function gapAfter(ch, gap) {
    if (gap >= 0) return gap;
    return ch === " " ? 0 : ch.charCodeAt(0) < 0x2000 ? gap * 0.4 : gap;
  }

  // 엔진이 한 글자씩 놓은 것을 다시 놓아요. 엔진은 낱말 가운데에서도 줄을 넘겨서, 띄어쓰기에서 나눠요
  function respaceFlow(node) {
    var kids = node.childList || [];
    if (!kids.length || node.isVertical || node.useBitmapFont) return;
    var gap = flowGap(textCfg(), node.size);
    var room = Number(node.maxWidth) || 2000;
    if (!gap && room >= 2000) return;
    var high = node.lineHeight || node.size;
    var rows = [[]];
    var last = null;
    kids.forEach(function (kid) {
      if (last && kid.y > last.y) {
        // 엔진은 넓은 칸에 놓아 뒀어요(아래 setText). 줄이 바뀐 곳은 모두 글에 적힌 줄바꿈이에요
        for (var n = Math.max(1, Math.round((kid.y - last.y) / high)); n > 0; n--) rows.push([]);
      }
      rows[rows.length - 1].push(kid);
      last = kid;
    });
    function widthOf(list) {
      var end = list.length;
      while (end && list[end - 1].text === " ") end--;
      return list.slice(0, end).reduce(function (sum, k) { return sum + k.textWidth + gapAfter(k.text, gap); }, end ? -Math.min(0, gapAfter(list[end - 1].text, gap)) : 0);
    }
    var lines = [];
    rows.forEach(function (row) {
      var now = [];
      row.forEach(function (kid) {
        now.push(kid);
        if (now.length < 2 || kid.text === " " || widthOf(now) <= room) return;
        var cut = now.length - 1;
        while (cut > 0 && now[cut].text !== " ") cut--;
        lines.push(cut ? now.slice(0, cut + 1) : now.slice(0, -1));
        now = cut ? now.slice(cut + 1) : now.slice(-1);
      });
      lines.push(now);
    });
    var wide = 0;
    lines.forEach(function (line, n) {
      var x = 0;
      line.forEach(function (kid) {
        kid.setPosition(x, n * high);
        x += kid.textWidth + gapAfter(kid.text, gap);
      });
      wide = Math.max(wide, widthOf(line));
    });
    node.textWidth = Math.ceil(wide);
    node.textHeight = Math.round(lines.length * high);
  }

  if (sharpLive && typeof root.OFlowText === "function") {
    var Flow = root.OFlowText;
    root.OFlowText = function () {
      Flow.apply(this, arguments);
      var node = this;
      var face = fileFace;
      var setText = node.setText;
      if (typeof setText !== "function") return;
      node.setText = function () {
        var args = arguments;
        return withFileFace(face || fileFace, function () {
          if (cfg.paused || node.isVertical || node.useBitmapFont) return setText.apply(node, args);
          // 엔진이 칸에 맞춰 줄을 넘기면 글에 적힌 줄바꿈과 구별할 수 없어요. 넓은 칸에 놓게 하고 줄은 여기서 나눠요
          var room = node.maxWidth;
          node.maxWidth = 1e9;
          try {
            setText.apply(node, args);
          } finally {
            node.maxWidth = room;
          }
          try {
            respaceFlow(node);
          } catch (err) {
            hookErrors.push("flow: " + err.message);
            return setText.apply(node, args);
          }
          return undefined;
        });
      };
      if (node.childList && node.childList.length && !cfg.paused) try { respaceFlow(node); } catch (_e) {}
    };
    root.OFlowText.prototype = Flow.prototype;
  }
