  // =========================================================================
  // 62. 메뉴 나타나기 (cfg.menuMotion)
  //   이 게임의 메뉴는 원래 바로 떠요(열 때 쓰는 장면 수가 모두 0). 어두운 화면에서 확 튀지 않게 서서히 띄워요.
  //   이야기 속 화면(포럼 · 쪽지)은 건드리지 않아요
  // =========================================================================
  var FX_MENU_MS = { soft: 200, slow: 450 };

  function fxFadeIn(scene) {
    var ms = FX_MENU_MS[cfg.menuMotion];
    var node = scene.mask || scene.container || scene;
    if (!ms || !node.element || typeof node.fadeTo !== "function") return;
    node.setAlpha(0);
    node.fadeTo(1, ms);
  }

  function fxIsStoryScreen(name, args) {
    if (name !== "SCUI") return false;
    var sys = root.tv && root.tv.data && root.tv.data.System;
    return !sys || Number(args[0]) !== Number(sys.MenuIndex);
  }

  ["SMenu", "SSavefile", "SReplay", "SSystem", "SBGM", "SCG", "SCUI"].forEach(function (name) {
    var Orig = root[name];
    if (typeof Orig !== "function") return;
    var Wrapped = function () {
      Orig.apply(this, arguments);
      try {
        if (fxIsStoryScreen(name, arguments)) return;
        fxFadeIn(this);
        // 그림을 읽느라 화면이 나중에 만들어질 때도 있어요
        var origInit = this.init;
        if (typeof origInit !== "function") return;
        this.init = function () {
          var res = origInit.apply(this, arguments);
          fxFadeIn(this);
          return res;
        };
      } catch (_e) {}
    };
    Wrapped.prototype = Orig.prototype;
    root[name] = Wrapped;
  });
