  // =========================================================================
  // 66. 내 판 셋 — 지금 꾸민 모습을 통째로 담아 두고 불러와요
  //   저장본의 looks = { "1": { 항목: 값 } }.
  //   편의 기능(제한 시간 · 힌트 · 퍼즐)과 「잠깐 끄기」는 게임 모습이 아니라서 안 담아요
  // =========================================================================
  var LOOK_SLOTS = ["1", "2", "3"];
  var LOOK_SKIP = { paused: true, qteMult: true, cautionHints: true, puzzleMoves: true };

  function lookOptions() {
    return OPTIONS.filter(function (o) { return !hasOwn(LOOK_SKIP, o.key); });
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
    out.looks = {};
    LOOK_SLOTS.forEach(function (s) {
      var old = readLook(base, s);
      if (old) out.looks[s] = old;
    });
    out.looks[slot] = look;
    return out;
  }

  // 담아 둔 모습을 고르던 값에 얹어요. 담은 뒤에 생긴 항목은 처음 값, 재료가 없는 것은 그대로 둬요
  function loadLook(draft, slot) {
    var look = readLook(draft, slot);
    var next = cloneObj(draft);
    var missing = false;
    if (!look) return { draft: next, missing: false };
    // 꼴과 색을 따로 담던 옛 판은 한쪽이라도 골랐으면 스킨을 켜요
    var skin = linkSkin({ shape: coerceValue(OPTION_BY_KEY.shape, look.shape), theme: coerceValue(OPTION_BY_KEY.theme, look.theme) }, false);
    lookOptions().forEach(function (o) {
      if (o.ready === false) return;
      var val = o.key === "shape" ? skin.shape : hasOwn(look, o.key) ? coerceValue(o, look[o.key]) : null;
      if (val === null) val = o["default"];
      var v = (o.values || []).filter(function (x) { return x.value === val; })[0] || { value: val };
      if (v.ready !== false && valueReady(o, v)) next[o.key] = val;
      else missing = true;
    });
    return { draft: linkSkin(next, true), missing: missing };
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
      else names.push(o.key === "shape" ? v.text : o.type === "bool" ? o.label : o.label + " " + v.text);
    });
    if (!names.length) return "원작 그대로";
    return names[0] + (more ? " 외 " + more + "가지" : "");
  }
