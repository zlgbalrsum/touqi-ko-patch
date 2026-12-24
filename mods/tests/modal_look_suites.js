"use strict";
// 게임 안 [모드 설정] 창의 색 · 도장 · 넘침. 부르는 쪽은 test_modal_look.py 예요
//   LOOK_CASE = { hues: 색 원본(modal_look.window_source().hues), picked: 바깥 창에서 고른 색, pictures: 구운 그림 이름들 }
const assert = require("assert");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");

const CASE = JSON.parse(process.env.LOOK_CASE);
const PICTURES = CASE.pictures.map((n) => `Asset/mod/preview/${n}`);
const TABS = ["스킨", "글자", "화면", "색·효과", "편의"];
const DISK = [...FULL_DISK, ...["princess", "daylight", "pastel", "eyeease", "night"].map((t) => `Asset/mod/skin_${t}/skin_setting.png`)];
const tests = {};

const hex = (c) => "#" + [c.r, c.g, c.b].map((n) => n.toString(16).padStart(2, "0")).join("");
function open(cfg = {}, disk = DISK.concat(PICTURES)) {
  const ctx = buildHarness({ touqi_mod_cfg: JSON.stringify(cfg) }, disk);
  ctx.oaudio.update();
  return { ctx, ui: openTab(ctx) };
}
const kids = (ui) => ui.sys._touqiModal.childList;
// 창 틀: 화면을 덮는 막 다음이 그림자 · 테 · 종이예요
const frame = (ui) => {
  const g = kids(ui).filter((c) => c._kind === "graphic");
  return { drop: hex(g[1].color), edge: hex(g[2].color), paper: hex(g[3].color) };
};
const wants = (hue, tone) => { const c = CASE.hues[hue][tone]; return { drop: c.drop, edge: c.edge, paper: c.paper }; };
const flat = (list) => list.flatMap((n) => [n, ...(n.childList ? flat(n.childList) : [])]);
const pictures = (ui) => flat(kids(ui)).filter((n) => String(n.imageUrl || "").includes("/look-")).map((n) => n.imageUrl.split("/").pop());
const noErrors = (ctx) => assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);

tests["창 색은 색 원본의 값 그대로이고, 스킨을 바꿔도 색은 안 바뀌어요"] = () => {
  for (const hue of Object.keys(CASE.hues)) for (const tone of ["day", "night"]) for (const theme of ["original", "princess", "night"]) {
    const { ctx, ui } = open({ theme, modalHue: hue, modalTone: tone });
    assert.deepStrictEqual(frame(ui), wants(hue, tone), `${hue} ${tone} ${theme}`);
    noErrors(ctx);
  }
};

tests["창 뒤의 막도 색 원본의 값이에요"] = () => {
  for (const tone of ["day", "night"]) {
    const c = kids(open({ modalHue: "jusa", modalTone: tone }).ui).find((n) => n._kind === "graphic").color;
    assert.deepStrictEqual([hex(c), c.a], [CASE.hues.jusa[tone].veil, CASE.hues.jusa[tone].veilAlpha]);
  }
};

tests["처음 값: 바깥 창에서 고른 색을 쓰고, 낮밤은 스킨 밝기를 따라요"] = () => {
  for (const [theme, tone] of [["original", "night"], ["eyeease", "night"], ["night", "night"], ["princess", "day"], ["daylight", "day"], ["pastel", "day"]]) {
    assert.deepStrictEqual(frame(open({ theme }).ui), wants(CASE.picked, tone), theme);
  }
  assert.deepStrictEqual(frame(open({ theme: "princess", paused: true }).ui), wants(CASE.picked, "night"), "모드가 쉬면 원작이 보이니 밤이에요");
};

tests["모드가 쉬는 중(두 번 멈춤)에도 창이 열리고, 밝은 스킨을 고르면 견본과 창이 함께 낮이 돼요"] = () => {
  const version = buildHarness({}, []).__TOUQI_MODS__.version;
  const store = { touqi_mod_cfg: JSON.stringify({ theme: "night" }), touqi_mod_boot: JSON.stringify({ n: 2, v: version }) };
  const ctx = buildHarness(store, DISK.concat(PICTURES));
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().safeMode, true);
  const ui = openTab(ctx);
  assert.ok(ui.texts().includes("모드 쉬는 중"));
  assert.deepStrictEqual(frame(ui), wants(CASE.picked, "night"));
  ui.press("공주풍");
  assert.deepStrictEqual(frame(ui), wants(CASE.picked, "day"));
  noErrors(ctx);
};

tests["이 탭 처음 값으로: 스킨 탭에서만 창 색이 돌아가요"] = () => {
  const { ctx, ui } = open({ theme: "night", modalHue: "ikki", modalTone: "day" });
  ui.press("편의").press("이 탭 처음 값으로");
  assert.deepStrictEqual(frame(ui), wants("ikki", "day"));
  ui.press("스킨").press("이 탭 처음 값으로");
  assert.deepStrictEqual(frame(ui), wants(CASE.picked, "night"));
  noErrors(ctx);
};

tests["키보드로 고른 자리의 테는 바탕과 구별되는 색이에요(머리띠 위와 종이 위)"] = () => {
  const ctx = buildHarness({ touqi_mod_cfg: JSON.stringify({ modalHue: "jusa", modalTone: "day" }) }, DISK.concat(PICTURES), null, { before: (c) => { c.OnKeyDown = () => {}; } });
  ctx.oaudio.update();
  const ui = openTab(ctx);
  const tap = (key) => [1, 0].forEach((status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key, status }] })));
  const c = CASE.hues.jusa.day;
  const ring = (label) => { // 단추 바로 앞의 둘이 테와 틈이에요
    const at = kids(ui).findIndex((n) => n._touqiLabel === label);
    return kids(ui).slice(at - 2, at).map((n) => n._kind === "graphic" && hex(n.color));
  };
  tap(265); // 위
  assert.deepStrictEqual(plain(ring("쓰기")), [c.focus, c.paper]);
  tap(265);
  assert.deepStrictEqual(plain(ring("글자")), [c.stripText, c.strip]);
  noErrors(ctx);
};

tests["옛 저장본과 모르는 색 이름은 처음 값으로 열려요"] = () => {
  for (const cfg of [{ v: 2, theme: "night" }, { theme: "night", modalHue: "없는색", modalTone: 7 }, { theme: "night", modalHue: null }]) {
    const { ctx, ui } = open(cfg);
    assert.deepStrictEqual([ctx.__TOUQI_MODS__.getCfg().modalHue, ctx.__TOUQI_MODS__.getCfg().modalTone], ["auto", "auto"]);
    assert.deepStrictEqual(frame(ui), wants(CASE.picked, "night"));
  }
};

tests["고르면 창이 바로 바뀌고, 적용해야 저장돼요. 내 판을 불러와도 창 색은 그대로예요"] = () => {
  const { ctx, ui } = open({ theme: "night" });
  ui.pick("창 색", "이끼 초록").pick("창 낮밤", "낮");
  assert.deepStrictEqual(frame(ui), wants("ikki", "day"));
  assert.strictEqual(ctx.__TOUQI_MODS__.getCfg().modalHue, "auto");
  ui.press("적용");
  assert.strictEqual(JSON.parse(ctx.__storage.touqi_mod_cfg).modalHue, "ikki");
  ui.pick("내 판 1", "지금 모습 담기");
  ui.pick("창 색", "주사").pick("내 판 1", "불러오기");
  assert.deepStrictEqual(frame(ui), wants("jusa", "day"));
  noErrors(ctx);
};

tests["도장 · 아이콘은 고른 색의 그림을 절반 크기로 놓고, 고른 것마다 도장이 하나예요"] = () => {
  const { ui } = open({ theme: "night", modalHue: "jijeon", modalTone: "day" });
  const names = pictures(ui);
  assert.ok(names.every((n) => n.startsWith("look-jijeon-") && CASE.pictures.includes(n)), names.join());
  for (const n of ["seal", "close", "tab-brush", "tab-book", "tab-blind", "tab-lantern", "tab-incense"]) assert.strictEqual(names.filter((x) => x === `look-jijeon-${n}.png`).length, 1, n);
  // 스킨 수에 따라 「창 낮밤」 이 다음 쪽으로 넘어가서, 이 쪽에 보이는 줄만 세요
  const rows = ui.texts().filter((t) => ["모드", "꼴", "색 스킨", "창 색", "창 낮밤"].includes(t)).length;
  assert.ok(rows >= 2);
  assert.strictEqual(names.filter((n) => n === "look-jijeon-stamp-day.png").length, rows);
  assert.ok(flat(kids(ui)).filter((n) => String(n.imageUrl || "").includes("/look-")).every((n) => n.scale_x === 0.5 && n.scale_y === 0.5));
};

tests["구운 그림이 없어도 창이 열리고, 빈자리를 두지 않아요"] = () => {
  const { ctx, ui } = open({ theme: "night" }, DISK);
  for (const tab of TABS) ui.press(tab);
  assert.deepStrictEqual(plain(pictures(ui)), []);
  const close = ui.btn("닫기");
  const label = close.childList.find((c) => c.text);
  assert.ok(Math.abs(label.x + label.textWidth / 2 - close.width / 2) <= 1, "글자가 가운데예요");
  assert.strictEqual(kids(ui).find((c) => c.text === "모드 설정").x, 30 + 26);
  noErrors(ctx);
};

tests["글자가 단추와 제 칸을 넘치지 않아요(색 · 그림 있을 때와 없을 때 · 다섯 탭 모든 쪽 · 펼친 목록)"] = () => {
  const check = (ui, where) => {
    for (const c of kids(ui)) {
      if (c._touqiLabel) {
        const label = c.childList.find((x) => x.text !== undefined);
        assert.ok(label.x >= 4 && label.x + label.textWidth <= c.width - 4 && label.y >= 0 && label.y + label.textHeight <= c.height, `${where}: ${c._touqiLabel}`);
        const pic = c.childList.find((x) => x.imageUrl);
        if (pic) assert.ok(pic.x >= 4 && pic.x + 18 <= label.x, `${where}: ${c._touqiLabel} 앞 그림`);
        const chip = c.childList.find((x) => x._kind === "graphic" && x.rect[3] === 9);
        if (chip) assert.ok(label.y + label.textHeight <= chip.rect[1] + 2, `${where}: ${c._touqiLabel} 색 띠`);
      } else if (c.text && !c.useBitmapFont && c.y >= 20 + 112 && c.y < 20 + 384 && c.x < 234) {
        assert.ok(c.x + c.textWidth <= 234, `${where}: 줄 이름 ${c.text}`);
      }
    }
  };
  for (const disk of [DISK, DISK.concat(PICTURES)]) {
    const { ctx, ui } = open({ theme: "night" }, disk);
    for (const tab of TABS) {
      ui.press(tab);
      const pages = ui.texts().map((t) => /^1 \/ (\d+)$/.exec(t)).find(Boolean);
      for (let p = 1; p <= (pages ? Number(pages[1]) : 1); p++) {
        if (p > 1) ui.btns("▶").at(-1)._touqiClick();
        check(ui, `${tab} ${p}`);
      }
    }
    // 고르면 도장이 붙어 자리가 좁아져요. 고를 수 있는 것을 하나씩 다 골라 봐요
    for (const o of ctx.__TOUQI_MODS__.schema.options.filter((x) => ["theme", "modalHue", "modalTone", "font"].includes(x.key))) {
      ui.press(o.key === "font" ? "글자" : "스킨");
      const values = o.values.filter((x) => x.ready !== false);
      ui.pick(o.label, values[0].text); // 그 줄이 있는 쪽으로
      for (const v of values) {
        const row = kids(ui).find((c) => c.text === o.label);
        ui.btns(v.text).find((b) => b.y >= row.y - 20)._touqiClick();
        assert.strictEqual(ui.sys._touqiModalDraft[o.key], v.value);
        check(ui, `${o.label} ${v.text}`);
      }
    }
    ui.press("화면").press("스킨 따라");
    check(ui, "펼친 목록");
    ui.press("스킨").press("전부 처음 값으로");
    check(ui, "한 번 더 묻기");
    noErrors(ctx);
  }
};

tests["골라서 도장이 붙어도 글자가 안 줄어요(단추를 펼쳐 보이는 모든 항목)"] = () => {
  const { ctx, ui } = open({ theme: "night" });
  const small = [];
  const schema = ctx.__TOUQI_MODS__.schema;
  const count = (o) => (o.values || []).filter((x) => x.ready !== false).length;
  const rows = schema.options.filter((o) => o.type === "choice" && o.ready !== false && (count(o) <= 4 || ["theme", "font"].includes(o.key)));
  assert.ok(rows.length >= 12);
  for (const o of rows) {
    ui.press(schema.tabs.find((t) => t.id === o.tab).label);
    const values = o.values.filter((x) => x.ready !== false);
    ui.pick(o.label, values[0].text);
    for (const v of values) {
      const row = kids(ui).find((c) => c.text === o.label);
      ui.btns(v.text).find((b) => b.y >= row.y - 20)._touqiClick();
      const again = kids(ui).find((c) => c.text === o.label);
      const btn = ui.btns(v.text).find((b) => b.y >= again.y - 20);
      assert.ok(btn.childList.some((c) => String(c.imageUrl || "").includes("-stamp-")), v.text);
      const size = btn.childList.find((c) => c.text !== undefined).size;
      if (size < ({ font: 13, softDots: 14 }[o.key] || 16)) small.push(`${o.label} ${v.text} ${size}`); // 글꼴 이름과 「더 부드럽게」 줄은 길어서 조금 봐줘요
    }
  }
  assert.deepStrictEqual(small, []);
};

tests["창 색과 창 낮밤은 늘 같은 쪽에 있어요"] = () => {
  const { ui } = open({ theme: "night" });
  if (!ui.texts().includes("창 색")) ui.btns("▶").at(-1)._touqiClick();
  assert.ok(ui.texts().includes("창 색") && ui.texts().includes("창 낮밤"));
};

tests["색표 자리가 비어도 스킨 색으로 창이 열려요"] = () => {
  const { ctx, ui } = open({ theme: "princess" });
  for (const tab of TABS) ui.press(tab);
  assert.deepStrictEqual(plain(pictures(ui)), []);
  noErrors(ctx);
};

let failed = 0;
let ran = 0;
for (const [name, fn] of Object.entries(tests)) {
  if (CASE.empty !== name.startsWith("색표 자리가")) continue;
  ran += 1;
  try {
    fn();
  } catch (err) {
    failed += 1;
    console.error(`[FAIL] ${name}\n${err.stack}\n`);
  }
}
if (failed) process.exit(1);
console.log(JSON.stringify({ ok: true, tests: ran }));
