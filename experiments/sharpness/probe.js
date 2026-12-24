/* 선명도 재기 — 게임 「사본」의 엔진 글 끝에 run.py 가 붙이는 조각이에요. 묶음에도 스킨에도 들어가지 않아요.
   __PROBE_ITEMS__ 자리에 bake.py 가 만든 놓을 것 목록이 들어가요. 좌표는 모두 엔진 좌표(960x540)예요. */
(function (root) {
  var ITEMS = __PROBE_ITEMS__;
  var store = root.SAL_setStorage;
  var log = { errors: [], made: 0, info: {} };
  // 시험하는 동안 저장 · 소리를 막아요
  root.SAL_setStorage = function (k, v, ok) { if (typeof ok === "function") try { ok(); } catch (_e) {} };
  root.SAL_removeStorage = function () {};
  root.SAL_playAudio = function () {};
  function save() { try { store("probe_log", JSON.stringify(log)); } catch (_e) {} }
  function col(rgb, a) { return root.SALColor(rgb[0], rgb[1], rgb[2], a == null ? 255 : a); }

  var fonts = {};
  function place(parent, it) {
    var el;
    if (it.kind === "image") el = root.SALSprite(it.path, function () {}, function () { log.errors.push("그림 못 읽음 " + it.path); save(); });
    else if (it.kind === "ttf") {
      el = root.SALText(it.text, null, false);
      root.SAL_setTextFont(el, it.font || "微软雅黑");
      root.SAL_setTextFontSize(el, it.size);
      root.SAL_setTextColor(el, col(it.rgb || [255, 255, 255]));
      if (it.style) root.SAL_setTextStyle(el, { style: it.style, color: col([255, 0, 0]), offsetX: 1, offsetY: 1 });
    } else if (it.kind === "bitmap") {
      el = root.SALText(it.text, null, true);
      root.SAL_setTextFont(el, fonts[it.font]);
      root.SAL_setTextFontSize(el, it.size);
      root.SAL_setTextColor(el, col([255, 255, 255]));
    } else if (it.kind === "box") el = root.SALGraphic(0, [0, 0, it.w, it.h], col(it.rgb));
    if (it.wrap) { // 반투명 묶음 · 잘라 내기 안에서도 또렷한지
      var box = it.wrap.show ? root.SALShowContainer(it.wrap.w, it.wrap.h) : root.SALGraphic(0, [0, 0, it.wrap.w, it.wrap.h], col([0, 0, 0]));
      root.SAL_addElement(box, el);
      if (it.wrap.opacity) root.SAL_setElementOpacity(box, it.wrap.opacity);
      if (it.wrap.clip) root.SAL_setElementClip(box, 0, 0, it.wrap.w, it.wrap.h);
      if (it.scale) root.SAL_setElementScale(el, it.scale, it.scale);
      el = box;
    } else if (it.scale) root.SAL_setElementScale(el, it.scale, it.scale);
    root.SAL_setPosition(el, it.x, it.y);
    root.SAL_addElement(parent, el);
    if (it.kind === "ttf" || it.kind === "bitmap") log.info[it.id] = root.SAL_getTextSize(el);
    log.made++;
  }

  function build() {
    var top = root.SALGraphic(0, [0, 0, 960, 540], col([0, 0, 0]));
    ITEMS.fonts.forEach(function (f) {
      try { fonts[f.id] = root.SAL_setBitmapFont(root.g, f.glyphs, f.pages, function () {}, false); }
      catch (e) { log.errors.push("글자 판 " + f.id + " " + e); }
    });
    root.SAL_setElementIndex(root.g, top, 999999);
    root.SAL_setTimeout(function () {
      ITEMS.items.forEach(function (it) { try { place(top, it); } catch (e) { log.errors.push(it.id + " " + e); } });
      log.done = true;
      save();
    }, 1500);
  }
  var beats = 0;
  save();
  var wait = root.SAL_setInterval(function () {
    log.beat = ++beats;
    log.state = [typeof root.g, typeof root.tv, Boolean(root.tv && root.tv.data), Boolean(root.tv && root.tv.data && root.tv.data.System)];
    save();
    if (!root.g || !root.tv || !root.tv.data || !root.tv.data.System) return;
    root.SAL_clearInterval(wait);
    try { build(); } catch (e) { log.errors.push(String((e && e.stack) || e)); save(); }
  }, 500);
})(globalThis);
