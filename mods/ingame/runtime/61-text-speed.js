  // =========================================================================
  // 61. 대사 속도 (cfg.textSpeed)
  //   엔진의 속도 갈래(talkSpeedType)를 대사 한 줄 그리는 동안만 바꿨다가 바로 되돌려요.
  //   그래서 「원작」 이면 엔진 값에 손대지 않아요. 굴러가는 글(끝맺음 자막)은 늘 원작이에요
  // =========================================================================
  // type: -1 글자마다 쉬기 · 0 한 장면에 한 글자(원작) · 1 한 번에. gap: 글자 사이에 쉬는 장면 수. extra: 한 장면에 더 찍는 글자 수
  var FX_SPEED = {
    slow: { type: -1, gap: 2, extra: 0 },
    fast: { type: 0, gap: 0, extra: 2 },
    instant: { type: 1, gap: 0, extra: 0 }
  };

  function fxWithSpeed(type, fn) {
    var data = null;
    try {
      data = root.GloableData.getInstance();
    } catch (_e) {}
    if (!data) return fn();
    var keep = data.talkSpeedType;
    data.talkSpeedType = type;
    try {
      return fn();
    } finally {
      data.talkSpeedType = keep;
    }
  }

  if (typeof root.CMessage === "function") {
    var FxOrigCMessage = root.CMessage;
    var FxCMessage = function () {
      FxOrigCMessage.apply(this, arguments);
      var self = this;
      var origTalk = this.Talk;
      var origUpdate = this.update;
      var rolling = false;
      var talkFlag;
      var savedGap;
      var gapChanged = false;
      function fitGap(speed) {
        if (!speed) {
          if (gapChanged) self.drawSpeed = savedGap;
          gapChanged = false;
          return;
        }
        if (!gapChanged) savedGap = self.drawSpeed;
        gapChanged = true;
        self.drawSpeed = speed.gap;
      }
      if (typeof origTalk !== "function" || typeof origUpdate !== "function") return;
      this.Talk = function (talk, flag) {
        var args = arguments;
        var speed = FX_SPEED[cfg.textSpeed];
        talkFlag = flag;
        fitGap(null);
        rolling = Boolean(talk && parseInt(talk[17], 10));
        if (!speed || rolling) return origTalk.apply(self, args);
        var res = fxWithSpeed(speed.type, function () { return origTalk.apply(self, args); });
        fitGap(speed);
        return res;
      };
      this.update = function () {
        var args = arguments;
        var speed = FX_SPEED[cfg.textSpeed];
        if (!rolling) fitGap(speed);
        if (!speed || rolling) return origUpdate.apply(self, args);
        var res = fxWithSpeed(speed.type, function () { return origUpdate.apply(self, args); });
        if (typeof self.isTalking !== "function" || typeof self.updateMessage !== "function") return res;
        // 누른 장면에서는 더 찍지 않아요. 한 번 누른 것이 두 번으로 먹지 않게요
        for (var i = 0; i < speed.extra && !root.onTouchClick && !root.keyDownToSkipText && self.isTalking(); i++) {
          fxWithSpeed(speed.type, function () { self.updateMessage(talkFlag); });
        }
        return res;
      };
    };
    FxCMessage.prototype = FxOrigCMessage.prototype;
    root.CMessage = FxCMessage;
  }
