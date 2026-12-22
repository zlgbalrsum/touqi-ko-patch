  // =========================================================================
  // 40. 글자 외곽선 실시간 시그널 (`baseColor.a` 미세 구간 인코딩)
  // =========================================================================
  function getTextOutlineAlphaByte(targetCfg) {
    var c = targetCfg || cfg;
    if (c.textOutline === "off") {
      return 250;
    }
    return paletteOf(c.theme).outline[c.textOutline === "strong" ? 1 : 0];
  }

  var colorObjMeta = typeof WeakMap === "function" ? new WeakMap() : null;
  var colorPrimMeta = typeof Map === "function" ? new Map() : null;
  var glyphColorMeta = typeof WeakMap === "function" ? new WeakMap() : null;

  function recordColorMeta(token, r, g, b, a) {
    if (token == null) return;
    var info = {
      r: Number(r) | 0,
      g: Number(g) | 0,
      b: Number(b) | 0,
      a: a == null ? 255 : (Number(a) | 0)
    };
    try {
      if ((typeof token === "object" || typeof token === "function") && colorObjMeta) {
        colorObjMeta.set(token, info);
      } else if (colorPrimMeta) {
        if (colorPrimMeta.size > 512) {
          colorPrimMeta.clear();
        }
        colorPrimMeta.set(token, info);
      }
    } catch (_e) {}
  }

  function lookupColorMeta(token) {
    if (token == null) return null;
    try {
      if (typeof root.OColorVal === "function" && token instanceof root.OColorVal) {
        return {
          r: Number(token.R) | 0,
          g: Number(token.G) | 0,
          b: Number(token.B) | 0,
          a: token.A == null ? 255 : (Number(token.A) | 0)
        };
      }
      if ((typeof token === "object" || typeof token === "function") && colorObjMeta) {
        var found = colorObjMeta.get(token);
        if (found) return found;
        if (typeof token.r === "number" && typeof token.g === "number" && typeof token.b === "number") {
          var aVal = typeof token.a === "number" ? token.a : 255;
          if (aVal <= 1.0 && aVal > 0) aVal = Math.round(aVal * 255);
          return { r: token.r | 0, g: token.g | 0, b: token.b | 0, a: aVal | 0 };
        }
        if (typeof token.R === "number" && typeof token.G === "number" && typeof token.B === "number") {
          var AVal = typeof token.A === "number" ? token.A : 255;
          return { r: token.R | 0, g: token.G | 0, b: token.B | 0, a: AVal | 0 };
        }
      } else if (colorPrimMeta && colorPrimMeta.has(token)) {
        return colorPrimMeta.get(token);
      }
    } catch (_e) {}
    return null;
  }

  var origSALColor = typeof root.SALColor === "function" ? root.SALColor : null;
  function makeSALColor(r, g, b, a) {
    if (!origSALColor) {
      return { r: r | 0, g: g | 0, b: b | 0, a: a == null ? 255 : (a | 0) };
    }
    var res = origSALColor(r, g, b, a);
    recordColorMeta(res, r, g, b, a);
    return res;
  }

  try {
    if (origSALColor) {
      root.SALColor = function (r, g, b, a) {
        return makeSALColor(r, g, b, a);
      };
    }
  } catch (_e) {}

  if (typeof root.OColorVal === "function") {
    var OrigOColorVal = root.OColorVal;
    var WrappedOColorVal = function (t, e, i, s) {
      OrigOColorVal.apply(this, arguments);
      try {
        var origGetColor = this.getColor;
        if (typeof origGetColor === "function") {
          this.getColor = function () {
            var c = origGetColor.apply(this, arguments);
            recordColorMeta(c, this.R, this.G, this.B, this.A);
            return c;
          };
        }
      } catch (_e) {}
    };
    WrappedOColorVal.prototype = OrigOColorVal.prototype;
    root.OColorVal = WrappedOColorVal;
  }

  function encodeOpaqueTextColor(colorArg) {
    try {
      var meta = lookupColorMeta(colorArg);
      if (meta && meta.a >= 253) {
        return makeSALColor(meta.r, meta.g, meta.b, getTextOutlineAlphaByte());
      }
      if (typeof root.OColorVal === "function" && colorArg instanceof root.OColorVal) {
        return colorArg.getColor();
      }
    } catch (_e) {}
    return colorArg;
  }

  if (typeof root.OText === "function") {
    var OrigOText = root.OText;
    var WrappedOText = function (t, i, e) {
      OrigOText.apply(this, arguments);
      try {
        var self = this;
        var origSetColor = this.setColor;
        if (this.useBitmapFont && root.tv && root.tv.data && root.tv.data.System && root.tv.data.System.FontUiColor) {
          var initUi = root.tv.data.System.FontUiColor;
          this._touqiRawColor = initUi;
          if (typeof root.SAL_setTextColor === "function") {
            root.SAL_setTextColor(this.element, encodeOpaqueTextColor(initUi));
          }
        }
        if (typeof origSetColor === "function") {
          this.setColor = function (col) {
            if (self._touqiModUiText) {
              return origSetColor.apply(self, arguments);
            }
            self._touqiRawColor = col;
            var encoded = encodeOpaqueTextColor(col);
            if (typeof root.SAL_setTextColor === "function") {
              root.SAL_setTextColor(self.element, encoded);
              return;
            }
            return origSetColor.call(self, encoded);
          };
        }
      } catch (_e) {}
    };
    WrappedOText.prototype = OrigOText.prototype;
    root.OText = WrappedOText;
  }

  function patchBitmapFontInstance(inst) {
    try {
      if (!inst || inst._touqiModPatched) return;
      inst._touqiModPatched = true;
      if (typeof inst.findBitmapTxt === "function") {
        var origFind = inst.findBitmapTxt;
        inst.findBitmapTxt = function (ch, color) {
          var encoded = encodeOpaqueTextColor(color);
          var el = origFind.call(this, ch, encoded);
          try {
            var meta = lookupColorMeta(color);
            if (el && meta && glyphColorMeta && (typeof el === "object" || typeof el === "function")) {
              glyphColorMeta.set(el, meta);
            }
          } catch (_e) {}
          return el;
        };
      }
    } catch (_e) {}
  }

  try {
    if (root.BitmapFont && typeof root.BitmapFont.getInstance === "function") {
      var origGetBF = root.BitmapFont.getInstance;
      root.BitmapFont.getInstance = function () {
        var inst = origGetBF.apply(this, arguments);
        patchBitmapFontInstance(inst);
        return inst;
      };
      if (root.BitmapFont._instance) {
        patchBitmapFontInstance(root.BitmapFont._instance);
      }
    }
  } catch (_e) {}
