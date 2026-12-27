"use strict";
// 대사 색 · 자간 · 줄 간격 · 그림자 · 「글자」 탭. 부르는 쪽은 test_fonts.py 예요
const assert = require("assert");
const vm = require("vm");
const { buildHarness, openTab, plain } = require("./engine_harness.js");

const save = (obj) => ({ touqi_mod_cfg: JSON.stringify(obj) });
const tests = {};

const GAME_FONT = "font/Fusion Pixel monospaced";
// 진짜 엔진의 updateMessage 와 같은 순서로 도는 대사 창. 글자마다: 찾기 → 끼우기(42) → 놓기 → 너비 묻기
const REAL_MESSAGE = `
  var utils = {
    TextAnalysis: function (t) { return t ? String(t).replace(/\\\\n/g, String.fromCharCode(200)) : ""; },
    madeString: function (t) { return utils.TextAnalysis(t); }
  };
  tv.data.System.FontSize = 26;
  tv.data.System.FontTalkColor = new OColorVal(192, 192, 192);
  tv.data.System.MessageBox = { Talk: { textX: 20, textY: 30, backX: 100, backY: 380 }, Name: {} };
  BitmapFont.getInstance().blankSpaceW = 13;
  BitmapFont.getInstance().fontHeight = 26;
  SAL_getTextSize = function (el) { return [el.text.charCodeAt(0) < 128 ? 13 : 26, 26]; };
  var OldMessage = CMessage;
  CMessage = function () {
    OldMessage.call(this);
    this.lineHeight = 26;
    var boxY = 380, m = "", k = "", H = 0, W = 0, O = null, roll = false;
    this.view.setChildIndex = function (el, z) { el.z = z; this.addChild(el); };
    this.setHightMessagePosition = function (x, y) { boxY = y; };
    this.setFontVisible = function (on) { this.bitMapFontArr.forEach(function (el) { if (el) SAL_setElementVisible(el, on); }); };
    this.clearTextBitmapFont = function () {
      if (!this.bitMapFontArr.length) return;
      this.bitMapFontArr.forEach(function (el) { if (el) SAL_destroyElement(el); });
      this.bitMapFontArr.length = 0;
    };
    this.Talk = function (t, y) {
      this.clearTextBitmapFont();
      this.isRoll = Boolean(t[17]);
      this.setHightMessagePosition(100, y === undefined ? 380 : y);
      k = t[2]; H = 0; W = 0;
      this.updateMessage();
    };
    this.refresh = function () {
      this.clearTextBitmapFont();
      O = tv.data.System.FontTalkColor;
      m = utils.TextAnalysis(k); k = "";
    };
    this.updateMessage = function () {
      while (m.length) {
        var ch = m[0]; m = m.slice(1);
        if (ch.charCodeAt(0) === 200) { H = 0; W += 39; continue; }
        if (ch === "<") { O = new OColorVal(255, 0, 0); continue; }
        if (ch === ">") { O = new OColorVal(192, 192, 192); continue; }
        if (ch === "!") throw new Error("그리다 멈춤");
        if (ch === " ") { H += BitmapFont.getInstance().blankSpaceW; this.bitMapFontArr.push(0); continue; }
        var el = BitmapFont.getInstance().findBitmapTxt(ch, O.getColor());
        this.view.setChildIndex(el, 42);
        if (this.isRoll) SAL_setPosition(el, H, W);
        else SAL_setPosition(el, parseInt(100 + 20 + H), parseInt(boxY + 30 + W));
        this.bitMapFontArr.push(el);
        H += SAL_getTextSize(el)[0];
      }
      if (k.length) this.refresh();
    };
  };
`;

const before = (ctx) => vm.runInContext(REAL_MESSAGE, ctx);
function say(cfg, text, { y, roll, index, face } = {}) {
  const ctx = buildHarness(cfg ? save(cfg) : {}, [], index, { before });
  const cm = new ctx.CMessage();
  const talk = ["이름", "", text];
  if (face) talk[3] = face;
  if (roll) talk[17] = "1";
  cm.Talk(talk, y);
  cm.updateMessage();
  return { ctx, cm, glyphs: Array.from(cm.bitMapFontArr.filter(Boolean)) };
}
const pos = (els) => plain(Array.from(els, (el) => [el.x, el.y]));
const rgb = (el) => [el.color.r, el.color.g, el.color.b];

tests["처음 값이면 글꼴 경로도 대사도 원작 그대로예요"] = () => {
  const { ctx, cm, glyphs } = say(null, "가 나\\n다");
  assert.deepStrictEqual(pos(glyphs), [[120, 410], [159, 410], [120, 449]]);
  assert.deepStrictEqual(rgb(glyphs[0]), [192, 192, 192]);
  assert.deepStrictEqual(plain(cm._touqiShadows), []);
  assert.strictEqual(cm._touqiStyle, null, "처음 값이면 끼어들지 않아요");
  for (const f of ["$26.xfi", "$26$3.png", "$18.xfi", "$18$1.png"]) {
    assert.ok(ctx.fileListFato(GAME_FONT + f).startsWith("https://cdn.orig/"));
  }
};

tests["자간은 한글 · 반각 · 빈칸이 같은 비율로 좁아지고 그린 뒤에는 원래 너비로 답해요"] = () => {
  const { ctx, glyphs } = say({ letterSpacing: -2 }, "가a 나");
  assert.deepStrictEqual(pos(glyphs).map((p) => p[0]), [120, 144, 168]); // 26→24, 13→12, 빈칸 13→12
  assert.deepStrictEqual(pos(say({ letterSpacing: -1 }, "가a 나").glyphs).map((p) => p[0]), [120, 145, 169]); // 26→25, 13→12, 빈칸 13→12
  assert.deepStrictEqual(pos(say({ letterSpacing: -3 }, "가a 나").glyphs).map((p) => p[0]), [120, 143, 165]); // 26→23, 13→11, 빈칸 13→11
  assert.deepStrictEqual(pos(say({ letterSpacing: -4 }, "가a 나").glyphs).map((p) => p[0]), [120, 143, 165]); // 도트는 -3 까지
  assert.strictEqual(ctx.SAL_getTextSize(glyphs[0])[0], 26);
  assert.strictEqual(vm.runInContext("BitmapFont.getInstance().blankSpaceW", ctx), 13);
};

tests["도트는 3 까지만 좁아져요"] = () => {
  assert.deepStrictEqual([-2, -3, -4].map((sp) => say({ letterSpacing: sp }, "가나").glyphs[1].x), [144, 143, 143]);
};

tests["고른 글꼴이 무엇이든 게임의 도트 글꼴 파일은 그대로 읽어요"] = () => {
  for (const font of ["jua", "notosans", "engine"]) {
    const ctx = buildHarness(save({ font }), ["Asset/mod/fonts/notosans/26.xfi", "Asset/mod/fonts/jua/26.xfi"]);
    for (const f of ["$26.xfi", "$26$3.png", "$18.xfi", "$18$1.png"]) assert.ok(ctx.fileListFato(GAME_FONT + f).startsWith("https://"), font + f);
    assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().restart), [], "다시 켜지 않아도 바뀌어요");
  }
};

tests["줄 간격은 세 줄에도 먹고, 창이 옮겨져도 맞아요"] = () => {
  assert.deepStrictEqual(pos(say({ lineHeight: 44 }, "가\\n나").glyphs), [[120, 410], [120, 454]]);
  assert.deepStrictEqual(pos(say({ lineHeight: 44 }, "가\\n나", { y: 57 }).glyphs), [[120, 87], [120, 131]]);
  assert.deepStrictEqual(pos(say({ lineHeight: 44 }, "가\\n나\\n다").glyphs), [[120, 410], [120, 454], [120, 498]]);
};

tests["글자 색은 대사 기본색에만 먹고 따로 칠한 색은 그대로예요"] = () => {
  const { ctx, glyphs } = say({ textColor: "pink" }, "가<나>다");
  assert.deepStrictEqual(glyphs.map(rgb), [[255, 214, 226], [255, 0, 0], [255, 214, 226]]);
  assert.strictEqual(vm.runInContext("tv.data.System.FontTalkColor.R", ctx), 192, "원본 색은 건드리지 않아요");
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepStrictEqual(rgb(glyphs[0]), [255, 214, 226]);
};

tests["스킨 따라 고른 색도 외곽선이 걸릴 만큼 밝아요"] = () => {
  const ctx = buildHarness({}, []);
  const schema = ctx.__TOUQI_MODS__.schema.options.find((o) => o.key === "theme");
  const luma = ([r, g, b]) => (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  for (const { value } of schema.values) {
    const color = rgb(say({ theme: value }, "가").glyphs[0]);
    if (value === "original") assert.deepStrictEqual(color, [192, 192, 192]);
    else assert.ok(luma(color) >= 0.745, `${value} ${color}`);
  }
  for (const { value } of ctx.__TOUQI_MODS__.schema.options.find((o) => o.key === "textColor").values) {
    if (value !== "auto") assert.ok(luma(rgb(say({ textColor: value }, "가").glyphs[0])) >= 0.745, value);
  }
};

tests["그림자는 글자 밑에 깔리고, 글자가 사라지면 같이 사라져요"] = () => {
  const { cm, glyphs } = say({ textShadow: "soft", lineHeight: 42 }, "가나\\n다");
  const shadows = cm._touqiShadows;
  assert.strictEqual(shadows.length, 3);
  assert.deepStrictEqual(pos(shadows), pos(glyphs).map(([x, y]) => [x + 2, y + 2]));
  assert.ok(shadows.every((s) => s.z === 41 && s.color.r === 0 && s.color.a === 120));
  assert.deepStrictEqual(plain(shadows.map((s) => s.text)), ["가", "나", "다"]);
  assert.ok(!cm.bitMapFontArr.includes(shadows[0]), "엔진의 글자 목록에는 안 넣어요");
  cm.setFontVisible(false);
  assert.ok(shadows.every((s) => s.visible === false));
  const old = shadows.slice();
  cm.Talk(["", "", "라"]);
  assert.ok(old.every((s) => s.disposed));
  cm.updateMessage();
  assert.strictEqual(cm._touqiShadows.length, 1);
  cm.clearTextBitmapFont();
  assert.strictEqual(cm._touqiShadows.length, 0);
};

tests["굴러가는 글은 자리 · 너비 · 그림자를 안 건드려요"] = () => {
  const cfg = { letterSpacing: -2, lineHeight: 44, textShadow: "strong", textColor: "mint" };
  const { cm, glyphs } = say(cfg, "가 나\\n다", { roll: true });
  assert.deepStrictEqual(pos(glyphs), [[0, 0], [39, 0], [0, 39]]);
  assert.strictEqual(cm._touqiShadows.length, 0);
  assert.deepStrictEqual(rgb(glyphs[0]), [206, 246, 226]);
};

tests["얼굴 그림이 붙은 대사에도 자간 · 줄 간격이 먹고 빈칸 폭이 되돌아와요"] = () => {
  const { ctx, cm, glyphs } = say({ letterSpacing: -2, lineHeight: 44 }, "가a 나\\n다", { face: "face.png" });
  assert.strictEqual(cm._touqiStyle.plan, null);
  assert.deepStrictEqual(pos(glyphs), [[120, 410], [144, 410], [168, 410], [120, 454]]);
  assert.strictEqual(ctx.SAL_getTextSize(glyphs[0])[0], 26);
  assert.strictEqual(vm.runInContext("BitmapFont.getInstance().blankSpaceW", ctx), 13);
  const plainFace = say(null, "가 나\\n다", { face: "face.png" });
  assert.strictEqual(plainFace.cm._touqiStyle, null);
};

tests["그리다 고장 나도 너비가 좁아진 채 남지 않아요"] = () => {
  const { ctx } = say({ letterSpacing: -2 }, "가");
  const cm = new ctx.CMessage();
  cm.Talk(["", "", "가!나"]);
  assert.throws(() => cm.updateMessage(), /그리다 멈춤/);
  assert.strictEqual(vm.runInContext("BitmapFont.getInstance().blankSpaceW", ctx), 13);
  assert.strictEqual(ctx.SAL_getTextSize(cm.bitMapFontArr[0])[0], 26);
  const own = cm.view.setChildIndex;
  assert.strictEqual(own, cm.view.setChildIndex);
};

tests["글자 탭의 견본은 밑그림 위에 그려지고, 도트면 구워 둔 견본 그림을 써요"] = () => {
  const ctx = buildHarness({}, ["Asset/mod/preview/font-pixel.png"]);
  vm.runInContext("oaudio.update()", ctx);
  const ui = openTab(ctx, "글자");
  const pics = () => plain(ui.sys._touqiModal.childList.filter((c) => c && c.imageUrl).map((c) => c.imageUrl));
  assert.deepStrictEqual(pics(), ["Asset/mod/preview/font-pixel.png"]);
  assert.ok(ui.texts().some((t) => t.includes("도트")), ui.texts().join("|"));
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["큰 글자 묶음은 한 번에 켜지고 한 번에 풀려요"] = () => {
  const ctx = buildHarness({}, []);

  const ui = openTab(ctx, "글자");
  const factory = plain(ctx.__TOUQI_MODS__.getCfg());
  ui.press("★ 폰으로 볼 때 큰 글자").press("적용");
  const big = ctx.__TOUQI_MODS__.getCfg();
  assert.deepStrictEqual([big.font, big.fontWeight, big.fontSize, big.textOutline, big.qteMult, big.cautionHints, big.puzzleMoves],
    ["auto", "bold", "large", "strong", 2, true, true], "글꼴 모음이 없는 무대라 글꼴만 그대로예요");
  assert.strictEqual(big.theme, factory.theme, "스킨은 그대로예요");
  ui.press("큰 글자 묶음 풀기").press("적용");
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getCfg()), factory);
};

for (const [name, fn] of Object.entries(tests)) {
  try {
    fn();
  } catch (err) {
    err.message = `「${name}」 ${err.message}`;
    throw err;
  }
}
console.log(JSON.stringify({ passed: Object.keys(tests).length }));
