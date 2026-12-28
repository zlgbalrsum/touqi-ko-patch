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
  SAL_setElementScale = function (el, x, y) { el.sx = x; el.sy = y; };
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
        if (typeof __oneAtATime === "boolean" && __oneAtATime) return;
      }
      if (k.length) this.refresh();
    };
  };
`;

const before = (ctx) => vm.runInContext(REAL_MESSAGE, ctx);
function say(cfg, text, { y, roll, index, face, setup } = {}) {
  const ctx = buildHarness(cfg ? save(cfg) : {}, [], index, { before(c) { before(c); if (setup) setup(c); } });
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

tests["대사 크기와 여백, 문단과 낱말을 각각 조절하고 정렬해요"] = () => {
  const base = { dialogScale: 115, wordGap: 6, paragraphGap: 9, dialogInset: 12 };
  const { cm, glyphs } = say(base, "가 나\\n다");
  assert.strictEqual(cm._touqiStyle.plan.look.size, 26 * 1.15);
  assert.ok(glyphs.every((g) => Math.abs(g.sx - 1.15) < .001 && Math.abs(g.sy - 1.15) < .001));
  assert.deepStrictEqual(pos(glyphs), [[132, 410], [184, 410], [132, 458]]);
  const right = say({ ...base, dialogAlign: "right" }, "가나\\n다");
  assert.deepStrictEqual(pos(right.glyphs), [[734, 410], [764, 410], [764, 458]]);
  const center = say({ ...base, dialogAlign: "center" }, "가나");
  assert.deepStrictEqual(pos(center.glyphs), [[433, 410], [463, 410]]);
  assert.strictEqual(say(base, "가나", { roll: true }).cm._touqiStyle, null);
};

tests["그림자 위치와 색, 농도를 바꾸고 0에서 보조 글자를 만들지 않아요"] = () => {
  const custom = { textShadow: "strong", shadowTint: "wine", shadowX: -4, shadowY: 3, shadowDensity: 60 };
  const { cm } = say(custom, "가나");
  assert.deepStrictEqual(pos(cm._touqiShadows), [[116, 413], [142, 413]]);
  assert.ok(cm._touqiShadows.every((el) => el.color.a === 120 && el.color.r > el.color.g));
  assert.strictEqual(say({ ...custom, shadowDensity: 0 }, "가").cm._touqiShadows.length, 0);
  assert.strictEqual(say({ ...custom, textShadow: "off" }, "가").cm._touqiShadows.length, 0);
};

tests["글자 세부값은 적용 후 다시 열어도 유지되고 이 탭 초기화로 돌아가요"] = () => {
  const ctx = buildHarness({}, []);
  const ui = openTab(ctx, "글자");
  const initial = plain(ctx.__TOUQI_MODS__.getCfg());
  ui.press("배치").pick("대사 정렬", "가운데").press("+").press("먹선").pick("외곽선 색", "자주");
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getCfg()), initial);
  ui.press("적용");
  const again = buildHarness(ctx.__storage, []);
  const got = again.__TOUQI_MODS__.getCfg();
  assert.deepStrictEqual([got.dialogScale, got.dialogAlign, got.edgeTint], [101, "center", "wine"]);
  openTab(again, "글자").press("먹선").press("이 탭 초기화").press("이 탭 초기화");
  assert.deepStrictEqual(plain(again.__TOUQI_MODS__.getCfg()), initial);
};

tests["밝은 화면 글자에만 먹선 두께와 색을 쓰고 꺼짐·굵게와 충돌하지 않아요"] = () => {
  const values = { v: 3, font: "engine", edgeTint: "indigo", edgeWidth: 3, edgeDensity: 60 };
  function outline(cfg = {}, light = 235) {
    const ctx = buildHarness(save({ ...values, ...cfg }), [], { have: ["fonts/engine"], engineFont: { space: 0.32 } }, {
      before(c) {
        c.SAL_setElementScale = (el, x, y) => Object.assign(el, { xScale: x, yScale: y });
        c.SAL_setTextStyle = (el, style) => { el.style = style; };
        c.SAL_setTextFont = () => {};
      }
    });
    const ui = openTab(ctx, "글자");
    const glyph = ui.sys._touqiModal.childList.find((n) => n.useBitmapFont && n.text === "사" && n.element?.style && n.y > 150);
    assert.ok(glyph, "견본 글자에 외곽선이 있어야 해요");
    ctx.SAL_setTextColor(glyph.element, ctx.SALColor(light, light, light, 255));
    return plain(glyph.element.style);
  }
  const ink = outline();
  assert.deepStrictEqual([ink.style, ink.color.a, ink.offsetX, ink.offsetY], [1, 102, 3, 3]);
  assert.ok(ink.color.b > ink.color.r);
  assert.strictEqual(outline({}, 20).style, 0);
  assert.strictEqual(outline({ textOutline: "off" }).style, 0);
  assert.strictEqual(outline({ edgeDensity: 0 }).style, 0);
  const bold = outline({ fontWeight: "bold" });
  assert.deepStrictEqual([bold.offsetX, bold.color.b], [1, 235]);
};

tests["게임 대사와 미리보기의 화면 글꼴이 같은 먹선 값을 받아요"] = () => {
  const { glyphs } = say({ v: 3, font: "engine", textColor: "white", edgeTint: "indigo", edgeWidth: 3, edgeDensity: 60 }, "가나", {
    index: { have: ["fonts/engine"], engineFont: { space: 0.3 } },
    setup(c) {
      c.SAL_setTextFont = () => {};
      c.SAL_setTextStyle = (el, style) => { el.style = style; };
      c.SAL_getTextSize = (el) => [el.size, el.size];
    }
  });
  for (const el of glyphs) {
    assert.deepStrictEqual([el.style.style, el.style.color.a, el.style.offsetX, el.style.offsetY], [1, 102, 3, 3]);
    assert.ok(el.style.color.b > el.style.color.r);
  }
};

function liveTalk(initial, line = "가나 나가\\n나가", face) {
  const { ctx, cm, glyphs } = say(initial, line, {
    face,
    index: { have: ["fonts/engine"], engineFont: { space: 0.3 } },
    setup(c) {
      c.SAL_setTextFont = () => {};
      c.SAL_setTextStyle = (el, style) => { el.style = style; };
      c.SAL_getTextSize = (el) => el.useBmp ? [26, 26] : [el.size, el.size];
      c.CTextChoice = function () {
        this.usedList = [];
        this.waiting = true;
        this.initChoice = () => { this.redraws = (this.redraws || 0) + 1; };
        this.setupTimeBar = (a, b, m, left) => { this.left = left; };
        this.updateTimeBar = (m, left) => { this.left = left; };
      };
    }
  });
  cm._showing = cm._talking = cm.isDubbing = true;
  cm.voiceFinish = false;
  ctx.tv.canvas.message = [cm];
  ctx.tv.canvas.msgIndex = 0;
  const tc = ctx.tv.canvas.TextChoice = new ctx.CTextChoice();
  tc.initChoice();
  tc.setupTimeBar("처음", "끝", 50, 50);
  tc.updateTimeBar(50, 13);
  const calls = [];
  cm.Talk = () => calls.push("대사 재시작");
  cm.updateMessage = () => calls.push("다음 글자");
  const current = () => Array.from(cm.bitMapFontArr.filter(Boolean));
  return { ctx, cm, tc, glyphs, current, calls, ui: openTab(ctx, "글자") };
}

tests["열린 대사를 다시 시작하지 않고 미리 보고 취소하면 같은 글자와 그림자로 돌아가요"] = () => {
  const { ctx, cm, tc, glyphs, current, calls, ui } = liveTalk({ textShadow: "soft" });
  const before = plain(ctx.__TOUQI_MODS__.getCfg());
  const oldShadows = cm._touqiShadows.slice();
  const arr = cm.bitMapFontArr;
  const count = cm.view.childList.length;
  ui.press("연민트").press("배치").pick("대사 정렬", "오른쪽");
  assert.ok(current()[0].x > glyphs[0].x);
  assert.deepStrictEqual(rgb(current()[0]), [206, 246, 226]);
  for (let i = 0; i < 20; i++) {
    ui.press(i % 2 ? "-" : "+");
    assert.strictEqual(cm.bitMapFontArr, arr);
    assert.strictEqual(ctx.tv.canvas.message[0], cm);
    assert.equal(current().map(g => g.text).join(""), "가나나가나가");
    assert.ok(cm.view.childList.length <= count + glyphs.length * 2);
    assert.ok(glyphs.concat(oldShadows).every(g => !g.visible && !g.disposed));
    assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getCfg()), before);
  }
  const trial = current();
  ui.press("닫기").press("닫기");
  assert.ok(trial.every(g => g.disposed));
  assert.ok(glyphs.concat(oldShadows).every(g => g.visible && !g.disposed));
  assert.strictEqual(current()[0], glyphs[0]);
  assert.strictEqual(cm._touqiShadows[0], oldShadows[0]);
  assert.deepStrictEqual([cm.isDubbing, cm.voiceFinish, tc.left, ctx.tv.canvas.msgIndex], [true, false, 13, 0]);
  assert.deepStrictEqual(calls, []);
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["열린 대사에서 고른 글꼴과 먹선을 확정하고 다시 미리 본 뒤 이전 적용값으로 돌아가요"] = () => {
  const { ctx, cm, tc, glyphs, current, calls, ui } = liveTalk();
  ui.press("조선굴림").press("흰색").press("먹선").pick("외곽선 색", "쪽빛").press("+");
  const trial = current();
  assert.ok(trial.every(g => g.style.offsetX === 2 && g.style.color.b > g.style.color.r));
  ui.press("적용");
  assert.strictEqual(trial[0], current()[0]);
  assert.ok(glyphs.every(g => g.disposed));
  assert.equal(ctx.__TOUQI_MODS__.getCfg().edgeWidth, 2);
  ui.press("+");
  assert.equal(current()[0].style.offsetX, 3);
  ui.press("닫기").press("닫기");
  assert.strictEqual(current()[0], trial[0]);
  assert.equal(current()[0].style.offsetX, 2);
  assert.ok(!cm._touqiOriginalLetters && tc.left === 13);
  assert.deepStrictEqual(calls, []);
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["숨긴 글은 미리보기에도 안 나오고 판을 비우면 이전 글자까지 정리해요"] = () => {
  const { cm, glyphs, current, ui } = liveTalk();
  cm.setFontVisible(false);
  ui.press("연민트");
  assert.ok(current().every(g => !g.visible));
  cm.setFontVisible(true);
  assert.ok(current().every(g => g.visible));
  assert.ok(glyphs.every(g => !g.visible));
  cm.clearTextBitmapFont();
  ui.press("닫기").press("닫기");
  assert.equal(current().length, 0);
  assert.ok(glyphs.every(g => g.disposed));
  assert.ok(!cm._touqiOriginalLetters);
};

tests["글꼴을 늦게 받은 뒤 닫아도 임시 글꼴로 되돌아가지 않아요"] = () => {
  for (const switchToPixel of [false, true]) {
    let complete;
    const f = "Asset/mod/fonts/notoserifhd/52";
    const ctx = buildHarness(save({ v: 3, shape: "maedan", theme: "meok", font: "auto" }), [f + ".xfi", f + "-1.png"], {
      have: ["shape_maedan", "skin_meok", "fonts/notoserifhd"]
    }, { before(c) {
      before(c);
      c.SAL_setTextFont = (el, font) => { el.font = font; };
      c.SAL_request = (url, method, type, cb) => { complete = cb; };
      c.SAL_setBitmapFont = () => ({ name: "시험 글꼴" });
    } });
    ctx.oaudio.update();
    const cm = new ctx.CMessage();
    cm.Talk(["이름", "", "가가"]);
    cm.updateMessage();
    cm._showing = true;
    ctx.tv.canvas.message = [cm];
    const ui = openTab(ctx, "글자");
    if (switchToPixel) ui.press("도트");
    const buf = new ArrayBuffer(34), v = new DataView(buf);
    [1, 1, 52, 52, 1, 0, 42].forEach((n, i) => v.setInt32(i * 4, n, true));
    v.setUint16(32, "가".charCodeAt(0), true);
    complete(200, buf);
    ui.press("닫기");
    if (switchToPixel) ui.press("닫기");
    assert.strictEqual(cm._touqiStyle.ink?.face, ctx.__TOUQI_MODS__.readyFace());
    assert.equal(cm.bitMapFontArr[0].font?.name, "시험 글꼴");
    assert.ok(!cm._touqiOriginalLetters);
  }
};

tests["한 번 미리 그리는 데 실패해도 같은 값으로 적용하면 다시 그려요"] = () => {
  const { cm, ctx, ui, current, calls } = liveTalk();
  ui.press("연민트");
  const sal = ctx.SALText;
  let once = true;
  ctx.SALText = (ch, font, dot) => {
    if (once && dot && ch === "가") { once = false; return null; }
    return sal(ch, font, dot);
  };
  ui.press("연분홍");
  assert.equal(once, false);
  assert.deepStrictEqual(rgb(current()[0]), [206, 246, 226]);
  ui.press("적용");
  assert.deepStrictEqual(rgb(current()[0]), [255, 214, 226]);
  assert.ok(!cm._touqiOriginalLetters);
  assert.deepStrictEqual(calls, []);
};

tests["대사가 한 글자씩 나오는 사이 바꾸고 취소하거나 적용해도 순서와 개수가 같아요"] = () => {
  for (const save of [false, true]) {
    const { ctx, cm } = say(null, "가나 다라", { setup(c) { c.__oneAtATime = true; } });
    cm._showing = true;
    ctx.tv.canvas.message = [cm];
    const drawn = () => Array.from(cm.bitMapFontArr, (g) => g ? g.text : " ").join("");
    assert.equal(drawn(), "가");
    const ui = openTab(ctx, "글자").press("연민트");
    assert.equal(drawn(), "가");
    cm.updateMessage();
    assert.equal(drawn(), "가나");
    if (save) ui.press("적용");
    else ui.press("닫기").press("닫기");
    assert.equal(drawn(), "가나");
    cm.updateMessage();
    cm.updateMessage();
    assert.equal(drawn(), "가나 다라");
    for (const el of cm.bitMapFontArr.filter(Boolean)) assert.deepStrictEqual(rgb(el), save ? [206, 246, 226] : [192, 192, 192]);
    assert.ok(!cm._touqiOriginalLetters);
    assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
  }
};

tests["미리 보는 도중 감췄던 대사는 다시 보일 때 저장한 값으로 돌아와요"] = () => {
  const { cm, ctx, current, ui } = liveTalk();
  cm.view.setVisible(false);
  ui.press("연민트").press("적용");
  cm.view.setVisible(true);
  cm.setFontVisible(true);
  assert.deepStrictEqual(rgb(current()[0]), [206, 246, 226]);
  assert.equal(ctx.__TOUQI_MODS__.getCfg().textColor, "mint");
  assert.ok(!cm._touqiOriginalLetters);
};

tests["선택지를 그리다 멈춰도 설정 조절을 계속하고 남은 시간을 유지해요"] = () => {
  const { ctx, cm, current, ui, tc } = liveTalk();
  const original = tc.initChoice;
  tc.initChoice = () => { throw new Error("모의 선택지 중단"); };
  ui.press("연민트");
  assert.ok(ctx.__TOUQI_MODS__.getStatus().errors.some(e => e.includes("모의 선택지 중단")));
  tc.initChoice = original;
  ui.press("연분홍").press("적용");
  assert.equal(tc.left, 13);
  assert.ok(!cm._touqiOriginalLetters);
  assert.deepStrictEqual(rgb(current()[0]), [255, 214, 226]);
};

tests["선택지 미리보기만 한 번 실패했을 때 같은 값을 적용하면 한 번 더 그려요"] = () => {
  const { ui, tc } = liveTalk();
  const previous = tc.redraws;
  const original = tc.initChoice;
  tc.initChoice = () => { throw new Error("모의 선택지 중단"); };
  ui.press("연민트");
  tc.initChoice = original;
  ui.press("적용");
  assert.equal(tc.redraws, previous + 1);
  assert.equal(tc.left, 13);
  ui.press("적용");
  assert.equal(tc.redraws, previous + 1);
};

tests["얼굴이 있는 대사의 자간을 미리 바꾸면 출력 중인 다음 글자의 자리까지 바뀌어요"] = () => {
  const { ui, current, calls } = liveTalk(null, "가나 다라", "portrait.png");
  const start = pos(current());
  ui.press("+").press("+");
  const next = pos(current());
  assert.equal(next[0][0], start[0][0]);
  assert.equal(next[1][0] - start[1][0], 2);
  assert.equal(next[2][0] - start[2][0], 5);
  ui.press("닫기").press("닫기");
  assert.deepStrictEqual(pos(current()), start);
  assert.deepStrictEqual(calls, []);
};

tests["색 표시가 끼어 있으면 이미 그린 본문만 다시 칠하고 강조색·좌표를 지켜요"] = () => {
  const { ui, current, calls } = liveTalk(null, "가<나>다");
  const start = pos(current());
  ui.press("연민트");
  assert.deepStrictEqual(pos(current()), start);
  assert.deepStrictEqual(current().map(rgb), [[206, 246, 226], [255, 0, 0], [206, 246, 226]]);
  ui.press("연분홍").press("적용");
  assert.deepStrictEqual(pos(current()), start);
  assert.deepStrictEqual(current().map(rgb), [[255, 214, 226], [255, 0, 0], [255, 214, 226]]);
  assert.deepStrictEqual(calls, []);
};

tests["이미 나온 글과 새로 읽은 변수가 달라져도 직전 미리보기 색이 저장되지 않아요"] = () => {
  const { ctx, ui, cm, current, calls } = liveTalk(null, "가나 다라");
  ui.press("연민트");
  cm._touqiTalkText = "바뀐 글";
  ui.press("연분홍").press("+").press("적용");
  assert.equal(current().map(g => g.text).join(""), "가나다라");
  assert.ok(current().every(g => g.color.g === 214));
  assert.equal(ctx.__TOUQI_MODS__.getCfg().textColor, "pink");
  assert.deepStrictEqual(calls, []);
};

tests["숨어 있는 동안 저장한 뒤 새 미리보기를 취소하면 마지막 저장값을 보여요"] = () => {
  for (const viewOnly of [false, true]) {
    const { cm, ctx, current, ui, calls } = liveTalk();
    cm.view.setVisible(false);
    ui.press("연민트").press("적용");
    assert.equal(ctx.__TOUQI_MODS__.getCfg().textColor, "mint");
    ui.press("연분홍");
    cm.view.setVisible(true);
    if (!viewOnly) cm.setFontVisible(true);
    assert.deepStrictEqual(rgb(current()[0]), [255, 214, 226]);
    ui.press("게임 보기").press("변경 취소");
    assert.deepStrictEqual(rgb(current()[0]), [206, 246, 226]);
    assert.ok(!cm._touqiOriginalLetters);
    assert.deepStrictEqual(calls, []);
  }
};

tests["변수가 짧아진 뒤 자간을 벌릴 때도 화면에 남은 긴 줄이 창 안에 들어와요"] = () => {
  for (const face of [undefined, "portrait.png"]) {
    const { cm, ui, current, calls } = liveTalk(null, "가".repeat(24), face);
    const before = pos(current());
    cm._touqiTalkText = "다른 값";
    for (let i = 0; i < 10; i++) ui.press("+");
    const last = current().at(-1);
    assert.equal(current().length, 24);
    assert.ok(last.x + (last.sx || 1) * 26 <= 806);
    assert.ok(last.x > before.at(-1)[0]);
    ui.press("닫기").press("닫기");
    assert.deepStrictEqual(pos(current()), before);
    assert.deepStrictEqual(calls, []);
  }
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
