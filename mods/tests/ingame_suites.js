"use strict";
const assert = require("assert");
const { buildHarness, FULL_DISK } = require("./engine_harness.js");

// =========================================================================
// Suite 2: 경로 리다이렉트 우선순위 (ribbon > eyes > skin > orig), mod/ 자동탐지, 디스크 부재 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  ctx.__TOUQI_MODS__.setCfg({ theme: "princess", ribbon: true, replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics\\Half\\Q版\\测试哭.png"), "Asset/mod/ribbon/0000.png");
  assert.strictEqual(ctx.fileListFatoObj("Graphics/Half/Q版/测试哭.png").obj.w, 100);
  assert.strictEqual(ctx.fileListFato("Graphics/Oafs/对话框眼睛/1.png"), "Asset/mod/eyes_princess/34b180a1337d_e451eb37.png");

  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: false, replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics/Oafs/对话框眼睛/1.png"), "Asset/mod/eyes_princess/34b180a1337d_e451eb37.png");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "https://cdn.orig/graphics/ui/设置.png");

  ctx.__TOUQI_MODS__.setCfg({ theme: "pastel", ribbon: false, replaceEyes: true });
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
// Suite 9: 스탠딩 리본 × 표정 스티커 4조합 분기 & 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const p = "Graphics/Half/Q版/测试哭.png";

  // 1) ribbon=false, cheekBlush=false -> 원본
  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: false, cheekBlush: false });
  assert.strictEqual(ctx.fileListFato(p), "https://cdn.orig/graphics/half/q版/测试哭.png");

  // 2) ribbon=true, cheekBlush=false -> ribbon/0000.png
  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: true, cheekBlush: false });
  assert.strictEqual(ctx.fileListFato(p), "Asset/mod/ribbon/0000.png");

  // 3) ribbon=false, cheekBlush=true -> blush/0000.png
  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: false, cheekBlush: true });
  assert.strictEqual(ctx.fileListFato(p), "Asset/mod/blush/0000.png");

  // 4) ribbon=true, cheekBlush=true -> ribbon_blush/0000.png
  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: true, cheekBlush: true });
  assert.strictEqual(ctx.fileListFato(p), "Asset/mod/ribbon_blush/0000.png");

  // 5) ribbon_blush 파일 누락 시 ribbon/0001.png 안전 폴백!
  assert.strictEqual(ctx.fileListFato("Graphics/Other/立绘/女主笑.png"), "Asset/mod/ribbon/0001.png");
}

// =========================================================================
// Suite 10: 대화창 카오모지 마스코트 6종 표정 전환 · 클릭 · 초상화 회피 · 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  ctx.tv.scene = new ctx.SGame();
  ctx.__TOUQI_MODS__.setCfg({ miniMascot: "fox", cuteAudio: "cute" });

  // 대화창이 아직 안 열려 있으면 마스코트 숨김
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.visible, false);

  // 대화 시작(좌측 화자 모드: nameText.x=600 >= 420 -> 우측 상단 x=760, blockTouch=true, 96x104 소형 컨테이너)
  cm._nextNameX = 600;
  cm.Talk(["회운청", "", "평범한 대사입니다."], false);
  ctx.oaudio.update();
  let st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.mascot.visible, true);
  assert.strictEqual(st.mascot.expr, "normal");
  assert.strictEqual(st.mascot.x, 760, "좌측 화자 모드(nameText.x>=420)는 우측 상단(760)");
  assert.strictEqual(st.mascotBlockTouch, true, "버그 #1 수정: 마스코트 소형 컨테이너는 blockTouch=true여야 함");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(st.mascotLayerSize)), [96, 104]);
  assert.strictEqual(st.mascotSpriteUrl, "Asset/mod/cute/mascot_fox_normal.png");

  // 버그 #2 수정: 우측 스탠딩(女主, 풀캔버스 x=0) + 좌측 이름표(nameText.x=305 < 420) -> 중앙-우측 빈 자리 x=538로 회피!
  cm._nextNameX = 305;
  cm.Talk(["나", "", "조용히 지켜보자."], false);
  ctx.oaudio.update();
  st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.mascot.x, 538, "우측 화자 모드(nameText.x<420)는 중앙 리본(506)과 우측 스탠딩(664+) 사이 x=538로 회피");

  // 좌측 화자 모드 복귀 + 2인 씬에서 콤팩트 우측 초상화(GamePictrue[11].x=520) -> 좌측 모서리(122) 회피
  cm._nextNameX = 600;
  cm.Talk(["회운청", "", "다시 확인."], false);
  const portrait = new ctx.OBitmap("Graphics/Half/Q版/测试哭.png");
  portrait.setPosition(520, 120);
  ctx.tv.canvas.GamePictrue[11] = portrait;
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.x, 122);

  // 좌측 초상화(x < 400) -> 우측 모서리(760)
  portrait.setPosition(120, 120);
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.x, 760);

  // 버그 #1 수정: 마스코트 영역 클릭 시 mDown/mUp/onClick/onTouchClick이 대사를 넘기지 못하도록 차단!
  const mx = ctx.__TOUQI_MODS__.getCuteState().mascot.x + 40;
  const my = ctx.__TOUQI_MODS__.getCuteState().mascot.y + 40;
  ctx.mDown({ x: mx, y: my });
  ctx.mUp({ x: mx, y: my });
  assert.strictEqual(ctx.onTouchClick, false, "마스코트 영역 클릭은 onTouchClick을 true로 만들면 안 됨");
  assert.strictEqual(ctx.onClick(), false, "마스코트 클릭 가드 중 onClick()은 false 반환해야 함");

  // 마스코트 바깥 영역 클릭은 정상 통과해야 함(가드 3프레임 경과 후)
  for (let i = 0; i < 4; i++) ctx.oaudio.update();
  ctx.mDown({ x: 300, y: 450 });
  ctx.mUp({ x: 300, y: 450 });
  assert.strictEqual(ctx.onTouchClick, true, "대화창 일반 영역 클릭은 정상 통과해야 함");
  assert.strictEqual(ctx.onClick(), true);
  ctx.onTouchClick = false;

  // 대사 키워드 표정 반응: surprised / happy / shy
  cm.Talk(["자거보소", "", "위험해! 도망쳐!"], false);
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.expr, "surprised");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascotSpriteUrl, "Asset/mod/cute/mascot_fox_surprised.png");

  cm.Talk(["자거보소", "", "하하 정말 다행이야, 고마워"], false);
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.expr, "happy");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascotSpriteUrl, "Asset/mod/cute/mascot_fox_happy.png");

  cm.Talk(["자거보소", "", "부끄러워... 미안해"], false);
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.expr, "shy");
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascotSpriteUrl, "Asset/mod/cute/mascot_fox_shy.png");

  // 마스코트 클릭 -> love / happy 교대 + onTouchClick 소비 + 머리 위 pop_heart 스폰 + mascot_boop.mp3 재생!
  ctx.onTouchClick = true;
  const seBefore = ctx.__logs.sePlays.length;
  ctx.__TOUQI_MODS__.handleMascotClick();
  assert.strictEqual(ctx.onTouchClick, false, "handleMascotClick이 onTouchClick을 즉시 소비해야 함");
  assert.strictEqual(ctx.onClick(), false);
  ctx.oaudio.update();
  st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.mascot.expr, "love");
  assert.strictEqual(st.mascotSpriteUrl, "Asset/mod/cute/mascot_fox_love.png");
  assert.ok(st.burstActiveCount >= 2, "클릭 시 머리 위 하트 파티클 스폰");
  assert.strictEqual(ctx.__logs.sePlays.length, seBefore + 1);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).path, "Asset/mod/audio/mascot_boop.mp3");

  // 2번째 클릭 -> happy로 교대
  ctx.__TOUQI_MODS__.handleMascotClick();
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.expr, "happy");

  // 대기 윙크(wink) 및 600프레임 무입력 졸림(shy) 전환 확인
  let sawWink = false;
  for (let i = 0; i < 420; i++) {
    ctx.oaudio.update();
    if (ctx.__TOUQI_MODS__.getCuteState().mascot.expr === "wink") {
      sawWink = true;
    }
  }
  assert.strictEqual(sawWink, true, "대기 중 주기적 wink 표정이 나타나야 함");
  for (let i = 0; i < 650; i++) ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascot.expr, "shy", "10초 이상 무입력 시 shy 졸림 전환");

  // 18종 표정 파일이 아직 없는 동물(bunny)은 mascot_bunny.png로 안전 폴백!
  ctx.__TOUQI_MODS__.setCfg({ miniMascot: "bunny" });
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().mascotSpriteUrl, "Asset/mod/cute/mascot_bunny.png");

  // 설정창(SSystem)으로 전환하면 마스코트 자동 숨김 + blockTouch=false 해제!
  ctx.tv.scene = new ctx.SSystem(false);
  ctx.oaudio.update();
  st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.mascot.visible, false);
  assert.strictEqual(st.mascotBlockTouch, false);
}

// =========================================================================
// Suite 11: 화자 미니 심볼 (한자/병음/원문/부분일치/기본/빈화자) + 하트 넘김 커서
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  ctx.tv.scene = new ctx.SGame();
  ctx.__TOUQI_MODS__.setCfg({ speakerSymbol: true });

  // 한자 독음/원문/병음/주인공 매핑 검증
  assert.strictEqual(ctx.__TOUQI_MODS__.resolveSpeakerSymbolKey("主编", "主编"), "jubyeon");
  assert.strictEqual(ctx.__TOUQI_MODS__.resolveSpeakerSymbolKey("화이윈칭(오른쪽)", ""), "nohwe");
  assert.strictEqual(ctx.__TOUQI_MODS__.resolveSpeakerSymbolKey("플레이어", "\\t[1]"), "protagonist");
  assert.strictEqual(ctx.__TOUQI_MODS__.resolveSpeakerSymbolKey("알수없는행인", ""), "default");
  assert.strictEqual(ctx.__TOUQI_MODS__.resolveSpeakerSymbolKey("", ""), "");

  // 대사 타이핑 중: 화자 심볼은 (148-28=120, 372+2=374) 표시, 하트 커서는 숨김!
  cm._nextNameX = 148;
  cm.Talk(["主编", "", "기사 마감이 코앞이야."], false);
  ctx.oaudio.update();
  let st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.symbolVisible, true);
  assert.strictEqual(st.symbolUrl, "Asset/mod/symbols/jubyeon.png");
  assert.deepStrictEqual(JSON.parse(JSON.stringify(st.symbolPos)), [120, 374]);
  assert.strictEqual(st.cursorVisible, false, "타이핑 중에는 하트 커서 숨김");

  // 타이핑 완료(isTalking()===false): 하트 커서 (805, 506±4) 표시!
  cm._talking = false;
  ctx.oaudio.update();
  st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.cursorVisible, true);
  assert.strictEqual(st.cursorUrl, "Asset/mod/cute/cursor_heart.png");
  assert.strictEqual(st.cursorPos[0], 805);
  assert.ok(st.cursorPos[1] >= 502 && st.cursorPos[1] <= 510);

  // 빈 화자(내레이션): 심볼 숨김, 커서는 계속 표시
  cm.Talk(["", "", "조용한 복도다."], false);
  cm._talking = false;
  ctx.oaudio.update();
  st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.symbolVisible, false);
  assert.strictEqual(st.cursorVisible, true);
}

// =========================================================================
// Suite 12: 오디오 3단계(off/cute/mute_horror) + 파티클 업데이트 + 클릭 버스트
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);

  // 1) cuteAudio = off -> 100% 원작 오디오 유지
  ctx.__TOUQI_MODS__.setCfg({ cuteAudio: "off" });
  const origClick = ctx.fileListFato("Audio/SE/click-3.mp3");
  const origScream = ctx.fileListFato("Audio/SE/尖叫.mp3");
  const origImpact = ctx.fileListFato("Audio/SE/武器 枪 12码短枪单发射击室内靶场 03.mp3");
  assert.strictEqual(origClick, "https://cdn.orig/audio/se/click-3.mp3");
  assert.strictEqual(origScream, "https://cdn.orig/audio/se/尖叫.mp3");
  ctx.oaudio.playSE(origImpact, 100);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 100);

  // 2) cuteAudio = cute -> UI 귀여운음, 공포 SE/BGS horror_soft_chime(35%), 타격 SE 45%
  ctx.__TOUQI_MODS__.setCfg({ cuteAudio: "cute" });
  assert.strictEqual(ctx.fileListFato("Audio/SE/click-3.mp3"), "Asset/mod/audio/ui_click.mp3");
  assert.strictEqual(ctx.fileListFato("Audio/SE/move-1.mp3"), "Asset/mod/audio/ui_hover.mp3");
  assert.strictEqual(ctx.fileListFato("Audio/SE/信息通知.mp3"), "Asset/mod/audio/chat_ping.mp3");
  assert.strictEqual(ctx.fileListFato("Audio/SE/滴滴声.mp3"), "Asset/mod/audio/chat_ping.mp3");

  const softScreamUrl = ctx.fileListFato("Audio/SE/尖叫.mp3");
  assert.strictEqual(softScreamUrl, "Asset/mod/audio/horror_soft_chime.mp3");
  ctx.oaudio.playSE(softScreamUrl, 100);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 35);

  ctx.oaudio.playBGS("Audio/BGS/心跳 (2).mp3", 100);
  assert.strictEqual(ctx.__logs.bgsPlays.at(-1).resolved, "Asset/mod/audio/horror_soft_chime.mp3");
  assert.strictEqual(ctx.__logs.bgsPlays.at(-1).vol, 35);

  const impactUrl = ctx.fileListFato("Audio/SE/武器 枪 12码短枪单发射击室内靶场 03.mp3");
  ctx.oaudio.playSE(impactUrl, 100);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 45);

  // 3) cuteAudio = mute_horror -> UI 유지, 공포 SE/BGS silence.mp3(0%), 타격 SE 25%
  ctx.__TOUQI_MODS__.setCfg({ cuteAudio: "mute_horror" });
  assert.strictEqual(ctx.fileListFato("Audio/SE/click-3.mp3"), "Asset/mod/audio/ui_click.mp3");
  const muteScreamUrl = ctx.fileListFato("Audio/SE/尖叫.mp3");
  assert.strictEqual(muteScreamUrl, "Asset/mod/audio/silence.mp3");
  ctx.oaudio.playSE(muteScreamUrl, 100);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 0);

  ctx.oaudio.playBGS("Audio/BGS/尖叫.mp3", 100);
  assert.strictEqual(ctx.__logs.bgsPlays.at(-1).resolved, "Asset/mod/audio/silence.mp3");
  assert.strictEqual(ctx.__logs.bgsPlays.at(-1).vol, 0);

  ctx.oaudio.playSE(impactUrl, 100);
  assert.strictEqual(ctx.__logs.sePlays.at(-1).vol, 25);

  // 4) 파티클(soft=8, sparkle=16, off=0) + 비차단 오버레이 z=6150 + 클릭 버스트 + gameState=2 일시정지 보호
  ctx.__TOUQI_MODS__.setCfg({ cuteParticles: "soft" });
  ctx.oaudio.update();
  let st = ctx.__TOUQI_MODS__.getCuteState();
  assert.strictEqual(st.ambientVisibleCount, 8);
  assert.strictEqual(st.overlayZ, 6150);
  assert.strictEqual(st.overlayBlockTouch, false);
  assert.strictEqual(st.overlayMouseEnable, false);

  // SAL_addTouchDown 콜백을 통한 클릭 버스트 좌표 캡처 테스트
  const dummyEl = ctx.SALContainer(100, 100);
  ctx.SAL_addTouchDown(dummyEl, function() {});
  dummyEl.touchDowns[0]({ x: 400, y: 300 });
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().burstActiveCount, 3);

  ctx.__TOUQI_MODS__.setCfg({ cuteParticles: "sparkle" });
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().ambientVisibleCount, 16);

  // gameState === 2 일시정지 시 프레임 카운터가 증가하지 않아야 함
  const tickBeforePause = ctx.__TOUQI_MODS__.getCuteState().tick;
  ctx.gameState = 2;
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().tick, tickBeforePause);
  ctx.gameState = 1;

  ctx.__TOUQI_MODS__.setCfg({ cuteParticles: "off" });
  ctx.oaudio.update();
  assert.strictEqual(ctx.__TOUQI_MODS__.getCuteState().ambientVisibleCount, 0);
}

console.log(JSON.stringify({ ok: true, suites: 10 }));
