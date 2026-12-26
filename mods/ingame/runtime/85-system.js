  // =========================================================================
  // 85. 게임 설정 화면(`SSystem`)에 `[모드 설정]` 단추 달기
  //   4꼴(자막 띠 · 종이와 패 · 또렷하게 · 원작)마다 돌아가기 · 타이틀로 단추와 한 식구처럼 놓아요
  // =========================================================================
  function entryButtonSpec(c) {
    var shape = shapeOf(c);
    var sid = shape ? shape.id : "original";
    if (sid === "realda") {
      // 자막 띠: 돌아가기 [730,68,170x46] · 타이틀로 [730,124,170x46] 바로 아래 10px 간격
      return {
        shapeId: "realda",
        x: 730, y: 180, w: 170, h: 46, r: 0,
        fill: shapeColor(c, "menu", "soft"), fillAlpha: 178,
        leftBar: shapeColor(c, "menu", "line"), leftBarW: 2,
        ink: shapeColor(c, "menu", "text"),
        align: "left", padX: 18, size: 20
      };
    }
    if (sid === "realna") {
      // 종이와 패: 돌아가기 [728,66,176x52] · 타이틀로 [728,128,176x52] 바로 아래 10px 간격
      return {
        shapeId: "realna",
        x: 728, y: 190, w: 176, h: 52, inset: 2, r: 0,
        fill: shapeColor(c, "menu", "soft"), fillAlpha: 245,
        border: shapeColor(c, "menu", "line"), borderW: 1,
        leftBar: shapeColor(c, "menu", "pair"), leftBarW: 2,
        ink: shapeColor(c, "menu", "text"),
        align: "left", padX: 18, size: 20
      };
    }
    if (sid === "realga") {
      // 또렷하게: 돌아가기 [728,66,176x52] · 타이틀로 [728,128,176x52] 바로 아래 10px 간격
      return {
        shapeId: "realga",
        x: 728, y: 190, w: 176, h: 52, inset: 5, r: 0,
        outerFill: shapeColor(c, "menu", "desk"), outerAlpha: 235, outerInset: 2,
        fill: shapeColor(c, "menu", "paper"), fillAlpha: 245,
        border: shapeColor(c, "menu", "line"), borderW: 1,
        leftBar: shapeColor(c, "menu", "accentText"), leftBarW: 2,
        ink: shapeColor(c, "menu", "text"),
        align: "left", padX: 16, size: 20
      };
    }
    // 원작(순정 设置.png): 꽃 마스코트([755..920, 180..376])와 설정 틀(y=27..388)을 피한 우측 하단
    var pal = paletteOf(partPaletteId(c, "menu")).modal;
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
      var modBtn = makeButton(spec);
      modBtn._touqiEntryShape = spec.shapeId;
      sysInst.container.addChild(modBtn);
      sysInst._touqiModBtn = modBtn;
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
