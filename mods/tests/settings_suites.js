"use strict";
// 설정값 · `[모드 설정]` 창 · 켜지다 멈추는 고장 막기. 부르는 쪽은 test_settings.py 예요
const assert = require("assert");
const fs = require("fs");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");

const CFG = "touqi_mod_cfg";
const BOOT = "touqi_mod_boot";
const stored = (ctx, key = CFG) => JSON.parse(ctx.__storage[key]);
const save = (obj) => ({ [CFG]: typeof obj === "string" ? obj : JSON.stringify(obj) });
const tests = {};

tests["탭 다섯이 나오고, 고르기만 해서는 게임도 저장본도 안 바뀌어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const ui = openTab(ctx);
  assert.strictEqual(ui.sys._touqiModal.element.zIndex, 6200);
  assert.strictEqual(ui.sys._touqiModal.block, true);
  for (const label of ["스킨", "글자", "화면", "색·효과", "꾸미기"]) ui.press(label);
  ui.press("스킨").press("공주풍").press("닫기");
  assert.strictEqual(ctx.__storage[CFG], undefined);
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "original");
  assert.strictEqual(ui.sys._touqiModal, null);
};

tests["적용하면 저장되고 떠 있는 그림까지 바로 바뀌어요"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const pic = new ctx.OBitmap("Graphics/Half/Q版/测试哭.png");
  ctx.tv.canvas.GamePictrue.push(pic);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  const ui = openTab(ctx, "스킨").press("공주풍").press("꾸미기").pick("캐릭터 머리 리본", "켜짐").pick("제한 시간", "3배").press("적용");
  assert.strictEqual(stored(ctx).theme, "princess");
  assert.strictEqual(stored(ctx).qteMult, 3);
  assert.strictEqual(stored(ctx).v, 2);
  assert.strictEqual(pic.imageUrl, "Asset/mod/ribbon/0000.png");
  assert.strictEqual(cm.bg.imageUrl, "Asset/mod/skin_princess/skin_dialog.png");
  assert.strictEqual(ui.sys.bg.imageUrl, "Asset/mod/skin_princess/skin_setting.png");
  const again = buildHarness(ctx.__storage, FULL_DISK);
  assert.deepStrictEqual(plain(again.__TOUQI_MODS__.getCfg()), stored(ctx));
  assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);
};

tests["이 탭 처음 값으로는 이 탭만 저장하고, 다른 탭에서 고르다 만 것은 저장하지 않아요"] = () => {
  const ctx = buildHarness(save({ theme: "pastel", ribbon: true, 새항목: 7 }), FULL_DISK);
  const ui = openTab(ctx, "스킨").press("햇살").press("꾸미기").press("이 탭 처음 값으로");
  assert.strictEqual(stored(ctx).ribbon, false);
  assert.strictEqual(stored(ctx).theme, "pastel", "고르다 만 햇살이 저장되면 안 돼요");
  assert.strictEqual(ui.sys._touqiModalDraft.theme, "daylight", "고르던 것은 창에 남아요");
  assert.strictEqual(stored(ctx).새항목, 7);
};

tests["전부 처음 값으로는 한 번 더 물어보고, 내 판과 모르는 이름은 남겨요"] = () => {
  const mine1 = { dialog: "night", name: "original", menu: "original", choice: "original", mark: "original" };
  const ctx = buildHarness(save({ theme: "pastel", ribbon: true, mine1, 새항목: [1] }), FULL_DISK);
  const ui = openTab(ctx).press("전부 처음 값으로");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "pastel");
  ui.press("스킨").press("전부 처음 값으로"); // 다른 단추를 누르면 물음이 풀려요
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().theme, "pastel");
  ui.press("한 번 더 누르면 돌아가요");
  const s = stored(ctx);
  assert.strictEqual(s.theme, "original");
  assert.strictEqual(s.ribbon, false);
  assert.deepStrictEqual(s.mine1, mine1);
  assert.deepStrictEqual(s.새항목, [1]);
};

tests["모드 잠깐 끄기는 고른 값을 두고 화면만 원작으로 돌려요"] = () => {
  const ctx = buildHarness(save({ theme: "princess", ribbon: true }), FULL_DISK);
  openTab(ctx, "스킨").pick("모드 잠깐 끄기", "켜짐").press("적용");
  assert.strictEqual(stored(ctx).theme, "princess");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");
  assert.strictEqual(ctx.__TOUQI_MODS__.getActiveCfg().theme, "original");
  openTab(ctx, "스킨").pick("모드 잠깐 끄기", "꺼짐").press("적용");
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
  const a = read({ theme: "mint", horrorCalm: "zero", textOutline: true, emotionStickers: true, qteMult: "2" });
  assert.deepStrictEqual([a.theme, a.flashCalm, a.shakeCalm, a.effectCalm, a.horrorCalm], ["pastel", "zero", "zero", "zero", "zero"]);
  assert.deepStrictEqual([a.textOutline, a.cheekBlush, a.qteMult], ["standard", true, 2]);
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
  const index = { v: 2, standing: {}, eyes: {}, skin: {}, symbols: null, audio: null, have: [] };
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

tests["묶음 단추 · 쪽 넘기기"] = () => {
  const ctx = buildHarness({}, FULL_DISK);
  const ui = openTab(ctx, "꾸미기").press("▶").press("▶").press("★ 귀염 모두 켜기").press("적용");
  const s = stored(ctx);
  assert.deepStrictEqual([s.cuteParticles, s.cheekBlush, s.miniMascot, s.speakerSymbol, s.cuteAudio], ["soft", true, "fox", true, "cute"]);
  ui.press("귀염 모두 끄기").press("적용");
  assert.strictEqual(stored(ctx).miniMascot, "off");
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
  for (const tab of ["스킨", "글자", "화면", "색·효과", "꾸미기"]) {
    ui.press(tab);
    for (const c of ui.sys._touqiModal.childList) {
      const [x, y, w, h] = c.rect || [c.x, c.y, c.width || 0, c.height || 0];
      assert.ok(x >= 0 && y >= 0 && x + w <= 960 && y + h <= 540, `${tab}: ${c._touqiLabel || c.text || "도형"} ${[x, y, w, h]}`);
      if (c._touqiLabel && c._touqiLabel !== "닫기") assert.ok(h >= 44, `${c._touqiLabel} 단추가 작아요: ${h}`);
    }
  }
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
