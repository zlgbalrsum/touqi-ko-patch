  // =========================================================================
  // 85. 게임 설정 화면(`SSystem`)에 `[모드 설정]` 단추 달기
  // =========================================================================
  function attachModButtonToSSystem(sysInst) {
    try {
      if (!sysInst || !sysInst.container) return;
      if (sysInst._touqiModBtn && typeof sysInst.container.removeChild === "function") {
        try {
          sysInst.container.removeChild(sysInst._touqiModBtn);
        } catch (_e) {}
        sysInst._touqiModBtn = null;
      }

      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var btnW = 230;
      var btnH = 48;
      var btnX = Math.floor((gw - btnW) / 2); // 365
      var btnY = 424;

      var pal = paletteOf(cfg.theme).modal;
      var modBtn = makeRoundButton(
        btnX,
        btnY,
        btnW,
        btnH,
        12,
        "모드 설정",
        20,
        pal.btnBg,
        pal.btnBorder,
        pal.btnText,
        function () {
          openModModal(sysInst);
        }
      );
      sysInst.container.addChild(modBtn);
      sysInst._touqiModBtn = modBtn;
    } catch (_e) {}
  }

  function instrumentSSystemInstance(sysInst) {
    try {
      if (!sysInst || sysInst._touqiSSystemInstrumented) return;
      sysInst._touqiSSystemInstrumented = true;
      sysInst._touqiIsSSystem = true;
      sysInst._touqiRefreshModBtn = function () {
        attachModButtonToSSystem(sysInst);
      };

      var origInit = sysInst.init;
      var injected = false;
      var ensureBtn = function () {
        if (injected || sysInst._touqiModBtn || !sysInst.container) return;
        injected = true;
        attachModButtonToSSystem(sysInst);
      };

      if (typeof origInit === "function") {
        sysInst.init = function () {
          var res = origInit.apply(this, arguments);
          ensureBtn();
          return res;
        };
      }

      var origDispose = sysInst.dispose;
      if (typeof origDispose === "function") {
        sysInst.dispose = function () {
          try {
            if (sysInst._touqiModal && typeof sysInst._touqiModal.dispose === "function") {
              if (activeModModal === sysInst._touqiModal) {
                activeModModal = null;
              }
              sysInst._touqiModal.dispose();
              sysInst._touqiModal = null;
            }
          } catch (_e) {}
          return origDispose.apply(this, arguments);
        };
      }

      if (sysInst.container && Array.isArray(sysInst.container.childList) && sysInst.container.childList.length > 0) {
        ensureBtn();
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
          if (!this._touqiModBtn) {
            attachModButtonToSSystem(this);
          }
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
