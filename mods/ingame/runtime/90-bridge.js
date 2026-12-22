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
