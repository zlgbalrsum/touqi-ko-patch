  // =========================================================================
  // 결과창과 오류 안내에서 확인한 문구만 바꿔요. 번호는 보존하고, 주문·재시도·저장 함수는 그대로 둬요.
  (function () {
    // 원문은 싣지 않고 번역표처럼 문구의 지문으로 찾아요. 횟수와 이야기 번호 자리는 #으로 표시해요.
    var result = {
      "9345f6eb5146af18": "구매했어요",
      "34e416820f30def8": "구매하지 못했어요",
      "4a71a5c3a2e6c79a": "받았어요",
      "06559fd48f9deb4c": "받지 못했어요",
      "336ad271ed9a672b": "충전하지 못했어요"
    };
    var alerts = {
      d5c77460da2b8786: "자료를 읽지 못해 다시 시도해요 (#/5)",
      "5ea9878ad021e4d2": "자료 목록을 불러오지 못했어요."
    };
    var hints = {
      "8836473e8ad31aae": "상점 정보를 불러오지 못했어요.",
      "336ad271ed9a672b": result["336ad271ed9a672b"],
      "058a785fe374cdb6": "인터넷 연결을 확인해 주세요.",
      "1400d37fbf9f71ac": "클라우드 저장은 로그인이 필요해요.",
      b6bec0a1e2945cfc: "사용할 수 없는 표현이 있어요.",
      ae7428ec937e04d9: "연결이 끊겨 이름을 바꿀 수 없어요.",
      de144c592b9e80b5: "이야기 #번이 바뀌어 저장한 위치를 찾을 수 없어요."
    };
    var confirm = { dc89be82c4a31335: "금지된 말은 자동으로 바뀌어요." };

    function translated(fn, table) {
      if (typeof fn !== "function") return fn;
      function show(text) {
        if (typeof text === "string" && text.length <= 64 && /^[\u4e00-\u9fff]/.test(text) && !/[#\ud800-\udfff]/.test(text)) {
          var number = text.match(/[0-9]+/);
          var key = sha1Hex(number ? text.replace(number[0], "#") : text).slice(0, 16);
          if (hasOwn(table, key)) arguments[0] = number ? table[key].replace("#", number[0]) : table[key];
        }
        return fn.apply(this, arguments);
      }
      show.prototype = fn.prototype;
      return show;
    }

    if (root.SAL_alert) root.SAL_alert = translated(root.SAL_alert, alerts);
    if (root.PurchaseResultMessage) root.PurchaseResultMessage = translated(root.PurchaseResultMessage, result);
    if (root.CommonMessage) root.CommonMessage = translated(root.CommonMessage, confirm);
    if (root.hintMessage) root.hintMessage.setHint = translated(root.hintMessage.setHint, hints);
    var Hint = root.CHintMessage;
    if (typeof Hint === "function") {
      root.CHintMessage = function () {
        Hint.apply(this, arguments);
        this.setHint = translated(this.setHint, hints);
      };
      root.CHintMessage.prototype = Hint.prototype;
    }
  })();

  // =========================================================================
  // 85. 게임 설정 화면(`SSystem`)에 `[모드 설정]` 단추 달기
  //   원작에서는 단추 하나, 두칠 테마 스킨에서는 매달린 띠(78-strips.js)로 놓아요
  // =========================================================================
  function entryButtonSpec(c) {
    // 원작(순정 设置.png): 꽃 마스코트([755..920, 180..376])와 설정 틀(y=27..388)을 피한 우측 하단
    var pal = paletteOf(c.theme).modal;
    return {
      shapeId: "original",
      x: 730, y: 412, w: 170, h: 44, r: 0,
      fill: pal.btnBg, fillAlpha: 228,
      border: pal.btnBorder, borderW: 1,
      leftBar: pal.primaryBg, leftBarW: 2,
      ink: pal.btnText,
      align: "left", padX: 18, size: 19
    };
  }

  function attachModButtonToSSystem(sysInst) {
    try {
      if (!sysInst || !sysInst.container) return;
      if (sysInst._touqiModBtn && typeof sysInst.container.removeChild === "function") {
        try {
          if (typeof sysInst._touqiModBtn.clearChildren === "function") sysInst._touqiModBtn.clearChildren();
        } catch (_e) {}
        try {
          sysInst.container.removeChild(sysInst._touqiModBtn);
        } catch (_e) {}
        sysInst._touqiModBtn = null;
      }

      var spec = entryButtonSpec(cfg);
      spec.faceHeight = MOD_CONTROL.height;
      spec.size = MOD_CONTROL.text;
      spec.label = "모드 설정";
      spec.onClick = function () {
        openModModal(sysInst);
      };
      var strip = makeStripEntry(cfg, spec.onClick);
      var modBtn = strip || makeButton(spec);
      modBtn._touqiEntryShape = strip ? cfg.shape : spec.shapeId;
      sysInst.container.addChild(modBtn);
      sysInst._touqiModBtn = modBtn;
      if ((readingSettings || settingsReadFailed) && waitingSettingsMenus.indexOf(sysInst) < 0) waitingSettingsMenus.push(sysInst);
    } catch (_e) {}
  }

  function ensureModButton(sysInst) {
    if (!sysInst.container) return;
    var btn = sysInst._touqiModBtn;
    var items = sysInst.container.childList;
    if (btn && (!Array.isArray(items) || items.indexOf(btn) >= 0)) return;
    // 화면을 새로 만들며 이미 없앤 단추를 두 번 해제하지 않아요.
    sysInst._touqiModBtn = null;
    attachModButtonToSSystem(sysInst);
  }

  function bindSystemDispose(sysInst) {
    var dispose = sysInst.dispose;
    if (typeof dispose !== "function" || dispose === sysInst._touqiBoundDispose) return;
    sysInst.dispose = function () {
      var pending = waitingSettingsMenus.indexOf(sysInst);
      if (pending >= 0) waitingSettingsMenus.splice(pending, 1);
      try {
        if (sysInst._touqiModal) sysInst._touqiCloseModal();
      } catch (_e) {}
      return dispose.apply(this, arguments);
    };
    sysInst._touqiBoundDispose = sysInst.dispose;
  }

  function instrumentSSystemInstance(sysInst) {
    try {
      if (!sysInst) return;
      bindSystemDispose(sysInst);
      if (sysInst._touqiSSystemInstrumented) return;
      sysInst._touqiSSystemInstrumented = true;
      sysInst._touqiIsSSystem = true;
      sysInst._touqiRefreshModBtn = function () {
        attachModButtonToSSystem(sysInst);
      };

      var origInit = sysInst.init;
      if (typeof origInit === "function") {
        sysInst.init = function () {
          var res = origInit.apply(this, arguments);
          bindSystemDispose(sysInst);
          ensureModButton(sysInst);
          return res;
        };
      }

      if (sysInst.container && Array.isArray(sysInst.container.childList) && sysInst.container.childList.length > 0) {
        ensureModButton(sysInst);
      }
    } catch (_e) {}
  }

  if (typeof root.SSystem === "function") {
    var OrigSSystem = root.SSystem;
    if (OrigSSystem.prototype && typeof OrigSSystem.prototype.init === "function") {
      var origProtoInit = OrigSSystem.prototype.init;
      OrigSSystem.prototype.init = function () {
        var r = origProtoInit.apply(this, arguments);
        try {
          ensureModButton(this);
        } catch (_e) {}
        return r;
      };
    }

    var WrappedSSystem = function () {
      OrigSSystem.apply(this, arguments);
      instrumentSSystemInstance(this);
    };
    WrappedSSystem.prototype = OrigSSystem.prototype;
    root.SSystem = WrappedSSystem;
  }
