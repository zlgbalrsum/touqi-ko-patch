  // =========================================================================
  // 44. 또렷한 글자 — 고른 글꼴로 창 화소 크기에 맞춰 바로 그려요. 글자마다 제 폭이에요
  //   게임 글꼴(26칸)은 모든 한글이 26칸을 차지해서 자간이 넓어 보여요. 여기 글꼴은 글자마다 폭이 달라요.
  //   글꼴은 셋이에요: 화면 글꼴(engine · msyh.ttc 자리의 조선굴림이나 내 글꼴), 글꼴 모음(notosans 등 아홉 · msyi.ttf 자리),
  //   그리고 화면 글꼴을 안 넣은 꼴 스킨이 쓰는 52칸 그림(notoserifhd).
  //   대사 · 이름 · 선택지 · 대사 기록은 withInk 로 감싼 동안 만들고, 모음 글꼴을 골랐으면 게임이 도트로 적는 나머지 글도 그 글꼴이에요.
  //   사용자가 다른 글꼴을 골랐으면 그 글꼴이 먼저예요. 글꼴을 못 읽으면 원래 글자로 나와요
  // =========================================================================
  var FONT_LINE_STEP = 39; // 엔진이 정한 줄 간격(26 의 1.5배)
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

  // 게임에 넣은 글꼴 파일(Asset/font). 창 화소 크기로 바로 그려서 따로 구운 그림이 없어요. 넣은 것이 없으면 null
  var ENGINE_FONT = MOD_INDEX.engineFont && sharpLive ? MOD_INDEX.engineFont : null;
  var ENGINE_PROBE = 40; // 창이 크면 몇 배로 만들어 재요. 엔진은 한 글자가 256점을 넘으면 폭을 틀리게 답해요

  function engineFace() {
    var f = faces.engine;
    if (!f) f = faces.engine = { state: "ready", engine: true, font: null, adv: { " ": (ENGINE_FONT.space || 0.3) * FACE_CELL }, lacks: String(ENGINE_FONT.lacks || "") };
    return f;
  }

  function measureWide(text) {
    var el = root.SALText(text, null, false);
    root.SAL_setTextFontSize(el, ENGINE_PROBE);
    var size = root.SAL_getTextSize(el);
    var st = sharpEls.get(el);
    if (typeof root.SAL_destroyElement === "function") root.SAL_destroyElement(el);
    return size ? size[0] / (st ? st.wide : 1) / ENGINE_PROBE : 0;
  }

  // ---- 글꼴 모음 ----
  var FACE_SRC = MOD_INDEX.faces && MOD_INDEX.faces.map ? MOD_INDEX.faces : null; // tools/build_faces.py 가 만든 표
  var facesFound = null;

  // 모음 파일이 정말 읽혔는지. Steam 이 게임 파일을 되돌려 놓으면 옮겨 담은 자리가 빈칸이 돼서, 폭을 아는 견본 글자로 재 봐요
  function facesAlive() {
    if (!FACE_SRC || !sharpLive) return false;
    if (facesFound === null) {
      var there = withFileFace(null, function () { return measureWide(FACE_SRC.probe[0]); });
      if (!(there > 0) && !(measureWide("가") > 0)) return false; // 글꼴이 아직 안 읽혔어요. 다음에 다시 재요
      facesFound = Math.abs(there - FACE_SRC.probe[1]) < 0.06;
      if (!facesFound) hookErrors.push("font: 글꼴 파일이 원래대로 돌아가 있어요. 모드 설정 창에서 [적용]을 눌러 주세요");
    }
    return facesFound;
  }

  function mappedFace(id) {
    var key = "file:" + id;
    if (faces[key]) return faces[key];
    var slots = {};
    var row = FACE_SRC.map[id];
    for (var i = 0; i < row.length; i++) if (row.charAt(i) !== FACE_SRC.chars.charAt(i)) slots[FACE_SRC.chars.charAt(i)] = row.charAt(i);
    // 조선굴림이나 내 글꼴에 없는 글자라도 고른 글꼴이 갖고 있으면 그대로 그려요.
    var lacks = String((ENGINE_FONT ? ENGINE_FONT.lacks : FACE_SRC.lacks) || "");
    return faces[key] = { id: id, state: "ready", engine: true, slots: slots, font: null, adv: { " ": FACE_SRC.space[id] * FACE_CELL },
      lacks: lacks.split("").filter(function (ch) { return !hasOwn(slots, ch); }).join("") };
  }

  // 글꼴 파일로 그리는 글꼴. 도트거나 구운 그림이면 null
  function fileFaceOf(c) {
    var id = faceIdOf(c);
    return id === "engine" ? engineFace() : id && FACE_SRC && hasOwn(FACE_SRC.map, id) ? mappedFace(id) : null;
  }

  // 이 글꼴에 있는 글자인지. 폭은 처음 물을 때 한 번 재서 적어 둬요
  function faceHas(face, ch) {
    if (hasOwn(face.adv, ch)) return true;
    if (!face.engine || ch.charCodeAt(0) < 32 || face.lacks.indexOf(ch) !== -1) return false;
    var w = withFileFace(face, function () { return measureWide(ch); }) * FACE_CELL;
    if (!(w > 0)) {
      face.lacks += ch;
      return false;
    }
    face.adv[ch] = w;
    return true;
  }

  // 「스킨 따라」(auto): 원작이면 도트, 스킨을 켜면 스킨이 정한 글꼴. 「도트」 를 고르면 스킨에서도 도트예요
  // 모음 글꼴을 골랐는데 파일이 없으면 「스킨 따라」 로 봐요
  function faceIdOf(c) {
    var s = shapeOf(c);
    var auto = c.font === "auto";
    if (!auto && c.font !== "pixel" && c.font !== "engine") {
      if (FACE_SRC && hasOwn(FACE_SRC.map, c.font) && facesAlive()) return c.font;
      auto = true;
    }
    if (ENGINE_FONT && (c.font === "engine" || (s && s.text.engine && auto))) return "engine";
    if (!s || !s.text.face || !auto) return "";
    return hasAsset("fonts/" + s.text.face + "hd") ? s.text.face + "hd" : "";
  }

  // 꼴이 정한 글자 모습. 원작 꼴에 게임에 넣은 글꼴만 고른 때는 여기 값이에요
  // 꼴의 자간은 조선굴림에 맞춘 값이라 모음 글꼴은 0(그 글꼴의 본래 간격)에서 시작해요
  var PLAIN_TEXT = { size: 24, spacing: 0, line: FONT_LINE_STEP, reflow: true };
  function textLookOf(c) {
    var s = shapeOf(c);
    if (!s) return PLAIN_TEXT;
    var face = fileFaceOf(c);
    return face && face.slots ? { size: s.text.size, spacing: 0, line: s.text.line, reflow: true } : s.text;
  }

  // 「글자 크기: 크게」. 창을 넘으면 저절로 줄여요
  function faceSize(c, size) {
    return c.fontSize === "large" && fileFaceOf(c) ? Math.round(size * 1.15) : size;
  }

  // 모습을 따로 안 정해 준 도트 글(소지품 · 굴러가는 글 등)도 고른 모음 글꼴로 적어요
  function inkNow() {
    if (ink || cfg.paused) return ink;
    var face = fileFaceOf(textCfg());
    return face && face.slots ? { face: face, size: faceSize(textCfg(), PLAIN_TEXT.size), spacing: 0, keep: true } : null;
  }

  function readyFace(c) {
    var id = faceIdOf(c);
    var file = fileFaceOf(c);
    if (file) return file;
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
    if (!id || fileFaceOf(c) || faces[id] || !root.g || !root.tv || typeof root.SAL_setBitmapFont !== "function" || typeof root.SAL_request !== "function") return;
    loadFace(id, function () {
      if (faceIdOf(cfg) !== id) return; // 기다리던 사이에 고른 꼴을 바꿨으면 지금 화면을 그대로 둬요.
      // 보기만 연 때는 미리보기 주인이 없어서 취소 알림도 오지 않아요.
      if (liveOwner || activeModModal) return refreshOpenText(cfg, cfg, liveOwner ? "preview" : "commit", true);
      try { rebuildMessages(); } catch (err) { hookErrors.push("dialog: " + err.message); }
      try { rebuildChoice(true); } catch (err) { hookErrors.push("choice: " + err.message); }
    });
  });

  function faceCovers(face, text) {
    for (var i = 0; i < text.length; i++) if (!faceHas(face, text.charAt(i))) return false;
    return text.length > 0;
  }

  // 글자 하나가 차지하는 폭(960×540 자리). 자간까지 넣은 값이에요
  function glyphAdvance(ch, look) {
    // 낱말 사이는 대사 배치표에만 실어요. 이름과 메뉴의 고정 폭에는 더하지 않아요.
    var word = ch === " " ? look.wordGap || 0 : 0;
    if (look.face && faceHas(look.face, ch)) {
      // 제 폭 글꼴의 빈칸은 원래 좁아요. 자간을 좁혀도 빈칸은 그대로 둬야 띄어쓰기가 보여요
      var gap = look.face.engine ? gapAfter(ch, look.spacing) : ch === " " ? Math.max(0, look.spacing) : look.spacing;
      return Math.max(1, (look.face.adv[ch] / FACE_CELL * wideOf(textCfg(), look.face) + (gap + word) / GAME_CELL) * look.size);
    }
    var font = root.BitmapFont && root.BitmapFont.getInstance();
    var data = font && font.bitMapDataArr && font.bitMapDataArr[encodeURIComponent(ch)];
    var w = ch === " " ? (font && font.blankSpaceW) || 6 : data ? data[3] : ch.charCodeAt(0) < 128 ? 13 : GAME_CELL;
    var advance = (look.spacing ? shrinkWidth(w, look.spacing) : w) * (look.wide || 1);
    return (word ? Math.max(1, advance + word) : advance) * look.size / GAME_CELL;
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
        var str = String(text);
        var look = useBitmap ? inkNow() : ink;
        if (look && look.face && look.face.engine && useBitmap && (faceCovers(look.face, str) || (look.keep && !str))) {
          pickedInk = true;
          var drawn;
          try {
            drawn = withFileFace(look.face, function () { return salText(text, _font, false); });
          } finally {
            pickedInk = false;
          }
          faceEls.set(drawn, { text: str, look: look });
          setSize(drawn, look.size);
          return drawn;
        }
        var el = salText.apply(this, arguments);
        if (ink && ink.face && useBitmap && faceCovers(ink.face, str)) {
          setFont(el, ink.face.font);
          setSize(el, FACE_CELL);
          root.SAL_setElementScale(el, ink.size / FACE_CELL * wideOf(textCfg()), ink.size / FACE_CELL);
          faceEls.set(el, { text: str, look: ink });
        } else if (ink && !ink.face && useBitmap && (ink.wide || 1) !== 1) {
          root.SAL_setElementScale(el, ink.wide, 1);
        }
        return el;
      };
      root.SAL_setTextFont = function (el, font) {
        var st = faceEls.get(el);
        if (!st) return setFont.apply(this, arguments);
        if (!font || st.look.keep) return undefined; // 엔진은 글꼴 이름이 비어도 불러요. 우리 글꼴을 지우지 않게 해요
        faceEls.drop(el);
        root.SAL_setElementScale(el, 1, 1);
        return setFont.apply(this, arguments);
      };
      root.SAL_setTextFontSize = function (el) {
        return faceEls.get(el) ? undefined : setSize.apply(this, arguments);
      };
      var reset = root.SAL_resetElement;
      if (typeof reset === "function") {
        root.SAL_resetElement = function (el, next) { // 글만 바뀌는 것(떠 있는 숫자 등)은 폭도 새 글로 답해요
          var st = typeof next === "string" ? faceEls.get(el) : null;
          if (st) faceEls.set(el, { text: next, look: st.look });
          return reset.apply(this, arguments);
        };
      }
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
        var look = inkNow();
        if (!look) return origMeasure.apply(this, arguments);
        if (look.face && faceCovers(look.face, str)) return [textAdvance(str, look), look.line || look.size];
        var size = origMeasure.apply(this, arguments);
        var add = look.spacing || (look.wide || 1) !== 1 ? textAdvance(str, look) - textAdvance(str, { face: null, size: GAME_CELL, spacing: 0 }) : 0;
        return [size[0] + add, look.line || size[1]];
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
      font.getTextWidth = function (text) { var look = inkNow(); return look ? textAdvance(String(text), look) : width.apply(this, arguments); };
    }
    var has = font.getHasBitmapFont;
    if (typeof has === "function") {
      // 선택지는 글자를 단추에 통째로 넣으면 자간을 못 줘요. 한 글자씩 놓는 길로 보내요
      font.getHasBitmapFont = function () { return ink && ink.apart ? false : has.apply(this, arguments); };
    }
  }
