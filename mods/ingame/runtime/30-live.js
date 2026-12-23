  // =========================================================================
  // 30. 활성 `OBitmap` / `ONButton` / `CMessage` 실시간 갱신 훅
  // =========================================================================
  var activeMessages = [];

  function trackActiveMessage(msg) {
    if (!msg) return;
    if (activeMessages.indexOf(msg) === -1) {
      activeMessages.push(msg);
      if (activeMessages.length > 16) {
        activeMessages.shift();
      }
    }
  }

  function reloadBitmapInstance(bmp) {
    try {
      if (!bmp || !bmp.element) return false;
      var logical = bmp._touqiLogicalUrl || bmp.url;
      if (!logical || typeof logical !== "string") return false;
      if (logical.toLowerCase().indexOf("graphics/") === -1) return false;
      if (typeof root.fileListFatoObj !== "function") return false;

      var nextObj = root.fileListFatoObj(logical);
      var nextImgUrl = nextObj && typeof nextObj.url === "function" ? nextObj.url() : "";
      if (nextImgUrl && nextImgUrl !== bmp.imageUrl) {
        bmp.pathObj = nextObj;
        bmp.imageUrl = nextImgUrl;
        if (typeof root.SAL_resetElement === "function") {
          root.SAL_resetElement(bmp.element, nextImgUrl);
        }
        return true;
      }
    } catch (_e) {}
    return false;
  }

  function reloadButtonInstance(btn) {
    try {
      if (!btn || typeof btn.setInfo !== "function") return false;
      if (!btn._touqiUpLogical && !btn._touqiDownLogical) return false;
      btn.setInfo(btn._touqiUpLogical || "", btn._touqiDownLogical || "", btn._touqiBtnText);
      return true;
    } catch (_e) {}
    return false;
  }

  if (typeof root.OBitmap === "function") {
    var OrigOBitmap = root.OBitmap;
    var WrappedOBitmap = function (t, e, i) {
      OrigOBitmap.apply(this, arguments);
      try {
        this._touqiLogicalUrl = typeof t === "string" ? t : "";
        var origSetUrl = this.setUrl;
        if (typeof origSetUrl === "function") {
          this.setUrl = function (nextUrl) {
            this._touqiLogicalUrl = typeof nextUrl === "string" ? nextUrl : "";
            return origSetUrl.apply(this, arguments);
          };
        }
        this._touqiReload = function () {
          return reloadBitmapInstance(this);
        };
      } catch (_e) {}
    };
    WrappedOBitmap.prototype = OrigOBitmap.prototype;
    root.OBitmap = WrappedOBitmap;
  }

  if (typeof root.ONButton === "function") {
    var OrigONButton = root.ONButton;
    var WrappedONButton = function (t, e, i, s, a) {
      OrigONButton.apply(this, arguments);
      try {
        this._touqiUpLogical = typeof t === "string" ? t : "";
        this._touqiDownLogical = typeof e === "string" ? e : "";
        this._touqiBtnText = i;
        var origSetInfo = this.setInfo;
        if (typeof origSetInfo === "function") {
          this.setInfo = function (u, d, txt) {
            this._touqiUpLogical = typeof u === "string" ? u : "";
            this._touqiDownLogical = typeof d === "string" ? d : "";
            this._touqiBtnText = txt;
            return origSetInfo.apply(this, arguments);
          };
        }
        this._touqiReload = function () {
          return reloadButtonInstance(this);
        };
      } catch (_e) {}
    };
    WrappedONButton.prototype = OrigONButton.prototype;
    root.ONButton = WrappedONButton;
  }

  // 움직이는 그림(눈알 등)은 만들 때 장면마다의 그림 주소를 굳혀요. 그중 모드가 바꾸는 것만 모아 지금 모습을 적어요
  function animationLook(data) {
    var idx = getModIndex();
    var seen = {};
    ((data && data.picList) || []).forEach(function (p) {
      var norm = normLogicalPath("graphics/oafs/" + p);
      if ((idx.eyes && idx.eyes[norm]) || (idx.skin && idx.skin[norm])) seen[norm] = resolveModPath(norm);
    });
    return JSON.stringify(seen);
  }

  // 스킨이 바뀌었으면 떠 있는 움직이는 그림도 새 주소로 다시 만들어요. 모습이 그대로면 손대지 않아요
  function reloadAnimationInstance(ani) {
    try {
      var data = ani._touqiAniData;
      if (!data || !ani.element || !Array.isArray(ani.animationList)) return false;
      var look = animationLook(data);
      if (look === ani._touqiAniLook) return false;
      var made = ani.animationList.map(function (_item, i) {
        var type = ani.typeList[i];
        var frames = data.getActionData(ani.actionList[i]);
        if (type === 0 && frames && frames.length > 1) return null; // 한 번짜리는 다시 만들면 처음부터 또 재생돼요
        return root.SALAnimation(JSON.stringify({ width: data.MaxWidth, height: data.MaxHeight, loop: type === 2 ? 1 : type, frames: frames }));
      });
      ani._touqiAniLook = look;
      made.forEach(function (el, i) {
        if (!el) return;
        var item = ani.animationList[i];
        root.SAL_setElementIndex(ani.element, el, ani.actionList[i]);
        root.SAL_destroyElement(item.animation);
        item.animation = el;
      });
      ani.pauseFollowNameAnimation(ani.followName);
      if (cfg.reduceMotion) fxPlayLoops(ani, false);
      return true;
    } catch (_e) {}
    return false;
  }

  if (typeof root.CAnimation === "function" && typeof root.SALAnimation === "function") {
    var OrigCAnimation = root.CAnimation;
    var WrappedCAnimation = function () {
      OrigCAnimation.apply(this, arguments);
      var origBuild = this.buildAnimation;
      if (typeof origBuild !== "function") return;
      this.buildAnimation = function (data) {
        var res = origBuild.apply(this, arguments);
        try {
          this._touqiAniData = data;
          this._touqiAniLook = animationLook(data);
        } catch (_e) {}
        return res;
      };
      this._touqiReload = function () {
        return reloadAnimationInstance(this);
      };
    };
    WrappedCAnimation.prototype = OrigCAnimation.prototype;
    root.CAnimation = WrappedCAnimation;
  }
