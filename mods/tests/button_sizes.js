// 두칠 설정 창 다섯 탭과 두 소탭을 합성 엔진에서 재요. 실제 게임·저장본은 열지 않아요.
const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");
const values = require("../look/look.json").controls;
const height = values.height;
const tabs = ["스킨", "글자", "화면", "색·효과", "편의"];
const shapes = ["original"];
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
      if (!track || track.rect[2] !== values.switchW ||
          track.rect[3] !== values.switchH) add(name, "스위치 크기");
    }
    for (const text of b.childList.filter(c => c.text)) {
      if (text.x < 0 || text.y < 0 || text.x + text.textWidth > b.width + 1 ||
          text.y + text.textHeight > b.height + 1) add(name, "글자가 잘리는 단추 " + b._touqiLabel);
    }
  });
}
for (const shape of shapes) {
  const data = { v: 2, eyes: {}, skin: {}, audio: null, have: ["shape_maedan"] };
  const ctx = buildHarness({touqi_mod_cfg: JSON.stringify({ shape })}, FULL_DISK, data);
  const ui = openTab(ctx);
  const entry = ui.sys._touqiModBtn;
  const faces = entry.childList.filter(c => c._kind === "graphic" && c.color.a > 1);
  const visible = Math.max(...faces.map(c => c.rect[1] + c.rect[3])) - Math.min(...faces.map(c => c.rect[1]));
  if (visible !== height) add(shape,"진입 단추 보이는 높이 " + visible);
  if (entry.height < values.tap) add(shape, "원래 누름 면적 손실");
  if (entry._touqiEntryShape !== shape) add(shape,"다른 꼴");
  for (const label of tabs) {
    ui.press(label);
    check(ui,shape + "/" + label);
    if (label === "색·효과") {
      ui.press("밝기·색조");
      check(ui,shape + "/밝기·색조");
    }
  }
  assert.deepEqual(Array.from(ctx.__TOUQI_MODS__.getStatus().errors), []);
}
// 두칠 테마 스킨의 동작 단추도 종이와 누름 영역이 같고, 되물을 때 자리가 그대로여야 해요.
{
  const shape = require("../skins/maedan/skin.json");
  const disk = Object.keys(shape.art).map(n => "Asset/mod/shape_maedan/meok/" + n + ".png");
  const cfg = {v:3, shape:"maedan", theme:"meok"};
  const ctrl = {before(c) {
    c.SAL_setElementScale = (item, sx, sy) => { item.sx = sx; item.sy = sy; };
  }};
  const ctx = buildHarness({touqi_mod_cfg:JSON.stringify(cfg)}, disk, null, ctrl);
  ctx.oaudio.update();
  const ui = openTab(ctx);
  const actions = ["apply", "close", "resetTab", "resetAll"];
  function measure(ids) {
    const rows = ui.sys._touqiModal.childList;
    const spots = ids.map(id => {
      const item = ui.btn(id);
      assert.ok(item, id);
      const {x,y,width:w,height:h} = item;
      const paper = rows.find(c => c.x === x && c.y === y && /chip-(red|dark)\.png$/.test(c.imageUrl));
      assert.ok(paper, id + " 누르는 자리에 종이가 없어요");
      assert.deepEqual([paper.width, paper.height], [w,height]);
      assert.equal(h, height);
      const label = rows[rows.indexOf(item) - 1];
      assert.ok(label.text && label.x >= x && label.x + label.textWidth <= x + w, id + " 글자 넘침");
      assert.ok(label.y >= y && label.y + label.textHeight <= y + h, id + " 높이 넘침");
      return {x,y,width:w,height:h};
    });
    spots.forEach((a, i) => spots.slice(i + 1).forEach(b => assert.ok(!overlap(a, b), "동작 단추가 겹쳐요")));
    return spots;
  }
  for (const key of ["skin","text","effect","screen","ease"]) {
    ui.press("tab:" + key);
    measure(actions);
    cases.push({name:"maedan/"+key,count:actions.length});
  }
  ui.press("tab:skin");
  const all = [...actions, ...[1,2,3].flatMap(i => ["look"+i+":save","look"+i+":load"])];
  const before = measure(all);
  ui.press("look1:save").press("look1:save");
  assert.ok(ui.texts().some(t => t.includes("내 판 1에 담긴 것을 덮어쓸까요?")));
  assert.deepEqual(measure(all), before);
  for (const id of ["resetTab","resetAll"]) {
    ui.press(id);
    assert.deepEqual(measure(all), before);
  }
  ui.press("paused:true").press("close");
  assert.ok(ui.texts().includes("그냥 닫기"));
  assert.deepEqual(measure(all), before);
  ui.press("close");
  assert.ok(!ui.sys._touqiModal);
  assert.deepEqual(Array.from(ctx.__TOUQI_MODS__.getStatus().errors), []);
}
console.log(JSON.stringify({ok:!errors.length, tests:cases.length, cases, sizes, errors:errors.length, first:errors.slice(0,18)}));
if (errors.length) process.exitCode=1;
