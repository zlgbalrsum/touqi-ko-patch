  // =========================================================================
  // 00. 원본 값 · 도우미 · 등록 자리
  //   이 폴더의 파일은 번호 순으로 이어 붙어 함수 하나가 돼요(settings.py 의 load_runtime_js).
  //   그래서 파일끼리 이름을 그대로 부를 수 있어요. 새 기능은 새 파일에서 아래 네 자리에 등록해요.
  //     onApply(fn(cfg, before))      설정이 바뀌어 화면에 먹일 때
  //     addPathResolver(fn(이름, cfg)) 그림 · 글꼴 · 소리 경로를 바꿀 때. 안 바꾸면 "" 를 돌려줘요
  //     onTick(fn(cfg))               매 프레임
  //     addPreview(fn(판))            설정 창 오른쪽 견본(75-preview.js)
  // =========================================================================
  var STORAGE_KEY = "touqi_mod_cfg";
  var BOOT_KEY = "touqi_mod_boot";
  var PACK_VERSION = "__PACK_VERSION__";

  // 파이썬이 끼워 넣는 값. 원본은 options/*.json · palettes.json 이에요
  var SCHEMA = /*__TOUQI_MOD_SCHEMA__*/null || { tabs: [], options: [], bundles: [], retired: [] };
  var PALETTE_SRC = /*__TOUQI_MOD_PALETTES__*/null || { palettes: [] };
  var EMBEDDED_DEFAULTS = /*__TOUQI_MOD_DEFAULTS__*/null;
  var EMBEDDED_INDEX = /*__TOUQI_MOD_INDEX__*/null;
  // 설정 창의 색. 원본은 게임 밖 창과 같은 look/look.json 이고 modal_look.py 가 골라 줘요
  var LOOK_SRC = /*__TOUQI_MOD_LOOK__*/null;
  var WINDOW_HUE = /*__TOUQI_MOD_WINDOW_HUE__*/null; // 모드-설정 창에서 고른 색. 적용할 때 적혀요

  function hasOwn(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
  }

  function cloneObj(src) {
    var out = {};
    if (!src || typeof src !== "object") return out;
    for (var k in src) {
      if (hasOwn(src, k)) out[k] = src[k];
    }
    return out;
  }

  function hexToRgb(hex) {
    var n = parseInt(String(hex).slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  // 판 이름표 → { id, label, status, outline, flash, colors, modal }. 색은 [R, G, B] 로 풀어 둬요
  var PALETTES = {};
  (function () {
    for (var i = 0; i < PALETTE_SRC.palettes.length; i++) {
      var p = cloneObj(PALETTE_SRC.palettes[i]);
      ["colors", "modal"].forEach(function (group) {
        var rgb = {};
        for (var k in p[group]) {
          if (hasOwn(p[group], k)) rgb[k] = hexToRgb(p[group][k]);
        }
        p[group] = rgb;
      });
      PALETTES[p.id] = p;
    }
  })();

  // 모르는 판은 원작 색으로 봐요
  function paletteOf(themeId) {
    return hasOwn(PALETTES, themeId) ? PALETTES[themeId] : PALETTES.original;
  }

  // 우리 창의 색. { id: 색 이름표(그림 파일 이름에도 써요), colors: { 이름: [R, G, B] }, veilAlpha: 창 뒤 막의 진하기(0~255) }. 바깥 창에서 고른 색이고, 모르면 처음 색이에요.
  // 색표가 비어 있으면 스킨의 창 색(modal)으로 그려요
  function lookOf(modal) {
    var hues = (LOOK_SRC && LOOK_SRC.hues) || {};
    var id = [WINDOW_HUE, LOOK_SRC && LOOK_SRC["default"]].filter(function (h) { return h && hasOwn(hues, h); })[0] || "";
    var set = id && hues[id];
    var rgb = {};
    if (set) {
      for (var k in set) if (hasOwn(set, k) && k !== "veilAlpha") rgb[k] = hexToRgb(set[k]);
      return { id: id, colors: rgb, veilAlpha: set.veilAlpha };
    }
    return { id: "", veilAlpha: 160, colors: {
      veil: modal.headerBg,
      drop: modal.headerBg, edge: modal.border, innerLine: modal.divider, desk: modal.panelBg, paper: modal.panelBg,
      soft: modal.pillBg, field: modal.pillBg, tint: modal.pillBg,
      strip: modal.headerBg, stripText: modal.text, stripMuted: modal.muted, stripIcon: modal.pillActiveBorder, stripPair: modal.primaryBorder,
      closeLine: modal.btnBorder, tabOn: modal.headerBg,
      title: modal.text, text: modal.text, muted: modal.muted, line: modal.divider, line2: modal.pillBorder,
      main: modal.primaryBg, onMain: modal.primaryText, mainIcon: modal.pillActiveBorder, focus: modal.text,
      sel: modal.pillBg, stamp: modal.pillActiveBorder, pair: modal.primaryBorder, pairText: modal.pillActiveBorder,
      swOn: modal.primaryBg, knob: modal.primaryText, icon: modal.text,
      warn: modal.text, warnFace: modal.pillBg, warnLine: modal.pillActiveBorder, bad: modal.pillActiveBorder, ok: modal.text
    } };
  }

  var hooks = { apply: [], path: [], tick: [], preview: [] };
  var hookErrors = [];
  var hookFailures = 0; // 오류 목록이 가득 차도 미리보기 실패를 놓치지 않아요.
  var MAX_HOOK_FAILS = 3;

  function addHook(kind, fn) {
    if (typeof fn === "function") hooks[kind].push({ fn: fn, fails: 0 });
  }
  function onApply(fn) { addHook("apply", fn); }
  function addPathResolver(fn) { addHook("path", fn); }
  function onTick(fn) { addHook("tick", fn); }
  function addPreview(fn) { addHook("preview", fn); }

  // 등록한 것 하나가 고장 나도 나머지는 돌아요. 세 번 고장 난 것은 이번 실행 동안 쉬어요
  function runHook(kind, a, b, untilFound) {
    var list = hooks[kind];
    for (var i = 0; i < list.length; i++) {
      var h = list[i];
      if (h.fails >= MAX_HOOK_FAILS) continue;
      try {
        var got = h.fn(a, b);
        if (untilFound && got) return got;
      } catch (err) {
        h.fails += 1;
        hookFailures++;
        if (hookErrors.length < 20) hookErrors.push(kind + ": " + String((err && err.message) || err));
      }
    }
    return "";
  }
