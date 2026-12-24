"use strict";
const assert = require("assert");
const { buildHarness, FULL_DISK } = require("./engine_harness.js");

// =========================================================================
// Suite 2: 경로 리다이렉트 우선순위 (eyes > skin > orig), mod/ 자동탐지, 디스크 부재 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  ctx.__TOUQI_MODS__.setCfg({ theme: "princess", replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics\\UI\\设置.png"), "Asset/mod/skin_princess/skin_setting.png");
  assert.strictEqual(ctx.fileListFatoObj("Graphics/UI/设置.png").obj.w, 100);
  assert.strictEqual(ctx.fileListFato("Graphics/Oafs/对话框眼睛/1.png"), "Asset/mod/eyes_princess/34b180a1337d_e451eb37.png");

  ctx.__TOUQI_MODS__.setCfg({ theme: "original", replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics/Oafs/对话框眼睛/1.png"), "https://cdn.orig/graphics/oafs/对话框眼睛/1.png"); // 원작 스킨은 원작 눈알
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");

  ctx.__TOUQI_MODS__.setCfg({ theme: "pastel", replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics/Oafs/对话框眼睛/1.png"), "Asset/mod/eyes_pastel/34b180a1337d_e451eb37.png");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "Asset/mod/skin_pastel/skin_setting.png");

  const ctxModPrefix = buildHarness({}, ["mod/skin_daylight/skin_setting.png"]);
  ctxModPrefix.__TOUQI_MODS__.setCfg({ theme: "daylight" });
  assert.strictEqual(ctxModPrefix.fileListFato("Graphics/UI/设置.png"), "mod/skin_daylight/skin_setting.png");
}

// =========================================================================
// Suite 3: QTE 타임아웃 연장(1x/2x/3x/무제한) + 포럼 626건 보호 + 반전 QTE 보호
// =========================================================================
{
  const ctx = buildHarness({}, []);
  const im = new ctx.IEventMaker();
  const realQteEv = { Code: 1010, Indent: 0, Argv: ["ORGTEXT|2", "1", "0", "0", "1", "限时条A.png", "限时条B.png", "100", "200", "선택A", "", "선택B", ""] };
  const forumAutoEv = { Code: 1010, Indent: 0, Argv: ["ORGTEXT|2", "1", "0", "0", "1", "", "", "0", "0", "포럼자동", "", "ORGTIMEOVER|结束项", ""] };
  const reversedQteByCoord = { Code: 1010, Indent: 0, Argv: ["ORGTEXT|2", "1", "0", "0", "1", "限时条A.png", "限时条B.png", "100", "200", "달리기", "", "ORGTIMEOVER|结束项", ""] };
  const reversedQteByText = { Code: 1010, Indent: 0, Argv: ["ORGTEXT|2", "1", "0", "0", "1", "限时条A.png", "限时条B.png", "100", "200", "奔跑", "", "ORGTIMEOVER|结束项", ""] };
  const qteEx2Ev = { Code: 1011, Indent: 0, Argv: ["2", "1", "0", "0", "2", "限时条A.png", "限时条B.png", "100", "200", "0", "", "0", "0", "0", "0", "옵션1", "", ""] };

  ctx.__TOUQI_MODS__.setCfg({ qteMult: 2, cautionHints: false });
  new im.ITextDifEX(realQteEv, { storyId: 100, pos: 10 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "2");
  assert.strictEqual(realQteEv.Argv[4], "1");

  ctx.__TOUQI_MODS__.setCfg({ qteMult: 3 });
  new im.ITextDifEX(realQteEv, { storyId: 100, pos: 10 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "3");
  new im.ITextDifEX2(qteEx2Ev, { storyId: 100, pos: 11 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "6");

  ctx.__TOUQI_MODS__.setCfg({ qteMult: 0 });
  const infEv = new im.ITextDifEX(realQteEv, { storyId: 100, pos: 10 });
  infEv.init();
  assert.strictEqual(infEv._getFrames().d, -200);
  for (let i = 0; i < 300; i++) infEv.update();
  assert.strictEqual(infEv.finish(), false);

  for (let i = 0; i < 626; i++) {
    new im.ITextDifEX(forumAutoEv, { storyId: 200, pos: i }).init();
    assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "1");
  }
  new im.ITextDifEX(reversedQteByCoord, { storyId: 510, pos: 5906 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "1");
  new im.ITextDifEX(reversedQteByText, { storyId: 999, pos: 1 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[4], "1");
}

// =========================================================================
// Suite 4: 죽음(BE) 선택지 10곳 [신중] / 반전 QTE [주의! 누르지 마세요]
// =========================================================================
{
  const ctx = buildHarness({}, []);
  const im = new ctx.IEventMaker();
  const be101 = { Code: 101, Indent: 0, Argv: ["거절한다", "수락한다"] };
  const beAlready = { Code: 101, Indent: 0, Argv: ["이미 표식 [신중]", "따라간다"] };
  const be510 = { Code: 1010, Indent: 0, Argv: ["ORGTEXT|2", "1", "0", "0", "1", "限时条A.png", "限时条B.png", "0", "0", "달리기", "", "ORGTIMEOVER|结束项", ""] };

  ctx.__TOUQI_MODS__.setCfg({ cautionHints: true, qteMult: 3 });
  new im.ITextDif(be101, { storyId: 39, pos: 151 }).init();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.__logs.choiceCalls.at(-1).argv)), ["거절한다 [신중]", "수락한다 [신중]"]);
  new im.ITextDif(beAlready, { storyId: 139, pos: 126 }).init();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.__logs.choiceCalls.at(-1).argv)), ["이미 표식 [신중]", "따라간다 [신중]"]);
  new im.ITextDifEX(be510, { storyId: 510, pos: 5906 }).init();
  assert.strictEqual(ctx.__logs.choiceCalls.at(-1).argv[9], "달리기 [주의! 누르지 마세요]");

  ctx.__TOUQI_MODS__.setCfg({ cautionHints: false });
  new im.ITextDif(be101, { storyId: 39, pos: 151 }).init();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.__logs.choiceCalls.at(-1).argv)), ["거절한다", "수락한다"]);
}

// =========================================================================
// Suite 5: 공포 완화 off / soft / zero (IShake, IFlash, ISimpleEffect)
// =========================================================================
{
  const ctx = buildHarness({}, []);
  const im = new ctx.IEventMaker();
  const shakeEv = { Code: 302, Indent: 0, Argv: ["8", "5", "0", "120", "8,5,@120"] };
  const flashEv = { Code: 303, Indent: 0, Argv: ["255,0,0", "40", "(255,0,0),@40"] };
  const effOnEv = { Code: 310, Indent: 0, Argv: ["2", "2", "100", "1", "0", "60"] };
  const effType4Ev = { Code: 310, Indent: 0, Argv: ["2", "4", "0", "0", "0", "60"] };
  const effClearEv = { Code: 310, Indent: 0, Argv: ["2", "0", "0", "0", "0", "0"] };

  ctx.__TOUQI_MODS__.setCfg({ horrorCalm: "off", theme: "original" });
  new im.IShake(shakeEv).init();
  new im.IFlash(flashEv).init();
  new im.ISimpleEffect(effOnEv).init();
  assert.strictEqual(ctx.__logs.shakeCalls.at(-1)[0], "8");
  assert.strictEqual(ctx.__logs.flashCalls.at(-1)[0], "255,0,0");

  ctx.__TOUQI_MODS__.setCfg({ horrorCalm: "soft", theme: "princess" });
  new im.IShake(shakeEv).init();
  new im.IFlash(flashEv).init();
  new im.ISimpleEffect(effOnEv).init();
  new im.ISimpleEffect(effType4Ev).init();
  assert.strictEqual(ctx.__logs.shakeCalls.at(-1)[0], "1");
  assert.strictEqual(ctx.__logs.flashCalls.at(-1)[0], "210,150,175");
  assert.strictEqual(ctx.__logs.simpleEffectCalls.at(-2)[2], "30");
  assert.strictEqual(ctx.__logs.simpleEffectCalls.at(-1)[2], "70");

  const bS = ctx.__logs.shakeCalls.length, bF = ctx.__logs.flashCalls.length, bE = ctx.__logs.simpleEffectCalls.length;
  ctx.__TOUQI_MODS__.setCfg({ horrorCalm: "zero" });
  new im.IShake(shakeEv).init();
  new im.IFlash(flashEv).init();
  new im.ISimpleEffect(effOnEv).init();
  assert.strictEqual(ctx.__logs.shakeCalls.length, bS);
  assert.strictEqual(ctx.__logs.flashCalls.length, bF);
  assert.strictEqual(ctx.__logs.simpleEffectCalls.length, bE);
  new im.ISimpleEffect(effClearEv).init();
  assert.strictEqual(ctx.__logs.simpleEffectCalls.length, bE + 1);
}

// =========================================================================
// Suite 6: 오장 퍼즐 vars[812] 5 <-> 9 실시간 분기
// =========================================================================
{
  const ctx = buildHarness({}, []);
  const im = new ctx.IEventMaker();
  const puzzleInit = { Code: 207, Indent: 0, Argv: ["812", "0", "0", "5", "[813：拼图剩余次数]=5", "0"] };
  const puzzleCheck = { Code: 200, Indent: 0, Argv: ["812", "0", "0", "5", "1", "数值：[813：拼图剩余次数] = 5"] };

  ctx.__TOUQI_MODS__.setCfg({ puzzleMoves: false });
  new im.IVar(puzzleInit).init();
  new im.IIF(puzzleCheck).init();
  assert.strictEqual(ctx.__logs.vars[812], 5);
  assert.strictEqual(ctx.__logs.iifResults.at(-1).matched, true);

  ctx.__TOUQI_MODS__.setCfg({ puzzleMoves: true });
  new im.IVar(puzzleInit).init();
  new im.IIF(puzzleCheck).init();
  assert.strictEqual(ctx.__logs.vars[812], 9);
  assert.strictEqual(ctx.__logs.iifResults.at(-1).matched, true);
}

// =========================================================================
// Suite 7: 글자 외곽선 실시간 시그널 (OText · BitmapFont · CMessage · 반투명 보호)
// =========================================================================
{
  const ctx = buildHarness({}, []);
  const expected = [
    [{ textOutline: "off", theme: "original" }, 250],
    [{ textOutline: "standard", theme: "original" }, 255],
    [{ textOutline: "strong", theme: "original" }, 254],
    [{ textOutline: "standard", theme: "princess" }, 253],
    [{ textOutline: "standard", theme: "daylight" }, 252],
    [{ textOutline: "standard", theme: "pastel" }, 251],
    [{ textOutline: "strong", theme: "princess" }, 249],
    [{ textOutline: "strong", theme: "daylight" }, 248],
    [{ textOutline: "strong", theme: "pastel" }, 247],
  ];
  const bf = ctx.BitmapFont.getInstance();
  for (const [patch, expectedAlpha] of expected) {
    ctx.__TOUQI_MODS__.setCfg(patch);
    const glyphEl = bf.findBitmapTxt("가", new ctx.OColorVal(255, 255, 255, 255).getColor());
    assert.strictEqual(glyphEl.color.a, expectedAlpha);
  }
  const semiEl = bf.findBitmapTxt("나", new ctx.OColorVal(255, 255, 255, 128).getColor());
  assert.strictEqual(semiEl.color.a, 128);
}

// =========================================================================
// Suite 9: 무서운 소리(off / mute_horror) — 경로 · 소리 크기
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const SCREAM = "Audio/SE/尖叫.mp3";
  const IMPACT = "Audio/SE/武器 枪 12码短枪单发射击室内靶场 03.mp3";
  const CLICK = "Audio/SE/click-3.mp3";
  const lastSE = () => ctx.__logs.sePlays.at(-1);
  const lastBGS = () => ctx.__logs.bgsPlays.at(-1);

  // 1) 원작: 경로도 소리 크기도 그대로
  ctx.__TOUQI_MODS__.setCfg({ cuteAudio: "off" });
  assert.strictEqual(ctx.fileListFato(CLICK), "https://cdn.orig/audio/se/click-3.mp3");
  assert.strictEqual(ctx.fileListFato(SCREAM), "https://cdn.orig/audio/se/尖叫.mp3");
  const impactUrl = ctx.fileListFato(IMPACT);
  ctx.oaudio.playSE(impactUrl, 100);
  assert.strictEqual(lastSE().vol, 100);

  // 2) 공포음 무음: 비명 · 심장 소리는 무음 파일, 큰 충격음은 25%, 단추 소리는 원작 그대로
  ctx.__TOUQI_MODS__.setCfg({ cuteAudio: "mute_horror" });
  assert.strictEqual(ctx.fileListFato(CLICK), "https://cdn.orig/audio/se/click-3.mp3");
  ctx.oaudio.playSE(ctx.fileListFato(CLICK), 80);
  assert.strictEqual(lastSE().vol, 80);
  assert.strictEqual(ctx.fileListFato(SCREAM), "Asset/mod/audio/silence.mp3");
  ctx.oaudio.playSE("Asset/mod/audio/silence.mp3", 100);
  assert.strictEqual(lastSE().vol, 0);
  for (const bgs of ["Audio/BGS/心跳 (2).mp3", "Audio/BGS/尖叫.mp3"]) {
    ctx.oaudio.playBGS(bgs, 100);
    assert.deepStrictEqual([lastBGS().resolved, lastBGS().vol], ["Asset/mod/audio/silence.mp3", 0]);
  }
  ctx.oaudio.playSE(ctx.fileListFato(IMPACT), 100);
  assert.strictEqual(lastSE().vol, 25);

  // 3) 무음 파일이 없는 PC 에서는 경로가 원작이에요. 배경음은 소리만 꺼요
  const bare = buildHarness({}, []);
  bare.__TOUQI_MODS__.setCfg({ cuteAudio: "mute_horror" });
  assert.strictEqual(bare.fileListFato(SCREAM), "https://cdn.orig/audio/se/尖叫.mp3");
  bare.oaudio.playBGS("Audio/BGS/尖叫.mp3", 100);
  assert.strictEqual(bare.__logs.bgsPlays.at(-1).vol, 0);

  // 4) 옛 판의 「귀엽게」는 없어졌으니, 공포음을 가려 주던 뜻만 이어받아요
  const old = buildHarness({ touqi_mod_cfg: JSON.stringify({ cuteAudio: "cute" }) }, FULL_DISK);
  assert.strictEqual(old.__TOUQI_MODS__.getCfg().cuteAudio, "mute_horror");
  assert.strictEqual(old.fileListFato(CLICK), "https://cdn.orig/audio/se/click-3.mp3");
}

// =========================================================================
// Suite 10: 없앤 꾸미기 — 옛 저장본과 옛 그림이 남아 있어도 원작 그림을 그려요
// =========================================================================
{
  const left = ["ribbon/0000.png", "blush/0000.png", "ribbon_blush/0000.png", "cute/mascot_fox_normal.png", "symbols/default.png", "audio/ui_click.mp3"];
  const old = { theme: "princess", ribbon: true, cheekBlush: true, cuteParticles: "sparkle", miniMascot: "fox", speakerSymbol: true, qteMult: 2 };
  const index = {
    v: 2, standing: { "graphics/half/q版/测试哭.png": "0000.png" }, eyes: {}, skin: {},
    symbols: { d: "default", e: {}, c: [] }, audio: { ui: { "audio/se/click-3.mp3": "ui_click.mp3" }, hs: [], hb: [], im: [] },
  };
  const ctx = buildHarness({ touqi_mod_cfg: JSON.stringify(old) }, left.map((f) => "Asset/mod/" + f), index);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  ctx.tv.scene = new ctx.SGame();
  cm.Talk(["아무개", "", "대사예요."], false);
  for (let i = 0; i < 60; i++) ctx.oaudio.update();
  assert.strictEqual(ctx.fileListFato("Graphics/Half/Q版/测试哭.png"), "https://cdn.orig/graphics/half/q版/测试哭.png");
  assert.strictEqual(ctx.fileListFato("Audio/SE/click-3.mp3"), "https://cdn.orig/audio/se/click-3.mp3");
  const now = ctx.__TOUQI_MODS__.getCfg();
  for (const k of ["ribbon", "cheekBlush", "cuteParticles", "miniMascot", "speakerSymbol"]) assert.ok(!(k in now), k);
  assert.deepStrictEqual([now.theme, now.qteMult], ["princess", 2], "남긴 항목은 그대로예요");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx.__TOUQI_MODS__.getStatus().errors)), []);
}

// =========================================================================
// Suite 11: 저장 칸의 장소 이름 — 한국어 패치 전에 저장한 칸도 지금 이름으로 보이고, 직접 바꾼 이름은 그대로
// =========================================================================
{
  const NAMES = { 5: "촌장 집", 9: "묘지" };
  const ctx = buildHarness({}, FULL_DISK, null, {
    before(c) {
      c.saveFile = function () {
        this.loadHeadCloudData = (t) => (t ? ["2026/12/24 01:02", t.Header.StoryName, "pic"] : null);
      };
      const at = Object.keys(NAMES).map(Number);
      c.tv.data.storyRead = { cursor: 777, readString() { const s = NAMES[at[this.cursor / 100]]; this.cursor += 9; return s; } };
      c.tv.data.storyMap = at.map((id, i) => ({ id, cursor: i * 100 }));
    },
  });
  const file = new ctx.saveFile();
  const name = (h) => file.loadHeadCloudData({ Header: h })[1];
  assert.strictEqual(name({ StoryID: 5, StoryName: "旧名1" }), "촌장 집");
  assert.strictEqual(name({ StoryID: "9", StoryName: "旧名2" }), "묘지");
  assert.strictEqual(name({ StoryID: 5, StoryName: "旧名1" }), "촌장 집");
  assert.strictEqual(name({ StoryID: 5, StoryName: "내 저장", isNameChanged: 1 }), "내 저장");
  assert.strictEqual(name({ StoryID: 404, StoryName: "旧名1" }), "旧名1"); // 없어진 이야기는 적힌 대로
  assert.strictEqual(name({ StoryName: "旧名1" }), "旧名1");
  assert.strictEqual(file.loadHeadCloudData(null), null);
  assert.strictEqual(ctx.tv.data.storyRead.cursor, 777); // 엔진이 읽던 자리는 그대로
  assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().errors.length, 0);
}

console.log(JSON.stringify({ ok: true, suites: 9 }));
