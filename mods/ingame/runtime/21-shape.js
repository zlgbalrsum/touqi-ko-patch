  // =========================================================================
  // 21. 꼴 스킨(cfg.shape) — 모양 · 자리 · 글자를 한 묶음으로 갈아 끼워요
  //   원본은 mods/skins/<이름표>/skin.json 한 폴더예요(적는 법은 mods/skins/README.md). 색은 색 스킨에서 받아요.
  //   게임에는 색마다 구운 그림이 Asset/mod/shape_<꼴>/<색>/ 에 깔려요. 「기본」(원작 그대로) 이면 여기서 아무 일도 안 해요
  // =========================================================================
  var SHAPE_SRC = /*__TOUQI_MOD_SHAPES__*/null || { shapes: {}, colors: {}, edges: {} };
  var HAS_SHAPES = Object.keys(SHAPE_SRC.shapes).length > 0;
  var SHAPE_URL = /(?:^|\/)shape_([a-z]+)\/[a-z]+\/([^\/]+)$/;
  var shapeMetas = {}; // "꼴/파일" → { d: 배율, w, h: 놓을 크기, at: 옮길 만큼 }

  Object.keys(SHAPE_SRC.shapes).forEach(function (id) {
    var s = SHAPE_SRC.shapes[id];
    s.id = id;
    for (var norm in s.files) {
      if (!hasOwn(s.files, norm)) continue;
      var f = s.files[norm];
      shapeMetas[id + "/" + f.file] = { d: s.density, w: f.w, h: f.h, at: f.at };
    }
  });

  // 지금 고른 꼴. 원작이거나 그림이 안 깔렸으면 null
  function shapeOf(c) {
    var id = HAS_SHAPES && c.shape;
    return id && hasOwn(SHAPE_SRC.shapes, id) && hasAsset("shape_" + id) ? SHAPE_SRC.shapes[id] : null;
  }

  function shapeColor(c, part, role) {
    var id = partPaletteId(c, part);
    var tones = SHAPE_SRC.colors[hasOwn(SHAPE_SRC.colors, id) ? id : "original"];
    return hexToRgb(tones[role]);
  }

  function shapeMetaOfUrl(url) {
    var m = typeof url === "string" ? SHAPE_URL.exec(url) : null;
    return m && hasOwn(shapeMetas, m[1] + "/" + m[2]) ? shapeMetas[m[1] + "/" + m[2]] : null;
  }

  addPathResolver(function (norm, c) {
    var s = shapeOf(c);
    if (!s || !hasOwn(s.files, norm)) return "";
    var f = s.files[norm];
    // 그 색으로 구운 그림이 없으면 색 스킨의 그림으로 넘어가요
    return probeModFile("shape_" + s.id + "/" + partPaletteId(c, f.part) + "/" + f.file);
  });

  function contrastOf(a, b) {
    function light(rgb) {
      var ch = rgb.map(function (v) { return v <= 10 ? v / 3294.6 : Math.pow((v / 255 + 0.055) / 1.055, 2.4); });
      return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
    }
    var x = light(a);
    var y = light(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }

  // 바탕 위에서 읽힐 때까지 흰색이나 검정 쪽으로 옮긴 색. 이야기가 따로 칠한 색도 밝은 창에서 읽혀야 해요
  function readableOn(rgb, ground, least) {
    var end = contrastOf([255, 255, 255], ground) >= contrastOf([0, 0, 0], ground) ? 255 : 0;
    var out = rgb;
    for (var k = 1; k <= 20 && contrastOf(out, ground) < least; k++) {
      out = rgb.map(function (v) { return Math.round(v + (end - v) * k / 20); });
    }
    return out;
  }

  // 화면 조각마다 적어 두는 표. 조각이 물건이 아니라 번호로 오는 판이면 번호로 적고, 없어질 때 지워요
  var elementStores = [];
  function makeElementStore() {
    var objs = typeof WeakMap === "function" ? new WeakMap() : null;
    var ids = typeof Map === "function" ? new Map() : null;
    function bag(el) { return typeof el === "object" || typeof el === "function" ? objs : ids; }
    var store = {
      get: function (el) { return el ? bag(el) && bag(el).get(el) : undefined; },
      set: function (el, st) { if (el && bag(el)) bag(el).set(el, st); return st; },
      drop: function (el) { if (el && bag(el)) bag(el)["delete"](el); }
    };
    elementStores.push(store);
    return store;
  }

  function dropElement(el) {
    elementStores.forEach(function (s) { s.drop(el); });
  }

  if (HAS_SHAPES) {
    // 새로 만든 조각이 버려진 조각의 번호를 물려받아도 옛 기록이 안 따라오게요
    ["SALContainer", "SALShowContainer", "SALGraphic", "SALText", "SALAnimation"].forEach(function (name) {
      var orig = root[name];
      if (typeof orig !== "function") return;
      root[name] = function () {
        var el = orig.apply(this, arguments);
        if (typeof el !== "object") dropElement(el);
        return el;
      };
    });
    var shapeOrigDestroy = root.SAL_destroyElement;
    if (typeof shapeOrigDestroy === "function") {
      root.SAL_destroyElement = function (el) {
        dropElement(el);
        return shapeOrigDestroy.apply(this, arguments);
      };
    }
  }
