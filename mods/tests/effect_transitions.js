"use strict";
// 효과를 바꿀 때 새 그림과 늦은 응답, 이미 사라진 조각을 함께 시험해요.
const assert = require("node:assert/strict");
const { buildHarness, plain } = require("./engine_harness.js");
const results = { tests: 0, passed: 0, errors: [] };
function check(name, run) {
  results.tests++;
  try { run(); results.passed++; }
  catch (e) { results.errors.push([name, e.message, e.stack.split("\n").find((s) => s.includes("effect_transitions.js:"))?.trim().match(/:(\d+):\d+\)?$/)?.[1]]); }
}
function stage(cfg = {}, before = () => {}) {
  const c = buildHarness({ touqi_mod_cfg: JSON.stringify(cfg) }, [], null, { before });
  const tick = () => c.oaudio.update();
  const apply = (next) => { c.__TOUQI_MODS__.applyCfg(next); tick(); };
  const noErrors = () => assert.deepEqual(plain(c.__TOUQI_MODS__.getStatus().errors), []);
  return { c, tick, apply, noErrors, canvas: c.tv.canvas };
}
const boxUrl = "Graphics/UI/对话框.png";
function colors(cfg) {
  const masks = [];
  const h = stage(cfg, (c) => {
    c.Date = { now: () => 1000 };
    c.SAL_setMask = (element, _, mat) => {
      if (element.broken) throw new Error("없어진 그림");
      masks.push(mat);
    };
  });
  const box = new h.c.OBitmap("");
  const fades = [];
  box.fadeTo = function (a, ms, done) { this.alpha = a; fades.push({ a, ms, done }); return "예약"; };
  box.setUrl(boxUrl);
  h.canvas.GamePictrue.push(box);
  return { ...h, box, masks, fades };
}
check("배경 이동·반전·배율·정지", () => {
  const { box, masks, tick } = colors({ desat: 30 });
  box.setUrl("Graphics/Background/3/길.jpg");
  tick();
  box.setPosition(44, -20); box.setScale(2, 0); box.mirror = 1;
  tick(); tick();
  const m = masks.at(-1);
  assert.deepEqual([masks.length, m.offsetX, m.offsetY, m.zoomX, m.zoomY, m.mirror], [2, 44, -20, 2, 0, 1]);
});
check("대화창·이름표의 즉시 진하기 복구", () => {
  const { c, tick, apply, noErrors } = stage();
  const cm = new c.CMessage();
  const tag = new c.OBitmap("Graphics/UI/姓名框.png");
  cm.view.addChild(tag);
  tick(); apply({ dialogOpacity: 60 });
  assert.deepEqual([cm.bg.element.alpha, tag.element.alpha, tag.alpha], [0.6, 0.6, 1]);
  apply({ paused: true, dialogOpacity: 60 });
  assert.deepEqual([cm.bg.element.alpha, tag.element.alpha], [1, 1]);
  noErrors();
});
check("없어진 조각이 있어도 다른 조각은 계속 바뀌어요", () => {
  const { c, box, canvas, tick, masks, noErrors } = colors({ redCalm: 40 });
  const bad = new c.OBitmap(boxUrl);
  bad.element.broken = true;
  canvas.GamePictrue.unshift(bad);
  for (let i = 0; i < 5; i++) { box.setPosition(i, 0); tick(); }
  assert.equal(masks.length, 5); noErrors();
});
check("서서히 나타날 때 진하기와 색이 미리 튀지 않아요", () => {
  const { box, masks, tick, fades, apply } = colors({ dialogOpacity: 60, redCalm: 40 });
  box.setAlpha(0); tick();
  const called = [];
  assert.equal(box.fadeTo(1, 500, function (value) { called.push([this === box, value, this.alpha]); }), "예약");
  tick();
  assert.deepEqual([masks.length, fades[0].a, box.alpha], [0, 0.6, 1]);
  apply({ dialogOpacity: 80, redCalm: 40 });
  assert.deepEqual([masks.length, box.element.alpha], [0, 0]);
  fades[0].done.call(box, "끝"); tick();
  assert.deepEqual(called, [[true, "끝", 1]]);
  assert.deepEqual([masks.at(-1).alpha, box.element.alpha, box.alpha], [0.8, 0.8, 1]);
});
check("서서히 사라질 때 색을 먼저 벗기지 않아요", () => {
  const { box, masks, tick, fades } = colors({ redCalm: 40 });
  tick(); box.fadeTo(0, 450); tick();
  assert.equal(masks.at(-1).type, 19);
  if (fades[0].done) fades[0].done(); tick();
  assert.equal(masks.at(-1), null);
});
check("뒤늦게 끝난 움직임이 새 움직임을 건드리지 않아요", () => {
  const { box, masks, tick, fades } = colors({ dialogOpacity: 70, redCalm: 40 });
  box.setAlpha(0); box.fadeTo(0, 450); box.fadeTo(1, 450);
  if (fades[0].done) fades[0].done(); tick();
  assert.deepEqual([box.alpha, masks.length], [1, 0]);
  if (fades[1].done) fades[1].done(); tick(); assert.equal(masks.at(-1).alpha, 0.7);
});
check("번쩍임 그림을 처음 만드는 순간도 옅게 해요", () => {
  const { c, canvas, tick } = stage({ flashLimit: 60 }, (c) => {
    c.tv.canvas.startFlash = function () {
      this.other = {}; this.flashSprite = {};
      c.SAL_setElementOpacity(this.flashSprite, 1);
      c.SAL_setElementOpacity(this.other, 0.8);
      throw new Error("끝");
    };
  });
  const original = c.SAL_setElementOpacity;
  tick(); assert.throws(() => canvas.startFlash(), /끝/);
  assert.deepEqual([canvas.flashSprite.alpha, canvas.other.alpha, c.SAL_setElementOpacity], [0.4, 0.8, original]);
});
function menu(make) {
  const { c } = stage({ menuMotion: "soft" }, (c) => { c.SMenu = function () { make(this); }; });
  return new c.SMenu();
}
check("메뉴 한 곳은 한 번만 서서히 띄우고 원래 진하기를 지켜요", () => {
  const fades = [];
  const s = menu((s) => {
    s.mask = { element: {}, alpha: 0.7, setAlpha(a) { this.alpha = a; }, fadeTo(a, ms) { fades.push([a, ms]); } };
    s.init = () => 17;
  });
  assert.equal(s.init(), 17); s.init();
  assert.deepEqual(fades, [[0.7, 200]]);
});
check("메뉴의 늦은 생성·진하기 함수 빠짐", () => {
  const s = menu((s) => { s.init = () => { s.container = { element: {}, fadeTo() {} }; return 8; }; });
  assert.equal(s.init(), 8);
});
check("메뉴 효과가 실패해도 화면이 사라지지 않아요", () => {
  const s = menu((s) => {
    s.container = { element: {}, alpha: 0.6, setAlpha(a) { this.alpha = a; }, fadeTo() { throw new Error("중단"); } };
  });
  assert.equal(s.container.alpha, 0.6);
});
check("대화·메뉴·고정 항목 속 반복 그림을 한 번씩 멈추고 되살려요", () => {
  const runs = [];
  const { c, canvas, apply, noErrors } = stage({}, (c) => {
    c.SAL_setAnimationPlay = (v, on) => runs.push([v, on]);
    c.CAnimation = function () {};
  });
  const anim = (n) => ({ typeList: [0, 1, 2], animationList: [null, { animation: n }, null] });
  const cm = new c.CMessage();
  const a = anim("대화");
  cm.view.addChild(a);
  canvas.GamePictrue.tag = anim("배경");
  canvas.GamePictrue.push(a);
  c.tv.scene = { container: { childList: [anim("메뉴")] } };
  canvas.sFloatButton = { _touqiItems: () => [anim("쪽지")] };
  for (const on of [true, false]) {
    runs.length = 0; apply({ reduceMotion: on });
    assert.deepEqual(runs.sort(), ["대화", "메뉴", "배경", "쪽지"].map((v) => [v, !on]).sort());
  }
  noErrors();
});
check("이미 사라진 반복 그림은 건너뛰어요", () => {
  const runs = [];
  const { canvas, apply, noErrors } = stage({}, (c) => {
    c.SAL_setAnimationPlay = (v, on) => runs.push([v, on]);
    c.CAnimation = function () {};
  });
  canvas.GamePictrue.push({ typeList: [1, 1, 1], animationList: [null, { animation: { disposed: true } }, { animation: "다음" }] });
  apply({ reduceMotion: true }); assert.deepEqual(runs, [["다음", false]]); noErrors();
});
check("바로 만든 그림 이동의 짧은 동작만 줄여요", () => {
  const log = [];
  const { c } = stage({ reduceMotion: true }, (c) => {
    c.IMovePic = function () { this.moveLayer = (pic, to) => { log.push(["원작", to.frames]); }; };
  });
  const p = Object.fromEntries(["setPosition", "setScale", "setMirror", "fadeTo"].map((k) => [k, (...args) => log.push([k, ...args])]));
  const inst = new c.IMovePic({}, {});
  for (const frames of [300, 1600]) inst.moveLayer(p, { x: 2, y: 5, zoom_x: 2, zoom_y: 3, alpha: 0.8, mirror: 1, frames });
  assert.deepEqual(log, [["setPosition", 2, 5], ["setScale", 2, 3], ["setMirror", 1], ["fadeTo", 0.8, 300], ["원작", 1600]]);
});
check("이미 흔들릴 때 없음으로 바꾸면 그 자리에서 멈춰요", () => {
  const { canvas, apply } = stage();
  apply({ shakeCalm: "zero" }); apply({ shakeCalm: "zero" });
  assert.equal(canvas.stopShackCalls, 1);
});
check("퍼즐 도중 설정은 다음 퍼즐부터 바꿔요", () => {
  const { c, apply } = stage();
  const im = new c.IEventMaker();
  const start = () => new im.IVar({ Code: 207, Argv: ["812", "0", "0", "5"] }).init();
  const target = () => { new im.IIF({ Code: 200, Argv: ["812", "0", "0", "5"] }).init(); return c.__logs.iifResults.at(-1).target; };
  start(); apply({ puzzleMoves: true }); assert.equal(target(), 5);
  start(); c.__logs.vars[812] = 5;
  apply({ puzzleMoves: true, paused: true }); assert.equal(target(), 9);
  assert.equal(c.__logs.vars[812], 5);
  start(); assert.equal(target(), 5);
});
check("대사 도중 속도를 바꾸고 원래 간격을 복구해요", () => {
  const speed = { talkSpeedType: 0 };
  const { c, apply } = stage({}, (c) => {
    c.GloableData = { getInstance: () => speed };
    c.CMessage = function () {
      this.Talk = function () { this.drawSpeed = 3; };
      this.update = function () { return [speed.talkSpeedType, this.drawSpeed]; };
      this.isTalking = () => false;
    };
  });
  const m = new c.CMessage();
  m.Talk([]); apply({ textSpeed: "slow" }); assert.deepEqual(m.update(), [-1, 2]);
  apply({ textSpeed: "fast" }); assert.deepEqual(m.update(), [0, 0]);
  apply({}); assert.deepEqual(m.update(), [0, 3]);
  m.Talk(Object.assign([], { 17: "1" })); apply({ textSpeed: "slow" });
  assert.deepEqual(m.update(), [0, 3]); assert.equal(speed.talkSpeedType, 0);
});
function dense(before = () => {}) {
  const { c } = stage({}, (c) => {
    c.SAL_setElementSize = (el, w, h) => { el.w = w; el.h = h; };
    c.SAL_setElementScale = (el, sx, sy) => { el.sx = sx; el.sy = sy; };
    c.SAL_getElementWidth = (el) => el.w;
    c.SAL_getElementHeight = (el) => el.h;
    c.SAL_ninePartDivide = (el, parts, w, h) => { el.w = w; el.h = h; };
    const made = c.__made = []; // 실제 엔진처럼 움직임을 번호로 줘요
    c.SALAction = (spec) => made.push({ spec });
    c.SAL_runAction = (el, act, done) => { el.last = made[act - 1].spec; el.done = done; return 88; };
    before(c);
  });
  const url = "Asset/mod/shape_maedan/meok/pick-1.png";
  const el = c.SALSprite(url);
  const w = c.SAL_getElementWidth(el), h = c.SAL_getElementHeight(el), d = 1 / el.sx;
  assert.ok(w && h && d > 1);
  return { c, el, url, w, h, d };
}
check("아홉 조각 뒤에는 그림의 원 크기로 돌아가요", () => {
  const { c, el, w, h, d } = dense();
  c.SAL_ninePartDivide(el, [1, 1, 1, 1], w + 60, h + 30);
  c.SAL_setElementSize(el, w * 2, h * 3);
  assert.deepEqual([el.w, el.h, el.sx, el.sy], [w * d, h * d, 2 / d, 3 / d]);
});
check("이동·확대 한 축이 비어도 다음 화면 크기와 자리는 정상이에요", () => {
  const { c, el } = dense();
  c.SAL_setPosition(el, 7, 18); c.SAL_setElementScale(el, 3, 4);
  const act = (spec) => c.SALAction(spec);
  c.SAL_runAction(el, act({ type: "sequence", actions: [act({ type: "moveTo", targetY: 13 }), act({ type: "zoomTo", targetX: Infinity, targetY: 2 })] }));
  for (const step of el.last.actions.map((id) => c.__made[id - 1])) assert.ok(Number.isFinite(step.spec.targetX) && Number.isFinite(step.spec.targetY));
  if (el.done) el.done(); c.SAL_resetElement(el, "other.png");
  assert.deepEqual([el.x, el.y, el.sx, el.sy], [7, 13, 3, 2]);
});
check("움직임이 끝나기 전에 그림을 바꾸면 도착점으로 튀지 않아요", () => {
  const { c, el } = dense();
  c.SAL_setPosition(el, 3, 5);
  const calls = [];
  assert.equal(c.SAL_runAction(el, c.SALAction({ type: "moveTo", targetX: 50, targetY: 75 }), (v) => calls.push(v)), 88);
  c.SAL_resetElement(el, "other.png"); assert.deepEqual([el.x, el.y], [3, 5]);
  el.done("마침"); assert.deepEqual([el.x, el.y, ...calls], [50, 75, "마침"]);
});
check("새 위치를 잡은 뒤 이전 움직임이 늦게 끝나도 덮지 않아요", () => {
  const { c, el } = dense();
  c.SAL_runAction(el, c.SALAction({ type: "moveTo", targetX: 50, targetY: 75 }));
  c.SAL_setPosition(el, 25, 10); if (el.done) el.done(); c.SAL_resetElement(el, "other.png");
  assert.deepEqual([el.x, el.y], [25, 10]);
});
check("원작 진하기로 움직이기 시작한 뒤 바꿔도 끝날 때까지 기다려요", () => {
  const { box, masks, tick, fades, apply } = colors({});
  box.setAlpha(0); box.fadeTo(1, 500); apply({ redCalm: 40, dialogOpacity: 60 });
  assert.deepEqual([box.element.alpha, masks.length], [0, 0]);
  if (fades[0].done) fades[0].done();
  tick(); assert.deepEqual([box.element.alpha, masks.at(-1).alpha], [0.6, 0.6]);
});
check("완료 신호가 오지 않아도 다음 장면은 계속 바뀌어요", () => {
  const { c, box, masks, tick, apply } = colors({ redCalm: 40, dialogOpacity: 80 });
  let now = 1111;
  c.Date = { now: () => now };
  box.setAlpha(0); box.fadeTo(1, 500);
  now += 400; apply({ redCalm: 40, dialogOpacity: 65 }); assert.equal(masks.length, 0);
  now += 101; tick(); assert.deepEqual([box.element.alpha, masks.at(-1).alpha], [0.65, 0.65]);
});
check("도중에 그림을 교체하면 예전 완료 신호가 진하기를 덮지 않아요", () => {
  const { box, fades, tick } = colors({ dialogOpacity: 60 });
  box.fadeTo(0.4, 250); box.setUrl("Graphics/UI/얼굴.png"); box.setAlpha(0.3);
  if (fades[0].done) fades[0].done();
  tick(); assert.deepEqual([box.alpha, box.element.alpha], [0.3, 0.3]);
});
check("한 번에 끝나는 원작 움직임과 반환값을 지켜요", () => {
  const { box, fades, masks, tick } = colors({});
  assert.equal(box.fadeTo(1, 0), "예약"); tick();
  assert.deepEqual([fades[0].a, fades[0].ms, masks.length], [1, 0, 0]);
});
check("순환한 자식 목록·폐기한 형제 너머의 이름표도 바뀌어요", () => {
  const { c, tick, apply, noErrors } = stage({}, (c) => { c.WeakSet = undefined; });
  const cm = new c.CMessage();
  let top = cm.view;
  for (let n = 0; n < 10; n++) {
    const layer = new c.OContainer(100, 50);
    top.addChild(layer); top = layer;
  }
  const tag = new c.OBitmap("Graphics/UI/姓名框.png");
  top.childList.push(cm.view, { get element() { throw new Error("폐기"); } }, tag);
  tick(); apply({ dialogOpacity: 70 }); assert.equal(tag.element.alpha, 0.7); noErrors();
});
check("엔진의 별도 색이 먼저 오면 바뀐 창을 덮지 않아요", () => {
  const { box, masks, tick, fades } = colors({ redCalm: 40 });
  box.setAlpha(0); box.fadeTo(1, 100);
  box.materialData = { type: 4 };
  if (fades[0].done) fades[0].done();
  tick(); assert.equal(masks.length, 0);
});
check("투명하게 이미 숨긴 메뉴는 억지로 보이지 않아요", () => {
  const log = [];
  menu((s) => { s.mask = { element: { alpha: 0 }, setAlpha(a) { log.push(a); }, fadeTo(a) { log.push(a); } }; });
  assert.deepEqual(log, []);
});
check("메뉴가 늦게 생겨도 준비된 순간 한 번만 나타나요", () => {
  const log = [];
  const s = menu((s) => { s.init = () => {
    s.container = { element: {}, setAlpha(a) { log.push(a); }, fadeTo(a, ms) { log.push([a, ms]); } };
    return 7;
  }; });
  assert.equal(s.init(), 7); assert.equal(s.init(), 7);
  assert.deepEqual(log, [0, [1, 200]]);
});
check("퍼즐을 준비만 하거나 새 게임으로 바꾸면 진행 중 한도를 이어받지 않아요", () => {
  const { c, apply } = stage();
  c.tv.system = { vars: {} };
  const im = new c.IEventMaker();
  const event = { Code: 207, Argv: ["812", "0", "0", "5"] };
  const target = () => { new im.IIF({ ...event, Code: 200 }).init(); return c.__logs.iifResults.at(-1).target; };
  new im.IVar(event); apply({ puzzleMoves: true }); assert.equal(target(), 9);
  new im.IVar(event).init(); apply({}); c.tv.system.vars = {};
  assert.equal(target(), 5); assert.deepEqual(event.Argv, ["812", "0", "0", "5"]);
});
check("대사 갱신 도중 오류가 나도 엔진의 속도는 돌아와요", () => {
  const speed = { talkSpeedType: 17 };
  const { c } = stage({ textSpeed: "slow" }, (c) => {
    c.GloableData = { getInstance: () => speed };
    c.CMessage = function () {
      this.Talk = function () { this.drawSpeed = 2; };
      this.update = () => { throw new Error("중단"); };
    };
  });
  const m = new c.CMessage();
  m.Talk([]); assert.throws(() => m.update(), /중단/); assert.equal(speed.talkSpeedType, 17);
});
check("동일한 축을 직접 다시 지정할 때 빈 값은 마지막 정상 값으로 남아요", () => {
  const { c, el, d } = dense();
  c.SAL_setPosition(el, 2, 3); c.SAL_setElementScale(el, 4, 5);
  c.SAL_setPosition(el, Infinity, 7); c.SAL_setElementScale(el, undefined, 6);
  assert.deepEqual([el.x, el.y, el.sx, el.sy], [2, 7, 4 / d, 6 / d]);
});
check("확대와 이동 완료 순서가 뒤집혀도 같은 축의 마지막 값이 남아요", () => {
  const { c, el } = dense();
  const action = (type, targetX, targetY) => c.SALAction({ type, targetX, targetY });
  c.SAL_runAction(el, action("moveTo", 17, 19)); const old = el.done;
  c.SAL_runAction(el, action("zoomTo", 3, 4)); const zoom = el.done;
  c.SAL_runAction(el, action("moveTo", 5, 12)); const move = el.done;
  if (move) move(); if (old) old(); if (zoom) zoom();
  c.SAL_resetElement(el, "origin.png"); assert.deepEqual([el.x, el.y, el.sx, el.sy], [5, 12, 3, 4]);
});
check("그림이 폐기돼도 엔진의 완료 함수와 반환값은 지켜요", () => {
  const { c, el } = dense();
  c.SAL_runAction(el, c.SALAction({ type: "moveTo", targetX: 4, targetY: 8 }), function (v) { return [this === el, v]; });
  c.SAL_destroyElement(el);
  assert.deepEqual(el.done("끝"), [true, "끝"]);
});
check("배치가 바뀌고 조각이 사라져도 완료 함수를 놓치지 않아요", () => {
  let fail = false;
  const { c, el } = dense((c) => {
    const set = c.SAL_setPosition;
    c.SAL_setPosition = (...args) => {
      if (fail) throw new Error("지워진 자리");
      return set(...args);
    };
  });
  c.SAL_runAction(el, c.SALAction({ type: "moveTo", targetX: 4, targetY: 8 }), () => 82);
  c.SAL_resetElement(el, "original.png"); fail = true;
  assert.equal(el.done(), 82);
});
check("말을 더 찍을 수 없는 엔진은 원래 갱신만 해요", () => {
  const { c } = stage({ textSpeed: "fast" }, (c) => {
    c.CMessage = function () { this.Talk = () => {}; this.update = () => 8; };
  });
  const m = new c.CMessage(); m.Talk([]); assert.equal(m.update(), 8);
});
check("일반 그림에서 시작해도 완료된 위치는 꼴을 바꾼 뒤에 따라가요", () => {
  const { c, url } = dense();
  const el = c.SALSprite("another.png");
  c.SAL_runAction(el, c.SALAction({ type: "moveTo", targetX: 5, targetY: -3 }));
  if (el.done) el.done();
  c.SAL_resetElement(el, url); assert.deepEqual([el.x, el.y], [5, -3]);
});
console.log(JSON.stringify(results));
