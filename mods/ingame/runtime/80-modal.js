  // =========================================================================
  // 80. `[모드 설정]` 창 — 안 B 「상하 와이드 · 초대형 미리보기형」
  //   - 직각(r=0) · 1px 단선 외곽 1겹 · 슬림 헤더(54px) · 상단 초대형 무대(884x192) · 하단 2열 콤팩트 그리드 · 슬림 푸터(42px)
  //   - 스킨 · 글자 · 화면 · 편의 4탭 1쪽 완결, 색·효과만 2단 소탭(공포·속도 | 밝기·색조)
  //   - 색은 모두 lookOf(00-base.js)와 PALETTES/TEXT_COLORS 원본에서만 받아요(하드코딩 색상 0건)
  // =========================================================================
  var MODAL = {
    w: 920, h: 508, pad: 18,
    headerH: 54,
    stageY: 64, stageH: 192,
    gridY: 264, gridH: 194,
    footerY: 464,
    col1X: 18, colW: 430, colDivX: 460, col2X: 472
  };
  var NEED_FILES = "모드-설정.bat 에서 적용을 한 번 누르면 켜져요";
  var SAFE_NOTE = "켜지다 두 번 멈춰서 모드를 쉬게 했어요. 적용을 누르면 다시 켜져요";
  var SWIPE_MIN = 120;
  var HINTS = {
    key: "방향키 이동 · Enter 선택 · Q/E 탭 · PgUp/PgDn 소탭 · Esc 닫기",
    pad: "십자키 이동 · A 선택 · B 닫기 · LB/RB 탭 · X 적용"
  };
  var SHORT_TEXT_COLOR = {
    auto: "스킨", white: "흰색", warm: "따뜻", paper: "종이", cool: "차갑", pink: "분홍", mint: "민트"
  };
  var EFFECT_SUBTABS = [
    { id: "fx", label: "공포·속도", keys: ["flashCalm", "shakeCalm", "effectCalm", "textSpeed", "menuMotion", "reduceMotion"] },
    { id: "tone", label: "밝기·색조", keys: ["dim", "warm", "desat", "redCalm", "flashLimit", "softDots"] }
  ];
  var lastTab = "skin";

  function visibleValues(opt) {
    if (!opt) return [];
    if (opt.type === "bool") return opt.texts || [{ value: true, text: "켜짐" }, { value: false, text: "꺼짐" }];
    return (opt.values || []).filter(function (v) { return v.ready !== false; });
  }

  function valueReady(opt, v) {
    if (sameValue(v.value, opt["default"])) return true;
    return hasAsset(opt.needs) && hasAsset(v.needs);
  }

  // 왼쪽 4px 색 띠에 넣을 대표 색 하나. 스킨은 대화 창 바탕(또는 강조), 글자 색은 그 색이에요
  function swatchOf(opt, v) {
    if (!opt || !v) return null;
    if (opt.key === "textColor") {
      return hasOwn(TEXT_COLORS, v.value) ? TEXT_COLORS[v.value] : null;
    }
    if ((opt.key !== "theme" && opt.key.indexOf("part") !== 0) || !hasOwn(PALETTES, v.value)) return null;
    var pal = PALETTES[v.value];
    return pal.colors.accentText || pal.modal.primaryBg || dialogColors(pal).bg;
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
      var off = flat ? Math.abs(it.y + it.h / 2 - from.y - from.h / 2) : Math.abs(it.x - from.x);
      if (flat && gap > 4) return;
      var cost = ahead + gap * 3 + off * 0.25;
      if (cost < bestCost) {
        bestCost = cost;
        best = it;
      }
    });
    return best;
  }

  // 「스킨 따라」: 지금 고른 스킨이 밝으면 낮, 어두우면 밤. 모드를 잠깐 끄면 원작(어두움)이 보이니 밤이에요
  function windowTone(draft) {
    if (draft.modalTone !== "auto") return draft.modalTone;
    if (draft.paused) return "night";
    return lumaOf(paletteOf(partPaletteId(draft, "dialog")).modal.panelBg) > 0.5 ? "day" : "night";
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
      var list = null; // 전체 목록을 펼친 항목 { key }
      var asking = "";
      var message = safeMode ? SAFE_NOTE : "";
      var device = "";
      var focus = null;
      var items = [];
      var bars = [];
      var pages = 1;
      var previewNodes = [];
      var previewTrigger = null;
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
        previewAnim = null;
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

      function act(fn) {
        return function () {
          var was = asking;
          drag = null;
          asking = "";
          message = "";
          previewTrigger = null;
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
        previewTrigger = null;
      }

      function turnPage(dir, wrap) {
        if (list || pages <= 1) return false;
        var next = wrap ? (page + dir + pages) % pages : Math.min(Math.max(page + dir, 0), pages - 1);
        if (next === page) return false;
        page = next;
        previewTrigger = null;
        return true;
      }

      function noteTrigger(opt) {
        if (!opt) return;
        if (opt.key === "shakeCalm") previewTrigger = { kind: "shake" };
        else if (opt.key === "menuMotion") previewTrigger = { kind: "menu" };
      }

      function pick(opt, v) {
        if (!opt || !v) return;
        if (!valueReady(opt, v)) {
          message = NEED_FILES;
          return;
        }
        draft[opt.key] = v.value;
        noteTrigger(opt);
        if (opt.help) message = opt.help;
      }

      function toggleBool(opt) {
        if (!opt) return;
        var nextVal = !draft[opt.key];
        var v = { value: nextVal, text: nextVal ? "켜짐" : "꺼짐" };
        pick(opt, v);
      }

      function step(opt, dir) {
        if (!opt) return;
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

      function windowLook() { return lookOf(draft.modalHue, windowTone(draft), paletteOf(draft.theme).modal); }

      function drawPreview() {
        var prevTyping = typing && drag && drag.bar ? { speed: typing.speed, at: typing.at } : null;
        typing = null;
        previewAnim = null;
        previewNodes.forEach(function (node) {
          if (node && typeof node.clearChildren === "function") node.clearChildren();
          overlay.removeChild(node);
        });
        previewNodes = [];
        try {
          renderPreview(function (node) {
            overlay.addChild(node);
            previewNodes.push(node);
          }, mx + MODAL.pad, my + MODAL.stageY, MODAL.w - MODAL.pad * 2, MODAL.stageH, tab, draft, windowLook().colors, previewTrigger, prevTyping);
        } catch (err) {
          typing = null;
          previewAnim = null;
          if (hookErrors.length < 20) hookErrors.push("preview: " + String((err && err.message) || err));
        }
      }

      function optSub(opt, fallback) {
        if (!opt) return fallback || "";
        if (!hasAsset(opt.needs)) return "재료 필요";
        if (needsRestart(opt, savedCfg)) return "재시작 필요";
        if (opt.apply === "restart") return "재시작";
        if (opt.apply === "next") return fallback || "다음 장면부터";
        return fallback || "";
      }

      function render() {
        try {
          typing = null;
          previewAnim = null;
          previewNodes = [];
          overlay.clearChildren();
          items = [];
          bars = [];
          pages = tab === "effect" ? EFFECT_SUBTABS.length : 1;
          if (page >= pages) page = 0;

          var look = windowLook();
          var pal = look.colors;
          var graphic = typeof root.SALGraphic === "function";

          function put(node) {
            overlay.addChild(node);
            return node;
          }
          function rect(x, y, w, h, rgb, alpha) {
            if (!graphic || w <= 0 || h <= 0) return null;
            return put(root.SALGraphic(0, [mx + x, my + y, w, h], rgbCol(rgb, alpha == null ? 255 : alpha)));
          }
          function boxFrame(x, y, w, h, fill, border) {
            if (border) rect(x, y, w, h, border);
            rect(x + 1, y + 1, w - 2, h - 2, fill);
          }
          function text(str, size, rgb, x, y, maxW) {
            var s = maxW ? fitFontSize(str, size, maxW, 10) : size;
            var lbl = makeUiText(str, s, rgb);
            lbl.setPosition(mx + x, my + y);
            return put(lbl);
          }
          function place(id, x, y, w, h, run, side) {
            var it = { id: id, x: x, y: y, w: w, h: h, run: run, side: side };
            var onStrip = y < MODAL.headerH + 4;
            items.push(it);
            if (!device || !focus || focus.id !== id) return;
            rect(x - 3, y - 3, w + 6, h + 6, onStrip ? pal.stripText : pal.focus);
            rect(x - 1, y - 1, w + 2, h + 2, onStrip ? pal.strip : pal.paper);
          }
          function button(id, label, x, y, w, h, size, kind, onClick, more) {
            more = more || {};
            var run = act(onClick);
            var o = {
              x: mx + x, y: my + y, w: w, h: h, r: 0,
              label: label, displayLabel: more.displayLabel,
              size: size, minSize: more.minSize || 10,
              align: more.align || "center", padX: more.padX,
              onClick: run,
              swatch: more.swatch, swatchW: more.swatchW || 4, swatchGap: more.swatchGap, swatchPadY: more.swatchPadY,
              swatchEdge: more.swatch ? pal.line2 : null,
              leftBar: more.leftBar, leftBarW: more.leftBarW,
              bottomBar: more.bottomBar, bottomBarH: more.bottomBarH, bottomBarPad: more.bottomBarPad
            };
            if (kind === "main") {
              o.fill = pal.main; o.ink = pal.onMain; o.border = pal.main; o.borderW = 1;
            } else if (kind === "on" || kind === "ask") {
              o.fill = pal.sel; o.ink = pal.title; o.border = pal.mainIcon; o.borderW = 1;
              if (!o.bottomBar && !o.leftBar) { o.bottomBar = pal.mainIcon; o.bottomBarH = 2; }
            } else if (kind === "faded") {
              o.fill = pal.paper; o.ink = pal.muted; o.border = pal.line; o.borderW = 1;
            } else if (kind === "strip") {
              o.fill = pal.strip; o.ink = more.active ? pal.stripText : pal.stripMuted;
              o.border = more.border || null; o.borderW = 1;
            } else {
              o.fill = pal.field; o.ink = pal.text; o.border = pal.line2; o.borderW = 1;
            }
            place(id, x, y, w, h, run, more.side || null);
            put(makeButton(o));
          }

          // 한 줄 라벨(왼쪽)
          function rowHead(labelStr, subStr, x, y, maxW, h) {
            if (subStr) {
              text(labelStr, 14, pal.text, x, y + 1, maxW);
              text(subStr, 11, pal.muted, x, y + 18, maxW);
            } else {
              var sz = fitFontSize(labelStr, 14, maxW, 11);
              text(labelStr, sz, pal.text, x, y + Math.max(2, Math.floor(((h || 28) - (sz + 3)) / 2)), maxW);
            }
          }

          // 슬림 세그먼트 칩(2~4지선다 한 줄)
          function renderSegment(opt, x, y, w, h, labelW, subStr) {
            if (!opt || opt.ready === false) return;
            var values = visibleValues(opt);
            var lw = labelW || 92;
            var cx = x + lw;
            var cw = w - lw;
            rowHead(opt.label, optSub(opt, subStr), x, y, lw - 6, h);
            var gap = 4;
            var each = Math.floor((cw - gap * (values.length - 1)) / values.length);
            values.forEach(function (v, i) {
              var bx = cx + i * (each + gap);
              var bw = i === values.length - 1 ? cx + cw - bx : each;
              var on = sameValue(draft[opt.key], v.value);
              var kind = on ? "on" : valueReady(opt, v) ? "" : "faded";
              button(opt.key + ":" + v.value, v.text, bx, y, bw, h, 13, kind, function () { pick(opt, v); });
            });
          }

          // 직각 토글 스위치(bool 한 줄)
          function renderToggleRow(opt, x, y, w, h, subStr) {
            if (!opt || opt.ready === false) return;
            var swW = 104;
            rowHead(opt.label, optSub(opt, subStr), x, y, w - swW - 8, h);
            var on = Boolean(draft[opt.key]);
            var ready = hasAsset(opt.needs);
            var run = act(function () { toggleBool(opt); });
            place(opt.key, x + w - swW, y, swW, h, run, function (dir) {
              return act(function () { pick(opt, { value: dir > 0, text: dir > 0 ? "켜짐" : "꺼짐" }); });
            });
            put(makeToggle({
              x: mx + x + w - swW, y: my + y, w: swW, h: h,
              on: on, stateText: on ? "켜짐" : "꺼짐", size: 13,
              trackOn: ready ? pal.swOn : pal.line, trackOff: pal.field,
              borderOn: ready ? pal.mainIcon : pal.line, borderOff: pal.line2,
              knob: pal.knob, knobOff: pal.muted,
              inkOn: ready ? pal.title : pal.muted, inkOff: pal.muted,
              onClick: run
            }));
          }

          // 슬림 슬라이더: [-] 버튼 + 트랙 + [+] 버튼 + 우측 수치 칸
          function renderSlider(opt, x, y, w, h, labelW, subStr) {
            if (!opt || opt.ready === false) return;
            var lw = labelW || 100;
            var cx = x + lw;
            var cw = w - lw;
            rowHead(opt.label, optSub(opt, subStr), x, y, lw - 6, h);

            var btnW = 28;
            var valW = 50;
            var gap = 5;
            var trackX = cx + btnW + gap;
            var trackW = cw - btnW * 2 - valW - gap * 3;
            var plusX = trackX + trackW + gap;
            var valX = plusX + btnW + gap;
            function shift(dir) { return act(function () { step(opt, dir); }); }

            button(opt.key + ":minus", "-", cx, y, btnW, h, 15, "", function () { step(opt, -1); });
            place(opt.key, trackX, y, trackW, h, null, shift);
            boxFrame(trackX, y, trackW, h, pal.field, pal.line);

            var bar = { opt: opt, x: trackX + 8, y: y, w: trackW - 16, h: h, valX: valX, valW: valW };
            var midY = y + Math.floor(h / 2);
            rect(bar.x, midY - 2, bar.w, 4, pal.line2);
            bar.fill = rect(bar.x, midY - 2, 1, 4, pal.mainIcon);
            bar.knob = rect(bar.x, midY - 7, 8, 14, pal.mainIcon);

            button(opt.key + ":plus", "+", plusX, y, btnW, h, 15, "", function () { step(opt, 1); });
            boxFrame(valX, y, valW, h, pal.field, pal.line2);
            bar.label = text(" ", 13, pal.text, valX + 6, y + Math.floor((h - 16) / 2));

            bar.show = function () {
              var now = draft[opt.key];
              var at = Math.round(bar.w * (now - opt.min) / (opt.max - opt.min));
              var str = String(now) + (opt.unit || "");
              if (bar.fill) {
                root.SAL_resetElement(bar.fill, { type: 0, info: [mx + bar.x, my + midY - 2, Math.max(1, at), 4], color: rgbCol(pal.mainIcon, 255) });
                root.SAL_resetElement(bar.knob, { type: 0, info: [mx + bar.x + at - 4, my + midY - 7, 8, 14], color: rgbCol(pal.mainIcon, 255) });
              }
              if (typeof bar.label.setText === "function") bar.label.setText(str);
              else bar.label.text = str;
              var tw = guessTextWidth(str, 13);
              bar.label.setPosition(mx + valX + Math.max(3, Math.floor((valW - tw) / 2)), my + y + Math.floor((h - 16) / 2));
            };
            bar.show();
            bars.push(bar);
          }

          // 안내 박스(1px 테두리 + field 바탕)
          function renderHintBox(str, x, y, w, h) {
            boxFrame(x, y, w, h, pal.field, pal.line);
            var sz = fitFontSize(str, 12, w - 18, 10);
            text(str, sz, pal.muted, x + 10, y + Math.max(3, Math.floor((h - (sz + 3)) / 2)), w - 18);
          }

          // 묶음 단추 한 줄
          function renderBundlesRow(tabId, x, y, w, h) {
            var bundles = SCHEMA.bundles.filter(function (b) { return b.tab === tabId; });
            if (!bundles.length) return;
            var gap = 6;
            var firstW = bundles.length === 2 ? Math.floor((w - gap) * 0.56) : Math.floor((w - gap * (bundles.length - 1)) / bundles.length);
            var curX = x;
            bundles.forEach(function (b, i) {
              var bw = i === bundles.length - 1 ? x + w - curX : firstW;
              button("bundle:" + b.label, b.label, curX, y, bw, h, 12, "", function () {
                var missing = false;
                for (var k in b.set) {
                  if (!hasOwn(b.set, k)) continue;
                  var o = OPTION_BY_KEY[k];
                  var v = (o.values || []).filter(function (vv) { return sameValue(vv.value, b.set[k]); })[0] || { value: b.set[k] };
                  if (v.ready !== false && valueReady(o, v)) draft[k] = b.set[k];
                  else missing = true;
                }
                if (missing) message = NEED_FILES;
              }, i === 0 ? { leftBar: pal.pair, leftBarW: 2 } : {});
              curX += bw + gap;
            });
          }

          // ---- 0. 창 외곽: 뒤 막 → 직각 1px 외곽선 → 모달 종이 바탕 ----
          if (graphic) put(root.SALGraphic(0, [0, 0, gw, gh], rgbCol(pal.veil, look.veilAlpha)));
          rect(0, 0, MODAL.w, MODAL.h, pal.edge);
          rect(1, 1, MODAL.w - 2, MODAL.h - 2, pal.paper);

          // ---- 1. 슬림 단일 헤더 (54px) ----
          rect(1, 1, MODAL.w - 2, MODAL.headerH, pal.strip);
          rect(1, MODAL.headerH + 1, MODAL.w - 2, 1, pal.line2);
          rect(MODAL.pad, 16, 3, 22, pal.stripIcon);
          text("모드 설정", 19, pal.stripText, MODAL.pad + 11, 15);
          if (savedCfg.paused || safeMode) {
            text("모드 쉬는 중", 12, pal.stripPair, MODAL.pad + 106, 20);
          }

          var tabStartX = 216;
          var tabW = 104;
          var tabGap = 6;
          SCHEMA.tabs.forEach(function (t, i) {
            var on = t.id === tab;
            var tx = tabStartX + i * (tabW + tabGap);
            button("tab:" + t.id, t.label, tx, 8, tabW, 46, 15, "strip", function () { goTab(t.id); }, {
              active: on,
              bottomBar: on ? pal.stripIcon : null,
              bottomBarH: 3,
              bottomBarPad: 10
            });
          });

          button("close", "닫기", MODAL.w - MODAL.pad - 84, 13, 84, 30, 13, "strip", function () { closeModal(); }, {
            active: true, border: pal.closeLine, displayLabel: "× 닫기"
          });

          // ---- 2. 상단 초대형 실시간 미리보기 무대 ----
          drawPreview();

          // ---- 3. 하단 2열 콤팩트 옵션 그리드 ----
          if (list) {
            renderListGrid(OPTION_BY_KEY[list.key]);
          } else {
            if (tab !== "effect") rect(MODAL.colDivX, MODAL.gridY + 4, 1, MODAL.gridH - 8, pal.line);
            if (tab === "skin") renderSkinTab();
            else if (tab === "text") renderTextTab();
            else if (tab === "screen") renderScreenTab();
            else if (tab === "effect") renderEffectTab();
            else if (tab === "ease") renderEaseTab();
          }

          function renderSkinTab() {
            var y1 = MODAL.gridY + 2;
            renderSegment(OPTION_BY_KEY.paused, MODAL.col1X, y1, MODAL.colW, 28, 76, "");
            y1 += 34;
            var shapeOpt = OPTION_BY_KEY.shape;
            if (shapeOpt && shapeOpt.ready !== false) {
              renderSegment(shapeOpt, MODAL.col1X, y1, MODAL.colW, 28, 76, "");
              y1 += 36;
            }
            // 색 스킨 3x3 콤팩트 타일(왼쪽 4px 색 띠)
            var themeOpt = OPTION_BY_KEY.theme;
            if (themeOpt && themeOpt.ready !== false) {
              var vals = visibleValues(themeOpt);
              var cols = vals.length > 9 ? 4 : 3;
              var rows = Math.ceil(vals.length / cols);
              var tileH = rows <= 3 ? 25 : 22;
              var tileGapY = 4;
              var tileGapX = 5;
              var lw = 76;
              var tx0 = MODAL.col1X + lw;
              var twAll = MODAL.colW - lw;
              var tileW = Math.floor((twAll - tileGapX * (cols - 1)) / cols);
              rowHead(themeOpt.label, "꼴과 따로", MODAL.col1X, y1, lw - 6, tileH);
              vals.forEach(function (v, idx) {
                var rIdx = Math.floor(idx / cols);
                var cIdx = idx % cols;
                var bx = tx0 + cIdx * (tileW + tileGapX);
                var bw = cIdx === cols - 1 ? tx0 + twAll - bx : tileW;
                var by = y1 + rIdx * (tileH + tileGapY);
                var on = sameValue(draft.theme, v.value);
                button("theme:" + v.value, v.text, bx, by, bw, tileH, 12, on ? "on" : valueReady(themeOpt, v) ? "" : "faded",
                  function () { pick(themeOpt, v); }, { swatch: swatchOf(themeOpt, v), swatchW: 4, swatchPadY: 2 });
              });
              y1 += rows * (tileH + tileGapY) + 4;
            }
            if (y1 + 26 <= MODAL.gridY + MODAL.gridH) {
              renderHintBox("꼴과 색 스킨은 따로 골라요. 위 무대에서 바로 확인해요.", MODAL.col1X, MODAL.gridY + MODAL.gridH - 28, MODAL.colW, 26);
            }

            // 우열: 창 색 · 창 낮밤 · 내 판 3슬롯
            var y2 = MODAL.gridY + 2;
            renderSegment(OPTION_BY_KEY.modalHue, MODAL.col2X, y2, MODAL.colW, 28, 76, "");
            y2 += 34;
            renderSegment(OPTION_BY_KEY.modalTone, MODAL.col2X, y2, MODAL.colW, 28, 76, "");
            y2 += 35;
            rect(MODAL.col2X, y2, MODAL.colW, 1, pal.line);
            y2 += 7;
            LOOK_SLOTS.forEach(function (slot, i) {
              var sySlot = y2 + i * 37;
              var savedLook = readLook(draft, slot);
              var name = "내 판 " + slot;
              var ask = "look" + slot;
              rowHead(name, describeLook(savedLook), MODAL.col2X, sySlot, 174, 32);
              button(ask + ":save", asking === ask ? "덮어쓸까요? 한 번 더" : "지금 모습 담기", MODAL.col2X + 180, sySlot + 2, 152, 28, 12,
                asking === ask ? "ask" : "", function (was) {
                  if (savedLook && was !== ask) {
                    asking = ask;
                    return;
                  }
                  var before = cfg;
                  var ok = saveCfgToStorage(withLook(savedCfg, slot, draft));
                  if (savedCfg.theme === "mine" + slot) runHook("apply", cfg, before);
                  draft.looks = savedCfg.looks;
                  draft["mine" + slot] = savedCfg["mine" + slot];
                  message = ok ? name + "에 담았어요" : "저장하지 못했어요. 이번에 켠 동안만 남아요";
                });
              button(ask + ":load", "불러오기", MODAL.col2X + 338, sySlot + 2, 92, 28, 12, savedLook ? "" : "faded", function () {
                if (!savedLook) {
                  message = "아직 담아 둔 것이 없어요";
                  return;
                }
                var got = loadLook(draft, slot);
                draft = got.draft;
                message = got.missing ? "재료가 없는 것은 빼고 불러왔어요. 적용을 눌러야 먹어요" : name + "을 불러왔어요. 적용을 눌러야 먹어요";
              });
            });
          }

          function renderTextTab() {
            // 좌열: 글꼴(3x3) · 굵기+크기 나란히 · 글자 색(7칩 1줄) · 묶음 버튼
            var y1 = MODAL.gridY + 2;
            var fontOpt = OPTION_BY_KEY.font;
            if (fontOpt && fontOpt.ready !== false) {
              var fVals = visibleValues(fontOpt);
              var lw = 68;
              var tx0 = MODAL.col1X + lw;
              var twAll = MODAL.colW - lw;
              var cols = 3;
              var tileW = Math.floor((twAll - 5 * 2) / cols);
              var tileH = 24;
              rowHead(fontOpt.label, optSub(fontOpt), MODAL.col1X, y1, lw - 6, tileH);
              fVals.forEach(function (v, idx) {
                var rIdx = Math.floor(idx / cols);
                var cIdx = idx % cols;
                var bx = tx0 + cIdx * (tileW + 5);
                var bw = cIdx === cols - 1 ? tx0 + twAll - bx : tileW;
                var by = y1 + rIdx * (tileH + 4);
                var on = sameValue(draft.font, v.value);
                button("font:" + v.value, v.text, bx, by, bw, tileH, 12, on ? "on" : valueReady(fontOpt, v) ? "" : "faded",
                  function () { pick(fontOpt, v); });
              });
              y1 += Math.ceil(fVals.length / cols) * (tileH + 4) + 6;
            }

            // 굵기 + 글자 크기 나란히 한 줄
            var wOpt = OPTION_BY_KEY.fontWeight;
            var sOpt = OPTION_BY_KEY.fontSize;
            renderSegment(wOpt, MODAL.col1X, y1, 206, 26, 68, "");
            renderSegment(sOpt, MODAL.col1X + 216, y1, 214, 26, 68, "");
            y1 += 34;

            // 글자 색 7칩 한 줄(왼쪽 4px 스와치)
            var cOpt = OPTION_BY_KEY.textColor;
            if (cOpt && cOpt.ready !== false) {
              var cVals = visibleValues(cOpt);
              var clw = 68;
              var cx0 = MODAL.col1X + clw;
              var cwAll = MODAL.colW - clw;
              var cGap = 3;
              var chipW = Math.floor((cwAll - cGap * (cVals.length - 1)) / cVals.length);
              rowHead(cOpt.label, "", MODAL.col1X, y1, clw - 6, 26);
              cVals.forEach(function (v, idx) {
                var bx = cx0 + idx * (chipW + cGap);
                var bw = idx === cVals.length - 1 ? cx0 + cwAll - bx : chipW;
                var on = sameValue(draft.textColor, v.value);
                button("textColor:" + v.value, v.text, bx, y1, bw, 26, 11, on ? "on" : "", function () { pick(cOpt, v); }, {
                  displayLabel: SHORT_TEXT_COLOR[v.value] || v.text,
                  swatch: swatchOf(cOpt, v) || pal.mainIcon,
                  swatchW: 4, swatchPadY: 5, swatchGap: 3
                });
              });
              y1 += 34;
            }

            renderBundlesRow("text", MODAL.col1X, MODAL.gridY + MODAL.gridH - 30, MODAL.colW, 28);

            // 우열: 글자 외곽선 · 글자 그림자 · 자간 · 줄 간격 · 안내 박스
            var y2 = MODAL.gridY + 2;
            renderSegment(OPTION_BY_KEY.textOutline, MODAL.col2X, y2, MODAL.colW, 28, 96, "");
            y2 += 38;
            renderSegment(OPTION_BY_KEY.textShadow, MODAL.col2X, y2, MODAL.colW, 28, 96, "");
            y2 += 38;
            renderSlider(OPTION_BY_KEY.letterSpacing, MODAL.col2X, y2, MODAL.colW, 28, 96, "");
            y2 += 38;
            renderSlider(OPTION_BY_KEY.lineHeight, MODAL.col2X, y2, MODAL.colW, 28, 96, "");
            renderHintBox("위 무대에서 자간(-4~10)·줄 간격(32~60)을 바로 확인해요.", MODAL.col2X, MODAL.gridY + MODAL.gridH - 30, MODAL.colW, 28);
          }

          function renderScreenTab() {
            var partKeys = ["partDialog", "partName", "partMenu", "partChoice"];
            partKeys.forEach(function (key, idx) {
              var opt = OPTION_BY_KEY[key];
              if (!opt || opt.ready === false) return;
              var py = MODAL.gridY + 6 + idx * 45;
              var lw = 114;
              var cx = MODAL.col1X + lw;
              var cw = MODAL.colW - lw;
              var side = 32;
              var midW = cw - side * 2 - 8;
              var midX = cx + side + 4;
              rowHead(opt.label, optSub(opt), MODAL.col1X, py, lw - 6, 34);
              var cur = (opt.values || []).filter(function (v) { return v.value === draft[opt.key]; })[0];
              function shift(dir) { return act(function () { step(opt, dir); }); }
              button(opt.key + ":prev", "◀", cx, py, side, 34, 13, "", function () { step(opt, -1); });
              button(opt.key, cur ? cur.text : String(draft[opt.key]), midX, py, midW, 34, 14, "",
                function () { list = { key: opt.key }; }, {
                  swatch: cur && swatchOf(opt, cur), swatchW: 4, swatchPadY: 3, side: shift
                });
              button(opt.key + ":next", "▶", cx + cw - side, py, side, 34, 13, "", function () { step(opt, 1); });
            });

            // 우열: 대화 창 진하기 + 부위 안내 카드 + 모두 스킨 따라 맞추기
            renderSlider(OPTION_BY_KEY.dialogOpacity, MODAL.col2X, MODAL.gridY + 8, MODAL.colW, 32, 114, "");
            boxFrame(MODAL.col2X, MODAL.gridY + 54, MODAL.colW, 88, pal.field, pal.line);
            text("부위별 스킨 따로 고르기", 13, pal.title, MODAL.col2X + 12, MODAL.gridY + 64);
            text("가운데 칸을 누르면 모든 스킨 목록이 펼쳐져요.", 12, pal.muted, MODAL.col2X + 12, MODAL.gridY + 86, MODAL.colW - 24);
            text("대화 창 · 이름표 · 선택지는 적용 즉시, 메뉴는 다음 화면부터 바뀌어요.", 12, pal.muted, MODAL.col2X + 12, MODAL.gridY + 108, MODAL.colW - 24);
            button("partsAuto", "네 부위 모두 스킨 따라로 맞추기", MODAL.col2X, MODAL.gridY + 152, MODAL.colW, 30, 13, "", function () {
              partKeys.forEach(function (k) { draft[k] = "auto"; });
              message = "네 부위를 모두 스킨 따라로 맞췄어요. 적용을 눌러야 먹어요";
            });
          }

          function renderEffectTab() {
            // 상단 2단 소탭 바 (공포·속도 | 밝기·색조)
            var stY = MODAL.gridY;
            EFFECT_SUBTABS.forEach(function (st, idx) {
              var on = page === idx;
              button("subtab:" + st.id, st.label, MODAL.col1X + idx * 176, stY, 170, 26, 13, on ? "on" : "", function () {
                page = idx;
              });
            });
            var subDesc = page === 0
              ? "공포 연출 완화 · 대사 속도 · 메뉴 나타나기 (1 / 2)"
              : "화면 어둡기 · 노란 기 · 채도 · 붉은 창 · 번쩍임 옅게 · 점무늬 (2 / 2)";
            text(subDesc, 12, pal.muted, MODAL.col1X + 360, stY + 5, MODAL.w - MODAL.pad * 2 - 364);
            rect(MODAL.col1X, stY + 29, MODAL.w - MODAL.pad * 2, 1, pal.line);
            rect(MODAL.colDivX, stY + 36, 1, MODAL.gridH - 40, pal.line);

            var topY = stY + 38;
            if (page === 0) {
              // 소탭 1: 공포·속도 (6항목 + 묶음 2버튼)
              renderSegment(OPTION_BY_KEY.flashCalm, MODAL.col1X, topY, MODAL.colW, 28, 102, "");
              renderSegment(OPTION_BY_KEY.shakeCalm, MODAL.col1X, topY + 38, MODAL.colW, 28, 102, "");
              renderSegment(OPTION_BY_KEY.effectCalm, MODAL.col1X, topY + 76, MODAL.colW, 28, 102, "");
              renderBundlesRow("effect", MODAL.col1X, MODAL.gridY + MODAL.gridH - 30, MODAL.colW, 28);

              renderSegment(OPTION_BY_KEY.textSpeed, MODAL.col2X, topY, MODAL.colW, 28, 102, "");
              renderSegment(OPTION_BY_KEY.menuMotion, MODAL.col2X, topY + 38, MODAL.colW, 28, 102, "");
              renderToggleRow(OPTION_BY_KEY.reduceMotion, MODAL.col2X, topY + 76, MODAL.colW, 28, "반복 애니 정지");
              renderHintBox("옵션을 누르면 위 무대에서 흔들림·페이드·타이핑을 바로 시연해요.", MODAL.col2X, MODAL.gridY + MODAL.gridH - 30, MODAL.colW, 28);
            } else {
              // 소탭 2: 밝기·색조 (6항목)
              renderSlider(OPTION_BY_KEY.dim, MODAL.col1X, topY + 4, MODAL.colW, 30, 118, "");
              renderSlider(OPTION_BY_KEY.warm, MODAL.col1X, topY + 54, MODAL.colW, 30, 118, "");
              renderSlider(OPTION_BY_KEY.desat, MODAL.col1X, topY + 104, MODAL.colW, 30, 118, "");

              renderSlider(OPTION_BY_KEY.redCalm, MODAL.col2X, topY + 4, MODAL.colW, 30, 118, "");
              renderSlider(OPTION_BY_KEY.flashLimit, MODAL.col2X, topY + 54, MODAL.colW, 30, 118, "");
              renderSegment(OPTION_BY_KEY.softDots, MODAL.col2X, topY + 104, MODAL.colW, 30, 118, "");
            }
          }

          function renderEaseTab() {
            // 좌열: 제한 시간 · 위험한 선택지 [신중] · 퍼즐 여유 (5회→9회)
            var y0 = MODAL.gridY + 12;
            renderSegment(OPTION_BY_KEY.qteMult, MODAL.col1X, y0, MODAL.colW, 30, 126, "다음 장면부터");
            renderToggleRow(OPTION_BY_KEY.cautionHints, MODAL.col1X, y0 + 58, MODAL.colW, 32, "다음 장면부터 · 위험 분기 배지");
            renderToggleRow(OPTION_BY_KEY.puzzleMoves, MODAL.col1X, y0 + 116, MODAL.colW, 32, "다음 장면부터 · 시도 횟수 4회 추가");

            // 우열: 눈알을 스킨 색으로 · 무서운 소리 · 안내 박스
            renderToggleRow(OPTION_BY_KEY.replaceEyes, MODAL.col2X, y0, MODAL.colW, 32, "즉시 반영 · 원작 스킨은 그대로");
            renderSegment(OPTION_BY_KEY.cuteAudio, MODAL.col2X, y0 + 58, MODAL.colW, 32, 180, "즉시 반영 · 공포 효과음 제어");
            renderHintBox("위 초대형 무대에서 5가지 편의 항목 변화를 즉시 확인해요.", MODAL.col2X, y0 + 116, MODAL.colW, 36);
          }

          // 전체 목록 펼치기: 하단 그리드 영역(884x194) 안에서 5열×2행으로 한눈에(위 무대 유지!)
          function renderListGrid(opt) {
            if (!opt) { list = null; return; }
            var values = visibleValues(opt);
            text(opt.label + " — 스킨 고르기", 15, pal.title, MODAL.col1X, MODAL.gridY + 6);
            button("listBack", "돌아가기", MODAL.w - MODAL.pad - 110, MODAL.gridY + 2, 110, 28, 13, "", function () { list = null; });
            rect(MODAL.col1X, MODAL.gridY + 35, MODAL.w - MODAL.pad * 2, 1, pal.line);

            var cols = 5;
            var gapX = 8;
            var gapY = 8;
            var totalW = MODAL.w - MODAL.pad * 2;
            var cellW = Math.floor((totalW - gapX * (cols - 1)) / cols);
            var cellH = 34;
            values.forEach(function (v, idx) {
              var rIdx = Math.floor(idx / cols);
              var cIdx = idx % cols;
              var bx = MODAL.col1X + cIdx * (cellW + gapX);
              var bw = cIdx === cols - 1 ? MODAL.col1X + totalW - bx : cellW;
              var by = MODAL.gridY + 44 + rIdx * (cellH + gapY);
              var on = sameValue(draft[opt.key], v.value);
              button(opt.key + ":" + v.value, v.text, bx, by, bw, cellH, 13, on ? "on" : valueReady(opt, v) ? "" : "faded",
                function () { pick(opt, v); }, { swatch: swatchOf(opt, v), swatchW: 4, swatchPadY: 3 });
            });
          }

          // ---- 4. 하단 슬림 푸터 (42px) ----
          rect(MODAL.pad, MODAL.footerY - 1, MODAL.w - MODAL.pad * 2, 1, pal.line);
          button("resetTab", "이 탭 초기화", MODAL.pad, MODAL.footerY + 6, 112, 30, 13, "", function () {
            draft = resetInto(draft, tab);
            commit(resetInto(savedCfg, tab), "이 탭을 처음 값으로 돌렸어요");
          });
          var resetAllW = asking === "all" ? 176 : 112;
          button("resetAll", asking === "all" ? "한 번 더 누르면 초기화" : "전체 초기화", MODAL.pad + 118, MODAL.footerY + 6, resetAllW, 30, 13,
            asking === "all" ? "ask" : "", function (was) {
              if (was !== "all") {
                asking = "all";
                return;
              }
              draft = resetInto(savedCfg);
              commit(draft, "전부 처음 값으로 돌렸어요");
            });

          var noteX = MODAL.pad + 118 + resetAllW + 14;
          var applyX = MODAL.w - MODAL.pad - 128;
          var noteMaxW = applyX - noteX - 12;
          var note = message;
          var changed = changedCount();
          if (!note && changed) note = "바뀐 설정 " + changed + "가지 · 적용을 누르면 게임에 저장돼요";
          if (!note && device && HINTS[device]) note = HINTS[device];
          SCHEMA.tabs.forEach(function (t) { if (!note && t.id === tab && t.note) note = t.note; });
          if (!note) note = "바꾼 값은 위 무대에 바로 반영돼요";
          text(note, 12, pal.muted, noteX, MODAL.footerY + 13, noteMaxW);

          button("apply", "적용", applyX, MODAL.footerY + 6, 128, 30, 15, "main", applyDraft);
          sysInst._touqiModalDraft = draft;
        } catch (err) {
          if (hookErrors.length < 20) hookErrors.push("modal: " + String((err && err.message) || err));
        }
      }

      // ---- 키보드 · 패드 · 휠 -------------------------------------------------
      function focused() {
        var hit = items.filter(function (it) { return focus && it.id === focus.id; })[0];
        if (hit || !focus) return hit || null;
        return items.slice().sort(function (a, b) {
          function far(it) { return Math.abs(it.x + it.w / 2 - focus.x - focus.w / 2) + Math.abs(it.y + it.h / 2 - focus.y - focus.h / 2); }
          return far(a) - far(b);
        })[0];
      }

      function firstItem() {
        return items.filter(function (it) { return it.y >= MODAL.gridY; })[0] || items[0];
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
            previewTrigger = null;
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
            focus = null;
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

      function onDown(t) {
        var p = pointOf(t);
        if (closed || !(p.x === p.x && p.y === p.y)) return;
        if (device) redraw = true;
        device = "";
        focus = null;
        drag = { from: p, last: p, bar: bars.filter(function (b) { return inside(b, p, 12); })[0] || null };
        if (drag.bar) {
          asking = "";
          previewTrigger = null;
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
        if (items.some(function (it) { return inside(it, d.from, 0) && inside(it, d.last, 0); })) return;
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
      render();
      return overlay;
    } catch (_e) {
      if (cleanup) cleanup();
      return null;
    }
  }

  onTick(function () {
    if (activeModModal && activeModModal._touqiTick) activeModModal._touqiTick();
  });
