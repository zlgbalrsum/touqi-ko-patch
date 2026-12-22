  // =========================================================================
  // 80. `[모드 설정]` 창 — 탭 다섯 · 견본 · 내 판 · 적용 · 처음 값으로
  //   줄은 options/*.json 에서 저절로 나와요. 여기에는 넓게 펼칠 항목 이름(TILES)만 적어요.
  //   마우스 · 터치는 단추와 막대 끌기 · 옆으로 쓸기, 키보드 · 패드 · 휠은 65-input.js 를 거쳐 와요
  // =========================================================================
  var MODAL = { w: 900, h: 500, rows: 5, rowTop: 106, rowStep: 56, btnH: 48, labelX: 24, ctrlX: 204, ctrlW: 380, sideX: 602, sideW: 274 };
  var NEED_FILES = "모드-설정.bat 을 한 번 열면 켜져요";
  var SAFE_NOTE = "켜지다 두 번 멈춰서 모드를 쉬게 했어요. 적용을 누르면 다시 켜져요";
  var TILES = { theme: 4, font: 3 }; // 다 펼쳐 보일 항목과 한 줄에 놓을 수
  var LIST_COLS = 3;
  var LIST_ROWS = 4;
  var SWIPE_MIN = 120;
  var HINTS = {
    key: ["방향키 옮기기 · Enter 고르기", "Q E 탭 · PgUp PgDn 쪽 · Esc 닫기"],
    pad: ["A 고르기 · B 닫기", "LB RB 탭 · X 적용"]
  };
  var lastTab = "skin";

  function visibleValues(opt) {
    if (opt.type === "bool") return [{ value: true, text: "켜짐" }, { value: false, text: "꺼짐" }];
    return (opt.values || []).filter(function (v) { return v.ready !== false; });
  }

  function valueReady(opt, v) {
    if (sameValue(v.value, opt["default"])) return true; // 처음 값은 언제나 고를 수 있어요
    return hasAsset(opt.needs) && hasAsset(v.needs);
  }

  // 단추로 다 펼칠 때 한 줄에 놓을 수. 0 이면 ◀ ▶ 로 골라요
  function columnsOf(opt) {
    if (opt.type === "range") return 0;
    var n = visibleValues(opt).length;
    return n <= 4 ? n : hasOwn(TILES, opt.key) ? TILES[opt.key] : 0;
  }

  // 한 탭의 줄. span 은 차지하는 줄 수예요
  function rowsOfTab(tabId) {
    var rows = OPTIONS.filter(function (o) { return o.tab === tabId && o.ready !== false && o.type !== "parts"; })
      .map(function (o) {
        var cols = columnsOf(o);
        return { opt: o, span: cols ? Math.ceil(visibleValues(o).length / cols) : 1 };
      });
    if (tabId === "skin") rows.push({ looks: LOOK_SLOTS, span: LOOK_SLOTS.length });
    var bundles = SCHEMA.bundles.filter(function (b) { return b.tab === tabId; });
    if (bundles.length) rows.push({ bundles: bundles, span: 1 });
    return rows;
  }

  function pagesOfTab(tabId) {
    var pages = [[]];
    var used = 0;
    rowsOfTab(tabId).forEach(function (row) {
      if (used && used + row.span > MODAL.rows) {
        pages.push([]);
        used = 0;
      }
      row.at = used;
      used += row.span;
      pages[pages.length - 1].push(row);
    });
    return pages;
  }

  // 고르는 단추에 깔 색 띠. 스킨은 대화 창 · 강조 · 글자, 글자 색은 그 색이에요
  function chipsOf(opt, v) {
    if (opt.key === "textColor") {
      return hasOwn(TEXT_COLORS, v.value) ? [TEXT_COLORS[v.value]] : null;
    }
    if ((opt.key !== "theme" && opt.key.indexOf("part") !== 0) || !hasOwn(PALETTES, v.value)) return null;
    var pal = PALETTES[v.value];
    var dialog = dialogColors(pal);
    return [dialog.bg, pal.colors.accentText || pal.modal.pillActiveBg, dialog.fg];
  }

  // 방향키로 갈 곳: 그쪽에 있는 것 가운데 가장 가깝고 덜 비낀 것
  function nearestItem(items, from, dir) {
    var best = null;
    var bestCost = Infinity;
    var flat = dir === "left" || dir === "right";
    var sign = dir === "right" || dir === "down" ? 1 : -1;
    items.forEach(function (it) {
      if (it === from) return;
      var ahead = flat
        ? sign > 0 ? it.x - (from.x + from.w) : from.x - (it.x + it.w)
        : sign > 0 ? it.y - (from.y + from.h) : from.y - (it.y + it.h);
      if (ahead < -2) return;
      var gap = flat
        ? Math.max(0, it.y - (from.y + from.h), from.y - (it.y + it.h))
        : Math.max(0, it.x - (from.x + from.w), from.x - (it.x + it.w));
      var off = flat ? Math.abs(it.y + it.h / 2 - from.y - from.h / 2) : Math.abs(it.x + it.w / 2 - from.x - from.w / 2);
      if (flat && gap > 0) return; // 옆으로는 같은 줄만
      var cost = ahead + gap * 3 + off * 0.2;
      if (cost < bestCost) {
        bestCost = cost;
        best = it;
      }
    });
    return best;
  }

  function openModModal(sysInst) {
    var cleanup = null;
    try {
      if (!sysInst || typeof root.OContainer !== "function" || typeof root.OText !== "function") return null;
      if (sysInst._touqiModal) sysInst._touqiCloseModal();

      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
      var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
      var mx = Math.floor((gw - MODAL.w) / 2);
      var my = Math.floor((gh - MODAL.h) / 2);

      var draft = cloneObj(savedCfg);
      var tab = lastTab;
      var page = 0;
      var list = null; // 전체 목록을 펼친 항목 { key, page }
      var asking = ""; // 한 번 더 물어보는 단추 이름표
      var message = safeMode ? SAFE_NOTE : "";
      var device = ""; // 마지막에 쓴 기기. 키보드 · 패드면 고른 자리에 테를 둘러요
      var focus = null; // { id, x, y, w, h }
      var items = []; // 누를 수 있는 것들
      var bars = []; // 끌 수 있는 막대
      var pages = 1;
      var previewNodes = [];
      var drag = null;
      var redraw = false;
      var closed = false;

      var overlay = new root.OContainer(gw, gh);
      overlay.setPosition(gx, 0);
      if (typeof overlay.setBlockTouch === "function") overlay.setBlockTouch(true);
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, overlay.element, 6200);
      }

      cleanup = closeModal;
      function closeModal() {
        if (closed) return;
        closed = true;
        typing = null;
        if (uiPanel === panel) uiPanel = null;
        if (sysInst._touqiModal === overlay) sysInst._touqiModal = null;
        if (activeModModal === overlay) activeModModal = null;
        try {
          if (typeof root.SAL_removeMouseWheel === "function") root.SAL_removeMouseWheel(root.g, uiWheel, null, panel);
        } catch (_e) {}
        try {
          overlay.dispose();
        } catch (_e) {}
      }

      // 누른 뒤에는 물음을 풀고 새로 그려요. fn 은 물어보던 단추 이름표를 받아요
      function act(fn) {
        return function () {
          var was = asking;
          drag = null;
          asking = "";
          message = "";
          fn(was);
          if (!closed) render();
        };
      }

      function commit(next, done) {
        var ok = commitCfg(next, sysInst);
        var wait = OPTIONS.some(function (o) { return needsRestart(o, savedCfg); });
        message = !ok ? "저장하지 못했어요. 이번에 켠 동안만 먹어요" : wait ? done + ". 일부는 게임을 다시 켜면 바뀌어요" : done;
      }

      function applyDraft() {
        commit(draft, "적용했어요");
        draft = cloneObj(savedCfg);
      }

      function changedCount() {
        return OPTIONS.filter(function (o) { return !o.keep && !sameValue(draft[o.key], savedCfg[o.key]); }).length;
      }

      function goTab(id) {
        tab = lastTab = sysInst._touqiModalTab = id;
        page = 0;
        list = null;
        focus = null;
      }

      function turnPage(dir, wrap) {
        var now = list ? list.page : page;
        var next = wrap ? (now + dir + pages) % pages : Math.min(Math.max(now + dir, 0), pages - 1);
        if (list) list.page = next;
        else page = next;
        return next !== now;
      }

      function pick(opt, v) {
        if (!valueReady(opt, v)) {
          message = NEED_FILES;
          return;
        }
        draft[opt.key] = v.value;
        if (opt.help) message = opt.help;
      }

      // ◀ ▶ 한 칸. 못 고르는 값은 건너뛰어요
      function step(opt, dir) {
        if (opt.type === "range") {
          draft[opt.key] = coerceValue(opt, draft[opt.key] + dir * opt.step);
          if (opt.help) message = opt.help;
          return;
        }
        var values = visibleValues(opt);
        var usable = values.filter(function (v) { return valueReady(opt, v); });
        var at = usable.map(function (v) { return v.value; }).indexOf(draft[opt.key]);
        if (at < 0) at = dir > 0 ? -1 : 0;
        pick(opt, usable[(at + dir + usable.length) % usable.length]);
        if (usable.length < values.length) message = NEED_FILES;
      }

      function drawPreview() {
        typing = null;
        previewNodes.forEach(function (node) { overlay.removeChild(node); });
        previewNodes = [];
        renderPreview(function (node) {
          overlay.addChild(node);
          previewNodes.push(node);
        }, mx + MODAL.sideX, my + MODAL.rowTop, MODAL.sideW, MODAL.rowStep * MODAL.rows - 8, tab, draft);
      }

      function render() {
        try {
          typing = null;
          previewNodes = [];
          overlay.clearChildren();
          items = [];
          bars = [];
          var pal = paletteOf(draft.theme).modal;
          var graphic = typeof root.SALGraphic === "function";

          function put(node) {
            overlay.addChild(node);
            return node;
          }
          function shape(kind, x, y, w, h, r, rgb) {
            return graphic ? put(root.SALGraphic(kind, kind === 4 ? [mx + x, my + y, w, h, r] : [mx + x, my + y, w, h], rgbCol(rgb, 255))) : null;
          }
          function text(str, size, rgb, x, y) {
            var lbl = makeUiText(str, size, rgb);
            lbl.setPosition(mx + x, my + y);
            return put(lbl);
          }
          // 방향키로 갈 수 있는 자리를 적고, 지금 자리면 테를 먼저 깔아요
          function place(id, x, y, w, h, run, side) {
            var it = { id: id, x: x, y: y, w: w, h: h, run: run, side: side };
            items.push(it);
            if (device && focus && focus.id === id) shape(4, x - 4, y - 4, w + 8, h + 8, 13, pal.text);
          }
          function button(id, label, x, y, w, h, size, look, onClick, chips) {
            var run = act(onClick);
            place(id, x, y, w, h, run);
            var c = look === "on" ? [pal.pillActiveBg, pal.pillActiveBorder, pal.pillActiveText]
              : look === "main" ? [pal.primaryBg, pal.primaryBorder, pal.primaryText]
              : [pal.pillBg, pal.pillBorder, look === "faded" ? pal.muted : pal.text];
            put(makeRoundButton(mx + x, my + y, w, h, 9, label, size, c[0], c[1], c[2], run, chips ? { chips: chips } : null));
          }
          function valueButton(opt, v, x, y, w) {
            var on = sameValue(draft[opt.key], v.value);
            button(opt.key + ":" + v.value, v.text, x, y, w, MODAL.btnH, 16, on ? "on" : valueReady(opt, v) ? "" : "faded",
              function () { pick(opt, v); }, chipsOf(opt, v));
          }

          if (graphic) put(root.SALGraphic(0, [0, 0, gw, gh], makeSALColor(0, 0, 0, 160)));
          shape(4, 0, 0, MODAL.w, MODAL.h, 16, pal.border);
          shape(4, 3, 3, MODAL.w - 6, MODAL.h - 6, 14, pal.panelBg);
          shape(4, 3, 3, MODAL.w - 6, 44, 14, pal.headerBg);
          text("모드 설정", 20, pal.text, 24, 13);
          if (savedCfg.paused || safeMode) text("모드 쉬는 중", 15, pal.muted, 130, 17);
          place("close", MODAL.w - 116, 4, 104, 44, closeModal);
          put(makeRoundButton(mx + MODAL.w - 116, my + 4, 104, 44, 8, "닫기", 17, pal.btnBg, pal.btnBorder, pal.btnText, closeModal));

          var tabW = 164;
          SCHEMA.tabs.forEach(function (t, i) {
            button("tab:" + t.id, t.label, 24 + i * (tabW + 8), 52, tabW, 46, 17, t.id === tab ? "on" : "", function () { goTab(t.id); });
          });

          if (list) renderList(OPTION_BY_KEY[list.key]);
          else {
            var all = pagesOfTab(tab);
            pages = all.length;
            page = Math.min(page, pages - 1);
            if (!all[0].length) text("아직 준비하고 있어요", 17, pal.muted, MODAL.labelX, MODAL.rowTop + 14);
            all[page].forEach(function (row) {
              var y = MODAL.rowTop + row.at * MODAL.rowStep;
              if (row.bundles) renderBundles(row.bundles, y);
              else if (row.looks) row.looks.forEach(function (s, i) { renderLook(s, y + i * MODAL.rowStep); });
              else renderOption(row.opt, y);
            });
          }

          function rowLabel(label, sub, y) {
            text(label, fitFontSize(label, 17, MODAL.ctrlX - MODAL.labelX - 8), pal.text, MODAL.labelX, y + (sub ? 5 : 14));
            if (sub) text(sub, fitFontSize(sub, 14, MODAL.ctrlX - MODAL.labelX - 8), pal.muted, MODAL.labelX, y + 27);
          }

          function renderBundles(bundles, y) {
            var w = Math.floor((MODAL.ctrlX + MODAL.ctrlW - MODAL.labelX - 8 * (bundles.length - 1)) / bundles.length);
            bundles.forEach(function (b, i) {
              button("bundle:" + b.label, b.label, MODAL.labelX + i * (w + 8), y, w, MODAL.btnH, 16, "", function () {
                var missing = false;
                for (var k in b.set) {
                  if (!hasOwn(b.set, k)) continue;
                  var o = OPTION_BY_KEY[k];
                  var v = (o.values || []).filter(function (x) { return sameValue(x.value, b.set[k]); })[0] || { value: b.set[k] };
                  if (v.ready !== false && valueReady(o, v)) draft[k] = b.set[k];
                  else missing = true;
                }
                if (missing) message = NEED_FILES;
              });
            });
          }

          // 내 판 한 줄. 담기는 바로 저장하고(다른 고르던 것은 빼고), 불러오기는 견본에만 얹어요
          function renderLook(slot, y) {
            var look = readLook(draft, slot);
            var name = "내 판 " + slot;
            var ask = "look" + slot;
            var w = Math.floor((MODAL.ctrlW - 6) / 2);
            rowLabel(name, describeLook(look), y);
            button(ask + ":save", asking === ask ? "덮어쓸까요? 한 번 더" : "지금 모습 담기", MODAL.ctrlX, y, w, MODAL.btnH, 16,
              asking === ask ? "on" : "", function (was) {
                if (look && was !== ask) {
                  asking = ask;
                  return;
                }
                var before = cfg;
                var ok = saveCfgToStorage(withLook(savedCfg, slot, draft));
                if (savedCfg.theme === "mine" + slot) runHook("apply", cfg, before); // 지금 쓰는 판을 고쳐 담았어요
                draft.looks = savedCfg.looks;
                draft["mine" + slot] = savedCfg["mine" + slot];
                message = ok ? name + "에 담았어요" : "저장하지 못했어요. 이번에 켠 동안만 남아요";
              });
            button(ask + ":load", "불러오기", MODAL.ctrlX + w + 6, y, w, MODAL.btnH, 16, look ? "" : "faded", function () {
              if (!look) {
                message = "아직 담아 둔 것이 없어요";
                return;
              }
              var got = loadLook(draft, slot);
              draft = got.draft;
              message = got.missing ? "재료가 없는 것은 빼고 불러왔어요. 적용을 눌러야 먹어요" : name + "을 불러왔어요. 적용을 눌러야 먹어요";
            });
          }

          function renderOption(opt, y) {
            var values = visibleValues(opt);
            var sub = opt.apply === "restart" ? "다시 켜면 적용" : opt.apply === "next" ? "다음 장면부터" : "";
            if (!hasAsset(opt.needs)) sub = "아직 재료가 없어요";
            if (needsRestart(opt, savedCfg)) sub = "게임을 다시 켜 주세요";
            rowLabel(opt.label, sub, y);

            var cols = columnsOf(opt);
            if (cols) {
              var w = Math.floor((MODAL.ctrlW - 6 * (cols - 1)) / cols);
              values.forEach(function (v, i) {
                valueButton(opt, v, MODAL.ctrlX + (i % cols) * (w + 6), y + Math.floor(i / cols) * MODAL.rowStep, w);
              });
              return;
            }

            // 고를 것이 많거나 숫자면 ◀ 지금 값 ▶. 숫자는 막대를 끌고, 고를 것은 가운데를 누르면 다 펼쳐요
            var side = 60;
            var midW = MODAL.ctrlW - side * 2 - 12;
            var midX = MODAL.ctrlX + side + 6;
            var cur = (opt.values || []).filter(function (v) { return v.value === draft[opt.key]; })[0];
            function shift(dir) { return act(function () { step(opt, dir); }); }
            [[-1, "◀", MODAL.ctrlX], [1, "▶", MODAL.ctrlX + MODAL.ctrlW - side]].forEach(function (b) {
              put(makeRoundButton(mx + b[2], my + y, side, MODAL.btnH, 9, b[1], 18, pal.pillBg, pal.pillBorder, pal.text, shift(b[0])));
            });
            if (opt.type !== "range") {
              var open = act(function () { list = { key: opt.key, page: 0 }; });
              place(opt.key, midX, y, midW, MODAL.btnH, open, shift);
              put(makeRoundButton(mx + midX, my + y, midW, MODAL.btnH, 9, cur ? cur.text : String(draft[opt.key]), 17,
                pal.pillBg, pal.pillBorder, pal.text, open, { chips: cur && chipsOf(opt, cur) }));
              return;
            }
            place(opt.key, midX, y, midW, MODAL.btnH, null, shift);
            shape(4, midX, y, midW, MODAL.btnH, 9, pal.pillBorder);
            shape(4, midX + 2, y + 2, midW - 4, MODAL.btnH - 4, 7, pal.pillBg);
            var bar = { opt: opt, x: midX + 16, y: y, w: midW - 32, h: MODAL.btnH };
            shape(0, bar.x, y + 33, bar.w, 6, 0, pal.divider);
            bar.fill = shape(0, bar.x, y + 33, 1, 6, 0, pal.pillActiveBorder);
            bar.knob = shape(0, bar.x, y + 28, 10, 16, 0, pal.pillActiveBorder);
            bar.label = text(" ", 17, pal.text, bar.x, y + 6);
            bar.show = function () {
              var now = draft[opt.key];
              var at = Math.round(bar.w * (now - opt.min) / (opt.max - opt.min));
              var label = String(now) + (opt.unit || "");
              if (bar.fill) {
                root.SAL_resetElement(bar.fill, { type: 0, info: [mx + bar.x, my + y + 33, Math.max(1, at), 6], color: rgbCol(pal.pillActiveBorder, 255) });
                root.SAL_resetElement(bar.knob, { type: 0, info: [mx + bar.x + at - 5, my + y + 28, 10, 16], color: rgbCol(pal.pillActiveBorder, 255) });
              }
              if (typeof bar.label.setText === "function") bar.label.setText(label);
              else bar.label.text = label;
              bar.label.setPosition(mx + midX + Math.round((midW - guessTextWidth(label, 17)) / 2), my + y + 5);
            };
            bar.show();
            bars.push(bar);
          }

          // 전체 목록: 줄 자리에 한 항목의 값을 다 펼쳐요
          function renderList(opt) {
            var values = visibleValues(opt);
            var per = LIST_COLS * LIST_ROWS;
            var w = Math.floor((MODAL.ctrlX + MODAL.ctrlW - MODAL.labelX - 8 * (LIST_COLS - 1)) / LIST_COLS);
            pages = Math.max(1, Math.ceil(values.length / per));
            list.page = Math.min(list.page, pages - 1);
            text(opt.label, 19, pal.text, MODAL.labelX, MODAL.rowTop + 12);
            button("listBack", "돌아가기", MODAL.ctrlX + MODAL.ctrlW - w, MODAL.rowTop, w, MODAL.btnH, 16, "", function () { list = null; });
            values.slice(list.page * per, (list.page + 1) * per).forEach(function (v, i) {
              valueButton(opt, v, MODAL.labelX + (i % LIST_COLS) * (w + 8), MODAL.rowTop + (1 + Math.floor(i / LIST_COLS)) * MODAL.rowStep, w);
            });
          }

          drawPreview();

          var note = message;
          var changed = changedCount();
          if (!note && changed) note = "바꾼 것 " + changed + "가지 · 적용을 눌러야 게임에 먹어요";
          SCHEMA.tabs.forEach(function (t) { if (!note && t.id === tab && t.note) note = t.note; });
          if (note) text(note, fitFontSize(note, 15, MODAL.w - (pages > 1 ? 274 : 48)), pal.muted, MODAL.labelX, 402);
          if (pages > 1) {
            var shownPage = list ? list.page : page;
            button("pagePrev", "◀", MODAL.w - 226, 390, 60, 44, 18, "", function () { turnPage(-1, true); });
            text((shownPage + 1) + " / " + pages, 16, pal.text, MODAL.w - 148, 402);
            button("pageNext", "▶", MODAL.w - 84, 390, 60, 44, 18, "", function () { turnPage(1, true); });
          }

          button("resetTab", "이 탭 처음 값으로", 24, 442, 176, MODAL.btnH, 16, "", function () {
            // 저장은 이 탭만 해요. 다른 탭에서 고르다 만 것은 저장하지 않고 그대로 둬요
            draft = resetInto(draft, tab);
            commit(resetInto(savedCfg, tab), "이 탭을 처음 값으로 돌렸어요");
          });
          button("resetAll", asking === "all" ? "한 번 더 누르면 돌아가요" : "전부 처음 값으로", 208, 442, 206, MODAL.btnH, 16, asking === "all" ? "on" : "", function (was) {
            if (was !== "all") {
              asking = "all";
              return;
            }
            draft = resetInto(savedCfg);
            commit(draft, "전부 처음 값으로 돌렸어요");
          });
          (HINTS[device] || []).forEach(function (line, i) { text(line, fitFontSize(line, 13, 246), pal.muted, 426, 448 + i * 19); });
          button("apply", "적용", MODAL.w - 224, 442, 200, MODAL.btnH, 19, "main", applyDraft);
          sysInst._touqiModalDraft = draft;
        } catch (err) {
          if (hookErrors.length < 20) hookErrors.push("modal: " + String((err && err.message) || err));
        }
      }

      // ---- 키보드 · 패드 · 휠 -------------------------------------------------
      function focused() {
        var hit = items.filter(function (it) { return focus && it.id === focus.id; })[0];
        if (hit || !focus) return hit || null;
        // 있던 단추가 사라졌으면(쪽 · 탭을 넘김) 가장 가까운 것으로
        return items.slice().sort(function (a, b) {
          function far(it) { return Math.abs(it.x + it.w / 2 - focus.x - focus.w / 2) + Math.abs(it.y + it.h / 2 - focus.y - focus.h / 2); }
          return far(a) - far(b);
        })[0];
      }

      function firstItem() {
        return items.filter(function (it) { return it.y >= MODAL.rowTop; })[0] || items[0];
      }

      var panel = {
        device: function (name) {
          if (device !== name) redraw = true;
          device = name;
        },
        act: function (name) {
          var dirs = { up: 1, down: 1, left: 1, right: 1 };
          drag = null;
          if (name === "back") {
            if (!list) return closeModal();
            asking = message = "";
            list = null;
          } else if (name === "apply") act(applyDraft)();
          else if (name === "tabPrev" || name === "tabNext") {
            var ids = SCHEMA.tabs.map(function (t) { return t.id; });
            asking = message = "";
            goTab(ids[(ids.indexOf(tab) + (name === "tabNext" ? 1 : ids.length - 1)) % ids.length]);
          } else if (name === "pagePrev" || name === "pageNext") {
            asking = message = "";
            turnPage(name === "pageNext" ? 1 : -1, true);
          } else if (!focused()) {
            focus = null; // 처음 누른 키는 자리만 보여 줘요
          } else {
            var it = focused();
            focus = it;
            if (name === "ok" && it.run) it.run();
            else if ((name === "left" || name === "right") && it.side) it.side(name === "right" ? 1 : -1)();
            else if (dirs[name]) focus = nearestItem(items, it, name) || it;
          }
          if (closed) return undefined;
          render();
          var seat = focused() || firstItem();
          if (!focus || seat.id !== focus.id) {
            focus = seat;
            render();
          }
          redraw = false;
          return undefined;
        },
        wheel: function (dir) {
          if ((drag && drag.bar) || !turnPage(dir, false)) return;
          asking = message = device = "";
          focus = null;
          redraw = true;
        }
      };

      // ---- 터치 · 마우스 끌기 -------------------------------------------------
      function pointOf(t) { return { x: Number(t && t.x) - gx - mx, y: Number(t && t.y) - my }; }
      function inside(b, p, pad) { return p.x >= b.x - pad && p.x <= b.x + b.w + pad && p.y >= b.y && p.y <= b.y + b.h; }

      function slide(p) {
        var o = drag.bar.opt;
        var ratio = Math.min(1, Math.max(0, (p.x - drag.bar.x) / drag.bar.w));
        var val = coerceValue(o, o.min + ratio * (o.max - o.min));
        if (val === null || val === draft[o.key]) return;
        draft[o.key] = val;
        drag.moved = true;
        drag.bar.show();
      }

      // 끄는 동안에는 손가락 밑의 조각을 없애지 않아요. 막대만 고쳐 그리고, 견본은 다음 장면에 바꿔요
      function onDown(t) {
        var p = pointOf(t);
        if (closed || !(p.x === p.x && p.y === p.y)) return;
        if (device) redraw = true;
        device = "";
        focus = null;
        drag = { from: p, last: p, bar: bars.filter(function (b) { return inside(b, p, 16); })[0] || null };
        if (drag.bar) {
          asking = "";
          message = drag.bar.opt.help || "";
          slide(p);
        }
      }
      function onMove(t) {
        var p = pointOf(t);
        if (closed || !drag || !(p.x === p.x && p.y === p.y)) return;
        drag.last = p;
        if (drag.bar) slide(p);
      }
      function onUp() {
        var d = drag;
        drag = null;
        if (closed || !d) return;
        if (d.bar) {
          redraw = true;
          return;
        }
        var dx = d.last.x - d.from.x;
        if (Math.abs(dx) < SWIPE_MIN || Math.abs(d.last.y - d.from.y) > 70) return;
        if (items.some(function (it) { return inside(it, d.from, 0) && inside(it, d.last, 0); })) return; // 넓은 단추 안에서 흔들린 것
        if (turnPage(dx < 0 ? 1 : -1, false)) {
          asking = message = "";
          redraw = true;
        }
      }
      function onCancel() {
        if (drag && drag.bar) redraw = true;
        drag = null;
      }
      [["SAL_addTouchDown", onDown], ["SAL_addTouchMove", onMove], ["SAL_addTouchUp", onUp], ["SAL_addTouchCancel", onCancel]].forEach(function (pair) {
        if (typeof root[pair[0]] === "function") root[pair[0]](overlay.element, pair[1], null);
      });
      if (typeof root.SAL_mouseWheel === "function") root.SAL_mouseWheel(root.g, uiWheel, null, panel);

      // 누르는 도중에 미뤄 둔 다시 그리기. 매 장면 한 번만 해요
      overlay._touqiTick = function () {
        if (closed) return;
        if (drag && drag.moved) {
          drag.moved = false;
          drawPreview();
        } else if (redraw && !drag) {
          redraw = false;
          render();
        }
      };

      activeModModal = overlay;
      uiPanel = panel;
      sysInst._touqiModal = overlay;
      sysInst._touqiModalTab = tab;
      sysInst._touqiCloseModal = closeModal;
      // 창이 열리면 마스코트 · 화자 그림 · 하트 커서를 바로 숨겨요
      mascotState.visible = false;
      setMascotLayerActive(false);
      if (symbolSprite) setNodeVisible(symbolSprite, false);
      if (cursorSprite) setNodeVisible(cursorSprite, false);
      render();
      return overlay;
    } catch (_e) {
      if (cleanup) cleanup(); // 반쯤 열린 창이 화면을 막아 두지 않게요
      return null;
    }
  }

  onTick(function () {
    if (activeModModal && activeModModal._touqiTick) activeModModal._touqiTick();
  });
