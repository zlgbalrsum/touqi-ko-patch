"use strict";
// 게임 안 [모드 설정] 창(안 B)의 색 · 직각 1겹 틀 · 포커스 대비 · 넘침 0. 부르는 쪽은 test_modal_look.py 예요
//   LOOK_CASE = { hues: 색 원본(modal_look.window_source().hues), picked: 바깥 창에서 고른 색, pictures: 구운 그림 이름들 }
const assert = require("assert");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");

const CASE = JSON.parse(process.env.LOOK_CASE);
const PICTURES = CASE.pictures.map((n) => `Asset/mod/preview/${n}`);
const TABS = ["스킨", "글자", "화면", "색·효과", "편의"];
const DISK = [...FULL_DISK, "Asset/mod/skin_meok/skin_setting.png"];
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
const wants = (hue) => { const c = CASE.hues[hue]; return { edge: c.edge, paper: c.paper, strip: c.strip }; };
const flat = (list) => list.flatMap((n) => [n, ...(n.childList ? flat(n.childList) : [])]);
const pictures = (ui) => flat(kids(ui)).filter((n) => String(n.imageUrl || "").includes("/look-")).map((n) => n.imageUrl.split("/").pop());
const noErrors = (ctx) => assert.deepStrictEqual(plain(ctx.__TOUQI_MODS__.getStatus().errors), []);

tests["원작일 때 창 색은 바깥 창에서 고른 색의 원본 값 그대로예요"] = () => {
  const { ctx, ui } = open();
  assert.deepStrictEqual(frame(ui), wants(CASE.picked));
  noErrors(ctx);
};

tests["창 뒤의 막도 색 원본의 값이에요"] = () => {
  const c = kids(open().ui).find((n) => n._kind === "graphic").color;
  assert.deepStrictEqual([hex(c), c.a], [CASE.hues[CASE.picked].veil, CASE.hues[CASE.picked].veilAlpha]);
};

tests["키보드로 고른 자리의 테는 바탕과 구별되는 색이에요(머리띠 위와 종이 위)"] = () => {
  const ctx = buildHarness({ touqi_mod_cfg: JSON.stringify({  }) }, DISK.concat(PICTURES), null, { before: (c) => { c.OnKeyDown = () => {}; } });
  ctx.oaudio.update();
  const ui = openTab(ctx);
  const tap = (key) => [1, 0].forEach((status) => ctx.OnKeyDown(JSON.stringify({ data: [{ key, status }] })));
  const c = CASE.hues[CASE.picked];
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

tests["옛 저장본에 창 색이 남아 있어도 오류 없이 열리고, 없앤 이름은 버려요"] = () => {
  for (const cfg of [{ v: 2 }, { modalHue: "없는색", modalTone: 7 }, { modalHue: null, modalTone: "day" }, { modalHue: "ikki", modalTone: "day" }]) {
    const { ctx, ui } = open(cfg);
    assert.ok(!("modalHue" in ctx.__TOUQI_MODS__.getCfg()) && !("modalTone" in ctx.__TOUQI_MODS__.getCfg()));
    assert.deepStrictEqual(frame(ui), wants(CASE.picked));
    noErrors(ctx);
  }
};

tests["선택 탭에만 밑줄이 있고 도장 그림은 없어요"] = () => {
  const { ctx, ui } = open();
  assert.deepStrictEqual(plain(pictures(ui)), []);
  const underline = (btn) => btn.childList.find((g) => g._kind === "graphic" && g.rect[3] === 3);
  assert.strictEqual(hex(underline(ui.btn("스킨")).color), CASE.hues[CASE.picked].stripIcon);
  assert.ok(!underline(ui.btn("글자")));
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
  for (const theme of ["original", "meok"]) {
  const { ctx, ui } = open({ theme }, DISK.concat(PICTURES));
  for (const tab of TABS) {
    ui.press(tab);
    check(ui, tab);
    if (tab === "색·효과") {
      ui.press("밝기·색조");
      check(ui, "색·효과 밝기·색조");
      ui.press("공포·속도");
    }
  }
  for (const o of ctx.__TOUQI_MODS__.schema.options.filter((x) => x.key === "font")) {
    ui.press("글자");
    for (const v of o.values.filter((x) => x.ready !== false && x.needs !== "fonts/faces")) { // 모음 글꼴은 이 무대에 파일이 없어서 안 골라져요
      ui.press(v.text);
      assert.strictEqual(ui.sys._touqiModalDraft[o.key], v.value);
      check(ui, `${o.label} ${v.text}`);
    }
  }
  ui.press("스킨").press("전체 초기화");
  check(ui, "한 번 더 묻기");
  noErrors(ctx);
  }
};

tests["색표 자리가 비어도 스킨 색으로 창이 열려요"] = () => {
  const { ctx, ui } = open({ theme: "meok" });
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
