"use strict";
// 설정값 · `[모드 설정]` 창 · 켜지다 멈추는 고장 막기. 부르는 쪽은 test_settings.py 예요
const assert = require("assert");
const fs = require("fs");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");

const CFG = "touqi_mod_cfg";
const BOOT = "touqi_mod_boot";
const stored = (ctx, key = CFG) => JSON.parse(ctx.__storage[key]);
const save = (obj) => ({ [CFG]: typeof obj === "string" ? obj : JSON.stringify(obj) });
const NEXT_SKIN = "meok"; // 「원작 그대로」에서 오른쪽으로 한 칸
const SHORT = { textOutline: "외곽선", textShadow: "그림자" }; // 한 줄에 나란히 두어 짧게 적어요
const tests = {};

tests["탭 다섯이 나오고, 고르기만 해서는 게임도 저장본도 안 바뀌어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const ui = openTab(ctx);
  assert.strictEqual(ui.sys._touqiModal.element.zIndex, 6200);
  assert.strictEqual(ui.sys._touqiModal.block, true);
  for (const label of ["스킨", "글자", "화면", "색·효과", "편의"]) ui.press(label);
  ui.press("글자").press("연분홍").press("닫기");
  assert.ok(ui.sys._touqiModal && ui.texts().some((t) => t.includes("적용하지 않고 닫아요")));
  ui.press("닫기");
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
  const ui = openTab(ctx, "스킨").press("두칠 테마 스킨").press("편의").pick("눈알을 스킨 색으로", "켜짐").pick("제한 시간", "3배").press("적용");
  assert.deepStrictEqual([stored(ctx).shape, stored(ctx).theme], ["maedan", "meok"]);
  assert.strictEqual(stored(ctx).qteMult, 3);
  assert.strictEqual(stored(ctx).v, 3);
  assert.strictEqual(pic.imageUrl, "Asset/mod/eyes_meok/34b180a1337d_e451eb37.png");
  assert.strictEqual(cm.bg.imageUrl, "Asset/mod/skin_meok/skin_dialog.png");
  assert.strictEqual(ui.sys.bg.imageUrl, "Asset/mod/skin_meok/skin_setting.png");
  const again = buildHarness(ctx.__storage, FULL_DISK);
  assert.deepStrictEqual(plain(again.__TOUQI_MODS__.getCfg()), stored(ctx));
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["이 탭 초기화는 이 탭만 저장하고, 다른 탭에서 고르다 만 것은 저장하지 않아요"] = () => {
  const ctx = buildHarness(save({ textColor: "mint", replaceEyes: true, 새항목: 7 }), FULL_DISK);
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("편의").press("이 탭 초기화");
  assert.strictEqual(stored(ctx).replaceEyes, true, "첫 누름에서는 저장하지 않아요");
  assert.strictEqual(ui.sys._touqiModalDraft.replaceEyes, true);
  ui.press("이 탭 초기화");
  assert.strictEqual(stored(ctx).replaceEyes, false);
  assert.strictEqual(stored(ctx).textColor, "mint", "고르다 만 햇살이 저장되면 안 돼요");
  assert.strictEqual(ui.sys._touqiModalDraft.textColor, "warm", "고르던 것은 창에 남아요");
  assert.strictEqual(stored(ctx).새항목, 7);
};

tests["전체 초기화는 한 번 더 물어보고, 내 판과 모르는 이름은 남겨요"] = () => {
  const looks = { 1: { textColor: "pink" } };
  const ctx = buildHarness(save({ textColor: "mint", replaceEyes: true, looks, 새항목: [1] }), FULL_DISK);
  const ui = openTab(ctx).press("전체 초기화");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "mint");
  ui.press("스킨").press("전체 초기화"); // 다른 단추를 누르면 물음이 풀려요
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "mint");
  ui.press("한 번 더 누르면 초기화");
  const s = stored(ctx);
  assert.strictEqual(s.theme, "original");
  assert.strictEqual(s.replaceEyes, false);
  assert.deepStrictEqual(s.looks, looks);
  assert.deepStrictEqual(s.새항목, [1]);
};

tests["모드 잠깐 끄기는 고른 값을 두고 화면만 원작으로 돌려요"] = () => {
  const ctx = buildHarness(save({ theme: "meok", replaceEyes: true }), FULL_DISK);
  openTab(ctx, "스킨").pick("모드", "잠깐 끄기").press("적용");
  assert.strictEqual(stored(ctx).theme, "meok");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
  openTab(ctx, "스킨").pick("모드", "쓰기").press("적용");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "Asset/mod/skin_meok/skin_setting.png");
};

tests["다시 켜면 적용: 켤 때 먹은 값과 다를 때만 알려요(잠깐 끄기까지 셈해요)"] = () => {
  const ctx = buildHarness(save({ font: "jua" }), FULL_DISK);
  const m = ctx.__TOUQI_MODS__;
  // 지금은 다시 켜야 하는 항목이 없어요. 새로 생길 때를 위해 글꼴을 그런 항목으로 바꿔 놓고 봐요
  assert.ok(m.schema.options.every((o) => o.apply !== "restart"));
  const slow = (c) => { c.__TOUQI_MODS__.schema.options.find((o) => o.key === "font").apply = "restart"; };
  slow(ctx);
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
  slow(off);
  off.oaudio.update();
  assert.deepStrictEqual(plain(off.__TOUQI_MODS__.getStatus().restart), []);
  off.__TOUQI_MODS__.setCfg({ font: "jua" });
  assert.deepStrictEqual(plain(off.__TOUQI_MODS__.getStatus().restart), ["font"]);
};

tests["옛 저장본: 공포 완화 하나를 셋으로 옮기고, 새 이름이 있으면 새 것을 써요"] = () => {
  const read = (o) => plain(buildHarness(save(o), []).__TOUQI_MODS__.getCfg());
  const a = read({ textColor: "mint", horrorCalm: "zero", textOutline: true, qteMult: "2" });
  assert.deepStrictEqual([a.textColor, a.flashCalm, a.shakeCalm, a.effectCalm, a.horrorCalm], ["mint", "zero", "zero", "zero", "zero"]);
  assert.deepStrictEqual([a.textOutline, a.qteMult], ["standard", 2]);
  const b = read({ horrorCalm: "zero", flashCalm: "off" });
  assert.deepStrictEqual([b.flashCalm, b.shakeCalm, b.horrorCalm], ["off", "zero", "soft"]);
};

tests["망가진 저장본이어도 처음 값으로 켜져요"] = () => {
  for (const bad of ["null", "[]", "{", "\"글\"", "[{\"theme\":\"princess\"}]", "3"]) {
    const ctx = buildHarness(save(bad), []);
    assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original", bad);
    ctx.__TOUQI_MODS__.setCfg({ textColor: "mint" });
    assert.strictEqual(stored(ctx).textColor, "mint");
  }
};

tests["저장소가 늦게 답해도 값이 먹고, 저장이 안 되면 알려요"] = () => {
  const ctx = buildHarness(save({ textColor: "pink", font: "jua" }), FULL_DISK, null, { asyncStorage: true });
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original");
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "pink");
  assert.strictEqual(stored(ctx, BOOT).n, 1);
  ctx.oaudio.update();
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().restart), []);
  const broken = buildHarness({}, FULL_DISK, null, { brokenSave: true });
  const ui = openTab(broken, "글자").press("연분홍").press("적용");
  assert.ok(ui.texts().some((t) => t.includes("저장하지 못했어요")));
  assert.strictEqual(broken.__TOUQI_MODS__.getActiveCfg().textColor, "pink");
};

tests["두 번 잇달아 켜지다 멈추면 세 번째는 모드를 쉬게 하고, 적용을 누르면 풀려요"] = () => {
  const disk = FULL_DISK;
  let store = save({ textColor: "pink" });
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
    assert.strictEqual(c.__TOUQI_MODS__.getCfg().textColor, "pink");
    for (let t = 0; t < 200; t++) c.oaudio.update();
  }
  const ctx = boot();
  const ui = openTab(ctx);
  assert.ok(ui.texts().some((t) => t.includes("쉬게 했어요")));
  ui.press("적용");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().textColor, "pink");
  assert.strictEqual(boot().__TOUQI_MODS__.getStatus().safeMode, false);
};

tests["제대로 켜지면 세던 숫자를 0 으로 돌리고, 아무것도 안 고른 사람은 세지 않아요"] = () => {
  const ctx = buildHarness(save({ textColor: "pink" }), FULL_DISK);
  for (let t = 0; t < 90; t++) ctx.oaudio.update();
  assert.strictEqual(stored(ctx, BOOT).n, 0);
  const clean = buildHarness({}, []);
  for (let t = 0; t < 100; t++) clean.oaudio.update();
  assert.deepStrictEqual(Object.keys(clean.__storage), []);
};

tests["이상한 숫자나 다른 판의 숫자로는 모드가 꺼지지 않아요"] = () => {
  const v = buildHarness({}, []).__TOUQI_MODS__.version;
  for (const raw of [{ n: "2", v }, { n: null, v }, { n: 2.5, v }, { n: 9, v: "옛판" }, 7, "{"]) {
    const ctx = buildHarness({ ...save({ textColor: "pink" }), [BOOT]: typeof raw === "string" ? raw : JSON.stringify(raw) }, FULL_DISK);
    assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, false, JSON.stringify(raw));
  }
};

tests["재료가 없는 것은 못 고르지만, 이미 고른 값은 지우지 않아요"] = () => {
  const index = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
  const ctx = buildHarness(save({ font: "jua" }), [], index);
  const ui = openTab(ctx, "글자").press("고운돋움");
  assert.strictEqual(ui.sys._touqiModalDraft.font, "jua");
  assert.ok(ui.texts().some((t) => t.includes("모드-설정.bat")));
  ui.press("적용");
  assert.strictEqual(stored(ctx).font, "jua");
  ui.press("도트").press("적용");
  assert.strictEqual(stored(ctx).font, "pixel");
};

tests["없앤 꾸미기: 옛 저장본에 있으면 버리고, 적용할 때 파일에서도 빠져요"] = () => {
  const gone = { ribbon: true, cuteParticles: "sparkle", cheekBlush: true, emotionStickers: true, miniMascot: "cat", speakerSymbol: true,
    modalHue: "jusa", modalTone: "day", mine1: { dialog: "night" }, mine2: {}, mine3: null, partDialog: "night", partName: "jusa", partMenu: "auto", partChoice: "mine1" };
  const ctx = buildHarness(save({ ...gone, textColor: "mint", cuteAudio: "cute", 새항목: 7 }), FULL_DISK);
  assert.deepStrictEqual(Object.keys(gone).sort(), plain(ctx.__TOUQI_MODS__.schema.retired).sort());
  const ui = openTab(ctx, "편의");
  assert.ok(!ui.texts().some((t) => /리본|스티커|마스코트|귀염|벚꽃|하트/.test(t)), ui.texts().join("|"));
  ui.pick("제한 시간", "2배").press("적용");
  const s = stored(ctx);
  for (const k of Object.keys(gone)) assert.ok(!(k in s), k);
  assert.deepStrictEqual([s.textColor, s.cuteAudio, s.qteMult, s.새항목], ["mint", "mute_horror", 2, 7]);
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

function guardedStage(extra = {}) {
  const v = buildHarness({}, []).__TOUQI_MODS__.version;
  return stage({ ...save({ textColor: "cool", font: "jua", desat: 20 }), [BOOT]: JSON.stringify({ n: 2, v }) }, extra);
}

// ---- 「두칠 테마 스킨」 창 -----------------------------------------------------------
const STRIP_FILES = [...new Set(fs.readFileSync(process.env.ENGINE_HARNESS_RUNTIME, "utf8").match(/"[a-z0-9-]+\.png"/g).map((f) => f.slice(1, -1)))];
const STRIP_DISK = [...FULL_DISK, ...require("../ingame/palettes.json").palettes.flatMap((p) => STRIP_FILES.map((f) => `Asset/mod/shape_maedan/${p.id}/${f}`))];
const STRIP_INDEX = { v: 2, eyes: {}, skin: {}, audio: null, have: ["shape_maedan", "skin_meok", "skin_meok", "fonts/notoserifhd"] };
const THANKS_WORDS = "디자인 허락해 준 두칠 테마 깡에게 정말 고마워!!! 깡싸에 두칠붐 와라!";
const THANKS_LINKS = ["https://kkangtong.xyz/posts/183981", "https://kkangtong.xyz/posts/183837"];
const stripStage = (cfg) => {
  const opened = [];
  const ctx = stage(save({ shape: "maedan", theme: "meok", ...cfg }), { disk: STRIP_DISK, index: STRIP_INDEX, engine(c) { c.SAL_openWebView = (url) => opened.push(url); c.SAL_setElementScale = () => {}; } });
  return Object.assign(ctx, { opened });
};

tests["스킨 창: 다섯 탭의 모든 조각이 화면 안에 있고, 글자는 15 아래로 안 내려가고, 누르는 자리가 안 겹쳐요"] = () => {
  const ctx = stripStage();
  const ui = openTab(ctx);
  const check = (name) => {
    const pads = [];
    for (const c of ui.sys._touqiModal.childList) {
      const [x, y, w, h] = c.rect || [c.x, c.y, c.width || 0, c.height || 0];
      assert.ok(x >= 0 && y >= 0 && x + w <= 960.5 && y + h <= 540.5, `${name}: ${c._touqiLabel || c.text || "도형"} ${[x, y, w, h]}`);
      if (c.text && c.size) assert.ok(c.size >= 15, `${name}: ${c.text} ${c.size}`);
      if (c._touqiLabel) pads.push([c._touqiLabel, x, y, w, h]);
    }
    pads.forEach((a, i) => pads.slice(i + 1).forEach((b) => {
      const over = Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]) > 1 && Math.min(a[2] + a[4], b[2] + b[4]) - Math.max(a[2], b[2]) > 1;
      assert.ok(!over || a[0].split(":")[0] === b[0].split(":")[0] && b[0].endsWith(":list"), `${name}: ${a} / ${b}`);
    }));
    assert.ok(pads.length > 9, `${name}: 누르는 자리가 ${pads.length}개뿐이에요`);
    noErrors(ctx);
  };
  for (const id of ["skin", "text", "screen", "effect", "ease"]) { ui.press("tab:" + id); check(id); }
  ui.press("tab:effect").press("subtab:tone"); check("밝기");
  ui.press("tab:text").press("letters:1"); check("글자 배치");
  ui.press("dialogAlign:right").press("letters:2"); check("글자 먹선");
  ui.press("edgeTint:indigo").press("shadowTint:wine").press("letters:0"); check("글자 기본");
  assert.deepStrictEqual([draftOf(ui).dialogAlign, draftOf(ui).edgeTint, draftOf(ui).shadowTint], ["right", "indigo", "wine"]);
  ui.press("tab:text").press("font"); check("글꼴 목록");
  ui.press("listBack");
};

tests["스킨 창: 고마움 글이 한 글자도 안 바뀌고, 두 주소가 보이고, 누르면 그 주소만 열려요"] = () => {
  let ctx, ui;
  for (const cfg of [{ font: "pixel", fontSize: "large", letterSpacing: 10, textWide: 110, lineHeight: 60 }, {}]) { // 한패를 다시 깔아 조선굴림이 빠졌거나 글자를 크게 잡아도 두 줄이에요
    ctx = stripStage(cfg);
    ui = openTab(ctx).press("tab:skin");
    const lines = ui.sys._touqiModal.childList.filter((c) => c.text && THANKS_WORDS.includes(c.text) && c.y > 420);
    assert.strictEqual(lines.map((c) => c.text).join(" "), THANKS_WORDS);
    for (const c of lines) assert.ok(c.y + c.size * 1.3 <= 506, `주소와 겹쳐요: ${c.text} ${c.y} ${c.size}`);
  }
  const deep = (c) => [c && c.text, ...((c && c.childList) || []).flatMap(deep)].filter(Boolean);
  const words = ui.sys._touqiModal.childList.flatMap(deep);
  for (const url of THANKS_LINKS) assert.ok(words.includes(url.replace("https://", "")), url);
  ui.press("thanks:0").press("thanks:1");
  assert.deepStrictEqual(ctx.opened, THANKS_LINKS);
  noErrors(ctx);
};

tests["스킨은 켜고 끄기 하나예요: 어느 창에서 바꿔도 모양과 색이 한 벌로 움직여요"] = () => {
  const both = (ui) => [draftOf(ui).shape, draftOf(ui).theme];
  const off = stage({}, { disk: STRIP_DISK, index: STRIP_INDEX, engine(c) { c.SAL_setElementScale = () => {}; } });
  let ui = openTab(off, "스킨");
  assert.deepStrictEqual(both(ui), ["original", "original"], "처음 설치는 원작이에요");
  assert.deepStrictEqual(both(ui.press("두칠 테마 스킨")), ["maedan", "meok"]);
  noErrors(off);
  const on = stripStage();
  ui = openTab(on).press("tab:skin");
  assert.deepStrictEqual(both(ui.press("shape:original")), ["original", "original"]);
  noErrors(on);
};

tests["옛 저장본: 없앤 꼴 · 색 스킨은 두칠 테마 스킨으로, 원작은 원작으로 읽어요"] = () => {
  const read = (o) => { const ctx = buildHarness(save(o), FULL_DISK); const c = ctx.__TOUQI_MODS__.getCfg(); noErrors(ctx); return [c.shape, c.theme]; };
  const on = ["maedan", "meok"], off = ["original", "original"];
  for (const shape of ["realga", "realna", "realda", "sample"]) for (const theme of ["original", "jijeon"]) assert.deepStrictEqual(read({ v: 2, shape, theme }), on, shape);
  for (const theme of ["jusa", "jijeon", "ikki", "eyeease", "night", "cheonji", "princess", "daylight", "pastel", "mine1"]) assert.deepStrictEqual(read({ v: 2, theme }), on, theme);
  for (const cfg of [{}, { v: 2 }, { v: 2, shape: "original", theme: "original" }, { v: 2, theme: "dark" }, { v: 3, shape: "original", theme: "meok" }, { theme: "모르는 이름" }]) assert.deepStrictEqual(read(cfg), off, JSON.stringify(cfg));
};

tests["글꼴 옛 저장본: 처음 값이던 도트는 「스킨 따라」로, 직접 고른 글꼴은 그대로 읽어요"] = () => {
  const read = (o) => buildHarness(save(o), FULL_DISK).__TOUQI_MODS__.getCfg().font;
  assert.deepStrictEqual([read({}), read({ v: 2, font: "pixel" }), read({ v: 2, font: "jua" }), read({ v: 3, font: "pixel" }), read({ v: 3, font: "없는것" })], ["auto", "auto", "jua", "pixel", "auto"]);
};
tests["스킨 창: 적용 · 되돌리기 · 내 판 · 키보드가 옛 창과 똑같이 먹어요"] = () => {
  const ctx = stripStage();
  const ui = openTab(ctx).press("tab:effect").press("shakeCalm:zero").press("apply");
  assert.strictEqual(stored(ctx).shakeCalm, "zero");
  ui.press("tab:skin").press("look1:save");
  assert.ok(stored(ctx).looks);
  ui.press("tab:effect").press("resetTab");
  assert.strictEqual(stored(ctx).shakeCalm, "zero", "한 번 더 물어요");
  ui.press("resetTab");
  assert.strictEqual(stored(ctx).shakeCalm, "off");
  ui.press("shakeCalm:soft");
  ctx.tap("esc");
  assert.ok(ui.sys._touqiModal, "고르던 것이 있으면 한 번 더 물어요");
  ctx.tap("esc");
  assert.ok(!ui.sys._touqiModal);
  noErrors(ctx);
};

tests["같이 온 패드 닫기와 열기는 단추 순서에 관계없이 한 번만 처리해요"] = () => {
  for (const pair of [{ RIGHT_BUMPER: true, B: true }, { B: true, RIGHT_BUMPER: true }]) {
    const ctx = stage();
    const ui = openTab(ctx, "스킨");
    ctx.pad(pair);
    assert.ok(!ui.sys._touqiModal);
    ctx.pad({ B: false, RIGHT_BUMPER: false });
    ctx.pad(pair);
    assert.ok(ui.sys._touqiModal);
    ui.press("닫기");
    ctx.pad({ B: true, RIGHT_BUMPER: false });
    assert.strictEqual(ctx.__passed.at(-1).joysticks[0].B, false, "열면서 받은 닫기가 게임으로 새지 않아요");
    noErrors(ctx);
  }
};

tests["방향키로 자리를 옮기면 닫기나 초기화를 다시 확인해요"] = () => {
  const ctx = stage(save({ textColor: "cool" }));
  const ui = openTab(ctx, "글자").press("연분홍");
  ctx.tap("esc").tap("down").tap("esc");
  assert.ok(ui.sys._touqiModal);
  ui.press("스킨");
  for (let n = 0; n < 10; n++) ctx.tap("down");
  ctx.tap("enter");
  assert.ok(ui.btn("한 번 더 누르면 초기화"));
  ctx.tap("up");
  assert.ok(!ui.btn("한 번 더 누르면 초기화"));
  ctx.tap("down").tap("enter");
  assert.strictEqual(stored(ctx).textColor, "cool");
  noErrors(ctx);
};

tests["축 정보가 없는 단추만 와도 중립 신호를 안 보내는 패드의 새 기울임을 받아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "스킨");
  const focusY = () => {
    const all = ui.sys._touqiModal.childList;
    const hit = all.find((node, i) => {
      const ring = all[i - 2]?.rect;
      return node._touqiLabel && ring && ring[0] === node.x - 3 && ring[1] === node.y - 3 && ring[2] === node.width + 6;
    });
    return hit?.y;
  };
  ctx.pad({ RIGHT_BUMPER: true });
  ctx.pad({ AXIS_LEFT_Y: 0.9 });
  const first = focusY();
  ctx.tick(15);
  ctx.pad({ AXIS_LEFT_Y: 0.9 });
  assert.ok(focusY() > first);
  noErrors(ctx);
};

tests["보호 중에는 탭과 전체 초기화 모두 다른 설정을 다시 켜지 않아요"] = () => {
  for (const all of [false, true]) {
    const ctx = guardedStage();
    const ui = openTab(ctx, "스킨");
    if (all) ui.press("전체 초기화").press("한 번 더 누르면 초기화");
    else ui.press("이 탭 초기화").press("이 탭 초기화");
    ctx.tick(190);
    const api = ctx.__TOUQI_MODS__;
    assert.strictEqual(api.getStatus().safeMode, true);
    assert.strictEqual(stored(ctx, BOOT).n, 2);
    assert.strictEqual(api.getActiveCfg().font, "auto");
    assert.strictEqual(stored(ctx).theme, "original");
    assert.strictEqual(stored(ctx).font, all ? "auto" : "jua");
    ui.press("적용");
    assert.strictEqual(api.getStatus().safeMode, false);
    assert.strictEqual(stored(ctx, BOOT).n, 0);
    noErrors(ctx);
  }
};

tests["보호 중 저장에 실패하면 부팅 실패 횟수와 선택을 지켜요"] = () => {
  let reject = true;
  const ctx = guardedStage({ engine(c) {
    const write = c.SAL_setStorage;
    c.SAL_setStorage = (key, value) => key === CFG && reject ? false : write(key, value);
  } });
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
  ctx.tick(180);
  assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, true);
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
  assert.strictEqual(stored(ctx, BOOT).n, 2);
  assert.strictEqual(stored(ctx).textColor, "cool");
  assert.strictEqual(draftOf(ui).textColor, "warm");
  assert.ok(ui.texts().some((t) => t.includes("저장하지 못했어요")));
  reject = false;
  ui.press("적용");
  assert.strictEqual(stored(ctx).textColor, "warm");
  assert.strictEqual(stored(ctx, BOOT).n, 0);
  noErrors(ctx);
};

tests["보호 중 전체 초기화 뒤 다시 켜서 새 값을 직접 적용하면 이전 실패를 이어받지 않아요"] = () => {
  const first = guardedStage();
  openTab(first, "스킨").press("전체 초기화").press("한 번 더 누르면 초기화").press("닫기");
  assert.strictEqual(stored(first, BOOT).n, 2);
  const next = stage(first.__storage);
  assert.strictEqual(next.__TOUQI_MODS__.getActiveCfg().theme, "original");
  openTab(next, "글자").press("따뜻한 흰색").press("적용");
  assert.strictEqual(stored(next, BOOT).n, 1);
  next.tick(90);
  assert.strictEqual(stored(next, BOOT).n, 0);
  const last = stage(next.__storage);
  assert.strictEqual(last.__TOUQI_MODS__.getStatus().safeMode, false);
  assert.strictEqual(last.__TOUQI_MODS__.getActiveCfg().textColor, "warm");
};

tests["부팅 기록만 응답하지 않아도 재시도할 때 읽지 못했던 값은 보존해요"] = () => {
  const initial = { textColor: "cool", font: "jua", desat: 20, looks: { 2: { textColor: "mint" } }, 낯선항목: [4, 5] };
  const ctx = stage(save(initial), { asyncStorage: true });
  const ui = openTab(ctx, "글자").press("따뜻한 흰색");
  ctx.__late.shift()();
  const lateBoot = ctx.__late.shift();
  ctx.tick(305);
  assert.ok(ctx.__TOUQI_MODS__.getStatus().settingsReadFailed);
  ui.press("적용");
  while (ctx.__late.length) ctx.__late.shift()();
  ui.press("적용");
  lateBoot();
  const result = stored(ctx);
  assert.deepStrictEqual([result.textColor, result.font, result.desat, result.looks, result.낯선항목],
    ["warm", "jua", 20, initial.looks, initial.낯선항목]);
  noErrors(ctx);
};

tests["느린 저장소에서 두 번 연속 모드가 멈추면 세 번째에 보호해요"] = () => {
  let storage = save({ textColor: "cool" });
  for (let run = 1; run <= 3; run++) {
    const ctx = stage(storage, { asyncStorage: true });
    ctx.tick(110);
    while (ctx.__late.length) ctx.__late.shift()();
    storage = ctx.__storage;
    assert.strictEqual(stored(ctx, BOOT).n, Math.min(run, 2));
    assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, run === 3);
    assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().textColor, run === 3 ? "auto" : "cool");
    noErrors(ctx);
  }
};

tests["읽기 중 키보드·패드·휠로 다른 항목을 보면 적용 예약을 취소해요"] = () => {
  for (const action of [c => c.tap("tab"), c => c.tap("down"), c => c.pad({ RIGHT_BUMPER: true }),
    c => c.__wheels[0]({ wheelDelta: -120 }), c => c.__wheels[0]({ wheelDelta: 120 })]) {
    const initial = { textColor: "cool", font: "jua" };
    const ctx = stage(save(initial), { asyncStorage: true });
    const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("색·효과").press("적용");
    action(ctx);
    ctx.tick();
    assert.ok(!ui.texts().some((t) => t.includes("고른 값만 적용해요")));
    while (ctx.__late.length) ctx.__late.shift()();
    assert.deepStrictEqual(stored(ctx), initial);
    assert.strictEqual(draftOf(ui).textColor, "warm");
    ui.press("적용");
    assert.strictEqual(stored(ctx).textColor, "warm");
    noErrors(ctx);
  }
};

tests["패드 두 개가 한두 장면 어긋나도 미적용 닫기가 통과되지 않아요"] = () => {
  for (const frames of [1, 2]) {
    const ctx = stage();
    const ui = openTab(ctx, "글자").press("따뜻한 흰색");
    const send = (one, two) => ctx.OnKeyDown({ joysticks: [{ B: one }, { B: two }] });
    send(true, false);
    ctx.tick(frames);
    send(true, true);
    assert.ok(ui.sys._touqiModal);
    assert.strictEqual(draftOf(ui).textColor, "warm");
    send(false, false);
    send(true, false);
    assert.ok(!ui.sys._touqiModal);
    noErrors(ctx);
  }
};

tests["두 패드의 한 번 누른 선택으로 전체 초기화를 확정하지 않아요"] = () => {
  const ctx = stage(save({ textColor: "cool" }));
  const ui = openTab(ctx, "스킨");
  for (let i = 0; i < 10 && !ui.btn("한 번 더 누르면 초기화"); i++) {
    ctx.pad({ DPAD_DOWN: true });
    ctx.pad({ DPAD_DOWN: false });
  }
  const send = (one, two) => ctx.OnKeyDown({ joysticks: [{ A: one }, { A: two }] });
  send(true, false);
  assert.ok(ui.btn("한 번 더 누르면 초기화"));
  ctx.tick(1);
  send(false, true);
  assert.strictEqual(stored(ctx).textColor, "cool");
  send(false, false);
  send(true, false);
  assert.strictEqual(stored(ctx).theme, "original");
  noErrors(ctx);
};

tests["저장소가 답하지 않아도 옛 값은 덮지 않고, 재시도 뒤 늦은 답변도 무시해요"] = () => {
  const initial = { textColor: "cool", font: "jua", extra: { n: 5 } };
  const ctx = stage(save(initial), { asyncStorage: true });
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
  const stale = ctx.__late.shift();
  ctx.tick(305);
  const api = ctx.__TOUQI_MODS__;
  assert.strictEqual(api.getStatus().settingsReadFailed, true);
  assert.strictEqual(api.applyCfg({ textColor: "mint" }), false);
  assert.deepStrictEqual(stored(ctx), initial);
  ui.press("적용");
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(api.getStatus().settingsReadFailed, false);
  assert.strictEqual(draftOf(ui).textColor, "warm");
  ui.press("적용");
  stale();
  assert.strictEqual(api.getCfg().textColor, "warm");
  assert.strictEqual(stored(ctx).font, "jua");
  assert.deepStrictEqual(stored(ctx).extra, { n: 5 });
  noErrors(ctx);
};

tests["이전 설정을 읽는 동안 초기값 자체를 고른 선택도 남아요"] = () => {
  const ctx = stage(save({ theme: "meok", desat: 20 }), { asyncStorage: true });
  openTab(ctx, "스킨").press("원작 그대로").press("적용");
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(stored(ctx).theme, "original");
  assert.strictEqual(stored(ctx).desat, 20);
  noErrors(ctx);
};

tests["설정 저장소 읽기가 실패해도 원본과 부팅 횟수를 덮지 않아요"] = () => {
  const old = { theme: "dark", font: "jua" };
  const ctx = stage(save(old), { engine(c) {
    c.SAL_getStorage = () => { throw new Error("읽기 실패"); };
  } });
  const ui = openTab(ctx, "글자").press("연분홍").press("적용").press("스킨");
  ui.pick("내 판 1", "지금 모습 담기");
  assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().settingsReadFailed, true);
  assert.deepStrictEqual(stored(ctx), old);
  assert.strictEqual(ctx.__storage[BOOT], undefined);
  noErrors(ctx);
};

tests["바깥에서 떼기만 들어온 키는 이미 확인된 누름 방향으로 구별해요"] = () => {
  for (const first of [1, 0]) {
    const ctx = stage();
    const sys = new ctx.SSystem(false);
    ctx.tv.scene = sys;
    ctx.tap("down", first);
    ctx.key("m", 1 - first);
    assert.ok(!sys._touqiModal);
    ctx.tap("m", first);
    assert.ok(sys._touqiModal);
    ctx.key("esc", 1 - first);
    assert.ok(sys._touqiModal);
    ctx.tap("esc", first);
    assert.ok(!sys._touqiModal);
    noErrors(ctx);
  }
};

// 실제 음원이나 스피커 대신 이름표·숫자만 있는 가짜 발음기를 써요.
function audioStage(options = {}) {
  const index = { v: 2, skin: {}, eyes: {}, audio: { hs: ["audio/se/scare"], hb: ["audio/bgs/scare"], im: ["audio/se/bump"] } };
  return stage(save({ cuteAudio: options.off ? "off" : "mute_horror" }), {
    index, disk: options.disk || [],
    engine(c) {
      c.__original = {};
      c.__audio = [];
      c.__stops = 0;
      c.fileListFato = (path) => "가짜:" + path.split("/").pop() + path.length;
      c.fileListFatoObj = (path) => (c.__original[path] ||= {
        name: path,
        url(n) { return "가짜" + n + ":" + this.name.split("/").pop() + path.length; }
      });
      if (options.lookup) c.fileListFatoObj = options.lookup;
      if (options.spy) {
        c.OAudio = function () {
          this.update = function () {};
          this.playSE = (...args) => c.__audio.push(["재생", ...args]);
          this.fadeSE = (...args) => {
            c.__audio.push(["점점", ...args]);
            this.playSE(args[0], args[1]);
            if (options.throwFade) throw new Error("가짜 효과 종료");
          };
          this.playBGS = (...args) => c.__audio.push(["배경", ...args]);
          this.fadeBGS = (...args) => {
            this.playBGS(args[0], args[1]);
            if (options.end === "throw") throw new Error("가짜 배경음 실패");
            return options.end !== "false";
          };
          this.stopBGS = () => { c.__stops++; };
        };
      }
    }
  });
}

tests["공포 배경음이 사라지는 도중에도 무음을 적용하고 이미 바뀐 다른 소리는 건드리지 않아요"] = () => {
  for (const [old, name, a, b, end, expected] of [
    ["rain", "scare", 80, 0, "ok", 1], ["rain", "scare", "0", "0", "ok", 0],
    ["scare", "rain", 60, 40, "throw", 0], ["scare", "rain", 60, 40, "false", 0],
    ["rain", "scare", 60, 40, "throw", 1], ["rain", "scare", 60, 40, "false", 1],
  ]) {
    const ctx = audioStage({ spy: true, off: true, end });
    const audio = ctx.oaudio;
    audio.playBGS("audio/bgs/" + old, 90);
    const start = () => audio.fadeBGS("audio/bgs/" + name, a, b, 10);
    if (end === "throw") assert.throws(start, /가짜 배경/);
    else start();
    ctx.__TOUQI_MODS__.applyCfg({ cuteAudio: "mute_horror" });
    assert.strictEqual(ctx.__stops, expected, [old, name, end].join("/"));
    noErrors(ctx);
  }
};

tests["무음 파일 주소가 글이면 글 그대로 넘기고 효과와 배경에 무음을 적용해요"] = () => {
  const ctx = audioStage({ disk: FULL_DISK, lookup: () => ({ url: "가짜 주소" }) });
  for (const part of ["se", "bgs"]) {
    const info = ctx.fileListFatoObj("audio/" + part + "/scare");
    assert.strictEqual(info.url, "Asset/mod/audio/silence.mp3");
    if (part === "se") ctx.oaudio.playSE(info.url, 80);
    else ctx.oaudio.playBGS(info.url, 80);
  }
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 0);
  assert.strictEqual(ctx.__logs.bgsPlays.at(-1).vol, 0);
};

tests["지연 주소 객체의 자료형과 함수·기록을 지키면서 충격음만 줄여요"] = () => {
  class Info {
    constructor() { this.times = 0; this.size = 24; }
    used() { return this.times; }
    url(id) { this.times++; return "가짜-" + id; }
  }
  const orig = new Info();
  const ctx = audioStage({ lookup: () => orig });
  const info = ctx.fileListFatoObj("audio/se/bump");
  assert.ok(info instanceof Info);
  const address = info.url(9);
  assert.strictEqual(info.used(), 1);
  assert.strictEqual(orig.used(), 1);
  assert.strictEqual(orig.url, Info.prototype.url);
  assert.strictEqual(info.size, 24);
  const copied = { ...info };
  assert.deepStrictEqual([copied.times, copied.size], [1, 24]);
  info.size = 35;
  assert.strictEqual(orig.size, 24);
  ctx.oaudio.playSE(address, 80);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 20);
};

tests["무음 파일이 없어도 공포음은 이름·주소·지연 주소에서 모두 0이고 충격음은 25%예요"] = () => {
  for (const disk of [[], FULL_DISK]) {
    const ctx = audioStage({ disk });
    const snd = ctx.oaudio;
    for (const [path, expected] of [["audio/se/scare", 0], ["audio/se/bump", 20], ["audio/se/click", 80]]) {
      for (const t of [path, ctx.fileListFato(path), ctx.fileListFatoObj(path).url(8)]) {
        snd.playSE(t, 80);
        assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, expected);
      }
    }
    const bg = "audio/bgs/scare";
    for (const t of [bg, ctx.fileListFato(bg), ctx.fileListFatoObj(bg).url(2)]) {
      snd.playBGS(t, 80);
      assert.strictEqual(ctx.__logs.bgsPlays.at(-1).vol, 0);
    }
    noErrors(ctx);
  }
};

tests["파일 정보의 원래 주소 함수와 부가 인자를 유지하며 해석한 충격음도 한 번만 줄여요"] = () => {
  const ctx = audioStage({ spy: true });
  const path = "audio/se/bump";
  const info = ctx.fileListFatoObj(path);
  const url = info.url(7);
  assert.strictEqual(ctx.__original[path].url(7), url);
  ctx.oaudio.fadeSE(url, 80, 40, 3, 27);
  assert.deepStrictEqual(ctx.__audio[0], ["점점", url, 20, 10, 3, 27]);
  assert.deepStrictEqual(ctx.__audio[1], ["재생", url, 20]);
  ctx.oaudio.playSE(url, 80, 4, 6);
  assert.deepStrictEqual(ctx.__audio[2], ["재생", url, 20, 4, 6]);
};

tests["페이드가 일반 재생을 부르거나 중간에 실패해도 충격음은 한 번만 줄여요"] = () => {
  const path = "audio/se/bump";
  const basic = audioStage();
  basic.oaudio.fadeSE(path, 80, 20, 10);
  assert.strictEqual(basic.__logs.sePlays.at(-1).vol, 20);
  const ctx = audioStage({ spy: true, throwFade: true });
  assert.throws(() => ctx.oaudio.fadeSE(path, 80, 40, 1), /가짜 효과/);
  ctx.oaudio.playSE(path, 80);
  assert.deepStrictEqual(ctx.__audio.map((row) => row[2]), [20, 20, 20]);
  ctx.__TOUQI_MODS__.applyCfg({ cuteAudio: "off" });
  ctx.oaudio.playSE(path, 80);
  assert.strictEqual(ctx.__audio.at(-1)[2], 80);
};

tests["재생 중인 공포 배경음만 멈추고 무음을 풀어도 임의로 다시 틀지 않아요"] = () => {
  for (const other of [true, false]) {
    const ctx = audioStage({ spy: true, off: true });
    const snd = ctx.oaudio;
    snd.playBGS("audio/bgs/scare", 80);
    if (other) snd.playBGS("audio/bgs/rain", 60);
    const n = ctx.__audio.length;
    const api = ctx.__TOUQI_MODS__;
    api.applyCfg({ cuteAudio: "mute_horror" });
    api.applyCfg({ cuteAudio: "mute_horror" });
    api.applyCfg({ cuteAudio: "off" });
    assert.strictEqual(ctx.__stops, other ? 0 : 1);
    assert.strictEqual(ctx.__audio.length, n);
    noErrors(ctx);
  }
};

tests["이미 멈춘 배경음이나 공포음이 아닌 비슷한 이름의 소리는 건드리지 않아요"] = () => {
  const ctx = audioStage({ spy: true, off: true });
  ctx.oaudio.playBGS("audio/bgs/scare", 60);
  ctx.oaudio.stopBGS();
  ctx.__TOUQI_MODS__.applyCfg({ cuteAudio: "mute_horror" });
  assert.strictEqual(ctx.__stops, 1);
  ctx.oaudio.playSE("audio/se/old-silence.mp3.test", 80);
  assert.strictEqual(ctx.__audio.at(-1)[2], 80);
};

tests["키보드·패드 원본은 자료형과 부가 정보, 나머지 인자를 보존해요"] = () => {
  for (const asText of [true, false]) {
    const calls = [];
    const ctx = stage({}, { engine(c) { c.OnKeyDown = (packet, tail) => calls.push({ packet, tail }); } });
    const send = (value) => ctx.OnKeyDown(asText ? JSON.stringify(value) : value, 17);
    const check = (value) => {
      const { packet, tail } = calls.at(-1);
      assert.strictEqual(typeof packet, asText ? "string" : "object");
      assert.strictEqual(tail, 17);
      assert.deepStrictEqual(asText ? JSON.parse(packet) : plain(packet), value);
    };
    const sticks = { stamp: 45, joysticks: [{ B: true, AXIS_RIGHT_X: 0.4 }] };
    send(sticks);
    check(sticks);
    send({ joysticks: [{ B: false }] });
    openTab(ctx, "스킨");
    send({ data: [{ key: 256, status: 1 }] });
    send({ data: [{ key: 256, status: 0 }, { key: 90, status: 1 }], stamp: 32 });
    check({ data: [{ key: 90, status: 1 }], stamp: 32 });
  }
};

tests["같은 누름과 자동 반복은 미적용 닫기 확인을 대신하지 않아요"] = () => {
  for (const first of [0, 1]) {
    const ctx = stage();
    const ui = openTab(ctx, "글자").press("따뜻한 흰색");
    ctx.key("esc", first);
    ctx.key("esc", first);
    ctx.key("esc", 2);
    assert.ok(ui.sys._touqiModal);
    ctx.key("esc", 1 - first);
    ctx.key("esc", 1 - first);
    assert.ok(ui.sys._touqiModal, "떼기만 한 번 더 와도 닫히면 안 돼요");
    ctx.tap("esc", first);
    assert.ok(!ui.sys._touqiModal);
  }
};

tests["한 묶음의 두 선택이나 두 패드로 확인을 통과하지 않아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "글자").press("따뜻한 흰색");
  ctx.OnKeyDown({ data: [{ key: "Escape", status: 1 }, { key: 256, status: 1 }] });
  assert.ok(ui.sys._touqiModal);
  ui.press("스킨");
  ctx.OnKeyDown({ joysticks: [{ B: true }, { B: true }] });
  assert.ok(ui.sys._touqiModal);
  assert.strictEqual(ctx.__storage[CFG], undefined);
};

tests["패드 소식이 한동안 끊겨도 계속 누르고 있는 단추가 닫기 확인을 대신하지 않아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "글자").press("연분홍");
  ctx.pad({ B: true });
  ctx.tick(120);
  ctx.pad({ B: true });
  assert.ok(ui.sys._touqiModal);
  ctx.pad({ B: false });
  ctx.pad({ B: true });
  assert.ok(!ui.sys._touqiModal);
  noErrors(ctx);
};

tests["닫기와 열기가 함께 오면 닫기만 해요. 패드에서 뗀 표시도 보존해요"] = () => {
  const keys = stage();
  const first = openTab(keys);
  keys.OnKeyDown({ data: [{ key: 256, status: 1 }, { key: 77, status: 1 }] });
  assert.ok(!first.sys._touqiModal);
  const pad = stage();
  const second = openTab(pad);
  pad.pad({ B: true, RIGHT_BUMPER: true });
  assert.ok(!second.sys._touqiModal);
  pad.pad({ B: true, RIGHT_BUMPER: true, other: 8 });
  assert.deepStrictEqual(plain(pad.__passed.at(-1).joysticks[0]), { B: false, RIGHT_BUMPER: false, other: 8 });
};

tests["문자 Q와 E도 탭을 바꾸고, 두 형식의 열기 실패는 게임 입력으로 돌려줘요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "스킨");
  for (const [key, tab] of [["e", "text"], ["Q", "skin"], ["E", "text"], ["q", "skin"]]) {
    for (const status of [1, 0]) ctx.OnKeyDown({ data: [{ key, status }] });
    assert.strictEqual(ui.sys._touqiModalTab, tab);
  }
  ui.press("닫기");
  ctx.SAL_mouseWheel = () => { throw new Error("가짜 설치 실패"); };
  ctx.tap("m");
  ctx.pad({ RIGHT_BUMPER: true });
  assert.strictEqual(ctx.__passed.length, 3);
  assert.strictEqual(ctx.__passed[2].joysticks[0].RIGHT_BUMPER, true);
};

tests["키보드와 패드가 함께 온 묶음의 패드도 처리해요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "스킨");
  ctx.OnKeyDown({ data: [], joysticks: [{ RIGHT_BUMPER: true }] });
  assert.strictEqual(ui.sys._touqiModalTab, "text");
  assert.deepStrictEqual(ctx.__passed, []);
};

tests["늦은 설정 읽기는 고르던 값만 합치고 아직 못 읽은 글꼴과 내 판을 지켜요"] = () => {
  const initial = { textColor: "cool", font: "jua", looks: { 1: { textColor: "mint" } }, 다음판: [2, 4] };
  for (const before of [true, false]) {
    const ctx = stage(save(initial), { asyncStorage: true });
    const ui = openTab(ctx, "글자").press("따뜻한 흰색");
    if (before) {
      ui.press("적용");
      assert.deepStrictEqual(stored(ctx), initial, "기존 값을 확인하기 전에는 쓰지 않아요");
    }
    while (ctx.__late.length) ctx.__late.shift()();
    if (!before) ui.press("적용");
    const now = stored(ctx);
    assert.deepStrictEqual([now.textColor, now.font, now.looks["1"].textColor, now.다음판], ["warm", "jua", "mint", [2, 4]]);
    assert.strictEqual(draftOf(ui).font, "jua");
    assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getCfg()), now);
    noErrors(ctx);
  }
};

tests["불러오기 전에 적용을 눌러도 마음을 바꾸거나 그냥 닫으면 늦게 저장하지 않아요"] = () => {
  for (const leave of [false, true]) {
    const initial = { textColor: "cool", looks: { 1: { textColor: "pink" } } };
    const ctx = stage(save(initial), { asyncStorage: true });
    const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
    if (leave) ui.press("닫기").press("닫기");
    else ui.press("연민트");
    while (ctx.__late.length) ctx.__late.shift()();
    assert.deepStrictEqual(stored(ctx), initial);
    if (!leave) assert.strictEqual(draftOf(ui).textColor, "mint");
    noErrors(ctx);
  }
};

tests["내 판 저장과 초기화는 기존 설정이 도착하기 전에는 허용하지 않아요"] = () => {
  const initial = { textColor: "cool", looks: { 1: { textColor: "warm" } } };
  const ctx = stage(save(initial), { asyncStorage: true });
  const ui = openTab(ctx, "글자").press("연분홍").press("스킨").pick("내 판 1", "지금 모습 담기");
  ui.press("이 탭 초기화").press("이 탭 초기화");
  assert.deepStrictEqual(stored(ctx), initial);
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(draftOf(ui).textColor, "pink");
  assert.strictEqual(draftOf(ui).looks["1"].textColor, "warm");
  noErrors(ctx);
};

tests["늦게 온 부팅 실패 두 번 기록은 보호 모드를 켜고 사용자의 재확인을 기다려요"] = () => {
  const v = buildHarness({}, []).__TOUQI_MODS__.version;
  for (const delay of [1, 110]) {
    const ctx = stage({ ...save({ textColor: "cool" }), [BOOT]: JSON.stringify({ n: 2, v }) }, { asyncStorage: true });
    const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
    ctx.tick(delay);
    ctx.__late.shift()();
    assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
    while (ctx.__late.length) ctx.__late.shift()();
    assert.strictEqual(stored(ctx, BOOT).n, 2);
    assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, true);
    assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
    assert.strictEqual(stored(ctx).textColor, "cool");
    ui.press("적용");
    assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().textColor, "warm");
    assert.strictEqual(stored(ctx, BOOT).n, 0);
    noErrors(ctx);
  }
};

tests["늦은 설정이 실제 적용된 다음부터 정상 실행 90장면을 세요"] = () => {
  const ctx = stage(save({ textColor: "cool" }), { asyncStorage: true });
  ctx.tick(110);
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(stored(ctx, BOOT).n, 1);
  ctx.tick(89);
  assert.strictEqual(stored(ctx, BOOT).n, 1);
  ctx.tick();
  assert.strictEqual(stored(ctx, BOOT).n, 0);
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "cool");
};

tests["초기 설정의 즉시 반환과 늦은 알림이 겹쳐도 저장한 값을 되감지 않아요"] = () => {
  const ctx = stage(save({ textColor: "cool" }), { engine(c) {
    c.SAL_getStorage = (key, done) => {
      const value = c.__storage[key] || "";
      c.__late.push(() => done(value));
      return value;
    };
  } });
  openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
  while (ctx.__late.length) ctx.__late.shift()();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "warm");
  assert.strictEqual(stored(ctx).textColor, "warm");
};

tests["저장 실패 반환과 부팅 횟수 지우기 실패를 놓치지 않아요"] = () => {
  let rejected = 0;
  const ctx = stage(save({ textColor: "cool" }), { engine(c) {
    const write = c.SAL_setStorage;
    c.SAL_setStorage = (key, value) => {
      if (key === CFG) return false;
      if (key === BOOT && JSON.parse(value).n === 0 && !rejected++) return false;
      return write(key, value);
    };
  } });
  ctx.tick(155);
  assert.strictEqual(stored(ctx, BOOT).n, 0);
  const ui = openTab(ctx, "글자").press("연분홍").press("적용");
  assert.strictEqual(stored(ctx).textColor, "cool");
  assert.ok(ui.texts().some((t) => t.includes("저장하지 못했어요")));
};

tests["진단 반환값과 입력을 바꿔도 설정에 남긴 내 판은 달라지지 않아요"] = () => {
  const ctx = stage();
  const api = ctx.__TOUQI_MODS__;
  const source = { looks: { 1: { textColor: "cool" } } };
  const set = api.setCfg(source);
  source.looks[1].theme = "original";
  for (const exposed of [set, api.getCfg(), api.getActiveCfg()]) {
    exposed.looks[1].textColor = "mint";
  }
  const fresh = api.getCfg();
  assert.strictEqual(fresh.looks[1].textColor, "cool");
};

tests["내 판에 담은 뒤 화면에서 남은 선택을 바꿔도 보관한 정보가 함께 바뀌지 않아요"] = () => {
  const ctx = stage(save({ textColor: "mint" }));
  const api = ctx.__TOUQI_MODS__;
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("스킨").pick("내 판 1", "지금 모습 담기");
  assert.strictEqual(stored(ctx).textColor, "mint");
  assert.strictEqual(stored(ctx).looks["1"].textColor, "warm");
  for (const step of ["담기", "다시 열기", "적용"]) {
    if (step === "다시 열기") {
      ui.press("닫기").press("닫기");
      ui.sys._touqiModBtn._touqiClick();
    } else if (step === "적용") ui.press("적용");
    const current = api.getCfg();
    assert.notStrictEqual(draftOf(ui).looks["1"], current.looks["1"], step);
  }
  noErrors(ctx);
};

tests["색·효과 초기화는 두 쪽을 알리고 따로 고르던 값과 저장 여부를 지켜요"] = () => {
  for (const brokenSave of [true, false]) {
    const ctx = stage(save({ textColor: "mint", shakeCalm: "soft", desat: 30 }), { brokenSave });
    const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("색·효과").press("밝기·색조").press("이 탭 초기화");
    assert.ok(ui.texts().some((t) => t.includes("두 쪽")));
    assert.strictEqual(draftOf(ui).desat, 30);
    ui.press("이 탭 초기화");
    for (const key of ["shakeCalm", "desat"]) assert.strictEqual(draftOf(ui)[key], ctx.__TOUQI_MODS__.getCfg()[key]);
    assert.strictEqual(stored(ctx).desat, brokenSave ? 30 : 0);
    assert.strictEqual(stored(ctx).shakeCalm, brokenSave ? "soft" : "off");
    assert.strictEqual(stored(ctx).textColor, "mint");
    assert.strictEqual(draftOf(ui).textColor, "warm");
    noErrors(ctx);
  }
};

tests["같은 설정 단추를 또 누르면 미적용 초안이 남고 창과 휠은 하나예요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "글자").press("연분홍");
  const overlay = ui.sys._touqiModal;
  ui.sys._touqiModBtn._touqiClick();
  assert.strictEqual(draftOf(ui).textColor, "pink");
  assert.strictEqual(ui.sys._touqiModal, overlay);
  assert.strictEqual(ctx.__wheels.length, 1);
  noErrors(ctx);
};

tests["다른 설정 화면이 열리면 이전 창은 닫히고 뒤늦은 적용도 무시해요"] = () => {
  const ctx = stage();
  const first = openTab(ctx, "글자").press("연분홍");
  const late = first.btn("적용");
  const next = openTab(ctx, "글자").press("따뜻한 흰색");
  assert.ok(!first.sys._touqiModal);
  assert.strictEqual(ctx.__wheels.length, 1);
  late._touqiClick();
  assert.strictEqual(ctx.__storage[CFG], undefined);
  next.press("적용");
  assert.strictEqual(stored(ctx).textColor, "warm");
  first.sys.dispose();
  assert.ok(next.sys._touqiModal);
  next.sys.dispose();
  assert.strictEqual(ctx.__wheels.length, 0);
  noErrors(ctx);
};

tests["다시 초기화해 단추와 종료 함수가 교체된 화면도 한 번씩 열고 닫혀요"] = () => {
  const ctx = stage({}, { engine(c) {
    function Reused() { this.container = new c.OContainer(960, 540); this.init(); }
    Reused.prototype.init = function () {
      this.container.clearChildren();
      this.container.addChild(new c.OText("기본", false, 20));
      this.dispose = function () { this.ended = (this.ended || 0) + 1; };
    };
    c.Reused = c.SSystem = Reused;
  } });
  for (const Screen of [ctx.Reused, ctx.SSystem]) {
    const sys = new Screen();
    for (let n = 1; n <= 3; n++) {
      sys.init();
      assert.strictEqual(sys.container.childList.filter((c) => c._touqiLabel === "모드 설정").length, 1);
      sys._touqiModBtn._touqiClick();
      assert.ok(sys._touqiModal);
      sys.dispose();
      assert.strictEqual(sys.ended, n);
      assert.ok(!sys._touqiModal);
      assert.strictEqual(ctx.__wheels.length, 0);
    }
  }
  noErrors(ctx);
};

tests["저장 실패를 알리고 취소하면 미리보기까지 원래 설정으로 돌아가요"] = () => {
  const ctx = stage({}, { brokenSave: true });
  ctx.tick();
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("적용");
  assert.ok(ui.texts().some((t) => t.includes("저장하지 못했어요") && t.includes("다시")));
  assert.strictEqual(ctx.__storage[CFG], undefined);
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().textColor, "warm");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().textColor, "auto");
  ui.press("닫기").press("닫기");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().textColor, "auto");
  noErrors(ctx);
};

tests["막대에서 손을 떼는 신호가 사라져도 바뀐 개수가 맞고 휠로 넘어가요"] = () => {
  const ctx = stage(save({ dialogOpacity: 0 }));
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().dialogOpacity, 60);
  const ui = openTab(ctx, "색·효과").press("밝기·색조");
  const modal = ui.sys._touqiModal;
  const row = modal.childList.find((c) => c.text === "배경 채도 줄이기");
  const bar = modal.childList.find((c) => c.rect && c.rect[0] < 450 && Math.abs(c.rect[1] - row.y) < 20 && c.rect[2] > 140 && c.rect[2] < 260 && c.rect[3] >= 26).rect;
  const touch = (x) => ({ x: bar[0] + x * bar[2], y: row.y + 10 });
  modal.element.touchDowns.forEach((f) => f(touch(0.5)));
  ctx.tick();
  assert.ok(ui.btn("적용").childList.some((n) => n.text === "적용 (1)"));
  modal.element.touchMoves.forEach((f) => f(touch(1)));
  ctx.tick();
  assert.strictEqual(draftOf(ui).desat, 30);
  modal.element.touchMoves.forEach((f) => f({ ...touch(0), pointerType: "mouse", buttons: 0 }));
  ctx.tick();
  assert.strictEqual(draftOf(ui).desat, 30, "이미 손을 뗀 마우스가 값을 바꾸면 안 돼요");
  modal.element.touchDowns.forEach((f) => f(touch(1)));
  ctx.__wheels[0]({ wheelDelta: 120 });
  ctx.tick();
  assert.ok(subtabText(ui).includes("(1 / 2)"));
  modal.element.touchMoves.forEach((f) => f(touch(0)));
  assert.strictEqual(draftOf(ui).desat, 30);
  assert.strictEqual(stored(ctx).dialogOpacity, 0);
  noErrors(ctx);
};

tests["기존 생성자를 보관한 화면도 모드 단추는 한 개이고 화면 종료 시 설정창이 함께 닫혀요"] = () => {
  const ctx = stage({}, { engine(c) {
    function Existing(late) {
      this.container = new c.OContainer(960, 540);
      if (late) {
        this.init();
        this.dispose = function () { this.closed = "나중"; };
      }
    }
    Existing.prototype.init = function () { this.container.addChild(new c.OText("기본", false, 20)); };
    Existing.prototype.dispose = function () { this.closed = true; };
    c.Existing = c.SSystem = Existing;
  } });
  for (const Screen of [ctx.Existing, ctx.SSystem]) for (const late of [false, true]) {
    const sys = new Screen(late);
    sys.init();
    sys.init();
    assert.strictEqual(sys.container.childList.filter((n) => n._touqiLabel === "모드 설정").length, 1);
    sys._touqiModBtn._touqiClick();
    assert.ok(sys._touqiModal);
    sys.dispose();
    assert.strictEqual(sys.closed, late ? "나중" : true);
    assert.ok(!sys._touqiModal);
    assert.strictEqual(ctx.__wheels.length, 0);
    noErrors(ctx);
  }
};

tests["미적용 닫기와 초기화는 따로 물어요. 패드로 되돌아와도 선택이 남아요"] = () => {
  const ctx = stage(save({ textColor: "cool", replaceEyes: true }));
  const ui = openTab(ctx, "글자").press("따뜻한 흰색");
  const tapBack = () => { ctx.pad({ B: true }); ctx.pad({ B: false }); };
  tapBack();
  assert.ok(ui.sys._touqiModal && ui.texts().some((t) => t.includes("적용하지 않고 닫아요")));
  ui.press("편의").press("이 탭 초기화");
  assert.strictEqual(stored(ctx).replaceEyes, true);
  tapBack();
  assert.ok(ui.sys._touqiModal);
  ui.press("적용");
  assert.deepStrictEqual([stored(ctx).textColor, stored(ctx).replaceEyes], ["warm", true]);
  tapBack();
  assert.strictEqual(ui.sys._touqiModal, null);
  noErrors(ctx);
};

tests["다른 탭을 초기화해도 적용 단추가 아직 고르고 있는 수를 보여 줘요"] = () => {
  const ctx = stage(save({ textColor: "cool", replaceEyes: true }));
  const ui = openTab(ctx, "글자").press("따뜻한 흰색").press("편의").press("이 탭 초기화").press("이 탭 초기화");
  assert.ok(ui.btn("적용").childList.some((n) => n.text === "적용 (1)"));
  ui.press("전체 초기화").press("한 번 더 누르면 초기화");
  assert.deepStrictEqual(plain(draftOf(ui)), stored(ctx));
  ui.press("닫기");
  assert.strictEqual(ui.sys._touqiModal, null);
};

tests["일반 속도는 첫 장면에 글자를 숨기고 차례로 보여요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "색·효과");
  const cells = () => ui.sys._touqiModal.childList.filter((c) => c.useBitmapFont);
  assert.ok(cells().length > 10);
  assert.ok(cells().every((c) => !c.visible), "처음에는 아직 대사를 찍지 않았어요");
  ctx.tick(4);
  assert.ok(cells().some((c) => c.visible) && cells().some((c) => !c.visible));
  noErrors(ctx);
};

tests["시연이 끝나고 포커스만 옮기면 흔들림과 메뉴가 다시 시작되지 않아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "색·효과").pick("화면 흔들림", "원작");
  const shakeX = () => ui.sys._touqiModal.childList.find((n) => n.text && n.text.startsWith("흔들림:")).x;
  const base = shakeX();
  ctx.tick();
  assert.notStrictEqual(shakeX(), base);
  ctx.tick(30);
  ctx.tap("down");
  ctx.tick();
  assert.strictEqual(shakeX(), base);
  const menu = () => ui.sys._touqiModal.childList.find((n) =>
    !n._touqiLabel && n.childList && n.childList.some((s) => s.text === "저장"));
  ui.pick("메뉴 나타나기", "천천히");
  assert.ok(menu().alpha < 0.5);
  ctx.tick(30);
  ctx.tap("down");
  assert.strictEqual(menu().alpha ?? 1, 1);
  noErrors(ctx);
};

tests["키보드로 시연을 시작할 때 화면을 한 번만 그리고 마우스로 바꿔도 재실행하지 않아요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "색·효과");
  const modal = ui.sys._touqiModal;
  const clear = modal.clearChildren;
  let renders = 0;
  modal.clearChildren = function () { renders++; return clear.call(this); };
  ctx.tap("down").tap("down").tap("down");
  renders = 0;
  ctx.tap("enter");
  assert.strictEqual(renders, 1);
  const shakeX = () => modal.childList.find((n) => n.text && n.text.startsWith("흔들림:")).x;
  const x = shakeX();
  ctx.tick();
  assert.notStrictEqual(shakeX(), x);
  modal.element.touchDowns.forEach((f) => f({ x: 120, y: 140 }));
  ui.pick("화면 흔들림", "부드럽게");
  const before = renders;
  ctx.tick();
  assert.strictEqual(renders, before);
  assert.notStrictEqual(shakeX(), x);
  noErrors(ctx);
};

tests["잠깐 끄기를 적용하기 전에는 네 탭에서도 원작 견본임을 알려요"] = () => {
  const ctx = stage();
  const ui = openTab(ctx, "스킨").pick("모드", "잠깐 끄기");
  for (const tab of ["글자", "화면", "색·효과", "편의"]) {
    ui.press(tab);
    assert.ok(ui.texts().includes("원작 미리보기"), tab);
  }
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().paused, false);
  ui.press("적용");
  assert.ok(ui.texts().includes("모드 쉬는 중"));
  noErrors(ctx);
};

tests["선택지 자간도 음수·0·양수 모두 한 글자씩 계산하고 견본 칸을 지켜요"] = () => {
  let before = 0;
  for (const space of [-2, 0, 2, 10]) {
    const ctx = stage(save({ letterSpacing: space }));
    const ui = openTab(ctx, "글자");
    const glyphs = ui.sys._touqiModal.childList.filter((n) => n.useBitmapFont && n.size === 14);
    assert.strictEqual(glyphs.map((n) => n.text).join(""), "복도끝의불빛을확인한다");
    const width = glyphs.at(-1).x - glyphs[0].x;
    assert.ok(width > before && width + glyphs.at(-1).textWidth <= 278);
    before = width;
    noErrors(ctx);
  }
};

tests["즉시 속도는 한 번에 띄우고 되풀이 경계에서도 한 글자도 빠지지 않아요"] = () => {
  const ctx = stage(save({ textSpeed: "instant", textShadow: "strong" }));
  const ui = openTab(ctx, "색·효과");
  const letters = ui.sys._touqiModal.childList.filter((c) => c.useBitmapFont);
  assert.ok(letters.length > 30);
  assert.ok(letters.every((c) => c.visible));
  for (let frame = 0; frame < 185; frame++) {
    ctx.tick();
    assert.ok(letters.every((c) => c.visible), frame + "번째 갱신에서 견본이 꺼졌어요");
  }
};

tests["채도를 줄이면 위쪽 카드와 대사 사이에 드러난 견본 세 색이 모두 옅어져요"] = () => {
  const spans = (desat) => {
    const ctx = stage(save({ desat }));
    const ui = openTab(ctx, "색·효과");
    const nodes = ui.sys._touqiModal.childList;
    const top = nodes.find((n) => n._kind === "graphic" && n.rect[2] === 882 && n.rect[3] === 190).rect[1];
    return nodes.filter((n) => n._kind === "graphic" && n.rect[1] >= top + 60 && n.rect[1] + n.rect[3] <= top + 86 &&
        n.rect[2] >= 20 && n.rect[3] >= 8 && n.color.a === 255)
      .map(({ color: c }) => Math.max(c.r, c.g, c.b) - Math.min(c.r, c.g, c.b));
  };
  const full = spans(0);
  const dim = spans(30);
  assert.strictEqual(full.length, 3);
  assert.ok(full.every((n, i) => dim[i] < n));
};

tests["모든 탭의 소탭과 펼친 목록이 화면 안이고 눌리는 칸이 겹치지 않아요"] = () => {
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
    } else if (tab === "글자") {
      for (const sub of ["배치", "먹선", "기본"]) { ui.press(sub); check("글자 " + sub); }
    } else {
      assert.ok(!ui.btn("공포·속도"), `${tab}은 1쪽 완결이어야 해요`);
      check(tab);
    }
  }
  for (const o of ctx.__TOUQI_MODS__.schema.options) if (o.key !== "shape" && o.key !== "theme") assert.ok(seen.has(o.label) || seen.has(SHORT[o.key]), `${o.label} 줄이 안 보여요`);
  noErrors(ctx);
};

tests["키보드: 누름 번호가 0 이든 1 이든 한 번에 하나씩 가고, 창이 열린 동안 게임으로 안 넘어가요"] = () => {
  for (const first of [0, 1]) {
    const ctx = stage();
    const ui = openTab(ctx, "스킨");
    ctx.tap("down", first); // 첫 키는 자리만 보여 줘요
    ctx.tap("down", first).tap("right", first).tap("enter", first);
    assert.strictEqual(draftOf(ui).theme, NEXT_SKIN, `누름 ${first}`);
    ctx.tap("tab", first);
    assert.strictEqual(ui.sys._touqiModalTab, "text");
    ctx.tap("esc", first);
    assert.ok(ui.sys._touqiModal, "적용 전이라 바로 닫지 않아요");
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
    for (const b of ["DPAD_DOWN", "DPAD_DOWN", "DPAD_RIGHT", "A"]) press(b);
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
  assert.strictEqual(box.element.alpha, .6, "적용 전에도 열린 게임 화면이 따라와요");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().dialogOpacity, 100, "저장본은 적용 전까지 유지해요");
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

tests["내 판: 담으면 그 자리만 저장하고, 불러오면 바로 보여 준 뒤 적용할 때 저장해요"] = () => {
  const ctx = stage(save({ qteMult: 3, 새항목: 7 }));
  let ui = openTab(ctx, "글자").press("연분홍").press("색·효과").pick("대사 속도", "빠르게").press("스킨");
  ui.pick("내 판 2", "지금 모습 담기");
  const s = stored(ctx);
  assert.strictEqual(s.textColor, "auto", "고르다 만 것은 저장하지 않아요");
  assert.strictEqual(s.새항목, 7);
  assert.deepStrictEqual([s.looks["2"].textColor, s.looks["2"].textSpeed, s.looks["2"].qteMult, s.looks["2"].paused], ["pink", "fast", undefined, undefined]);
  const again = stage(ctx.__storage);
  ui = openTab(again, "스킨").pick("내 판 2", "불러오기");
  assert.strictEqual(draftOf(ui).textColor, "pink");
  assert.strictEqual(draftOf(ui).qteMult, 3, "편의 기능은 안 바꿔요");
  assert.strictEqual(again.__TOUQI_MODS__.getActiveCfg().textColor, "pink");
  assert.strictEqual(again.__TOUQI_MODS__.getCfg().textColor, "auto");
  ui.press("적용");
  assert.strictEqual(stored(again).textSpeed, "fast");
  ui.press("전체 초기화").press("한 번 더 누르면 초기화");
  assert.strictEqual(stored(again).looks["2"].textColor, "pink", "처음 값으로 돌려도 내 판은 남아요");
  noErrors(again);
};

tests["내 판: 덮어쓸 때 한 번 더 묻고, 망가진 자리는 빈 자리로 봐요"] = () => {
  const ctx = stage(save({ textColor: "mint", looks: { 1: { textColor: "pink", textSpeed: "없는값", dim: "글" }, 2: [], 3: "x" } }));
  const ui = openTab(ctx, "스킨");
  ui.pick("내 판 1", "지금 모습 담기");
  assert.strictEqual(stored(ctx).looks["1"].textColor, "pink");
  ui.press("원작 그대로"); // 다른 단추를 누르면 물음이 풀려요
  assert.ok(!ui.btn("덮어쓸까요? 한 번 더"));
  ui.pick("내 판 1", "불러오기");
  assert.deepStrictEqual([draftOf(ui).textColor, draftOf(ui).textSpeed, draftOf(ui).dim], ["pink", "original", 0]);
  ui.pick("내 판 2", "불러오기");
  assert.ok(ui.texts().some((t) => t.includes("담아 둔 것이 없어요")));
  ui.pick("내 판 1", "지금 모습 담기").press("덮어쓸까요? 한 번 더");
  assert.deepStrictEqual(Object.keys(stored(ctx).looks), ["1"]);
  for (const bad of [null, 3, [], "글"]) openTab(stage(save({ looks: bad })), "스킨").pick("내 판 1", "불러오기");
  noErrors(ctx);
};

tests["내 판: 재료가 없는 판은 지금 것을 두고 알려요. 저장이 안 돼도 알려요"] = () => {
  const index = { v: 2, eyes: {}, skin: {}, audio: null, have: [] };
  const ctx = stage(save({ looks: { 1: { font: "jua", textSpeed: "slow" } } }), { index, disk: [] });
  const ui = openTab(ctx, "스킨").pick("내 판 1", "불러오기");
  assert.deepStrictEqual([draftOf(ui).font, draftOf(ui).textSpeed], ["auto", "slow"]);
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
  assert.strictEqual(ui.sys._touqiModalDraft.font, "auto");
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

tests["원작 설정 화면의 진입 버튼 자리 · 크기 · 꽃 마스코트 비겹침"] = () => {
  const expected = { original: [730, 412, 170, 44] };
  const have = [];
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

tests["안 B 글자 탭 실시간 미리보기: 자간 한계 · 자동 줄바꿈 · 줄 간격 32~60 무클램프"] = () => {
  const sampleOf = (cfg, extra = {}) => {
    const ctx = stage(save(cfg), extra);
    const ui = openTab(ctx, "글자");
    const glyphs = ui.sys._touqiModal.childList.filter((c) => c && c.useBitmapFont && c.size === 26 && c.text && c.text !== " ");
    const ys = [...new Set(glyphs.map((g) => g.y))].sort((a, b) => a - b);
    const row0 = glyphs.filter((g) => g.y === ys[0]).sort((a, b) => a.x - b.x);
    return { width: row0.at(-1).x - row0[0].x, ys, row0Text: row0.map((g) => g.text).join(""), count: glyphs.length };
  };
  // 도트 글꼴은 외곽선 닿음 방지로 -3 에서 멈춰요
  const p4 = sampleOf({ font: "pixel", letterSpacing: -4, lineHeight: 39 });
  const p3 = sampleOf({ font: "pixel", letterSpacing: -3, lineHeight: 39 });
  const p2 = sampleOf({ font: "pixel", letterSpacing: -2, lineHeight: 39 });
  assert.ok(p4.width === p3.width && p3.width < p2.width, `도트 -4(${p4.width})==-3(${p3.width}) < -2(${p2.width})`);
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

tests["재료 안내 복원 · 미리보기 예외 격리 · 슬라이더 손잡이 대비 · 시연 비반복 · 화면 탭 라벨"] = () => {
  // 1) 재료 없는 편의 항목에 재료 필요 표시
  const ctx1 = stage({}, { index: { v: 2, eyes: {}, skin: {}, audio: null, have: [] }, disk: [] });
  ctx1.tick();
  const ui1 = openTab(ctx1, "글자");
  ui1.pick("굵기", "굵게").press("적용");
  assert.ok(!ui1.texts().some((t) => t.includes("재시작")), "글꼴 · 굵기 · 크기는 바로 바뀌어서 재시작 안내가 없어야 해요");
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
  const ui2 = openTab(ctx2, "글자");
  assert.ok(ui2.btn("연분홍") && ui2.btn("적용"), "미리보기 오류 때도 옵션과 적용 단추가 남아야 해요");
  ui2.press("연분홍").press("적용");
  assert.strictEqual(stored(ctx2).textColor, "pink");
  assert.ok(ctx2.__TOUQI_MODS__.getStatus().errors.some((e) => e.startsWith("preview:")));

  // 3) 슬라이더 손잡이 색이 mainIcon 이고, 자간 · 줄 간격 막대 판정이 안 겹쳐요
  const ctx3 = stage({});
  const ui3 = openTab(ctx3, "글자");
  const knobs = ui3.sys._touqiModal.childList.filter((c) => c._kind === "graphic" && c.rect && c.rect[2] === 8 && c.rect[3] === 14);
  assert.strictEqual(knobs.length, 3); // 자간 · 장평 · 줄 간격
  knobs.forEach((k) => assert.deepStrictEqual([k.color.r, k.color.g, k.color.b], [236, 134, 118]));
  const lineKnob = knobs.sort((a, b) => a.y - b.y)[2];
  const lineTopY = lineKnob.y - 7; // 줄 간격 막대 맨 위 경계
  ctx3.drag(ui3, [[lineKnob.x + 40, lineTopY], [lineKnob.x + 60, lineTopY]]);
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

  // 5) 화면 탭 이름표에 undefined 없음 + 모든 ready 키가 자기 탭에 존재
  const ctx5 = stage({});
  const ui5 = openTab(ctx5, "화면");
  assert.ok(!ui5.texts().some((t) => String(t).includes("undefined")), ui5.texts().join("|"));
  const byTab = {};
  for (const t of ctx5.__TOUQI_MODS__.schema.tabs) {
    ui5.press(t.label);
    const seen = new Set(ui5.texts());
    if (t.id === "effect") {
      ui5.press("밝기·색조");
      ui5.texts().forEach((s) => seen.add(s));
      ui5.press("공포·속도");
    }
    if (t.id === "text") {
      for (const sub of ["배치", "먹선", "기본"]) ui5.press(sub).texts().forEach((s) => seen.add(s));
    }
    byTab[t.id] = seen;
  }
  for (const opt of ctx5.__TOUQI_MODS__.schema.options) {
    if (opt.ready === false || ["shape", "theme"].includes(opt.key)) continue;
    assert.ok(byTab[opt.tab].has(opt.label) || byTab[opt.tab].has(SHORT[opt.key]), `${opt.tab} 탭에 ${opt.key}(${opt.label}) 가 빠져 있어요`);
  }
  noErrors(ctx5);
};

tests["도트 대사 크기를 한 칸씩 바꿔도 견본 끝 글자가 사라지지 않아요"] = () => {
  for (const percent of [85, 99, 100, 101, 120]) {
    const ctx = stage(save({ v: 3, font: "pixel", dialogAlign: "right", dialogScale: percent, letterSpacing: 5 }), {
      all: true,
      engine(c) { c.SAL_setElementScale = (el, sx, sy) => Object.assign(el, { sx, sy }); }
    });
    const ui = openTab(ctx, "글자").press("배치");
    const rows = ui.sys._touqiModal.childList.filter(n => n.useBitmapFont && n.y > 150 && n.y < 260);
    assert.ok(rows.some(n => n.text === "."), "문장 끝이 있어야 해요 " + percent);
    for (const n of rows) assert.ok(Math.abs((n.element.sy || 1) - percent / 100) < .001, "글자 크기 " + percent);
    noErrors(ctx);
  }
};

tests["스킨 글자 세부 조절 후 페이지와 드래그 설정을 유지해요"] = () => {
  const ctx = stripStage();
  const ui = openTab(ctx).press("tab:text").press("letters:1");
  const track = (id) => ui.sys._touqiModal.childList.find(n => n.text === id);
  function adjust(label, x) {
    const row = track(label);
    const cy = row.y + 11;
    ctx.drag(ui, [[550, cy], [x, cy]]);
    ctx.tick();
  }
  adjust("대사 크기", 793);
  assert.equal(draftOf(ui).dialogScale, 120);
  ui.press("letters:2").press("textShadow:strong");
  adjust("그림자 좌우", 463);
  assert.equal(draftOf(ui).shadowX, -5);
  ui.press("apply");
  assert.equal(ctx.__TOUQI_MODS__.getCfg().shadowX, -5);
  ui.press("tab:effect").press("subtab:tone").press("tab:text");
  assert.ok(ui.btn("font") && !ui.btn("shadowTint:ink"));
  noErrors(ctx);
};

tests["띠형 창의 화면 글꼴에도 고른 먹선이 보이고 적용 전 설정은 그대로예요"] = () => {
  const ctx = stage(save({ shape: "maedan", theme: "meok", font: "engine", textColor: "white", v: 3 }), {
    disk: STRIP_DISK, index: { ...STRIP_INDEX, have: STRIP_INDEX.have.concat("fonts/engine"), engineFont: { space: 0.3 } },
    engine(c) {
      c.SAL_setElementScale = () => {};
      c.SAL_setTextStyle = (el, style) => { el.style = style; };
      c.SAL_setTextFont = () => {};
    }
  });
  const ui = openTab(ctx).press("tab:text").press("letters:2").press("edgeTint:indigo");
  const letters = ui.sys._touqiModal.childList.filter(n => n.useBitmapFont && n.y > 420 && n.text);
  assert.ok(letters.length > 25);
  assert.ok(letters.every(n => n.element.style?.color.b > n.element.style?.color.r));
  assert.equal(ctx.__TOUQI_MODS__.getCfg().edgeTint, "ink");
  noErrors(ctx);
};

tests["일반 창과 띠형 창의 미적용 먹선 색·두께·농도, 음수·제로 그림자가 견본에 바로 보여요"] = () => {
  for (const strip of [false, true]) {
    const ctx = stage(save({ shape: strip ? "maedan" : "original", theme: strip ? "meok" : "original",
      font: "engine", textColor: "white", textShadow: "soft", shadowX: -5, shadowY: -5, v: 3 }), {
      disk: STRIP_DISK.filter(f => !f.endsWith("title-text.png")),
      index: { ...STRIP_INDEX, have: STRIP_INDEX.have.concat("fonts/engine"), engineFont: { space: 0.3 } },
      engine(c) {
        c.SAL_setElementScale = () => {};
        c.SAL_setTextStyle = (el, style) => { el.style = style; };
        c.SAL_setTextFont = () => {};
      }
    });
    const ui = openTab(ctx).press(strip ? "tab:text" : "글자");
    if (strip) {
      const label = ui.sys._touqiModal.childList.find(n => n.text === "글자");
      assert.ok(label.y + label.textHeight <= ui.btn("letters:0").y);
    }
    ctx.tap("pgdn");
    assert.ok(ui.texts().includes("문단 간격"));
    ctx.tap("pgdn");
    assert.ok(ui.texts().includes("외곽선 색"));
    const glyphs = () => ui.sys._touqiModal.childList.filter(n => n.useBitmapFont && n.y > (strip ? 410 : 145) && n.text);
    const offset = () => {
      const [shadow, glyph] = glyphs();
      assert.equal(shadow.text, glyph.text);
      return [shadow.x - glyph.x, shadow.y - glyph.y];
    };
    assert.deepStrictEqual(offset(), [-5, -5]);
    if (strip) ui.press("edgeTint:indigo");
    else ui.pick("외곽선 색", "쪽빛");
    const adjust = (name, pct) => {
      const label = ui.sys._touqiModal.childList.find(n => n.text === name);
      const y = label.y + 11;
      const left = strip ? 463 : label.x + 112 + 34 + 6 + 8;
      const w = strip ? 330 : 166;
      ctx.drag(ui, [[left + 10, y], [left + w * pct, y]]);
      ctx.tick();
    };
    adjust("외곽선 두께", 1);
    adjust("외곽선 농도", 0.4);
    const edge = glyphs()[1].element.style;
    assert.ok(edge.color.b > edge.color.r);
    assert.equal(edge.offsetX, 3);
    assert.equal(edge.color.a, Math.round(draftOf(ui).edgeDensity * 1.7));
    assert.ok(edge.color.a > 0 && edge.color.a < 170);
    adjust("그림자 좌우", .5);
    adjust("그림자 높이", .5);
    assert.deepStrictEqual(offset(), [0, 0]);
    const original = ctx.__TOUQI_MODS__.getCfg();
    assert.deepStrictEqual([original.edgeTint, original.edgeWidth, original.edgeDensity], ["ink", 1, 100]);
    ctx.tap("pgdn");
    assert.ok(ui.btn(strip ? "font" : "도트"));
    noErrors(ctx);
  }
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
