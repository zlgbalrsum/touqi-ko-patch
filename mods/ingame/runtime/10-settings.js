  // =========================================================================
  // 10. 설정 — 읽기 · 검사 · 저장 · 옮겨 오기 (settings.py 와 같은 규칙)
  //   savedCfg = 고른 값(저장본). cfg = 지금 먹는 값. 「모드: 잠깐 끄기」 때는 cfg 만 원작이 돼요
  //   화면에 먹이는 코드는 cfg 만 봐요
  // =========================================================================
  var CFG_VERSION = 3; // 3: 꼴과 색 스킨을 「스킨」 하나로 합쳤어요
  var SKIN = { shape: "maedan", theme: "meok" }; // 고를 수 있는 단 하나의 스킨(두칠 테마 스킨). 나머지는 원작 그대로예요
  var CALM_KEYS = ["flashCalm", "shakeCalm", "effectCalm"];
  var OPTIONS = SCHEMA.options;
  var OPTION_BY_KEY = {};
  OPTIONS.forEach(function (o) { OPTION_BY_KEY[o.key] = o; });
  var NUMBER_TEXT = /^-?\d{1,9}(\.\d{1,6})?$/;

  function findValue(opt, want) {
    for (var i = 0; i < opt.values.length; i++) {
      if (opt.values[i].value === want) return want;
    }
    return null;
  }

  // 고를 수 있는 값으로 맞춰요. 못 맞추면 null(= 그 항목만 처음 값)
  function coerceValue(opt, raw) {
    if (raw === null || raw === undefined) return null;
    if (typeof raw === "object") return null;
    var isNum = typeof raw === "number";
    if (isNum && !(Math.abs(raw) <= 1e300)) return null;
    var text = isNum ? null : String(raw).trim().toLowerCase();
    if (opt.type === "bool") {
      if (raw === true || raw === 1 || text === "true" || text === "1") return true;
      if (raw === false || raw === 0 || text === "false" || text === "0") return false;
      return null;
    }
    if (opt.type === "choice" && typeof opt.values[0].value === "string") {
      if (opt.aliases && text !== null && hasOwn(opt.aliases, text)) text = opt.aliases[text];
      return findValue(opt, text);
    }
    if (typeof raw === "boolean" || (!isNum && !NUMBER_TEXT.test(text))) return null;
    var num = isNum ? raw : Number(text);
    if (opt.type === "choice") return findValue(opt, num + 0);
    num = Math.min(Math.max(num, opt.min), opt.max);
    var val = opt.min + Math.floor((num - opt.min) / opt.step + 0.5) * opt.step;
    return Math.round(val * 1e6) / 1e6 + 0;
  }

  function horrorCalmOf(c) {
    return c.flashCalm === c.shakeCalm && c.shakeCalm === c.effectCalm ? c.flashCalm : "soft";
  }

  // 설정은 저장소에 넣는 JSON이에요. 내 판과 다음 판의 중첩 항목까지 분리해요.
  function copyCfg(value) {
    return JSON.parse(JSON.stringify(value));
  }

  // 「스킨」 하나로 꼴(shape)과 색(theme)을 함께 맞춰요. 둘을 따로 고르던 옛 저장본은 어느 한쪽이라도 골랐으면 켠 것으로 읽어요
  function linkSkin(c, byShape) {
    var on = c.shape === SKIN.shape || (!byShape && c.theme === SKIN.theme);
    c.shape = on ? SKIN.shape : "original";
    c.theme = on ? SKIN.theme : "original";
    return c;
  }

  // 틀린 값은 그 항목만 처음 값으로, 모르는 이름은 그대로 남기고 없앤 항목은 버려요
  function normalizeCfg(raw) {
    var src = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
    var out = copyCfg(src);
    SCHEMA.retired.forEach(function (old) { delete out[old]; });
    OPTIONS.forEach(function (opt) {
      (opt.from || []).forEach(function (old) { delete out[old]; });
    });
    OPTIONS.forEach(function (opt) {
      var val = null;
      var names = [opt.key].concat(opt.from || []);
      for (var i = 0; i < names.length; i++) {
        if (hasOwn(src, names[i]) && src[names[i]] !== null && src[names[i]] !== undefined) {
          val = coerceValue(opt, src[names[i]]);
          break;
        }
      }
      out[opt.key] = val === null ? opt["default"] : val;
    });
    out.horrorCalm = horrorCalmOf(out); // 옛 판으로 돌아가도 읽히게 같이 적어요
    var ver = typeof src.v === "number" && src.v > 0 && src.v < 1000 && src.v % 1 === 0 ? src.v : 0;
    if (ver < 3 && out.font === "pixel") out.font = "auto"; // 옛 판의 「도트」 는 스킨을 켜면 스킨 글꼴로 바뀌던 처음 값이에요
    linkSkin(out, ver >= 3 && coerceValue(OPTION_BY_KEY.shape, src.shape) !== null);
    out.v = Math.max(ver, CFG_VERSION);
    return out;
  }

  var FACTORY = normalizeCfg({});
  var savedCfg = normalizeCfg(EMBEDDED_DEFAULTS);
  var cfg = savedCfg;
  var bootCfg = null; // 게임이 켜질 때 먹은 값. 「다시 켜면 적용」 을 가려요
  var safeMode = false; // 두 번 잇달아 멈춰서 모드를 쉬게 한 상태
  var firstTickSeen = false;
  var activeModModal = null;
  // An SSystem can be a child of the title screen rather than tv.scene.
  var waitingSettingsMenus = [];
  var readingSettings = false;
  var settingsReadFailed = false;
  var readDeadline = null;

  function sameValue(a, b) {
    return a === b || JSON.stringify(a) === JSON.stringify(b);
  }

  function computeCfg() {
    cfg = savedCfg.paused || safeMode || (!bootChecked && (readingSettings || settingsReadFailed)) ? copyCfg(FACTORY) : savedCfg;
    if (!firstTickSeen) bootCfg = copyCfg(cfg);
    return cfg;
  }

  function readStored(raw) {
    try {
      var parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return normalizeCfg(parsed);
      }
    } catch (_e) {}
    return null;
  }

  // 즉시 반환과 늦은 응답이 모두 와도 한 번만 받아요. 응답이 끊기면 덮어쓰지 않고 다시 읽게 해요.
  function readStorage(key, done) {
    var called = false;
    function finish(val, failed) {
      if (called) return;
      called = true;
      readDeadline = null;
      done(val, failed);
    }
    readDeadline = { ticks: 300, stop: function () { finish(null, true); } };
    try {
      if (typeof root.SAL_getStorage !== "function") return finish(null, typeof root.SAL_setStorage === "function");
      var ret = root.SAL_getStorage(key, function (val) { finish(val, false); });
      if (typeof ret === "string" || (ret && typeof ret === "object" && !ret.then)) finish(ret, false);
    } catch (_e) { finish(null, true); }
  }

  onTick(function () {
    if (readDeadline && --readDeadline.ticks <= 0) readDeadline.stop();
  });

  function writeStorage(key, text) {
    try {
      if (typeof root.SAL_setStorage !== "function") return false;
      return root.SAL_setStorage(key, text) !== false;
    } catch (_e) {
      return false;
    }
  }

  function loadCfgFromStorage() {
    if (readingSettings) return savedCfg;
    var inline = true;
    var previous = savedCfg;
    var incoming = previous;
    readingSettings = true;
    if (!bootChecked) computeCfg();
    var before = cfg;
    function loaded(failed) {
      var menus = waitingSettingsMenus;
      // Keep live child screens registered for a retry after timeout.
      if (!failed) waitingSettingsMenus = [];
      readingSettings = false;
      settingsReadFailed = Boolean(failed);
      // 부팅 기록까지 읽은 뒤에만 편집 기준을 바꿔요. 실패하면 기존 기준에서 다시 읽어요.
      if (!failed) savedCfg = incoming;
      computeCfg();
      // The synchronous boot read precedes the runtime hooks. An asynchronous
      // reply can arrive after a menu was built but before the first tick.
      if (!failed && (firstTickSeen || !inline || menus.length)) {
        runHook("apply", cfg, before);
        refreshLiveScene(null, menus);
      }
      if (activeModModal && activeModModal._touqiLoaded) activeModModal._touqiLoaded(previous);
    }
    readStorage(STORAGE_KEY, function (raw, failed) {
      if (failed) return loaded(true);
      if (raw) incoming = readStored(raw) || previous;
      checkBoot(incoming, loaded);
    });
    inline = false;
    return savedCfg;
  }

  function saveCfgToStorage(next) {
    if (readingSettings || settingsReadFailed) return false;
    savedCfg = normalizeCfg(next || savedCfg);
    computeCfg();
    return writeStorage(STORAGE_KEY, JSON.stringify(savedCfg));
  }

  // 보호 중에는 적용을 눌러 저장에 성공해야 다시 켜요. 탭 초기화는 저장만 해요.
  function commitCfg(next, sysInst, reset) {
    if (readingSettings || settingsReadFailed) return false;
    var before = cfg;
    var previous = savedCfg;
    var ok = saveCfgToStorage(next);
    if (safeMode) {
      if (!ok) savedCfg = previous;
      else if (!reset) safeMode = false;
      computeCfg();
      if (!safeMode) clearBootFails();
    } else if (ok && !reset && !bootChecked && !savedCfg.paused && anyModOn(savedCfg)) {
      // 원작 상태로 켠 뒤 사용자가 처음 적용한 모드는 새로 세요.
      startBootCheck(0);
    }
    runHook("apply", cfg, before);
    refreshLiveScene(sysInst);
    return ok;
  }

  // 처음 값으로. tabId 가 없으면 전부. 「내 판」(looks) 처럼 모르는 이름은 남겨요
  function resetInto(base, tabId) {
    var out = cloneObj(base);
    OPTIONS.forEach(function (opt) {
      if (!tabId || opt.tab === tabId) out[opt.key] = opt["default"];
    });
    return normalizeCfg(out);
  }

  // 켤 때와 달라서 다시 켜야 먹는 항목인지
  function needsRestart(opt, targetCfg) {
    if (opt.apply !== "restart" || !bootCfg) return false;
    var eff = targetCfg.paused ? FACTORY : targetCfg;
    return !sameValue(eff[opt.key], bootCfg[opt.key]);
  }

  computeCfg(); // 저장본은 15-boot.js 끝에서 읽어요
