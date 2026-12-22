  // =========================================================================
  // 20. 느슨한 모드 에셋 경로 해결 (`Asset/mod/...` & `mod/...` 자동 탐지)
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

  // 재료 폴더가 깔려 있는지(`ribbon` · `skin_night` · `fonts/jua`). 색인에 목록이 없는 옛 설치는 있다고 봐요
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

      var added = runHook("path", norm, cfg, true);
      if (added) return added;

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
        var eHit = probeModFile("eyes_" + paletteOf(cfg.theme).eyes + "/" + idx.eyes[norm]);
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
