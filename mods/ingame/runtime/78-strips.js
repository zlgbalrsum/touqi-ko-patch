  // =========================================================================
  // 78. 「두칠 테마 스킨」이 그리는 우리 화면 — 모드 설정 창 · 설정 화면의 들어가는 띠 · 대화방 글자색 · 이어보기 물음
  //   종이 그림은 skin.json 의 「Graphics/Touqi/…」 줄이에요. 스킨을 끄면 여기서 아무 일도 안 해요.
  //   창의 셈(고르기 · 적용 · 되돌리기 · 키보드)은 80-modal.js 하나가 하고, 여기는 놓는 자리만 정해요
  // =========================================================================
  var STRIP_ART = "graphics/touqi/";
  var THANKS = {
    maker: "두칠 테마 깡", // 디자인 원작
    name: "고마운 깡",
    lines: ["디자인 허락해 준 두칠 테마 깡에게 정말 고마워!!!", "깡싸에 두칠붐 와라!"],
    links: ["https://kkangtong.xyz/posts/183981", "https://kkangtong.xyz/posts/183837"]
  };
  var STRIP = {
    x: 32, step: 50, w: 44, tall: 240, entryX: 779, // 탭 띠 · 설정 화면의 들어가는 띠
    label: 316, value: 452, right: 940, top: 24, row: 42, // 오른쪽 줄
    size: 17, note: 15, noteY: 361,
    stageX: 300, stageY: 384, textX: 326, textY: 428, line: 34
  };

  function stripArt(c, name) {
    var shape = shapeOf(c);
    var f = shape && shape.files[STRIP_ART + name + ".png"];
    var path = f && probeModFile("shape_" + shape.id + "/" + c.theme + "/" + f.file);
    return path ? { path: path, w: f.w, h: f.h } : null;
  }

  // 이 꼴이 우리 창까지 그리는지
  function stripsOn(c) {
    return Boolean(stripArt(c, "modal"));
  }

  // 화면 구석의 「메뉴」 표시. 엔진이 웹 주소 이름의 그림을 그대로 써서 이름 바꾸기가 안 먹어요. 단추에 우리 그림을 직접 넣고, 꼴을 떠나면 돌려놔요
  onTick(function (c) {
    var mark = root.tv && root.tv.canvas && root.tv.canvas.menu;
    if (!mark || typeof mark.setInfo !== "function" || !isLiveNode(mark)) return;
    var up = stripArt(c, "menu-mark");
    var over = stripArt(c, "menu-mark-on");
    if (up && over) {
      if (mark.upBtn === up.path) return;
      if (!mark._touqiMark) mark._touqiMark = [mark.upBtn, mark.downBtn];
      mark.setInfo(up.path, over.path, "");
    } else if (mark._touqiMark) {
      mark.setInfo(mark._touqiMark[0], mark._touqiMark[1], "");
      mark._touqiMark = null;
    }
  });

  function stripPicture(art, x, y) {
    var bmp = new root.OBitmap("");
    setSpriteDirectPath(bmp, art.path);
    bmp.setPosition(x, y);
    return bmp;
  }

  // 종이 한 장을 원하는 너비로. 가장자리는 그대로 두고 가운데만 늘려요
  function stripPaper(art, x, y, w, h) {
    var bmp = stripPicture(art, x, y);
    if (w !== art.w || h !== art.h) bmp.setSizeGrid([12, 12, 8, 8], w, h);
    return bmp;
  }

  // 게임이 여는 기본 브라우저. 이야기의 「openBrowser」 명령이 쓰는 엔진 함수와 같아요
  function openWeb(url) {
    if (typeof root.SAL_openWebView !== "function") return false;
    try {
      root.SAL_openWebView(url);
      return true;
    } catch (_e) {
      return false;
    }
  }

  // 물음이 길면 띄어쓰기에서 두 줄로 나눠요
  function stripLines(message, size, maxW) {
    var words = String(message).replace(/\\n/g, "\n").split("\n");
    if (words.length > 1 || guessTextWidth(message, size) <= maxW) return words;
    var half = message.length / 2;
    var cut = -1;
    for (var i = 1; i < message.length; i++) if (message.charAt(i) === " " && (cut < 0 || Math.abs(i - half) < Math.abs(cut - half))) cut = i;
    return cut < 0 ? [message] : [message.slice(0, cut), message.slice(cut + 1)];
  }

  // ---- 모드 설정 창 ----------------------------------------------------------
  // 스킨 화면 셋(설정 · PC 연결 · 게임 보기)이 같이 쓰는 붓. 종이 · 글자 · 단추가 어디서나 같은 모양이에요
  // m = 80-modal.js 가 넘기는 손잡이(put · place · act · pick …)
  function stripKit(m) {
    var c = m.draft();
    var s = m.state();
    function tone(role) { return shapeColor(c, role); }
    var ink = tone("text");
    var dim = tone("muted");
    var dark = tone("desk");

    function art(name, x, y) {
      var a = stripArt(c, name);
      return a && m.put(stripPicture(a, x, y));
    }
    function rect(x, y, w, h, rgb, alpha) {
      return m.put(root.SALGraphic(0, [x, y, w, h], rgbCol(rgb, alpha == null ? 255 : alpha)));
    }
    // 가운데 높이(cy)에 맞춰 적어요. 돌려주는 값은 글자 너비예요
    function text(str, size, rgb, x, cy, anchor, maxW) {
      var fit = size;
      var lbl = makeUiText(str, fit, rgb);
      while (maxW && lbl.textWidth > maxW && fit > STRIP.note) lbl = makeUiText(str, --fit, rgb);
      var w = Number(lbl.textWidth) || guessTextWidth(str, fit);
      var h = Number(lbl.textHeight) || fit;
      lbl.setPosition(Math.round(x - (anchor === "center" ? w / 2 : anchor === "right" ? w : 0)), Math.round(cy - h / 2));
      m.put(lbl);
      return w;
    }
    // 누르는 자리. 글자 사이도 눌리게 아주 옅은 바닥을 깔아요. name 은 물음 창처럼 단추를 적힌 말로 찾을 때 써요
    function press(id, x, y, w, h, run, main, name) {
      var go = m.act(run);
      var it = m.place(id, x, y, w, h, function (fromPanel) { go(fromPanel); });
      it.main = main !== false;
      var pad = new root.OContainer(w, h);
      pad.setPosition(x, y);
      pad.addChild(root.SALGraphic(0, [0, 0, w, h], rgbCol(dark, 2)));
      pad._touqiLabel = name || id;
      pad._touqiClick = function () { playUiClickSE(); go(); };
      if (typeof root.SAL_addClick === "function") root.SAL_addClick(pad.element, pad._touqiClick);
      m.put(pad);
      if (s.device && s.focus && s.focus.id === id) {
        [[x - 3, y - 3, w + 6, 1.5], [x - 3, y + h + 1.5, w + 6, 1.5], [x - 3, y - 3, 1.5, h + 6], [x + w + 1.5, y - 3, 1.5, h + 6]]
          .forEach(function (r) { rect(r[0], r[1], r[2], r[3], tone("pair")); });
      }
    }
    // 동작 단추는 종이와 누르는 자리를 맞춰요. 되묻는 동안에도 이웃 단추가 움직이지 않아요.
    function action(id, label, x, cy, width, run, opts) {
      opts = opts || {};
      var top = cy - KNOB / 2;
      var paper = stripArt(c, opts.hot ? "chip-red" : "chip-dark");
      if (paper) m.put(stripPaper(paper, x, top, width, KNOB));
      text(label, opts.size || STRIP.size, opts.hot ? tone("onAccent") : opts.ask ? tone("accentText") : opts.quiet ? dim : ink,
        x + width / 2, cy, "center", width - 6);
      press(id, x, top, width, KNOB, run, opts.main === true, opts.name);
    }
    return { tone: tone, art: art, rect: rect, text: text, press: press, action: action };
  }

  function renderStrips(m) {
    var c = m.draft();
    var s = m.state();
    var kit = stripKit(m);
    var tone = kit.tone, art = kit.art, rect = kit.rect, text = kit.text, press = kit.press, action = kit.action;
    var ink = tone("text");
    var dim = tone("muted");
    var dark = tone("desk");
    var red = tone("accent");

    // 낱말 하나. 고른 것만 밝은 종이예요. 돌려주는 값은 다음 낱말 자리예요
    function chip(id, label, x, cy, on, run, more) {
      more = more || {};
      var lead = more.swatch ? 13 : 0;
      var probe = makeUiText(label, STRIP.size, ink);
      var w = Math.round(Number(probe.textWidth) || guessTextWidth(label, STRIP.size)) + 22 + lead;
      var paper = on && stripArt(c, more.paper || "chip");
      if (paper) m.put(stripPaper(paper, x, cy - (more.tall ? 15 : 17), w, more.tall ? 26 : 30));
      if (more.swatch) {
        rect(x + 9, cy - 8, 9, 16, tone("line"));
        rect(x + 10, cy - 7, 7, 14, more.swatch);
      }
      text(label, STRIP.size, on ? (more.paper === "chip-red" ? tone("onAccent") : dark) : more.faded ? tone("line") : more.strong ? ink : dim, x + 11 + lead, cy);
      press(id, x, cy - (more.tall ? 13 : 17), Math.max(w, more.wide || 0), more.tall || 34, run);
      return x + w + 4;
    }

    // 바탕 · 별과 향 연기 · 탭 띠
    art("modal", 0, 0);
    if (s.tab === "skin" && !s.list) art("modal-skin", 0, 0);
    SCHEMA.tabs.forEach(function (t, i) {
      var on = t.id === s.tab;
      var x = STRIP.x + i * STRIP.step;
      var a = stripArt(c, "tab-" + t.id + (on ? "-on" : ""));
      if (a) m.put(stripPicture(a, x - 5, 0));
      press("tab:" + t.id, x, 0, STRIP.w, on ? 176 : 150, function () { m.goTab(t.id); }, false);
    });
    var tabLabel = SCHEMA.tabs.filter(function (t) { return t.id === s.tab; })[0].label;
    var listOpt = s.list && OPTION_BY_KEY[s.list.key];
    var divided = !listOpt && (s.tab === "effect" || s.tab === "text");
    if (listOpt || !art("title-" + s.tab, 15, divided ? 129 : 165)) text(listOpt ? listOpt.label : tabLabel, 28, ink, 34, divided ? 210 : 232);

    // 적용 · 닫기 · 처음 값으로
    var changed = m.changedCount();
    action("apply", changed ? "적용 " + changed : "적용", 32, 309, 96, m.applyDraft, { hot: changed, size: 18 });
    if (listOpt) {
      action("listBack", "돌아가기", 128 + GAP, 309, 96, function () { m.setList(null); });
    } else {
      action("close", s.asking === "close" ? "그냥 닫기" : "닫기", 128 + GAP, 309, 96, m.requestClose, { ask: s.asking === "close" });
    }
    text("처음 값으로", STRIP.note, dim, 32, 350, "left", 76);
    action("inspect", "게임 보기", 32, 402, 96, m.inspectGame);
    action("link", m.linked ? "PC 연결 중" : "PC 연결", 128 + GAP, 402, 96, m.toggleLink, { size: STRIP.note });
    [["resetTab", "tab", "이 탭", 120, m.resetTab], ["resetAll", "all", "전부", 176 + MOD_CONTROL.row, m.resetAll]].forEach(function (r) {
      action(r[0], s.asking === r[1] ? "한 번 더" : r[2], r[3], 350, 56, r[4], { size: STRIP.note, ask: s.asking === r[1] });
    });

    // ---- 오른쪽 줄 ----
    var rows = [];
    function row(label, draw, opt) { rows.push({ label: label, draw: draw, opt: opt }); }
    function segment(opt, x, cy) {
      visibleValues(opt).forEach(function (v) {
        x = chip(opt.key + ":" + v.value, v.text, x, cy, sameValue(c[opt.key], v.value), function () { m.pick(opt, v); }, { faded: !valueReady(opt, v), swatch: swatchOf(opt, v) });
      });
      return x;
    }
    function words(opt, label) {
      if (opt && opt.ready !== false) row(label || opt.label, function (cy) { return segment(opt, STRIP.value, cy); }, opt);
    }
    function pair(a, b, bLabel, at) {
      row(a.label.replace("글자 ", ""), function (cy) {
        segment(a, STRIP.value, cy);
        text(bLabel, STRIP.size, ink, at, cy);
        return segment(b, at + 74, cy);
      }, a);
    }
    function bar(opt) {
      if (!opt || opt.ready === false) return;
      row(opt.label, function (cy) {
        var x = STRIP.value + 11;
        var w = 330;
        var b = { opt: opt, x: x, y: cy - 17, w: w, h: 34 };
        var it = m.place(opt.key, x - 12, cy - 17, w + 24, 34, null, function (dir) { return m.act(function () { m.step(opt, dir); }); });
        it.main = true;
        if (s.device && s.focus && s.focus.id === opt.key) rect(x - 14, cy + 17, w + 28, 1.5, tone("pair"));
        rect(x, cy - 0.75, w, 1.5, tone("line"));
        b.fill = m.put(root.SALGraphic(0, [0, 0, 1, 3], rgbCol(red, 255)));
        var knob = stripArt(c, "knob");
        b.knob = m.put(stripPicture(knob, 0, 0));
        b.label = makeUiText(" ", STRIP.size, ink);
        m.put(b.label);
        b.show = function () {
          var now = m.draft()[opt.key];
          var at = Math.round(w * (now - opt.min) / (opt.max - opt.min));
          root.SAL_setElementScale(b.fill, Math.max(0.01, at), 1);
          root.SAL_setPosition(b.fill, x, cy - 1.5);
          b.knob.setPosition(x + at - knob.w / 2, cy - knob.h / 2);
          b.label.setText(now + (opt.unit || ""));
          b.label.setPosition(x + w + 24, Math.round(cy - (Number(b.label.textHeight) || STRIP.size) / 2));
        };
        b.show();
        m.bars.push(b);
        return x + w + 76;
      }, opt);
    }
    // 값이 많은 것은 지금 값만 보이고, 누르면 전체 목록이 나와요
    function drawer(opt) {
      if (!opt || opt.ready === false) return;
      row(opt.label, function (cy) {
        var cur = visibleValues(opt).filter(function (v) { return sameValue(v.value, c[opt.key]); })[0];
        var open = function () { m.setList({ key: opt.key }); };
        var x = chip(opt.key, opt.key === "font" && faceIdOf(c) === "engine" ? (c.font === "auto" ? "스킨 따라 · " : "") + engineFontName() : cur ? cur.text : String(c[opt.key]), STRIP.value, cy, false, open, { swatch: cur && swatchOf(opt, cur), strong: true });
        var w = text("고르기", STRIP.size, dim, 817, cy);
        rect(817, cy + 12, Math.ceil(w), 1, dim);
        press(opt.key + ":list", 809, cy - 17, Math.ceil(w) + 16, 34, open);
        return x;
      }, opt);
    }
    function bundles(tabId) {
      var list = SCHEMA.bundles.filter(function (b) { return b.tab === tabId; });
      if (!list.length) return;
      row("한 번에", function (cy) {
        var x = STRIP.value;
        list.forEach(function (b) { x = chip("bundle:" + b.label, b.label.replace("★ ", ""), x, cy, false, function () { m.applyBundle(b); }, { strong: true }); });
        return x;
      });
    }
    var O = OPTION_BY_KEY;

    if (listOpt) drawList(listOpt);
    else if (s.tab === "skin") {
      words(O.paused);
      words(O.shape);
      row("디자인 원작", function (cy) { return STRIP.value + 11 + text(THANKS.maker, STRIP.size, tone("accentText"), STRIP.value + 11, cy); });
      [["담기", "save"], ["불러오기", "load"]].forEach(function (kind) {
        row("내 판 " + kind[0], function (cy) {
          var x = STRIP.value;
          LOOK_SLOTS.forEach(function (slot) {
            var has = Boolean(readLook(c, slot));
            var ask = s.asking === "look" + slot && kind[1] === "save";
            var empty = kind[1] === "load" && !has;
            var width = kind[1] === "save" ? 44 : 82;
            action("look" + slot + ":" + kind[1], slot + (empty ? " 비었어요" : ""), x, cy, width, function (was) {
              if (kind[1] === "save") m.saveLook(slot, was);
              else m.loadLook(slot);
            }, { hot: ask, quiet: empty, main: true, size: empty ? STRIP.note : STRIP.size });
            x += width + GAP;
          });
          return x;
        });
      });
    } else if (s.tab === "text") {
      var tx = 24;
      TEXT_PAGES.forEach(function (title, i) { tx = chip("letters:" + i, title, tx, 262, s.page === i, function () { m.setPage(i); }); });
      if (!s.page) {
        drawer(O.font);
        pair(O.fontWeight, O.fontSize, "크기", 640);
        drawer(O.textColor);
        pair(O.textOutline, O.textShadow, "그림자", 676);
        bar(O.letterSpacing);
        bar(O.textWide);
        bar(O.lineHeight);
        bundles("text");
      } else {
        if (s.page === 2) pair(O.textOutline, O.textShadow, "그림자", 676);
        TEXT_ROWS[s.page].forEach(function (keys) {
          keys.forEach(function (key) {
            if (key !== "textOutline" && key !== "textShadow") (O[key].type === "range" ? bar : words)(O[key]);
          });
        });
      }
    } else if (s.tab === "screen") {
      bar(O.dialogOpacity);
      words(O.sharpText);
    } else if (s.tab === "effect") {
      var sx = 24;
      EFFECT_SUBTABS.forEach(function (st, i) { sx = chip("subtab:" + st.id, st.label, sx, 262, s.page === i, function () { m.setPage(i); }); });
      EFFECT_SUBTABS[s.page].keys.forEach(function (k) { (O[k].type === "range" ? bar : words)(O[k]); });
      if (s.page === 0) bundles("effect");
    } else if (s.tab === "ease") {
      ["qteMult", "cautionHints", "puzzleMoves", "replaceEyes", "cuteAudio"].forEach(function (k) { words(O[k]); });
    }
    rows.forEach(function (r, i) {
      var cy = STRIP.top + i * STRIP.row + 18;
      text(r.label, STRIP.size, ink, STRIP.label, cy, "left", STRIP.value - STRIP.label - 8);
      var end = r.draw(cy);
      var say = r.opt && stripNote(r.opt);
      if (say && end + 12 + guessTextWidth(say, STRIP.note) < STRIP.right) text(say, STRIP.note, tone("accentText"), end + 12, cy);
    });

    function drawList(opt) {
      var all = visibleValues(opt);
      var wide = opt.key === "font" ? 302 : 210;
      var cols = opt.key === "font" ? 2 : 3;
      var step = opt.key === "font" ? (all.length > 10 ? 52 : 64) : 48;
      all.forEach(function (v, i) {
        var x = STRIP.label - 10 + (i % cols) * wide;
        var cy = STRIP.top + Math.floor(i / cols) * step + 18;
        var on = sameValue(c[opt.key], v.value);
        var label = v.value === "engine" ? engineFontName() : v.text;
        chip(opt.key + ":" + v.value, label, x, cy, on, function () { m.pick(opt, v); }, { swatch: swatchOf(opt, v), faded: !valueReady(opt, v), strong: true, tall: opt.key === "font" ? step - 2 : 0, wide: opt.key === "font" ? wide - 24 : 0 }); // 글꼴은 견본을 눌러도 골라져요
        if (opt.key !== "font") return;
        var own = copyCfg(c);
        own.font = v.value;
        own.textWide = 100;
        if (valueReady(opt, v)) drawFontSample(m.put, own, 22, ink, x + 11, cy + 9, 221, 26);
      });
    }

    // 안내 한 줄
    var note = m.note(changed);
    if (!note && s.tab === "text" && s.page === 2) note = outlineNote(c);
    if (!note && s.tab === "text" && s.page === 1) note = "문단 간격은 자동으로 접힌 줄 사이엔 더하지 않아요";
    if (note && m.told()) stripTold(m, kit, note, STRIP.label - 10, STRIP.noteY, STRIP.right - STRIP.label + 10, 26);
    else if (note) {
      var room = STRIP.right - STRIP.label;
      var size = fitFontSize(note, STRIP.note, room, 12); // 긴 도움말은 화면 밖으로 안 나가게 조금 줄이고, 그래도 넘치면 나눠요
      var rows = noteRows(note, size, room);
      rows.forEach(function (row, i) { text(row, size, dim, STRIP.label, STRIP.noteY + (i - (rows.length - 1) / 2) * 16, "left"); });
    }
    m.preview();
  }

  // 되묻는 말 · 결과 · 오류는 별을 단 먹 종이에 적어요. 평소 도움말은 종이 없이 흐린 글자예요
  function stripTold(m, kit, note, x, cy, maxW, h) {
    var probe = makeUiText(note, STRIP.note, kit.tone("text"));
    var w = Math.min(maxW, Math.ceil(Number(probe.textWidth) || guessTextWidth(note, STRIP.note)) + 48);
    var paper = stripArt(m.draft(), "chip-dark");
    if (paper) m.put(stripPaper(paper, x, cy - h / 2, w, h));
    kit.art("knob", x + 4, cy - 13);
    kit.text(note, STRIP.note, kit.tone(m.state().asking ? "accentText" : "text"), x + 32, cy, "left", w - 42);
  }

  // ---- PC 연결 창 --------------------------------------------------------------
  // 이어보기 물음과 같은 바탕 · 쪽지 단추예요. 번호는 PC 창과 한 글자씩 견주게 밝은 종이에 크고 고르게 벌려 적어요
  var LINK = { x: 662, tagY: 26, codeY: 142, pitch: 38, noteY: 292, backY: 462, wide: 460 };

  function renderStripLink(m) {
    var kit = stripKit(m);
    var c = m.draft();
    var tone = kit.tone, text = kit.text;
    var ink = tone("text");
    var dim = tone("muted");
    var status = m.link();
    kit.rect(0, 0, 960, 540, tone("desk"));
    kit.art("ask", 0, 0);
    kit.art("tag", LINK.x - 88, LINK.tagY);
    text("PC 연결", 20, tone("desk"), LINK.x, LINK.tagY + 28, "center");

    function lines(str, size, rgb, cy, step) {
      var all = stripLines(str, size, LINK.wide);
      all.forEach(function (line, i) { text(line, size, rgb, LINK.x, cy + i * step, "center", LINK.wide); });
      return cy + all.length * step;
    }
    var y = 122;
    if (status.label) {
      text("창 번호", STRIP.note, dim, LINK.x, 100, "center");
      var w = LINK.pitch * status.label.length + 28;
      var paper = stripArt(c, "chip");
      if (paper) m.put(stripPaper(paper, LINK.x - w / 2, LINK.codeY - 27, w, 54));
      status.label.split("").forEach(function (ch, i, all) {
        text(ch, 34, tone(paper ? "desk" : "text"), LINK.x + (i - (all.length - 1) / 2) * LINK.pitch, LINK.codeY, "center");
      });
      y = 196;
    } else y = lines("모드 설정 창의 ‘게임에 바로 적용’을\n먼저 열어 주세요.", 20, ink, y, 28) + 8;
    y = lines(status.note || "두 창의 번호가 같을 때만 연결해 주세요.", 18, !status.note ? dim : status.phase === "off" ? tone("accentText") : ink, y, 25) + 4;
    lines("지금 고른 설정만 주고받아요.\n저장과 취소는 PC에서도 할 수 있어요.", STRIP.note, dim, y, 21);

    // 쪽지 하나가 단추 하나예요. 하나뿐이면 가운데에 놓아요
    function slip(id, label, x, top, light, run) {
      var a = stripArt(c, light ? "ask-light" : "ask-dark");
      if (!a) return kit.action(id, label, x + 12, top + 60, 138, run, { hot: light, main: true, name: label });
      m.put(stripPicture(a, x, top));
      text(label, 21, tone(light ? "desk" : "text"), x + a.w / 2, top + a.h / 2 + 4, "center", a.w - 34);
      return kit.press(id, x + 8, top + 9, a.w - 16, a.h - 18, run, true, label);
    }
    kit.action("back", "설정으로", LINK.x - 60, LINK.backY, 120, m.toggleLink, { main: true, name: "설정으로" });
    var ready = status.phase === "confirm";
    if (status.phase !== "off") slip("unlink", "연결 끊기", ready ? 494 : 581, LINK.noteY, false, m.unlink);
    if (ready) slip("confirm", "연결 확인", 670, LINK.noteY + 1, true, m.confirmLink);
    else if (status.phase === "off") slip("connect", "연결 요청", 576, LINK.noteY, true, m.connect);
  }

  // ---- 게임 보기 ----------------------------------------------------------------
  // 게임 화면을 가리지 않게 위쪽에 종이쪽 넷만 얹어요
  function renderStripInspect(m) {
    var kit = stripKit(m);
    var each = 104;
    var x = STRIP.right - each * 3 - GAP * 2;
    stripTold(m, kit, m.message() || "지금 보이는 모습 · 적용하면 저장돼요", 20, 30, x - 20 - GAP, KNOB);
    [["back", "설정으로", m.inspectGame], ["cancel", "변경 취소", m.cancel], ["apply", "적용", m.applyDraft]].forEach(function (b, i) {
      kit.action(b[0], b[1], x + i * (each + GAP), 30, each, b[2], { hot: b[0] === "apply", main: true, name: b[1] });
    });
  }

  function engineFontName() {
    return (MOD_INDEX.engineFont && MOD_INDEX.engineFont.label) || "화면 글꼴";
  }

  function stripNote(opt) {
    if (!hasAsset(opt.needs)) return "재료가 필요해요";
    if (needsRestart(opt, savedCfg)) return "다시 켜면 바뀌어요";
    return "";
  }

  // 아래쪽 견본. 고른 이름표 · 글꼴 · 자간 · 장평 · 줄 간격 · 글자 색으로 실제 대사처럼 적어요
  function previewStrips(add, tab, draft, trigger, prevTyping, openLink) {
    var c = draft.paused ? FACTORY : draft;
    var gfx = function (x, y, w, h, rgb, alpha) { return add(root.SALGraphic(0, [x, y, w, h], rgbCol(rgb, alpha == null ? 255 : alpha))); };
    var X = STRIP.stageX;
    var Y = STRIP.stageY;
    var W = 960 - X;
    var H = 540 - Y;
    var tone = function (role) { return shapeColor(draft, role); };
    var box = { x: X, y: Y, w: W, h: H, tab: tab, draft: c, add: function (n) { add(n); return n; } };
    if (tab !== "skin" && (c.dialogOpacity < 100 || c.desat > 0)) { // 진하기와 배경 채도를 견줄 수 있게 어두운 벽을 비춰요
      drawStageBackdrop(box, X, Y, W, H, c.desat, true);
      gfx(X, Y, W, H, tone("desk"), Math.round(2.35 * c.dialogOpacity));
    }
    var name = tab === "skin" ? THANKS.name : "서봉 편집장";
    var tag = stripArt(draft, "tag");
    if (tag && tab !== "ease") add(stripPicture(tag, 299, 368));
    var who = makeUiText(name, 18, tone("desk"));
    if (tab === "ease") who.setText(" ");
    who.setPosition(Math.round(380 - (Number(who.textWidth) || 80) / 2), Math.round(396 - (Number(who.textHeight) || 18) / 2));
    add(who);

    var rgb = dialogRgb(c) || tone("text");
    var size = GAME_CELL; // 견본 함수가 꼴의 글자 크기로 바꿔 적어요
    var gap = Math.min(44, Math.max(26, Math.round(textLookOf(c).line * c.lineHeight / FONT_LINE_STEP)));
    var paragraphs = [];
    var xText = STRIP.textX + c.dialogInset, edge = 930 - c.dialogInset;
    var rows = planPreviewRows(PREVIEW_SHORT_LINES, size, previewSpacing(c), edge - xText, 3, c, paragraphs);
    var glyphH = Math.ceil(sampleLook(c, size, 0, false).size);
    var available = Math.floor((534 - STRIP.textY - glyphH) / Math.max(1, rows.length - 1));
    gap = Math.max(glyphH + 1, Math.min(gap, available));
    var extra = Math.min(c.paragraphGap, Math.max(0, available - gap));
    var cells = [];
    if (tab !== "ease" && tab !== "skin") rows.forEach(function (r, i) {
      var y = STRIP.textY + i * gap + paragraphs[i] * extra;
      if (y + glyphH <= 534) cells = cells.concat(drawSampleLine(box, r, xText, y, rgb, size, edge));
    });

    if (tab === "skin") {
      // 고마움 글은 견본이 아니라서 고른 글꼴 · 자간 · 장평을 안 따라요. 늘 두 줄이라 아래 주소와 안 겹쳐요
      THANKS.lines.forEach(function (text, i) {
        var thanks = null;
        for (var px = 23; px >= STRIP.note; px--) {
          thanks = makeUiText(text, px, tone("text"));
          if ((Number(thanks.textWidth) || 0) <= 930 - STRIP.textX) break;
        }
        thanks.setPosition(STRIP.textX, STRIP.textY + i * STRIP.line);
        add(thanks);
      });
      var x = STRIP.textX;
      THANKS.links.forEach(function (url, i) {
        var lbl = makeUiText(url.replace("https://", ""), 16, tone("accentText"));
        var w = Number(lbl.textWidth) || 200;
        var link = new root.OContainer(Math.ceil(w), 26);
        link.setPosition(x, 506);
        link.addChild(root.SALGraphic(0, [0, 0, Math.ceil(w), 26], rgbCol(tone("desk"), 2)));
        lbl.setPosition(0, 2);
        link.addChild(lbl);
        link.addChild(root.SALGraphic(0, [0, 23, Math.ceil(w), 1], rgbCol(tone("accentText"), 255)));
        link._touqiLabel = "thanks:" + i;
        openLink(link, i, url, x, 506, Math.ceil(w), 26);
        add(link);
        x += Math.ceil(w) + 28;
      });
    }
    if (tab === "ease") {
      var pick = stripArt(draft, "pick-1");
      if (pick) add(stripPicture(pick, 440, 420));
      var say = makeUiText("문을 연다", 20, tone("text"));
      say.setPosition(498, 440);
      add(say);
      if (c.cautionHints) {
        var warn = makeUiText("[신중]", STRIP.size, readableOn(tone("pair"), tone("paper"), 4.5));
        warn.setPosition(862, 442);
        add(warn);
      }
      var long = c.qteMult === 0 ? 1 : c.qteMult / 3;
      gfx(498, 492, 410, 1.5, tone("line"));
      gfx(498, 491, Math.round(410 * long), 3, tone("accent"));
      var time = makeUiText((c.qteMult === 0 ? "시간 제한 없음" : "고를 시간 " + c.qteMult + "배") + "   ·   퍼즐 " + (c.puzzleMoves ? 9 : 5) + "번", STRIP.note, tone("muted"));
      time.setPosition(498, 504);
      add(time);
    }
    if (tab === "effect") {
      var speed = FX_SPEED[c.textSpeed];
      if (!speed || speed.type !== 1) {
        typing = { cells: cells, speed: c.textSpeed, at: prevTyping && prevTyping.speed === c.textSpeed ? prevTyping.at : 0, rate: !speed ? 1 : speed.gap ? 1 / (speed.gap + 1) : 1 + speed.extra };
        showPreviewLetters();
      }
      if (c.effectCalm !== "zero") for (var ly = Y + 2; ly < 540; ly += 6) gfx(X, ly, W, 1, [0, 0, 0], c.effectCalm === "soft" ? 30 : 64);
      if (c.flashCalm !== "zero") {
        var flash = c.flashCalm === "soft" ? paletteOf(c.theme).flash.split(",").map(Number) : FLASH_ORIGINAL;
        gfx(X, Y, W, H, flash, Math.round((c.flashCalm === "soft" ? 16 : 28) * (1 - (Number(c.flashLimit) || 0) / 100)));
      }
      var amp = c.reduceMotion || c.shakeCalm === "zero" ? 0 : c.shakeCalm === "soft" ? 2 : 6;
      var fade = c.menuMotion === "slow" ? 27 : c.menuMotion === "soft" ? 12 : 0;
      var letters = [];
      cells.forEach(function (cell) { cell.forEach(function (n) { letters.push({ node: n, kind: "text", x: n.x, y: n.y }); }); });
      if (trigger && trigger.kind === "shake" && amp) previewAnim = { shake: { nodes: letters, amp: amp, frame: 0, total: 30 }, menu: null, loop: null };
      if (trigger && trigger.kind === "menu" && fade) {
        previewAnim = { shake: null, menu: { nodes: letters.map(function (l) { return l.node; }), frame: 0, total: fade }, loop: null };
      }
    }
    SKIN_VEILS.forEach(function (veil) {
      var pct = skinVeilPercent(veil.key, c);
      if (pct > 0 && tab !== "skin") gfx(X, Y, W, H, veil.rgb, Math.round(pct * 2.55));
    });
  }

  // ---- 설정 화면의 「모드 설정」 띠 -----------------------------------------------
  function makeStripEntry(c, onClick) {
    var a = stripArt(c, "entry");
    if (!a) return null;
    var btn = new root.OContainer(a.w, a.h);
    btn.setPosition(STRIP.entryX, 0);
    btn.addChild(stripPicture(a, 0, 0));
    btn._touqiLabel = "모드 설정";
    btn._touqiClick = function () {
      playUiClickSE();
      onClick();
    };
    if (typeof root.SAL_addClick === "function") root.SAL_addClick(btn.element, btn._touqiClick);
    return btn;
  }

  // 설정 화면의 소리 막대 끝에 붙는 작은 별. 막대가 움직이면 따라가요
  onTick(function (c) {
    var box = root.tv && root.tv.scene && root.tv.scene.container;
    if (!box || !Array.isArray(box.childList) || !isLiveNode(box)) return;
    box.childList.forEach(function (bar) {
      if (!bar || !/^cmd(BGM|SE|Voice)$/.test(bar.tag) || !(bar.max > 0) || !(bar.width > 0)) return;
      var art = stripArt(c, "knob");
      var star = bar._touqiStar;
      if (!art) {
        if (star && isLiveNode(star)) star.setVisible(false);
        return;
      }
      var x = Math.round(bar.x + bar.width * Math.max(0, Math.min(1, bar.value / bar.max)) - art.w / 2);
      if (star && star.x === x) return;
      if (!star) {
        star = bar._touqiStar = stripPicture(art, x, bar.y + 18 - art.h / 2);
        if (typeof star.setMouseEnable === "function") star.setMouseEnable(false); // 별을 잡아도 막대가 끌려요
        box.addChild(star);
      }
      star.setVisible(true);
      star.setPosition(x, bar.y + 18 - art.h / 2);
    });
  });

  // ---- 대화방 ----------------------------------------------------------------
  // 말풍선을 꼴이 그렸으면 엔진이 늘 검게 적는 글과 회색 이름을 그 종이에서 읽히는 색으로 적어요
  function bubbleOurs(item) {
    var shape = shapeOf(cfg);
    var bg = item.charactorData && item.charactorData.bgPath;
    return Boolean(shape && bg && hasOwn(shape.files, normLogicalPath("Graphics/UI/" + bg)));
  }

  // 내가 한 말(오른쪽에 붙는 말풍선)은 밝은 종이예요
  function ownBubble(item) {
    var mine = item.charactorData && Number(item.charactorData.layoutType) === 3 && bubbleOurs(item) && Number(item.chatItem && item.chatItem.type) !== 2;
    return mine ? stripArt(cfg, "bubble-own") : null;
  }

  if (HAS_SHAPES && typeof root.CChatItem === "function") {
    var BubbleOrigItem = root.CChatItem;
    root.CChatItem = function () {
      BubbleOrigItem.apply(this, arguments);
      var item = this;
      var inkOf = item.getContentColor;
      var nameOf = item.setName;
      if (typeof inkOf === "function") {
        item.getContentColor = function () {
          return bubbleOurs(item) ? rgbCol(shapeColor(cfg, ownBubble(item) ? "desk" : "text"), 255) : inkOf.apply(item, arguments);
        };
      }
      var paperOf = item.setContentBg;
      if (typeof paperOf === "function") {
        item.setContentBg = function () {
          var res = paperOf.apply(item, arguments);
          var paper = ownBubble(item);
          var c = item.charactorData;
          if (paper && item.image && item.info && item.info.content) {
            item.image.setUrl(paper.path);
            item.image.setSizeGrid([c.bgLeftW, c.bgRightW, c.bgTopH, c.bgBottomH], item.info.content.W, item.info.content.H);
          }
          return res;
        };
      }
      if (typeof nameOf === "function") {
        item.setName = function () {
          var res = nameOf.apply(item, arguments);
          if (item.name && bubbleOurs(item)) paintingFramed(function () { item.name.setColor(rgbCol(shapeColor(cfg, "muted"), 255)); });
          return res;
        };
      }
    };
    root.CChatItem.prototype = BubbleOrigItem.prototype;
  }

  // ---- 이어보기 물음 ------------------------------------------------------------
  // 엔진의 흰 알림 창 대신 큰 별과 먹 쪽지 단추 둘로 물어요. 누르면 하는 일은 엔진 것 그대로예요
  if (HAS_SHAPES && typeof root.SInGameConfirm === "function") {
    var StripOrigConfirm = root.SInGameConfirm;
    var stripAnswer = null;
    onTick(function () {
      var run = stripAnswer;
      stripAnswer = null;
      if (run) run();
    });
    root.SInGameConfirm = function (message, left, right) {
      StripOrigConfirm.apply(this, arguments);
      var ask = this;
      var init = ask.init;
      ask.init = function () {
        if (!stripsOn(cfg)) return init.apply(ask, arguments);
        var tone = function (role) { return shapeColor(cfg, role); };
        var page = stripArt(cfg, "ask");
        var ground = page && stripPicture(page, 0, 0);
        ask.addChild(ground || root.SALGraphic(0, [0, 0, 960, 540], rgbCol(tone("desk"), 255)));
        if (ground) dropIn(ask, ground, "ask");
        stripLines(message, 25, 400).forEach(function (line, i, all) {
          var say = makeUiText(line, 25, tone("text"));
          say.setPosition(Math.round(662 - (Number(say.textWidth) || guessTextWidth(line, 25)) / 2), Math.round(204 + 34 * (i - (all.length - 1))));
          ask.addChild(say);
        });
        var row = [[left, ask.callback1, false], [right, ask.callback2, true]].filter(function (r) { return r[0]; });
        row.forEach(function (r, i) {
          var art = stripArt(cfg, r[2] || row.length === 1 ? "ask-light" : "ask-dark");
          var w = art ? art.w : 162;
          var h = art ? art.h : 118;
          var btn = new root.OContainer(w, h);
          btn.setPosition(row.length === 1 ? 580 : i ? 670 : 494, row.length === 1 || i ? 282 : 273);
          if (art) btn.addChild(stripPicture(art, 0, 0));
          var lbl = makeUiText(r[0], 21, tone(r[2] || row.length === 1 ? "desk" : "text"));
          lbl.setPosition(Math.round((w - (Number(lbl.textWidth) || guessTextWidth(r[0], 21))) / 2), Math.round((h - (Number(lbl.textHeight) || 21)) / 2) + 4);
          btn.addChild(lbl);
          btn._touqiLabel = r[0];
          btn._touqiClick = function () {
            if (stripAnswer) return;
            playUiClickSE();
            // 누름을 처리하는 도중에 화면을 없애면 엔진이 멈출 때가 있어서, 다음 장면에서 해요
            stripAnswer = function () {
              if (r[1]) r[1]();
              ask.dispose();
            };
          };
          root.SAL_addClick(btn.element, btn._touqiClick);
          ask.addChild(btn);
        });
        return undefined;
      };
    };
    root.SInGameConfirm.prototype = StripOrigConfirm.prototype;
  }
