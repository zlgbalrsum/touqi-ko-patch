  // =========================================================================
  // 58. 번쩍임 줄이기(flashLimit). 화면을 덮는 색을 그만큼 옅게 시작해요
  //   색을 어둡게 하면 밝은 장면에서 거꾸로 깜깜해지는 깜빡임이 생겨서, 색은 두고 진하기만 낮춰요.
  //   「번쩍임: 부드럽게」 와 같이 켜도 돼요(둘이 곱해져요)
  // =========================================================================
  onTick(function (c) {
    var canvas = root.tv && root.tv.canvas;
    if (!(c.flashLimit > 0) || !canvas || canvas._skinFlash || typeof canvas.startFlash !== "function") return;
    var orig = canvas.startFlash;
    canvas._skinFlash = true;
    canvas.startFlash = function () {
      var keep = 1 - (Number(cfg.flashLimit) || 0) / 100;
      var setOpacity = root.SAL_setElementOpacity;
      if (keep >= 1 || typeof setOpacity !== "function") return orig.apply(this, arguments);
      var sprite = this.flashSprite;
      root.SAL_setElementOpacity = function (el, a) {
        return setOpacity.call(this, el, el === sprite ? a * keep : a);
      };
      try {
        return orig.apply(this, arguments);
      } finally {
        root.SAL_setElementOpacity = setOpacity;
      }
    };
  });
