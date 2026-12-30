"use strict";
// 글자를 창 화소 크기로 만들고 원래 크기로 답하는지, 창 크기를 읽는지, 장평 · 메움 글자가 맞는지 봐요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");
const tests = {};
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, a + " ≠ " + b);

// 게임 설정 파일처럼 앞뒤로 오가는 32바이트로 가린 글을 만들어요
function hidden(text) {
  const key = Array.from({ length: 32 }, (_, i) => (i * 37 + 11) & 255);
  return Uint8Array.from(Buffer.from(text, "latin1"), (b, i) => { const at = i % 64; return b ^ key[at > 31 ? 63 - at : at]; }).buffer;
}
const config = (w, full, line = "\n") => hidden(["{", '  "gameName": "Touqi",', '  "debugLog": false,', '  "winWidth": ' + w + ",", '  "winHeight": 644,', '  "fullScreen": ' + full, "}", " ".repeat(40)].join(line));

function make(o = {}) {
  const cfg = Object.assign({}, o.cfg);
  return buildHarness({ touqi_mod_cfg: JSON.stringify(cfg) }, FULL_DISK, Object.assign({ v: 2, eyes: {}, skin: {}, audio: null, screen: { w: 2560, h: 1440, dpi: 1.5 } }, o.index), {
    before(ctx) {
      ctx.SAL_request = (_u, _m, _t, cb) => cb(o.config ? 200 : 404, o.config || null);
      ctx.SAL_setTextFontSize = (el, size, line) => { el.px = size; el.line = line; };
      ctx.SAL_getTextSize = (el) => [String(el.text).length * el.px, el.px];
      ctx.SAL_setElementScale = (el, x, y) => { el.scale = [x, y]; };
      ctx.SAL_destroyElement = () => {};
      if (o.before) o.before(ctx);
    }
  });
}

tests["4K 전체 화면에서도 엔진이 그릴 수 있는 크기까지만 만들고, 글자 폭을 맞게 재요"] = () => {
  const sizes = [];
  const ctx = make({
    config: config(1148, true), cfg: { shape: "maedan", font: "engine" },
    index: { screen: { w: 3840, h: 2160, dpi: 2 }, have: ["shape_maedan"], engineFont: { id: "chosungu", label: "조선굴림", space: 0.3, lacks: "" } },
    before(c) {
      c.SAL_setTextFontSize = (el, size) => { el.px = size; sizes.push(size); };
      c.SAL_getTextSize = (el) => [el.px > 256 ? 9 : el.px, el.px]; // 실제 엔진은 256점을 넘으면 폭을 9 로 답했어요
    }
  });
  const face = ctx.__TOUQI_MODS__.readyFace(ctx.__TOUQI_MODS__.getCfg());
  const wide = ctx.__TOUQI_MODS__.glyphAdvance("가", { face, size: 24, spacing: 0 });
  assert.ok(wide > 15, "폭 " + wide);
  for (const size of [12, 24, 40, 64, 100]) ctx.SAL_setTextFontSize(ctx.SALText("가", null, false), size);
  assert.ok(Math.max(...sizes) <= 256, sizes.join());
};

tests["창 너비와 화면 배율로 배율을 셈해요"] = () => {
  near(make({ config: config(1148, false) }).__TOUQI_MODS__.sharpText().scale, 1148 * 1.5 / 960);
  near(make({ config: config(984, false, "\r\n") }).__TOUQI_MODS__.sharpText().scale, 984 * 1.5 / 960);
  near(make({ config: config(1148, true) }).__TOUQI_MODS__.sharpText().scale, 1440 / 540);
};
tests["설정 파일을 못 읽거나 깨졌으면 두 배로 그려요"] = () => {
  near(make().__TOUQI_MODS__.sharpText().scale, 2);
  near(make({ config: new Uint8Array(200).buffer }).__TOUQI_MODS__.sharpText().scale, 2);
};
tests["크게 만들고 줄여 놓아도 물으면 원래 크기예요"] = () => {
  const ctx = make({ config: config(1148, false) });
  const el = ctx.SALText("가나", null, false);
  ctx.SAL_setTextFontSize(el, 20, 24);
  assert.equal(el.px, 36);
  near(el.scale[0], 20 / 36);
  near(ctx.SAL_getTextSize(el)[0], 40);
  ctx.SAL_setElementScale(el, 0.5, 0.5);
  near(el.scale[0], 0.5 * 20 / 36);
};
tests["끄면 엔진 그대로예요"] = () => {
  const ctx = make({ config: config(1148, false), cfg: { sharpText: false } });
  const el = ctx.SALText("가나", null, false);
  ctx.SAL_setTextFontSize(el, 20);
  assert.equal(el.px, 20);
  assert.equal(el.scale, undefined);
};
tests["도트 글꼴로 그리는 글자는 건드리지 않아요"] = () => {
  const ctx = make({ config: config(1148, false) });
  const el = ctx.SALText("가", null, true);
  ctx.SAL_setTextFontSize(el, 26);
  assert.equal(el.px, 26);
};
tests["장평을 줄이면 폭만 줄어요"] = () => {
  const ctx = make({ config: config(1148, false), cfg: { textWide: 80 } });
  const el = ctx.SALText("가나", null, false);
  ctx.SAL_setTextFontSize(el, 20);
  near(ctx.SAL_getTextSize(el)[0], 32);
  near(ctx.SAL_getTextSize(el)[1], 20);
  near(el.scale[0], 0.8 * el.scale[1]);
};
tests["화면 글꼴에 없는 글자 하나는 도트 글꼴로 메워요"] = () => {
  const ctx = make({ index: { engineFont: { id: "chosungu", space: 0.3, lacks: "—" } }, before(c) { c.BitmapFont = { getInstance: () => ({ bitMapDataArr: { [encodeURIComponent("—")]: [0, 0, 0, 26] } }) }; } });
  const dash = ctx.SALText("—", null, false);
  assert.equal(dash.useBmp, true);
  ctx.SAL_setTextFontSize(dash, 13);
  near(dash.scale[1], 0.5);
  assert.equal(ctx.SALText("가", null, false).useBmp, false);
};
tests["처음 모습(맑은 고딕)에서도 얼굴 문자가 사라지지 않아요"] = () => {
  const kana = ["\uff9f", "\uff70", "\u309c"];
  const map = Object.fromEntries(kana.map((ch) => [encodeURIComponent(ch), [0, 0, 0, 26]]));
  const ctx = make({ index: { gaps: kana.join("") }, before(c) { c.BitmapFont = { getInstance: () => ({ bitMapDataArr: map }) }; } });
  kana.forEach((ch) => assert.equal(ctx.SALText(ch, null, false).useBmp, true, ch));
  assert.equal(ctx.SALText("가", null, false).useBmp, false);
};

// ---- 글꼴 모음(msyi.ttf 자리의 아홉 글꼴) ----
const FACES = { probe: ["\ue000", 1.75], chars: " 가나A굴사", space: { jua: 0.3, gaegu: 0.5 }, lacks: "—", map: { jua: "\ue001\ue002\ue003\ue004굴\ue00a", gaegu: "\ue005\ue006\ue007\ue008\ue009\ue00b" } };
const WIDE = { "\ue000": 1.75, "\ue002": 0.8, "\ue003": 0.7, "\ue004": 0.6, "\ue006": 0.9, "굴": 1, "가": 1, "나": 1 };
function mixed(cfg = {}, o = {}) {
  const styles = [];
  const ctx = make({
    config: o.config || config(1148, false), cfg: { font: "jua", ...cfg },
    index: { have: ["fonts/faces"], faces: FACES, ...(o.index || {}) },
    before(c) {
      c.SAL_getTextSize = (el) => el.useBmp ? [26, 26] : [Array.from(el.text).reduce((n, ch) => n + (o.gone && ch >= "\ue000" && ch < "\uf900" ? 0 : WIDE[ch] || 0.5), 0) * el.px, el.px];
      c.SAL_resetElement = (el, v) => { el.text = v; };
      c.SAL_setTextStyle = (el, s) => { el.style = s; styles.push(s); };
      c.SAL_setTextFont = () => {};
      c.SAL_getElementWidth = (el) => c.SAL_getTextSize(el)[0];
      if (o.before) o.before(c);
    }
  });
  return { ctx, m: ctx.__TOUQI_MODS__, styles };
}
tests["모음 글꼴을 고르면 글자를 옮겨 담은 자리로 그리고, 폭은 그 글꼴의 본래 폭이에요"] = () => {
  const { ctx, m } = mixed();
  const face = m.readyFace();
  near(m.glyphAdvance("가", { face, size: 24, spacing: 0 }), 0.8 * 24);
  near(m.glyphAdvance(" ", { face, size: 24, spacing: 0 }), 0.3 * 24);
  const el = ctx.SALText("가나", null, true);
  assert.equal(el.text, "\ue002\ue003");
  assert.equal(el.useBmp, false);
  near(ctx.SAL_getTextSize(el)[0], 1.5 * 24);
  ctx.SAL_resetElement(el, "나");
  assert.equal(el.text, "\ue003");
  near(ctx.SAL_getTextSize(el)[0], 0.7 * 24);
  assert.deepEqual(Array.from(m.getStatus().errors), []);
};
tests["작은 창부터 큰 창까지 글꼴 파일이 화소에 맞춰지고 장평을 바꿔도 높이가 같아요"] = () => {
  for (const w of [1280, 1920, 2560, 3840]) for (const width of [70, 100, 110]) {
    const { ctx } = mixed({ textWide: width }, { config: config(w, false), index: { screen: { w, h: w * 9 / 16, dpi: 1 } } });
    const el = ctx.SALText("가", null, true);
    assert.equal(el.useBmp, false);
    assert.equal(el.px, Math.round(24 * w / 960));
    near(el.px * el.scale[1], 24);
    near(ctx.SAL_getTextSize(el)[0], 24 * 0.8 * width / 100);
  }
};
tests["모음 글꼴에 없는 글자는 화면 글꼴로, 거기도 없으면 도트로 적어요"] = () => {
  const { ctx, m } = mixed();
  near(m.glyphAdvance("굴", { face: m.readyFace(), size: 24, spacing: 0 }), 24);
  assert.deepEqual([ctx.SALText("굴", null, true).text, ctx.SALText("굴", null, true).useBmp], ["굴", false]);
  assert.equal(ctx.SALText("—", null, true).useBmp, true);
};
tests["화면 글꼴에 없는 기호도 고른 글꼴에 있으면 그 글꼴로 그려요"] = () => {
  const { ctx } = mixed({}, { index: { engineFont: { id: "own", space: 0.3, lacks: "가굴" } } });
  const first = ctx.SALText("가", null, true);
  assert.deepEqual([first.text, first.useBmp], ["\ue002", false]);
  assert.equal(ctx.SALText("굴", null, true).useBmp, true);
};
tests["글꼴 파일이 원래대로 돌아가 있으면 빈칸이나 엉뚱한 글자 대신 원래 글꼴로 물러나요"] = () => {
  const { ctx, m } = mixed({}, { gone: true });
  assert.equal(m.readyFace(), null);
  const el = ctx.SALText("가", null, true);
  assert.deepEqual([el.text, el.useBmp], ["가", true]);
  assert.equal(m.getStatus().errors.length, 1);
  assert.match(m.getStatus().errors[0], /적용/);
};
tests["굵게는 글자색 테두리로, 외곽선은 밝은 글자에만 검은 테두리로 둘러요"] = () => {
  const bold = mixed({ fontWeight: "bold" });
  let el = bold.ctx.SALText("가", null, true);
  bold.ctx.SAL_setTextColor(el, bold.ctx.SALColor(200, 210, 220, 255));
  assert.deepEqual([el.style.style, el.style.color.r], [1, 200]);
  const thin = mixed();
  el = thin.ctx.SALText("가", null, true);
  thin.ctx.SAL_setTextColor(el, thin.ctx.SALColor(230, 220, 210, 255));
  assert.deepEqual([el.style.style, el.style.color.r, el.style.color.a], [1, 0, 170]);
  thin.ctx.SAL_setTextColor(el, thin.ctx.SALColor(20, 20, 20, 255));
  assert.equal(el.style.style, 0);
  const none = mixed({ textOutline: "off" });
  el = none.ctx.SALText("가", null, true);
  none.ctx.SAL_setTextColor(el, none.ctx.SALColor(230, 220, 210, 255));
  assert.equal(el.style.style, 0);
};
tests["설정 창의 글과 다른 화면 글은 모음 글꼴로 안 바뀌어요"] = () => {
  const { ctx } = mixed({ fontWeight: "bold" });
  const el = ctx.SALText("가", null, false);
  ctx.SAL_setTextColor(el, ctx.SALColor(200, 210, 220, 255));
  assert.equal(el.text, "가");
  assert.equal(el.style, undefined);
};
tests["글자 탭에서 고르면 다시 켜지 않고 바로 바뀌고, 견본도 그 글꼴이에요"] = () => {
  const { ctx, m } = mixed({ font: "pixel", v: 3 });
  const ui = openTab(ctx, "글자");
  ui.pick("글꼴", "주아");
  const shown = JSON.stringify(ui.sys._touqiModal.childList.map((c) => c && c.element && c.element.text));
  assert.ok(shown.includes("\ue00a"), "「사건과 얽힌 …」 의 첫 글자가 주아예요");
  ui.press("적용");
  assert.equal(m.getCfg().font, "jua");
  assert.deepEqual(Array.from(m.getStatus().restart), []);
};
tests["말풍선은 크기를 재는 것부터 그리는 것까지 고른 글꼴이에요"] = () => {
  const drawn = [];
  const { ctx } = mixed({ font: "gaegu" }, { before(c) {
    c.SALShowContainer = c.SALContainer;
    c.CChatItem = function () { this.setContentText = function () { drawn.push(c.SALText("가", null, false).text); }; this.setContentText(); };
  } });
  new ctx.CChatItem().setContentText();
  assert.deepEqual(drawn, ["\ue006", "\ue006"]);
};

const faults = [];
for (const [name, fn] of Object.entries(tests)) {
  try { fn(); } catch (e) { faults.push(name + " — " + (e.stack || e.message).slice(0, 400)); }
}
console.log(JSON.stringify({ ok: !faults.length, tests: Object.keys(tests).length, faults }));
if (faults.length) process.exitCode = 1;
