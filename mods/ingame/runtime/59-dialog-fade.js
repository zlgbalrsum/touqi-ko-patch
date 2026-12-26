  // =========================================================================
  // 59. 대화 창 진하기(dialogOpacity)
  //   이 게임의 대화 창은 이야기가 대사마다 새로 얹는 그림이에요. 한 프레임도 번쩍이지 않게 그림이 놓이는 그 자리에서 옅게 해요.
  //   - 엔진의 node.alpha 는 저장본에 들어가므로 건드리지 않고 화면에만 곱해요
  //   - 글자와 얼굴 그림은 따로 그려져서 그대로예요. 이름표는 거의 다 대화 창 그림에 붙어 있어서, 따로 놓이는 것도 같이 옅게 해요
  //   - 100% 면 원래 함수를 그대로 불러요
  // =========================================================================
  var FADE_WINDOW = /^graphics\/(half\/(直播)?对话框\d|ui\/(对话框|姓名框))\.png$/;
  var fadingBoxes = [];

  function fadeKeep(node, c) {
    if (!FADE_WINDOW.test(normLogicalPath(node._touqiLogicalUrl || node.url))) return 1;
    var pct = Number(c.dialogOpacity);
    return pct > 0 && pct < 100 ? pct / 100 : 1;
  }

  function fadeWatch(node) {
    if (node._fadeWatched || typeof node.setAlpha !== "function") return;
    node._fadeWatched = true;
    var origAlpha = node.setAlpha;
    node.setAlpha = function (a) {
      if (this._fadeRun && this._fadeRun.starting) return origAlpha.apply(this, arguments);
      this._fadeRun = null;
      var keep = this._fadeKeep = fadeKeep(this, cfg);
      if (keep === 1) return origAlpha.apply(this, arguments);
      var res = origAlpha.call(this, a * keep);
      this.alpha = a;
      return res;
    };
    var origFade = node.fadeTo;
    if (typeof origFade !== "function") return;
    node.fadeTo = function (a, ms, done) {
      var keep = this._fadeKeep = fadeKeep(this, cfg);
      this._fadeRun = null;
      if (keep === 1 && (!(ms > 0) || !isFinite(ms) || !FADE_WINDOW.test(normLogicalPath(this._touqiLogicalUrl || this.url)))) {
        return origFade.apply(this, arguments);
      }
      if (!(ms > 0) || !isFinite(ms)) {
        this.setAlpha(a);
        if (typeof done === "function") done();
        return undefined;
      }
      var self = this;
      var run = this._fadeRun = { starting: true, until: Date.now() + Number(ms), alpha: a };
      var args = Array.prototype.slice.call(arguments);
      if (keep !== 1) args[0] = a * keep;
      args[2] = function () {
        if (self._fadeRun === run) finishBoxFade(self);
        if (typeof done === "function") return done.apply(this, arguments);
      };
      try {
        var res = origFade.apply(this, args);
        // 완료 함수에서 다시 새 움직임을 시작했을 수도 있어요.
        if (this._fadeRun === run) {
          run.starting = false;
          this.alpha = a;
          if (fadingBoxes.indexOf(this) === -1) fadingBoxes.push(this);
        }
        return res;
      } catch (err) {
        if (this._fadeRun === run) this._fadeRun = null;
        throw err;
      }
    };
  }

  function finishBoxFade(node) {
    var run = node._fadeRun;
    node._fadeRun = null;
    node.alpha = run.alpha;
    try {
      fadeFit(node);
      if (typeof root.SAL_setMask === "function") skinToneNode(node, cfg);
    } catch (_e) {}
  }

  // 그림이나 설정이 바뀌었을 때 지금 진하기를 다시 맞춰요
  function fadeFit(node) {
    if (!node || !node.element || node.element.disposed || node._fadeRun || typeof node.setAlpha !== "function") return;
    var keep = fadeKeep(node, cfg);
    if (!node._fadeWatched && FADE_WINDOW.test(normLogicalPath(node._touqiLogicalUrl || node.url))) fadeWatch(node);
    if (keep === (node._fadeKeep || 1)) return;
    node.setAlpha(node.alpha);
  }

  if (typeof root.OBitmap === "function") {
    var FadeOrigOBitmap = root.OBitmap;
    var FadeOBitmap = function () {
      FadeOrigOBitmap.apply(this, arguments);
      var origSetUrl = this.setUrl;
      if (typeof origSetUrl !== "function") return;
      this.setUrl = function (url) {
        // 불러오기가 바로 끝나면 엔진이 그 안에서 setAlpha 를 불러요. 그 전에 지켜봐야 해요
        if (!this._fadeWatched && FADE_WINDOW.test(normLogicalPath(url))) fadeWatch(this);
        if (this._fadeRun && this.url !== url) this._fadeRun = null;
        var res = origSetUrl.apply(this, arguments);
        fadeFit(this);
        return res;
      };
      fadeFit(this);
    };
    FadeOBitmap.prototype = FadeOrigOBitmap.prototype;
    root.OBitmap = FadeOBitmap;

    // 새로 놓이는 창은 위에서 맞추고, 여기서는 값이 바뀐 프레임에만 떠 있는 창을 고쳐요
    var fadeShown = FACTORY.dialogOpacity;
    onTick(function (c) {
      // 완료 신호를 주지 않는 판에서도 다음 설정을 받을 수 있게 해요.
      if (fadingBoxes.length) {
        var now = Date.now();
        fadingBoxes = fadingBoxes.filter(function (node) {
          try {
            if (!node._fadeRun || !node.element || node.element.disposed) return false;
            if (now >= node._fadeRun.until) finishBoxFade(node);
            return Boolean(node._fadeRun);
          } catch (_e) { return false; }
        });
      }
      if (c.dialogOpacity === fadeShown) return;
      fadeShown = c.dialogOpacity;
      visitScenePictures(fadeFit);
    });
  }
