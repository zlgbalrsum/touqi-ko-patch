"use strict";
// 설정 창 맨 아래의 도움말이 옆 단추를 덮지 않는지 봐요. 부르는 쪽은 test_note_fit.py 예요
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");

const MEASURE = (text, size) => [...text].reduce((n, ch) => n + (ch.charCodeAt(0) > 0x2000 ? 1 : ch === " " ? 0.36 : 0.56), 0) * size;
const apart = (a, b) => a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
const failed = [];
let seen = 0;

function check(where, ui, help) {
  const kids = Array.from(ui.sys._touqiModal.childList);
  const btns = kids.filter((n) => n._touqiLabel).map((n) => ({ is: n._touqiLabel, x: n.x, y: n.y, w: n.width, h: n.height }));
  const notes = kids.filter((n) => String(n.text || "").trim() && n.y >= 464).map((n) => ({ is: n.text, x: n.x, y: n.y, w: n.textWidth, h: n.size, size: n.size }));
  if (help && notes.map((n) => n.is).join(" ") !== help) failed.push(`${where}: 도움말이 다 안 보여요 ${JSON.stringify(notes.map((n) => n.is))}`);
  for (const t of notes) {
    if (t.size < 11) failed.push(`${where}: 글자가 너무 작아요 ${t.size}`);
    if (t.y + t.h > 536) failed.push(`${where}: 창 아래로 나가요`);
    for (const b of btns) if (!apart(t, b)) failed.push(`${where}: 「${t.is}」 가 「${b.is}」 단추를 덮어요`);
    for (const o of notes) if (o !== t && !apart(t, o)) failed.push(`${where}: 도움말끼리 겹쳐요`);
  }
  seen++;
}

const ctx = buildHarness({}, FULL_DISK, null, { before(c) {
  c.SAL_getTextSize = (el) => [MEASURE(String(el.text || ""), el.size || 20), Math.round((el.size || 20) * 1.3)];
} });
const ui = openTab(ctx);
const api = ctx.__TOUQI_MODS__;
const labels = Object.fromEntries(api.schema.options.map((o) => [o.key, o]));
for (const tab of ["스킨", "글자", "화면", "색·효과", "편의"]) {
  if (!ui.btn(tab)) continue;
  ui.press(tab);
  for (const page of tab === "글자" ? ["기본", "배치", "먹선"] : tab === "색·효과" ? ["공포·속도", "밝기·색조"] : [""]) {
    if (page) ui.press(page);
    check(`${tab} ${page}`, ui);
    // 막대 옆의 ＋ 와 고르는 단추를 전부 눌러 봐요
    const count = ui.sys._touqiModal.childList.filter((n) => n && n._touqiLabel && n.y >= 264 && n.y < 460).length;
    for (let i = 0; i < count; i++) {
      const it = ui.sys._touqiModal.childList.filter((n) => n && n._touqiLabel && n.y >= 264 && n.y < 460)[i];
      if (!it || /소탭|공포·속도|밝기·색조/.test(it._touqiLabel)) continue;
      const before = JSON.stringify(ui.sys._touqiModalDraft);
      it._touqiClick();
      const after = ui.sys._touqiModalDraft;
      const was = JSON.parse(before);
      const key = Object.keys(after).filter((k) => labels[k] && JSON.stringify(after[k]) !== JSON.stringify(was[k]));
      check(`${tab} ${page} ${it._touqiLabel} ${key}`, ui, key.length === 1 && key[0] !== "shape" && labels[key[0]].type === "range" ? labels[key[0]].help : "");
    }
  }
}

// 스킨 창의 도움말은 오른쪽 줄 아래에 있어요. 화면 밖으로 나가거나 줄의 단추 · 견본에 닿지 않아요
const art = Object.keys(require("../skins/maedan/skin.json").art).map((n) => `Asset/mod/shape_maedan/meok/${n}.png`);
const skin = buildHarness({ touqi_mod_cfg: JSON.stringify({ v: 3, shape: "maedan", theme: "meok" }) }, FULL_DISK.concat(art), null, { before(c) {
  c.SAL_getTextSize = (el) => [MEASURE(String(el.text || ""), el.size || 20), Math.round((el.size || 20) * 1.3)];
  c.SAL_setElementScale = (el, x, y) => { el.sx = x; el.sy = y; };
} });
const strip = openTab(skin);
strip.press("tab:text");
const ids = new Set();
const look = (where) => {
  const kids = Array.from(strip.sys._touqiModal.childList);
  const notes = kids.filter((n) => String(n.text || "").trim() && n.y > 338 && n.y < 384 && n.x >= 300);
  const btns = kids.filter((n) => n._touqiLabel);
  for (const n of notes) {
    const t = { x: n.x, y: n.y + (n.textHeight - n.size) / 2, w: n.textWidth, h: n.size };
    if (t.x + t.w > 960) failed.push(`스킨 ${where}: 「${n.text}」 가 화면 밖으로 나가요 ${Math.round(t.x + t.w)}`);
    if (t.y + t.h > 384) failed.push(`스킨 ${where}: 「${n.text}」 가 아래 견본에 닿아요`);
    for (const b of btns) if (!apart(t, { x: b.x, y: b.y, w: b.width, h: b.height })) failed.push(`스킨 ${where}: 「${n.text}」 가 ${b._touqiLabel} 에 닿아요`);
  }
  ids.add(notes.map((n) => n.text).join(" "));
  seen++;
};
for (const page of [0, 1, 2]) {
  strip.press(`letters:${page}`);
  const labels2 = strip.sys._touqiModal.childList.map((n) => (n && n._touqiLabel) || "").filter((id) => /:/.test(id) && !/^(tab|letters|look|bundle)|:list$/.test(id));
  for (const id of new Set(labels2)) { strip.press(id); look(id); }
  const bars = strip.sys._touqiModal.childList.filter((c) => c.rect && c.rect[2] > 200 && c.rect[3] === 1.5).map((c) => c.rect);
  bars.forEach((bar, i) => {
    const el = strip.sys._touqiModal.element;
    el.touchDowns[0]({ x: bar[0] + bar[2] * 0.8, y: bar[1] + 1 });
    el.touchUps[0]({});
    skin.oaudio.update();
    look(`${page}쪽 ${i}번째 막대`);
  });
}
for (const o of api.schema.options) if (o.type === "range" && o.tab === "text" && o.help) assert.ok([...ids].includes(o.help), "안 눌러 본 막대: " + o.label + [...ids].join("/"));
assert.deepEqual([...new Set(failed)], []);
assert.ok(seen > 40, String(seen));
console.log(JSON.stringify({ ok: true, seen }));
