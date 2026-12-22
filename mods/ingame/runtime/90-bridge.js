  // =========================================================================
  // 90. 진단 · 테스트용 읽기/제어 브리지 (`__TOUQI_MODS__`)
  // =========================================================================
  root.__TOUQI_MODS__ = {
    version: PACK_VERSION,
    storageKey: STORAGE_KEY,
    // 고른 값(저장본)과 지금 먹는 값. 「모드 잠깐 끄기」 때 둘이 달라요
    getCfg: function () {
      return cloneObj(savedCfg);
    },
    getActiveCfg: function () {
      return cloneObj(cfg);
    },
    setCfg: function (next, persist) {
      if (persist !== false) saveCfgToStorage(next);
      else {
        savedCfg = normalizeCfg(next);
        computeCfg();
      }
      return cloneObj(savedCfg);
    },
    resetCfg: function (tabId) {
      saveCfgToStorage(resetInto(savedCfg, tabId));
      return cloneObj(savedCfg);
    },
    loadCfg: function () {
      return cloneObj(loadCfgFromStorage());
    },
    normalizeCfg: normalizeCfg,
    schema: SCHEMA,
    getStatus: function () {
      return {
        safeMode: safeMode,
        paused: Boolean(savedCfg.paused),
        restart: OPTIONS.filter(function (o) { return needsRestart(o, savedCfg); }).map(function (o) { return o.key; }),
        errors: hookErrors.slice()
      };
    },
    resolveModPath: resolveModPath,
    getTextOutlineAlphaByte: getTextOutlineAlphaByte,
    refreshLiveScene: refreshLiveScene,
    openModModal: openModModal,
    resetDetectedPrefix: function () {
      detectedPrefix = null;
    }
  };
