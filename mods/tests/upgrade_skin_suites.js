"use strict";
// 모드 설정에서 다시 적용하지 않고, 갱신 직후의 실행 코드를 그대로 써요.
const assert = require("node:assert/strict");
const { buildHarness, openTab, plain } = require("./engine_harness.js");
const disk = JSON.parse(process.env.UPGRADE_SKIN_DISK);
const useDefaultSkin = process.env.UPGRADE_SKIN_ON === "1";
const key = "touqi_mod_cfg";
const skin = { v: 3, theme: "meok", shape: "maedan", replaceEyes: true, qteMult: 2, font: "jua" };
const original = { v: 3, theme: "original", shape: "original", textColor: "mint" };
let tests = 0;
for (const late of [false, true]) {
  for (const [name, stored, enabled, multiplier] of [
    ["저장 전", undefined, useDefaultSkin, useDefaultSkin ? 3 : 1],
    ["저장한 스킨", skin, true, 2],
    ["직접 고른 원작", original, false, 1],
    ["잠시 꺼 둔 모드", { ...skin, paused: true }, false, 1],
  ]) {
    const storage = stored ? { [key]: JSON.stringify(stored) } : {};
    const ctx = buildHarness(storage, disk, null, {
      asyncStorage: late, before(c) { c.SAL_setElementScale = () => {}; },
    });
    const ui = openTab(ctx);
    while (ctx.__late.length) ctx.__late.shift()();
    ctx.oaudio.update();
    const api = ctx.__TOUQI_MODS__, active = api.getActiveCfg(), chosen = api.getCfg();
    const where = name + (late ? " · 늦게 읽음" : " · 바로 읽음");
    assert.equal(active.theme, enabled ? "meok" : "original", where);
    assert.equal(active.qteMult, multiplier, where);
    assert.equal(ui.sys._touqiModBtn._touqiEntryShape, enabled ? "maedan" : "original", where);
    assert.equal(api.resolveModPath("Graphics/UI/frame.png"), enabled ? "Asset/mod/skin_meok/frame.png" : "", where);
    assert.equal(api.resolveModPath("Graphics/oafs/eye.png"), enabled ? "Asset/mod/eyes_meok/eye.png" : "", where);
    if (enabled) {
      assert.ok(ui.btn("tab:skin") && ui.btn("link"), where);
      assert.ok(ui.sys.bg.imageUrl.endsWith("/setting-page.png"), where);
    }
    if (stored) {
      for (const [k, v] of Object.entries(stored)) assert.equal(chosen[k], v, where + " · " + k);
    } else {
      assert.equal(chosen.cautionHints, useDefaultSkin);
      assert.equal(chosen.puzzleMoves, useDefaultSkin);
    }
    assert.equal(ctx.__storage[key], storage[key], where + " · 설정을 덮어썼어요");
    assert.deepEqual(plain(api.getStatus().errors), [], where);
    tests++;
  }
}
console.log(JSON.stringify({ ok: true, tests }));
