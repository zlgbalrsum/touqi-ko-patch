(function (root) {
  "use strict";

  if (!root || root.__TOUQI_MODS_INSTALLED__) {
    return;
  }
  root.__TOUQI_MODS_INSTALLED__ = true;

  // =========================================================================
  // 1. 상수 · 기본 설정 · 내장 에셋 인덱스 (패처 주입 지점)
  // =========================================================================
  var STORAGE_KEY = "touqi_mod_cfg";
  var QTE_BAR_IMAGE = "限时条A.png";
  var REVERSED_QTE_KEY = "510:5906";
  var CAUTION_SUFFIX = " [신중]";
  var REVERSED_QTE_SUFFIX = " [주의! 누르지 마세요]";

  var CAUTION_TARGETS = {
    "30:100": true,
    "39:151": true,
    "139:126": true,
    "211:1180": true,
    "399:988": true,
    "450:1635": true,
    "501:2975": true,
    "505:795": true,
    "507:69": true,
    "510:5906": true
  };

  var EXISTING_CAUTION_MARKERS = [
    "[신중]",
    "(신중",
    "（신중",
    "[주의",
    "(주의",
    "（慎选",
    "（重要抉择"
  ];

  var REVERSED_QTE_MARKERS = ["奔跑", "달리기"];

  var VALID_THEMES = { original: true, princess: true, daylight: true, pastel: true };
  var VALID_HORROR = { off: true, soft: true, zero: true };
  var VALID_OUTLINE = { off: true, standard: true, strong: true };
  var VALID_QTE = { 0: true, 1: true, 2: true, 3: true };
  var VALID_PARTICLES = { off: true, soft: true, sparkle: true };
  var VALID_MASCOT = { off: true, fox: true, bunny: true, cat: true };
  var VALID_CUTE_AUDIO = { off: true, cute: true, mute_horror: true };

  var MASCOT_SURPRISED_KW = ["?!", "!", "비명", "피", "죽", "무서", "도망", "경고", "[신중]"];
  var MASCOT_HAPPY_KW = ["하하", "히히", "좋아", "고마", "귀여", "웃", "다행", "사랑", "ㅎㅎ", "ㅋㅋ"];
  var MASCOT_SHY_KW = ["...", "……", "미안", "부끄", "졸려", "조용"];

  var FACTORY_DEFAULTS = {
    // 기본 설정 (8종)
    theme: "original",
    ribbon: false,
    replaceEyes: false,
    horrorCalm: "off",
    qteMult: 1,
    cautionHints: false,
    puzzleMoves: false,
    textOutline: "standard",
    // 귀염 꾸미기 (5종)
    cuteParticles: "off",
    cheekBlush: false,
    miniMascot: "off",
    speakerSymbol: false,
    cuteAudio: "off"
  };

  // 패처(patch_ingame_menu.py)가 주입 시 치환하는 경량 기본값/에셋 인덱스 슬롯
  var EMBEDDED_DEFAULTS = /*__TOUQI_MOD_DEFAULTS__*/null;
  var EMBEDDED_INDEX = /*__TOUQI_MOD_INDEX__*/null;

  // 테마별 인게임 모달 팔레트 (R, G, B)
  var MODAL_PALETTES = {
    original: {
      panelBg: [30, 32, 40],
      headerBg: [44, 47, 60],
      border: [104, 110, 134],
      divider: [68, 72, 90],
      text: [242, 243, 248],
      muted: [176, 182, 200],
      pillBg: [48, 51, 64],
      pillBorder: [84, 90, 112],
      pillActiveBg: [194, 72, 92],
      pillActiveBorder: [245, 168, 180],
      pillActiveText: [255, 255, 255],
      btnBg: [52, 56, 72],
      btnBorder: [130, 138, 166],
      btnText: [246, 246, 252],
      primaryBg: [194, 72, 92],
      primaryBorder: [248, 184, 194],
      primaryText: [255, 255, 255]
    },
    princess: {
      panelBg: [255, 245, 249],
      headerBg: [248, 214, 228],
      border: [214, 161, 112],
      divider: [238, 198, 214],
      text: [74, 34, 56],
      muted: [128, 74, 104],
      pillBg: [252, 228, 238],
      pillBorder: [224, 174, 194],
      pillActiveBg: [196, 86, 134],
      pillActiveBorder: [214, 161, 112],
      pillActiveText: [255, 250, 252],
      btnBg: [252, 232, 241],
      btnBorder: [214, 161, 112],
      btnText: [88, 38, 64],
      primaryBg: [196, 86, 134],
      primaryBorder: [214, 161, 112],
      primaryText: [255, 252, 254]
    },
    daylight: {
      panelBg: [251, 245, 232],
      headerBg: [238, 226, 202],
      border: [197, 150, 96],
      divider: [220, 206, 180],
      text: [56, 42, 32],
      muted: [112, 90, 72],
      pillBg: [243, 234, 214],
      pillBorder: [204, 178, 142],
      pillActiveBg: [118, 152, 124],
      pillActiveBorder: [197, 150, 96],
      pillActiveText: [255, 253, 248],
      btnBg: [246, 238, 220],
      btnBorder: [197, 150, 96],
      btnText: [64, 48, 36],
      primaryBg: [118, 152, 124],
      primaryBorder: [184, 140, 88],
      primaryText: [255, 253, 248]
    },
    pastel: {
      panelBg: [238, 249, 246],
      headerBg: [226, 218, 247],
      border: [164, 158, 206],
      divider: [202, 214, 232],
      text: [42, 40, 82],
      muted: [94, 90, 136],
      pillBg: [222, 244, 238],
      pillBorder: [176, 174, 214],
      pillActiveBg: [132, 122, 194],
      pillActiveBorder: [116, 196, 188],
      pillActiveText: [255, 255, 255],
      btnBg: [232, 242, 250],
      btnBorder: [158, 154, 204],
      btnText: [46, 44, 90],
      primaryBg: [132, 122, 194],
      primaryBorder: [120, 196, 190],
      primaryText: [255, 255, 255]
    }
  };

  // =========================================================================
  // 2. 상태 관리 · 설정 정규화 · 영구 저장 (`SAL_getStorage` / `SAL_setStorage`)
  // =========================================================================
  function cloneObj(src) {
    var out = {};
    if (!src || typeof src !== "object") {
      return out;
    }
    for (var k in src) {
      if (Object.prototype.hasOwnProperty.call(src, k)) {
        out[k] = src[k];
      }
    }
    return out;
  }

  function sanitizeCfg(raw) {
    var base = cloneObj(FACTORY_DEFAULTS);
    if (!raw || typeof raw !== "object") {
      return base;
    }
    try {
      var t = String(raw.theme || base.theme).toLowerCase();
      if (t === "dark") t = "original";
      if (t === "sunshine") t = "daylight";
      if (t === "mint") t = "pastel";
      base.theme = VALID_THEMES[t] ? t : "original";

      base.ribbon = Boolean(raw.ribbon);
      base.replaceEyes = Boolean(raw.replaceEyes);

      var hc = String(raw.horrorCalm || base.horrorCalm).toLowerCase();
      base.horrorCalm = VALID_HORROR[hc] ? hc : "off";

      var qm = Number(raw.qteMult);
      if (!isFinite(qm) || !VALID_QTE[qm]) {
        qm = 1;
      }
      base.qteMult = qm;

      base.cautionHints = Boolean(raw.cautionHints);
      base.puzzleMoves = Boolean(raw.puzzleMoves);

      var to = raw.textOutline;
      if (typeof to === "boolean") {
        to = to ? "standard" : "off";
      }
      var tos = String(to != null ? to : base.textOutline).toLowerCase();
      base.textOutline = VALID_OUTLINE[tos] ? tos : "standard";

      // 귀염 꾸미기 5종 (기존 저장본과 100% 하위 호환)
      var cp = String(raw.cuteParticles != null ? raw.cuteParticles : base.cuteParticles).toLowerCase();
      base.cuteParticles = VALID_PARTICLES[cp] ? cp : "off";

      var rawStickers = raw.cheekBlush != null ? raw.cheekBlush : raw.emotionStickers;
      base.cheekBlush = Boolean(rawStickers);

      var mm = String(raw.miniMascot != null ? raw.miniMascot : base.miniMascot).toLowerCase();
      base.miniMascot = VALID_MASCOT[mm] ? mm : "off";

      base.speakerSymbol = Boolean(raw.speakerSymbol);

      var ca = String(raw.cuteAudio != null ? raw.cuteAudio : base.cuteAudio).toLowerCase();
      base.cuteAudio = VALID_CUTE_AUDIO[ca] ? ca : "off";
    } catch (_e) {}
    return base;
  }

  var cfg = sanitizeCfg(EMBEDDED_DEFAULTS || FACTORY_DEFAULTS);
  var activeModModal = null;

  function applyStoredRaw(raw) {
    try {
      if (!raw) return;
      var parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (parsed && typeof parsed === "object") {
        cfg = sanitizeCfg(parsed);
      }
    } catch (_e) {}
  }

  function loadCfgFromStorage() {
    try {
      if (typeof root.SAL_getStorage === "function") {
        var ret = root.SAL_getStorage(STORAGE_KEY, function (val) {
          applyStoredRaw(val);
        });
        if (ret != null && ret !== "") {
          applyStoredRaw(ret);
        }
      }
    } catch (_e) {}
    return cfg;
  }

  function saveCfgToStorage(nextCfg) {
    try {
      cfg = sanitizeCfg(nextCfg || cfg);
      if (typeof root.SAL_setStorage === "function") {
        root.SAL_setStorage(STORAGE_KEY, JSON.stringify(cfg));
      }
    } catch (_e) {}
    return cfg;
  }

  loadCfgFromStorage();

  // =========================================================================
  // 3. 느슨한 모드 에셋 경로 해결 (`Asset/mod/...` & `mod/...` 자동 탐지)
  // =========================================================================
  var detectedPrefix = null; // "Asset/mod/" 또는 "mod/"
  var PREFIX_CANDIDATES = ["Asset/mod/", "mod/"];
  var impactResolvedUrls = {}; // 원본 CDN/로컬 URL -> true (impact_se 볼륨 감쇄 추적)

  var cachedAudioIndexRef = null;
  var audioSets = { ui: {}, hs: {}, hb: {}, im: {} };

  function getModIndex() {
    var idx = EMBEDDED_INDEX || root.__TOUQI_MOD_INDEX__;
    if (idx && typeof idx === "object") {
      return idx;
    }
    return { standing: {}, ribbon: {}, eyes: {}, skin: {}, symbols: null, audio: null };
  }

  function normLogicalPath(p) {
    if (!p || typeof p !== "string") return "";
    return p.replace(/\\/g, "/").replace(/\/+/g, "/").replace(/^\/+/, "").toLowerCase();
  }

  function ensureAudioLookup() {
    var idx = getModIndex();
    var aud = idx.audio || null;
    if (aud === cachedAudioIndexRef) {
      return audioSets;
    }
    cachedAudioIndexRef = aud;
    var ui = {};
    var hs = {};
    var hb = {};
    var im = {};
    try {
      if (aud && typeof aud === "object") {
        var rawUi = aud.ui || aud.ui_se_map || {};
        for (var k in rawUi) {
          if (Object.prototype.hasOwnProperty.call(rawUi, k)) {
            ui[normLogicalPath(k)] = String(rawUi[k]);
          }
        }
        var hsList = aud.hs || aud.horror_se || [];
        for (var i = 0; i < hsList.length; i++) {
          hs[normLogicalPath(hsList[i])] = true;
        }
        var hbList = aud.hb || aud.horror_bgs || [];
        for (var j = 0; j < hbList.length; j++) {
          hb[normLogicalPath(hbList[j])] = true;
        }
        var imList = aud.im || aud.impact_se || [];
        for (var m = 0; m < imList.length; m++) {
          im[normLogicalPath(imList[m])] = true;
        }
      }
    } catch (_e) {}
    audioSets = { ui: ui, hs: hs, hb: hb, im: im };
    return audioSets;
  }

  function checkDiskExist(fullPath) {
    try {
      if (typeof root.isLocalFileExist === "function") {
        return Boolean(root.isLocalFileExist(fullPath));
      }
    } catch (_e) {}
    return false;
  }

  function probeModFile(subRel) {
    if (!subRel || typeof root.isLocalFileExist !== "function") {
      return "";
    }
    if (detectedPrefix) {
      var p1 = detectedPrefix + subRel;
      if (checkDiskExist(p1)) {
        return p1;
      }
    }
    for (var i = 0; i < PREFIX_CANDIDATES.length; i++) {
      var pref = PREFIX_CANDIDATES[i];
      if (pref === detectedPrefix) continue;
      var full = pref + subRel;
      if (checkDiskExist(full)) {
        detectedPrefix = pref;
        return full;
      }
    }
    return "";
  }

  function resolveStandingFileName(idx, norm, specificMapKey) {
    if (specificMapKey && idx[specificMapKey] && idx[specificMapKey][norm]) {
      return idx[specificMapKey][norm];
    }
    if (idx.standing && idx.standing[norm]) {
      return idx.standing[norm];
    }
    if (idx.ribbon && idx.ribbon[norm]) {
      return idx.ribbon[norm];
    }
    return "";
  }

  function resolveAudioModPath(norm) {
    if (cfg.cuteAudio === "off") return "";
    var sets = ensureAudioLookup();
    // 1) 귀여운 UI 효과음 교체 (cute / mute_horror 공용)
    if (sets.ui[norm]) {
      var uiHit = probeModFile("audio/" + sets.ui[norm]);
      if (uiHit) return uiHit;
    }
    // 2) 공포 SE 20종 & 공포 BGS 3종
    if (sets.hs[norm] || sets.hb[norm]) {
      var targetFile = cfg.cuteAudio === "mute_horror" ? "silence.mp3" : "horror_soft_chime.mp3";
      var hHit = probeModFile("audio/" + targetFile);
      if (hHit) return hHit;
    }
    return "";
  }

  function resolveModPath(logicalPath) {
    try {
      var norm = normLogicalPath(logicalPath);
      if (!norm) return "";

      // 오디오 경로 분기 (`audio/se/...`, `audio/bgs/...`)
      if (norm.indexOf("audio/") === 0) {
        return resolveAudioModPath(norm);
      }

      var idx = getModIndex();

      // 1순위: 스탠딩 리본 × 표정 스티커 4조합 우선순위
      //   ribbon && cheekBlush  -> ribbon_blush/<file> (미존재 시 ribbon/<file> 폴백)
      //   !ribbon && cheekBlush -> blush/<file>
      //   ribbon && !cheekBlush -> ribbon/<file>
      if (cfg.ribbon && cfg.cheekBlush) {
        var rbName = resolveStandingFileName(idx, norm, "ribbon_blush");
        if (rbName) {
          var rbHit = probeModFile("ribbon_blush/" + rbName);
          if (rbHit) return rbHit;
          var rFallbackName = resolveStandingFileName(idx, norm, "ribbon");
          if (rFallbackName) {
            var rfHit = probeModFile("ribbon/" + rFallbackName);
            if (rfHit) return rfHit;
          }
        }
      } else if (!cfg.ribbon && cfg.cheekBlush) {
        var bName = resolveStandingFileName(idx, norm, "blush");
        if (bName) {
          var bHit = probeModFile("blush/" + bName);
          if (bHit) return bHit;
        }
      } else if (cfg.ribbon && !cfg.cheekBlush) {
        var rName = resolveStandingFileName(idx, norm, "ribbon");
        if (rName) {
          var rHit = probeModFile("ribbon/" + rName);
          if (rHit) return rHit;
        }
      }

      // 2순위: 공포 눈알 -> 장미·반짝이 (original 테마일 때는 princess 세트 사용)
      if (cfg.replaceEyes && idx.eyes && idx.eyes[norm]) {
        var eyeTheme = cfg.theme === "original" ? "princess" : cfg.theme;
        var eHit = probeModFile("eyes_" + eyeTheme + "/" + idx.eyes[norm]);
        if (eHit) return eHit;
      }

      // 3순위: 테마 UI 스킨 (original 제외)
      if (cfg.theme !== "original" && idx.skin && idx.skin[norm]) {
        var sHit = probeModFile("skin_" + cfg.theme + "/" + idx.skin[norm]);
        if (sHit) return sHit;
      }
    } catch (_e) {}
    return "";
  }

  // `fileListFato` / `fileListFatoObj` 후킹
  if (typeof root.fileListFato === "function") {
    var origFileListFato = root.fileListFato;
    root.fileListFato = function (t) {
      try {
        var modPath = resolveModPath(t);
        if (modPath) {
          return modPath;
        }
      } catch (_e) {}
      var origRes = origFileListFato.apply(this, arguments);
      try {
        if (typeof t === "string" && origRes) {
          var norm = normLogicalPath(t);
          if (norm.indexOf("audio/") === 0 && ensureAudioLookup().im[norm]) {
            impactResolvedUrls[origRes] = true;
          }
        }
      } catch (_e) {}
      return origRes;
    };
  }

  if (typeof root.fileListFatoObj === "function") {
    var origFileListFatoObj = root.fileListFatoObj;
    root.fileListFatoObj = function (t) {
      var origObj = origFileListFatoObj.apply(this, arguments);
      try {
        var modPath = resolveModPath(t);
        if (modPath) {
          return {
            fileName: origObj && origObj.fileName ? origObj.fileName : normLogicalPath(t),
            fileSize: origObj && origObj.fileSize ? origObj.fileSize : 0,
            md5: origObj && origObj.md5 ? origObj.md5 : "",
            obj: origObj && origObj.obj ? origObj.obj : { w: -1, h: -1 },
            url: function () {
              return modPath;
            },
            _touqiModRedirect: true
          };
        }
      } catch (_e) {}
      return origObj;
    };
  }

  // =========================================================================
  // 4. 활성 `OBitmap` / `ONButton` / `CMessage` 실시간 갱신 훅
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

  // =========================================================================
  // 5. 글자 외곽선 실시간 시그널 (`baseColor.a` 미세 구간 인코딩)
  // =========================================================================
  function getTextOutlineAlphaByte(targetCfg) {
    var c = targetCfg || cfg;
    if (c.textOutline === "off") {
      return 250;
    }
    var isStrong = c.textOutline === "strong";
    if (c.theme === "princess") {
      return isStrong ? 249 : 253;
    }
    if (c.theme === "daylight") {
      return isStrong ? 248 : 252;
    }
    if (c.theme === "pastel") {
      return isStrong ? 247 : 251;
    }
    return isStrong ? 254 : 255;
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

  // =========================================================================
  // 6. 귀염 꾸미기 실시간 시스템 (파티클 · 클릭 버스트 · 마스코트 · 화자 심볼 · 하트 커서 · 오디오)
  // =========================================================================
  var cuteOverlay = null;      // 비차단 오버레이 (z=6150, mouseEnable=false)
  var mascotLayer = null;      // 클릭 가능 마스코트 전용 소형 컨테이너 (z=6155)
  var mascotSprite = null;
  var mascotUrlApplied = "";

  var cursorSprite = null;
  var cursorUrlApplied = "";

  var symbolSprite = null;
  var symbolUrlApplied = "";

  var ambientPool = [];
  var burstPool = [];
  var MAX_AMBIENT = 16;
  var MAX_BURST = 12;

  var cuteTick = 0;
  var lastBurstMs = 0;
  var prevOnTouchDown = false;
  var mascotClickGuardFrames = 0;

  var mascotState = {
    expr: "normal",
    holdFrames: 0,
    idleFrames: 0,
    nextWinkFrames: 240,
    jumpPhase: 0,
    clickToggle: false,
    x: 760,
    y: 282,
    w: 96,
    h: 104,
    visible: false
  };

  function consumeMascotTouch() {
    mascotClickGuardFrames = 3;
    try {
      root.onTouchClick = false;
      root.onTouchDown = false;
      root.onTouchUp = false;
      root.onTouchImageClick = false;
    } catch (_e) {}
  }

  function isPointInVisibleMascot(clientX, clientY) {
    if (!mascotState.visible || cfg.miniMascot === "off" || activeModModal) {
      return false;
    }
    var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
    var lx = clientX - gx;
    var ly = clientY;
    return (
      lx >= mascotState.x &&
      lx <= mascotState.x + mascotState.w &&
      ly >= mascotState.y &&
      ly <= mascotState.y + mascotState.h
    );
  }

  function setMascotLayerActive(visible) {
    if (!mascotLayer) return;
    var flag = Boolean(visible);
    setNodeVisible(mascotLayer, flag);
    // ODisplayObject.setBlockTouch는 SAL_addClick을 덮어쓸 수 있으므로 네이티브 플래그만 직접 갱신
    mascotLayer.block = flag;
    try {
      if (mascotLayer.element && typeof root.SAL_setElementBlockTouch === "function") {
        root.SAL_setElementBlockTouch(mascotLayer.element, flag);
      }
    } catch (_e) {}
  }

  function getActiveDialogueMessage() {
    try {
      if (activeModModal) return null;
      var tvObj = root.tv;
      if (!tvObj || !tvObj.scene) return null;
      if (typeof root.SGame === "function" && !(tvObj.scene instanceof root.SGame)) {
        return null;
      }
      var msgs = tvObj.canvas && tvObj.canvas.message;
      if (!Array.isArray(msgs) || msgs.length === 0) return null;
      var idx = typeof tvObj.canvas.msgIndex === "number" ? tvObj.canvas.msgIndex : 0;
      var cm = msgs[idx] || msgs[0];
      if (!cm || !cm.view || !cm.view.visible) return null;
      if (typeof cm.isShowing !== "function" || !cm.isShowing()) return null;
      return cm;
    } catch (_e) {
      return null;
    }
  }

  function setNodeVisible(node, flag) {
    if (!node) return;
    try {
      if (typeof node.setVisible === "function") {
        node.setVisible(Boolean(flag));
      } else {
        node.visible = Boolean(flag);
        if (node.element && typeof root.SAL_setElementVisible === "function") {
          root.SAL_setElementVisible(node.element, Boolean(flag));
        }
      }
    } catch (_e) {}
  }

  function setNodeAlpha(node, alpha) {
    if (!node) return;
    try {
      if (typeof node.setAlpha === "function") {
        node.setAlpha(alpha);
      } else {
        node.alpha = alpha;
        if (node.element && typeof root.SAL_setElementOpacity === "function") {
          root.SAL_setElementOpacity(node.element, alpha);
        }
      }
    } catch (_e) {}
  }

  function setNodeScale(node, sx, sy) {
    if (!node) return;
    try {
      if (typeof node.setScale === "function") {
        node.setScale(sx, sy);
      } else {
        node.scale_x = sx;
        node.scale_y = sy;
      }
    } catch (_e) {}
  }

  function setNodeRotation(node, deg) {
    if (!node) return;
    try {
      if (typeof node.setRotation === "function") {
        node.setRotation(deg);
      } else {
        node.rotation = deg;
      }
    } catch (_e) {}
  }

  function setSpriteDirectPath(bmp, path) {
    if (!bmp || !path) return;
    try {
      if (bmp.imageUrl !== path) {
        bmp.url = path;
        bmp.imageUrl = path;
        if (typeof root.SAL_resetElement === "function") {
          root.SAL_resetElement(bmp.element, path);
        }
      }
    } catch (_e) {}
  }

  function ensureCuteOverlay() {
    try {
      if (cuteOverlay && cuteOverlay.element && !cuteOverlay.element.disposed) {
        return cuteOverlay;
      }
      if (typeof root.OContainer !== "function" || typeof root.OBitmap !== "function") {
        return null;
      }
      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
      var gx = typeof root.gGameX === "number" ? root.gGameX : 0;

      cuteOverlay = new root.OContainer(gw, gh);
      cuteOverlay.setPosition(gx, 0);
      if (typeof cuteOverlay.setBlockTouch === "function") {
        cuteOverlay.setBlockTouch(false);
      }
      if (typeof cuteOverlay.setMouseEnable === "function") {
        cuteOverlay.setMouseEnable(false);
      }
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, cuteOverlay.element, 6150);
      }

      ambientPool = [];
      burstPool = [];
      cursorSprite = null;
      cursorUrlApplied = "";
      symbolSprite = null;
      symbolUrlApplied = "";
      return cuteOverlay;
    } catch (_e) {
      return null;
    }
  }

  function ensureMascotLayer() {
    try {
      if (mascotLayer && mascotLayer.element && !mascotLayer.element.disposed && mascotSprite) {
        return mascotLayer;
      }
      if (typeof root.OContainer !== "function" || typeof root.OBitmap !== "function") {
        return null;
      }
      // 마스코트 크기(96x104) 소형 컨테이너 + blockTouch=true로 아래 대화창 터치 통과 차단
      mascotLayer = new root.OContainer(mascotState.w, mascotState.h);
      mascotLayer.setPosition(mascotState.x, mascotState.y);
      if (typeof mascotLayer.setBlockTouch === "function") {
        mascotLayer.setBlockTouch(true);
      }
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, mascotLayer.element, 6155);
      }
      mascotSprite = new root.OBitmap("");
      mascotSprite.setPosition(0, 0);
      mascotLayer.addChild(mascotSprite);
      mascotUrlApplied = "";

      var touchGuard = function () {
        consumeMascotTouch();
      };
      var clickHandler = function () {
        consumeMascotTouch();
        handleMascotClick();
      };
      if (typeof root.SAL_addTouchDown === "function") {
        root.SAL_addTouchDown(mascotLayer.element, touchGuard);
      }
      if (typeof root.SAL_addTouchUp === "function") {
        root.SAL_addTouchUp(mascotLayer.element, touchGuard);
      }
      if (typeof root.SAL_addClick === "function") {
        root.SAL_addClick(mascotLayer.element, clickHandler);
      }
      mascotLayer._touqiTouchGuard = touchGuard;
      mascotLayer._touqiClick = clickHandler;
      setMascotLayerActive(false);
      return mascotLayer;
    } catch (_e) {
      return null;
    }
  }

  function resolveMascotSpritePath(kind, expr) {
    if (!kind || kind === "off") return "";
    var p1 = probeModFile("cute/mascot_" + kind + "_" + expr + ".png");
    if (p1) return p1;
    if (expr !== "normal") {
      var p2 = probeModFile("cute/mascot_" + kind + "_normal.png");
      if (p2) return p2;
    }
    return probeModFile("cute/mascot_" + kind + ".png");
  }

  function setMascotExpr(expr, holdFrames) {
    mascotState.expr = expr || "normal";
    mascotState.holdFrames = Math.max(0, Number(holdFrames) || 0);
    if (expr !== "shy") {
      mascotState.idleFrames = 0;
    }
  }

  function triggerMascotSurprised() {
    if (cfg.miniMascot === "off") return;
    setMascotExpr("surprised", 132);
    mascotState.jumpPhase = Math.max(mascotState.jumpPhase, 0.75);
  }

  function spawnHeartFloatAboveMascot() {
    try {
      var ov = ensureCuteOverlay();
      if (!ov) return;
      var heartPath = probeModFile("cute/pop_heart.png");
      if (!heartPath) return;
      ensureBurstPool(ov);
      var spawned = 0;
      for (var i = 0; i < burstPool.length && spawned < 3; i++) {
        var b = burstPool[i];
        if (!b.active) {
          b.active = true;
          b.x = mascotState.x + 28 + (spawned - 1) * 18;
          b.y = mascotState.y + 8;
          b.vx = (spawned - 1) * 0.65;
          b.vy = -1.6 - spawned * 0.25;
          b.gravity = 0.015;
          b.life = 0;
          b.maxLife = 42;
          b.scale = 0.85;
          setSpriteDirectPath(b.bmp, heartPath);
          b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
          setNodeScale(b.bmp, b.scale, b.scale);
          setNodeAlpha(b.bmp, 0.95);
          setNodeVisible(b.bmp, true);
          spawned++;
        }
      }
    } catch (_e) {}
  }

  function handleMascotClick() {
    try {
      if (cfg.miniMascot === "off") return;
      consumeMascotTouch();
      mascotState.clickToggle = !mascotState.clickToggle;
      setMascotExpr(mascotState.clickToggle ? "love" : "happy", 96);
      mascotState.jumpPhase = 1.0;
      spawnHeartFloatAboveMascot();
      if (cfg.cuteAudio !== "off" && root.oaudio && typeof root.oaudio.playSE === "function") {
        var boopPath = probeModFile("audio/mascot_boop.mp3");
        if (boopPath) {
          root.oaudio.playSE(boopPath, 75);
        }
      }
    } catch (_e) {}
  }

  function detectDialogueEmotion(text) {
    if (!text || typeof text !== "string") return "";
    for (var i = 0; i < MASCOT_SURPRISED_KW.length; i++) {
      if (text.indexOf(MASCOT_SURPRISED_KW[i]) !== -1) return "surprised";
    }
    for (var j = 0; j < MASCOT_HAPPY_KW.length; j++) {
      if (text.indexOf(MASCOT_HAPPY_KW[j]) !== -1) return "happy";
    }
    for (var k = 0; k < MASCOT_SHY_KW.length; k++) {
      if (text.indexOf(MASCOT_SHY_KW[k]) !== -1) return "shy";
    }
    return "";
  }

  function onDialogueTalk(cm, talkArgs) {
    try {
      if (cm) {
        cm._touqiSpeakerRaw = talkArgs && typeof talkArgs[0] === "string" ? talkArgs[0] : "";
        cm._touqiSpeakerText = cm.nameText && typeof cm.nameText.text === "string" ? cm.nameText.text : "";
      }
      if (cfg.miniMascot !== "off") {
        mascotState.idleFrames = 0;
        mascotState.jumpPhase = 0.65;
        var bodyText = talkArgs && typeof talkArgs[2] === "string" ? talkArgs[2] : "";
        var emo = detectDialogueEmotion(bodyText);
        if (emo === "surprised") {
          setMascotExpr("surprised", 132);
        } else if (emo === "happy") {
          setMascotExpr("happy", 120);
        } else if (emo === "shy") {
          setMascotExpr("shy", 120);
        } else if (mascotState.expr === "shy" && mascotState.holdFrames <= 0) {
          mascotState.expr = "normal";
        }
      }
    } catch (_e) {}
  }

  function cleanSpeakerName(s) {
    if (!s || typeof s !== "string") return "";
    return s.replace(/\\c\[[^\]]*\]/gi, "").replace(/^\s+|\s+$/g, "");
  }

  function resolveSpeakerSymbolKey(displayName, rawName) {
    try {
      var d = cleanSpeakerName(displayName);
      var r = cleanSpeakerName(rawName);
      if (!d && !r) return "";
      var idx = getModIndex();
      var sym = idx.symbols;
      if (!sym || typeof sym !== "object") {
        return "default";
      }
      var exact = sym.e || sym.exact || {};
      var contains = sym.c || sym.contains || [];
      var defKey = sym.d || sym.default_symbol || "default";

      var cands = [];
      if (d) cands.push(d);
      if (r && r !== d) cands.push(r);

      for (var i = 0; i < cands.length; i++) {
        var c = cands[i];
        if (Object.prototype.hasOwnProperty.call(exact, c)) {
          return exact[c];
        }
      }
      for (var j = 0; j < cands.length; j++) {
        var c2 = cands[j];
        for (var k = 0; k < contains.length; k++) {
          var pair = contains[k];
          if (pair && pair[0] && c2.indexOf(pair[0]) !== -1) {
            return pair[1];
          }
        }
      }
      return defKey;
    } catch (_e) {
      return "";
    }
  }

  function ensureAmbientPool(ov) {
    if (ambientPool.length >= MAX_AMBIENT) return;
    var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
    var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
    while (ambientPool.length < MAX_AMBIENT) {
      var bmp = new root.OBitmap("");
      setNodeVisible(bmp, false);
      ov.addChild(bmp);
      var idx = ambientPool.length;
      ambientPool.push({
        bmp: bmp,
        isSparkle: idx % 3 === 0,
        x: Math.random() * gw,
        y: Math.random() * gh,
        vy: 0.45 + Math.random() * 0.55,
        phase: Math.random() * Math.PI * 2,
        sway: 0.35 + Math.random() * 0.55,
        rot: Math.random() * 360,
        vrot: (Math.random() - 0.5) * 1.4,
        scale: 0.65 + Math.random() * 0.35,
        baseAlpha: 0.55 + Math.random() * 0.3
      });
    }
  }

  function ensureBurstPool(ov) {
    if (burstPool.length >= MAX_BURST) return;
    while (burstPool.length < MAX_BURST) {
      var bmp = new root.OBitmap("");
      setNodeVisible(bmp, false);
      ov.addChild(bmp);
      burstPool.push({
        bmp: bmp,
        active: false,
        x: 0,
        y: 0,
        vx: 0,
        vy: 0,
        gravity: 0.08,
        life: 0,
        maxLife: 28,
        scale: 0.8
      });
    }
  }

  function spawnClickBurst(x, y) {
    try {
      if (cfg.cuteParticles === "off") return;
      var now = Date.now();
      if (now - lastBurstMs < 40) return;
      lastBurstMs = now;

      var ov = ensureCuteOverlay();
      if (!ov) return;
      var heartPath = probeModFile("cute/pop_heart.png");
      var starPath = probeModFile("cute/sparkle_stars.png");
      if (!heartPath && !starPath) return;

      ensureBurstPool(ov);
      var count = cfg.cuteParticles === "sparkle" ? 5 : 3;
      var spawned = 0;
      for (var i = 0; i < burstPool.length && spawned < count; i++) {
        var b = burstPool[i];
        if (!b.active) {
          var angle = (Math.PI * 2 * spawned) / count - Math.PI / 2 + (Math.random() - 0.5) * 0.4;
          var speed = 1.6 + Math.random() * 1.4;
          var chosen = spawned % 2 === 0 ? (heartPath || starPath) : (starPath || heartPath);
          b.active = true;
          b.x = x - 11;
          b.y = y - 11;
          b.vx = Math.cos(angle) * speed;
          b.vy = Math.sin(angle) * speed - 0.9;
          b.gravity = 0.07;
          b.life = 0;
          b.maxLife = 26 + Math.floor(Math.random() * 8);
          b.scale = 0.75 + Math.random() * 0.35;
          setSpriteDirectPath(b.bmp, chosen);
          b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
          setNodeScale(b.bmp, b.scale, b.scale);
          setNodeAlpha(b.bmp, 0.95);
          setNodeVisible(b.bmp, true);
          spawned++;
        }
      }
    } catch (_e) {}
  }

  function updateAmbientParticles() {
    if (cfg.cuteParticles === "off") {
      for (var i = 0; i < ambientPool.length; i++) {
        setNodeVisible(ambientPool[i].bmp, false);
      }
      return;
    }
    var ov = ensureCuteOverlay();
    if (!ov) return;
    var petalPath = probeModFile("cute/petal_sakura.png");
    var starPath = probeModFile("cute/sparkle_stars.png");
    if (!petalPath && !starPath) return;

    ensureAmbientPool(ov);
    var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
    var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
    var activeCount = cfg.cuteParticles === "sparkle" ? 16 : 8;
    var speedMul = cfg.cuteParticles === "sparkle" ? 1.2 : 0.85;

    for (var j = 0; j < ambientPool.length; j++) {
      var p = ambientPool[j];
      if (j >= activeCount) {
        setNodeVisible(p.bmp, false);
        continue;
      }
      var useStar = cfg.cuteParticles === "sparkle" ? (j % 2 === 1) : p.isSparkle;
      var spritePath = useStar ? (starPath || petalPath) : (petalPath || starPath);
      setSpriteDirectPath(p.bmp, spritePath);

      p.phase += 0.035;
      p.x += Math.sin(p.phase) * p.sway * speedMul;
      p.y += p.vy * speedMul;
      p.rot = (p.rot + p.vrot) % 360;
      if (p.y > gh + 24) {
        p.y = -24;
        p.x = Math.random() * gw;
      }
      if (p.x < -28) p.x = gw + 24;
      if (p.x > gw + 28) p.x = -24;

      var alpha = useStar
        ? p.baseAlpha * (0.55 + 0.45 * Math.sin(cuteTick * 0.1 + j))
        : p.baseAlpha;
      p.bmp.setPosition(Math.round(p.x), Math.round(p.y));
      setNodeScale(p.bmp, p.scale, p.scale);
      setNodeRotation(p.bmp, p.rot);
      setNodeAlpha(p.bmp, Math.max(0.15, Math.min(1, alpha)));
      setNodeVisible(p.bmp, true);
    }
  }

  function updateBurstParticles() {
    for (var i = 0; i < burstPool.length; i++) {
      var b = burstPool[i];
      if (!b.active) continue;
      b.life += 1;
      if (b.life >= b.maxLife) {
        b.active = false;
        setNodeVisible(b.bmp, false);
        continue;
      }
      b.x += b.vx;
      b.y += b.vy;
      b.vy += b.gravity;
      var ratio = 1 - b.life / b.maxLife;
      b.bmp.setPosition(Math.round(b.x), Math.round(b.y));
      setNodeAlpha(b.bmp, Math.max(0, ratio));
      setNodeScale(b.bmp, b.scale * (0.85 + 0.25 * (1 - ratio)), b.scale * (0.85 + 0.25 * (1 - ratio)));
    }
  }

  function computeMascotBaseX(activeCm) {
    // 1) 화자 이름표 X 좌표로 좌/우 화자 모드 우선 판별
    //    - nameText.x < 420: 좌측 이름표 + 우측 스탠딩(예: 女主 x≈664..855) + 좌측 원형 아이콘(x≈110..256)
    //      -> 중앙 리본(x≈454..506)과 우측 스탠딩(664+) 사이 빈 자리 x=538 (양쪽 30px+ 여백, 겹침 0px!)
    //    - nameText.x >= 420: 우측 이름표 + 좌측 스탠딩 -> 우측 상단 기본 자리 x=760
    var hasVisibleName = false;
    var nameX = -1;
    try {
      if (
        activeCm &&
        activeCm.nameText &&
        activeCm.nameText.visible !== false &&
        typeof activeCm.nameText.text === "string" &&
        activeCm.nameText.text.length > 0 &&
        typeof activeCm.nameText.x === "number"
      ) {
        hasVisibleName = true;
        nameX = activeCm.nameText.x;
      }
    } catch (_e) {}

    if (hasVisibleName && nameX < 420) {
      return 538;
    }

    // 2) GamePictrue 전체 슬롯 스캔(2인 씬 또는 이름표 없는 내레이션에서 우측 스탠딩 회피)
    try {
      var pics = root.tv && root.tv.canvas && root.tv.canvas.GamePictrue;
      if (Array.isArray(pics)) {
        for (var i = 1; i < pics.length; i++) {
          var p = pics[i];
          if (!p || p.visible === false || !(p.imageUrl || p.url)) continue;
          if (typeof p.x === "number" && p.x >= 400) {
            return p.x >= 620 ? 538 : 122;
          }
        }
      }
    } catch (_e) {}

    return 760;
  }

  function updateMascot(activeCm) {
    if (cfg.miniMascot === "off" || !activeCm) {
      mascotState.visible = false;
      setMascotLayerActive(false);
      return;
    }
    var layer = ensureMascotLayer();
    if (!layer || !mascotSprite) return;

    // 6종 카오모지 표정 상태 갱신
    if (mascotState.holdFrames > 0) {
      mascotState.holdFrames -= 1;
      if (mascotState.holdFrames <= 0) {
        mascotState.expr = "normal";
      }
    } else {
      mascotState.idleFrames += 1;
      if (mascotState.idleFrames >= 600) {
        mascotState.expr = "shy";
      } else {
        mascotState.nextWinkFrames -= 1;
        if (mascotState.nextWinkFrames <= 0) {
          mascotState.expr = "wink";
          mascotState.holdFrames = 42;
          mascotState.nextWinkFrames = 210 + Math.floor(Math.random() * 90);
        }
      }
    }

    // 좌/우 화자 이름표 + GamePictrue 전체 슬롯 기반 겹침 0px 좌표 결정
    var baseX = computeMascotBaseX(activeCm);
    var baseY = 282;

    // 부드러운 호흡 바운스 + 점프 아크
    var bobOffset = Math.sin(cuteTick * 0.08) * 2.5;
    var jumpOffset = 0;
    if (mascotState.jumpPhase > 0) {
      jumpOffset = -Math.sin(mascotState.jumpPhase * Math.PI) * 18;
      mascotState.jumpPhase = Math.max(0, mascotState.jumpPhase - 1 / 18);
    }

    var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
    mascotState.x = baseX;
    mascotState.y = Math.round(baseY + bobOffset + jumpOffset);
    mascotState.visible = true;

    var spPath = resolveMascotSpritePath(cfg.miniMascot, mascotState.expr);
    if (spPath) {
      if (spPath !== mascotUrlApplied) {
        mascotUrlApplied = spPath;
        setSpriteDirectPath(mascotSprite, spPath);
      }
      layer.setPosition(gx + mascotState.x, mascotState.y);
      setMascotLayerActive(true);
    } else {
      mascotState.visible = false;
      setMascotLayerActive(false);
    }
  }

  function updateSpeakerSymbolAndCursor(activeCm) {
    var ov = null;
    if (!cfg.speakerSymbol || !activeCm) {
      if (symbolSprite) setNodeVisible(symbolSprite, false);
      if (cursorSprite) setNodeVisible(cursorSprite, false);
      return;
    }
    ov = ensureCuteOverlay();
    if (!ov) return;

    // 1) 화자 미니 심볼 (24x24, 이름표 좌측 (nameX - 28, nameY + 2))
    var dispName = activeCm.nameText && typeof activeCm.nameText.text === "string"
      ? activeCm.nameText.text
      : (activeCm._touqiSpeakerText || "");
    var rawName = activeCm._touqiSpeakerRaw || "";
    var nameVisible = !activeCm.nameText || activeCm.nameText.visible !== false;
    var symKey = nameVisible ? resolveSpeakerSymbolKey(dispName, rawName) : "";

    if (symKey) {
      var symPath = probeModFile("symbols/" + symKey + ".png") || probeModFile("symbols/default.png");
      if (symPath) {
        if (!symbolSprite) {
          symbolSprite = new root.OBitmap("");
          ov.addChild(symbolSprite);
        }
        if (symPath !== symbolUrlApplied) {
          symbolUrlApplied = symPath;
          setSpriteDirectPath(symbolSprite, symPath);
        }
        var nx = activeCm.nameText && typeof activeCm.nameText.x === "number" ? activeCm.nameText.x : 130;
        var ny = activeCm.nameText && typeof activeCm.nameText.y === "number" ? activeCm.nameText.y : 376;
        symbolSprite.setPosition(Math.max(4, Math.round(nx - 28)), Math.max(4, Math.round(ny + 2)));
        setNodeVisible(symbolSprite, true);
      } else if (symbolSprite) {
        setNodeVisible(symbolSprite, false);
      }
    } else if (symbolSprite) {
      setNodeVisible(symbolSprite, false);
    }

    // 2) 하트 다음 대사 커서 (타이핑 완료·클릭 대기 상태일 때만 (805, 506) 바운스)
    var isWaitingClick = typeof activeCm.isTalking === "function" && !activeCm.isTalking();
    if (isWaitingClick) {
      var curPath = probeModFile("cute/cursor_heart.png");
      if (curPath) {
        if (!cursorSprite) {
          cursorSprite = new root.OBitmap("");
          ov.addChild(cursorSprite);
        }
        if (curPath !== cursorUrlApplied) {
          cursorUrlApplied = curPath;
          setSpriteDirectPath(cursorSprite, curPath);
        }
        var bounceY = Math.round(506 + Math.sin(cuteTick * 0.14) * 4);
        cursorSprite.setPosition(805, bounceY);
        setNodeVisible(cursorSprite, true);
      } else if (cursorSprite) {
        setNodeVisible(cursorSprite, false);
      }
    } else if (cursorSprite) {
      setNodeVisible(cursorSprite, false);
    }
  }

  function tickCuteSystems() {
    try {
      if (typeof root.gameState !== "undefined" && root.gameState === 2) {
        return;
      }
      cuteTick += 1;

      if (mascotClickGuardFrames > 0) {
        mascotClickGuardFrames -= 1;
        try {
          root.onTouchClick = false;
        } catch (_e) {}
      }

      // 폴백 클릭 감지 (전역 onTouchDown 상승 에지)
      var curDown = Boolean(root.onTouchDown);
      if (curDown && !prevOnTouchDown && cfg.cuteParticles !== "off" && mascotClickGuardFrames <= 0) {
        if (typeof root.onTouchX === "number" && typeof root.onTouchY === "number") {
          spawnClickBurst(root.onTouchX, root.onTouchY);
        }
      }
      prevOnTouchDown = curDown;

      updateAmbientParticles();
      updateBurstParticles();

      var activeCm = getActiveDialogueMessage();
      updateMascot(activeCm);
      updateSpeakerSymbolAndCursor(activeCm);
    } catch (_e) {}
  }

  // 마스코트 클릭 시 전역 mDown/mUp/onClick이 대화창 대사를 넘기지 못하도록 이중 방어
  try {
    if (typeof root.mDown === "function") {
      var origMDown = root.mDown;
      root.mDown = function (t) {
        try {
          if (t && typeof t.x === "number" && typeof t.y === "number" && isPointInVisibleMascot(t.x, t.y)) {
            consumeMascotTouch();
            return;
          }
        } catch (_e) {}
        return origMDown.apply(this, arguments);
      };
    }
    if (typeof root.mUp === "function") {
      var origMUp = root.mUp;
      root.mUp = function (t) {
        try {
          if (
            mascotClickGuardFrames > 0 ||
            (t && typeof t.x === "number" && typeof t.y === "number" && isPointInVisibleMascot(t.x, t.y))
          ) {
            consumeMascotTouch();
            return;
          }
        } catch (_e) {}
        return origMUp.apply(this, arguments);
      };
    }
    if (typeof root.onClick === "function") {
      var origOnClick = root.onClick;
      root.onClick = function () {
        if (mascotClickGuardFrames > 0) {
          return false;
        }
        return origOnClick.apply(this, arguments);
      };
    }
  } catch (_e) {}

  // 클릭 좌표 캡처 (`SAL_addTouchDown` / `SAL_addClick` 양쪽 래핑)
  function wrapClickRegistration(fnName) {
    try {
      if (typeof root[fnName] !== "function") return;
      var origFn = root[fnName];
      root[fnName] = function (el, cb, a, b) {
        if (typeof cb === "function") {
          var wrappedCb = function (evt) {
            try {
              if (cfg.cuteParticles !== "off" && evt && typeof evt.x === "number" && typeof evt.y === "number") {
                var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
                spawnClickBurst(evt.x - gx, evt.y);
              }
            } catch (_e) {}
            return cb.apply(this, arguments);
          };
          return origFn.call(this, el, wrappedCb, a, b);
        }
        return origFn.apply(this, arguments);
      };
    } catch (_e) {}
  }
  wrapClickRegistration("SAL_addTouchDown");
  wrapClickRegistration("SAL_addClick");

  // `OAudio` 후킹: 프레임 루프(`oaudio.update`) + 공포음 순화/감쇄(`playSE`, `playBGS`, `fadeSE`, `fadeBGS`)
  function adjustAudioVolumeForCute(pathOrUrl, vol, isBgs) {
    if (cfg.cuteAudio === "off") return vol;
    var v = Number(vol);
    if (!isFinite(v)) return vol;
    if (typeof pathOrUrl !== "string" || !pathOrUrl) return v;

    if (pathOrUrl.indexOf("silence.mp3") !== -1) {
      return 0;
    }
    if (pathOrUrl.indexOf("horror_soft_chime.mp3") !== -1) {
      return Math.round(v * 0.35);
    }
    var norm = normLogicalPath(pathOrUrl);
    var sets = ensureAudioLookup();
    if (isBgs && sets.hb[norm]) {
      return cfg.cuteAudio === "mute_horror" ? 0 : Math.round(v * 0.35);
    }
    if (!isBgs && (impactResolvedUrls[pathOrUrl] || sets.im[norm])) {
      return Math.round(v * (cfg.cuteAudio === "mute_horror" ? 0.25 : 0.45));
    }
    return v;
  }

  function patchOAudioInstance(inst) {
    try {
      if (!inst || inst._touqiAudioPatched) return;
      inst._touqiAudioPatched = true;

      if (typeof inst.update === "function") {
        var origUpdate = inst.update;
        inst.update = function () {
          var res = origUpdate.apply(this, arguments);
          tickCuteSystems();
          return res;
        };
      }
      if (typeof inst.playSE === "function") {
        var origPlaySE = inst.playSE;
        inst.playSE = function (t, e) {
          var nextVol = adjustAudioVolumeForCute(t, e, false);
          return origPlaySE.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeSE === "function") {
        var origFadeSE = inst.fadeSE;
        inst.fadeSE = function (t, e, i, s) {
          var v1 = adjustAudioVolumeForCute(t, e, false);
          var v2 = adjustAudioVolumeForCute(t, i, false);
          return origFadeSE.call(this, t, v1, v2, s);
        };
      }
      if (typeof inst.playBGS === "function") {
        var origPlayBGS = inst.playBGS;
        inst.playBGS = function (t, e) {
          var nextVol = adjustAudioVolumeForCute(t, e, true);
          return origPlayBGS.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeBGS === "function") {
        var origFadeBGS = inst.fadeBGS;
        inst.fadeBGS = function (t, e, i, s) {
          var v1 = adjustAudioVolumeForCute(t, e, true);
          var v2 = adjustAudioVolumeForCute(t, i, true);
          return origFadeBGS.call(this, t, v1, v2, s);
        };
      }
    } catch (_e) {}
  }

  if (typeof root.OAudio === "function") {
    var OrigOAudio = root.OAudio;
    var WrappedOAudio = function () {
      OrigOAudio.apply(this, arguments);
      patchOAudioInstance(this);
    };
    WrappedOAudio.prototype = OrigOAudio.prototype;
    root.OAudio = WrappedOAudio;
  }
  if (root.oaudio) {
    patchOAudioInstance(root.oaudio);
  }

  // `CMessage` 후킹: 대화창 추적 + `Talk(t, e)` 래핑(화자명·대사 키워드·마스코트 반응)
  if (typeof root.CMessage === "function") {
    var OrigCMessage = root.CMessage;
    var WrappedCMessage = function () {
      OrigCMessage.apply(this, arguments);
      try {
        trackActiveMessage(this);
        var cmSelf = this;
        if (typeof this.Talk === "function") {
          var origTalk = this.Talk;
          this.Talk = function (t, e) {
            var res = origTalk.apply(this, arguments);
            onDialogueTalk(cmSelf, t);
            return res;
          };
        }
      } catch (_e) {}
    };
    WrappedCMessage.prototype = OrigCMessage.prototype;
    root.CMessage = WrappedCMessage;
  }

  function refreshContainerTree(container) {
    try {
      if (!container || !Array.isArray(container.childList)) return;
      for (var i = 0; i < container.childList.length; i++) {
        var child = container.childList[i];
        if (!child) continue;
        if (typeof child._touqiReload === "function") {
          child._touqiReload();
        } else if (child.url && child.element) {
          reloadBitmapInstance(child);
        }
        if (Array.isArray(child.childList)) {
          refreshContainerTree(child);
        }
      }
    } catch (_e) {}
  }

  function refreshLiveScene(activeSSystem) {
    try {
      var tvObj = root.tv;
      if (tvObj && tvObj.canvas) {
        var pics = tvObj.canvas.GamePictrue;
        if (Array.isArray(pics)) {
          for (var i = 0; i < pics.length; i++) {
            var pic = pics[i];
            if (!pic) continue;
            if (typeof pic._touqiReload === "function") {
              pic._touqiReload();
            } else {
              reloadBitmapInstance(pic);
            }
          }
        }
        var msgs = tvObj.canvas.message;
        if (Array.isArray(msgs)) {
          for (var m = 0; m < msgs.length; m++) {
            trackActiveMessage(msgs[m]);
          }
        }
        if (tvObj.canvas.TextChoice) {
          var tc = tvObj.canvas.TextChoice;
          if (tc.bg) reloadBitmapInstance(tc.bg);
          if (Array.isArray(tc.usedList)) {
            for (var u = 0; u < tc.usedList.length; u++) {
              var item = tc.usedList[u];
              if (item && item.btn && typeof item.btn._touqiReload === "function") {
                item.btn._touqiReload();
              }
            }
          }
        }
      }

      for (var k = 0; k < activeMessages.length; k++) {
        var cm = activeMessages[k];
        if (!cm) continue;
        if (cm.view) {
          refreshContainerTree(cm.view);
        }
        if (cm.nameText && cm.nameText._touqiRawColor && typeof cm.nameText.setColor === "function") {
          cm.nameText.setColor(cm.nameText._touqiRawColor);
        }
        if (Array.isArray(cm.bitMapFontArr) && typeof root.SAL_setTextColor === "function") {
          var fallbackCol =
            root.tv && root.tv.data && root.tv.data.System && root.tv.data.System.FontTalkColor
              ? root.tv.data.System.FontTalkColor
              : null;
          for (var gIdx = 0; gIdx < cm.bitMapFontArr.length; gIdx++) {
            var el = cm.bitMapFontArr[gIdx];
            if (!el) continue;
            var meta = glyphColorMeta && (typeof el === "object" || typeof el === "function")
              ? glyphColorMeta.get(el)
              : null;
            if (meta && meta.a >= 253) {
              root.SAL_setTextColor(el, makeSALColor(meta.r, meta.g, meta.b, getTextOutlineAlphaByte()));
            } else if (fallbackCol) {
              root.SAL_setTextColor(el, encodeOpaqueTextColor(fallbackCol));
            }
          }
        }
      }

      var sysScene = activeSSystem || (tvObj && tvObj.scene && tvObj.scene._touqiIsSSystem ? tvObj.scene : null);
      if (sysScene) {
        if (sysScene.container) {
          refreshContainerTree(sysScene.container);
        }
        if (typeof sysScene._touqiRefreshModBtn === "function") {
          sysScene._touqiRefreshModBtn();
        }
      }

      // 귀염 꾸미기 오버레이 즉시 갱신 (끄면 바로 숨김, 켜면 바로 표시)
      mascotUrlApplied = "";
      symbolUrlApplied = "";
      cursorUrlApplied = "";
      tickCuteSystems();
    } catch (_e) {}
  }

  // =========================================================================
  // 7. 이벤트 인터프리터 실시간 훅 (`IShake` · `IFlash` · `ISimpleEffect` ·
  //    `ITextDif` · `ITextDifEX` · `ITextDifEX2` · `IVar` · `IIF`)
  // =========================================================================
  function makeNoopEvent() {
    return {
      init: function () {
        return false;
      },
      update: function () {},
      finish: function () {
        return true;
      }
    };
  }

  function cloneEventWithArgv(ev, newArgv) {
    return {
      Code: ev.Code,
      Indent: ev.Indent,
      Argv: newArgv
    };
  }

  function isRealQTE(ev) {
    return Boolean(ev && Array.isArray(ev.Argv) && ev.Argv.length > 5 && ev.Argv[5] === QTE_BAR_IMAGE);
  }

  function isReversedQTE(ev, interp) {
    try {
      if (interp && Number(interp.storyId) === 510 && Number(interp.pos) === 5906) {
        return true;
      }
      if (isRealQTE(ev) && ev.Argv.length > 9) {
        var firstChoice = String(ev.Argv[9] || "");
        for (var i = 0; i < REVERSED_QTE_MARKERS.length; i++) {
          if (firstChoice.indexOf(REVERSED_QTE_MARKERS[i]) !== -1) {
            return true;
          }
        }
      }
    } catch (_e) {}
    return false;
  }

  function hasCautionMarker(text) {
    for (var i = 0; i < EXISTING_CAUTION_MARKERS.length; i++) {
      if (text.indexOf(EXISTING_CAUTION_MARKERS[i]) !== -1) {
        return true;
      }
    }
    return false;
  }

  function applyCautionToArgv(opcode, argv, interp) {
    if (!cfg.cautionHints || !interp || !Array.isArray(argv)) {
      return argv;
    }
    var key = String(interp.storyId) + ":" + String(interp.pos);
    if (!CAUTION_TARGETS[key]) {
      return argv;
    }
    var suffix = key === REVERSED_QTE_KEY ? REVERSED_QTE_SUFFIX : CAUTION_SUFFIX;
    var indices = [];
    if (opcode === 101) {
      for (var i = 0; i < argv.length; i++) indices.push(i);
    } else if (opcode === 1010) {
      var isOrgText = argv.length > 0 && String(argv[0]).indexOf("ORGTEXT|") !== -1;
      if (isOrgText) {
        for (var j = 9; j < argv.length; j += 2) indices.push(j);
      } else {
        for (var j2 = 0; j2 < argv.length; j2++) indices.push(j2);
      }
    } else if (opcode === 1011) {
      for (var k = 15; k < argv.length; k += 3) indices.push(k);
    }

    var cloned = argv.slice();
    var changed = false;
    for (var idx = 0; idx < indices.length; idx++) {
      var ai = indices[idx];
      var txt = cloned[ai];
      if (typeof txt !== "string" || !txt.trim()) continue;
      if (txt.indexOf("ORGTIMEOVER|") === 0 || txt.indexOf("ORGTEXT|") === 0) continue;
      if (hasCautionMarker(txt)) continue;
      cloned[ai] = txt + suffix;
      changed = true;
    }
    return changed ? cloned : argv;
  }

  function applyQteToArgv(ev, argv, interp) {
    if (!isRealQTE(ev) || isReversedQTE(ev, interp)) {
      return argv;
    }
    var mult = cfg.qteMult;
    if (mult === 1) {
      return argv;
    }
    var cloned = argv.slice();
    if (mult === 0) {
      cloned[4] = "0";
      return cloned;
    }
    var origSec = parseInt(cloned[4], 10);
    if (isFinite(origSec) && origSec > 0) {
      var scaled = Math.round(origSec * mult);
      var nextSec = Math.min(60, Math.max(origSec + 1, scaled));
      cloned[4] = String(nextSec);
    }
    return cloned;
  }

  function softFlashRgbForTheme() {
    if (cfg.theme === "princess") return "210,150,175";
    if (cfg.theme === "daylight") return "220,198,165";
    if (cfg.theme === "pastel") return "188,210,224";
    return "120,105,115";
  }

  function transformSimpleEffectSoft(argv) {
    var cloned = argv.slice();
    var effType = parseInt(cloned[1], 10) || 0;
    var rawStrength = parseInt(cloned[2], 10);
    if (isFinite(rawStrength)) {
      if (effType === 4) {
        var damped = Math.round(100 - (100 - rawStrength) * 0.3);
        cloned[2] = String(Math.max(0, Math.min(100, damped)));
      } else {
        cloned[2] = String(rawStrength > 0 ? Math.max(1, Math.round(rawStrength * 0.3)) : 0);
      }
    }
    return cloned;
  }

  function wrapEventConstructors(target) {
    if (!target || target._touqiEventWrapped) return;
    target._touqiEventWrapped = true;

    // 7-1) IShake (op=302)
    if (typeof target.IShake === "function") {
      var OrigIShake = target.IShake;
      target.IShake = function (s, t) {
        try {
          triggerMascotSurprised();
          if (cfg.horrorCalm === "zero") {
            try {
              if (root.tv && root.tv.canvas && typeof root.tv.canvas.stopShack === "function") {
                root.tv.canvas.stopShack();
              }
            } catch (_e) {}
            return makeNoopEvent();
          }
          if (cfg.horrorCalm === "soft" && s && Array.isArray(s.Argv)) {
            var a = s.Argv.slice();
            var power = parseInt(a[0], 10);
            if (isFinite(power) && power > 1) a[0] = "1";
            var frames = parseInt(a[3], 10);
            if (isFinite(frames) && frames > 60) a[3] = "30";
            if (a[2] === "1") {
              a[2] = "0";
              if (!isFinite(frames) || frames <= 0 || frames > 30) a[3] = "30";
            }
            return new OrigIShake(cloneEventWithArgv(s, a), t);
          }
        } catch (_e) {}
        return new OrigIShake(s, t);
      };
    }

    // 7-2) IFlash (op=303)
    if (typeof target.IFlash === "function") {
      var OrigIFlash = target.IFlash;
      target.IFlash = function (i, t) {
        try {
          triggerMascotSurprised();
          if (cfg.horrorCalm === "zero") {
            return makeNoopEvent();
          }
          if (cfg.horrorCalm === "soft" && i && Array.isArray(i.Argv)) {
            var a = i.Argv.slice();
            a[0] = softFlashRgbForTheme();
            var origF = parseInt(a[1], 10);
            if (isFinite(origF) && origF > 0) {
              a[1] = String(Math.min(10, Math.max(1, Math.floor(origF / 2))));
            }
            return new OrigIFlash(cloneEventWithArgv(i, a), t);
          }
        } catch (_e) {}
        return new OrigIFlash(i, t);
      };
    }

    // 7-3) ISimpleEffect (op=310)
    if (typeof target.ISimpleEffect === "function") {
      var OrigISimpleEffect = target.ISimpleEffect;
      target.ISimpleEffect = function (h) {
        try {
          if (h && Array.isArray(h.Argv)) {
            var effType = parseInt(h.Argv[1], 10) || 0;
            if (effType > 0) {
              triggerMascotSurprised();
              if (cfg.horrorCalm === "zero") {
                return makeNoopEvent();
              }
              if (cfg.horrorCalm === "soft") {
                return new OrigISimpleEffect(cloneEventWithArgv(h, transformSimpleEffectSoft(h.Argv)));
              }
            }
          }
        } catch (_e) {}
        return new OrigISimpleEffect(h);
      };
    }

    // 7-4) ITextDif (op=101)
    if (typeof target.ITextDif === "function") {
      var OrigITextDif = target.ITextDif;
      target.ITextDif = function (l, c) {
        try {
          if (l && Array.isArray(l.Argv)) {
            var nextArgv = applyCautionToArgv(101, l.Argv, c);
            if (nextArgv !== l.Argv) {
              triggerMascotSurprised();
              return new OrigITextDif(cloneEventWithArgv(l, nextArgv), c);
            }
          }
        } catch (_e) {}
        return new OrigITextDif(l, c);
      };
    }

    // 7-5) ITextDifEX (op=1010)
    if (typeof target.ITextDifEX === "function") {
      var OrigITextDifEX = target.ITextDifEX;
      target.ITextDifEX = function (l, c) {
        try {
          if (l && Array.isArray(l.Argv)) {
            if (isRealQTE(l)) {
              triggerMascotSurprised();
            }
            var a1 = applyQteToArgv(l, l.Argv, c);
            var a2 = applyCautionToArgv(1010, a1, c);
            if (a2 !== l.Argv) {
              return new OrigITextDifEX(cloneEventWithArgv(l, a2), c);
            }
          }
        } catch (_e) {}
        return new OrigITextDifEX(l, c);
      };
    }

    // 7-6) ITextDifEX2 (op=1011)
    if (typeof target.ITextDifEX2 === "function") {
      var OrigITextDifEX2 = target.ITextDifEX2;
      target.ITextDifEX2 = function (f, m) {
        try {
          if (f && Array.isArray(f.Argv)) {
            if (isRealQTE(f)) {
              triggerMascotSurprised();
            }
            var a1 = applyQteToArgv(f, f.Argv, m);
            var a2 = applyCautionToArgv(1011, a1, m);
            if (a2 !== f.Argv) {
              return new OrigITextDifEX2(cloneEventWithArgv(f, a2), m);
            }
          }
        } catch (_e) {}
        return new OrigITextDifEX2(f, m);
      };
    }

    // 7-7) IVar (op=207): 오장 퍼즐 vars[812] 5 <-> 9
    if (typeof target.IVar === "function") {
      var OrigIVar = target.IVar;
      target.IVar = function (n, t) {
        try {
          if (n && Array.isArray(n.Argv) && n.Argv[0] === "812" && n.Argv[1] === "0" && n.Argv[2] === "0") {
            if (cfg.puzzleMoves && n.Argv[3] === "5") {
              var aOn = n.Argv.slice();
              aOn[3] = "9";
              return new OrigIVar(cloneEventWithArgv(n, aOn), t);
            }
            if (!cfg.puzzleMoves && n.Argv[3] === "9") {
              var aOff = n.Argv.slice();
              aOff[3] = "5";
              return new OrigIVar(cloneEventWithArgv(n, aOff), t);
            }
          }
        } catch (_e) {}
        return new OrigIVar(n, t);
      };
    }

    // 7-8) IIF (op=200): 오장 퍼즐 vars[812] == 5 <-> 9
    if (typeof target.IIF === "function") {
      var OrigIIF = target.IIF;
      target.IIF = function (o, h) {
        try {
          if (o && Array.isArray(o.Argv) && o.Argv[0] === "812" && o.Argv[1] === "0" && o.Argv[2] === "0") {
            if (cfg.puzzleMoves && o.Argv[3] === "5") {
              var bOn = o.Argv.slice();
              bOn[3] = "9";
              return new OrigIIF(cloneEventWithArgv(o, bOn), h);
            }
            if (!cfg.puzzleMoves && o.Argv[3] === "9") {
              var bOff = o.Argv.slice();
              bOff[3] = "5";
              return new OrigIIF(cloneEventWithArgv(o, bOff), h);
            }
          }
        } catch (_e) {}
        return new OrigIIF(o, h);
      };
    }
  }

  if (typeof root.IEventMaker === "function") {
    var OrigIEventMaker = root.IEventMaker;
    var WrappedIEventMaker = function () {
      OrigIEventMaker.apply(this, arguments);
      try {
        wrapEventConstructors(this);
      } catch (_e) {}
    };
    WrappedIEventMaker.prototype = OrigIEventMaker.prototype;
    root.IEventMaker = WrappedIEventMaker;
  }

  if (
    typeof root.IShake === "function" ||
    typeof root.IFlash === "function" ||
    typeof root.ITextDifEX === "function" ||
    typeof root.IVar === "function"
  ) {
    wrapEventConstructors(root);
  }

  // =========================================================================
  // 8. 인게임 설정창(`SSystem`) `[모드 설정]` 버튼 & 2탭 실시간 모달 UI (820x460)
  // =========================================================================
  function rgbCol(rgb, alpha) {
    return makeSALColor(rgb[0], rgb[1], rgb[2], alpha == null ? 255 : alpha);
  }

  function playUiClickSE() {
    try {
      if (
        root.oaudio &&
        typeof root.oaudio.playSE === "function" &&
        root.tv &&
        root.tv.data &&
        root.tv.data.System &&
        root.tv.data.System.SEClick &&
        typeof root.fileListFato === "function"
      ) {
        var se = root.tv.data.System.SEClick;
        var sePath = root.fileListFato("audio/se/" + se.FileName.name);
        if (sePath) {
          root.oaudio.playSE(sePath, se.Volume);
        }
      }
    } catch (_e) {}
  }

  function makeUiText(text, fontSize, rgb) {
    var lbl = new root.OText(String(text), false, fontSize);
    lbl._touqiModUiText = true;
    if (typeof lbl.setColor === "function") {
      lbl.setColor(rgbCol(rgb, 255));
    }
    return lbl;
  }

  function centerTextInBox(lbl, boxW, boxH, fontSize) {
    var tw = Number(lbl.textWidth) || String(lbl.text || "").length * fontSize * 0.65;
    var th = Number(lbl.textHeight) || fontSize + 4;
    var tx = Math.max(4, Math.floor((boxW - tw) / 2));
    var ty = Math.max(2, Math.floor((boxH - th) / 2));
    lbl.setPosition(tx, ty);
  }

  function makeRoundButton(x, y, w, h, radius, label, fontSize, fillRgb, borderRgb, textRgb, onClick) {
    var btn = new root.OContainer(w, h);
    btn.setPosition(x, y);
    if (typeof root.SALGraphic === "function") {
      var borderG = root.SALGraphic(4, [0, 0, w, h, radius], rgbCol(borderRgb, 255));
      var fillG = root.SALGraphic(4, [2, 2, w - 4, h - 4, Math.max(0, radius - 2)], rgbCol(fillRgb, 255));
      btn.addChild(borderG);
      btn.addChild(fillG);
    }
    var lbl = makeUiText(label, fontSize, textRgb);
    centerTextInBox(lbl, w, h, fontSize);
    btn.addChild(lbl);
    btn._touqiLabel = label;

    var wrappedClick = function () {
      try {
        playUiClickSE();
        if (typeof onClick === "function") {
          onClick();
        }
      } catch (_e) {}
    };
    if (typeof root.SAL_addClick === "function") {
      root.SAL_addClick(btn.element, wrappedClick);
    }
    btn._touqiClick = wrappedClick;
    return btn;
  }

  // Tab 1: 기본 설정 (기존 8행 100% 유지)
  var BASIC_ROWS = [
    {
      key: "theme",
      label: "테마 스킨",
      options: [
        { value: "original", text: "원작 다크" },
        { value: "princess", text: "공주풍" },
        { value: "daylight", text: "햇살" },
        { value: "pastel", text: "파스텔" }
      ]
    },
    {
      key: "ribbon",
      label: "캐릭터 머리 리본 (718장)",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "replaceEyes",
      label: "공포 눈알 → 장미·반짝이",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "horrorCalm",
      label: "공포 연출 완화",
      options: [
        { value: "off", text: "원작" },
        { value: "soft", text: "부드럽게" },
        { value: "zero", text: "공포 제로" }
      ]
    },
    {
      key: "qteMult",
      label: "QTE 제한시간",
      options: [
        { value: 1, text: "1배" },
        { value: 2, text: "2배" },
        { value: 3, text: "3배" },
        { value: 0, text: "무제한" }
      ]
    },
    {
      key: "cautionHints",
      label: "죽음(BE) 선택지 [신중] 경고",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "puzzleMoves",
      label: "오장 퍼즐 여유 (5회→9회)",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "textOutline",
      label: "글자 외곽선",
      options: [
        { value: "off", text: "꺼짐" },
        { value: "standard", text: "표준" },
        { value: "strong", text: "진하게" }
      ]
    }
  ];

  // Tab 2: 귀염 꾸미기 (신규 5행, 순수 한글/ASCII/★/♥만 사용)
  var CUTE_ROWS = [
    {
      key: "cuteParticles",
      label: "벚꽃·반짝이 + 클릭 효과",
      options: [
        { value: "off", text: "꺼짐" },
        { value: "soft", text: "은은하게" },
        { value: "sparkle", text: "화려하게" }
      ]
    },
    {
      key: "cheekBlush",
      label: "스탠딩 표정 스티커",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "miniMascot",
      label: "대화창 카오모지 마스코트",
      options: [
        { value: "off", text: "꺼짐" },
        { value: "fox", text: "여우" },
        { value: "bunny", text: "토끼" },
        { value: "cat", text: "깜냥이" }
      ]
    },
    {
      key: "speakerSymbol",
      label: "화자 심볼 + 하트 넘김 커서",
      options: [
        { value: true, text: "켜짐" },
        { value: false, text: "꺼짐" }
      ]
    },
    {
      key: "cuteAudio",
      label: "공포음 순화 + 귀여운 버튼음",
      options: [
        { value: "off", text: "원작" },
        { value: "cute", text: "귀엽게" },
        { value: "mute_horror", text: "공포음 무음" }
      ]
    }
  ];

  function openModModal(sysInst) {
    try {
      if (!sysInst || typeof root.OContainer !== "function" || typeof root.OText !== "function") {
        return null;
      }
      if (sysInst._touqiModal) {
        try {
          sysInst._touqiModal.dispose();
        } catch (_e) {}
        sysInst._touqiModal = null;
      }

      var gw = typeof root.gGameWidth === "number" && root.gGameWidth > 0 ? root.gGameWidth : 960;
      var gh = typeof root.gGameHeight === "number" && root.gGameHeight > 0 ? root.gGameHeight : 540;
      var gx = typeof root.gGameX === "number" ? root.gGameX : 0;

      var modalW = 820;
      var modalH = 460;
      var modalX = Math.floor((gw - modalW) / 2); // 70
      var modalY = Math.floor((gh - modalH) / 2); // 40

      var draft = cloneObj(cfg);
      var activeTab = "basic"; // "basic" | "cute"

      var overlay = new root.OContainer(gw, gh);
      overlay.setPosition(gx, 0);
      if (typeof overlay.setBlockTouch === "function") {
        overlay.setBlockTouch(true);
      }
      if (typeof root.SAL_setElementIndex === "function" && typeof root.g !== "undefined") {
        root.SAL_setElementIndex(root.g, overlay.element, 6200);
      }

      function closeModal() {
        try {
          if (sysInst._touqiModal === overlay) {
            sysInst._touqiModal = null;
          }
          if (activeModModal === overlay) {
            activeModModal = null;
          }
          if (typeof overlay.dispose === "function") {
            overlay.dispose();
          }
        } catch (_e) {}
      }

      function renderRows(rows, startOffsetY, rowStepY, pillH) {
        var pal = MODAL_PALETTES[draft.theme] || MODAL_PALETTES.original;
        var labelX = modalX + 24;
        var pillsStartX = modalX + 278;
        var pillsTotalW = modalW - 302; // 518px
        var pillGap = 8;

        for (var r = 0; r < rows.length; r++) {
          (function (rowDef, rowIdx) {
            var rowY = modalY + startOffsetY + rowIdx * rowStepY;
            var rowLbl = makeUiText(rowDef.label, 16, pal.text);
            rowLbl.setPosition(labelX, rowY + Math.floor((pillH - 20) / 2));
            overlay.addChild(rowLbl);

            var opts = rowDef.options;
            var count = opts.length;
            var pillW = Math.floor((pillsTotalW - pillGap * (count - 1)) / count);

            for (var o = 0; o < count; o++) {
              (function (opt, optIdx) {
                var isSelected = draft[rowDef.key] === opt.value;
                var px = pillsStartX + optIdx * (pillW + pillGap);
                var pill = makeRoundButton(
                  px,
                  rowY,
                  pillW,
                  pillH,
                  8,
                  opt.text,
                  15,
                  isSelected ? pal.pillActiveBg : pal.pillBg,
                  isSelected ? pal.pillActiveBorder : pal.pillBorder,
                  isSelected ? pal.pillActiveText : pal.text,
                  function () {
                    draft[rowDef.key] = opt.value;
                    renderModal();
                  }
                );
                overlay.addChild(pill);
              })(opts[o], o);
            }
          })(rows[r], r);
        }
      }

      function renderModal() {
        try {
          if (typeof overlay.clearChildren === "function") {
            overlay.clearChildren();
          }
          var pal = MODAL_PALETTES[draft.theme] || MODAL_PALETTES.original;

          // 반투명 배경 딤 + 본체 + 상단 헤더 + 하단 구분선
          if (typeof root.SALGraphic === "function") {
            overlay.addChild(root.SALGraphic(0, [0, 0, gw, gh], makeSALColor(0, 0, 0, 160)));
            overlay.addChild(root.SALGraphic(4, [modalX, modalY, modalW, modalH, 16], rgbCol(pal.border, 255)));
            overlay.addChild(
              root.SALGraphic(4, [modalX + 3, modalY + 3, modalW - 6, modalH - 6, 14], rgbCol(pal.panelBg, 255))
            );
            overlay.addChild(
              root.SALGraphic(4, [modalX + 3, modalY + 3, modalW - 6, 46, 14], rgbCol(pal.headerBg, 255))
            );
            overlay.addChild(
              root.SALGraphic(0, [modalX + 20, modalY + 382, modalW - 40, 2], rgbCol(pal.divider, 255))
            );
          }

          // 헤더 좌측 제목
          var titleLbl = makeUiText("모드 설정", 20, pal.text);
          titleLbl.setPosition(modalX + 24, modalY + 14);
          overlay.addChild(titleLbl);

          // 헤더 중앙 인라인 2탭: [ 기본 설정 ] / [ ♥ 귀염 꾸미기 ]
          var isBasic = activeTab === "basic";
          var tab1Btn = makeRoundButton(
            modalX + 210,
            modalY + 9,
            168,
            34,
            9,
            "기본 설정",
            16,
            isBasic ? pal.pillActiveBg : pal.pillBg,
            isBasic ? pal.pillActiveBorder : pal.pillBorder,
            isBasic ? pal.pillActiveText : pal.text,
            function () {
              activeTab = "basic";
              sysInst._touqiModalTab = activeTab;
              renderModal();
            }
          );
          overlay.addChild(tab1Btn);

          var tab2Btn = makeRoundButton(
            modalX + 390,
            modalY + 9,
            188,
            34,
            9,
            "♥ 귀염 꾸미기",
            16,
            !isBasic ? pal.pillActiveBg : pal.pillBg,
            !isBasic ? pal.pillActiveBorder : pal.pillBorder,
            !isBasic ? pal.pillActiveText : pal.text,
            function () {
              activeTab = "cute";
              sysInst._touqiModalTab = activeTab;
              renderModal();
            }
          );
          overlay.addChild(tab2Btn);

          // 헤더 우측 닫기 버튼
          var closeBtn = makeRoundButton(
            modalX + modalW - 86,
            modalY + 10,
            68,
            32,
            8,
            "닫기",
            15,
            pal.btnBg,
            pal.btnBorder,
            pal.btnText,
            closeModal
          );
          overlay.addChild(closeBtn);

          // 탭 본문 렌더링
          if (isBasic) {
            renderRows(BASIC_ROWS, 58, 40, 32);
          } else {
            renderRows(CUTE_ROWS, 62, 50, 34);

            // 귀염 5종 원클릭 일괄 제어 바 (y = modalY + 322, h = 36)
            var quickY = modalY + 322;
            var allOnBtn = makeRoundButton(
              modalX + 168,
              quickY,
              258,
              36,
              10,
              "★ 귀염 5종 한 번에 켜기",
              15,
              pal.pillActiveBg,
              pal.pillActiveBorder,
              pal.pillActiveText,
              function () {
                draft.cuteParticles = "soft";
                draft.cheekBlush = true;
                draft.miniMascot = "fox";
                draft.speakerSymbol = true;
                draft.cuteAudio = "cute";
                renderModal();
              }
            );
            overlay.addChild(allOnBtn);

            var allOffBtn = makeRoundButton(
              modalX + 442,
              quickY,
              210,
              36,
              10,
              "귀염 5종 모두 끄기",
              15,
              pal.btnBg,
              pal.btnBorder,
              pal.btnText,
              function () {
                draft.cuteParticles = "off";
                draft.cheekBlush = false;
                draft.miniMascot = "off";
                draft.speakerSymbol = false;
                draft.cuteAudio = "off";
                renderModal();
              }
            );
            overlay.addChild(allOffBtn);
          }

          // 하단 공통 바: 안내 + [기본값으로] + [저장하고 즉시 적용]
          var footerY = modalY + 398;
          var hintLbl = makeUiText("저장 시 영구 보존되며 화면에 즉시 반영돼요", 14, pal.muted);
          hintLbl.setPosition(modalX + 24, footerY + 11);
          overlay.addChild(hintLbl);

          var resetBtn = makeRoundButton(
            modalX + modalW - 422,
            footerY,
            162,
            40,
            10,
            "기본값으로",
            16,
            pal.btnBg,
            pal.btnBorder,
            pal.btnText,
            function () {
              draft = cloneObj(FACTORY_DEFAULTS);
              sysInst._touqiModalDraft = draft;
              renderModal();
            }
          );
          overlay.addChild(resetBtn);

          var saveBtn = makeRoundButton(
            modalX + modalW - 246,
            footerY,
            222,
            40,
            10,
            "저장하고 즉시 적용",
            17,
            pal.primaryBg,
            pal.primaryBorder,
            pal.primaryText,
            function () {
              saveCfgToStorage(draft);
              closeModal();
              refreshLiveScene(sysInst);
            }
          );
          overlay.addChild(saveBtn);
        } catch (_e) {}
      }

      activeModModal = overlay;
      sysInst._touqiModal = overlay;
      sysInst._touqiModalDraft = draft;
      sysInst._touqiModalTab = activeTab;
      sysInst._touqiCloseModal = closeModal;
      // 모달 열리는 즉시 마스코트/심볼/커서 숨김
      mascotState.visible = false;
      setMascotLayerActive(false);
      if (symbolSprite) setNodeVisible(symbolSprite, false);
      if (cursorSprite) setNodeVisible(cursorSprite, false);
      renderModal();
      return overlay;
    } catch (_e) {
      return null;
    }
  }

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

      var pal = MODAL_PALETTES[cfg.theme] || MODAL_PALETTES.original;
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

  // =========================================================================
  // 9. 진단 · 테스트용 읽기/제어 브리지 (`__TOUQI_MODS__`)
  // =========================================================================
  root.__TOUQI_MODS__ = {
    version: "__PACK_VERSION__",
    storageKey: STORAGE_KEY,
    getCfg: function () {
      return cloneObj(cfg);
    },
    setCfg: function (next, persist) {
      cfg = sanitizeCfg(next);
      if (persist !== false) {
        saveCfgToStorage(cfg);
      }
      return cloneObj(cfg);
    },
    resetCfg: function () {
      return cloneObj(saveCfgToStorage(FACTORY_DEFAULTS));
    },
    loadCfg: function () {
      return cloneObj(loadCfgFromStorage());
    },
    resolveModPath: resolveModPath,
    resolveSpeakerSymbolKey: resolveSpeakerSymbolKey,
    getTextOutlineAlphaByte: getTextOutlineAlphaByte,
    refreshLiveScene: refreshLiveScene,
    openModModal: openModModal,
    tickCuteSystems: tickCuteSystems,
    spawnClickBurst: spawnClickBurst,
    handleMascotClick: handleMascotClick,
    getCuteState: function () {
      return {
        tick: cuteTick,
        mascot: cloneObj(mascotState),
        mascotSpriteUrl: mascotSprite ? mascotSprite.imageUrl : "",
        mascotBlockTouch: mascotLayer ? Boolean(mascotLayer.block) : null,
        mascotLayerSize: mascotLayer ? [mascotLayer.width, mascotLayer.height] : null,
        mascotClickGuardFrames: mascotClickGuardFrames,
        symbolVisible: Boolean(symbolSprite && symbolSprite.visible !== false),
        symbolUrl: symbolSprite ? symbolSprite.imageUrl : "",
        symbolPos: symbolSprite ? [symbolSprite.x, symbolSprite.y] : null,
        cursorVisible: Boolean(cursorSprite && cursorSprite.visible !== false),
        cursorUrl: cursorSprite ? cursorSprite.imageUrl : "",
        cursorPos: cursorSprite ? [cursorSprite.x, cursorSprite.y] : null,
        ambientVisibleCount: ambientPool.filter(function (p) { return p.bmp && p.bmp.visible !== false; }).length,
        burstActiveCount: burstPool.filter(function (b) { return b.active; }).length,
        overlayZ: cuteOverlay && cuteOverlay.element ? cuteOverlay.element.zIndex : null,
        overlayBlockTouch: cuteOverlay ? Boolean(cuteOverlay.block) : null,
        overlayMouseEnable: cuteOverlay ? Boolean(cuteOverlay.mouseEnable) : null
      };
    },
    resetDetectedPrefix: function () {
      detectedPrefix = null;
    }
  };
})(typeof globalThis !== "undefined" ? globalThis : typeof window !== "undefined" ? window : this);
