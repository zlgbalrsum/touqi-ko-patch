  // =========================================================================
  // 56. 눈 편한 판 · 밤 판의 글자색
  //   이 판들은 바탕이 어두워서, 게임이 그리는 글자 가운데 넷만 색표의 색으로 바꿔요.
  //     본문 회색(192) · 쪽지의 검은 쪽 번호 → dialogText · 어두운 붉은 글자 → accentText · 흐린 회색(보낸이 이름) → modal.muted
  //   사용자가 다른 글자색을 골랐으면 그 넷에 안 걸려서 그대로예요. 색은 palettes.json 이 원본이에요
  // =========================================================================
  function skinIsCalm(id) {
    var c = id && id !== "auto" && id !== "original" ? paletteOf(id).colors : {};
    return Boolean(c.dialogText && c.accentText && c.paperBg); // 바탕까지 어둡게 바꾸는 판만
  }

  // 대사는 대화 창의 판을, 나머지 글자는 스킨을 따라요. 창과 글자가 서로 다른 판이 되지 않게요
  function skinTextPalette(c) {
    if (framedInk || (drawing && drawing.style.ground)) return null; // 꼴 스킨 창 위의 글자는 이미 그 창에 맞는 색이에요
    var id = dialogInk ? partPaletteId(c, "dialog") : c.theme;
    return skinIsCalm(id) ? paletteOf(id) : null;
  }

  function skinTextColor(meta, pal) {
    var c = pal.colors;
    var hi = Math.max(meta.r, meta.g, meta.b);
    var lo = Math.min(meta.r, meta.g, meta.b);
    // 붉은 띠에 검게 적던 글(쪽지의 쪽 번호)은 띠가 어두워지면 묻혀요. 다른 검은 글은 바탕이 밝은 그대로라 두어요
    if (floatInk && hi <= 24 && meta.a >= 250) return c.dialogText;
    if (meta.r === 192 && hi === 192 && lo === 192) return c.dialogText;
    if (meta.r >= 80 && meta.r > 2.2 * Math.max(meta.g, meta.b)) return c.accentText;
    if (hi - lo <= 14 && hi >= 70 && hi <= 130) return pal.modal.muted;
    return null;
  }

  // 모드 창과 견본의 글자는 창이 스스로 색을 고르니 저장된 스킨 색으로 덮지 않아요
  var skinUiTextNow = false;
  var skinUiEls = makeElementStore();

  function withSkinUiText(fn) {
    var before = skinUiTextNow;
    skinUiTextNow = true;
    try {
      return fn();
    } finally {
      skinUiTextNow = before;
    }
  }

  var skinOrigMakeUiText = makeUiText;
  makeUiText = function () {
    var self = this;
    var args = arguments;
    return withSkinUiText(function () {
      var lbl = skinOrigMakeUiText.apply(self, args);
      if (lbl && lbl.element) skinUiEls.set(lbl.element, true);
      return lbl;
    });
  };

  if (typeof renderPreview === "function") {
    var skinOrigRenderPreview = renderPreview;
    renderPreview = function () {
      var self = this;
      var args = arguments;
      return withSkinUiText(function () { return skinOrigRenderPreview.apply(self, args); });
    };
  }

  if (typeof drawSampleLine === "function") {
    var skinOrigDrawSampleLine = drawSampleLine;
    drawSampleLine = function () {
      var self = this;
      var args = arguments;
      return withSkinUiText(function () { return skinOrigDrawSampleLine.apply(self, args); });
    };
  }

  if (typeof root.SAL_setTextColor === "function") {
    var skinOrigSetTextColor = root.SAL_setTextColor;
    root.SAL_setTextColor = function (el, color) {
      var next = color;
      try {
        if (skinUiTextNow) skinUiEls.set(el, true);
        var pal = skinUiTextNow || skinUiEls.get(el) ? null : skinTextPalette(cfg);
        if (pal) {
          var meta = lookupColorMeta(color);
          var to = meta && skinTextColor(meta, pal);
          if (to) next = makeSALColor(to[0], to[1], to[2], meta.a);
        }
      } catch (_e) {}
      return skinOrigSetTextColor.call(this, el, next);
    };
  }
