const assert = require("node:assert/strict");
const { buildHarness, FULL_DISK, openTab } = require("./engine_harness.js");
const key = { down: 264, right: 262, left: 263, ok: 257, back: 256 };
const pad = { down: "DPAD_DOWN", right: "DPAD_RIGHT", left: "DPAD_LEFT", ok: "A", back: "B" };
function position(by, first) {
  const ctx = buildHarness({}, FULL_DISK, null, { before(c) { c.OnKeyDown = () => {}; } });
  ctx.oaudio.update();
  const ui = openTab(ctx, "색·효과").press("밝기·색조");
  const send = (name) => {
    for (const status of [first,1-first]) {
      const event = by === "pad" ? { joysticks: [{ [pad[name]]: status === first }] } : { data: [{ key: key[name], status }] };
      ctx.OnKeyDown(JSON.stringify(event));
    }
  };
  send("down"); send("down"); send("right");
  return { ui, send, ctx };
}
let tests = 0;
for (const [device, first] of [["key",1],["key",0],["pad",1]]) {
  {
    const { ui, send } = position(device, first);
    const before = JSON.stringify(ui.sys._touqiModalDraft);
    send("right"); send("right");
    assert.equal(JSON.stringify(ui.sys._touqiModalDraft), before, "막대를 가로질러 옆 열로 갈 때 값이 바뀌었어요.");
    tests++;
  }
  {
    const { ui, send, ctx } = position(device, first);
    const before = ui.sys._touqiModalDraft.dim;
    send("ok"); send("right");
    const edited = ui.sys._touqiModalDraft.dim;
    assert.ok(edited > before, "선택한 막대의 값을 바꾸지 못했어요.");
    send("back");
    assert.ok(ui.sys._touqiModal, "막대 조절을 마칠 때 창이 닫혔어요.");
    send("right"); send("right");
    assert.equal(ui.sys._touqiModalDraft.dim, edited);
    assert.equal(ctx.__storage.touqi_mod_cfg, undefined);
    assert.equal(ctx.__TOUQI_MODS__.getStatus().errors.length, 0);
    tests++;
  }
}
// The paper skin draws its controls relative to the overlay, not to the
// narrower original panel. Drag at the actual painted coordinates.
const disk = Object.keys(require("../skins/maedan/skin.json").art).map(n => "Asset/mod/shape_maedan/meok/" + n + ".png");
for (const [width, height, offset] of [[960,540,0], [1280,720,80]]) {
  const cfg = {v:3, shape:"maedan", theme:"meok"};
  const ctx = buildHarness({touqi_mod_cfg:JSON.stringify(cfg)}, disk, null, {
    before(c) {
      c.gGameWidth = width;
      c.gGameHeight = height;
      c.gGameX = offset;
      c.SAL_setElementScale = (el, x, y) => { el.sx=x; el.sy=y; };
      c.SAL_addTouchMove = (el, fn) => { el.touchMove = fn; };
    }
  });
  ctx.oaudio.update();
  const ui = openTab(ctx, "tab:screen");
  const modal = ui.sys._touqiModal;
  const bar = modal.childList.find(c => c.rect?.[2] > 200 && c.rect[3] === 1.5).rect;
  const point = t => ({x:modal.x + bar[0] + t * bar[2], y:bar[1] + 1});
  modal.element.touchDowns[0](point(0));
  assert.equal(ui.sys._touqiModalDraft.dialogOpacity, 60);
  modal.element.touchMove(point(.5));
  ctx.oaudio.update();
  assert.equal(ui.sys._touqiModalDraft.dialogOpacity, 80);
  assert.equal(ctx.__TOUQI_MODS__.getActiveCfg().dialogOpacity, 80);
  modal.element.touchMove(point(1));
  modal.element.touchUps[0](point(1));
  ctx.oaudio.update();
  assert.equal(ui.sys._touqiModalDraft.dialogOpacity, 100);
  ui.press("close");
  assert.equal(ctx.__storage.touqi_mod_cfg, JSON.stringify(cfg));
  assert.deepEqual(Array.from(ctx.__TOUQI_MODS__.getStatus().errors), []);
  tests++;
}
console.log(JSON.stringify({ok: true, tests}));
