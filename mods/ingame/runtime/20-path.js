  // =========================================================================
  // 20. 느슨한 모드 에셋 경로 해결 (`Asset/mod/...` & `mod/...` 자동 탐지)
  // =========================================================================
  var detectedPrefix = null; // "Asset/mod/" 또는 "mod/"
  var PREFIX_CANDIDATES = ["Asset/mod/", "mod/"];
  var audioResolvedPaths = Object.create(null); // 소리 주소가 달라도 원래 이름으로 무음과 음량을 정해요.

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
    audioResolvedPaths = Object.create(null);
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

  function trackedSound(path) {
    var norm = normLogicalPath(path);
    if (norm.indexOf("audio/") !== 0) return "";
    var sets = ensureAudioLookup();
    return sets.im[norm] || sets.hs[norm] || sets.hb[norm] ? norm : "";
  }

  function rememberSound(norm, url) {
    if (norm && typeof url === "string" && url) audioResolvedPaths[url] = norm;
    return url;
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
        rememberSound(trackedSound(t), origRes);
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
            url: origObj && typeof origObj.url === "string" ? modPath : function () {
              return modPath;
            },
            _touqiModRedirect: true
          };
        }
        var sound = trackedSound(t);
        if (sound && origObj) {
          if (typeof origObj.url === "function") {
            // 주소가 뒤늦게 정해져도 원래 객체와 함수를 바꾸지 않아요.
            var info = Object.create(origObj);
            var originalUrl = origObj.url;
            // 주소 함수가 갱신한 값도 읽을 수 있고, 펼쳐서 옮길 때 기존 정보가 빠지지 않아요.
            Object.keys(origObj).forEach(function (key) {
              if (key === "url") return;
              Object.defineProperty(info, key, {
                enumerable: true, configurable: true,
                get: function () { return origObj[key]; },
                set: function (value) {
                  Object.defineProperty(this, key, { enumerable: true, configurable: true, writable: true, value: value });
                }
              });
            });
            Object.defineProperty(info, "url", {
              enumerable: true, configurable: true, writable: true,
              value: function () { return rememberSound(sound, originalUrl.apply(origObj, arguments)); }
            });
            return info;
          }
          rememberSound(sound, origObj.url);
        }
      } catch (_e) {}
      return origObj;
    };
  }
