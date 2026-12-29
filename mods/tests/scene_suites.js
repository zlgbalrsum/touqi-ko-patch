"use strict";
// 모의 엔진에 장면을 바꾸며 끊어진 참조와 일시 오류를 섞어요. 실제 저장과 출력을 쓰지 않아요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK } = require("./engine_harness.js");
const cfg = { theme: "meok" };
const expected = "Asset/mod/skin_meok/skin_setting.png";
const panel = "Graphics/UI/设置.png";
const make = (before, late = false) => buildHarness(
  late ? { touqi_mod_cfg: JSON.stringify(cfg) } : {}, FULL_DISK, null, { before, asyncStorage: late }
);
const fail = () => { throw new Error("이미 닫힌 항목이에요."); };
const tests = {};

function counter() {
  return { count: 0, _touqiReload() { this.count++; } };
}

function scene(ctx, ...nodes) {
  const entry = counter();
  ctx.tv.scene = {
    _touqiIsSSystem: true, container: { childList: nodes },
    _touqiRefreshModBtn: () => entry._touqiReload(),
  };
  return entry;
}

tests["이전 대화창에서 예외가 나도 다음 대화창과 설정 단추까지 갱신해요"] = () => {
  const ctx = make();
  const old = new ctx.CMessage();
  Object.defineProperty(old, "view", { get: fail });
  const fresh = new ctx.CMessage();
  const next = counter(), last = counter();
  fresh.view.childList.push(next);
  const entry = scene(ctx, last);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([next.count, last.count, entry.count], [1, 1, 1]);
};

tests["이미 버린 메시지는 목록에서 빼고 캔버스에 남은 참조도 무시해요"] = () => {
  const ctx = make();
  const a = new ctx.CMessage(), b = new ctx.CMessage(), c = new ctx.CMessage();
  const old = counter(), fresh = counter();
  a.view.childList.push(old);
  b.view.childList.push(old);
  c.view.childList.push(fresh);
  a.disposed = true;
  b.view.element.disposed = true;
  ctx.tv.canvas.message = [a, b, c];
  ctx.__TOUQI_MODS__.refreshLiveScene();
  ctx.tv.canvas.message = [c];
  a.disposed = false;
  b.view.element.disposed = false;
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([old.count, fresh.count], [0, 2]);
};

tests["사라진 그림과 단추가 뒤 항목의 갱신을 막지 않아요"] = () => {
  const ctx = make(), pic = counter(), btn = counter();
  ctx.tv.canvas.GamePictrue = [{ _touqiReload: fail }, pic];
  ctx.tv.canvas.TextChoice = { usedList: [{ btn: { _touqiReload: fail } }, { btn }] };
  const entry = scene(ctx);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([pic.count, btn.count, entry.count], [1, 1, 1]);
};

tests["떠 있는 목록을 읽을 수 없어도 메뉴를 갱신해요"] = () => {
  const ctx = make(), next = counter();
  ctx.tv.canvas.sFloatButton = { _touqiItems: fail };
  const entry = scene(ctx, next);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([next.count, entry.count], [1, 1]);
};

tests["이름 칠하기와 첫 글자가 실패해도 다음 글자를 칠해요"] = () => {
  const ctx = make(), msg = new ctx.CMessage();
  msg.nameText = { _touqiRawColor: {}, setColor: fail };
  const broken = {}, good = {};
  msg.bitMapFontArr = [broken, good];
  const draw = ctx.SAL_setTextColor;
  ctx.SAL_setTextColor = (el, ink) => el === broken ? fail() : draw(el, ink);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.ok(good.color);
};

tests["갱신에 실패한 항목의 자식과 바로 뒤 형제도 확인해요"] = () => {
  const ctx = make(), nested = counter(), next = counter();
  const entry = scene(ctx, { _touqiReload: fail, childList: [nested] }, next);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([nested.count, next.count, entry.count], [1, 1, 1]);
};

tests["이미 버린 컨테이너의 자식과 버린 요소를 다시 그리지 않아요"] = () => {
  const ctx = make(), gone = counter(), good = counter();
  const child = { ...counter(), element: { disposed: true } };
  scene(ctx, { disposed: true, childList: [gone] }, child, good);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([child.count, gone.count, good.count], [0, 0, 1]);
};

tests["일반 메뉴에서도 적용과 늦은 설정 응답 모두 스킨을 바꿔요"] = () => {
  for (const [late, firstFrame] of [[false, false], [true, false], [true, true]]) {
    const ctx = make(null, late), bg = new ctx.OBitmap(panel);
    let entry = 0;
    ctx.tv.scene = { container: { childList: [bg] }, _touqiRefreshModBtn: () => ++entry };
    assert.notEqual(bg.imageUrl, expected);
    if (late) {
      if (firstFrame) ctx.oaudio.update();
      while (ctx.__late.length) ctx.__late.shift()();
    } else {
      ctx.__TOUQI_MODS__.applyCfg(cfg);
    }
    assert.equal(bg.imageUrl, expected);
    assert.equal(entry, 0);
  }
};

tests["실패한 그림 변경은 주소를 보류해 다음에 다시 시도해요"] = () => {
  const ctx = make(), bg = new ctx.OBitmap(panel);
  const orig = bg.imageUrl, reset = ctx.SAL_resetElement;
  scene(ctx, bg);
  ctx.SAL_resetElement = fail;
  ctx.__TOUQI_MODS__.setCfg(cfg);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(bg.imageUrl, orig);
  ctx.SAL_resetElement = reset;
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(bg.imageUrl, expected);
  assert.equal(bg.element.url, expected);
};

tests["그림 교체 중 즉시 불린 크기 계산에는 새 주소가 보이고 거절 뒤에는 되돌아와요"] = () => {
  const ctx = make(), bg = new ctx.OBitmap(panel);
  const orig = bg.imageUrl, obj = bg.pathObj, reset = ctx.SAL_resetElement;
  scene(ctx, bg);
  let seen;
  ctx.SAL_resetElement = () => {
    seen = [bg.imageUrl, bg.pathObj.url()];
    return false;
  };
  ctx.__TOUQI_MODS__.setCfg(cfg);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual(seen, [expected, expected]);
  assert.equal(bg.imageUrl, orig);
  assert.equal(bg.pathObj, obj);
  ctx.SAL_resetElement = reset;
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(bg.element.url, expected);
};

tests["교체 도중 다른 그림이 선택됐으면 이전 시도의 실패가 덮어쓰지 않아요"] = () => {
  const ctx = make(), bg = new ctx.OBitmap(panel);
  const next = "Graphics/UI/对话框.png", reset = ctx.SAL_resetElement;
  scene(ctx, bg);
  ctx.SAL_resetElement = () => {
    ctx.SAL_resetElement = reset;
    bg.setUrl(next);
    fail();
  };
  ctx.__TOUQI_MODS__.setCfg(cfg);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(bg.imageUrl, "Asset/mod/skin_meok/skin_dialog.png");
  assert.equal(bg.element.url, bg.imageUrl);
};

function sliders(c) {
  c.OScrollBar = function (o) {
    this.value = o.value;
    this.max = 100;
    this.parts = [o.bg, o.cover].map((s) => {
      const el = c.SALSprite("");
      c.SAL_resetElement(el, c.fileListFato(s));
      return el;
    });
    this.moveBar = () => { this.shown = this.value; };
  };
}

tests["일부 막대가 끊겨도 나머지 조각을 그린 뒤 끊긴 조각만 재시도해요"] = () => {
  const ctx = make(sliders);
  const bar = new ctx.OScrollBar({ type: 1, bg: panel, cover: "Graphics/UI/对话框.png", value: 48 });
  const next = counter(), reset = ctx.SAL_resetElement;
  const paths = [];
  const entry = scene(ctx, bar, next);
  let bad = true;
  ctx.SAL_resetElement = (el, url) => {
    if (bad && el === bar.parts[0]) fail();
    paths.push(url);
    reset(el, url);
  };
  ctx.__TOUQI_MODS__.setCfg(cfg);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([bar.shown, next.count, entry.count], [48, 1, 1]);
  assert.equal(bar.parts[1].url, "Asset/mod/skin_meok/skin_dialog.png");
  bad = false;
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual(paths, ["Asset/mod/skin_meok/skin_dialog.png", expected]);
};

tests["막대 너비 조절이 끊겨도 값이 유지되고 다음 갱신에 복구돼요"] = () => {
  for (const value of [0, 48, 100]) {
    const ctx = make(sliders);
    const bar = new ctx.OScrollBar({ type: 1, bg: panel, cover: "Graphics/UI/对话框.png", value });
    const move = bar.moveBar;
    bar.moveBar = fail;
    scene(ctx, bar);
    ctx.__TOUQI_MODS__.setCfg(cfg);
    ctx.__TOUQI_MODS__.refreshLiveScene();
    assert.equal(bar.value, value);
    bar.moveBar = move;
    ctx.__TOUQI_MODS__.refreshLiveScene();
    assert.equal(bar.shown, value);
  }
};

tests["막대 교체를 거절한 경우에도 성공으로 기억하지 않아요"] = () => {
  const ctx = make(sliders);
  const bar = new ctx.OScrollBar({ type: 1, bg: panel, cover: "Graphics/UI/对话框.png", value: 34 });
  const reset = ctx.SAL_resetElement;
  scene(ctx, bar);
  ctx.SAL_resetElement = () => false;
  ctx.__TOUQI_MODS__.setCfg(cfg);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.notEqual(bar.parts[0].url, expected);
  ctx.SAL_resetElement = reset;
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(bar.parts[0].url, expected);
  assert.equal(bar.shown, 34);
};

tests["한 장면 안의 순환과 중복 참조는 한 번만 갱신해요"] = () => {
  for (const hasSet of [true, false]) {
    const ctx = make((c) => { if (!hasSet) c.WeakSet = undefined; });
    const shared = counter();
    const box = { childList: [shared] };
    box.childList.push(box);
    scene(ctx, box, shared);
    ctx.__TOUQI_MODS__.refreshLiveScene();
    assert.equal(shared.count, 1);
  }
};

tests["대화창과 메뉴가 같은 항목을 가리켜도 한 설정 변경에 한 번만 다시 그려요"] = () => {
  for (const hasSet of [true, false]) {
    const ctx = make((c) => { if (!hasSet) c.WeakSet = undefined; });
    const shared = counter(), msg = new ctx.CMessage();
    msg.view.childList.push(shared);
    const entry = scene(ctx, shared);
    ctx.__TOUQI_MODS__.refreshLiveScene();
    assert.deepEqual([shared.count, entry.count], [1, 1]);
    ctx.__TOUQI_MODS__.refreshLiveScene();
    assert.deepEqual([shared.count, entry.count], [2, 2]);
  }
};

tests["번호로 찾는 그림 목록도 읽고 메뉴와 선택지의 같은 단추는 한 번만 갱신해요"] = () => {
  const ctx = make(), first = counter(), shared = counter(), inherited = counter();
  const list = Object.create({ 1: inherited });
  Object.defineProperty(list, 2, { get: fail, enumerable: true });
  list[4] = first;
  list[9] = { childList: [shared] };
  ctx.tv.canvas.GamePictrue = list;
  ctx.tv.canvas.TextChoice = { usedList: [{ btn: shared }] };
  const entry = scene(ctx, shared);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([first.count, shared.count, inherited.count, entry.count], [1, 1, 0, 1]);
};

tests["부모를 그리던 중 닫히면 그 안의 항목은 건너뛰고 형제를 그려요"] = () => {
  const ctx = make(), gone = counter(), next = counter();
  const parent = { childList: [gone], _touqiReload() { this.disposed = true; } };
  const entry = scene(ctx, parent, next);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([gone.count, next.count, entry.count], [0, 1, 1]);
};

tests["활성 설정 화면을 직접 건네도 같은 장면은 한 번만 그려요"] = () => {
  const ctx = make(), next = counter(), entry = scene(ctx, next);
  ctx.__TOUQI_MODS__.refreshLiveScene(ctx.tv.scene);
  assert.deepEqual([next.count, entry.count], [1, 1]);
};

tests["닫힌 설정 화면에는 단추를 다시 달지 않고 지금 메뉴만 갱신해요"] = () => {
  const ctx = make(), next = counter(), old = counter();
  const gone = { container: { element: { disposed: true } }, _touqiRefreshModBtn: () => old._touqiReload() };
  ctx.tv.scene = { container: { childList: [next] } };
  ctx.__TOUQI_MODS__.refreshLiveScene(gone);
  assert.deepEqual([next.count, old.count], [1, 0]);
};

tests["갱신 도중 장면이 닫히면 이미 버린 설정 단추를 되살리지 않아요"] = () => {
  const ctx = make();
  const entry = scene(ctx, { _touqiReload() { ctx.tv.scene.container.disposed = true; } });
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(entry.count, 0);
};

tests["목록 읽기 실패와 깊은 중첩이 함께 있어도 다음 형제까지 갱신해요"] = () => {
  const ctx = make(), nested = counter(), next = counter();
  let outer = nested;
  for (let i = 0; i < 12000; i++) outer = { childList: [outer] };
  const entry = scene(ctx, { get childList() { return fail(); } }, outer, next);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepEqual([nested.count, next.count, entry.count], [1, 1, 1]);
};

tests["폐기된 말풍선 뒤에 새 말풍선을 만들고 색을 갱신해요"] = () => {
  const ctx = make((c) => { c.CChatItem = function () { this.bubbleViewport = {}; }; });
  const old = new ctx.CChatItem();
  Object.defineProperty(old, "bubbleViewport", { get: fail });
  const fresh = new ctx.CChatItem();
  let color;
  fresh.getContentColor = () => "new";
  fresh.text = { setColor: (value) => { color = value; } };
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(color, "new");
};

tests["잠시 비운 방의 숨긴 대화창도 갱신 대상으로 남겨요"] = () => {
  const ctx = make(), msg = new ctx.CMessage();
  msg.view.visible = false;
  const next = counter();
  msg.view.childList.push(next);
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.equal(next.count, 1);
};

const faults = [];
for (const [name, fn] of Object.entries(tests)) {
  try { fn(); } catch (e) { faults.push(name + " — " + e.message); }
}
console.log(JSON.stringify({ ok: !faults.length, tests: Object.keys(tests).length, faults }));
if (faults.length) process.exitCode = 1;
