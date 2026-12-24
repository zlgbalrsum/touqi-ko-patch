  // =========================================================================
  // 20. 느슨한 모드 에셋 경로 해결 (`Asset/mod/...` & `mod/...` 자동 탐지)
  // =========================================================================
  var detectedPrefix = null; // "Asset/mod/" 또는 "mod/"
  var PREFIX_CANDIDATES = ["Asset/mod/", "mod/"];
  var impactResolvedUrls = {}; // 원본 CDN/로컬 URL -> true (impact_se 볼륨 감쇄 추적)

  var cachedAudioIndexRef = null;
  var audioSets = { hs: {}, hb: {}, im: {} };

  function getModIndex() {
    var idx = EMBEDDED_INDEX || root.__TOUQI_MOD_INDEX__;
    if (idx && typeof idx === "object") {
      return idx;
    }
    return { eyes: {}, skin: {}, audio: null };
  }

  // 재료 폴더가 깔려 있는지(`audio` · `skin_night` · `fonts/jua`). 색인에 목록이 없는 옛 설치는 있다고 봐요
  function hasAsset(dir) {
    var have = getModIndex().have;
    return !dir || !Array.isArray(have) || have.indexOf(dir) !== -1;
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
    var hs = {};
    var hb = {};
    var im = {};
    try {
      if (aud && typeof aud === "object") {
        var hsList = aud.hs || [];
        for (var i = 0; i < hsList.length; i++) {
          hs[normLogicalPath(hsList[i])] = true;
        }
        var hbList = aud.hb || [];
        for (var j = 0; j < hbList.length; j++) {
          hb[normLogicalPath(hbList[j])] = true;
        }
        var imList = aud.im || [];
        for (var m = 0; m < imList.length; m++) {
          im[normLogicalPath(imList[m])] = true;
        }
      }
    } catch (_e) {}
    audioSets = { hs: hs, hb: hb, im: im };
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

  // 「공포음 무음」 면 무서운 소리(효과음 20 · 배경음 3)를 무음 파일로 바꿔요
  function resolveAudioModPath(norm) {
    if (cfg.cuteAudio === "off") return "";
    var sets = ensureAudioLookup();
    return sets.hs[norm] || sets.hb[norm] ? probeModFile("audio/silence.mp3") : "";
  }

  function resolveModPath(logicalPath) {
    try {
      var norm = normLogicalPath(logicalPath);
      if (!norm) return "";

      var added = runHook("path", norm, cfg, true);
      if (added) return added;

      // 오디오 경로 분기 (`audio/se/...`, `audio/bgs/...`)
      if (norm.indexOf("audio/") === 0) {
        return resolveAudioModPath(norm);
      }

      var idx = getModIndex();

      // 1순위: 스킨 색으로 칠한 눈알. 대화 창 머리 그림의 눈은 그 테두리와 같은 판을 따라가요. 원작 판은 원작 눈알 그대로예요
      if (cfg.replaceEyes && idx.eyes && idx.eyes[norm]) {
        var eyeSet = /\/眼-90%/.test(norm) ? partPaletteId(cfg, "dialog") : cfg.theme;
        // 목록에 없는 폴더는 못 지우고 남은 옛 장미 그림일 수 있어서 안 써요
        var eHit = eyeSet !== "original" && hasAsset("eyes_" + eyeSet) ? probeModFile("eyes_" + eyeSet + "/" + idx.eyes[norm]) : "";
        if (eHit) return eHit;
      }

      // 2순위: 테마 UI 스킨 (original 제외)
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
            // 꼴 스킨의 그림은 크기가 원작과 달라서 원작 크기로 늘리지 않게 해요
            obj: origObj && origObj.obj && !SHAPE_URL.test(modPath) ? origObj.obj : { w: -1, h: -1 },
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
