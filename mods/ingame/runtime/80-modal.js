  // =========================================================================
  // 80. `[모드 설정]` 창 — 안 B 「상하 와이드 · 초대형 미리보기형」
  //   - 직각(r=0) · 1px 단선 외곽 1겹 · 슬림 헤더(54px) · 상단 초대형 무대(884x192) · 하단 2열 콤팩트 그리드 · 슬림 푸터(42px)
  //   - 글자는 기본 · 배치 · 먹선, 색·효과는 공포·속도 · 밝기·색조 소탭으로 나눠요.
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
  // 한 열에 최대 다섯 줄이에요. 버튼 수와 상관없이 같은 자리에서 같은 높이로 보여요.
  var KNOB = MOD_CONTROL.height, GAP = MOD_CONTROL.gap, PAD = MOD_CONTROL.pad;
  var BASE_HEIGHT = 540;
  var ROW = KNOB + MOD_CONTROL.row;
  // 공용 단추가 커져도 고른 미리보기 무대(884×192)는 유지해요.
  // 기본 34 / 4일 때는 기존 창을 그대로 쓰고, 다섯 줄이 넘칠 때만 틀의 여백을 나눠요.
  if (4 * ROW + KNOB > MODAL.gridH) {
    var frameGap = 4;
    MODAL.headerH = Math.max(48, KNOB + frameGap);
    MODAL.stageY = MODAL.headerH + frameGap;
    MODAL.gridY = MODAL.stageY + MODAL.stageH + frameGap;
    var footerH = Math.max(44, KNOB + frameGap);
    var gridRoom = BASE_HEIGHT - MODAL.gridY - frameGap - footerH;
    ROW = Math.min(ROW, Math.floor((gridRoom - KNOB) / 4));
    MODAL.gridH = 4 * ROW + KNOB;
    MODAL.footerY = MODAL.gridY + MODAL.gridH + frameGap;
    MODAL.h = MODAL.footerY + footerH;
  }
  var TOP = MODAL.gridY + Math.floor((MODAL.gridH - (4 * ROW + KNOB)) / 2);
  var HEAD_ROW = Math.floor((MODAL.headerH - KNOB) / 2);
  var FOOT_ROW = MODAL.footerY + Math.floor((MODAL.h - MODAL.footerY - KNOB) / 2);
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
  var TEXT_PAGES = ["기본", "배치", "먹선"];
  var TEXT_ROWS = [
    null,
    [["dialogScale", "wordGap", "paragraphGap", "dialogAlign", "dialogInset"], ["letterSpacing", "textWide", "lineHeight"]],
    [["textOutline", "edgeTint", "edgeWidth", "edgeDensity"], ["textShadow", "shadowTint", "shadowX", "shadowY", "shadowDensity"]]
  ];

  function outlineNote(c) {
    if (!fileFaceOf(c)) return "도트 외곽선은 기본 세 단계로만 바꿔요";
    if (c.fontWeight === "bold") return "보통 굵기일 때 외곽선을 그려요";
    return "밝은 글자에 외곽선을 그려요";
  }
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

  function noteRows(note, size, maxW) {
    var rows = [""];
    note.split(" ").forEach(function (word) {
      var last = rows.length - 1;
      var joined = rows[last] ? rows[last] + " " + word : word;
      if (rows[last] && guessTextWidth(joined, size) > maxW) rows.push(word);
      else rows[last] = joined;
    });
    return rows;
  }

  // 왼쪽 4px 색 띠에 넣을 색 하나. 글자 색을 고르는 줄에만 있어요
  function swatchOf(opt, v) {
    if (!opt || !v) return null;
    if (opt.key === "edgeTint" || opt.key === "shadowTint") return markingColor(v.value);
    return opt.key === "textColor" && hasOwn(TEXT_COLORS, v.value) ? TEXT_COLORS[v.value] : null;
  }

  // 방향키로 갈 곳: 그쪽에 있는 것 가운데 가장 가깝고 덜 비낀 것
  // free 면 어느 자리로든 가요(두 열 짜임이 아닌 스킨을 켠 창)
  function nearestItem(items, from, dir, free) {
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
      var cost = ahead + gap * 3 + off * 0.25;
      if (flat && gap > 0) {
        // 같은 줄에 갈 곳이 없을 때만 옆 열에서 가장 가까운 자리를 찾아요.
        if (!free && (from.y < MODAL.gridY || it.y < MODAL.gridY || from.y >= MODAL.footerY || it.y >= MODAL.footerY)) return;
        if (!free && (from.x < MODAL.colDivX) === (it.x < MODAL.colDivX)) return;
        cost += MODAL.w * 2;
      }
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
      // 옛 생성자는 init 뒤에 dispose를 붙이기도 해요. 창을 열 때 현재 종료 함수에 연결해요.
      instrumentSSystemInstance(sysInst);
      if (sysInst._touqiModal && sysInst._touqiModal === activeModModal) return activeModModal;
      if (sysInst._touqiModal) sysInst._touqiCloseModal();
      // 동시에 편집하지 않아요. PC에서 저장하지 않은 임시 효과는 원래대로 돌려요.
      restoreSettings("pc", sysInst);
      if (pcLink && pcLink.phase === "online") {
        pcLink.draft = null;
        liveRevision++;
      }

      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : BASE_HEIGHT;
      var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
      var mx = Math.floor((gw - MODAL.w) / 2);
      var my = Math.floor((gh - MODAL.h) / 2);

      var draft = copyCfg(savedCfg);
      var pickedBeforeRead = {};
      var applyWhenReady = false;
      var tab = lastTab;
      var page = 0;
      var list = null; // 전체 목록을 펼친 항목 { key }
      var asking = "";
      var message = readingSettings ? "이전에 저장한 설정을 읽고 있어요" : safeMode ? SAFE_NOTE : "";
      var device = "";
      var focus = null;
      var adjusting = "";  // 조절을 선택한 막대만 좌우 키로 값을 바꿔요.
      var items = [];
      var bars = [];
      var pages = 1;
      var previewNodes = [];
      var previewTrigger = null;
      var drag = null;
      var footerChanges = 0;
      var redraw = false;
      var closed = false;
      var edited = false;
      var forceNotice = false;
      var inspecting = false;
      var linking = false;
      var hiddenForLook = [];

      function previewFailed() {
        message = liveProblem || "미리보기를 갱신하지 못했어요";
        forceNotice = redraw = true;
      }

      function flushDraft() {
        if (closed || !edited || readingSettings || settingsReadFailed || safeMode) return;
        edited = false;
        if (!previewSettings(draft, "menu", sysInst) && liveProblem) previewFailed();
      }

      function showBehind(show) {
        inspecting = show;
        if (!show) {
          hiddenForLook.forEach(function (node) {
            try { if (isLiveNode(node)) node.setVisible(true); } catch (_ignore) {}
          });
          hiddenForLook = [];
          return;
        }
        [sysInst.container, sysInst.mask].forEach(function (node) {
          try {
            if (!node || node === overlay || node.visible !== true || typeof node.setVisible !== "function") return;
            hiddenForLook.push(node);
            node.setVisible(false);
          } catch (_ignore) {}
        });
      }

      function inspectGame() {
        flushDraft();
        showBehind(!inspecting);
        focus = null;
        adjusting = "";
      }

      function toggleLinkPanel() {
        message = "";
        linking = !linking;
        focus = null;
        adjusting = "";
      }

      // Never transfer focus from a disappearing request/confirm button to
      // disconnect. The persistent return button is the safe next target.
      function requestLink() {
        if (pcStart()) focus = null;
      }

      function confirmLink() {
        if (pcConfirm()) focus = null;
      }

      function unlink() {
        pcStop();
        focus = null;
      }

      function cancelDraft() {
        showBehind(false);
        pickedBeforeRead = {};
        edited = false;
        draft = copyCfg(savedCfg);
        restoreSettings("menu", sysInst);
        message = liveProblem || "저장한 설정으로 돌아왔어요";
        focus = null;
      }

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
        showBehind(false);
        restoreSettings("menu", sysInst);
        if (pcLink && pcLink.phase !== "online" && activeModModal === overlay) pcStop("연결 요청을 취소했어요");
        if (activeModModal === overlay) {
          typing = null;
          previewAnim = null;
          activeModModal = null;
        }
        if (uiPanel === panel) uiPanel = null;
        if (sysInst._touqiModal === overlay) sysInst._touqiModal = null;
        try {
          if (typeof root.SAL_removeMouseWheel === "function") root.SAL_removeMouseWheel(root.g, uiWheel, null, panel);
        } catch (_e) {}
        try {
          overlay.dispose();
        } catch (_e) {}
      }

      function act(fn) {
        return function (fromPanel) {
          if (closed) return;
          if (fromPanel !== true) adjusting = "";
          applyWhenReady = false;
          var was = asking;
          drag = null;
          asking = "";
          message = "";
          previewTrigger = null;
          fn(was);
          // 키보드와 패드는 panel.act에서 포커스와 함께 한 번만 그려요.
          if (!closed && fromPanel !== true) render();
        };
      }

      function requestClose(was) {
        if (linking) return toggleLinkPanel();
        if (inspecting) return inspectGame();
        if (!changedCount() || was === "close") return closeModal();
        asking = "close";
        message = "한 번 더 닫으면 미리보기를 적용하지 않고 닫아요";
      }

      function commit(next, done, reset) {
        flushDraft();
        var ok = saveLiveSettings(next, "menu", sysInst, reset);
        if (safeMode) {
          message = ok ? done + ". 적용을 눌러야 모드가 다시 켜져요" : "저장하지 못했어요. 보호를 유지해요. 적용을 다시 눌러 주세요";
          return ok;
        }
        var wait = OPTIONS.some(function (o) { return needsRestart(o, savedCfg); });
        if (!ok) {
          message = "저장하지 못했어요. 적용을 다시 눌러 주세요";
        } else message = liveProblem || (wait ? done + ". 일부는 게임을 다시 켜면 바뀌어요" : done);
        return ok;
      }

      function waitForRead(apply) {
        if (settingsReadFailed && !readingSettings) {
          message = "이전 설정을 다시 읽어요. 확인한 뒤 다시 눌러 주세요";
          loadCfgFromStorage();
          return true;
        }
        if (!readingSettings) return false;
        applyWhenReady = Boolean(apply);
        message = apply ? "이전 설정을 읽으면 고른 값만 적용해요" : "이전 설정을 불러온 뒤 다시 눌러 주세요";
        return true;
      }

      function editOption(key, value) {
        draft[key] = value;
        edited = true;
        if (readingSettings || settingsReadFailed) pickedBeforeRead[key] = true;
      }

      function applyDraft() {
        if (waitForRead(true)) return;
        if (commit(draft, "적용했어요")) {
          draft = copyCfg(savedCfg);
          edited = false;
        }
      }

      function cancelWaitingApply() {
        if (!applyWhenReady) return;
        applyWhenReady = false;
        message = "";
        redraw = true;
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

      function resetTab(was) {
        if (waitForRead(false)) return;
        if (was !== "tab") {
          asking = "tab";
          message = tab === "text" ? "다시 누르면 글자 세 쪽 모두 처음 값으로 저장해요" :
            tab === "effect" ? "한 번 더 누르면 색·효과 두 쪽 모두 처음 값으로 저장해요" : "한 번 더 누르면 이 탭만 처음 값으로 저장해요";
          return;
        }
        if (commit(resetInto(savedCfg, tab), "이 탭을 처음 값으로 돌렸어요", true)) {
          draft = resetInto(draft, tab);
          edited = changedCount() > 0;
        }
      }

      function resetAll(was) {
        if (waitForRead(false)) return;
        if (was !== "all") {
          asking = "all";
          return;
        }
        if (commit(resetInto(savedCfg), "전부 처음 값으로 돌렸어요", true)) draft = copyCfg(savedCfg);
      }

      function saveLook(slot, was) {
        if (waitForRead(false)) return;
        if (readLook(draft, slot) && was !== "look" + slot) {
          asking = "look" + slot;
          return;
        }
        var kept = normalizeCfg(withLook(savedCfg, slot, draft));
        var ok = writeStorage(STORAGE_KEY, JSON.stringify(kept));
        if (ok) savedCfg = kept;
        var snapshot = copyCfg(savedCfg);
        draft.looks = snapshot.looks;
        message = ok ? "내 판 " + slot + "에 담았어요" : "저장하지 못했어요. 다시 담아 주세요";
      }

      function openLook(slot) {
        if (waitForRead(false)) return;
        if (!readLook(draft, slot)) {
          message = "아직 담아 둔 것이 없어요";
          return;
        }
        var got = loadLook(draft, slot);
        draft = got.draft;
        edited = true;
        message = got.missing ? "재료가 없는 것은 빼고 불러왔어요. 적용하면 저장돼요" : "내 판 " + slot + "을 불러왔어요. 적용하면 저장돼요";
      }

      function applyBundle(b) {
        var missing = false;
        for (var k in b.set) {
          if (!hasOwn(b.set, k)) continue;
          var o = OPTION_BY_KEY[k];
          var v = (o.values || []).filter(function (vv) { return sameValue(vv.value, b.set[k]); })[0] || { value: b.set[k] };
          if (v.ready !== false && valueReady(o, v)) editOption(k, b.set[k]);
          else missing = true;
        }
        if (missing) message = NEED_FILES;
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
        var was = draft[opt.key];
        editOption(opt.key, v.value);
        noteTrigger(opt);
        if (opt.help) message = opt.help;
        if (opt.key === "shape" && was !== v.value) {
          linkSkin(draft, true);
          message = v.value === opt["default"] ? "원작 모습 그대로예요. 글꼴 · 밝기는 고른 값을 그대로 써요" : "디자인 원작: " + THANKS.maker;
        }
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
          var stepped = coerceValue(opt, draft[opt.key] + dir * opt.step);
          if (stepped === null) return;
          editOption(opt.key, stepped);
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

      function windowLook() { return lookOf(paletteOf(draft.theme).modal); }

      function drawPreview() {
        var strips = stripsOn(draft);
        var trigger = previewTrigger;
        previewTrigger = null;
        var prevTyping = typing && drag && drag.bar ? { speed: typing.speed, at: typing.at } : null;
        typing = null;
        previewAnim = null;
        previewNodes.forEach(function (node) {
          if (node && typeof node.clearChildren === "function") node.clearChildren();
          overlay.removeChild(node);
        });
        previewNodes = [];
        function add(node) {
          overlay.addChild(node);
          previewNodes.push(node);
          return node;
        }
        try {
          if (strips) {
            withTextCfg(draft, function () {
              withSkinUiText(function () { previewStrips(add, tab, draft, trigger, prevTyping, thanksLink); });
            });
          } else renderPreview(add, mx + MODAL.pad, my + MODAL.stageY, MODAL.w - MODAL.pad * 2, MODAL.stageH, tab, draft, windowLook().colors, trigger, prevTyping);
        } catch (err) {
          typing = null;
          previewAnim = null;
          if (hookErrors.length < 20) hookErrors.push("preview: " + String((err && err.message) || err));
        }
      }

      // 고마운 깡의 글로 가는 링크. 주소가 그대로 보이고, 누르면 기본 브라우저가 열려요
      function thanksLink(node, n, url, x, y, w, h) {
        var run = act(function () {
          message = openWeb(url) ? "기본 브라우저로 열었어요: " + url.replace("https://", "") : "브라우저를 열지 못했어요. 주소를 직접 적어 주세요: " + url.replace("https://", "");
        });
        node._touqiClick = function () { playUiClickSE(); run(); };
        if (typeof root.SAL_addClick === "function") root.SAL_addClick(node.element, node._touqiClick);
        items = items.filter(function (it) { return it.id !== "thanks:" + n; });
        items.push({ id: "thanks:" + n, x: x, y: y, w: w, h: h, run: run, main: true });
        if (device && focus && focus.id === "thanks:" + n) node.addChild(root.SALGraphic(0, [0, h - 4, w, 3], rgbCol(shapeColor(draft, "pair"), 255)));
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
          if (!drag) flushDraft();
          forceNotice = false;
          redraw = false;
          if (!drag || !drag.bar) typing = null;
          previewAnim = null;
          previewNodes = [];
          overlay.clearChildren();
          items = [];
          bars = [];
          pages = tab === "text" ? TEXT_PAGES.length : tab === "effect" ? EFFECT_SUBTABS.length : 1;
          if (page >= pages) page = 0;

          var look = windowLook();
          var pal = look.colors;
          var graphic = typeof root.SALGraphic === "function";

          function put(node) {
            overlay.addChild(node);
            return node;
          }
          mx = Math.floor((gw - MODAL.w) / 2);
          my = Math.floor((gh - MODAL.h) / 2);
          if (stripsOn(draft)) {
            // Strip art and hit targets are in overlay coordinates, even in wide windows.
            mx = 0;
            my = 0;
            footerChanges = changedCount();
            sysInst._touqiModalDraft = draft;
            (inspecting ? renderStripInspect : linking ? renderStripLink : renderStrips)({
              draft: function () { return draft; },
              state: function () { return { tab: tab, page: page, list: list, asking: asking, device: device, focus: focus }; },
              put: put, bars: bars, act: act,
              place: function (id, x, y, w, h, run, side) {
                var it = { id: id, x: x, y: y, w: w, h: h, run: run, side: side };
                items.push(it);
                return it;
              },
              // 되묻기 · 결과 · 오류만 종이에 적어요. 고른 항목의 도움말은 빼요
              told: function () {
                return /^(all|look)/.test(asking) || Boolean(message) && !OPTIONS.some(function (o) { return o.help === message; });
              },
              message: function () { return message; },
              link: function () {
                var now = pcStatus();
                now.note = now.note || message;
                return now;
              },
              connect: requestLink, confirmLink: confirmLink, unlink: unlink, cancel: cancelDraft,
              note: function (changed) {
                if (device && focus && focus.side && !asking && !readingSettings && !settingsReadFailed) {
                  var ok = device === "pad" ? "A" : "Enter";
                  return adjusting === focus.id ? "좌우로 값 조절 · " + ok + "로 마치기" : "방향키로 이동 · " + ok + "로 막대 조절";
                }
                if (message) return message;
                if (asking === "all") return "한 번 더 누르면 전부 처음 값으로 저장해요";
                if (/^look/.test(asking)) return "내 판 " + asking.slice(-1) + "에 담긴 것을 덮어쓸까요? 한 번 더 누르면 바뀌어요";
                if (draft.paused || savedCfg.paused || safeMode) return "모드가 쉬는 중이에요";
                return changed ? "적용을 누르면 게임에 저장돼요" : device && HINTS[device] || "";
              },
              goTab: goTab, setPage: function (n) { page = n; }, setList: function (l) { list = l; },
              pick: pick, step: step, changedCount: changedCount, applyDraft: applyDraft, requestClose: requestClose,
              inspectGame: inspectGame, toggleLink: toggleLinkPanel, linked: pcStatus().phase === "online",
              resetTab: resetTab, resetAll: resetAll, saveLook: saveLook, loadLook: openLook, applyBundle: applyBundle,
              preview: drawPreview
            });
            return;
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
          function button(id, label, x, y, w, h, kind, onClick, more) {
            more = more || {};
            var run = act(onClick);
            var o = {
              x: mx + x, y: my + y, w: w, h: h, r: 0,
              label: label, displayLabel: more.displayLabel,
              size: MOD_CONTROL.text, minSize: more.minSize || MOD_CONTROL.minText,
              align: more.align || "center", padX: more.padX == null ? PAD : more.padX,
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
              text(labelStr, sz, pal.text, x, y + Math.max(2, Math.floor(((h || KNOB) - (sz + 3)) / 2)), maxW);
            }
          }

          // 슬림 세그먼트 칩(2~4지선다 한 줄)
          function renderSegment(opt, x, y, w, h, labelW, subStr, label) {
            if (!opt || opt.ready === false) return;
            var values = visibleValues(opt);
            var lw = labelW || 92;
            var cx = x + lw;
            var cw = w - lw;
            rowHead(label || opt.label, optSub(opt, subStr), x, y, lw - 6, h);
            var gap = GAP;
            var each = Math.floor((cw - gap * (values.length - 1)) / values.length);
            values.forEach(function (v, i) {
              var bx = cx + i * (each + gap);
              var bw = i === values.length - 1 ? cx + cw - bx : each;
              var on = sameValue(draft[opt.key], v.value);
              var kind = on ? "on" : valueReady(opt, v) ? "" : "faded";
              var swatch = swatchOf(opt, v);
              button(opt.key + ":" + v.value, v.text, bx, y, bw, h, kind, function () { pick(opt, v); },
                swatch ? { leftBar: swatch, leftBarW: 5 } : null);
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
            // 토글은 확인 키로 바꾸고 좌우는 옆 열로 움직여요.
            place(opt.key, x + w - swW, y, swW, h, run);
            put(makeToggle({
              x: mx + x + w - swW, y: my + y, w: swW, h: h,
              on: on, stateText: on ? "켜짐" : "꺼짐", size: MOD_CONTROL.text,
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

            var btnW = KNOB;
            var valW = 50;
            var gap = GAP;
            var trackX = cx + btnW + gap;
            var trackW = cw - btnW * 2 - valW - gap * 3;
            var plusX = trackX + trackW + gap;
            var valX = plusX + btnW + gap;
            function shift(dir) { return act(function () { step(opt, dir); }); }

            button(opt.key + ":minus", "-", cx, y, btnW, h, "", function () { step(opt, -1); });
            place(opt.key, trackX, y, trackW, h, null, shift);
            boxFrame(trackX, y, trackW, h, pal.field, pal.line);

            var bar = { opt: opt, x: trackX + 8, y: y, w: trackW - 16, h: h, valX: valX, valW: valW };
            var midY = y + Math.floor(h / 2);
            rect(bar.x, midY - 2, bar.w, 4, pal.line2);
            // 도형은 만든 뒤에 크기를 못 바꿔요. 원점에 만들어 자리와 배율로 움직여요
            bar.fill = graphic ? put(root.SALGraphic(0, [0, 0, 1, 4], rgbCol(pal.mainIcon, 255))) : null;
            bar.knob = graphic ? put(root.SALGraphic(0, [0, 0, 8, 14], rgbCol(pal.mainIcon, 255))) : null;

            button(opt.key + ":plus", "+", plusX, y, btnW, h, "", function () { step(opt, 1); });
            boxFrame(valX, y, valW, h, pal.field, pal.line2);
            bar.label = text(" ", 13, pal.text, valX + 6, y + Math.floor((h - 16) / 2));

            bar.show = function () {
              var now = draft[opt.key];
              var at = Math.round(bar.w * (now - opt.min) / (opt.max - opt.min));
              var str = String(now) + (opt.unit || "");
              if (bar.fill) {
                if (typeof root.SAL_setElementScale === "function") root.SAL_setElementScale(bar.fill, Math.max(1, at), 1);
                root.SAL_setPosition(bar.fill, mx + bar.x, my + midY - 2);
                root.SAL_setPosition(bar.knob, mx + bar.x + at - 4, my + midY - 7);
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
            var gap = GAP;
            var firstW = bundles.length === 2 ? Math.floor((w - gap) * 0.56) : Math.floor((w - gap * (bundles.length - 1)) / bundles.length);
            var curX = x;
            bundles.forEach(function (b, i) {
              var bw = i === bundles.length - 1 ? x + w - curX : firstW;
              button("bundle:" + b.label, b.label, curX, y, bw, h, "", function () { applyBundle(b); }, i === 0 ? { leftBar: pal.pair, leftBarW: 2 } : {});
              curX += bw + gap;
            });
          }

          if (inspecting) {
            // 입력은 계속 이 창이 받아요. 숨긴 바탕을 만져도 대사가 넘어가지 않아요.
            rect(0, 0, MODAL.w, MODAL.headerH, pal.strip);
            text(message || "지금 보이는 모습 · 적용하면 저장돼요", 15, pal.stripText, 18, 16, 480);
            button("back", "설정으로", 522, HEAD_ROW, 110, KNOB, "strip", inspectGame, {active:true});
            button("cancel", "변경 취소", 642, HEAD_ROW, 112, KNOB, "strip", cancelDraft, {active:true});
            button("apply", "적용", 764, HEAD_ROW, 135, KNOB, "main", applyDraft);
            sysInst._touqiModalDraft = draft;
            return;
          }
          if (linking) {
            if (graphic) put(root.SALGraphic(0, [0, 0, gw, gh], rgbCol(pal.veil, look.veilAlpha)));
            var status = pcStatus();
            var linkReady = status.phase === "confirm";
            boxFrame(144, 112, 632, 280, pal.paper, pal.edge);
            rect(145, 113, 630, 54, pal.strip);
            text("PC 연결", 20, pal.stripText, 166, 128);
            if (status.label) text("창 번호  " + status.label, 24, pal.stripPair, 526, 124, 232);
            else text("이 PC에서만", 16, pal.stripPair, 596, 130, 160);
            text("모드 설정 창의 ‘게임에 바로 적용’을 먼저 열어 주세요.", 18, pal.text, 168, 186, 586);
            text("지금 고른 설정만 주고받아요. 저장과 취소는 PC에서도 할 수 있어요.", 15, pal.muted, 168, 222, 586);
            text(status.note || message || "두 창의 번호가 같을 때만 연결해 주세요.", 15, pal.title, 168, 264, 586);
            button("back", "설정으로", 168, 321, 132, KNOB, "", toggleLinkPanel);
            if (status.phase !== "off") {
              button("unlink", "연결 끊기", linkReady ? 450 : 610, 321, 138, KNOB, "", unlink);
            }
            if (linkReady) {
              button("confirm", "연결 확인", 610, 321, 138, KNOB, "main", confirmLink);
            } else if (status.phase === "off") {
              button("connect", "연결 요청", 610, 321, 138, KNOB, "main", requestLink);
            }
            sysInst._touqiModalDraft = draft;
            return;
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
          if (draft.paused || savedCfg.paused || safeMode) {
            var state = draft.paused && !savedCfg.paused ? "원작 미리보기" : "모드 쉬는 중";
            text(state, 12, pal.stripPair, MODAL.pad + 106, 20, 84);
          }

          var tabStartX = 207;
          var tabW = 76;
          var tabGap = GAP;
          SCHEMA.tabs.forEach(function (t, i) {
            var on = t.id === tab;
            var tx = tabStartX + i * (tabW + tabGap);
            button("tab:" + t.id, t.label, tx, HEAD_ROW, tabW, KNOB, "strip", function () { goTab(t.id); }, {
              active: on,
              bottomBar: on ? pal.stripIcon : null,
              bottomBarH: 3,
              bottomBarPad: PAD
            });
          });

          button("inspect", "게임 보기", 630, HEAD_ROW, 84, KNOB, "strip", inspectGame, {active:true, padX:4});
          button("link", "PC 연결", 721, HEAD_ROW, 90, KNOB, "strip", toggleLinkPanel,
            {active:true, padX:4, displayLabel:pcStatus().phase === "online" ? "PC 연결 중" : "PC 연결"});
          button("close", "닫기", MODAL.w - MODAL.pad - 84, HEAD_ROW, 84, KNOB, "strip", requestClose, {
            active: true, border: pal.closeLine, displayLabel: asking === "close" ? "그냥 닫기" : "× 닫기"
          });

          // ---- 2. 상단 초대형 실시간 미리보기 무대 ----
          drawPreview();

          // ---- 3. 하단 2열 콤팩트 옵션 그리드 ----
          list = null; // 전체 목록은 스킨을 켠 창에만 있어요
          if (tab !== "effect") rect(MODAL.colDivX, MODAL.gridY + 4, 1, MODAL.gridH - 8, pal.line);
          if (tab === "skin") renderSkinTab();
          else if (tab === "text") renderTextTab();
          else if (tab === "screen") renderScreenTab();
          else if (tab === "effect") renderEffectTab();
          else if (tab === "ease") renderEaseTab();

          function renderSkinTab() {
            var y1 = TOP;
            renderSegment(OPTION_BY_KEY.paused, MODAL.col1X, y1, MODAL.colW, KNOB, 76, "");
            y1 += ROW;
            renderSegment(OPTION_BY_KEY.shape, MODAL.col1X, y1, MODAL.colW, KNOB, 76, "");
            y1 += ROW + 6;
            text("디자인 원작: " + THANKS.maker, 16, pal.title, MODAL.col1X, y1, MODAL.colW);
            THANKS.lines.concat(THANKS.links.map(function (u) { return u.replace("https://", ""); })).forEach(function (line, i) {
              text(line, 15, pal.muted, MODAL.col1X, y1 + 24 + i * 21, MODAL.colW);
            });

            // 우열: 내 판 3슬롯
            var y2 = TOP;
            LOOK_SLOTS.forEach(function (slot, i) {
              var sySlot = y2 + i * ROW;
              var savedLook = readLook(draft, slot);
              var name = "내 판 " + slot;
              var ask = "look" + slot;
              rowHead(name, describeLook(savedLook), MODAL.col2X, sySlot, 174, KNOB);
              button(ask + ":save", asking === ask ? "덮어쓸까요? 한 번 더" : "지금 모습 담기", MODAL.col2X + 180, sySlot, 152, KNOB,
                asking === ask ? "ask" : "", function (was) { saveLook(slot, was); });
              button(ask + ":load", "불러오기", MODAL.col2X + 338, sySlot, 92, KNOB, savedLook ? "" : "faded", function () { openLook(slot); });
            });
          }

          function renderTextTab() {
            if (page) {
              TEXT_ROWS[page].forEach(function (keys, col) {
                var x = col ? MODAL.col2X : MODAL.col1X;
                keys.forEach(function (key, row) {
                  var opt = OPTION_BY_KEY[key];
                  var y = TOP + ROW * row;
                  if (opt.type === "range") renderSlider(opt, x, y, MODAL.colW, KNOB, 112, "");
                  else renderSegment(opt, x, y, MODAL.colW, KNOB, 112, "");
                });
              });
              if (page === 1) {
                renderHintBox("배치는 대사에 맞춰요. 긴 글은 창 안에 들어가게 조절해요.", MODAL.col2X, TOP + ROW * 3, MODAL.colW, KNOB);
                renderHintBox("문단 간격은 자동으로 접힌 줄 사이엔 더하지 않아요.", MODAL.col2X, TOP + ROW * 4, MODAL.colW, KNOB);
              } else renderHintBox(outlineNote(draft), MODAL.col1X, TOP + ROW * 4, MODAL.colW, KNOB);
              return;
            }
            // 좌열: 글꼴(3x3) · 굵기+크기 나란히 · 글자 색(7칩 1줄)
            var y1 = TOP;
            var fontOpt = OPTION_BY_KEY.font;
            if (fontOpt && fontOpt.ready !== false) {
              var fVals = visibleValues(fontOpt);
              var lw = 68;
              var tx0 = MODAL.col1X + lw;
              var twAll = MODAL.colW - lw;
              var cols = Math.max(3, Math.ceil(fVals.length / 3));
              var tileW = Math.floor((twAll - GAP * (cols - 1)) / cols);
              var tileH = KNOB;
              rowHead(fontOpt.label, optSub(fontOpt), MODAL.col1X, y1, lw - 6, tileH);
              fVals.forEach(function (v, idx) {
                var rIdx = Math.floor(idx / cols);
                var cIdx = idx % cols;
                var bx = tx0 + cIdx * (tileW + GAP);
                var bw = cIdx === cols - 1 ? tx0 + twAll - bx : tileW;
                var by = y1 + rIdx * ROW;
                var on = sameValue(draft.font, v.value);
                button("font:" + v.value, v.text, bx, by, bw, tileH, on ? "on" : valueReady(fontOpt, v) ? "" : "faded",
                  function () { pick(fontOpt, v); }, { padX: cols > 3 ? GAP : PAD });
              });
              y1 += Math.ceil(fVals.length / cols) * ROW;
            }

            // 굵기 + 글자 크기 나란히 한 줄
            var wOpt = OPTION_BY_KEY.fontWeight;
            var sOpt = OPTION_BY_KEY.fontSize;
            renderSegment(wOpt, MODAL.col1X, y1, 206, KNOB, 68, "");
            renderSegment(sOpt, MODAL.col1X + 216, y1, 214, KNOB, 68, "");
            y1 += ROW;

            // 글자 색 7칩 한 줄(왼쪽 4px 스와치)
            var cOpt = OPTION_BY_KEY.textColor;
            if (cOpt && cOpt.ready !== false) {
              var cVals = visibleValues(cOpt);
              var clw = 68;
              var cx0 = MODAL.col1X + clw;
              var cwAll = MODAL.colW - clw;
              var cGap = MOD_CONTROL.row;
              var chipW = Math.floor((cwAll - cGap * (cVals.length - 1)) / cVals.length);
              rowHead(cOpt.label, "", MODAL.col1X, y1, clw - 6, KNOB);
              cVals.forEach(function (v, idx) {
                var bx = cx0 + idx * (chipW + cGap);
                var bw = idx === cVals.length - 1 ? cx0 + cwAll - bx : chipW;
                var on = sameValue(draft.textColor, v.value);
                button("textColor:" + v.value, v.text, bx, y1, bw, KNOB, on ? "on" : "", function () { pick(cOpt, v); }, {
                  displayLabel: SHORT_TEXT_COLOR[v.value] || v.text,
                  swatch: swatchOf(cOpt, v) || pal.mainIcon,
                  swatchW: 4, swatchPadY: 5, swatchGap: 3, padX: MOD_CONTROL.row
                });
              });
            }


            // 우열: 글자 외곽선 · 글자 그림자 · 자간 · 장평 · 줄 간격 · 묶음 단추
            var y2 = TOP;
            renderSegment(OPTION_BY_KEY.textOutline, MODAL.col2X, y2, 214, KNOB, 50, "", "외곽선");
            renderSegment(OPTION_BY_KEY.textShadow, MODAL.col2X + 222, y2, 208, KNOB, 50, "", "그림자");
            y2 += ROW;
            renderSlider(OPTION_BY_KEY.letterSpacing, MODAL.col2X, y2, MODAL.colW, KNOB, 96, "");
            y2 += ROW;
            renderSlider(OPTION_BY_KEY.textWide, MODAL.col2X, y2, MODAL.colW, KNOB, 96, "");
            y2 += ROW;
            renderSlider(OPTION_BY_KEY.lineHeight, MODAL.col2X, y2, MODAL.colW, KNOB, 96, "");
            renderBundlesRow("text", MODAL.col2X, TOP + 4 * ROW, MODAL.colW, KNOB);
          }

          function renderScreenTab() {
            renderSlider(OPTION_BY_KEY.dialogOpacity, MODAL.col1X, TOP, MODAL.colW, KNOB, 114, "");
            renderToggleRow(OPTION_BY_KEY.sharpText, MODAL.col2X, TOP, MODAL.colW, KNOB, "화면을 새로 열면 바뀌어요");
          }

          function renderEffectTab() {
            // 상단 2단 소탭 바 (공포·속도 | 밝기·색조)
            var stY = TOP;
            EFFECT_SUBTABS.forEach(function (st, idx) {
              var on = page === idx;
              button("subtab:" + st.id, st.label, MODAL.col1X + idx * (170 + GAP), stY, 170, KNOB, on ? "on" : "", function () {
                page = idx;
              });
            });
            var subDesc = page === 0
              ? "공포 연출 완화 · 대사 속도 · 메뉴 나타나기 (1 / 2)"
              : "화면 어둡기 · 노란 기 · 채도 · 붉은 창 · 번쩍임 옅게 · 점무늬 (2 / 2)";
            text(subDesc, 12, pal.muted, MODAL.col1X + 360, stY + Math.floor((KNOB - 14) / 2), MODAL.w - MODAL.pad * 2 - 364);
            rect(MODAL.col1X, stY + KNOB + Math.floor(MOD_CONTROL.row / 2), MODAL.w - MODAL.pad * 2, 1, pal.line);
            rect(MODAL.colDivX, stY + ROW, 1, 3 * ROW + KNOB, pal.line);

            var topY = stY + ROW;
            if (page === 0) {
              // 소탭 1: 공포·속도 (6항목 + 묶음 2버튼)
              renderSegment(OPTION_BY_KEY.flashCalm, MODAL.col1X, topY, MODAL.colW, KNOB, 102, "");
              renderSegment(OPTION_BY_KEY.shakeCalm, MODAL.col1X, topY + ROW, MODAL.colW, KNOB, 102, "");
              renderSegment(OPTION_BY_KEY.effectCalm, MODAL.col1X, topY + 2 * ROW, MODAL.colW, KNOB, 102, "");
              renderBundlesRow("effect", MODAL.col1X, TOP + 4 * ROW, MODAL.colW, KNOB);

              renderSegment(OPTION_BY_KEY.textSpeed, MODAL.col2X, topY, MODAL.colW, KNOB, 102, "");
              renderSegment(OPTION_BY_KEY.menuMotion, MODAL.col2X, topY + ROW, MODAL.colW, KNOB, 102, "");
              renderToggleRow(OPTION_BY_KEY.reduceMotion, MODAL.col2X, topY + 2 * ROW, MODAL.colW, KNOB, "반복 애니 정지");
              renderHintBox("옵션을 누르면 위 무대에서 흔들림·페이드·타이핑을 바로 시연해요.", MODAL.col2X, TOP + 4 * ROW, MODAL.colW, KNOB);
            } else {
              // 소탭 2: 밝기·색조 (6항목)
              renderSlider(OPTION_BY_KEY.dim, MODAL.col1X, topY, MODAL.colW, KNOB, 118, "");
              renderSlider(OPTION_BY_KEY.warm, MODAL.col1X, topY + 1 * ROW, MODAL.colW, KNOB, 118, "");
              renderSlider(OPTION_BY_KEY.desat, MODAL.col1X, topY + 2 * ROW, MODAL.colW, KNOB, 118, "");

              renderSlider(OPTION_BY_KEY.redCalm, MODAL.col2X, topY, MODAL.colW, KNOB, 118, "");
              renderSlider(OPTION_BY_KEY.flashLimit, MODAL.col2X, topY + 1 * ROW, MODAL.colW, KNOB, 118, "");
              renderSegment(OPTION_BY_KEY.softDots, MODAL.col2X, topY + 2 * ROW, MODAL.colW, KNOB, 118, "");
            }
          }

          function renderEaseTab() {
            // 좌열: 제한 시간 · 위험한 선택지 [신중] · 퍼즐 여유 (5회→9회)
            var y0 = MODAL.gridY + 12;
            renderSegment(OPTION_BY_KEY.qteMult, MODAL.col1X, y0, MODAL.colW, KNOB, 126, "다음 장면부터");
            renderToggleRow(OPTION_BY_KEY.cautionHints, MODAL.col1X, y0 + 58, MODAL.colW, KNOB, "다음 장면부터 · 위험 분기 배지");
            renderToggleRow(OPTION_BY_KEY.puzzleMoves, MODAL.col1X, y0 + 116, MODAL.colW, KNOB, "다음 장면부터 · 시도 횟수 4회 추가");

            // 우열: 눈알을 스킨 색으로 · 무서운 소리 · 안내 박스
            renderToggleRow(OPTION_BY_KEY.replaceEyes, MODAL.col2X, y0, MODAL.colW, KNOB, "즉시 반영 · 원작 스킨은 그대로");
            renderSegment(OPTION_BY_KEY.cuteAudio, MODAL.col2X, y0 + 58, MODAL.colW, KNOB, 180,
              root.oaudio && root.oaudio._touqiMuteHorrorBgs ? "저장할 때 바로 바뀌어요" : "저장 후 다음 소리부터");
            renderHintBox("위 초대형 무대에서 5가지 편의 항목 변화를 즉시 확인해요.", MODAL.col2X, y0 + 116, MODAL.colW, 36);
          }

          // ---- 4. 하단 슬림 푸터 (42px) ----
          rect(MODAL.pad, MODAL.footerY - 1, MODAL.w - MODAL.pad * 2, 1, pal.line);
          button("resetTab", "이 탭 초기화", MODAL.pad, FOOT_ROW, 112, KNOB, asking === "tab" ? "ask" : "", resetTab, { displayLabel: asking === "tab" ? "이 탭 초기화?" : "이 탭 초기화" });
          var resetAllW = asking === "all" ? 176 : 112;
          button("resetAll", asking === "all" ? "한 번 더 누르면 초기화" : "전체 초기화", MODAL.pad + 118, FOOT_ROW, resetAllW, KNOB,
            asking === "all" ? "ask" : "", resetAll);

          var noteX = MODAL.pad + 118 + resetAllW + 14;
          var applyX = MODAL.w - MODAL.pad - 128;
          var noteMaxW = applyX - noteX - 12;
          if (tab === "text") {
            var tile = 60;
            var span = (tile + GAP) * TEXT_PAGES.length;
            noteMaxW -= span;
            TEXT_PAGES.forEach(function (title, index) {
              button("letters:" + index, title, applyX - span + index * (tile + GAP), FOOT_ROW, tile, KNOB,
                index === page ? "on" : "", function () { page = index; });
            });
          }
          var note = message;
          if (device && focus && focus.side && !asking && !readingSettings && !settingsReadFailed) {
            var enter = device === "pad" ? "A" : "Enter";
            note = adjusting === focus.id ? "좌우로 값 조절 · " + enter + "로 마치기" : "방향키로 이동 · " + enter + "로 막대 조절";
          }
          var changed = changedCount();
          footerChanges = changed;
          if (!note && changed) note = "바뀐 설정 " + changed + "가지 · 적용을 누르면 게임에 저장돼요";
          if (!note && device && HINTS[device]) note = HINTS[device];
          SCHEMA.tabs.forEach(function (t) { if (!note && t.id === tab && t.note) note = t.note; });
          if (!note) note = "게임 보기로 확인하고 적용을 눌러 저장해요";
          // 한 줄로 읽히는 크기에 안 들어가면 띄어쓰기에서 두세 줄로 나눠요. 옆 단추 밑으로 깔리지 않아요
          if (guessTextWidth(note, 11) <= noteMaxW) text(note, 12, pal.muted, noteX, MODAL.footerY + 13, noteMaxW);
          else {
            var rows = noteRows(note, 11, noteMaxW);
            var rowH = 14;
            var noteY = MODAL.footerY + Math.max(0, Math.floor((MODAL.h - MODAL.footerY - rowH * rows.length) / 2) - 1);
            rows.forEach(function (row, i) { text(row, 11, pal.muted, noteX, noteY + i * rowH, noteMaxW); });
          }

          button("apply", "적용", applyX, FOOT_ROW, 128, KNOB, "main", applyDraft, {
            displayLabel: changed ? "적용 (" + changed + ")" : "적용"
          });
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
        return items.filter(function (it) { return stripsOn(draft) ? it.main : it.y >= MODAL.gridY; })[0] || items[0];
      }

      var panel = {
        device: function (name) {
          if (device !== name) redraw = true;
          device = name;
        },
        act: function (name) {
          var dirs = { up: 1, down: 1, left: 1, right: 1 };
          cancelWaitingApply();
          if (asking && (dirs[name] || (name === "ok" && !focused()))) asking = message = "";
          drag = null;
          if (name === "back" && adjusting) {
            adjusting = message = "";
            render();
            return;
          }
          if (name !== "left" && name !== "right" && name !== "ok") adjusting = "";
          if (name === "back") {
            if (linking) return act(toggleLinkPanel)();
            if (inspecting) return act(inspectGame)();
            if (!list) return act(requestClose)();
            asking = message = "";
            previewTrigger = null;
            list = null;
          } else if (linking && name === "apply") return;
          else if ((linking || inspecting) && (name === "tabPrev" || name === "tabNext" || name === "pagePrev" || name === "pageNext")) return;
          else if (name === "apply") act(applyDraft)(true);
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
            if (name === "ok" && it.side) {
              asking = message = "";
              adjusting = adjusting === it.id ? "" : it.id;
            } else if (name === "ok" && it.run) it.run(true);
            else if ((name === "left" || name === "right") && it.side && adjusting === it.id) it.side(name === "right" ? 1 : -1)(true);
            else if (dirs[name]) {
              adjusting = "";
              focus = nearestItem(items, it, name, stripsOn(draft)) || it;
            }
          }
          if (closed) return undefined;
          render();
          var seat = focused() || firstItem();
          if (seat && (!focus || seat.id !== focus.id)) {
            focus = seat;
            render();
          }
          redraw = false;
          return undefined;
        },
        wheel: function (dir) {
          cancelWaitingApply();
          // 창 밖에서 손을 뗀 신호가 안 와도 다음 조작까지 막지 않아요.
          if (drag) onCancel();
          if (!turnPage(dir, false)) return;
          asking = message = device = adjusting = "";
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
        editOption(o.key, val);
        drag.moved = true;
        drag.bar.show();
      }

      function onDown(t) {
        var p = pointOf(t);
        if (closed || !(p.x === p.x && p.y === p.y)) return;
        cancelWaitingApply();
        if (drag) onCancel();
        if (device) redraw = true;
        device = adjusting = "";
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
        if (t && (t.pointerType === "mouse" || t.type === "mousemove") && t.buttons === 0) return onCancel();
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
      if (activeModModal && activeModModal._touqiClose) activeModModal._touqiClose();
      if (typeof root.SAL_mouseWheel === "function") root.SAL_mouseWheel(root.g, uiWheel, null, panel);

      overlay._touqiClose = closeModal;
      overlay._touqiPreviewFailed = previewFailed;
      overlay._touqiRemoteChanged = function () {
        if (closed) return;
        if (linking && !pcLink && focus && (focus.id === "confirm" || focus.id === "unlink")) {
          focus = items.filter(function (it) { return it.id === "back"; })[0] || null;
        }
        redraw = true;
      };
      overlay._touqiFlush = flushDraft;
      overlay._touqiLoaded = function (previous) {
        if (closed) return;
        var apply = applyWhenReady;
        applyWhenReady = false;
        asking = "";
        drag = null;
        if (settingsReadFailed) {
          message = "이전 설정을 읽지 못해 저장을 멈췄어요. 적용을 누르면 다시 읽어요";
        } else {
          var incoming = copyCfg(savedCfg);
          OPTIONS.forEach(function (o) {
            if (!o.keep && (pickedBeforeRead[o.key] || !sameValue(previous[o.key], draft[o.key]))) {
              incoming[o.key] = draft[o.key];
            }
          });
          pickedBeforeRead = {};
          // A click on the provisional skin counts even if it already looked selected.
          draft = linkSkin(incoming, true);
          edited = changedCount() > 0;
          message = safeMode ? SAFE_NOTE : "";
          if (apply && !safeMode) applyDraft();
        }
        render();
      };
      overlay._touqiTick = function () {
        if (closed) return;
        if (drag && drag.bar && (drag.moved || forceNotice)) {
          drag.moved = false;
          // 바뀐 항목 수가 달라질 때만 단추도 갱신해요. 계속 끄는 동안은 견본만 바꿔요.
          if (forceNotice || footerChanges !== changedCount()) {
            var opt = drag.bar.opt;
            render();
            drag.bar = bars.filter(function (b) { return b.opt === opt; })[0];
            if (!drag.bar) drag = null;
          } else drawPreview();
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
