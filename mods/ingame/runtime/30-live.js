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
