  // =========================================================================
  // 48. 꼴의 배치 — 대사 판 · 이름 · 선택지 · 대사 기록 · 저장 화면의 자리와 글자 모습
  //   자리 값은 모두 skin.json 에서 와요. 자간과 줄 간격(「글자」 탭)은 꼴을 안 골라도 이름 · 선택지 · 대사 기록에 먹어요.
  //   처음 값이면 엔진 함수를 그대로 불러요. 엔진의 자료(tv.data)와 세이브는 고치지 않아요
  // =========================================================================
  var framedInk = false; // 꼴 스킨 창 위의 글자를 칠하는 중인지. 색 스킨의 글자색 바꾸기(56)가 건드리지 않게요

  function paintingFramed(fn) {
    var before = framedInk;
    framedInk = true;
    try {
      return fn();
    } finally {
      framedInk = before;
    }
  }

  // 지금 이 꼴의 대화 창 그림이 떠 있는지. 창 없이 나오는 해설은 원래 자리와 색으로 둬요
  function shapeWindowShown(shape, msg) {
    var own = shape.files["graphics/ui/对话框.png"];
    if (own && own.window && msg && msg._touqiOwnWindow) return true;
    return shownPictures().some(function (p) { return hasOwn(shape.files, p.path) && shape.files[p.path].window; });
  }

  function engineColor(rgb) {
    return new root.OColorVal(rgb[0], rgb[1], rgb[2]);
  }

  // 엔진은 색이나 크기를 바꿀 때마다 한 줄 글(OFlowText)을 새로 만들어요. 그때도 같은 모습이 되게 글에 모습을 붙여 둬요
  function keepInk(node, look) {
    node._touqiInk = look;
    if (node._touqiInkKept) return;
    node._touqiInkKept = true;
    var setText = node.setText;
    node.setText = function () {
      var args = arguments;
      return withInk(node._touqiInk || ink, function () { return setText.apply(node, args); });
    };
  }

  // 글이 room 에 들어갈 때까지 줄여 가며 다시 만들어요. 벌린 자간 → 크기(least 까지) → 자간 → 크기(14 까지) 차례예요. 빈칸은 좁히지 않아요
  function fitFlowText(node, text, look, room, tall, least) {
    var now = look;
    for (;;) {
      if (look.apart) now.apart = true; // 폭을 다시 맞춰도 단추의 글자를 한 글자씩 놓아요
      keepInk(node, now);
      if (tall) node.lineHeight = now.size + Math.round(now.spacing);
      node.setText(text);
      // 세로로 쓴 글의 높이는 엔진이 한 줄 더 세요
      var length = tall ? node.textHeight - node.lineHeight : node.textWidth - Math.max(0, now.spacing);
      var small = !now.face || now.size <= (least || 14);
      if (length <= room) return { look: now, length: length };
      if (now.spacing > 0) now = { face: now.face, size: now.size, spacing: Math.max(0, now.spacing - 1), line: now.line };
      else if (!small) now = { face: now.face, size: now.size - 1, spacing: now.spacing, line: now.line };
      else if (now.spacing > (now.face ? FACE_TIGHTEST : -2)) now = { face: now.face, size: now.size, spacing: now.spacing - 0.5, line: now.line };
      else if (now.face && now.size > 14) now = { face: now.face, size: now.size - 1, spacing: now.spacing, line: now.line };
      else return { look: now, length: length };
    }
  }

  // 세로 이름패에 한 줄로 안 들어가는 이름을 두 줄로 나눠요. 띄어쓰기나 괄호 앞에서, 없으면 절반에서요
  function twoColumns(text) {
    var half = Math.ceil(text.length / 2);
    var cut = -1;
    for (var i = 1; i < text.length - 1; i++) {
      if (/[ (]/.test(text.charAt(i)) && (cut < 0 || Math.abs(i - half) <= Math.abs(cut - half))) cut = i;
    }
    return cut > 0 ? text.slice(0, cut) + "\\n" + text.slice(cut).trim() : text.slice(0, half) + "\\n" + text.slice(half);
  }

  // ---- 이름 ----
  function placeName(msg, talk, look) {
    var node = msg.nameText;
    if (!node || !node.text || !talk || !talk[0]) return;
    var shape = shapeOf(cfg);
    var tag = shape && shapeWindowShown(shape, msg) ? shape.name_tag : null;
    var rect = tag && tag[node.x + node.textWidth / 2 >= 480 ? "right" : "left"];
    if (!rect) {
      if (!look) return;
      keepInk(node, look);
      // 자리는 원래 이름표예요. 넓어지거나 좁아진 만큼 양쪽으로 나눠 가운데를 지켜요
      var was = textAdvance(node.text, { face: null, size: GAME_CELL, spacing: 0 });
      node.setPosition(node.x - Math.round((node.textWidth - Math.max(0, look.spacing) - was) / 2), node.y);
      return;
    }
    var text = node.text;
    var use = look || { face: null, size: GAME_CELL, spacing: 0 };
    node.isVertical = Boolean(tag.vertical);
    var room = (tag.vertical ? rect[3] : rect[2]) - 8;
    var fit = fitFlowText(node, text, use, room, tag.vertical, tag.least);
    var columns = 1;
    if (tag.vertical && text.length > 3 && (fit.look.size < tag.least || fit.length > room)) {
      columns = 2;
      fit = fitFlowText(node, twoColumns(text), { face: use.face, size: Math.min(use.size, Math.floor((rect[2] - 6) / 2)), spacing: 0 }, room, true, 14);
    }
    var wide = tag.vertical ? fit.look.size + (columns - 1) * node.lineHeight : fit.length;
    var high = tag.vertical ? fit.length : fit.look.size;
    node.setPosition(Math.round(rect[0] + (tag.align === "left" ? 0 : (rect[2] - wide) / 2)), Math.round(rect[1] + (rect[3] - high) / 2));
    var ground = shapeColor(cfg, "name", "soft");
    var told = talk[1] ? String(talk[1]).split(",").map(Number) : null;
    var rgb = told && told.length === 3 && told.every(isFinite) ? readableOn(told, ground, 4.5) : shapeColor(cfg, "name", tag.color);
    paintingFramed(function () { node.setColor(engineColor(rgb)); });
  }

  function patchMessageLayout(msg) {
    var talk = msg.Talk;
    if (typeof talk !== "function") return;
    msg.Talk = function (t) {
      var args = arguments;
      msg._touqiTalk = Array.prototype.slice.call(args);
      var look = inkFor(cfg, "name_tag");
      if (msg.nameText) {
        msg.nameText.isVertical = false;
        msg.nameText._touqiInk = look;
      }
      if (look) patchFontMeasure();
      var res = withInk(look, function () { return talk.apply(msg, args); });
      try { placeName(msg, t, look); } catch (_e) {}
      return res;
    };
  }

  if (typeof root.CMessage === "function") {
    var LayoutOrigCMessage = root.CMessage;
    root.CMessage = function () {
      // 엔진은 대사 판을 효과판(960×540 으로 먼저 그리는 판)으로 만들어요. 꼴 스킨일 때만 보통 판으로 바꿔야 2배 글자가 또렷해요
      var effectView = root.OShowContainer;
      var swap = Boolean(shapeOf(cfg)) && typeof effectView === "function" && typeof root.OContainer === "function";
      if (swap) root.OShowContainer = root.OContainer;
      try {
        LayoutOrigCMessage.apply(this, arguments);
      } finally {
        if (swap) root.OShowContainer = effectView;
      }
      try { patchMessageLayout(this); } catch (_e) {}
    };
    root.CMessage.prototype = LayoutOrigCMessage.prototype;
  }

  // 대사 판을 새로 만들어요. 판의 종류와 글자 모습은 만들 때 정해지기 때문이에요. 떠 있던 대사는 처음부터 다시 찍혀요
  function rebuildMessages() {
    var canvas = root.tv && root.tv.canvas;
    if (!canvas || !Array.isArray(canvas.message)) return;
    var index = canvas.msgIndex;
    canvas.message.forEach(function (old, n) {
      if (!old || !old.view || typeof old.setLevel !== "function" || typeof old.dispose !== "function") return;
      var talk = old._touqiTalk;
      var shown = Boolean(talk && old.view.visible !== false && old.isShowing());
      if (shown && old.isRoll) return; // 굴러가는 글은 끝까지 굴러가게 둬요
      // 줄 간격은 판을 만드는 순간의 공용 글꼴 높이로 정해져요. 메뉴나 설정을 열면 그 값이 화면 글자 크기로 바뀌어 있어서, 처음 만들 때의 높이로 맞춰 놓고 만들어요
      var font = root.BitmapFont && root.BitmapFont.getInstance();
      var height = font && font.fontHeight;
      if (font && old.lineHeight) font.fontHeight = old.lineHeight;
      var fresh;
      try {
        fresh = new root.CMessage();
      } finally {
        if (font) font.fontHeight = height;
      }
      fresh.setLevel(3200 + n);
      ["isDubbing", "voiceFinish", "isCMClose", "isEnd"].forEach(function (k) { if (old[k] !== undefined) fresh[k] = old[k]; });
      canvas.message[n] = fresh;
      activeMessages = activeMessages.filter(function (m) { return m !== old; });
      old.dispose();
      if (!shown) {
        fresh.msgBoxFadeOut();
        return;
      }
      var again = talk.slice();
      if (again[0] && again[0][16]) { // 말하는 인물을 키우는 효과는 이미 끝났어요. 두 번 먹으면 안 돼요
        var part = String(again[0][16]).split("|");
        if (part.length > 2) part[2] = "0,0,0";
        again[0] = again[0].slice();
        again[0][16] = part.join("|");
      }
      fresh.Talk.apply(fresh, again);
    });
    canvas.msgIndex = index;
  }

  // ---- 선택지 ----
  // 번호는 글과 따로 놓아요. 그래서 자간을 바꿔도 번호 칸과 글 시작 자리가 안 움직여요
  function numberChoice(box, plate, number, k, look) {
    var own = { face: look.face, size: look.face ? number.size : GAME_CELL, spacing: 0, apart: true };
    var node = withInk(own, function () { return new root.OFlowText(number.glyphs.charAt(k) || String(k + 1), true); });
    keepInk(node, own);
    box.addChild(node);
    node.setPosition(Math.round(number.x - node.textWidth / 2), Math.round((plate.height - own.size) / 2));
    paintingFramed(function () { node.setColor(engineColor(shapeColor(cfg, "choice", number.color))); });
  }

  function layoutChoice(tc, look) {
    tc._touqiPlaced = false;
    var shape = shapeOf(cfg);
    var rows = tc.usedList.filter(function (item) { return item && item.btn && !item.btnPos; }); // 자리가 정해진 단추(퍼즐 등)는 그대로예요
    if (!shape || !rows.length) return;
    var pick = shape.choice;
    var plates = rows.map(function (item) { return item.btn.btn || item.btn; });
    if (!plates.every(function (b) { return hasOwn(shape.files, normLogicalPath(b._touqiUpLogical)); })) return;
    tc._touqiPlaced = true;
    var tall = plates.reduce(function (sum, b) { return sum + b.height; }, 0);
    var many = rows.length;
    var gap = many > 1 ? Math.max(0, Math.min(pick.gap, Math.floor((pick.bottom - pick.top - tall) / (many - 1)))) : 0;
    var y = Math.max(8, Math.round((pick.top + pick.bottom - tall - gap * (many - 1)) / 2));
    var rgb = shapeColor(cfg, "choice", pick.color);
    rows.forEach(function (item, k) {
      var plate = plates[k];
      var box = item.btn;
      var x = pick.x === null ? Math.round((960 - plate.width) / 2) : pick.x;
      var label = box.label;
      if (label && label.text !== undefined) {
        var text = pick.prefix.replace("{n}", String(k + 1)) + label.text;
        var fit = fitFlowText(label, text, look, plate.width - pick.pad - (pick.tail === null ? pick.pad : pick.tail), false, 18);
        label.setPosition(pick.align === "left" ? pick.pad : Math.round((plate.width - fit.length) / 2), Math.round((plate.height - fit.look.size) / 2));
        paintingFramed(function () { label.setColor(engineColor(rgb)); });
        if (pick.number) numberChoice(box, plate, pick.number, k, look);
      }
      box.setPosition(x, y);
      if (item.icon) item.icon.setPosition(x, y + (plate.height - item.icon.height) / 2);
      var move = shape.motion.choice;
      if (move && !cfg.reduceMotion && typeof box.fadeTo === "function" && typeof box.moveTo === "function") {
        var ms = move.ms + move.step * k;
        box.setAlpha(0);
        box.setPosition(x + move.from[0], y + move.from[1]);
        box.fadeTo(1, ms);
        box.moveTo(x, y, ms);
      }
      y += plate.height + gap;
    });
  }

  if (typeof root.CTextChoice === "function") {
    var OrigCTextChoice = root.CTextChoice;
    root.CTextChoice = function () {
      OrigCTextChoice.apply(this, arguments);
      var tc = this;
      var init = tc.initChoice;
      var bar = tc.setupTimeBar;
      var updateBar = tc.updateTimeBar;
      var closeBar = tc.closeTimeBar;
      if (typeof init !== "function") return;
      tc.initChoice = function () {
        var args = arguments;
        var look = inkFor(cfg, "choice") || (shapeOf(cfg) ? { face: null, size: GAME_CELL, spacing: 0 } : null);
        tc._touqiChoice = Array.prototype.slice.call(args);
        tc._touqiBar = null; // 앞의 선택지에 붙은 시간 막대를 다음 선택지에 옮기지 않아요
        tc._touqiApart = Boolean(look);
        tc._touqiPlaced = false;
        if (!look) return init.apply(tc, args);
        look.apart = true;
        patchFontMeasure();
        var res = withInk(look, function () { return init.apply(tc, args); });
        try { layoutChoice(tc, look); } catch (err) { hookErrors.push("choice: " + err.message); }
        return res;
      };
      if (typeof bar === "function") {
        tc.setupTimeBar = function () {
          var args = Array.prototype.slice.call(arguments);
          tc._touqiBar = args.slice();
          var shape = shapeOf(cfg);
          if (shape && shape.choice.timebar && tc._touqiPlaced) { // 단추 자리를 이야기가 정했으면 막대도 원작 자리예요
            args[4] = shape.choice.timebar[0];
            args[5] = shape.choice.timebar[1];
          }
          return bar.apply(tc, args);
        };
      }
      if (typeof updateBar === "function") {
        tc.updateTimeBar = function (total, left) {
          var res = updateBar.apply(tc, arguments);
          if (tc._touqiBar && typeof total === "number" && typeof left === "number") {
            tc._touqiBar[2] = total;
            tc._touqiBar[3] = left;
          }
          return res;
        };
      }
      if (typeof closeBar === "function") {
        tc.closeTimeBar = function () {
          tc._touqiBar = null;
          return closeBar.apply(tc, arguments);
        };
      }
    };
    root.CTextChoice.prototype = OrigCTextChoice.prototype;
  }

  // 선택지 모습이 바뀐 때만 다시 만들고 가장 최근에 표시한 남은 시간을 이어 가요
  function rebuildChoice(changed) {
    var tc = root.tv && root.tv.canvas && root.tv.canvas.TextChoice;
    if (!changed || !tc || !tc.waiting || !tc._touqiChoice) return;
    var bar = tc._touqiBar;
    tc.initChoice.apply(tc, tc._touqiChoice);
    if (bar) tc.setupTimeBar.apply(tc, bar);
  }

  onApply(function (c, before) {
    var now = shapeOf(c);
    var changed = now !== shapeOf(before) || readyFace(c) !== readyFace(before);
    var dialogPalChanged = partPaletteId(c, "dialog") + "|" + partPaletteId(c, "name") !== partPaletteId(before, "dialog") + "|" + partPaletteId(before, "name");
    var recolored = Boolean(now) ? dialogPalChanged : !sameValue(dialogRgb(c, true), dialogRgb(before, true));
    var textChanged = c.letterSpacing !== before.letterSpacing || c.lineHeight !== before.lineHeight ||
      c.textColor !== before.textColor || c.textShadow !== before.textShadow;
    if (changed || recolored || textChanged) rebuildMessages();
    var choiceChanged = changed || c.letterSpacing !== before.letterSpacing || c.textColor !== before.textColor ||
      c.textShadow !== before.textShadow || partPaletteId(c, "choice") !== partPaletteId(before, "choice");
    rebuildChoice(choiceChanged);
  });

  // ---- 엔진 화면의 자리 값(저장 · 대사 기록 · 메뉴) ----
  //   엔진의 자리 자료를 고치지 않고, 화면을 만드는 동안만 「고친 값을 얹은 사본」 을 보여 줘요. 화면이 닫히면 흔적이 없어요
  var SCREEN_DATA = { SSavefile: ["save", "SaveData"], SReplay: ["log", "Replay"], SMenu: ["menu", "GameMenu"] };

  function overlaid(base, over) {
    if (over === null || typeof over !== "object") return over;
    if (Array.isArray(base)) {
      return base.map(function (v, i) { return over[i] === undefined || over[i] === null ? v : overlaid(v, over[i]); });
    }
    var out = Object.create(base && typeof base === "object" ? base : null);
    for (var k in over) if (hasOwn(over, k)) out[k] = overlaid(base ? base[k] : null, over[k]);
    return out;
  }

  function withScreenData(name, fn) {
    var shape = shapeOf(cfg);
    var over = shape && shape.screens[SCREEN_DATA[name][0]];
    var sys = root.tv && root.tv.data && root.tv.data.System;
    var key = SCREEN_DATA[name][1];
    if (!over || !sys || !sys[key]) return fn();
    var base = sys[key];
    sys[key] = overlaid(base, over);
    try {
      return fn();
    } finally {
      sys[key] = base;
    }
  }

  function logLook() {
    var shape = shapeOf(cfg);
    var look = inkFor(cfg, "log");
    var picked = cfg.lineHeight !== FONT_LINE_STEP;
    if (!look && !picked && !shape) return null;
    look = look || { face: null, size: GAME_CELL, spacing: 0 };
    // 꼴마다 정한 기록 줄 간격에 사용자가 고른 비율을 적용해요. 원작의 기록 간격은 26이에요.
    var base = shape && shape.log.line || (look.face ? look.size + 6 : GAME_CELL);
    look.line = Math.max(look.size, picked ? Math.round(base * cfg.lineHeight / FONT_LINE_STEP) : base);
    return look;
  }

  // 엔진은 대사 기록의 긴 줄을 글자에서 뚝 끊어요. 같은 폭으로 띄어쓰기에서 다시 나눠요
  function rewrapLog(scene, look) {
    var width = scene.data.viewport.width;
    var data = scene.data;
    scene.data = overlaid(data, { viewport: { width: 1e9 } }); // 안 끊긴 줄을 받으려고 잠깐만 넓혀요
    var whole;
    try { whole = scene.makeText(); } finally { scene.data = data; }
    var rows = [];
    whole.forEach(function (text) {
      var line = text.split("").map(function (ch) { return { ch: ch }; });
      wrapLine(line, look, width).forEach(function (row) { rows.push(row.map(function (g) { return g.ch; }).join("")); });
    });
    scene.opView.childList.slice().forEach(function (old) { old.dispose(); });
    scene.opView.childList = [];
    scene.str = rows;
    withInk(look, function () { scene.addText(); });
  }

  function finishLog(scene, look) {
    var view = scene.opView;
    if (!look || !view || !scene.str) return;
    var shape = shapeOf(cfg);
    if (scene.str.length && typeof scene.makeText === "function" && typeof scene.addText === "function") rewrapLog(scene, look);
    if (shape && shape.log.color) {
      var rgb = shapeColor(cfg, "menu", shape.log.color);
      paintingFramed(function () {
        view.childList.forEach(function (line) {
          keepInk(line, look);
          line.setColor(engineColor(rgb));
        });
      });
    }
    view.currentHeight = scene.str.length * look.line;
    if (typeof view.touchScrollBar === "function") view.touchScrollBar(0, view.currentHeight > view.height ? -view.currentHeight : 0);
  }

  // 저장 칸의 이름 · 날짜 · 쪽 번호는 게임이 늘 화면 글자색(FontUiColor · 밝은 회색) 하나로 적어요. 꼴이 저장 화면을 그렸으면 그 바탕에서 읽히는 색으로 바꿔요
  var saveInk = null;
  function paintingSave(fn) {
    var shape = shapeOf(cfg);
    if (!shape || !hasOwn(shape.files, "graphics/ui/档案.png")) return fn();
    var before = saveInk;
    saveInk = shapeColor(cfg, "menu", "text");
    try {
      return paintingFramed(fn);
    } finally {
      saveInk = before;
    }
  }
  if (HAS_SHAPES && typeof root.SAL_setTextColor === "function") {
    var beforeSaveInk = root.SAL_setTextColor;
    root.SAL_setTextColor = function (el, color) {
      var now = saveInk ? lookupColorMeta(color) : null;
      var ui = now && root.tv.data.System.FontUiColor;
      return beforeSaveInk.call(this, el, ui && now.r === ui.R && now.g === ui.G && now.b === ui.B ? makeSALColor(saveInk[0], saveInk[1], saveInk[2], now.a) : color);
    };
  }

  Object.keys(SCREEN_DATA).forEach(function (name) {
    var Orig = root[name];
    if (typeof Orig !== "function") return;
    root[name] = function () {
      var self = this;
      function build(fn, args) {
        var look = name === "SReplay" ? logLook() : null;
        if (look) patchFontMeasure();
        return withScreenData(name, function () {
          var res = look ? withInk(look, function () { return fn.apply(self, args); }) : name === "SSavefile" ? paintingSave(function () { return fn.apply(self, args); }) : fn.apply(self, args);
          if (look) finishLog(self, look);
          return res;
        });
      }
      build(Orig, arguments);
      // 그림을 읽느라 화면이 나중에 만들어질 때도 있어요
      var init = self.init;
      if (typeof init === "function") self.init = function () { return build(init, arguments); };
      // 저장 칸은 자료를 읽은 뒤나 쪽을 넘길 때 다시 적혀요
      if (name === "SSavefile") ["drawButtonInfo", "changePage", "callback"].forEach(function (key) {
        var draw = self[key];
        if (typeof draw !== "function") return;
        self[key] = function () {
          var args = arguments;
          return paintingSave(function () { return draw.apply(self, args); });
        };
      });
    };
    root[name].prototype = Orig.prototype;
  });
