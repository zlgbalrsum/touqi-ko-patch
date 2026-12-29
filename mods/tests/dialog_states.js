"use strict";
// 모드가 띄우는 물음 · 안내 · 결과를 하나씩 열어 봐요. 실제 네트워크와 게임 파일은 열지 않아요.
//   부르는 쪽은 test_dialogs.py(자리 · 넘침 · 키보드)와 draw_dialogs.py(그림)예요
//   DIALOG_DISK = 재료 자리 목록 파일, DIALOG_WIDTHS = { 글자: 너비 / 크기 }(없으면 어림), DIALOG_OUT = 그릴 것을 적을 파일
const assert = require("node:assert/strict");
const fs = require("fs");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");

const disk = process.env.DIALOG_DISK ? JSON.parse(fs.readFileSync(process.env.DIALOG_DISK, "utf8"))
  : Object.keys(require("../skins/maedan/skin.json").art).map((n) => `Asset/mod/shape_maedan/meok/${n}.png`);
const widths = process.env.DIALOG_WIDTHS ? JSON.parse(fs.readFileSync(process.env.DIALOG_WIDTHS, "utf8")) : null;
const BOOT = "touqi_mod_boot";
const CODE = { up: 265, down: 264, left: 263, right: 262, ok: 257, back: 256, open: 77 };
const PAD = { up: "DPAD_UP", down: "DPAD_DOWN", left: "DPAD_LEFT", right: "DPAD_RIGHT", ok: "A", back: "B", open: "RIGHT_BUMPER" };

function stage(skin, more = {}) {
  let now = 1000, broken = false;
  const sent = [];
  const cfg = JSON.stringify(Object.assign({ v: 3, looks: { 1: { textColor: "mint" } } }, skin ? { shape: "maedan", theme: "meok" } : { textColor: "cool" }));
  const ctx = buildHarness(Object.assign({ touqi_mod_cfg: cfg }, more.storage), FULL_DISK.concat(skin ? disk : []), null, {
    asyncStorage: more.late,
    before(c) {
      // Keep offline captures comparable with the synthetic desktop fixture.
      if (process.env.DIALOG_OUT) {
        const digits = "3af702";
        let at = 0;
        c.Math = Object.create(Math);
        c.Math.random = () => parseInt(digits[at++ % digits.length], 16) / 16;
      }
      c.OnKeyDown = () => {};
      c.SAL_openWebView = () => {};
      c.SAL_setElementScale = (el, sx, sy) => { el.sx = sx; el.sy = sy; };
      c.Date = class extends Date { static now() { return now; } };
      const put = c.SAL_setStorage;
      c.SAL_setStorage = (k, v) => { if (broken) throw new Error("저장 실패"); return put(k, v); };
      if (widths) c.SAL_getTextSize = (el) => {
        const size = el.size || 20;
        return [[...String(el.text || "")].reduce((n, ch) => n + (widths[ch] || 1), 0) * size, Math.round(size * 1.3)];
      };
      c.SAL_request = (address, _method, _type, done) => {
        const url = new URL(address), q = url.searchParams, route = url.pathname.split("/").at(-1);
        sent.push(route);
        if (s.pc === "missing") return done(0, null);
        const reply = { v: 1, server: "b".repeat(24), session: q.get("session") };
        if (route === "hello") reply.approved = s.pc === "approved";
        if (route === "poll") Object.assign(reply, s.quit ? { id: 1, action: "disconnect", patch: {}, revision: 0 } : { id: 0 });
        return done(200, Uint8Array.from(Buffer.from(JSON.stringify(reply))).buffer);
      };
    },
  });
  const s = {
    ctx, skin, sent, pc: "waiting",
    tick(ms = 150) { now += ms; ctx.oaudio.update(); return s; },
    breakSave() { broken = true; return s; },
    open() { s.ui = openTab(ctx); return s; },
    // 스킨 창의 메뉴 단추는 이름표로, 원작 창은 적힌 말로 찾아요
    press(id, label) { s.ui.press(s.ui.btn(id) ? id : label || id); return s; },
    key(name) { for (const status of [1, 0]) ctx.OnKeyDown(JSON.stringify({ data: [{ key: CODE[name], status }] })); return s; },
    pad(name) { for (const held of [true, false]) ctx.OnKeyDown(JSON.stringify({ joysticks: [{ [PAD[name]]: held }] })); return s; },
    click(label) {
      const target = s.ui.btn(label);
      assert.equal(target?.element.clicks.length, 1, label);
      target.element.clicks[0]();
      return s;
    },
    link() { return s.open().press("link", "PC 연결"); },
    ask() { return s.link().press("연결 요청").tick(); },
  };
  s.boot = ctx.__storage[BOOT];
  if (!more.beforeTick) s.tick();
  return s;
}
const dirty = (s) => s.open().press("tab:text", "글자").press(s.skin ? "fontWeight:bold" : "굵게");
const joined = (s) => { s.pc = "approved"; return s.ask().tick(900).press("연결 확인").tick(); };

function enterLink(skin, device) {
  const s = stage(skin).open();
  if (device === "mouse") return s.click(skin ? "link" : "PC 연결");
  s.press("close", "닫기");
  assert.equal(s.ui.sys._touqiModal, null);
  s[device]("open");
  assert.ok(s.ui.sys._touqiModal);
  const path = skin ? ["down", "left", "down", "down", "down"] : ["down", "right", "right", "up", "right"];
  for (const dir of path) s[device](dir);
  s[device]("ok");
  assert.ok(s.ui.btn("연결 요청"));
  return s;
}

// Use the registered input handlers for the complete pairing flow. A key held
// during approval must not silently accept, or undo the link after confirming.
function pair(s, device) {
  const skin = s.skin;
  const send = (status) => {
    const packet = device === "pad" ? { joysticks: [{ A: status !== 0 }] } : { data: [{ key: CODE.ok, status }] };
    s.ctx.OnKeyDown(JSON.stringify(packet));
  };
  if (device === "mouse") s.click("연결 요청");
  else {
    s[device]("up")[device](skin ? "up" : "right");
    send(1);
  }
  s.tick();
  assert.deepEqual(s.sent, ["hello"]);
  s.pc = "approved";
  s.tick(900).tick();
  if (device !== "mouse") { send(2); send(0); }
  assert.ok(s.ui.btn("연결 확인"));
  assert.deepEqual(s.sent, ["hello", "hello"]);
  if (device === "mouse") s.click("연결 확인");
  else s[device](skin ? "up" : "right")[device]("right")[device]("ok");
  s.tick();
  assert.equal(s.sent.at(-1), "poll");
  if (device === "mouse") s.click("설정으로").click(skin ? "close" : "닫기");
  else s[device]("ok")[device]("back");
  s.tick(500);
  assert.equal(s.ui.sys._touqiModal, null);
  assert.equal(s.sent.at(-1), "poll");
  assert.ok(!s.sent.includes("bye"));
  assert.deepEqual(Array.from(s.ctx.__TOUQI_MODS__.getStatus().errors), []);
}

function lateLink(beforeTick, nested) {
  const s = stage(true, { late: true, beforeTick }).link();
  const sys = s.ui.sys;
  if (nested) s.ctx.tv.scene = { container: new s.ctx.OContainer(960, 540) };
  const raw = s.ctx.__storage.touqi_mod_cfg;
  s.click("연결 요청");
  assert.equal(s.sent.length, 0);
  assert.ok(s.ui.texts().join("").includes("읽고 있어요"));
  s.ctx.__late.shift()();
  assert.equal(s.ctx.__TOUQI_MODS__.getActiveCfg().shape, "original");
  s.ctx.__late.shift()();
  assert.ok(!s.ui.texts().join("").includes("읽고 있어요"));
  assert.equal(sys._touqiModBtn._touqiEntryShape, "maedan");
  assert.equal(sys.container.childList.filter(n => n._touqiLabel === "모드 설정").length, 1);
  assert.ok(sys.bg.imageUrl.endsWith("/setting-page.png"));
  assert.ok(kids(s).some(n => n.imageUrl?.endsWith("/ask.png")));
  assert.equal(s.ctx.__storage.touqi_mod_cfg, raw);
  return s;
}

function lateChoice() {
  const s = stage(true, { late: true }).open();
  const api = s.ctx.__TOUQI_MODS__;
  const original = api.schema.options.find(o => o.key === "shape").values.find(v => v.value === "original");
  s.click(original.text);
  while (s.ctx.__late.length) s.ctx.__late.shift()();
  const d = s.ui.sys._touqiModalDraft;
  assert.deepEqual([d.shape, d.theme], ["original", "original"]);
  assert.deepEqual([api.getCfg().shape, api.getCfg().theme], ["maedan", "meok"]);
  assert.ok(s.ui.btn("PC 연결"));
  s.click("게임 보기").click("변경 취소");
  assert.ok(s.ui.btn("link"));
  assert.deepEqual(Array.from(api.getStatus().errors), []);
}

function lateClosed() {
  const s = stage(true, { late: true }).link();
  const sys = s.ui.sys;
  let updates = 0;
  sys._touqiRefreshModBtn = () => updates++;
  sys.dispose();
  s.ctx.tv.scene = null;
  while (s.ctx.__late.length) s.ctx.__late.shift()();
  assert.equal(updates, 0);
  assert.equal(sys._touqiModal, null);
  assert.equal(s.sent.length, 0);
  assert.deepEqual(Array.from(s.ctx.__TOUQI_MODS__.getStatus().errors), []);
}

function lateRetry() {
  const s = stage(true, { late: true }).link();
  const sys = s.ui.sys, api = s.ctx.__TOUQI_MODS__;
  s.ctx.tv.scene = null;
  const stale = s.ctx.__late.shift();
  for (let i = 0; i < 305; i++) s.tick();
  assert.ok(api.getStatus().settingsReadFailed);
  assert.ok(s.ui.texts().join("").includes("다시 읽어"));
  s.click("설정으로").click("적용");
  while (s.ctx.__late.length) s.ctx.__late.shift()();
  stale();
  assert.equal(api.getStatus().settingsReadFailed, false);
  assert.ok(sys.bg.imageUrl.endsWith("/setting-page.png"));
  assert.ok(s.ui.btn("link"));
  assert.deepEqual(Array.from(api.getStatus().errors), []);
}

const LINK = {
  "link-off": [(s) => s.link(), "설정으로", "연결 요청"],
  "link-waiting": [(s) => s.ask(), "설정으로", "연결 끊기"],
  "link-confirm": [(s) => { s.pc = "approved"; return s.ask().tick(900); }, "설정으로", "연결 끊기", "연결 확인"],
  "link-online": [joined, "설정으로", "연결 끊기"],
  "link-ended-timeout": [(s) => { s.ask(); for (let i = 0; i < 60; i++) s.tick(900); return s; }, "설정으로", "연결 요청"],
  "link-ended-pc": [(s) => { joined(s); s.quit = true; return s.tick(500).tick(); }, "설정으로", "연결 요청"],
  "link-ended-here": [(s) => s.ask().press("연결 끊기"), "설정으로", "연결 요청"],
  "link-failed": [(s) => { s.pc = "missing"; return s.ask().tick(); }, "설정으로", "연결 요청"],
  "link-blocked": [(s) => { s.link().press("연결 요청"); return s; }, "설정으로", "연결 요청"],
};
const OTHER = {
  "inspect": [(s) => dirty(s).press("inspect", "게임 보기"), "설정으로", "변경 취소", "적용"],
  "inspect-applied": [(s) => dirty(s).press("inspect", "게임 보기").press("적용"), "설정으로", "변경 취소", "적용"],
  "inspect-failed": [(s) => dirty(s).breakSave().press("inspect", "게임 보기").press("적용"), "설정으로", "변경 취소", "적용"],
  "ask-close": [(s) => dirty(s).press("close", "닫기")],
  "ask-reset-tab": [(s) => dirty(s).press("resetTab", "이 탭 초기화")],
  "ask-reset-all": [(s) => dirty(s).press("resetAll", "전체 초기화")],
  "ask-overwrite": [(s) => s.open().press("look1:save", "지금 모습 담기")],
  "applied": [(s) => dirty(s).press("apply", "적용")],
  "save-failed": [(s) => dirty(s).breakSave().press("apply", "적용")],
  "look-empty": [(s) => { s.open(); s.skin ? s.ui.press("look2:load") : s.ui.press("불러오기", 1); return s; }],
  "safe-mode": [(s) => s.open()],
};

function boot(name, skin) {
  if (name !== "link-blocked" && name !== "safe-mode") return stage(skin);
  const v = JSON.parse(stage(skin).boot).v;
  return stage(skin, { storage: { [BOOT]: JSON.stringify({ n: 2, v }) } });
}

const kids = (s) => Array.from(s.ui.sys._touqiModal.childList);
const apart = (a, b) => a.x + a.w <= b.x + 1 || b.x + b.w <= a.x + 1 || a.y + a.h <= b.y + 1 || b.y + b.h <= a.y + 1;
function check(name, s, want) {
  const where = `${s.skin ? "스킨" : "원작"} ${name}`;
  assert.deepEqual(Array.from(s.ctx.__TOUQI_MODS__.getStatus().errors), [], where);
  const btns = kids(s).filter((n) => n._touqiLabel).map((n) => ({ is: n._touqiLabel, x: n.x, y: n.y, w: n.width, h: n.height }));
  if (want.length) assert.deepEqual(btns.map((b) => b.is).sort(), want.slice().sort(), where);
  // 글줄의 위아래에는 빈자리가 있어서 글자 크기만큼만 겹침을 봐요
  const texts = kids(s).filter((n) => String(n.text || "").trim()).map((n) => ({ is: n.text, x: n.x, y: n.y + (n.textHeight - n.size) / 2, w: n.textWidth, h: n.size }));
  for (const b of btns.concat(texts)) assert.ok(b.x >= 0 && b.y >= 0 && b.x + b.w <= 960 && b.y + b.h <= 540, `${where}: 화면 밖 ${b.is}`);
  btns.forEach((a, i) => btns.slice(i + 1).forEach((b) => assert.ok(apart(a, b), `${where}: 단추 겹침 ${a.is} ${b.is}`)));
  if (!want.length) return; // 설정 창의 줄 배치는 button_sizes.js 와 modal_room_suites.js 가 봐요
  texts.forEach((a, i) => texts.slice(i + 1).forEach((b) => assert.ok(apart(a, b), `${where}: 글 겹침 ${a.is} / ${b.is}`)));
  if (s.skin) for (const t of texts) for (const b of btns) {
    const inside = t.x >= b.x && t.x + t.w <= b.x + b.w && t.y >= b.y && t.y + t.h <= b.y + b.h;
    assert.ok(inside ? t.is === b.is : apart(t, b), `${where}: 단추와 글 겹침 ${t.is} / ${b.is}`);
  }
  if (/^link-(waiting|confirm|online)$/.test(name)) {
    const shown = texts.map((t) => t.is).join("").toLowerCase();
    assert.match(s.skin ? texts.filter((t) => /^[0-9a-f]$/.test(t.is)).map((t) => t.is).join("") : shown, s.skin ? /^[0-9a-f]{6}$/ : /창 번호 {2}[0-9a-f]{6}/, where);
    if (!s.skin) assert.ok(texts.find(t => t.is.startsWith("창 번호")).h >= 22, where);
  }
}

// 방향키만으로 단추마다 갈 수 있고, 확인 키가 누름과 같은 일을 해요
function walk(name, skin, open, want) {
  const seen = new Set();
  for (const path of [[], ["left"], ["right"], ["up"], ["down"], ["up", "left"], ["up", "right"], ["down", "left"], ["down", "right"], ["right", "right"]]) {
    const s = open(boot(name, skin));
    s.key("up");
    path.forEach((k) => s.key(k));
    const ring = kids(s);
    // 테는 단추 바로 뒤(스킨) · 바로 앞(원작)에 그려요
    want.forEach((label) => {
      const b = s.ui.btn(label), at = ring.indexOf(b);
      const near = ring.slice(Math.max(0, at - 2), at + 2).filter((n) => n._kind === "graphic" || n.rect || (n.url && n.url.info));
      if (near.some((n) => { const r = n.rect || n.url.info; return r[0] === b.x - 3 && r[1] === b.y - 3 && r[2] === b.width + 6; })) seen.add(label);
    });
  }
  assert.deepEqual([...seen].sort(), want.slice().sort(), `${skin ? "스킨" : "원작"} ${name}: 키보드로 못 가는 단추가 있어요`);
}

// ---- 그림에 쓸 목록 ----
const flat = (list, dx, dy, alpha = 1) => list.filter((c) => c.visible !== false).flatMap((c) => {
  const ca = alpha * (c.alpha === undefined ? 1 : c.alpha);
  if (c._kind === "graphic") {
    const now = c.url ? { rect: c.url.info, shape: c.url.type, color: c.url.color } : c;
    const col = { r: now.color.r, g: now.color.g, b: now.color.b, a: Math.round(now.color.a * ca) };
    return [{ rect: [now.rect[0] + dx + (c.x || 0), now.rect[1] + dy + (c.y || 0), now.rect[2] * (c.sx || 1), now.rect[3] * (c.sy || 1)], r: now.shape === 4 ? now.rect[4] : 0, color: col }];
  }
  if (c.childList) return flat(c.childList, dx + c.x, dy + c.y, ca);
  if (c.text !== undefined) return [{ text: c.text, x: c.x + dx, y: c.y + dy, size: c.size, color: c.element.color, a: ca, w: c.element.text === c.text ? c.textWidth : 0 }];
  return c.imageUrl ? [{ image: c.imageUrl, x: c.x + dx, y: c.y + dy, scale: c.scale_x, grid: c.grid && [c.width, c.height] }] : [];
});

const out = {};
const failed = [];
let count = 0;
for (const skin of [true, false]) {
  for (const [name, [open, ...want]] of Object.entries({ ...LINK, ...OTHER })) {
    try {
      const s = open(boot(name, skin));
      out[`${skin ? "" : "plain-"}${name}`] = flat(kids(s), 0, 0);
      if (process.env.DIALOG_OUT) { assert.deepEqual(Array.from(s.ctx.__TOUQI_MODS__.getStatus().errors), [], name); continue; }
      check(name, s, want);
      if (want.length) walk(name, skin, open, want);
      count++;
    } catch (err) { failed.push(`${skin ? "스킨" : "원작"} ${name}\n${err.stack}`); }
  }
}
if (failed.length) { console.error(failed.join("\n\n")); process.exit(1); }
if (process.env.DIALOG_OUT) {
  out["link-late"] = flat(kids(lateLink(true, true)), 0, 0);
  const s = LINK["link-confirm"][0](stage(true));
  out["link-confirm-key"] = flat(kids(s.key("up").key("up").key("right")), 0, 0);
  fs.writeFileSync(process.env.DIALOG_OUT, JSON.stringify(out));
} else {
  for (const skin of [true, false]) for (const device of ["mouse", "key", "pad"]) {
    pair(enterLink(skin, device), device);
    count++;
  }
  for (const beforeTick of [true, false]) for (const nested of [true, false]) {
    pair(lateLink(beforeTick, nested), "pad");
    count++;
  }
  for (const test of [lateChoice, lateClosed, lateRetry]) { test(); count++; }
}
console.log(JSON.stringify({ ok: true, tests: count }));
