  // =========================================================================
  // 10. 설정 — 읽기 · 검사 · 저장 · 옮겨 오기 (settings.py 와 같은 규칙)
  //   savedCfg = 고른 값(저장본). cfg = 지금 먹는 값. 「모드: 잠깐 끄기」 때는 cfg 만 원작이 돼요
  //   화면에 먹이는 코드는 cfg 만 봐요
  // =========================================================================
  var CFG_VERSION = 2;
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
    if (opt.type === "parts") {
      if (typeof raw !== "object" || Array.isArray(raw)) return null;
      var parts = {};
      PALETTE_SRC.parts.forEach(function (part) {
        parts[part] = typeof raw[part] === "string" && hasOwn(PALETTES, raw[part]) ? raw[part] : "original";
      });
      return parts;
    }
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

  // 틀린 값은 그 항목만 처음 값으로, 모르는 이름은 그대로 남기고 없앤 항목은 버려요
  function normalizeCfg(raw) {
    var src = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
    var out = cloneObj(src);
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
    out.v = typeof src.v === "number" && src.v > CFG_VERSION && src.v < 1000 && src.v % 1 === 0 ? src.v : CFG_VERSION;
    return out;
  }

  var FACTORY = normalizeCfg({});
  var savedCfg = normalizeCfg(EMBEDDED_DEFAULTS);
  var cfg = savedCfg;
  var bootCfg = null; // 게임이 켜질 때 먹은 값. 「다시 켜면 적용」 을 가려요
  var safeMode = false; // 두 번 잇달아 멈춰서 모드를 쉬게 한 상태
  var firstTickSeen = false;
  var activeModModal = null;

  function sameValue(a, b) {
    return a === b || JSON.stringify(a) === JSON.stringify(b);
  }

  function computeCfg() {
    cfg = savedCfg.paused || safeMode ? cloneObj(FACTORY) : savedCfg;
    if (!firstTickSeen) bootCfg = cloneObj(cfg);
    return cfg;
  }

  function useStored(raw) {
    var late = firstTickSeen;
    try {
      var parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        var before = cfg;
        savedCfg = normalizeCfg(parsed);
        computeCfg();
        checkBoot();
        if (late) {
          runHook("apply", cfg, before);
          refreshLiveScene();
        }
        return true;
      }
    } catch (_e) {}
    return false;
  }

  // 저장소는 바로 돌려줄 수도, 나중에 불러 줄 수도 있어요
  function readStorage(key, done) {
    try {
      if (typeof root.SAL_getStorage !== "function") return;
      var called = false;
      var ret = root.SAL_getStorage(key, function (val) {
        called = true;
        if (val) done(val);
      });
      if (!called && ret) done(ret);
    } catch (_e) {}
  }

  function writeStorage(key, text) {
    try {
      if (typeof root.SAL_setStorage !== "function") return false;
      root.SAL_setStorage(key, text);
      return true;
    } catch (_e) {
      return false;
    }
  }

  function loadCfgFromStorage() {
    readStorage(STORAGE_KEY, useStored);
    return savedCfg;
  }

  function saveCfgToStorage(next) {
    savedCfg = normalizeCfg(next || savedCfg);
    computeCfg();
    return writeStorage(STORAGE_KEY, JSON.stringify(savedCfg));
  }

  // 저장하고 화면에 먹여요. 못 저장해도 이번 실행에는 먹어요(false 를 돌려줘요)
  function commitCfg(next, sysInst) {
    var before = cfg;
    safeMode = false;
    var ok = saveCfgToStorage(next);
    clearBootFails();
    runHook("apply", cfg, before);
    refreshLiveScene(sysInst);
    return ok;
  }

  // 처음 값으로. tabId 가 없으면 전부. 「내 판」 처럼 keep 인 것과 모르는 이름은 남겨요
  function resetInto(base, tabId) {
    var out = cloneObj(base);
    OPTIONS.forEach(function (opt) {
      if (!opt.keep && (!tabId || opt.tab === tabId)) out[opt.key] = opt["default"];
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
