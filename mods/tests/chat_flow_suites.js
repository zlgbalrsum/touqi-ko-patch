"use strict";
// 진짜 엔진 대본으로 대화방 말풍선 · 지난 대화 · 영상 자막을 봐요. 부르는 쪽은 test_chat_flow.py 예요
//   PATCHED_ENGINE = 한패의 엔진 고침까지 넣은 대본. 지난 대화의 줄바꿈은 여기서 고쳐요
const assert = require("node:assert/strict");
if (process.env.PATCHED_ENGINE) process.env.REAL_ENGINE = process.env.PATCHED_ENGINE;
const { buildReal } = require("./real_engine_harness.js");

const NL = String.fromCharCode(200);
const FACES = { faces: true, have: ["fonts/engine"] };
const LOOK = { font: "notosans", fontWeight: "bold", fontSize: "large", letterSpacing: 6 };
const tests = {};
const plain = (v) => JSON.parse(JSON.stringify(v));

// 게시판 대화방 하나. 말풍선 폭과 글자 크기는 이야기에서 가장 흔한 값이에요
const ROOM = (more = "") => `
  tv.DataVer = 110;
  tv.data.System.realFontSize = 26;
  tv.data.chatCharacter = { GetChatCharacterByID: function (id) { return { layoutType: 1, bgPath: "b.png", bgTopH: 8, bgBottomH: 8, bgLeftW: 8, bgRightW: 8, name: "링링링", nameFontSize: 18, facePath: "", faceHeight: 64, faceWidth: 64,
    lineSpace: 8, msgAreaTopH: 8, msgAreaBottomH: 8, msgAreaLeftW: 10, msgAreaRightW: 10, msgFontPath: "", msgFontSize: 20, sendActionType: 0, spaceFaceAndMsg: 8, spaceFaceAndName: 8, spaceNameAndMsg: 6, bubbleOffY: 12 }; } };
  tv.scene = new (function SGame() {})();
  SAL_setContainerOffset = function (el, x, y) { el.offset = [x, y]; };
  var layer = new CChatLayer({ id: 1, width: 740, height: 400, startX: 0, startY: 0, opacity: 1, areaLeft: 0, areaRight: 0, areaUp: 0, areaDown: 0 });
  tv.canvas.GamePictrue[60] = layer;
  var chat = function (text) { layer.addChatItem({ type: 1, characterID: 1, content: text }, true); };
  ${more}`;
const room = (cfg, options = {}) => { const r = buildReal(cfg, { ...FACES, ...options }); r.run(ROOM()); return r; };
const items = (r) => Array.from(r.ctx.layer.chatItemList);
const rowsOf = (node) => { // 놓인 자리로 읽은 줄
  const rows = [];
  for (const k of node.childList) (rows[Math.round(k.y)] = rows[Math.round(k.y)] || []).push(k.text);
  return Object.values(rows).map((l) => l.join(""));
};
const errors = (r) => assert.deepEqual(plain(r.run("__TOUQI_MODS__.getStatus().errors")), []);

const BROKEN = "\\t[46]괜찮아요 괜찮아요, 저도 갑자기 비집고 들어올 줄은 몰랐어요. 다행히 문을 제때 닫았어요!\\n지금도 심장이 쿵쾅거려요……";
tests["글에 적힌 줄바꿈은 줄 끝이 꽉 차도 사라지지 않아요"] = () => {
  const lost = [];
  for (const cfg of [{}, { font: "notosans" }, { letterSpacing: 6 }, LOOK]) {
    const r = room(cfg);
    // 줄이 끝나는 자리를 한 글자씩 바꿔 가며 모든 폭에서 봐요
    for (let n = 1; n <= 60; n++) {
     for (const head of ["가".repeat(n) + "!", "가나다 ".repeat(9) + "라".repeat(n % 12) + "!"]) {
      r.run(`layer.content.childList = []; layer.chatItemList = []; chat(${JSON.stringify("\\t[46]" + head + "\\n지금도\\n\\n끝")})`);
      const text = items(r)[0].text;
      const kids = text.childList, next = kids.findIndex((k) => k.text === "지");
      if (kids[next].x !== 0) { lost.push(`${JSON.stringify(cfg)} ${head.length}자`); continue; }
      assert.equal(Math.round((kids[kids.length - 1].y - kids[next].y) / text.lineHeight), 2, "빈 줄이 사라졌어요");
     }
    }
    r.run(`layer.content.childList = []; layer.chatItemList = []; chat(${JSON.stringify(BROKEN)})`);
    if (rowsOf(items(r)[0].text).some((l) => l.includes("!지금도"))) lost.push(JSON.stringify(cfg) + " 실제 화면에서 본 글");
    errors(r);
  }
  assert.deepEqual([...new Set(lost)], [], "줄바꿈이 사라진 글");
};

tests["지난 대화는 줄바꿈 자리를 한 칸 띄어요"] = () => {
  for (const runtime of [true, false]) {
    const r = buildReal({}, { ...FACES, runtime });
    r.run(ROOM());
    r.start();
    r.run('chat("\\\\t[46]\\"Z마을\\"이라고 할게요.\\\\nZ마을에는 토착신이 하나 있어요.\\\\n\\\\n정말이에요. \\\\n그냥")');
    r.say("나", "모르겠어요.\\n「목, 담, 교」");
    r.run("tv.system.replay.replay.push('옛 저장\\u00c8속 글')");
    r.run('SAL_mouseWheel = function () {}; var log = new SReplay(0);');
    const got = plain(r.run("log.str")).join("|");
    for (const want of ['할게요. Z마을에는', '있어요. 정말이에요. 그냥', '모르겠어요. 「목', '옛 저장 속 글']) {
      assert.ok(got.replace(/\|/g, "").replace(/ +/g, " ").includes(want), `${runtime ? "모드 있음" : "한패만"}: ${want} 이(가) 없어요 → ${got}`);
    }
    assert.ok(!/ {2}/.test(got) && !got.includes(NL), got);
  }
};

tests["지난 대화에서도 날짜의 빗금이 남아요"] = () => {
  for (const cfg of [{}, LOOK, { shape: "maedan" }]) {
    const r = room(cfg);
    r.run('chat("/c[255,0,0]7/24 0:00"); chat("\\\\t[46]6/17에 봐요. 새벽/저녁, 1 / 2번"); chat("빗금 없는 말")');
    const log = plain(r.run("tv.system.replay.replay"));
    assert.equal(log.length, 9);
    assert.equal(log[1], "7/24 0:00");
    assert.ok(log[4].endsWith("6/17에 봐요. 새벽저녁, 1 / 2번"), log[4]);
    assert.equal(log[7], "빗금 없는 말");
    set(r, { letterSpacing: 3 }); settle(r);
    assert.deepEqual(plain(r.run("tv.system.replay.replay")), log);
    errors(r);
  }
};

tests["지난 대화의 마지막 글자까지 폭에 들어가고 그림 파일명은 글에 섞이지 않아요"] = () => {
  const text = "여러분 고향에도 뭔가 특별한 신이 있는지 모르겠네요.";
  const image = "示例图1.jpg";
  const marks = (r) => r.ctx.log.opView.childList.flatMap(t => t.childList.filter(g => g.text.trim()));
  const old = room({}, {runtime:false});
  old.start();
  old.ctx.phrase = text;
  old.run("SAL_mouseWheel = function() {}; tv.system.replay.replay = [phrase]; tv.data.System.Replay.viewport.width=328; var log=new SReplay(0);");
  const lost = marks(old).at(-1);
  assert.ok(lost.text === "." && lost.x + lost.textWidth > 328, "이전 판의 끝 글자 잘림을 재현하지 못했어요");
  for (const cfg of [{}, {paused:true}, {paused:true, lineHeight:54}, { letterSpacing:6 }, LOOK, {textWide:110, font:"notosans"}, {textWide:110, font:"engine"}]) {
    const r = room(cfg);
    r.start();
    r.ctx.data = ["말한 이", text, " ", "말한 이", image, " ", "문장 속 그림한장1.jpg는 남겨요.", " "];
    r.run("tv.system.replay.replay = data.slice(); SAL_mouseWheel = function () {};");
    for (const width of [320, 322, 325, 326, 328, 360, 380, 482]) {
      r.run(`tv.data.System.Replay.viewport.width = ${width}; var log = new SReplay(0);`);
      const lines = plain(r.run("log.str"));
      assert.ok(lines.join("").includes(text), lines);
      const longest = Math.max(...marks(r).map(g => g.x + g.textWidth));
      assert.ok(longest > 120 && longest <= width + 1, JSON.stringify({width,longest,cfg,lines}));
      assert.ok(lines.includes("(사진)") && !lines.includes(image), lines);
      assert.ok(lines.join("").includes("문장 속 그림한장1.jpg는 남겨요."), lines);
      assert.deepEqual(plain(r.run("tv.system.replay.replay")), r.ctx.data);
      r.run("log.dispose()");
    }
    errors(r);
  }
};

tests["짧은 대사 기록도 다시 나눈 기록처럼 글꼴과 줄 간격을 써요"] = () => {
  function top(cfg, extra) {
    const r = room(cfg, {have:["fonts/engine", "shape_maedan", "fonts/notoserifhd"]});
    r.start();
    r.tick();
    r.ctx.data = ["말한 이", "짧은 말.", " ", ...extra];
    r.run("SAL_mouseWheel = function() {}; tv.system.replay.replay = data.slice(); var log = new SReplay(0);");
    errors(r);
    return plain(r.ctx.log.opView.childList.slice(0, 2).map(line => [line.y, ...line.childList.map(g => [g.text, g.x, g.element.sx, g.element.size, g.element.color])]));
  }
  for (const skin of [{}, {shape:"maedan", theme:"meok"}]) {
    for (const basic of [{}, LOOK, {font:"engine",lineHeight:60, textWide:110}, {font:"notoserif", lineHeight:42, textWide:70}]) {
      const cfg = {...basic, ...skin}, base = top(cfg, []);
      assert.equal(base.length, 2);
      assert.deepEqual(base, top(cfg, ["사진 보낸 이", "示例图1.jpg", " "]));
    }
  }
};

tests["긴 기록은 줄바꿈을 마친 뒤 한 번만 그려요"] = () => {
  for (const cfg of [{}, {paused:true}, LOOK, {shape:"maedan", theme:"meok", font:"engine",lineHeight:60}]) {
    const r = room(cfg, {have:["fonts/engine", "shape_maedan", "fonts/notoserifhd"]});
    r.start(); r.tick();
    const Plain = r.ctx.OFlowText;
    let paints = 0;
    r.ctx.OFlowText = function () { paints++; Plain.apply(this, arguments); };
    r.ctx.OFlowText.prototype = Plain.prototype;
    r.ctx.data = Array.from({length:64}, (_,i) =>
      ["말한 이", i%3 ? "여러분 고향에도 뭔가 특별한 신이 있는지 모르겠네요." : "示例图1.jpg", " "]).flat();
    r.run("SAL_mouseWheel = function() {}; tv.system.replay.replay = data.slice(); tv.data.System.Replay.viewport.width=325; var log = new SReplay(0);");
    const n = r.ctx.log.str.length;
    assert.ok(n > 64 * 3);
    assert.equal(paints, n);
    assert.equal(r.ctx.log.opView.childList.length, n);
    assert.equal(r.ctx.log.opView.currentOffsetY, r.ctx.log.opView.height - r.ctx.log.opView.currentHeight);
    assert.equal(r.ctx.log.str.filter(l => l === "(사진)").length,22);
    assert.deepEqual(plain(r.run("tv.system.replay.replay")), r.ctx.data);
    assert.equal(r.ctx.log.data.viewport.width, cfg.shape ? 600 : 325);
    assert.equal(r.ctx.tv.data.System.Replay.viewport.width, 325);
    const rows = r.ctx.log.opView.childList;
    assert.equal(r.ctx.log.opView.currentHeight, n * rows[1].y);
    assert.equal(rows.at(-1).y, (n-1) * rows[1].y);
    if (cfg.shape) {
      assert.notDeepEqual(plain(rows[0].childList[0].element.color), plain(rows[1].childList[0].element.color));
    }
    const first = plain(r.ctx.log.str);
    const previous = () => {
      const v = r.ctx.log.opView;
      return plain([v.currentHeight, v.currentOffsetY, v.childList.map(t => [t.y, t.textWidth, t.childList.map(g => [g.text, g.x, g.element.color])])]);
    };
    const drawn = previous();
    r.run("log.dispose(); gLoadAssets.isNeedLoad = function () { return true; };");
    paints = 0;
    r.run("log = new SReplay(0);");
    assert.equal(paints, 0);
    r.run("gLoadAssets.isNeedLoad = function () { return false; }; log.init();");
    assert.equal(paints, n);
    assert.deepEqual(plain(r.ctx.log.str), first);
    assert.deepEqual(previous(), drawn);
    assert.equal(r.ctx.tv.data.System.Replay.viewport.width, 325);
    assert.deepEqual(plain(r.run("tv.system.replay.replay")), r.ctx.data);
    errors(r);
  }
};

const say = (r, n = 4) => { for (let i = 0; i < n; i++) r.run(`chat(${JSON.stringify(i % 2 ? BROKEN : "\\t[46]짧은 말이에요.\\n둘째 줄")})`); };
const shot = (r) => items(r).map((i) => [i.bubbleViewport.y, i.info.content.W, i.info.content.H, rowsOf(i.text), i.text.childList[0].element.size, (i.text.childList[1] || {}).x]);
const settle = (r) => { for (let i = 0; i < 12; i++) r.tick(); };
const set = (r, patch) => r.run(`__TOUQI_MODS__.setCfg(Object.assign(__TOUQI_MODS__.getCfg(), ${JSON.stringify(patch)}))`);

tests["떠 있던 말풍선도 새 글자 모양으로 바뀌고 처음부터 그 모양이던 것과 같아요"] = () => {
  const r = room({}), want = room(LOOK);
  say(r); say(want);
  const log = plain(r.run("tv.system.replay.replay"));
  const old = items(r);
  assert.notDeepEqual(shot(r), shot(want));
  set(r, LOOK); settle(r);
  assert.deepEqual(shot(r), shot(want));
  assert.equal(r.ctx.layer.contentHeight, want.ctx.layer.contentHeight);
  assert.equal(r.ctx.layer.content.childList.length, 4, "옛 말풍선이 남았어요");
  assert.ok(old.every((i) => i.bubbleViewport === null), "옛 말풍선을 안 버렸어요");
  assert.deepEqual(plain(r.run("tv.system.replay.replay")), log, "지난 대화에 같은 말이 또 쌓였어요");
  // 뒤에 오는 말은 이어서 놓여요
  r.run('chat("\\\\t[46]다음 말")'); want.run('chat("\\\\t[46]다음 말")');
  assert.deepEqual(shot(r), shot(want));
  set(r, { font: "auto", fontWeight: "regular", fontSize: "normal", letterSpacing: 0 }); settle(r);
  const back = room({}); say(back); back.run('chat("\\\\t[46]다음 말")');
  assert.deepEqual(shot(r), shot(back));
  errors(r);
};

tests["보던 자리와 그때의 이름을 지켜요"] = () => {
  const r = room({});
  r.run('__name = "우정"; tv.system.string.getVar = function () { return __name; }; chat("\\\\t[31] 님 안녕"); __name = "다른 이름";');
  say(r, 20);
  const c = r.ctx.layer.content;
  assert.ok(c.currentHeight > c.height);
  r.run("layer.content.touchScrollBar(0, -99999); layer.scrollValue = layer.scrollFrames;");
  set(r, LOOK); settle(r);
  assert.equal(c.currentOffsetY, c.height - c.currentHeight, "맨 아래를 보고 있었는데 밀렸어요");
  assert.equal(rowsOf(items(r)[0].text)[0], "우정 님 안녕");
  // 위쪽을 보던 중이면 화면 맨 위의 말풍선이 그대로 있어요
  const top = () => items(r).find((i) => i.bubbleViewport.y + i.info.viewport.H + c.currentOffsetY > 0);
  r.run("layer.content.touchScrollBar(0, 700)");
  const before = items(r).indexOf(top());
  set(r, { letterSpacing: 0, fontWeight: "regular" }); settle(r);
  assert.equal(items(r).indexOf(top()), before);
  errors(r);
};

tests["글이 줄어 한 화면에 다 들어오면 위에서부터 보여요"] = () => {
  const r = room({ ...LOOK, letterSpacing: 10 });
  r.run(`for (var i = 0; i < 4; i++) chat(${JSON.stringify("\\t[46]" + "길게 늘어지는 말이에요. ".repeat(4))});`);
  const c = r.ctx.layer.content;
  assert.ok(c.currentHeight > c.height, String(c.currentHeight));
  r.run("layer.content.touchScrollBar(0, -99999); layer.scrollValue = layer.scrollFrames;");
  assert.ok(c.currentOffsetY < 0);
  set(r, { letterSpacing: -4, textWide: 70 }); settle(r);
  assert.ok(c.currentHeight <= c.height, String(c.currentHeight));
  assert.equal(c.currentOffsetY, 0);
  errors(r);
};

tests["한 방이 고장 나도 다른 방은 바뀌고, 고장 난 방은 옛 말풍선을 지켜요"] = () => {
  const r = room({}), want = room(LOOK);
  say(r, 2); say(want, 2);
  r.run(`var bad = new CChatLayer({ id: 2, width: 740, height: 400, startX: 0, startY: 0, opacity: 1, areaLeft: 0, areaRight: 0, areaUp: 0, areaDown: 0 });
    tv.canvas.GamePictrue[10] = bad; bad.addChatItem({ type: 1, characterID: 1, content: "하나" }, true); bad.addChatItem({ type: 1, characterID: 9, content: "둘" }, true);
    var pick = tv.data.chatCharacter.GetChatCharacterByID; tv.data.chatCharacter.GetChatCharacterByID = function (id) { if (id === 9) throw new Error("자료 없음"); return pick(id); };`);
  const kept = Array.from(r.ctx.bad.chatItemList);
  set(r, LOOK); settle(r); settle(r);
  assert.deepEqual(shot(r), shot(want));
  assert.ok(r.ctx.bad.chatItemList.every((i, k) => i === kept[k] && i.bubbleViewport));
  assert.equal(r.ctx.bad.content.childList.length, 2);
  assert.equal(plain(r.run("__TOUQI_MODS__.getStatus().errors")).length, 1);
};

tests["닫힌 방 · 상관없는 설정은 건드리지 않아요"] = () => {
  const r = room({});
  say(r, 2);
  const now = items(r);
  set(r, { dim: 20, lineHeight: 45, textShadow: "soft" }); settle(r);
  assert.ok(items(r).every((i, k) => i === now[k]));
  r.run("layer.dispose(); delete tv.canvas.GamePictrue[60];");
  set(r, LOOK); settle(r);
  errors(r);
};

// 이야기의 영상 자막 한 줄: 영상(960×540 의 60%)이 (203, 110)에 있고 글은 (205, 390)에서 시작해요
const CAPTION = '\\c[255,0,0]"전에도 불러 봤어요. 몽유병인 줄 알았는데 \\n아닌 것 같아요…… 눈을 뜨고 있어요."';
const VIDEO = (scale) => `SIZE = 1; var film = __pic(7, "half/영상/1.jpg", 203, 110); film.width = 960; film.height = 540; film.setScale(${scale}, ${scale});`;
tests["영상 자막은 글자를 키워도 영상 밖으로 안 나가요"] = () => {
  for (const cfg of [{}, LOOK, { ...LOOK, letterSpacing: 10 }, { letterSpacing: 6 }, { letterSpacing: 6, dialogScale: 120 }]) {
    const r = buildReal(cfg, FACES);
    r.start();
    r.run(VIDEO(0.6));
    const glyphs = r.say("", CAPTION, "0,0|1,-55,335|0,0,0|0,1,0|0,|0,0,0", "192,192,192").filter(Boolean);
    const right = Math.max(...glyphs.map((e) => e.x + r.ctx.SAL_getTextSize(e)[0] * (e.bitmap ? e.sx || 1 : 1)));
    assert.ok(right <= 203 + 576, `${JSON.stringify(cfg)}: 오른쪽 끝 ${Math.round(right)} > 779`);
    assert.ok(Math.min(...glyphs.map((e) => e.x)) >= 203);
    errors(r);
  }
  // 화면을 채우는 그림이나 글과 떨어진 그림은 자리를 안 바꿔요
  const free = buildReal(LOOK, FACES), wide = buildReal(LOOK, FACES);
  free.start(); wide.start();
  wide.run(VIDEO(1).replace("203, 110", "0, 0"));
  const at = (r) => r.say("", CAPTION, "0,0|1,-55,335|0,0,0|0,1,0|0,|0,0,0", "192,192,192").filter(Boolean).map((e) => [e.x, e.y]);
  assert.deepEqual(at(wide), at(free));
};

const failed = [];
for (const [name, run] of Object.entries(tests)) try { run(); } catch (err) { failed.push(`${name}\n${err.stack}`); }
if (failed.length) { console.error(failed.join("\n\n")); process.exit(1); }
console.log(JSON.stringify({ ok: true, tests: Object.keys(tests).length }));
