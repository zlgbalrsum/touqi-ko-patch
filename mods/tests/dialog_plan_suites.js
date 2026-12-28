"use strict";
// 원작 엔진이나 대사를 읽지 않고 글자 자리 계산만 확인해요.
const assert = require("node:assert/strict");
const { buildHarness } = require("./engine_harness.js");
const ctx = buildHarness({}, []);
ctx.utils = { TextAnalysis: (s) => s.replace(/\n/g, String.fromCharCode(200)) };
const { planDialog, glyphAdvance } = ctx.__TOUQI_MODS__;
const face = { adv: { "가": 52, "나": 50, " ": 14, ".": 13 } };
const box = { x0: 195, y0: 395, x: 276, y: 424, back: 211, step: 36, right: 812,
  top: 424, bottom: 520, limit: 952, reflow: false, boxed: true };
let tests = 0;
function check(text, font, spacing = 0, extra = {}) {
  const o = { ...box, look: { face: font, spacing, size: font ? 24 : 26 }, ...extra };
  const p = planDialog(text, o);
  assert.equal(p.chars.join(""), text.replace(/\n/g, ""));
  assert.ok(p.step >= p.look.size && p.look.size >= 20);
  for (const [i, [x, y]] of p.at.entries()) {
    assert.ok(x >= o.back && y >= o.top && y + p.look.size <= 540, JSON.stringify([x, y, p.look.size]));
    if (p.chars[i] !== " ") {
      assert.ok(x + glyphAdvance(p.chars[i], { ...p.look, spacing: 0 }) <= o.right + 0.5);
    }
  }
  tests++;
  return p;
}

for (const font of [face, null]) {
  const four = Array(4).fill("가가 나나").join("\n");
  assert.equal(check(four, font).at[0][0], box.x, "나아지지 않으면 들여쓰기를 유지해요");
  for (const spacing of [-2, 0, 10]) {
    const five = check(four + "\n가가 나나", font, spacing);
    assert.equal(five.lines, 5);
    assert.ok(five.at.at(-1)[1] + five.look.size <= (font ? 540 : 530));
  }
}
const lines = Array(4).fill("가나. ").join("\n");
assert.equal(check(lines, null, 0, { top: 410, y: 410, bottom: 524 }).lines, 4);
const narrow = check("가a", null, 10, { x: 276, back: 276, right: 321 });
assert.equal(narrow.lines, 2, "폭이 좁은 끝 글자 뒤의 자간을 더 빼지 않아요");
assert.equal(check("가가가", face, 0, { right: 350 }).at[0][0], 276);
assert.equal(check("가가가 가가가 가가가 가가가", face, 0, { right: 380 }).at[0][0], 211);

// 원작 창의 첫 글자가 소매와 실제로 닿았던 자리예요. 도트와 별도 해설의 자리는 그대로예요.
const original = { x0: 342, y0: 423, x: 342, y: 423, back: 342, step: 39, top: 405, bottom: 534, right: 806, limit: 700, left: 350, boxed: false };
const fileFace = { ...face, engine: true };
{
  const p = check("가가가가가가가가", null, 0, { ...original, limit: 462, align: "center", originalSize: 26 });
  assert.equal(p.lines, 1, "오른쪽 인물이 가까워도 원래 들어갔던 폭은 유지해요");
  assert.equal(p.at[0][0], 342);
}
// 자동 접힘과 강제 개행은 간격이 달라요. 마지막 글자는 공백만큼 쓸데없이 밀리지 않아요.
{
  const o = { x0: 120, y0: 410, x: 120, y: 410, step: 35, right: 180, limit: 180,
    top: 405, bottom: 534, boxed: false, originalSize: 26, paragraphGap: 12, align: "center" };
  const p = planDialog("가나다라\n마바", { ...o, look: { face: null, size: 26, spacing: 0 } });
  assert.deepStrictEqual(Array.from(p.at, e => e[1]), [410, 410, 445, 445, 492, 492]);
  tests++;
}
for (const f of [face, null]) for (const align of ["left", "center", "right"]) {
  for (const size of [22, 26, 31]) for (const inset of [0, 8, 40]) for (const wordGap of [-3, 0, 12]) {
    const p = check("가가 나나\n가나.\n가나", f, 0, {
      originalSize: 26, paragraphGap: 18, align, inset, look: { face: f, size, spacing: 0, wordGap }
    });
    for (const [i, pt] of p.at.entries()) {
      assert.ok(Number.isFinite(pt[0]) && Number.isFinite(pt[1]));
      if (p.chars[i] === " ") continue;
      assert.ok(pt[1] + p.look.size <= 540);
    }
  }
}
// 문단 간격만 넣으면 남는 높이 안에서만 넓히고 85%~120% 글자 크기는 유지해요.
for (const scale of [85, 99, 100, 101, 112, 120]) {
  const size = 26 * scale / 100;
  const p = check("가\n나\n가", null, 0, {
    y: 415, top: 415, bottom: 525, step: 38, originalSize: 26,
    look: { face: null, size, spacing: 0 }, paragraphGap: 18
  });
  assert.equal(p.look.size, size);
  assert.ok(p.at[2][1] + size <= 525);
  assert.ok(p.at[1][1] - p.at[0][1] < 56);
}
assert.ok(check("가가 나나", fileFace, 0, original).at[0][0] > original.left);
assert.equal(check("가가 나나", null, 0, original).at[0][0], original.x0);
assert.equal(check("가가 나나", fileFace, 0, { ...original, left: 400 }).at[0][0], original.x0);

// 가짜 선택지와 기록 창에서 설정을 바꿔요. 화면 표시와 남은 시간은 따로 확인해요.
const bars = [];
const scene = buildHarness({}, [], null, { before(c) {
  c.CTextChoice = function () {
    this.usedList = [];
    this.waiting = true;
    this.initChoice = () => { this.count = (this.count || 0) + 1; };
    this.setupTimeBar = (a, b, max, left) => bars.push([max, left]);
    this.updateTimeBar = () => {};
    this.closeTimeBar = () => {};
  };
  c.SReplay = function (text) {
    this.data = { viewport: { width: 60 } };
    this.str = [text];
    this.makeText = () => [text];
    this.addText = () => {};
    this.opView = { height: 60, currentHeight: 26, childList: [],
      touchScrollBar(x, y) { this.scroll = y; } };
  };
} });
const mod = scene.__TOUQI_MODS__;
const apply = (change) => mod.applyCfg({ ...mod.getCfg(), ...change });
apply({ letterSpacing: 4 });
const choice = scene.tv.canvas.TextChoice = new scene.CTextChoice();
choice.initChoice();
choice.setupTimeBar("처음", "끝", 100, 100, 10, 20);
choice.updateTimeBar(100, 38);
apply({ lineHeight: 42 });
assert.equal(choice.count, 1, "줄 간격만 바꾸면 선택지를 다시 열지 않아요");
assert.deepEqual(bars, [[100, 100]]);
apply({ letterSpacing: 3 });
assert.deepEqual(bars.at(-1), [100, 38], "선택지를 다시 그려도 시간이 되감기지 않아요");
choice.initChoice();
apply({ letterSpacing: 4, lineHeight: 39 });
assert.equal(bars.length, 2, "다음 일반 선택지에 이전 시간 막대가 나타나지 않아요");
const log = new scene.SReplay("가나다라마바사아자차");
assert.equal(log.str.length, 5);
assert.equal(log.opView.currentHeight, 130);
assert.equal(log.opView.scroll, -130);
assert.equal(new scene.SReplay("가나").opView.scroll, 0);
assert.equal(mod.getStatus().errors.length, 0);
tests += 5;

// 52칸짜리 가짜 한 글자만 읽혀요. 늦게 온 글꼴이 다른 꼴의 대사를 다시 만들면 안 돼요.
function delayedFace(columns, switchAway = false) {
  let complete;
  const fontRoot = "Asset/mod/fonts/notoserifhd/52";
  const pending = buildHarness({}, [fontRoot + ".xfi", fontRoot + "-1.png"], null, { before(c) {
    c.g = {};
    c.SAL_request = (url, method, type, callback) => { complete = callback; };
    c.SAL_setBitmapFont = () => ({});
    c.CTextChoice = function () {
      this.usedList = [];
      this.waiting = true;
      this.initChoice = () => { this.count = (this.count || 0) + 1; };
    };
  } });
  const api = pending.__TOUQI_MODS__;
  api.applyCfg({ shape: "maedan", font: "auto" });
  const live = pending.tv.canvas.TextChoice = new pending.CTextChoice();
  live.initChoice();
  pending.oaudio.update();
  assert.equal(typeof complete, "function");
  if (switchAway) api.applyCfg({ shape: "original" });
  const count = live.count;
  let disposed = 0;
  pending.tv.canvas.message = [{ view: { visible: false }, setLevel() {}, dispose() { disposed++; } }];
  pending.CMessage = function () { this.setLevel = this.msgBoxFadeOut = () => {}; };
  const buf = new ArrayBuffer(34);
  const v = new DataView(buf);
  [columns, 1, 52, 52, 1, 0, 42].forEach((n, i) => v.setInt32(i * 4, n, true));
  v.setUint16(32, "가".charCodeAt(0), true);
  complete(200, buf);
  return { changed: live.count - count, disposed, ready: Boolean(api.readyFace()) };
}
assert.deepEqual(delayedFace(1), { changed: 1, disposed: 1, ready: true });
assert.deepEqual(delayedFace(1, true), { changed: 0, disposed: 0, ready: false });
assert.deepEqual(delayedFace(0), { changed: 0, disposed: 0, ready: false });
assert.deepEqual(delayedFace(-1), { changed: 0, disposed: 0, ready: false });
tests += 4;
const five = ["가가가가가가", "가가", "가가", "가가", "가가"].join("\n");
assert.equal(check(five, face, 0, { right: 380 }).at[0][0], box.back);
console.log(JSON.stringify({ ok: true, tests }));
