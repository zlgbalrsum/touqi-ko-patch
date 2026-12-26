  // =========================================================================
  // 44. 또렷한 글자 — 꼴 스킨이 고른 글꼴을 52칸으로 구워 두고 절반으로 놓아요. 글자마다 제 폭이에요
  //   게임 글꼴(26칸)은 모든 한글이 26칸을 차지해서 자간이 넓어 보여요. 여기 글꼴은 글자마다 폭이 달라요.
  //   대사 · 이름 · 선택지 · 대사 기록만 바꿔요(withInk 로 감싼 동안 만드는 글자만). 그 밖의 화면은 원래 글꼴이에요.
  //   사용자가 다른 글꼴을 골랐으면 그 글꼴이 먼저예요. 글꼴을 못 읽으면 원래 글자로 나와요
  // =========================================================================
  var FACE_CELL = 52;
  var GAME_CELL = 26;
  var faces = {}; // 이름표 → { state: "loading" | "ready" | "bad", font, adv: { 글자: 폭 } }
  var faceEls = makeElementStore();
  var ink = null; // 지금 만드는 글의 모습 { face, size, spacing, line }. 없으면 원래대로

  function withInk(next, fn) {
    var before = ink;
    ink = next;
    try {
      return fn();
    } finally {
      ink = before;
    }
  }

  function faceIdOf(c) {
    var s = shapeOf(c);
    if (!s || !s.text.face || c.font !== "pixel") return "";
    return hasAsset("fonts/" + s.text.face + "hd") ? s.text.face + "hd" : "";
  }

  function readyFace(c) {
    var id = faceIdOf(c);
    return id && faces[id] && faces[id].state === "ready" ? faces[id] : null;
  }

  function readFaceFile(buf) {
    if (!buf || buf.byteLength < 20) return null;
    var v = new DataView(buf);
    var cols = v.getInt32(0, true);
    var rows = v.getInt32(4, true);
    var count = v.getInt32(16, true);
    if (cols <= 0 || rows <= 0 || v.getInt32(8, true) !== FACE_CELL || v.getInt32(12, true) !== FACE_CELL ||
        count <= 0 || buf.byteLength !== 20 + 14 * count) return null;
    var out = { glyphs: [], adv: {}, pages: Math.ceil(count / (cols * rows)) };
    for (var i = 0; i < count; i++) {
      var p = 20 + 14 * i;
      var idx = v.getInt32(p, true);
      var w = v.getInt32(p + 4, true);
      if (idx < 0 || idx >= count || w <= 0 || w > FACE_CELL) return null;
      var ch = String.fromCharCode(v.getUint16(p + 12, true));
      var cell = idx % (cols * rows);
      out.adv[ch] = w;
      out.glyphs.push({ key: ch, page: Math.floor(idx / (cols * rows)), x: (cell % cols) * FACE_CELL, y: Math.floor(cell / cols) * FACE_CELL, width: w, height: FACE_CELL });
    }
    return out;
  }

  function loadFace(id, done) {
    if (faces[id]) return;
    var f = faces[id] = { state: "loading", font: null, adv: {} };
    function fail(why) {
      f.state = "bad";
      hookErrors.push("face: " + id + " " + why);
    }
    var base = "fonts/" + id + "/" + FACE_CELL;
    var list = probeModFile(base + ".xfi");
    if (!list) return fail("이 없어요");
    root.SAL_request(list, "get", "arraybuffer", function (status, buf) {
      try {
        var got = status === 200 && buf ? readFaceFile(buf) : null;
        var pages = [];
        for (var i = 1; got && i <= got.pages; i++) pages.push(probeModFile(base + "-" + i + ".png"));
        if (!got || pages.indexOf("") !== -1) return fail("이 깨졌어요");
        f.font = root.SAL_setBitmapFont(root.g, got.glyphs, pages, function () {}, false);
        if (!f.font) return fail("을 엔진이 안 받았어요");
        f.adv = got.adv;
        f.state = "ready";
        done();
      } catch (err) {
        fail(String((err && err.message) || err));
      }
      return undefined;
    });
    return undefined;
  }

  // 고른 꼴에 글꼴이 있으면 게임이 다 켜진 뒤에 읽어요. 읽히면 떠 있는 대사도 새 글자로 다시 놓아요
  onTick(function (c) {
    var id = faceIdOf(c);
    if (!id || faces[id] || !root.g || !root.tv || typeof root.SAL_setBitmapFont !== "function" || typeof root.SAL_request !== "function") return;
    loadFace(id, function () {
      if (faceIdOf(cfg) !== id) return; // 기다리던 사이에 고른 꼴을 바꿨으면 지금 화면을 그대로 둬요.
      try { rebuildMessages(); } catch (err) { hookErrors.push("dialog: " + err.message); }
      try { rebuildChoice(true); } catch (err) { hookErrors.push("choice: " + err.message); }
    });
  });

  function faceCovers(face, text) {
    for (var i = 0; i < text.length; i++) if (!hasOwn(face.adv, text.charAt(i))) return false;
    return text.length > 0;
  }

  // 글자 하나가 차지하는 폭(960×540 자리). 자간까지 넣은 값이에요
  function glyphAdvance(ch, look) {
    if (look.face && hasOwn(look.face.adv, ch)) {
      // 제 폭 글꼴의 빈칸은 원래 좁아요. 자간을 좁혀도 빈칸은 그대로 둬야 띄어쓰기가 보여요
      var gap = ch === " " ? Math.max(0, look.spacing) : look.spacing;
      return Math.max(1, (look.face.adv[ch] / FACE_CELL + gap / GAME_CELL) * look.size);
    }
    var font = root.BitmapFont && root.BitmapFont.getInstance();
    var data = font && font.bitMapDataArr && font.bitMapDataArr[encodeURIComponent(ch)];
    var w = ch === " " ? (font && font.blankSpaceW) || 6 : data ? data[3] : ch.charCodeAt(0) < 128 ? 13 : GAME_CELL;
    return (look.spacing ? shrinkWidth(w, look.spacing) : w) * look.size / GAME_CELL;
  }

  function textAdvance(text, look) {
    var sum = 0;
    for (var i = 0; i < text.length; i++) sum += glyphAdvance(text.charAt(i), look);
    return sum;
  }

  (function () {
    if (typeof root.SALText !== "function" || typeof root.SAL_getTextSize !== "function") return;
    var salText = root.SALText;
    var setFont = root.SAL_setTextFont;
    var setSize = root.SAL_setTextFontSize;
    var getSize = root.SAL_getTextSize;
    var getWidth = root.SAL_getElementWidth;

    if (HAS_SHAPES && typeof setFont === "function" && typeof root.SAL_setElementScale === "function") {
      root.SALText = function (text, _font, useBitmap) {
        var el = salText.apply(this, arguments);
        var str = String(text);
        if (ink && ink.face && useBitmap && faceCovers(ink.face, str)) {
          setFont(el, ink.face.font);
          setSize(el, FACE_CELL);
          root.SAL_setElementScale(el, ink.size / FACE_CELL, ink.size / FACE_CELL);
          faceEls.set(el, { text: str, look: ink });
        }
        return el;
      };
      root.SAL_setTextFont = function (el, font) {
        var st = faceEls.get(el);
        if (!st) return setFont.apply(this, arguments);
        if (!font) return undefined; // 엔진은 글꼴 이름이 비어도 불러요. 우리 글꼴을 지우지 않게 해요
        faceEls.drop(el);
        root.SAL_setElementScale(el, 1, 1);
        return setFont.apply(this, arguments);
      };
      root.SAL_setTextFontSize = function (el) {
        return faceEls.get(el) ? undefined : setSize.apply(this, arguments);
      };
      if (typeof getWidth === "function") {
        root.SAL_getElementWidth = function (el) {
          var st = faceEls.get(el);
          return st ? textAdvance(st.text, st.look) : getWidth.apply(this, arguments);
        };
      }
    }
    root.SAL_getTextSize = function (el) {
      var st = faceEls.get(el);
      return st ? [textAdvance(st.text, st.look), st.look.size] : getSize.apply(this, arguments);
    };

    // 엔진은 글 한 줄의 너비를 여기로 물어요(OText). 이름 · 선택지 · 대사 기록은 글자마다 물어서 자간도 여기서 먹어요
    if (typeof root.measureText === "function") {
      var origMeasure = root.measureText;
      root.measureText = function (text) {
        var str = String(text);
        if (!ink) return origMeasure.apply(this, arguments);
        if (ink.face && faceCovers(ink.face, str)) return [textAdvance(str, ink), ink.line || ink.size];
        var size = origMeasure.apply(this, arguments);
        var add = ink.spacing ? textAdvance(str, ink) - textAdvance(str, { face: null, size: GAME_CELL, spacing: 0 }) : 0;
        return [size[0] + add, ink.line || size[1]];
      };
    }
  })();

  // 엔진이 「이 글을 게임 글꼴로 다 그릴 수 있나」 · 「이 글이 몇 칸인가」 를 물을 때도 같은 폭으로 답해요
  function patchFontMeasure() {
    var font = root.BitmapFont && root.BitmapFont.getInstance();
    if (!font || font._touqiMeasured) return;
    font._touqiMeasured = true;
    var width = font.getTextWidth;
    if (typeof width === "function") {
      font.getTextWidth = function (text) { return ink ? textAdvance(String(text), ink) : width.apply(this, arguments); };
    }
    var has = font.getHasBitmapFont;
    if (typeof has === "function") {
      // 선택지는 글자를 단추에 통째로 넣으면 자간을 못 줘요. 한 글자씩 놓는 길로 보내요
      font.getHasBitmapFont = function () { return ink && ink.apart ? false : has.apply(this, arguments); };
    }
  }
