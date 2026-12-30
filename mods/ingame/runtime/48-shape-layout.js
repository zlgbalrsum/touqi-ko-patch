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
    var fittedDot = false;
    for (;;) {
      if (look.apart) now.apart = true; // 폭을 다시 맞춰도 단추의 글자를 한 글자씩 놓아요
      keepInk(node, now);
      if (tall) node.lineHeight = now.size + Math.round(now.spacing);
      node.setText(text);
      // 세로로 쓴 글의 높이는 엔진이 한 줄 더 세요
      var length = tall ? node.textHeight - node.lineHeight : node.textWidth - Math.max(0, now.spacing);
      // 반각 기호와 좁은 글자는 끝에 붙는 자간도 작아서 마지막 글자의 실제 오른쪽 끝을 봐요.
      if (!tall && !now.face && now.spacing && node.childList && node.childList.length) {
        var last = node.childList[node.childList.length - 1];
        if (last && typeof last.text === "string" && last.text.length === 1) {
          var end = last.x + glyphAdvance(last.text, { size: now.size, spacing: 0, wide: now.wide });
          if (end > room) length = Math.max(length, end);
        }
      }
      var small = !now.face || now.size <= (least || 14);
      if (length <= room) return { look: now, length: length };
      if (now.spacing > 0) now = { face: now.face, size: now.size, spacing: Math.max(0, now.spacing - 1), line: now.line, wide: now.wide };
      else if (now.wide > 1) now = { face: now.face, size: now.size, spacing: now.spacing, line: now.line, wide: 1 };
      else if (!small) now = { face: now.face, size: now.size - 1, spacing: now.spacing, line: now.line, wide: now.wide };
      else if (now.spacing > (now.face ? FACE_TIGHTEST : -2)) now = { face: now.face, size: now.size, spacing: now.spacing - 0.5, line: now.line, wide: now.wide };
      else if (now.face && now.size > 14) now = { face: now.face, size: now.size - 1, spacing: now.spacing, line: now.line, wide: now.wide };
      else if (!now.face && !tall && !fittedDot && room > 3 && isFinite(length)) {
        // 긴 도트 이름과 선택지는 마지막 글자와 반올림 여백을 남기고 이 줄만 한 번 좁혀요.
        fittedDot = true;
        now = { face: null, size: now.size, spacing: now.spacing, line: now.line, wide: (now.wide || 1) * (room - 3) / length };
      }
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
  // 이름표 종이. 대사 판 그림은 인물 뒤에 있어서, 이름표만 이름 글 바로 밑(인물 앞)에 따로 놓아요
  function placeTag(msg, rect, extra) {
    var art = rect && stripArt(cfg, "tag");
    var tag = msg._touqiTag;
    if (!art || !msg.view || typeof msg.view.setChildIndex !== "function") {
      if (tag) tag.setVisible(false);
      return;
    }
    if (!tag) {
      tag = msg._touqiTag = stripPicture(art, 0, 0);
      msg.view.setChildIndex(tag, 29); // 엔진은 이름 글을 30 에 둬요
    }
    // 종이 끝은 그대로 두고 가운데만 늘려요. 다음 이름이 짧으면 원래 폭으로 돌려요.
    if ((tag._touqiExtra || 0) !== extra) {
      tag.setSizeGrid([16, 16, 8, 8], art.w + extra, art.h);
      tag._touqiExtra = extra;
    }
    tag.setPosition(rect[0] - 14, rect[1] - 12);
    tag.setVisible(true);
  }

  // 그림(여럿도)을 이미 있는 조각 바로 밑에 끼워요. 엔진은 늘 맨 위에만 더해서, 위의 것들을 떼었다 다시 붙여요
  function slipUnder(box, pic, node) {
    var above = box.childList.slice(box.childList.indexOf(node));
    above.forEach(function (n) { box.removeRelationship(n); });
    [].concat(pic).forEach(function (n) { box.addChild(n); });
    above.forEach(function (n) { box.addChild(n); });
  }

  function placeName(msg, talk, look) {
    var node = msg.nameText;
    if (!node || !node.text || !talk || !talk[0]) return placeTag(msg, null);
    var shape = shapeOf(cfg);
    var tag = shape && shapeWindowShown(shape, msg) ? shape.name_tag : null;
    var rect = tag && tag[node.x + node.textWidth / 2 >= 480 ? "right" : "left"];
    var extra = 0;
    if (rect && !tag.vertical && (!look || !look.face)) {
      var natural = textAdvance(node.text, { size: GAME_CELL, spacing: 0, wide: Math.min(1, look && look.wide || 1) });
      if (natural > rect[2] - 8) {
        // 왼쪽 인물과 오른쪽 초상화 사이에서 긴 이름판만 넓혀요. 본문 위의 한 줄 높이는 그대로예요.
        var limits = portraitLimits();
        var width = Math.min(Math.ceil(natural) + 16, 300);
        var start = Math.max(limits.left + 14, Math.min(rect[0], limits.right - width - 34));
        width = Math.min(width, limits.right - start - 34);
        if (width > rect[2]) {
          extra = width - rect[2];
          rect = [start, rect[1], width, rect[3]];
        }
      }
    }
    placeTag(msg, rect, extra);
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
      fit = fitFlowText(node, twoColumns(text), { face: use.face, size: Math.min(use.size, Math.floor((rect[2] - 6) / 2)), spacing: 0, wide: use.wide }, room, true, 14);
    }
    var wide = tag.vertical ? fit.look.size + (columns - 1) * node.lineHeight : fit.length;
    var high = tag.vertical ? fit.length : fit.look.size;
    node.setPosition(Math.round(rect[0] + (tag.align === "left" ? 0 : (rect[2] - wide) / 2)), Math.round(rect[1] + (rect[3] - high) / 2));
    var ground = shapeColor(cfg, tag.ground);
    var told = talk[1] ? String(talk[1]).split(",").map(Number) : null;
    var given = told && told.length === 3 && told.every(isFinite);
    // 이야기가 흰색 · 회색으로 적은 이름은 바탕에 묻히면 옅은 회색 대신 이름표의 글자색으로 적어요
    var plain = given && Math.max.apply(null, told) - Math.min.apply(null, told) < 24 && contrastOf(told, ground) < 4.5;
    var rgb = given && !plain ? readableOn(told, ground, 4.5) : shapeColor(cfg, tag.color);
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
      var name = msg.nameText;
      msg._touqiNameStart = name && name.text ? { text: name.text, x: name.x, y: name.y,
        line: name.lineHeight, color: name._touqiRawColor } : null;
      try { placeName(msg, t, look); } catch (_e) {}
      return res;
    };
  }

  if (typeof root.CMessage === "function") {
    var LayoutOrigCMessage = root.CMessage;
    root.CMessage = function () {
      // 엔진은 대사 판을 효과판(960×540 으로 먼저 그리는 판)으로 만들어요. 꼴 스킨이나 게임에 넣은 글꼴일 때는 보통 판으로 바꿔야 글자가 또렷해요
      var effectView = root.OShowContainer;
      var swap = Boolean(shapeOf(cfg) || fileFaceOf(cfg)) && typeof effectView === "function" && typeof root.OContainer === "function";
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
    var own = { face: look.face, size: look.face ? number.size : GAME_CELL, spacing: 0, wide: look.wide, apart: true };
    var node = withInk(own, function () { return new root.OFlowText(number.glyphs.charAt(k) || String(k + 1), true); });
    keepInk(node, own);
    box.addChild(node);
    node.setPosition(Math.round(number.x - node.textWidth / 2), Math.round((plate.height - own.size) / 2));
    paintingFramed(function () { node.setColor(engineColor(shapeColor(cfg, number.color))); });
  }

  var PLAIN_CHOICE_PAD = 60; // 원작 단추 그림은 양옆이 비어 있고 테두리가 두꺼워요
  // 원작 모습 그대로일 때는 단추 밖으로 나가는 글만 줄여서 가운데에 둬요
  function fitPlainChoice(rows, look) {
    rows.forEach(function (item) {
      var box = item.btn;
      var plate = box.btn || box;
      var label = box.label;
      if (!label || label.text === undefined || !plate.width || label.textWidth <= plate.width - PLAIN_CHOICE_PAD) return;
      var fit = fitFlowText(label, label.text, look, plate.width - PLAIN_CHOICE_PAD, false, 18);
      label.setPosition(Math.round((plate.width - fit.length) / 2), label.y);
      box.setPosition(Math.round((960 - plate.width) / 2), box.y);
    });
  }

  function layoutChoice(tc, look) {
    tc._touqiPlaced = false;
    var shape = shapeOf(cfg);
    var rows = tc.usedList.filter(function (item) { return item && item.btn && !item.btnPos; }); // 자리가 정해진 단추(퍼즐 등)는 그대로예요
    if (!rows.length) return;
    if (!shape) return fitPlainChoice(rows, look);
    var pick = shape.choice;
    var plates = rows.map(function (item) { return item.btn.btn || item.btn; });
    if (!plates.every(function (b) { return hasOwn(shape.files, normLogicalPath(b._touqiUpLogical)); })) return;
    tc._touqiPlaced = true;
    var own = pick.rows.length && pick.rows.every(function (r) { return stripArt(cfg, r.art); }) ? pick.rows : null; // 줄마다 다른 종이
    var high = function (b) { return own ? pick.row : b.height; };
    var tall = plates.reduce(function (sum, b) { return sum + high(b); }, 0);
    var many = rows.length;
    var gap = many > 1 ? Math.max(0, Math.min(pick.gap, Math.floor((pick.bottom - pick.top - tall) / (many - 1)))) : 0;
    var y = Math.max(8, Math.round((pick.top + pick.bottom - tall - gap * (many - 1)) / 2));
    var rgb = shapeColor(cfg, pick.color);
    rows.forEach(function (item, k) {
      var plate = plates[k];
      var box = item.btn;
      var x = pick.x === null ? Math.round((960 - plate.width) / 2) : pick.x;
      var label = box.label;
      var row = own && own[k % own.length];
      var pad = row ? row.pad : pick.pad;
      var step = high(plate);
      if (label && label.text !== undefined) {
        var text = pick.prefix.replace("{n}", String(k + 1)) + label.text;
        var room = row ? row.room[0] : plate.width - pad - (pick.tail === null ? pad : pick.tail);
        var long = Boolean(row && row.long) && fitFlowText(label, text, look, 9999, false, 18).length > room;
        var art = row && stripArt(cfg, long ? row.long : row.art);
        var over = row && stripArt(cfg, (long ? row.long : row.art) + "-on");
        if (art && over) plate.setInfo(art.path, over.path, "");
        var fit = fitFlowText(label, text, look, long ? row.room[1] : room, false, 18);
        label.setPosition(pick.align === "left" ? pad : Math.round((plate.width - fit.length) / 2), Math.round((plate.height - fit.look.size) / 2));
        paintingFramed(function () { label.setColor(engineColor(rgb)); });
        if (pick.number) numberChoice(box, plate, pick.number, k, look);
      }
      var top = y - Math.round((plate.height - step) / 2);
      if (!k && own) hangThreads(tc, x, y + 14);
      box.setPosition(x, top);
      if (item.icon) item.icon.setPosition(x, y + (step - item.icon.height) / 2);
      var move = shape.motion.choice;
      if (move && !cfg.reduceMotion && typeof box.fadeTo === "function" && typeof box.moveTo === "function") {
        var ms = move.ms + move.step * k;
        box.setAlpha(0);
        box.setPosition(x + move.from[0], top + move.from[1]);
        box.fadeTo(1, ms);
        box.moveTo(x, top, ms);
      }
      y += step + gap;
    });
  }

  // 화면 위에서 첫 줄 뒤로 떨어지는 실. 첫 줄이 너무 낮으면 실이 허공에서 시작하니 안 걸어요
  function hangThreads(tc, x, y) {
    var art = stripArt(cfg, "pick-threads");
    var first = tc.sp && tc.sp.childList && tc.sp.childList[0];
    if (!art || !first || y > art.h) return;
    var pic = tc._touqiThreads = stripPicture(art, x, y - art.h);
    slipUnder(tc.sp, pic, first);
    if (!cfg.reduceMotion && typeof pic.fadeTo === "function") {
      pic.setAlpha(0);
      pic.fadeTo(1, 260);
    }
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
      var clear = tc.disposeChoice;
      if (typeof clear === "function") tc.disposeChoice = function () {
        if (tc._touqiThreads && isLiveNode(tc._touqiThreads)) tc.sp.removeChild(tc._touqiThreads);
        tc._touqiThreads = null;
        return clear.apply(tc, arguments);
      };
      tc.initChoice = function () {
        var args = arguments;
        var look = inkFor(cfg, "choice") || (shapeOf(cfg) ? { face: null, size: GAME_CELL, spacing: 0 } : null);
        tc._touqiChoice = Array.prototype.slice.call(args);
        tc._touqiChoicePending = false;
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
    if (!tc || !tc.waiting || !tc._touqiChoice || (!changed && !tc._touqiChoicePending)) return;
    var bar = tc._touqiBar;
    try {
      tc.initChoice.apply(tc, tc._touqiChoice);
      if (bar) tc.setupTimeBar.apply(tc, bar);
      tc._touqiChoicePending = false;
    } catch (err) {
      tc._touqiChoicePending = true;
      throw err;
    } finally {
      if (bar && !tc._touqiBar && tc.waiting) tc._touqiBar = bar;
    }
  }

  function textDifference(before, c) {
    var now = shapeOf(c);
    var changed = now !== shapeOf(before) || readyFace(c) !== readyFace(before) || c.textWide !== before.textWide ||
      ((fileFaceOf(c) || fileFaceOf(before)) && (c.fontSize !== before.fontSize || c.fontWeight !== before.fontWeight || c.sharpText !== before.sharpText));
    var dialogPalChanged = c.theme !== before.theme;
    var recolored = Boolean(now) ? dialogPalChanged : !sameValue(dialogRgb(c, true), dialogRgb(before, true));
    var textChanged = c.letterSpacing !== before.letterSpacing || c.lineHeight !== before.lineHeight ||
      c.textColor !== before.textColor || c.textShadow !== before.textShadow;
    var edges = c.textOutline !== before.textOutline || c.edgeWidth !== before.edgeWidth ||
      c.edgeDensity !== before.edgeDensity || c.edgeTint !== before.edgeTint;
    var detail = c.shadowTint !== before.shadowTint || c.shadowX !== before.shadowX ||
      c.shadowY !== before.shadowY || c.shadowDensity !== before.shadowDensity ||
      c.dialogScale !== before.dialogScale || c.wordGap !== before.wordGap ||
      c.paragraphGap !== before.paragraphGap || c.dialogAlign !== before.dialogAlign || c.dialogInset !== before.dialogInset;
    var choiceChanged = changed || c.letterSpacing !== before.letterSpacing || c.textColor !== before.textColor ||
      c.textShadow !== before.textShadow || dialogPalChanged;
    return { message: changed || recolored || textChanged || edges || detail, choice: choiceChanged || edges };
  }

  // 같은 이름표를 여러 번 옮겨도 중심이 밀리지 않게 첫 배치부터 다시 재요.
  function refreshName(msg) {
    var start = msg._touqiNameStart;
    var name = msg.nameText;
    if (!start || !name || !msg._touqiTalk || !name.setText || !name.setPosition) return;
    var look = inkFor(cfg, "name_tag");
    if (look) patchFontMeasure();
    keepInk(name, look);
    name.isVertical = false;
    if (start.line !== undefined) name.lineHeight = start.line;
    name.setText(start.text);
    name.setPosition(start.x, start.y);
    if (start.color != null && name.setColor) name.setColor(start.color);
    placeName(msg, msg._touqiTalk[0], look);
  }

  function visibleDialog(msg) {
    return msg.view && msg.view.visible !== false && !msg.isRoll && (!msg.isShowing || msg.isShowing());
  }

  function refreshOpenText(before, after, phase, loaded) {
    var diff = textDifference(before, after);
    var canvas = root.tv && root.tv.canvas;
    if (!canvas) return;
    if (Array.isArray(canvas.message)) canvas.message.forEach(function (msg) {
      if (!isLiveMessage(msg) || typeof msg._touqiRestyle !== "function") return;
      try {
        msg._touqiRestyle(phase, loaded || diff.message);
      } catch (err) {
        if (hookErrors.length < 20) hookErrors.push("글자 미리보기: " + err.message);
      }
      try {
        if ((loaded || diff.choice) && visibleDialog(msg)) refreshName(msg);
      } catch (err) {
        if (hookErrors.length < 20) hookErrors.push("이름표 미리보기: " + err.message);
      }
    });
    try { rebuildChoice(loaded || diff.choice); }
    catch (err) { if (hookErrors.length < 20) hookErrors.push("선택지 미리보기: " + err.message); }
  }

  onApply(function (c, before) {
    if (typeof livePhase !== "undefined" && livePhase) return;
    var diff = textDifference(before, c);
    if (diff.message) rebuildMessages();
    rebuildChoice(diff.choice);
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
    // 원래 대사 기록은 맨 마지막 글자의 폭을 빼고 끊어요. 기본 글꼴도 끝의 마침표까지 재요.
    look = look || { face: null, size: GAME_CELL, spacing: 0 };
    // 꼴마다 정한 기록 줄 간격에 사용자가 고른 비율을 적용해요. 원작의 기록 간격은 26이에요.
    var base = shape && shape.log.line || (look.face ? look.size + 6 : GAME_CELL);
    look.line = Math.max(look.size, picked ? Math.round(base * cfg.lineHeight / FONT_LINE_STEP) : base);
    return look;
  }

  // 화면에 늘 떠 있는 글(대화방의 이름 목록 · 제목 · 쪽 번호). 고른 글꼴 · 장평 · 자간으로 적어요. 원래 폭보다 많이 길어지면 자간을 줄여 칸을 지켜요
  var FLOAT_SPARE = 30;
  var floatKey = "";
  function dressFloat(node) {
    if (!node || !node.tag || (node.tag.type !== 1 && node.tag.type !== 2) || typeof node.setText !== "function" || node._touqiPlainText) return;
    var plain = node._touqiPlainText = node.setText;
    node.setText = function () {
      var args = arguments;
      var look = inkFor(cfg, "float");
      node._touqiFloatLook = lookKey(look);
      if (!look) return plain.apply(node, args);
      patchFontMeasure();
      for (var gap = look.spacing; ; gap = Math.max(0, gap - 0.5)) {
        withInk({ face: look.face, size: look.size, spacing: gap, wide: look.wide }, function () { plain.apply(node, args); });
        var kids = node.childList;
        if (gap <= 0 || !Array.isArray(kids)) return undefined;
        var was = textAdvance(kids.map(function (k) { return k.text; }).join(""), { face: null, size: GAME_CELL, spacing: 0 });
        if (node.textWidth - gap <= was + FLOAT_SPARE) return undefined;
      }
    };
    redressFloat(node);
  }

  function lookKey(look) {
    return look ? [look.face ? "face" : "", look.size, look.spacing, look.wide].join() : "";
  }

  function redressFloat(node) {
    if (!node._touqiPlainText || node._touqiFloatLook === lookKey(inkFor(cfg, "float"))) return;
    if (!node._touqiFloatLook && !inkFor(cfg, "float")) return;
    try { paintingFloat(function () { node.setText(node.text); }); } catch (_e) {}
  }

  onTick(function () { // 설정을 바꾸거나 글꼴이 다 읽히면 떠 있는 글도 바로 따라가요
    var box = root.tv && root.tv.canvas && root.tv.canvas.sFloatButton;
    if (!box || !box._touqiItems || !isLiveNode(box)) return;
    var key = lookKey(inkFor(cfg, "float"));
    if (key === floatKey) return;
    floatKey = key;
    box._touqiItems().forEach(function (node) { if (isLiveNode(node)) redressFloat(node); });
  });

  function saveLook() {
    var face = readyFace(cfg);
    var engine = Boolean(face && face.engine);
    var spacing = joinSpacing(pickedSpacing(cfg), 0, engine, cfg);
    if (engine) return { face: face, size: 17, spacing: spacing * 17 / GAME_CELL, keep: true };
    return spacing || dotWideOf(cfg) !== 1 ? { face: null, size: GAME_CELL, spacing: spacing, wide: dotWideOf(cfg) } : null;
  }

  // 저장 칸의 글은 통글자라 자간이 안 먹어요. 자간을 골랐을 때만 한 글자씩 놓는 글로 만들어요. 칸(쪽 번호는 화살표 사이)을 넘으면 자간을 줄여요
  var SAVE_ROOM = 196;
  var SAVE_OWN_ROOM = 160;
  var SAVE_PAGE_ROOM = 72;
  function withSaveText(look, fn) {
    var Plain = root.OText;
    if (!look || !look.spacing && !(look.face && look.face.slots) || typeof root.OFlowText !== "function") return withInk(look, fn);
    function plainly(run) {
      var before = root.OText;
      root.OText = Plain;
      try { return run(); } finally { root.OText = before; }
    }
    function ownFont(node, name, gap) {
      var x = 0;
      node.childList.forEach(function (kid) {
        kid.setBitmapFont(name);
        kid.setPosition(x, kid.y);
        x += root.SAL_getTextSize(kid.element)[0] * look.wide + gapAfter(kid.text, gap) * look.wide;
      });
      node.textWidth = x;
    }
    root.OText = function (text, bitmap) {
      if (!bitmap) return new Plain(text, bitmap, arguments[2]);
      var node = plainly(function () { return new root.OFlowText("", true); });
      var put = node.setText;
      var own = null;
      node.setText = function (t) {
        plainly(function () {
          var room = /^\d+ \/ \d+$/.test(t) ? SAVE_PAGE_ROOM : own || !shapeOf(cfg) ? SAVE_OWN_ROOM : SAVE_ROOM;
          var size = look.size;
          for (var gap = look.spacing; ; gap > 0 ? gap = Math.max(0, gap - 0.5) : size -= 0.5) {
            withInk({ face: look.face, size: size, spacing: gap, wide: look.wide, keep: look.keep }, function () {
              put.call(node, t);
              if (own) ownFont(node, own, gap);
            });
            if (node.textWidth - gap <= room || gap <= 0 && (!look.face || size <= 13)) break; // 자간을 다 줄여도 넘치면 글자를 줄여요
          }
        });
      };
      node.setBitmapFont = function (name) { // 원작 저장 화면은 제 글꼴이 따로 있어요. 폭도 그 글꼴로 다시 재요
        own = look.face ? null : name;
        node.setText(node.text);
      };
      if (text) node.setText(text);
      return node;
    };
    try { return withInk(look, fn); } finally { root.OText = Plain; }
  }

  // 긴 줄은 띄어쓰기에서 잘라요. 화면에 올리기 전에 줄 목록을 만들어 한 번만 그려요.
  function wrapLog(scene, make, args, look) {
    var width = scene.data.viewport.width;
    var data = scene.data;
    scene.data = overlaid(data, { viewport: { width: 1e9 } }); // 안 끊긴 줄을 받으려고 잠깐만 넓혀요
    var whole;
    try { whole = make.apply(scene, args); } finally { scene.data = data; }
    if (!whole.length) return whole;
    var rows = [];
    scene._touqiNames = {}; // 말한 이의 이름이 적힌 줄. 기록은 (이름) · 말 · 빈 줄 차례로 쌓여요
    whole.forEach(function (text, i) {
      // 그림을 보낸 자리에는 그림 파일명이 들어와요. 대화 기록 원문과 문장 속 파일명은 그대로 둬요.
      if (/^\s*[\u3400-\u9fff][\u3400-\u9fff0-9_-]*\.(?:jpe?g|png|webp)\s*$/i.test(text)) text = "(사진)";
      if (text.trim() && (!i || !whole[i - 1].trim()) && whole[i + 1] && whole[i + 1].trim()) scene._touqiNames[rows.length] = true;
      var line = text.split("").map(function (ch) { return { ch: ch }; });
      wrapLine(line, look, width - 2).forEach(function (row) { rows.push(row.map(function (g) { return g.ch; }).join("")); });
    });
    return rows;
  }

  // 기록 창은 생성자 안에서 makeText를 만든 즉시 불러요. 이 창 하나의 함수만 받아요.
  function prepareLog(scene) {
    Object.defineProperty(scene, "makeText", {
      configurable: true,
      set: function (make) {
        Object.defineProperty(this, "makeText", {
          configurable: true, enumerable: true, writable: true,
          value: function () {
            if (!this.data || !this.data.viewport) return make.apply(this, arguments);
            try { return wrapLog(this, make, arguments, logLook()); }
            catch (err) {
              this._touqiNames = {};
              if (hookErrors.length < 20) hookErrors.push("replay: " + err.message);
              return make.apply(this, arguments);
            }
          }
        });
        // 줄을 먼저 보관해 둔 창도 아직 그림을 만들기 전이면 이때 한 번 나눠요.
        if (Array.isArray(this.str) && this.str.length && this.data && this.data.viewport && !this.opView) {
          this.str = this.makeText();
        }
      }
    });
  }

  function finishLog(scene, look) {
    var view = scene.opView;
    if (!look || !view || !scene.str) return;
    var shape = shapeOf(cfg);
    if (shape && shape.log.color) {
      var rgb = shapeColor(cfg, shape.log.color);
      var names = scene._touqiNames || {};
      paintingFramed(function () {
        view.childList.forEach(function (line, i) {
          keepInk(line, look);
          line.setColor(engineColor(names[i] ? shapeColor(cfg, "accentText") : rgb));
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
    if (!shape || !hasOwn(shape.files, "graphics/ui/档案.png")) return withSaveText(saveLook(), fn);
    var before = saveInk;
    saveInk = shapeColor(cfg, "text");
    try {
      return withSaveText(saveLook(), function () { return paintingFramed(fn); }); // 저장 칸의 이름 · 날짜도 고른 글꼴로 적어요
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

  // 저장 · 불러오기 화면에 우리 종이를 얹어요: 제목 · 큰 쪽 번호 · 칸마다 다른 달 · 찬 칸을 다섯 조각으로 덮는 틀 · 칸 번호
  function putDigits(box, kind, words, x, y, end) {
    return words.split("").map(function (ch) {
      var art = stripArt(cfg, kind + "-" + (ch === "/" ? "of" : ch) + (end || ""));
      if (!art) return null;
      var pic = stripPicture(art, x, y);
      box.addChild(pic);
      x += (art.w - 8) * (ch === "1" ? 0.72 : 1);
      return pic;
    }).filter(Boolean);
  }

  var SLOT_AT = [20, 40]; // 칸을 담은 판은 밖으로 나간 그림을 잘라요. 판을 이만큼 넓게 잡고(skin.json 의 save) 칸을 그만큼 옮겨요
  function dressSlot(scene, item, data) {
    if (!item._touqiDressed) {
      item._touqiDressed = true;
      item._touqiAt = Math.round(item.y / data.spanRow) * data.column + Math.round(item.x / data.spanCol);
      item.setPosition(item.x + SLOT_AT[0], item.y + SLOT_AT[1]);
    }
    var n = ((scene._touqiPage || 1) - 1) * 6 + item._touqiAt;
    if (!item._touqiNo) {
      var plate = stripArt(cfg, "slot-" + (n % 6 + 1));
      if (plate) item.btn.setInfo(plate.path, plate.path, "");
      paintingFramed(function () { item.text1.setColor(engineColor(shapeColor(cfg, "muted"))); });
      item.text1.setPosition(14, 137);
      item._touqiNo = putDigits(item, "num", String(n + 1), 196 - 11 * String(n + 1).length, 113, "-empty");
    }
    if (!item.hasSaveData) return;
    paintingFramed(function () {
      item.text1.setColor(engineColor(shapeColor(cfg, "soft")));
      item.text2.setColor(engineColor(shapeColor(cfg, "desk")));
    });
    item.text1.setPosition(data.dateX, data.dateY);
    if (!item._touqiCover) {
      var frame = stripArt(cfg, "slot-full-" + (n % 3 + 1));
      if (!frame) return;
      item._touqiCover = stripPicture(frame, -14, -44);
      slipUnder(item, item._touqiCover, item.text1);
      item._touqiNo.forEach(function (pic) { item.removeChild(pic); });
      item._touqiNo = putDigits(item, "num", String(n + 1), 188 - 11 * String(n + 1).length, 120, "-full");
    }
  }

  function dressSave(scene) {
    var shape = shapeOf(cfg);
    var data = shape && shape.screens.save;
    if (!data || !data.viewport || !stripArt(cfg, "slot-1") || !Array.isArray(scene.childList)) return;
    try {
      scene.childList.forEach(function (box) {
        if (box && Array.isArray(box.childList)) box.childList.slice().forEach(function (item) {
          if (item && item.btn && item.text1 && item.image) dressSlot(scene, item, data);
        });
      });
      var number = scene.childList.filter(function (n) { return n && /^\d+ \/ \d+$/.test(n.text || ""); })[0];
      if (!number) return;
      if (!scene._touqiTitle) {
        var title = stripArt(cfg, scene.IsSave ? "title-save" : "title-load");
        if (title) scene.addChild(scene._touqiTitle = stripPicture(title, 12, 150));
      }
      if (scene._touqiShown === number.text) return;
      scene._touqiShown = number.text;
      (scene._touqiPages || []).forEach(function (pic) { scene.removeChild(pic); });
      scene._touqiPages = putDigits(scene, "page", number.text.replace(/ /g, ""), 24, 8);
      if (scene._touqiPages.length) number.setVisible(false);
    } catch (err) { hookErrors.push("save: " + err.message); }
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
      if (name === "SReplay") prepareLog(self);
      build(Orig, arguments);
      if (name === "SSavefile") dressSave(self);
      // 그림을 읽느라 화면이 나중에 만들어질 때도 있어요
      var init = self.init;
      if (typeof init === "function") self.init = function () {
        var res = build(init, arguments);
        if (name === "SSavefile") dressSave(self);
        return res;
      };
      // 저장 칸은 자료를 읽은 뒤나 쪽을 넘길 때 다시 적혀요
      if (name === "SSavefile") ["drawButtonInfo", "changePage", "callback"].forEach(function (key) {
        var draw = self[key];
        if (typeof draw !== "function") return;
        self[key] = function () {
          var args = arguments;
          if (key === "changePage") self._touqiPage = Number(args[0]) || 1;
          var res = paintingSave(function () { return draw.apply(self, args); });
          if (key !== "callback") dressSave(self); // 저장 자료는 나중에 읽힐 때도 있어요
          return res;
        };
      });
    };
    root[name].prototype = Orig.prototype;
  });
