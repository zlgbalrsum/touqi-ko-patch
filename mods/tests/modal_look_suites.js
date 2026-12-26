"use strict";
// 게임 안 [모드 설정] 창(안 B)의 색 · 직각 1겹 틀 · 포커스 대비 · 넘침 0. 부르는 쪽은 test_modal_look.py 예요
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
// 안 B 창 틀: 화면을 덮는 막(g[0]) 다음이 1px 직각 외곽선(g[1]=edge) · 본문 바탕(g[2]=paper) · 헤더 띠(g[3]=strip)예요
const frame = (ui) => {
  const g = kids(ui).filter((c) => c._kind === "graphic");
  assert.strictEqual(g[1].shape, 0, "외곽 틀은 직각(r=0)이어야 해요");
  assert.strictEqual(g[2].shape, 0, "본문 바탕은 직각(r=0)이어야 해요");
  return { edge: hex(g[1].color), paper: hex(g[2].color), strip: hex(g[3].color) };
};
const wants = (hue, tone) => { const c = CASE.hues[hue][tone]; return { edge: c.edge, paper: c.paper, strip: c.strip }; };
const flat = (list) => list.flatMap((n) => [n, ...(n.childList ? flat(n.childList) : [])]);
const pictures = (ui) => flat(kids(ui)).filter((n) => String(n.imageUrl || "").includes("/look-")).map((n) => n.imageUrl.split("/").pop());
const noErrors = (ctx) => assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);

tests["창 색은 색 원본의 값 그대로이고, 스킨을 바꿔도 창 색은 안 바뀌어요"] = () => {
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

tests["이 탭 초기화: 스킨 탭에서만 창 색이 돌아가요"] = () => {
  const { ctx, ui } = open({ theme: "night", modalHue: "ikki", modalTone: "day" });
  ui.press("편의").press("이 탭 초기화").press("이 탭 초기화");
  assert.deepStrictEqual(frame(ui), wants("ikki", "day"));
  ui.press("스킨").press("이 탭 초기화");
  assert.deepStrictEqual(frame(ui), wants("ikki", "day"), "확인하기 전까지 고른 색을 지켜요");
  ui.press("이 탭 초기화");
  assert.deepStrictEqual(frame(ui), wants(CASE.picked, "night"));
  noErrors(ctx);
};

tests["키보드로 고른 자리의 테는 바탕과 구별되는 색이에요(머리띠 위와 종이 위)"] = () => {
  const ctx = buildHarness({ touqi_mod_cfg: JSON.stringify({ modalHue: "jusa", modalTone: "day" }) }, DISK.concat(PICTURES), null, { before: (c) => { c.OnKeyDown = () => {}; } });
  ctx.oaudio.update();
  const ui = openTab(ctx);
  const tap = (key) => [1, 0].forEach((status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key, status }] })));
  const c = CASE.hues.jusa.day;
  const ring = (label) => {
    const at = kids(ui).findIndex((n) => n._touqiLabel === label);
    return kids(ui).slice(at - 2, at).map((n) => n._kind === "graphic" && hex(n.color));
  };
  tap(265); // 첫 키: 본문 첫 항목("쓰기") 포커스
  assert.deepStrictEqual(plain(ring("쓰기")), [c.focus, c.paper]);
  tap(265); // 위로 이동: 헤더 탭으로 포커스
  const focusedTab = TABS.find((t) => {
    const r = ring(t);
    return r[0] === c.stripText && r[1] === c.strip;
  });
  assert.ok(focusedTab, "헤더 탭 포커스 링은 stripText/strip 대비색이어야 해요");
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

tests["안 B: 도장/알약 아이콘을 퇴출하고 직각 밑줄형 탭과 왼쪽 색 띠 타일을 써요"] = () => {
  const { ctx, ui } = open({ theme: "night", modalHue: "jijeon", modalTone: "day" });
  // 안 B에서는 18px 붉은 도장/탭 아이콘 박스가 나오지 않아요
  assert.deepStrictEqual(plain(pictures(ui)), []);
  // 선택 탭("스킨")에만 하단 3px 밑줄(stripIcon)이 있어요
  const skinTab = ui.btn("스킨");
  const textTab = ui.btn("글자");
  const underline = (btn) => btn.childList.find((g) => g._kind === "graphic" && g.rect[3] === 3);
  assert.ok(underline(skinTab), "선택 탭에 3px 밑줄이 있어야 해요");
  assert.strictEqual(hex(underline(skinTab).color), CASE.hues.jijeon.day.stripIcon);
  assert.ok(!underline(textTab), "비선택 탭에는 밑줄이 없어요");
  // 색 스킨 타일에 왼쪽 4px 세로 색 띠가 있어요
  const nightTile = ui.btn("밤 판");
  assert.ok(nightTile.childList.some((g) => g._kind === "graphic" && g.rect[2] === 4 && g.rect[3] >= 16));
  noErrors(ctx);
};

tests["글자가 단추와 제 칸을 넘치지 않아요(다섯 탭 · 색·효과 2단 소탭 · 펼친 목록 · 묻기 상태)"] = () => {
  const check = (ui, where) => {
    for (const c of kids(ui)) {
      if (c._touqiLabel) {
        const label = c.childList.find((x) => x.text !== undefined);
        assert.ok(label, `${where}: ${c._touqiLabel} 글자 없음`);
        assert.ok(
          label.x >= 0 && label.x + label.textWidth <= c.width + 2 && label.y >= 0 && label.y + label.textHeight <= c.height + 2,
          `${where}: ${c._touqiLabel} 넘침 label=(${label.x},${label.y},${label.textWidth}x${label.textHeight}) box=${c.width}x${c.height}`
        );
      }
    }
  };
  const { ctx, ui } = open({ theme: "night" }, DISK.concat(PICTURES));
  for (const tab of TABS) {
    ui.press(tab);
    check(ui, tab);
    if (tab === "색·효과") {
      ui.press("밝기·색조");
      check(ui, "색·효과 밝기·색조");
      ui.press("공포·속도");
    }
  }
  for (const o of ctx.__TOUQI_MODS__.schema.options.filter((x) => ["theme", "modalHue", "modalTone", "font"].includes(x.key))) {
    ui.press(o.key === "font" ? "글자" : "스킨");
    for (const v of o.values.filter((x) => x.ready !== false)) {
      ui.pick(o.label, v.text);
      assert.strictEqual(ui.sys._touqiModalDraft[o.key], v.value);
      check(ui, `${o.label} ${v.text}`);
    }
  }
  ui.press("화면").press("스킨 따라");
  check(ui, "펼친 목록");
  ui.press("돌아가기").press("스킨").press("전체 초기화");
  check(ui, "한 번 더 묻기");
  noErrors(ctx);
};

tests["창 색과 창 낮밤은 스킨 탭 한 쪽에 함께 있어요"] = () => {
  const { ui } = open({ theme: "night" });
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
