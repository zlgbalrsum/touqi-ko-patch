  // =========================================================================
  // 66. 내 판 셋 — 지금 꾸민 모습을 통째로 담아 두고 불러와요
  //   저장본의 looks = { "1": { 항목: 값 } }. 부분별 스킨은 mine1~3(parts 꼴)에도 같이 적어요.
  //   편의 기능(제한 시간 · 힌트 · 퍼즐)과 「잠깐 끄기」, 설정 창의 색 · 낮밤은 게임 모습이 아니라서 안 담아요
  // =========================================================================
  var LOOK_SLOTS = ["1", "2", "3"];
  var LOOK_SKIP = { paused: true, modalHue: true, modalTone: true, qteMult: true, cautionHints: true, puzzleMoves: true };
  var PART_KEYS = { dialog: "partDialog", name: "partName", menu: "partMenu", choice: "partChoice" };

  function lookOptions() {
    return OPTIONS.filter(function (o) { return !o.keep && !hasOwn(LOOK_SKIP, o.key); });
  }

  // 부분 하나에 쓰는 판 이름표. 「스킨 따라」 면 고른 스킨, 스킨이 내 판이면 그 판의 부분이에요
  function partPaletteId(c, part) {
    var own = PART_KEYS[part] ? c[PART_KEYS[part]] : "auto";
    if (own && own !== "auto" && hasOwn(PALETTES, own)) return own;
    if (hasOwn(PALETTES, c.theme)) return c.theme;
    var mine = c[c.theme];
    return mine && typeof mine === "object" && hasOwn(PALETTES, mine[part]) ? mine[part] : "original";
  }

  function readLook(c, slot) {
    var looks = c.looks;
    var look = looks && typeof looks === "object" && !Array.isArray(looks) && hasOwn(looks, slot) ? looks[slot] : null;
    return look && typeof look === "object" && !Array.isArray(look) ? look : null;
  }

  // base 에 from 의 모습을 담은 새 설정을 돌려줘요
  function withLook(base, slot, from) {
    var out = cloneObj(base);
    var look = {};
    lookOptions().forEach(function (o) { look[o.key] = from[o.key]; });
    if (/^mine\d$/.test(from.theme)) look.theme = "mine" + slot; // 다른 자리를 가리키면 그 자리를 바꿀 때 같이 변해요
    out.looks = {};
    LOOK_SLOTS.forEach(function (s) {
      var old = readLook(base, s);
      if (old) out.looks[s] = old;
    });
    out.looks[slot] = look;
    var parts = {};
    PALETTE_SRC.parts.forEach(function (part) { parts[part] = partPaletteId(from, part); });
    out["mine" + slot] = parts;
    return out;
  }

  // 담아 둔 모습을 고르던 값에 얹어요. 담은 뒤에 생긴 항목은 처음 값, 재료가 없는 것은 그대로 둬요
  function loadLook(draft, slot) {
    var look = readLook(draft, slot);
    var next = cloneObj(draft);
    var missing = false;
    if (!look) return { draft: next, missing: false };
    lookOptions().forEach(function (o) {
      if (o.ready === false) return;
      var val = hasOwn(look, o.key) ? coerceValue(o, look[o.key]) : null;
      if (val === null) val = o["default"];
      var v = (o.values || []).filter(function (x) { return x.value === val; })[0] || { value: val };
      if (v.ready !== false && valueReady(o, v)) next[o.key] = val;
      else missing = true;
    });
    return { draft: next, missing: missing };
  }

  // 한 줄 소개: 처음 값과 다른 것 가운데 맨 앞 하나와 나머지 수
  function describeLook(look) {
    if (!look) return "비어 있어요";
    var names = [];
    var more = 0;
    lookOptions().forEach(function (o) {
      if (o.ready === false || !hasOwn(look, o.key) || sameValue(look[o.key], o["default"])) return;
      if (names.length >= 1) {
        more += 1;
        return;
      }
      var v = visibleValues(o).filter(function (x) { return x.value === look[o.key]; })[0];
      if (!v) names.push(o.label + " " + look[o.key] + (o.unit || ""));
      else names.push(o.key === "theme" ? v.text : o.type === "bool" ? o.label : o.label + " " + v.text);
    });
    if (!names.length) return "원작 그대로";
    return names[0] + (more ? " 외 " + more + "가지" : "");
  }
