  // =========================================================================
  // 90. 진단 · 테스트용 읽기/제어 브리지 (`__TOUQI_MODS__`)
  // =========================================================================
  root.__TOUQI_MODS__ = {
    version: PACK_VERSION,
    storageKey: STORAGE_KEY,
    // 고른 값(저장본)과 지금 먹는 값. 「모드 잠깐 끄기」 때 둘이 달라요
    getCfg: function () {
      return copyCfg(savedCfg);
    },
    getActiveCfg: function () {
      return copyCfg(cfg);
    },
    setCfg: function (next, persist) {
      if (readingSettings || settingsReadFailed) return copyCfg(savedCfg);
      if (persist !== false) saveCfgToStorage(next);
      else {
        savedCfg = normalizeCfg(next);
        computeCfg();
      }
      return copyCfg(savedCfg);
    },
    resetCfg: function (tabId) {
      saveCfgToStorage(resetInto(savedCfg, tabId));
      return copyCfg(savedCfg);
    },
    loadCfg: function () {
      return copyCfg(loadCfgFromStorage());
    },
    normalizeCfg: normalizeCfg,
    schema: SCHEMA,
    getStatus: function () {
      return {
        safeMode: safeMode,
        readingSettings: readingSettings,
        settingsReadFailed: settingsReadFailed,
        paused: Boolean(savedCfg.paused),
        restart: OPTIONS.filter(function (o) { return needsRestart(o, savedCfg); }).map(function (o) { return o.key; }),
        errors: hookErrors.slice()
      };
    },
    resolveModPath: resolveModPath,
    getTextOutlineAlphaByte: getTextOutlineAlphaByte,
    refreshLiveScene: refreshLiveScene,
    applyCfg: function (next) { return commitCfg(normalizeCfg(next)); }, // 설정 창의 「적용」 과 같아요
    planDialog: planDialog,
    dialogStart: dialogStart,
    inShapeWindow: inShapeWindow,
    glyphAdvance: glyphAdvance,
    readyFace: function () { return readyFace(cfg); },
    sharpText: function () { return { scale: sharpK, window: sharpWindow, live: sharpLive }; },
    openModModal: openModModal,
    resetDetectedPrefix: function () {
      detectedPrefix = null;
    }
  };
