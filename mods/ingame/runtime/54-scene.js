  // =========================================================================
  // 54. `CMessage` 후킹: 대화창 추적
  // =========================================================================
  if (typeof root.CMessage === "function") {
    var OrigCMessage = root.CMessage;
    var WrappedCMessage = function () {
      OrigCMessage.apply(this, arguments);
      try {
        trackActiveMessage(this);
      } catch (_e) {}
    };
    WrappedCMessage.prototype = OrigCMessage.prototype;
    root.CMessage = WrappedCMessage;
  }

  function paintDialogGlyph(el, ink) {
    root.SAL_setTextColor(el, ink);
  }

  // 한 항목에서 난 오류는 그 항목에서 끝내요. 새로 생긴 항목은 다음 갱신에서 읽어요.
  function eachLiveItem(items, refresh) {
    if (!Array.isArray(items)) return;
    for (var i = 0, count = items.length; i < count; i++) {
      try {
        var item = items[i];
        if (isLiveNode(item)) refresh(item);
      } catch (_e) {}
    }
  }

  function reloadLiveNode(item) {
    try {
      if (typeof item._touqiReload === "function") item._touqiReload();
      else if (item.url || item._touqiLogicalUrl) reloadBitmapInstance(item);
    } catch (_e) {}
  }

  function liveTreeSeen() {
    return typeof WeakSet === "function" ? new WeakSet() : [];
  }

  // 각 효과에서 여러 장면을 함께 볼 때 같은 명단을 넘기면 두 번 그리지 않아요.
  function walkLiveTree(container, visit, seen) {
    seen = seen || liveTreeSeen();
    var indexed = Array.isArray(seen);
    var pending = [container];
    while (pending.length) {
      var node = pending.pop();
      if (!isLiveNode(node)) continue;
      try {
        if (indexed) {
          if (seen.indexOf(node) !== -1) continue;
          seen.push(node);
        } else {
          if (seen.has(node)) continue;
          seen.add(node);
        }
        try { visit(node); } catch (_e) {}
        if (!isLiveNode(node)) continue;
        var kids = node.childList;
        if (!Array.isArray(kids)) continue;
        for (var i = kids.length - 1; i >= 0; i--) {
          try { pending.push(kids[i]); } catch (_e) {}
        }
      } catch (_e) {}
    }
    return seen;
  }

  function refreshContainerTree(container, seen) {
    walkLiveTree(container, function (node) {
      if (node !== container) reloadLiveNode(node);
    }, seen);
  }

  function refreshLiveMessage(cm, seen) {
    try { refreshContainerTree(cm.view, seen); } catch (_e) {}
    try {
      var name = cm.nameText;
      if (isLiveNode(name) && name._touqiRawColor && typeof name.setColor === "function") {
        name.setColor(name._touqiRawColor);
      }
    } catch (_e) {}
    if (typeof root.SAL_setTextColor !== "function") return;
    var data = root.tv && root.tv.data;
    var fallbackCol = data && data.System && data.System.FontTalkColor;
    eachLiveItem(cm.bitMapFontArr, function (el) {
      var meta = glyphColorMeta && (typeof el === "object" || typeof el === "function")
        ? glyphColorMeta.get(el)
        : null;
      var ink = meta && meta.a >= 253 ? makeSALColor(meta.r, meta.g, meta.b, getTextOutlineAlphaByte())
        : fallbackCol ? encodeOpaqueTextColor(fallbackCol) : null;
      if (!ink) return;
      if (cm._touqiStyle && cm._touqiStyle.ground) paintingFramed(paintDialogGlyph.bind(null, el, ink));
      else paintDialogGlyph(el, ink);
    });
  }

  function walkLivePictures(pics, visit, seen) {
    if (!pics) return;
    for (var k in pics) if (hasOwn(pics, k)) {
      try { walkLiveTree(pics[k], visit, seen); } catch (_e) {}
    }
  }

  function refreshLiveCanvas(canvas, seen) {
    try { walkLivePictures(canvas.GamePictrue, reloadLiveNode, seen); } catch (_e) {}
    try { eachLiveItem(canvas.message, trackActiveMessage); } catch (_e) {}
    try { refreshFloatItems(canvas.sFloatButton); } catch (_e) {}
    try { refreshChatItems(); } catch (_e) {}
    var tc = canvas.TextChoice;
    if (!isLiveNode(tc)) return;
    try { walkLiveTree(tc.bg, reloadLiveNode, seen); } catch (_e) {}
    eachLiveItem(tc.usedList, function (item) {
      walkLiveTree(item.btn, reloadLiveNode, seen);
    });
  }

  function refreshLiveMenu(scene, explicit, seen) {
    if (!isLiveNode(scene)) return;
    var container;
    try { container = scene.container; } catch (_e) { return; }
    if (!isLiveNode(container)) return;
    refreshContainerTree(container, seen);
    try {
      if (!isLiveNode(scene) || scene.container !== container || !isLiveNode(container)) return;
      // 메뉴와 저장 화면에도 스킨을 입히되 모드 단추는 설정 화면에만 다시 달아요.
      if ((explicit || scene._touqiIsSSystem) && typeof scene._touqiRefreshModBtn === "function") {
        scene._touqiRefreshModBtn();
      }
    } catch (_e) {}
  }

  function refreshLiveScene(activeSSystem, waitingMenus) {
    activeMessages = activeMessages.filter(isLiveMessage);
    var seen = liveTreeSeen();
    try {
      var canvas = root.tv && root.tv.canvas;
      if (isLiveNode(canvas)) refreshLiveCanvas(canvas, seen);
    } catch (_e) {}
    eachLiveItem(activeMessages, function (cm) { refreshLiveMessage(cm, seen); });

    var current;
    try { current = root.tv && root.tv.scene; } catch (_e) {}
    if (current !== activeSSystem) refreshLiveMenu(current, false, seen);
    refreshLiveMenu(activeSSystem, true, seen);
    eachLiveItem(waitingMenus, function (menu) {
      if (menu !== current && menu !== activeSSystem) refreshLiveMenu(menu, true, seen);
    });
  }
