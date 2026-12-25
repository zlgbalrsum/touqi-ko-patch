"use strict";
// 설정값 · `[모드 설정]` 창 · 켜지다 멈추는 고장 막기. 부르는 쪽은 test_settings.py 예요
const assert = require("assert");
const fs = require("fs");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");

const CFG = "touqi_mod_cfg";
const BOOT = "touqi_mod_boot";
const stored = (ctx, key = CFG) => JSON.parse(ctx.__storage[key]);
const save = (obj) => ({ [CFG]: typeof obj === "string" ? obj : JSON.stringify(obj) });
// 스킨 목록에서 오른쪽으로 한 칸 옮겨 가면 닿는 둘째 스킨. 차례는 palettes.json 이 정해요
const NEXT_SKIN = require("../ingame/palettes.json").palettes[1].id;
const tests = {};

tests["탭 다섯이 나오고, 고르기만 해서는 게임도 저장본도 안 바뀌어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const ui = openTab(ctx);
  assert.strictEqual(ui.sys._touqiModal.element.zIndex, 6200);
  assert.strictEqual(ui.sys._touqiModal.block, true);
  for (const label of ["스킨", "글자", "화면", "색·효과", "편의"]) ui.press(label);
  ui.press("스킨").press("공주풍").press("닫기");
  assert.strictEqual(ctx.__storage[CFG], undefined);
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original");
  assert.strictEqual(ui.sys._touqiModal, null);
};

tests["적용하면 저장되고 떠 있는 그림까지 바로 바뀌어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const pic = new ctx.OBitmap("Graphics/Oafs/对话框眼睛/1.png");
  ctx.tv.canvas.GamePictrue.push(pic);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  const ui = openTab(ctx, "스킨").press("공주풍").press("편의").pick("눈알을 스킨 색으로", "켜짐").pick("제한 시간", "3배").press("적용");
  assert.strictEqual(stored(ctx).theme, "princess");
  assert.strictEqual(stored(ctx).qteMult, 3);
  assert.strictEqual(stored(ctx).v, 2);
  assert.strictEqual(pic.imageUrl, "Asset/mod/eyes_princess/34b180a1337d_e451eb37.png");
  assert.strictEqual(cm.bg.imageUrl, "Asset/mod/skin_princess/skin_dialog.png");
  assert.strictEqual(ui.sys.bg.imageUrl, "Asset/mod/skin_princess/skin_setting.png");
  const again = buildHarness(ctx.__storage, FULL_DISK);
  assert.deepStrictEqual(plain(again.__TOUQI_MODS__.getCfg()), stored(ctx));
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["이 탭 초기화는 이 탭만 저장하고, 다른 탭에서 고르다 만 것은 저장하지 않아요"] = () => {
  const ctx = buildHarness(save({ theme: "pastel", replaceEyes: true, 새항목: 7 }), FULL_DISK);
  const ui = openTab(ctx, "스킨").press("햇살").press("편의").press("이 탭 초기화");
  assert.strictEqual(stored(ctx).replaceEyes, false);
  assert.strictEqual(stored(ctx).theme, "pastel", "고르다 만 햇살이 저장되면 안 돼요");
  assert.strictEqual(ui.sys._touqiModalDraft.theme, "daylight", "고르던 것은 창에 남아요");
  assert.strictEqual(stored(ctx).새항목, 7);
};

tests["전체 초기화는 한 번 더 물어보고, 내 판과 모르는 이름은 남겨요"] = () => {
  const mine1 = { dialog: "night", name: "original", menu: "original", choice: "original", mark: "original" };
  const ctx = buildHarness(save({ theme: "pastel", replaceEyes: true, mine1, 새항목: [1] }), FULL_DISK);
  const ui = openTab(ctx).press("전체 초기화");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "pastel");
  ui.press("스킨").press("전체 초기화"); // 다른 단추를 누르면 물음이 풀려요
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "pastel");
  ui.press("한 번 더 누르면 초기화");
  const s = stored(ctx);
  assert.strictEqual(s.theme, "original");
  assert.strictEqual(s.replaceEyes, false);
  assert.deepStrictEqual(s.mine1, mine1);
  assert.deepStrictEqual(s.새항목, [1]);
};

tests["모드 잠깐 끄기는 고른 값을 두고 화면만 원작으로 돌려요"] = () => {
  const ctx = buildHarness(save({ theme: "princess", replaceEyes: true }), FULL_DISK);
  openTab(ctx, "스킨").pick("모드", "잠깐 끄기").press("적용");
  assert.strictEqual(stored(ctx).theme, "princess");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
  openTab(ctx, "스킨").pick("모드", "쓰기").press("적용");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "Asset/mod/skin_princess/skin_setting.png");
};

tests["다시 켜면 적용: 켤 때 먹은 값과 다를 때만 알려요(잠깐 끄기까지 셈해요)"] = () => {
  const ctx = buildHarness(save({ font: "jua" }), FULL_DISK);
  const m = ctx.__TOUQI_MODS__;
  const waiting = () => plain(m.getStatus().restart);
  ctx.oaudio.update();
  assert.deepStrictEqual(waiting(), []);
  m.setCfg({ font: "gowunbatang" });
  assert.deepStrictEqual(waiting(), ["font"]);
  m.setCfg({ font: "jua" });
  assert.deepStrictEqual(waiting(), []);
  m.setCfg({ font: "jua", paused: true });
  assert.deepStrictEqual(waiting(), ["font"]);
  const off = buildHarness(save({ font: "jua", paused: true }), FULL_DISK);
  off.oaudio.update();
  assert.deepStrictEqual(plain(off.__TOUQI_MODS__.getStatus().restart), []);
  off.__TOUQI_MODS__.setCfg({ font: "jua" });
  assert.deepStrictEqual(plain(off.__TOUQI_MODS__.getStatus().restart), ["font"]);
};

tests["옛 저장본: 공포 완화 하나를 셋으로 옮기고, 새 이름이 있으면 새 것을 써요"] = () => {
  const read = (o) => plain(buildHarness(save(o), []).__TOUQI_MODS__.getCfg());
  const a = read({ theme: "mint", horrorCalm: "zero", textOutline: true, qteMult: "2" });
  assert.deepStrictEqual([a.theme, a.flashCalm, a.shakeCalm, a.effectCalm, a.horrorCalm], ["pastel", "zero", "zero", "zero", "zero"]);
  assert.deepStrictEqual([a.textOutline, a.qteMult], ["standard", 2]);
  const b = read({ horrorCalm: "zero", flashCalm: "off" });
  assert.deepStrictEqual([b.flashCalm, b.shakeCalm, b.horrorCalm], ["off", "zero", "soft"]);
};

tests["망가진 저장본이어도 처음 값으로 켜져요"] = () => {
  for (const bad of ["null", "[]", "{", "\"글\"", "[{\"theme\":\"princess\"}]", "3"]) {
    const ctx = buildHarness(save(bad), []);
    assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original", bad);
    ctx.__TOUQI_MODS__.setCfg({ theme: "pastel" });
    assert.strictEqual(stored(ctx).theme, "pastel");
  }
};

tests["저장소가 늦게 답해도 값이 먹고, 저장이 안 되면 알려요"] = () => {
  const ctx = buildHarness(save({ theme: "princess", font: "jua" }), FULL_DISK, null, { asyncStorage: true });
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original");
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "princess");
  assert.strictEqual(stored(ctx, BOOT).n, 1);
  ctx.oaudio.update();
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().restart), []);
  const broken = buildHarness({}, FULL_DISK, null, { brokenSave: true });
  const ui = openTab(broken, "스킨").press("공주풍").press("적용");
  assert.ok(ui.texts().some((t) => t.includes("저장하지 못했어요")));
  assert.strictEqual(broken.__TOUQI_MODS__.getActiveCfg().theme, "princess");
};

tests["두 번 잇달아 켜지다 멈추면 세 번째는 모드를 쉬게 하고, 적용을 누르면 풀려요"] = () => {
  const disk = FULL_DISK;
  let store = save({ theme: "princess" });
  const boot = () => {
    const ctx = buildHarness(store, disk);
    store = ctx.__storage;
    return ctx;
  };
  boot();
  assert.strictEqual(JSON.parse(store[BOOT]).n, 1);
  boot();
  for (let i = 0; i < 3; i++) {
    const c = boot(); // 쉬는 동안은 몇 번을 켜도 쉬어요
    assert.strictEqual(c.__TOUQI_MODS__.getStatus().safeMode, true);
    assert.strictEqual(c.__TOUQI_MODS__.getActiveCfg().theme, "original");
    assert.strictEqual(c.__TOUQI_MODS__.getCfg().theme, "princess");
    for (let t = 0; t < 200; t++) c.oaudio.update();
  }
  const ctx = boot();
  const ui = openTab(ctx);
  assert.ok(ui.texts().some((t) => t.includes("쉬게 했어요")));
  ui.press("적용");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "princess");
  assert.strictEqual(boot().__TOUQI_MODS__.getStatus().safeMode, false);
};

tests["제대로 켜지면 세던 숫자를 0 으로 돌리고, 아무것도 안 고른 사람은 세지 않아요"] = () => {
  const ctx = buildHarness(save({ theme: "princess" }), FULL_DISK);
  for (let t = 0; t < 90; t++) ctx.oaudio.update();
  assert.strictEqual(stored(ctx, BOOT).n, 0);
  const clean = buildHarness({}, []);
  for (let t = 0; t < 100; t++) clean.oaudio.update();
  assert.deepStrictEqual(Object.keys(clean.__storage), []);
};

tests["이상한 숫자나 다른 판의 숫자로는 모드가 꺼지지 않아요"] = () => {
  const v = buildHarness({}, []).__TOUQI_MODS__.version;
  for (const raw of [{ n: "2", v }, { n: null, v }, { n: 2.5, v }, { n: 9, v: "옛판" }, 7, "{"]) {
    const ctx = buildHarness({ ...save({ theme: "princess" }), [BOOT]: typeof raw === "string" ? raw : JSON.stringify(raw) }, FULL_DISK);
    assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, false, JSON.stringify(raw));
  }
};

tests["재료가 없는 것은 못 고르지만, 이미 고른 값은 지우지 않아요"] = () => {
  const index = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
  const ctx = buildHarness(save({ theme: "princess" }), [], index);
  const ui = openTab(ctx, "스킨").press("파스텔");
  assert.strictEqual(ui.sys._touqiModalDraft.theme, "princess");
  assert.ok(ui.texts().some((t) => t.includes("모드-설정.bat")));
  ui.press("적용");
  assert.strictEqual(stored(ctx).theme, "princess");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");
  ui.press("원작").press("적용");
  assert.strictEqual(stored(ctx).theme, "original");
};

tests["없앤 꾸미기: 옛 저장본에 있으면 버리고, 적용할 때 파일에서도 빠져요"] = () => {
  const gone = { ribbon: true, cuteParticles: "sparkle", cheekBlush: true, emotionStickers: true, miniMascot: "cat", speakerSymbol: true };
  const ctx = buildHarness(save({ ...gone, theme: "pastel", cuteAudio: "cute", 새항목: 7 }), FULL_DISK);
  assert.deepStrictEqual(Object.keys(gone).sort(), plain(ctx.__TOUQI_MODS__.schema.retired).sort());
  const ui = openTab(ctx, "편의");
  assert.ok(!ui.texts().some((t) => /리본|스티커|마스코트|귀염|벚꽃|하트/.test(t)), ui.texts().join("|"));
  ui.pick("제한 시간", "2배").press("적용");
  const s = stored(ctx);
  for (const k of Object.keys(gone)) assert.ok(!(k in s), k);
  assert.deepStrictEqual([s.theme, s.cuteAudio, s.qteMult, s.새항목], ["pastel", "mute_horror", 2, 7]);
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["번쩍임 · 흔들림 · 일그러짐을 따로 골라요"] = () => {
  const ctx = buildHarness({}, []);
  const im = new ctx.IEventMaker();
  ctx.__TOUQI_MODS__.setCfg({ flashCalm: "zero", shakeCalm: "soft", effectCalm: "off" });
  new im.IFlash({ Argv: ["255,0,0", "40"] }).init();
  new im.IShake({ Argv: ["8", "5", "0", "120"] }).init();
  new im.ISimpleEffect({ Argv: ["2", "2", "100", "1", "0", "60"] }).init();
  assert.strictEqual(ctx.__logs.flashCalls.length, 0);
  assert.strictEqual(ctx.__logs.shakeCalls[0][0], "1");
  assert.strictEqual(ctx.__logs.simpleEffectCalls[0][2], "100");
};

tests["창의 모든 조각이 화면 안에 있어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const ui = openTab(ctx);
  for (const tab of ["스킨", "글자", "화면", "색·효과", "편의"]) {
    ui.press(tab);
    for (const c of ui.sys._touqiModal.childList) {
      const [x, y, w, h] = c.rect || [c.x, c.y, c.width || 0, c.height || 0];
      assert.ok(x >= 0 && y >= 0 && x + w <= 960 && y + h <= 540, `${tab}: ${c._touqiLabel || c.text || "도형"} ${[x, y, w, h]}`);
      if (c._touqiLabel) assert.ok(h >= 22, `${c._touqiLabel} 단추가 너무 작아요: ${h}`);
    }
  }
};

// ---- 조작 · 내 판 · 효과 -------------------------------------------------
const TAB_NAMES = ["스킨", "글자", "화면", "색·효과", "편의"];
const KEY = { esc: 256, enter: 257, tab: 258, right: 262, left: 263, down: 264, up: 265, pgup: 266, pgdn: 267, m: 77 };

// 창 입력을 받는 무대: 게임으로 넘어간 입력은 ctx.__passed 에 쌓여요. opts.all 이면 준비 중인 항목까지 다 켜요
function stage(storage, opts = {}) {
  const ctx = buildHarness(storage || {}, opts.disk || FULL_DISK, opts.index || null, {
    ...opts,
    before(c) {
      c.__passed = [];
      c.__wheels = [];
      c.OnKeyDown = (p) => { c.__passed.push(typeof p === "string" ? JSON.parse(p) : plain(p)); };
      c.SAL_mouseWheel = (_g, fn) => c.__wheels.push(fn);
      c.SAL_removeMouseWheel = (_g, fn) => { c.__wheels = c.__wheels.filter((f) => f !== fn); };
      c.SAL_addTouchMove = (el, fn) => { (el.touchMoves = el.touchMoves || []).push(fn); };
      c.SAL_addTouchCancel = (el, fn) => { (el.touchCancels = el.touchCancels || []).push(fn); };
      if (opts.engine) opts.engine(c);
    },
  });
  if (opts.all) {
    for (const o of ctx.__TOUQI_MODS__.schema.options) {
      delete o.ready;
      for (const v of o.values || []) if (!/^mine/.test(v.value)) delete v.ready;
    }
    ctx.__TOUQI_MODS__.loadCfg();
  }
  ctx.tick = (n = 1) => { for (let i = 0; i < n; i++) ctx.oaudio.update(); };
  ctx.key = (name, status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key: KEY[name], status }] }));
  ctx.tap = (name, first = 1) => { ctx.key(name, first); ctx.key(name, 1 - first); return ctx; };
  ctx.pad = (state) => ctx.OnKeyDown(JSON.stringify({ joysticks: [state] }));
  ctx.drag = (ui, points) => {
    const el = ui.sys._touqiModal.element;
    const at = (list, [x, y]) => list.forEach((fn) => fn({ x, y }));
    at(el.touchDowns, points[0]);
    points.slice(1).forEach((p) => at(el.touchMoves, p));
    at(el.touchUps, points[points.length - 1]);
  };
  return ctx;
}
const noErrors = (ctx) => assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
const draftOf = (ui) => ui.sys._touqiModalDraft;
const subtabText = (ui) => ui.texts().find((t) => /\(\d+ \/ \d+\)/.test(t)) || "";

tests["준비 중인 항목까지 다 켜도 4탭 1쪽 완결 · 색·효과 2단 소탭 · 펼친 목록이 화면 안이고 겹침 0이에요"] = () => {
  const ctx = stage({}, { all: true });
  const ui = openTab(ctx);
  const seen = new Set();
  const check = (where) => {
    for (const c of ui.sys._touqiModal.childList) {
      const [x, y, w, h] = c.rect || [c.x, c.y, c.textWidth || c.width || 0, c.textHeight || c.height || 0];
      assert.ok(x >= 0 && y >= 0 && x + w <= 960 && y + h <= 540, `${where}: ${c._touqiLabel || c.text || "도형"} ${[x, y, w, h]}`);
      if (c._touqiLabel) assert.ok(h >= 22 && w >= 26, `${where}: ${c._touqiLabel} 단추가 작아요 ${w}×${h}`);
      if (c.text) seen.add(c.text);
    }
    const b = ui.sys._touqiModal.childList.filter((c) => c._touqiLabel);
    b.forEach((p, i) => b.slice(i + 1).forEach((q) => assert.ok(
      p.x + p.width <= q.x || q.x + q.width <= p.x || p.y + p.height <= q.y || q.y + q.height <= p.y, `${where}: ${p._touqiLabel} 와 ${q._touqiLabel} 가 겹쳐요`)));
  };
  for (const tab of TAB_NAMES) {
    ui.press(tab);
    if (tab === "색·효과") {
      assert.ok(ui.btn("공포·속도") && ui.btn("밝기·색조"), "색·효과에 2단 소탭이 있어야 해요");
      check("색·효과 공포·속도");
      ui.press("밝기·색조");
      check("색·효과 밝기·색조");
      ui.press("공포·속도");
    } else {
      assert.ok(!ui.btn("공포·속도"), `${tab}은 1쪽 완결이어야 해요`);
      check(tab);
    }
  }
  for (const o of ctx.__TOUQI_MODS__.schema.options) if (o.type !== "parts") assert.ok(seen.has(o.label), `${o.label} 줄이 안 보여요`);
  ui.press("화면").press("스킨 따라");
  check("펼친 목록");
  assert.ok(ui.btn("돌아가기") && ui.btn("밤 판"));
  ui.press("밤 판").press("돌아가기");
  assert.strictEqual(draftOf(ui).partDialog, "night");
  noErrors(ctx);
};

// 고를 꼴이 있으면 「모드」 와 「색 스킨」 사이에 「꼴」 줄이 있어요.
const hasShapeRow = (ctx) => ctx.__TOUQI_MODS__.schema.options.some((o) => o.key === "shape" && o.values.length > 1);

tests["키보드: 누름 번호가 0 이든 1 이든 한 번에 하나씩 가고, 창이 열린 동안 게임으로 안 넘어가요"] = () => {
  for (const first of [0, 1]) {
    const ctx = stage();
    const ui = openTab(ctx, "스킨");
    ctx.tap("down", first); // 첫 키는 자리만 보여 줘요
    if (hasShapeRow(ctx)) ctx.tap("down", first);
    ctx.tap("down", first).tap("right", first).tap("enter", first);
    assert.strictEqual(draftOf(ui).theme, NEXT_SKIN, `누름 ${first}`);
    ctx.tap("tab", first);
    assert.strictEqual(ui.sys._touqiModalTab, "text");
    ctx.key("esc", first);
    assert.strictEqual(ui.sys._touqiModal, null);
    ctx.key("esc", 1 - first); // 닫은 키를 떼는 것까지는 우리 것이에요
    assert.deepStrictEqual(ctx.__passed, []);
    ctx.tap("esc", first);
    assert.strictEqual(ctx.__passed.length, 2, "그다음부터는 게임이 받아요");
    noErrors(ctx);
  }
};

tests["키보드: 누르고 있으면 방향만 되풀이해요. 게임 키는 창이 닫혀 있으면 그대로 넘어가요"] = () => {
  const ctx = stage({}, { all: true });
  ctx.key("down", 1);
  assert.strictEqual(ctx.__passed.length, 1);
  const ui = openTab(ctx, "색·효과");
  ctx.tap("pgdn").tap("down").tap("down").tap("right");
  // dim 슬라이더 트랙 포커스 후 좌우 조절
  for (let i = 0; i < 6 && draftOf(ui).dim === 0; i++) ctx.tap("right");
  const before = draftOf(ui).dim;
  ctx.key("left", 1);
  ctx.key("left", 2);
  ctx.key("left", 2);
  assert.ok(draftOf(ui).dim <= before);
  ctx.key("enter", 1);
  const snap = JSON.stringify(draftOf(ui));
  for (let i = 0; i < 5; i++) ctx.key("enter", 2);
  assert.strictEqual(JSON.stringify(draftOf(ui)), snap);
  noErrors(ctx);
};

tests["패드: 바뀔 때만 알려 줘도, 매 장면 알려 줘도 한 번 누르면 한 칸이에요"] = () => {
  for (const every of [false, true]) {
    const ctx = stage();
    const ui = openTab(ctx, "스킨");
    const press = (name) => {
      ctx.pad({ [name]: true });
      for (let i = 0; i < 6; i++) {
        ctx.tick();
        if (every) ctx.pad({ [name]: true });
      }
      ctx.pad({ [name]: false });
      ctx.tick(3);
    };
    for (const b of ["DPAD_DOWN", "DPAD_DOWN", ...(hasShapeRow(ctx) ? ["DPAD_DOWN"] : []), "DPAD_RIGHT", "A"]) press(b);
    assert.strictEqual(draftOf(ui).theme, NEXT_SKIN, `매 장면 ${every}`);
    press("X");
    assert.strictEqual(stored(ctx).theme, NEXT_SKIN);
    press("RIGHT_BUMPER");
    assert.strictEqual(ui.sys._touqiModalTab, "text");
    ctx.pad({ B: true });
    assert.strictEqual(ui.sys._touqiModal, null);
    assert.deepStrictEqual(ctx.__passed, [], "창이 받은 것은 게임으로 안 가요");
    ctx.pad({ B: true });
    assert.ok(ctx.__passed.every((p) => !p.joysticks[0].B), "닫은 단추를 누르고 있어도 게임 메뉴까지 닫지 않아요");
    ctx.pad({ B: false });
    ctx.pad({ B: true });
    assert.strictEqual(ctx.__passed.at(-1).joysticks[0].B, true);
    noErrors(ctx);
  }
};

tests["패드: 스틱은 한 번 기울이면 한 칸, 오래 기울이면 되풀이해요"] = () => {
  const ctx = stage({}, { all: true });
  const ui = openTab(ctx, "글자");
  const hold = (x, n) => { for (let i = 0; i < n; i++) { ctx.pad({ AXIS_LEFT_X: x }); ctx.tick(); } ctx.pad({ AXIS_LEFT_X: 0 }); ctx.tick(); };
  hold(1, 5);
  const xs = () => ui.sys._touqiModal.childList.filter((c) => c._kind === "graphic" && c.rect[2] !== 960).map((c) => c.rect.join());
  const a = xs().join("|");
  hold(1, 5);
  const b = xs().join("|");
  assert.notStrictEqual(a, b);
  hold(0.3, 10); // 살짝 쏠린 스틱은 무시해요
  assert.strictEqual(xs().join("|"), b);
  noErrors(ctx);
};

tests["설정 화면에서 M 키나 RB 로 창을 열어요"] = () => {
  for (const open of [(c) => c.tap("m"), (c) => c.pad({ RIGHT_BUMPER: true })]) {
    const ctx = stage();
    open(ctx);
    assert.strictEqual(ctx.__passed.length > 0, true, "설정 화면이 아니면 게임이 받아요");
    ctx.pad({ RIGHT_BUMPER: false });
    const sys = new ctx.SSystem(false);
    ctx.tv.scene = sys;
    open(ctx);
    assert.ok(sys._touqiModal);
    assert.strictEqual(sys._touqiModalTab, "skin");
    noErrors(ctx);
  }
};

tests["휠: 색·효과 2단 소탭을 넘기고 끝에서 멈춰요. 닫으면 손을 떼요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "색·효과");
  const wheel = (e) => { ctx.__wheels.forEach((f) => f(e)); ctx.tick(); };
  wheel(JSON.stringify({ wheelDelta: 120 }));
  assert.ok(subtabText(ui).includes("(1 / 2)"), subtabText(ui));
  wheel({ wheelDelta: -120 });
  assert.ok(subtabText(ui).includes("(2 / 2)"), subtabText(ui));
  wheel({ detail: 3 });
  wheel({ wheelDelta: -9999 });
  assert.ok(subtabText(ui).includes("(2 / 2)"), subtabText(ui));
  wheel({ wheelDelta: 0 });
  assert.ok(subtabText(ui).includes("(2 / 2)"), subtabText(ui));
  ui.press("닫기");
  assert.strictEqual(ctx.__wheels.length, 0);
  const two = openTab(ctx);
  two.sys.dispose();
  assert.strictEqual(ctx.__wheels.length, 0, "설정 화면째 닫혀도 손을 떼요");
  ctx.tap("down");
  assert.strictEqual(ctx.__passed.length, 2);
  noErrors(ctx);
};

tests["대화 창 진하기: 창에서 골라 적용하면 떠 있는 대화 창이 바로 옅어지고, 처음 값으로 돌리면 되돌아와요"] = () => {
  const ctx = stage({});
  const box = new ctx.OBitmap("Graphics/Half/对话框2.png");
  ctx.tv.canvas.GamePictrue[10] = box;
  const ui = openTab(ctx, "화면");
  const row = ui.sys._touqiModal.childList.find((c) => c.text === "대화 창 진하기");
  const less = () => ui.btns("-").find((b) => Math.abs(b.y - row.y) < 30)._touqiClick();
  for (let i = 0; i < 8; i++) less();
  assert.strictEqual(draftOf(ui).dialogOpacity, 60);
  ctx.tick();
  assert.strictEqual(box.element.alpha, 1, "적용 전에는 견본만 바뀌어요");
  ui.press("적용");
  ctx.tick();
  assert.deepStrictEqual([box.element.alpha, box.alpha, stored(ctx).dialogOpacity], [0.6, 1, 60]);
  ctx.__TOUQI_MODS__.resetCfg("screen");
  ctx.tick();
  assert.strictEqual(box.element.alpha, 1);
  noErrors(ctx);
};

tests["터치: 막대를 끌면 값이 따라오고, 색·효과에서 옆으로 쓸면 소탭을 넘겨요"] = () => {
  const ctx = stage({}, { all: true });
  const ui = openTab(ctx, "화면");
  const row = ui.sys._touqiModal.childList.find((c) => c.text === "대화 창 진하기");
  const y = row.y + 10;
  const opt = ctx.__TOUQI_MODS__.schema.options.find((o) => o.key === "dialogOpacity");
  const kids = ui.sys._touqiModal.childList;
  const barAt = kids.filter((c) => c.rect && Math.abs(c.rect[1] - y) < 30 && c.rect[2] > 140 && c.rect[2] < 260 && c.rect[3] >= 26)[0].rect;
  ctx.drag(ui, [[barAt[0] + barAt[2] / 2, y], [barAt[0] + barAt[2], y], [barAt[0] - 300, y]]);
  assert.strictEqual(draftOf(ui).dialogOpacity, opt.min);
  ctx.drag(ui, [[barAt[0] + barAt[2] / 2, y], [959, y]]);
  assert.strictEqual(draftOf(ui).dialogOpacity, opt.max);
  ctx.tick();
  ui.press("색·효과");
  ctx.drag(ui, [[700, 440], [500, 440], [300, 445]]);
  ctx.tick();
  assert.ok(subtabText(ui).includes("(2 / 2)"), subtabText(ui));
  ctx.drag(ui, [[300, 440], [360, 440]]); // 조금 흔들린 것
  ctx.drag(ui, [[300, 200], [600, 440]]); // 비스듬한 것
  ctx.tick();
  assert.ok(subtabText(ui).includes("(2 / 2)"), subtabText(ui));
  assert.strictEqual(ctx.__storage[CFG], undefined);
  noErrors(ctx);
};

tests["키보드: 창 밖에서 누르던 키는 창을 움직이지 않고, 게임은 뗀 것을 알아요"] = () => {
  const ctx = stage();
  const z = (status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key: 90, status }] }));
  z(1);
  ctx.key("down", 1);
  ctx.pad({ DPAD_DOWN: true });
  const ui = openTab(ctx, "스킨");
  const before = ui.sys._touqiModal.childList.length;
  ctx.key("down", 2);
  for (let i = 0; i < 60; i++) { ctx.tick(); ctx.pad({ DPAD_DOWN: true }); }
  assert.strictEqual(ui.sys._touqiModal.childList.length, before, "고른 자리 테가 생기면 안 돼요");
  ctx.__passed.length = 0;
  z(0);
  assert.strictEqual(ctx.__passed.length, 1, "게임이 뗀 것을 못 받으면 계속 넘겨요");
};

tests["키보드로 고르다 마우스나 휠을 쓰면, 다음 첫 키는 자리만 보여 줘요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "스킨");
  ctx.tap("down").tap("down").tap("right");
  ctx.drag(ui, [[500, 440], [500, 440]]);
  ctx.tick();
  ctx.tap("enter");
  assert.strictEqual(draftOf(ui).theme, "original");
  ui.press("색·효과");
  ctx.tap("down");
  ctx.__wheels[0]({ wheelDelta: -120 });
  ctx.tick();
  const snap = JSON.stringify(draftOf(ui));
  ctx.tap("enter");
  assert.strictEqual(JSON.stringify(draftOf(ui)), snap);
};

tests["터치가 끊기면 쪽을 넘기지 않아요. 창을 열다 틀어지면 화면을 막아 두지 않아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "색·효과");
  const el = ui.sys._touqiModal.element;
  el.touchDowns.forEach((f) => f({ x: 700, y: 440 }));
  el.touchMoves.forEach((f) => f({ x: 300, y: 440 }));
  el.touchCancels.forEach((f) => f({ x: 300, y: 440 }));
  ctx.tick();
  assert.ok(subtabText(ui).includes("(1 / 2)"), subtabText(ui));
  const bad = stage();
  bad.SAL_mouseWheel = () => { throw new Error("휠 없음"); };
  const sys = new bad.SSystem(false);
  assert.strictEqual(bad.__TOUQI_MODS__.openModModal(sys), null);
  assert.ok(!sys._touqiModal);
  bad.tap("down");
  assert.strictEqual(bad.__passed.length, 2);
  assert.strictEqual(bad.__logs.zIndexCalls.filter((c) => c.z === 6200).at(-1).el.disposed, true);
};

tests["내 판: 담으면 그 자리만 저장하고, 불러오면 적용해야 먹어요"] = () => {
  const ctx = stage(save({ qteMult: 3, 새항목: 7 }));
  let ui = openTab(ctx, "스킨").press("공주풍").press("색·효과").pick("대사 속도", "빠르게").press("스킨");
  ui.pick("내 판 2", "지금 모습 담기");
  const s = stored(ctx);
  assert.strictEqual(s.theme, "original", "고르다 만 것은 저장하지 않아요");
  assert.strictEqual(s.새항목, 7);
  assert.deepStrictEqual([s.looks["2"].theme, s.looks["2"].textSpeed, s.looks["2"].qteMult, s.looks["2"].paused], ["princess", "fast", undefined, undefined]);
  assert.strictEqual(s.mine2.dialog, "princess");
  const again = stage(ctx.__storage);
  ui = openTab(again, "스킨").pick("내 판 2", "불러오기");
  assert.strictEqual(draftOf(ui).theme, "princess");
  assert.strictEqual(draftOf(ui).qteMult, 3, "편의 기능은 안 바꿔요");
  assert.strictEqual(again.__TOUQI_MODS__.getActiveCfg().theme, "original");
  ui.press("적용");
  assert.strictEqual(stored(again).textSpeed, "fast");
  ui.press("전체 초기화").press("한 번 더 누르면 초기화");
  assert.strictEqual(stored(again).looks["2"].theme, "princess", "처음 값으로 돌려도 내 판은 남아요");
  noErrors(again);
};

tests["내 판: 덮어쓸 때 한 번 더 묻고, 망가진 자리는 빈 자리로 봐요"] = () => {
  const ctx = stage(save({ theme: "pastel", looks: { 1: { theme: "princess", textSpeed: "없는값", dim: "글" }, 2: [], 3: "x" } }));
  const ui = openTab(ctx, "스킨");
  ui.pick("내 판 1", "지금 모습 담기");
  assert.strictEqual(stored(ctx).looks["1"].theme, "princess");
  ui.press("파스텔"); // 다른 단추를 누르면 물음이 풀려요
  assert.ok(!ui.btn("덮어쓸까요? 한 번 더"));
  ui.pick("내 판 1", "불러오기");
  assert.deepStrictEqual([draftOf(ui).theme, draftOf(ui).textSpeed, draftOf(ui).dim], ["princess", "original", 0]);
  ui.pick("내 판 2", "불러오기");
  assert.ok(ui.texts().some((t) => t.includes("담아 둔 것이 없어요")));
  ui.pick("내 판 1", "지금 모습 담기").press("덮어쓸까요? 한 번 더");
  assert.deepStrictEqual(Object.keys(stored(ctx).looks), ["1"]);
  for (const bad of [null, 3, [], "글"]) openTab(stage(save({ looks: bad })), "스킨").pick("내 판 1", "불러오기");
  noErrors(ctx);
};

tests["내 판: 재료가 없는 판은 지금 것을 두고 알려요. 저장이 안 돼도 알려요"] = () => {
  const index = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
  const ctx = stage(save({ looks: { 1: { theme: "princess", textSpeed: "slow" } } }), { index, disk: [] });
  const ui = openTab(ctx, "스킨").pick("내 판 1", "불러오기");
  assert.deepStrictEqual([draftOf(ui).theme, draftOf(ui).textSpeed], ["original", "slow"]);
  assert.ok(ui.texts().some((t) => t.includes("재료가 없는 것")));
  const broken = stage({}, { brokenSave: true });
  const b = openTab(broken, "스킨").pick("내 판 1", "지금 모습 담기");
  assert.ok(b.texts().some((t) => t.includes("저장하지 못했어요")));
};

tests["바꾼 것이 몇 가지인지 알려 주고, 견본은 고른 값을 바로 보여 줘요"] = () => {
  const ctx = stage({}, { all: true });
  const ui = openTab(ctx, "색·효과").pick("대사 속도", "느리게");
  assert.ok(ui.texts().includes("서봉 편집장·풍"));
  ui.press("편의");
  assert.ok(ui.texts().some((t) => t.startsWith("바뀐 설정 1가지")), ui.texts().join("|"));
  const shown = () => ui.sys._touqiModal.childList.filter((c) => c.useBitmapFont && c.visible).length;
  ui.press("색·효과");
  ctx.tick(2);
  const few = shown();
  ctx.tick(200);
  assert.ok(few < 4 && shown() >= 0);
  ui.pick("대사 속도", "한 번에");
  ctx.tick(2);
  assert.ok(shown() >= 12, "한 번에 면 글자가 다 보여요: " + shown());
  noErrors(ctx);
};

// 엔진의 대사 찍기를 닮은 가짜: 속도 갈래 0 은 한 장면에 한 글자, 1 은 한 번에, -1 은 drawSpeed 만큼 쉬어요
function talkEngine(c) {
  const vm = require("vm");
  vm.runInContext(`
    var __speed = { talkSpeedType: 0 };
    var GloableData = { getInstance: function() { return __speed; } };
    var keyDownToSkipText = false;
    var __MockMessage = CMessage;
    CMessage = function() {
      __MockMessage.call(this);
      var left = "", wait = 0, base = this.Talk;
      this.shown = 0;
      this.drawSpeed = 0;
      this.isTalking = function() { return left.length > 0; };
      this.Talk = function(t, e) { base.call(this, t, e); this.drawSpeed = 0; left = String(t[2]); this.shown = 0; };
      this.updateMessage = function() {
        var type = __speed.talkSpeedType;
        if (type === -1 && wait > 0) { wait -= 1; return; }
        do { left = left.slice(1); this.shown += 1; } while (type === 1 && left.length);
        wait = this.drawSpeed;
      };
      this.update = function() { if (left.length) this.updateMessage(); };
    };`, c);
}

tests["묶음: 재료가 없는 글꼴은 빼고 나머지만 골라요"] = () => {
  const none = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
  const ctx = buildHarness({}, [], none, { before: (c) => { c.OnKeyDown = () => {}; } });
  const ui = openTab(ctx, "글자");
  ui.press("★ 폰으로 볼 때 큰 글자");
  assert.strictEqual(ui.sys._touqiModalDraft.font, "pixel");
  assert.strictEqual(ui.sys._touqiModalDraft.fontSize, "large");
};

tests["창에서 기울인 스틱은 창을 닫은 뒤에도 놓을 때까지 게임으로 안 가요"] = () => {
  const got = [];
  const ctx = buildHarness({}, [], null, { before: (c) => { c.OnKeyDown = (p) => got.push(typeof p === "string" ? JSON.parse(p) : p); } });
  const ui = openTab(ctx, "스킨");
  const pad = (y) => ctx.OnKeyDown(JSON.stringify({ joysticks: [{ AXIS_LEFT_X: 0, AXIS_LEFT_Y: y }] }));
  pad(0.8);
  ui.press("닫기");
  pad(0.8);
  assert.strictEqual(got.at(-1).joysticks[0].AXIS_LEFT_Y, 0);
  pad(0);
  pad(0.8);
  assert.strictEqual(got.at(-1).joysticks[0].AXIS_LEFT_Y, 0.8);
};

tests["창을 닫는 단추와 같은 순간에 누른 것도 뗄 때까지 게임으로 안 가요"] = () => {
  const got = [];
  const ctx = buildHarness({}, [], null, { before: (c) => { c.OnKeyDown = (p) => got.push(typeof p === "string" ? JSON.parse(p) : p); } });
  const ui = openTab(ctx, "스킨");
  const pad = (B, y) => ctx.OnKeyDown(JSON.stringify({ joysticks: [{ B, AXIS_LEFT_X: 0, AXIS_LEFT_Y: y }] }));
  pad(true, 0.8);
  assert.strictEqual(ui.sys._touqiModal, null);
  pad(false, 0.8);
  assert.strictEqual(got.at(-1).joysticks[0].AXIS_LEFT_Y, 0);
  pad(false, 0);
  pad(false, 0.8);
  assert.strictEqual(got.at(-1).joysticks[0].AXIS_LEFT_Y, 0.8);

  const again = openTab(ctx, "스킨");
  got.length = 0;
  const keys = (status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key: KEY.esc, status }, { key: 90, status }] }));
  keys(1);
  assert.strictEqual(again.sys._touqiModal, null);
  keys(0);
  assert.deepStrictEqual(got, []);
  keys(1);
  assert.strictEqual(got.length, 1);
};

tests["대사 속도: 원작이면 그대로, 고르면 그만큼만 달라지고 엔진 값은 되돌려요"] = () => {
  const run = (speed, talk = {}) => {
    const ctx = stage(save({ textSpeed: speed }), { engine: talkEngine });
    const cm = new ctx.CMessage();
    const argv = Object.assign(["이름", "", "가".repeat(60)], talk);
    cm.Talk(argv, false);
    for (let i = 0; i < 12; i++) cm.update();
    assert.strictEqual(ctx.GloableData.getInstance().talkSpeedType, 0);
    noErrors(ctx);
    return cm.shown;
  };
  assert.deepStrictEqual(["original", "slow", "fast", "instant"].map((s) => run(s)), [12, 4, 36, 60]);
  assert.strictEqual(run("fast", { 17: "1" }), 12, "굴러가는 글은 원작대로");
  const ctx = stage(save({ textSpeed: "fast" }), { engine: talkEngine });
  const cm = new ctx.CMessage();
  cm.Talk(["", "", "가나다라마바"], false);
  ctx.onTouchClick = true;
  cm.update();
  assert.strictEqual(cm.shown, 1, "누른 장면에는 더 찍지 않아요");
};

// 메뉴 화면 셋과 그림 옮기기 · 되풀이 그림을 닮은 가짜
function sceneEngine(c) {
  const vm = require("vm");
  vm.runInContext(`
    var __fades = [];
    OContainer.prototype.fadeTo = function(a, ms) { __fades.push([a, ms]); };
    function SMenu() { this.container = new OContainer(960, 540); this.init = function() {}; }
    function SCUI(i) { this.mask = new OContainer(960, 540); this.init = function() {}; }
    tv.data.System.MenuIndex = 7;
    var __plays = [];
    function SAL_setAnimationPlay(a, on) { __plays.push([a, on]); }
    function CAnimation() { this.typeList = []; this.animationList = []; this.buildAnimation = function() { this.typeList = [0, 1, 2]; this.animationList = [{ animation: "한번" }, { animation: "되풀이" }, { animation: "말할때" }]; }; }
    var __MockMaker = IEventMaker;
    IEventMaker = function() { __MockMaker.call(this); this.IMovePic = function() { this.moveLayer = function(pic, to) { pic.did.push("원작" + to.frames); }; }; };`, c);
}

tests["메뉴 나타나기: 원작이면 손대지 않고, 이야기 속 화면은 늘 그대로예요"] = () => {
  const ctx = stage({}, { engine: sceneEngine });
  new ctx.SMenu();
  assert.strictEqual(ctx.__fades.length, 0);
  ctx.__TOUQI_MODS__.setCfg({ menuMotion: "slow" });
  const menu = new ctx.SMenu();
  assert.deepStrictEqual(plain(ctx.__fades), [[1, 450]]);
  assert.strictEqual(menu.container.alpha, 0);
  new ctx.SCUI(3);
  assert.strictEqual(ctx.__fades.length, 1);
  new ctx.SCUI(7);
  assert.strictEqual(ctx.__fades.length, 2);
  assert.ok(menu instanceof ctx.SMenu);
};

tests["움직임 줄이기: 되풀이 그림은 멈추고 빠른 미끄러짐은 바로 옮겨요. 끄면 다시 움직여요"] = () => {
  const ctx = stage({}, { engine: sceneEngine });
  const pic = () => ({ did: [], ...Object.fromEntries(["setPosition", "setScale", "setMirror", "fadeTo"].map((n) => [n, function (...a) { this.did.push([n, ...a]); }])) });
  const move = (frames) => {
    const p = pic();
    const im = new ctx.IEventMaker();
    new im.IMovePic({}, {}).moveLayer(p, { x: 1, y: 2, zoom_x: 1, zoom_y: 1, alpha: 1, mirror: false, frames });
    return p.did;
  };
  const anim = new ctx.CAnimation();
  anim.buildAnimation();
  ctx.tv.canvas.GamePictrue.push(anim, null);
  assert.deepStrictEqual([plain(ctx.__plays), move(500)], [[], ["원작500"]]);
  const ui = openTab(ctx, "색·효과").pick("움직임 줄이기", "켜짐").press("적용");
  assert.deepStrictEqual(plain(ctx.__plays), [["되풀이", false]]);
  assert.deepStrictEqual(plain(move(500)).map((d) => d[0]), ["setPosition", "setScale", "setMirror", "fadeTo"]);
  assert.deepStrictEqual([move(3000), move(0)], [["원작3000"], ["원작0"]]);
  ui.pick("움직임 줄이기", "꺼짐").press("적용");
  assert.deepStrictEqual(plain(ctx.__plays).at(-1), ["되풀이", true]);
  noErrors(ctx);
};

tests["글자 탭의 글자 색 · 그림자 · 자간 · 줄 간격은 적용 즉시 반영(now)이에요"] = () => {
  const ctx = stage();
  const byKey = Object.fromEntries(ctx.__TOUQI_MODS__.schema.options.map((o) => [o.key, o]));
  for (const key of ["textColor", "textShadow", "letterSpacing", "lineHeight"]) {
    assert.strictEqual(byKey[key].apply, "now", key);
  }
  const ui = openTab(ctx, "글자");
  assert.ok(!ui.texts().includes("다음 장면부터"), ui.texts().join("|"));
  noErrors(ctx);
};

tests["진입 버튼 4꼴(realda · realna · realga · original) 자리 · 크기 · 꽃 마스코트 비겹침"] = () => {
  const expected = {
    original: [730, 412, 170, 44],
    realda: [730, 180, 170, 46],
    realna: [728, 190, 176, 52],
    realga: [728, 190, 176, 52],
  };
  const have = ["shape_realda", "shape_realna", "shape_realga"];
  for (const [sid, box] of Object.entries(expected)) {
    const idx = { v: 2, eyes: {}, skin: {}, audio: null, have };
    const ctx = buildHarness(save({ shape: sid, theme: "original" }), FULL_DISK, idx);
    const sys = new ctx.SSystem(false);
    const btn = sys._touqiModBtn;
    assert.ok(btn, sid);
    assert.strictEqual(btn._touqiEntryShape, sid);
    assert.deepStrictEqual([btn.x, btn.y, btn.width, btn.height], box, sid);
    // 모든 꼴은 직각(r=0)이어야 해요
    assert.ok(btn.childList.filter((g) => g._kind === "graphic").every((g) => g.shape === 0), sid);
    if (sid === "original") {
      // 원작 꽃 마스코트 [755..920, 180..376] 과 겹침 0
      assert.ok(btn.y >= 388, `원작 설정 틀/꽃 마스코트 아래에 있어야 해요: y=${btn.y}`);
    }
    noErrors(ctx);
  }
};

tests["안 B 글자 탭 실시간 미리보기: 자간 한계 · 꼴 글꼴 환산 · 자동 줄바꿈 · 줄 간격 32~60 무클램프"] = () => {
  const sampleOf = (cfg, extra = {}) => {
    const ctx = stage(save(cfg), extra);
    const ui = openTab(ctx, "글자");
    const glyphs = ui.sys._touqiModal.childList.filter((c) => c && c.useBitmapFont && c.text && c.text !== " ");
    const ys = [...new Set(glyphs.map((g) => g.y))].sort((a, b) => a - b);
    const row0 = glyphs.filter((g) => g.y === ys[0]).sort((a, b) => a.x - b.x);
    return { width: row0.at(-1).x - row0[0].x, ys, row0Text: row0.map((g) => g.text).join(""), count: glyphs.length };
  };
  // 보통 크기 모드 글꼴은 -4 와 -3 이 구별되고, 도트 글꼴은 외곽선 닿음 방지로 -3 에서 멈춰요
  const n4 = sampleOf({ font: "notosans", letterSpacing: -4, lineHeight: 39 });
  const n3 = sampleOf({ font: "notosans", letterSpacing: -3, lineHeight: 39 });
  const n2 = sampleOf({ font: "notosans", letterSpacing: -2, lineHeight: 39 });
  const p4 = sampleOf({ font: "pixel", letterSpacing: -4, lineHeight: 39 });
  const p3 = sampleOf({ font: "pixel", letterSpacing: -3, lineHeight: 39 });
  const p2 = sampleOf({ font: "pixel", letterSpacing: -2, lineHeight: 39 });
  assert.ok(n4.width < n3.width && n3.width < n2.width, `보통 글꼴 -4(${n4.width}) < -3(${n3.width}) < -2(${n2.width})`);
  assert.ok(p4.width === p3.width && p3.width < p2.width, `도트 -4(${p4.width})==-3(${p3.width}) < -2(${p2.width})`);
  // 꼴 스킨의 자체 글꼴(notosanshd)은 게임처럼 음수 자간을 절반 환산해요(-4 -> -2)
  const faceIdx = { v: 2, eyes: {}, skin: {}, audio: null, have: ["shape_realda", "fonts/notosanshd"] };
  const shapeM4 = sampleOf({ shape: "realda", font: "pixel", letterSpacing: -4, lineHeight: 39 }, { index: faceIdx });
  const shapeM2 = sampleOf({ shape: "realda", font: "pixel", letterSpacing: -2, lineHeight: 39 }, { index: faceIdx });
  assert.strictEqual(shapeM4.width, n2.width, "꼴 자체 글꼴 -4 미리보기가 게임 환산(-2)과 일치해야 해요");
  assert.ok(shapeM4.width < shapeM2.width, "꼴 자체 글꼴 -4 와 -2 가 구별돼야 해요");

  // 자간 +8 자동 줄바꿈이 일어나도 maxLines=2 를 유지해 줄 간격 60 이 멈추지 않아요
  const g32 = sampleOf({ letterSpacing: 0, lineHeight: 32 });
  const g60 = sampleOf({ letterSpacing: 0, lineHeight: 60 });
  const wide60 = sampleOf({ letterSpacing: 8, lineHeight: 60 });
  assert.strictEqual(g32.ys[1] - g32.ys[0], 32);
  assert.strictEqual(g60.ys[1] - g60.ys[0], 60, "줄 간격 60 이 클램프 없이 그대로 보여야 해요");
  assert.ok(wide60.row0Text.length < g60.row0Text.length, `자간 +8 에서 첫 줄이 자동 줄바꿈돼야 해요: ${wide60.row0Text} vs ${g60.row0Text}`);
  assert.strictEqual(wide60.ys.length, 2, "글자 탭 견본은 2줄 고정이어야 해요");
  assert.strictEqual(wide60.ys[1] - wide60.ys[0], 60, "자간을 넓혀도 줄 간격 60 미리보기가 35 로 눌리지 않아야 해요");
};

tests["재시작·재료 안내 복원 · 미리보기 예외 격리 · 슬라이더 손잡이 대비 · 시연 비반복 · 화면 탭 라벨"] = () => {
  // 1) 굵기 · 크기 변경 시 재시작 필요, 재료 없는 편의 항목에 재료 필요 표시
  const ctx1 = stage({}, { index: { v: 2, eyes: {}, skin: {}, audio: null, have: [] }, disk: [] });
  ctx1.tick();
  const ui1 = openTab(ctx1, "글자");
  assert.ok(ui1.texts().filter((t) => t === "재시작").length >= 3, "글꼴 · 굵기 · 크기에 재시작 안내가 있어야 해요");
  ui1.pick("굵기", "굵게").press("적용");
  assert.ok(ui1.texts().includes("재시작 필요"), "굵기만 바꿔도 재시작 필요가 나와야 해요");
  ui1.press("편의");
  assert.ok(ui1.texts().filter((t) => t === "재료 필요").length >= 2, "재료 없는 눈알 · 소리에 재료 필요가 나와야 해요");
  noErrors(ctx1);

  // 2) 미리보기에서 예외가 나도 옵션 줄과 적용 단추가 유지돼요
  const ctx2 = stage({}, {
    engine(c) {
      const OrigOText = c.OText;
      c.OText = function (t, b, s) {
        if (String(t) === "서봉 편집장·풍") throw new Error("미리보기 고장 시험");
        OrigOText.apply(this, arguments);
      };
      c.OText.prototype = OrigOText.prototype;
    },
  });
  const ui2 = openTab(ctx2, "스킨");
  assert.ok(ui2.btn("공주풍") && ui2.btn("적용"), "미리보기 오류 때도 옵션과 적용 단추가 남아야 해요");
  ui2.press("공주풍").press("적용");
  assert.strictEqual(stored(ctx2).theme, "princess");
  assert.ok(ctx2.__TOUQI_MODS__.getStatus().errors.some((e) => e.startsWith("preview:")));

  // 3) 슬라이더 손잡이 색이 mainIcon 이고, 자간 · 줄 간격 막대 판정이 안 겹쳐요
  const ctx3 = stage(save({ modalHue: "jusa", modalTone: "night" }));
  const ui3 = openTab(ctx3, "글자");
  const knobs = ui3.sys._touqiModal.childList.filter((c) => c._kind === "graphic" && c.rect && c.rect[2] === 8 && c.rect[3] === 14);
  assert.strictEqual(knobs.length, 2);
  // jusa night mainIcon = #ec8676 -> [236, 134, 118]
  knobs.forEach((k) => assert.deepStrictEqual([k.color.r, k.color.g, k.color.b], [236, 134, 118]));
  const lineKnob = knobs.sort((a, b) => a.rect[1] - b.rect[1])[1];
  const lineTopY = lineKnob.rect[1] - 7; // 줄 간격 막대 맨 위 경계
  ctx3.drag(ui3, [[lineKnob.rect[0] + 40, lineTopY], [lineKnob.rect[0] + 60, lineTopY]]);
  assert.strictEqual(draftOf(ui3).letterSpacing, 0, "줄 간격 막대 맨 위를 눌러도 자간이 잡히면 안 돼요");
  assert.ok(draftOf(ui3).lineHeight > 39, "줄 간격이 바뀌어야 해요");

  // 4) 소탭 스와이프 전환 시 흔들림 시연이 되풀이되지 않아요
  const ctx4 = stage({}, { all: true });
  const ui4 = openTab(ctx4, "색·효과").pick("화면 흔들림", "원작");
  // 스와이프로 밝기·색조 갔다가 다시 공포·속도로 복귀
  ctx4.drag(ui4, [[700, 440], [300, 440]]);
  ctx4.tick();
  ctx4.drag(ui4, [[300, 440], [700, 440]]);
  ctx4.tick();
  const snap = ui4.sys._touqiModal.childList.filter((c) => c.text && c.text.includes("흔들림:")).map((c) => c.x);
  ctx4.tick(5);
  const after = ui4.sys._touqiModal.childList.filter((c) => c.text && c.text.includes("흔들림:")).map((c) => c.x);
  assert.deepStrictEqual(after, snap, "소탭 스와이프 뒤 흔들림 시연이 다시 돌면 안 돼요");

  // 5) 화면 탭 jusa/jijeon/ikki 라벨에 undefined 없음 + 부위 맞추기 문구 + 모든 ready 키가 자기 탭에 존재
  const ctx5 = stage(save({ partDialog: "jusa", partName: "jijeon", partMenu: "ikki", partChoice: "jusa" }));
  const ui5 = openTab(ctx5, "화면");
  assert.ok(!ui5.texts().some((t) => String(t).includes("undefined")), ui5.texts().join("|"));
  assert.ok(ui5.texts().some((t) => t.includes("주사")) && ui5.texts().some((t) => t.includes("지전 금빛")));
  ui5.press("네 부위 모두 스킨 따라로 맞추기");
  assert.ok(ui5.texts().some((t) => t.includes("적용을 눌러야 먹어요")), ui5.texts().join("|"));
  const byTab = {};
  for (const t of ctx5.__TOUQI_MODS__.schema.tabs) {
    ui5.press(t.label);
    const seen = new Set(ui5.texts());
    if (t.id === "effect") {
      ui5.press("밝기·색조");
      ui5.texts().forEach((s) => seen.add(s));
      ui5.press("공포·속도");
    }
    byTab[t.id] = seen;
  }
  for (const opt of ctx5.__TOUQI_MODS__.schema.options) {
    if (opt.ready === false || opt.type === "parts") continue;
    assert.ok(byTab[opt.tab].has(opt.label), `${opt.tab} 탭에 ${opt.key}(${opt.label}) 가 빠져 있어요`);
  }
  noErrors(ctx5);
};

tests["안 B 색·효과 & 편의 탭 실시간 미리보기: 흔들림 · 페이드 · 움직임 정지 · QTE · [신중] · 퍼즐 · 눈알 · 소리"] = () => {
  const ctx = stage({}, { all: true });
  const ui = openTab(ctx, "색·효과");
  // 흔들림 시연 0.5초(30프레임) + 움직임 줄이기 즉시 정지
  ui.pick("화면 흔들림", "부드럽게");
  ctx.tick(3);
  assert.ok(ui.texts().some((t) => t.includes("흔들림: 부드럽게")));
  ui.pick("움직임 줄이기", "켜짐");
  assert.ok(ui.texts().includes("움직임 정지됨"));
  // 메뉴 나타나기 페이드인 시연
  ui.pick("메뉴 나타나기", "천천히");
  ctx.tick(5);
  assert.ok(ui.texts().some((t) => t.includes("천천히(450ms)")));
  // 밝기·색조 소탭 전환 후 번쩍임 옅게
  ui.press("밝기·색조");
  assert.ok(ui.texts().includes("번쩍임 옅게") && ui.texts().includes("배경 채도 줄이기"));

  // 편의 탭 5항목 실시간 미리보기
  ui.press("편의");
  assert.ok(!ui.texts().includes("[신중]"));
  assert.ok(ui.texts().includes("5 / 5") && ui.texts().includes("원작 재생"));
  ui.pick("제한 시간", "무제한").pick("위험한 선택지 [신중]", "켜짐").pick("퍼즐 여유 (5회→9회)", "켜짐").pick("무서운 소리", "공포음 무음");
  assert.ok(ui.texts().some((t) => t.includes("무제한")), ui.texts().join("|"));
  assert.ok(ui.texts().includes("[신중]"), "위험한 선택지 [신중] 배지가 즉시 보여야 해요");
  assert.ok(ui.texts().includes("9 / 9") && ui.texts().includes("+4회 여유"));
  assert.ok(ui.texts().includes("공포음 무음"));
  noErrors(ctx);
};

// 파이썬 쪽 검사와 한 값도 다르지 않아야 해요
if (process.env.SETTINGS_CASES) {
  const ctx = buildHarness({}, []);
  const cases = JSON.parse(fs.readFileSync(process.env.SETTINGS_CASES, "utf8"));
  fs.writeFileSync(process.env.SETTINGS_CASES + ".js.json", JSON.stringify(cases.map((c) => ctx.__TOUQI_MODS__.normalizeCfg(c))));
}

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try {
    fn();
  } catch (err) {
    failed += 1;
    console.error(`[FAIL] ${name}\n${err.stack}\n`);
  }
}
if (failed) process.exit(1);
console.log(JSON.stringify({ ok: true, tests: Object.keys(tests).length }));
