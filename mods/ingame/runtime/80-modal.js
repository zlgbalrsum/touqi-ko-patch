  // =========================================================================
  // 80. `[모드 설정]` 창 — 탭 다섯 · 견본 · 적용 · 처음 값으로
  //   줄은 options/*.json 에서 저절로 나와요. 여기에 항목 이름을 적지 않아요
  // =========================================================================
  var MODAL = { w: 900, h: 500, rows: 5, rowTop: 106, rowStep: 56, btnH: 48, labelX: 24, ctrlX: 204, ctrlW: 380, sideX: 602, sideW: 274 };
  var NEED_FILES = "모드-설정.bat 을 한 번 열면 켜져요";
  var SAFE_NOTE = "켜지다 두 번 멈춰서 모드를 쉬게 했어요. 적용을 누르면 다시 켜져요";
  var lastTab = "skin";

  function visibleValues(opt) {
    if (opt.type === "bool") return [{ value: true, text: "켜짐" }, { value: false, text: "꺼짐" }];
    return (opt.values || []).filter(function (v) { return v.ready !== false; });
  }

  function valueReady(opt, v) {
    if (sameValue(v.value, opt["default"])) return true; // 처음 값은 언제나 고를 수 있어요
    return hasAsset(opt.needs) && hasAsset(v.needs);
  }

  function rowsOfTab(tabId) {
    var rows = OPTIONS.filter(function (o) { return o.tab === tabId && o.ready !== false; })
      .map(function (o) { return { opt: o }; });
    var bundles = SCHEMA.bundles.filter(function (b) { return b.tab === tabId; });
    if (bundles.length) rows.push({ bundles: bundles });
    return rows;
  }

  function openModModal(sysInst) {
    try {
      if (!sysInst || typeof root.OContainer !== "function" || typeof root.OText !== "function") return null;
      if (sysInst._touqiModal) sysInst._touqiCloseModal();

      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
      var mx = Math.floor((gw - MODAL.w) / 2);
      var my = Math.floor((gh - MODAL.h) / 2);

      var draft = cloneObj(savedCfg);
      var tab = lastTab;
      var page = 0;
      var askAll = false; // 「전부 처음 값으로」 는 한 번 더 물어봐요
      var message = safeMode ? SAFE_NOTE : "";

      var overlay = new root.OContainer(gw, gh);
      overlay.setPosition(typeof root.gGameX === "number" ? root.gGameX : 0, 0);
      if (typeof overlay.setBlockTouch === "function") overlay.setBlockTouch(true);
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, overlay.element, 6200);
      }

      function closeModal() {
        try {
          if (sysInst._touqiModal === overlay) sysInst._touqiModal = null;
          if (activeModModal === overlay) activeModModal = null;
          overlay.dispose();
        } catch (_e) {}
      }

      function act(fn) {
        return function () {
          var wasAsking = askAll;
          askAll = false;
          message = "";
          fn(wasAsking);
          render();
        };
      }

      function commit(next, done) {
        var ok = commitCfg(next, sysInst);
        var wait = OPTIONS.some(function (o) { return needsRestart(o, savedCfg); });
        message = !ok ? "저장하지 못했어요. 이번에 켠 동안만 먹어요" : wait ? done + ". 일부는 게임을 다시 켜면 바뀌어요" : done;
      }

      function render() {
        try {
          overlay.clearChildren();
          var pal = paletteOf(draft.theme).modal;
          var graphic = typeof root.SALGraphic === "function";

          function put(node) { overlay.addChild(node); }
          function shape(kind, x, y, w, h, r, rgb) {
            if (graphic) put(root.SALGraphic(kind, kind === 4 ? [mx + x, my + y, w, h, r] : [mx + x, my + y, w, h], rgbCol(rgb, 255)));
          }
          function text(str, size, rgb, x, y) {
            var lbl = makeUiText(str, size, rgb);
            lbl.setPosition(mx + x, my + y);
            put(lbl);
          }
          function button(label, x, y, w, h, size, on, faded, onClick) {
            put(makeRoundButton(mx + x, my + y, w, h, 9, label, size,
              on ? pal.pillActiveBg : pal.pillBg, on ? pal.pillActiveBorder : pal.pillBorder,
              on ? pal.pillActiveText : faded ? pal.muted : pal.text, act(onClick)));
          }

          if (graphic) put(root.SALGraphic(0, [0, 0, gw, gh], makeSALColor(0, 0, 0, 160)));
          shape(4, 0, 0, MODAL.w, MODAL.h, 16, pal.border);
          shape(4, 3, 3, MODAL.w - 6, MODAL.h - 6, 14, pal.panelBg);
          shape(4, 3, 3, MODAL.w - 6, 44, 14, pal.headerBg);
          text("모드 설정", 20, pal.text, 24, 13);
          if (savedCfg.paused || safeMode) text("모드 쉬는 중", 15, pal.muted, 130, 17);
          put(makeRoundButton(mx + MODAL.w - 96, my + 6, 84, 38, 8, "닫기", 16, pal.btnBg, pal.btnBorder, pal.btnText, closeModal));

          var tabW = 164;
          SCHEMA.tabs.forEach(function (t, i) {
            button(t.label, 24 + i * (tabW + 8), 52, tabW, 46, 17, t.id === tab, false, function () {
              tab = lastTab = sysInst._touqiModalTab = t.id;
              page = 0;
            });
          });

          var rows = rowsOfTab(tab);
          var pages = Math.max(1, Math.ceil(rows.length / MODAL.rows));
          page = Math.min(page, pages - 1);
          if (!rows.length) text("아직 준비하고 있어요", 17, pal.muted, MODAL.labelX, MODAL.rowTop + 14);
          rows.slice(page * MODAL.rows, (page + 1) * MODAL.rows).forEach(function (row, i) {
            var y = MODAL.rowTop + i * MODAL.rowStep;
            if (row.bundles) renderBundles(row.bundles, y);
            else renderOption(row.opt, y);
          });

          function renderBundles(bundles, y) {
            var w = Math.floor((MODAL.ctrlX + MODAL.ctrlW - MODAL.labelX - 8 * (bundles.length - 1)) / bundles.length);
            bundles.forEach(function (b, i) {
              button(b.label, MODAL.labelX + i * (w + 8), y, w, MODAL.btnH, 16, false, false, function () {
                var missing = false;
                for (var k in b.set) {
                  if (!hasOwn(b.set, k)) continue;
                  var o = OPTION_BY_KEY[k];
                  if (valueReady(o, { value: b.set[k] })) draft[k] = b.set[k];
                  else missing = true;
                }
                if (missing) message = NEED_FILES;
              });
            });
          }

          function renderOption(opt, y) {
            var values = visibleValues(opt);
            var sub = opt.apply === "restart" ? "다시 켜면 적용" : opt.apply === "next" ? "다음 장면부터" : "";
            if (!hasAsset(opt.needs)) sub = "아직 재료가 없어요";
            if (needsRestart(opt, savedCfg)) sub = "게임을 다시 켜 주세요";
            text(opt.label, fitFontSize(opt.label, 17, MODAL.ctrlX - MODAL.labelX - 8), pal.text, MODAL.labelX, y + (sub ? 5 : 14));
            if (sub) text(sub, 13, pal.muted, MODAL.labelX, y + 28);

            function pick(v) {
              if (!valueReady(opt, v)) message = NEED_FILES;
              else {
                draft[opt.key] = v.value;
                if (opt.help) message = opt.help;
              }
            }

            if (opt.type !== "range" && values.length <= 4) {
              var w = Math.floor((MODAL.ctrlW - 6 * (values.length - 1)) / values.length);
              values.forEach(function (v, i) {
                button(v.text, MODAL.ctrlX + i * (w + 6), y, w, MODAL.btnH, 16, sameValue(draft[opt.key], v.value), !valueReady(opt, v),
                  function () { pick(v); });
              });
              return;
            }

            // 고를 것이 많거나 숫자면 ◀ 지금 값 ▶
            var side = 60;
            var midW = MODAL.ctrlW - side * 2 - 12;
            var midX = MODAL.ctrlX + side + 6;
            function step(dir) {
              if (opt.type === "range") {
                draft[opt.key] = coerceValue(opt, draft[opt.key] + dir * opt.step);
                if (opt.help) message = opt.help;
                return;
              }
              var usable = values.filter(function (v) { return valueReady(opt, v); });
              var at = usable.map(function (v) { return v.value; }).indexOf(draft[opt.key]);
              if (usable.length < values.length) message = NEED_FILES;
              pick(usable[(at + dir + usable.length) % usable.length]);
            }
            button("◀", MODAL.ctrlX, y, side, MODAL.btnH, 18, false, false, function () { step(-1); });
            button("▶", MODAL.ctrlX + MODAL.ctrlW - side, y, side, MODAL.btnH, 18, false, false, function () { step(1); });
            shape(4, midX, y, midW, MODAL.btnH, 9, pal.pillBorder);
            shape(4, midX + 2, y + 2, midW - 4, MODAL.btnH - 4, 7, pal.pillBg);
            var now = draft[opt.key];
            var label = String(now) + (opt.unit || "");
            if (opt.type === "range") {
              var ratio = (now - opt.min) / (opt.max - opt.min);
              shape(0, midX + 16, y + 35, midW - 32, 4, 0, pal.divider);
              if (ratio > 0) shape(0, midX + 16, y + 35, Math.round((midW - 32) * ratio), 4, 0, pal.pillActiveBg);
            } else {
              var cur = (opt.values || []).filter(function (v) { return v.value === now; })[0];
              label = cur ? cur.text : label;
            }
            text(label, 17, pal.text, midX + Math.round((midW - guessTextWidth(label, 17)) / 2), y + (opt.type === "range" ? 8 : 14));
          }

          renderPreview(overlay, mx + MODAL.sideX, my + MODAL.rowTop, MODAL.sideW, MODAL.rowStep * MODAL.rows - 8, tab, draft);

          var note = message;
          SCHEMA.tabs.forEach(function (t) { if (!note && t.id === tab && t.note) note = t.note; });
          if (note) text(note, 14, pal.muted, MODAL.labelX, 402);
          if (pages > 1) {
            button("◀", MODAL.w - 226, 390, 60, 44, 18, false, false, function () { page = (page + pages - 1) % pages; });
            text((page + 1) + " / " + pages, 16, pal.text, MODAL.w - 148, 402);
            button("▶", MODAL.w - 84, 390, 60, 44, 18, false, false, function () { page = (page + 1) % pages; });
          }

          button("이 탭 처음 값으로", 24, 442, 176, MODAL.btnH, 16, false, false, function () {
            // 저장은 이 탭만 해요. 다른 탭에서 고르다 만 것은 저장하지 않고 그대로 둬요
            draft = resetInto(draft, tab);
            commit(resetInto(savedCfg, tab), "이 탭을 처음 값으로 돌렸어요");
          });
          button(askAll ? "한 번 더 누르면 돌아가요" : "전부 처음 값으로", 208, 442, 206, MODAL.btnH, 16, askAll, false, function (asking) {
            if (!asking) {
              askAll = true;
              return;
            }
            draft = resetInto(savedCfg);
            commit(draft, "전부 처음 값으로 돌렸어요");
          });
          put(makeRoundButton(mx + MODAL.w - 224, my + 442, 200, MODAL.btnH, 10, "적용", 19,
            pal.primaryBg, pal.primaryBorder, pal.primaryText, act(function () {
              commit(draft, "적용했어요");
              draft = cloneObj(savedCfg);
            })));
          sysInst._touqiModalDraft = draft;
        } catch (err) {
          if (hookErrors.length < 20) hookErrors.push("modal: " + String((err && err.message) || err));
        }
      }

      activeModModal = overlay;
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
      return null;
    }
  }
