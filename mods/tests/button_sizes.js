// 두칠 설정 창 다섯 탭과 두 소탭을 합성 엔진에서 재요. 실제 게임·저장본은 열지 않아요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");
const values = require("../look/design-shared.json").values;
const height = values["size.control"];
const tabs = ["스킨", "글자", "화면", "색·효과", "편의"];
const shapes = ["original", "realda", "realna", "realga"];
const cases = [], errors = [], sizes = {};
const add = (name, text) => errors.push(name + " " + text);
const overlap = (a, b) => a.x < b.x + b.width && b.x < a.x + a.width &&
  a.y < b.y + b.height && b.y < a.y + a.height;

function check(ui, name) {
  const rows = ui.sys._touqiModal.childList.filter(c => c && c._touqiLabel);
  assert.ok(rows.length >= 9, name + "에 단추가 보이지 않아요");
  cases.push({ name, count: rows.length });
  rows.forEach((b, i) => {
    sizes[b.height] = (sizes[b.height] || 0) + 1;
    if (b.height !== height) add(name, b._touqiLabel + " 높이 " + b.height);
    if (["+", "-", "◀", "▶"].includes(b._touqiLabel) && b.width !== height)
      add(name, b._touqiLabel + " 너비 " + b.width);
    if (b.x < 0 || b.x + b.width > 960 || b.y < 0 || b.y + b.height > 540)
      add(name, b._touqiLabel + " 화면 밖");
    for (const a of rows.slice(i+1)) {
      if (overlap(a, b)) add(name, a._touqiLabel + "와 " + b._touqiLabel + " 겹침");
    }
    if (b._touqiToggle) {
      const track = b.childList.find(c => c._kind === "graphic" && c.color.a > 1);
      if (!track || track.rect[2] !== values["parts.switch.width"] ||
          track.rect[3] !== values["parts.switch.height"]) add(name, "스위치 크기");
    }
    for (const text of b.childList.filter(c => c.text)) {
      if (text.x < 0 || text.y < 0 || text.x + text.textWidth > b.width + 1 ||
          text.y + text.textHeight > b.height + 1) add(name, "글자가 잘리는 단추 " + b._touqiLabel);
    }
  });
}
for (const [idx,shape] of shapes.entries()) {
  const data = { v: 2, eyes: {}, skin: {}, audio: null, have: shapes.slice(1).map(s=>"shape_"+s) };
  const ctx = buildHarness({touqi_mod_cfg: JSON.stringify({ shape, modalTone: idx%2 ? "night" : "day" })}, FULL_DISK, data);
  const ui = openTab(ctx);
  const entry = ui.sys._touqiModBtn;
  const faces = entry.childList.filter(c => c._kind === "graphic" && c.color.a > 1);
  const visible = Math.max(...faces.map(c => c.rect[1] + c.rect[3])) - Math.min(...faces.map(c => c.rect[1]));
  if (visible !== height) add(shape,"진입 단추 보이는 높이 " + visible);
  if (entry.height < values["size.tap"]) add(shape, "원래 누름 면적 손실");
  if (entry._touqiEntryShape !== shape) add(shape,"다른 꼴");
  for (const label of tabs) {
    ui.press(label);
    check(ui,shape + "/" + label);
    if (label === "색·효과") {
      ui.press("밝기·색조");
      check(ui,shape + "/밝기·색조");
    }
    if (label === "화면") {
      ui.press("스킨 따라");
      check(ui,shape + "/스킨 고르기");
      ui.press("돌아가기");
    }
  }
  assert.deepEqual(Array.from(ctx.__TOUQI_MODS__.getStatus().errors), []);
}
console.log(JSON.stringify({ok:!errors.length, tests:cases.length, cases, sizes, errors:errors.length, first:errors.slice(0,18)}));
if (errors.length) process.exitCode=1;
