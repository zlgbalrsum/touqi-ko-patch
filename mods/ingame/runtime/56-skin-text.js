  // =========================================================================
  // 56. 눈 편한 판 · 밤 판의 글자색
  //   이 판들은 바탕이 어두워서, 게임이 그리는 글자 가운데 셋만 색표의 색으로 바꿔요.
  //     본문 회색(192) → dialogText · 어두운 붉은 글자 → accentText · 흐린 회색(보낸이 이름) → modal.muted
  //   사용자가 다른 글자색을 골랐으면 그 셋에 안 걸려서 그대로예요. 색은 palettes.json 이 원본이에요
  // =========================================================================
  function skinIsCalm(id) {
    var c = id && id !== "auto" && id !== "original" ? paletteOf(id).colors : {};
    return Boolean(c.dialogText && c.accentText && c.paperBg); // 바탕까지 어둡게 바꾸는 판만
  }

  // 대사는 대화 창의 판을, 나머지 글자는 스킨을 따라요. 창과 글자가 서로 다른 판이 되지 않게요
  function skinTextPalette(c) {
    var id = dialogInk ? partPaletteId(c, "dialog") : c.theme;
    return skinIsCalm(id) ? paletteOf(id) : null;
  }

  function skinTextColor(meta, pal) {
    var c = pal.colors;
    var hi = Math.max(meta.r, meta.g, meta.b);
    var lo = Math.min(meta.r, meta.g, meta.b);
    if (meta.r === 192 && hi === 192 && lo === 192) return c.dialogText;
    if (meta.r >= 80 && meta.r > 2.2 * Math.max(meta.g, meta.b)) return c.accentText;
    if (hi - lo <= 14 && hi >= 70 && hi <= 130) return pal.modal.muted;
    return null;
  }

  // 모드 창의 글자는 창이 스스로 색을 고르니 건드리지 않아요
  var skinUiTextNow = false;
  var skinOrigMakeUiText = makeUiText;
  makeUiText = function () {
    skinUiTextNow = true;
    try {
      return skinOrigMakeUiText.apply(this, arguments);
    } finally {
      skinUiTextNow = false;
    }
  };

  if (typeof root.SAL_setTextColor === "function") {
    var skinOrigSetTextColor = root.SAL_setTextColor;
    root.SAL_setTextColor = function (el, color) {
      var next = color;
      try {
        var pal = skinUiTextNow ? null : skinTextPalette(cfg);
        if (pal) {
          var meta = lookupColorMeta(color);
          var to = meta && skinTextColor(meta, pal);
          if (to) next = makeSALColor(to[0], to[1], to[2], meta.a);
        }
      } catch (_e) {}
      return skinOrigSetTextColor.call(this, el, next);
    };
  }
