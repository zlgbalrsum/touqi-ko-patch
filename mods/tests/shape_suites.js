"use strict";
// 꼴 스킨 틀의 시험. 진짜 엔진 대본 위에서 돌려요(real_engine_harness.js). 게임은 켜지 않아요
const assert = require("assert");
const fs = require("fs");
const { buildReal } = require("./real_engine_harness.js");

const HAVE = ["shape_maedan", "fonts/notoserifhd"];
const SKIN = { shape: "maedan", theme: "meok" };
const SHAPE = JSON.parse(process.env.SHAPES).shapes.maedan;
const KX = SHAPE.text.size * SHAPE.text.wide / 52, KY = SHAPE.text.size / 52; // 52칸 글자를 놓는 배율
const SKIN_TEXT = JSON.parse(process.env.SHAPES).colors.meok.text.slice(1);
const tests = {};
const errors = (r) => assert.deepStrictEqual(Array.from(r.ctx.__TOUQI_MODS__.getStatus().errors || []), []);

function open(cfg, opt = {}) {
  const r = buildReal(cfg, { have: HAVE, ...opt });
  r.start();
  r.tick();
  return r;
}
function apply(r, patch) {
  const m = r.ctx.__TOUQI_MODS__;
  m.applyCfg(Object.assign({}, m.getCfg(), patch));
  r.tick();
}
const seen = (list) => list.filter(Boolean).map((e) => [e.text, e.x, e.y, e.sx, e.size, e.color.r, e.color.g, e.color.b]);
const WINDOW = '__pic(10,"Half/对话框1.png",0,360)';
const NAME16 = "0,0|0,0,0|0,0,0|0,1,0|0,|1,195,365";
const LINE = "안녕하세요. 여기는 두 번째 \\n줄이에요. 그리고 \\n셋째 줄";
const rows = (list) => [...new Set(list.filter(Boolean).map((e) => e.y))];
const labels = (tc) => Array.from(tc.usedList).map((i) => i.btn);

tests["처음 값이면 모드가 없을 때와 한 점도 다르지 않아요"] = () => {
  const run = (runtime) => {
    const r = buildReal({}, { have: HAVE, runtime });
    r.start();
    r.tick();
    r.run(WINDOW);
    const glyphs = seen(r.say("장첩첩", LINE, NAME16));
    r.run('tv.canvas.TextChoice.setupChoice([{text:"하나",index:0},{text:"둘째 선택지",index:1}])');
    const btns = labels(r.ctx.tv.canvas.TextChoice).map((b) => [b.x, b.y, b.width, b.height]);
    const name = r.msg().nameText;
    return JSON.stringify([glyphs, btns, name.x, name.y, name.textWidth, r.msg().view.element.kind]);
  };
  assert.strictEqual(run(true), run(false));
};

tests["자간 · 줄 간격은 세 줄 대사에도 먹고, 넘치면 저절로 줄어요"] = () => {
  const three = "안녕하세요. 여기는 첫 줄이에요. \\n여기는 두 번째 줄이에요. \\n그리고 셋째 줄이에요.";
  const base = seen(open({}).say("", three));
  const r = open({ letterSpacing: 5, lineHeight: 46 });
  const g = r.say("", three);
  assert.strictEqual(g[1].x - g[0].x, 31);
  assert.deepStrictEqual(rows(g).map((y, i, a) => (i ? y - a[i - 1] : 0)), [0, 46, 46]);
  assert.strictEqual(g.filter(Boolean).length, base.length);
  const wide = open({ letterSpacing: 10, lineHeight: 60 }).say("", "가나다라마바사아자차카타파하 가나다라마바사 \\n가나다라마바사아자차카타파하 가나다라 \\n가나다라마바사아자차카타파하");
  const last = Math.max(...wide.filter(Boolean).map((e) => e.y));
  assert.ok(last + 26 <= 540 && Math.max(...wide.filter(Boolean).map((e) => e.x + 26)) <= 830, String(last));
  errors(r);
};

tests["자간 · 줄 간격 · 글자 색 · 그림자 · 잠깐 끄기만 바꿔 적용해도 떠 있는 대사와 선택지가 바로 바뀌어요"] = () => {
  const finish = "tv.canvas.message.forEach((m) => { for (let i = 0; m && m.view && i < 200; i++) m.updateMessage(true); })";
  const choiceXs = (r) => {
    const xs = [];
    (function walk(e) { if (e.kind === "text" && e.text) xs.push(e.x); e.kids.forEach(walk); })(labels(r.ctx.tv.canvas.TextChoice)[0].element);
    return xs;
  };
  const three = "첫째 줄이에요. \\n둘째 줄이에요. \\n셋째 줄이에요.";
  const r = open({});
  r.run(WINDOW);
  const g0 = r.say("장첩첩", three, NAME16).filter(Boolean);
  r.run('tv.canvas.TextChoice.setupChoice([{text:"가나다라",index:0},{text:"마바사아",index:1}])');
  const name0 = r.msg().nameText.textWidth;
  assert.strictEqual(g0[1].x - g0[0].x, 26);
  assert.deepStrictEqual(rows(g0).map((y, i, a) => (i ? y - a[i - 1] : 0)), [0, 39, 39]);
  assert.strictEqual(r.ctx.tv.canvas.TextChoice._touqiApart, false);

  // 자간 · 줄 간격만 바꾸고 적용 -> 떠 있는 대사창과 선택지가 즉시 다시 그려져요
  const oldMsg = r.msg();
  apply(r, { letterSpacing: 5, lineHeight: 46 });
  assert.notStrictEqual(r.msg(), oldMsg, "rebuildMessages 가 호출되어야 해요");
  r.run(finish);
  const g1 = Array.from(r.msg().bitMapFontArr).filter(Boolean);
  assert.strictEqual(g1[1].x - g1[0].x, 31);
  assert.deepStrictEqual(rows(g1).map((y, i, a) => (i ? y - a[i - 1] : 0)), [0, 46, 46]);
  assert.strictEqual(r.msg().nameText.textWidth - name0, 15);
  const c1 = choiceXs(r);
  assert.strictEqual(c1.length, 4);
  assert.strictEqual(c1[1] - c1[0], 31, JSON.stringify(c1));

  // 글자 색 · 그림자만 바꾸고 적용 -> 떠 있는 대사에 즉시 반영돼요
  apply(r, { textColor: "mint", textShadow: "strong" });
  r.run(finish);
  const g2 = Array.from(r.msg().bitMapFontArr).filter(Boolean);
  assert.deepStrictEqual([g2[0].color.r, g2[0].color.g, g2[0].color.b], [206, 246, 226]);
  assert.ok(r.msg()._touqiShadows.length === g2.length && r.msg()._touqiShadows[0].color.a === 200);

  // 잠깐 끄기 적용 -> 떠 있는 대사와 선택지가 원작 자리로 즉시 돌아가요
  apply(r, { paused: true });
  r.run(finish);
  const g3 = Array.from(r.msg().bitMapFontArr).filter(Boolean);
  assert.strictEqual(g3[1].x - g3[0].x, 26);
  assert.deepStrictEqual(rows(g3).map((y, i, a) => (i ? y - a[i - 1] : 0)), [0, 39, 39]);
  assert.strictEqual(r.msg()._touqiShadows.length, 0);
  assert.strictEqual(r.ctx.tv.canvas.TextChoice._touqiApart, false);

  // 잠깐 끄기 해제 -> 다시 즉시 적용돼요
  apply(r, { paused: false });
  r.run(finish);
  const g4 = Array.from(r.msg().bitMapFontArr).filter(Boolean);
  assert.strictEqual(g4[1].x - g4[0].x, 31);
  assert.strictEqual(choiceXs(r)[1] - choiceXs(r)[0], 31);
  errors(r);
};

tests["원작 · 도트에서 자간 -3 / +4 로 바꾸면 1어절 찌꺼기 줄 없이 다시 나누고 의도적 줄바꿈은 지켜요"] = () => {
  const byRow = (glyphs) => {
    const map = {};
    glyphs.filter(Boolean).forEach((e) => { map[e.y] = (map[e.y] || "") + e.text; });
    return Object.keys(map).map(Number).sort((a, b) => a - b).map((y) => map[y].trim());
  };
  const openPres = (letterSpacing) => {
    return open({ v: 3, shape: "original", font: "pixel", letterSpacing });
  };
  // 1) letterSpacing: 0 원작 기본 상태는 원문 줄바꿈을 100% 보존해요
  const soft3 = "좋은 생각이에요. 옛날에 이 \\n극단이 급히 철수하느라 짐도 \\n미처 못 챙겨 갔거든요.";
  const r0 = openPres(0);
  assert.strictEqual(byRow(r0.say("", soft3)).length, 3);

  // 2) letterSpacing: -3 -> 좁혀진 폭에 맞춰 줄이 자연스럽게 이어져요
  const rTight = openPres(-3);
  const gTight = rTight.say("", soft3).filter(Boolean);
  assert.strictEqual(gTight[1].x - gTight[0].x, 23);
  const tightLines = byRow(gTight);
  assert.ok(tightLines.length <= 2, JSON.stringify(tightLines));

  // 3) letterSpacing: +4 -> 원문 \n 에 걸려 1어절 찌꺼기 줄이 남지 않고 문단 단위로 다시 줄바꿈돼요
  const soft2 = "어젯밤에 복도 끝에서 들려온 이상한 발소리가 아직도 \\n귓가에 생생하게 맴돌아서 도저히 잠을 이룰 수가 없었어요.";
  const rWide = openPres(4);
  const gWide = rWide.say("", soft2).filter(Boolean);
  assert.strictEqual(gWide[1].x - gWide[0].x, 30);
  const wideLines = byRow(gWide);
  assert.strictEqual(wideLines.length, 3, JSON.stringify(wideLines));
  assert.ok(wideLines.every((l) => l.length >= 6) && !wideLines.includes("아직도"), JSON.stringify(wideLines));

  // 4) 의도적 빈 줄 · 목록 · 화자 줄바꿈은 자간이 바뀌어도 보존돼요
  for (const sp of [-3, 4]) {
    const r = openPres(sp);
    const blank = r.say("", "첫 문단이에요. \\n\\n둘째 문단이에요.").filter(Boolean);
    const ys = rows(blank).sort((a, b) => a - b);
    assert.strictEqual(ys.length, 2);
    assert.strictEqual(ys[1] - ys[0], 78, `${sp}: 빈 줄이 사라졌어요 ${ys}`);
    const list = byRow(r.say("", "안내 사항이에요 \\n- 목록 하나 \\n1. 번호 둘 \\n화자: 대사 셋"));
    assert.strictEqual(list.length, 4, `${sp}: ${JSON.stringify(list)}`);
    errors(r);
  }
  errors(r0);
  errors(rTight);
  errors(rWide);
};

tests["자간은 이름 · 선택지 · 대사 기록에도 먹어요"] = () => {
  const width = (cfg) => {
    const r = open(cfg);
    r.say("장첩첩", "가나다", NAME16);
    r.run('tv.canvas.TextChoice.setupChoice([{text:"가나다라",index:0}])');
    r.run('tv.system.replay.replay = ["가나다라마", "둘째 줄", "셋째"]; tv.scene = {}; tv.scene = new SReplay(0); if (!tv.scene.opView) tv.scene.init();');
    const view = r.ctx.tv.scene.opView;
    const box = labels(r.ctx.tv.canvas.TextChoice)[0];
    const texts = [];
    (function walk(e) { if (e.kind === "text" && e.text) texts.push(e.x); e.kids.forEach(walk); })(box.element);
    errors(r);
    return { name: r.msg().nameText.textWidth, mid: r.msg().nameText.x + r.msg().nameText.textWidth / 2, choice: texts, log: view.childList[0].textWidth, step: view.childList[1].y - view.childList[0].y };
  };
  const a = width({});
  const b = width({ letterSpacing: 6, lineHeight: 57 });
  assert.strictEqual(b.name - a.name, 18);
  assert.ok(Math.abs(b.mid - a.mid - 3) <= 1, `${a.mid} ${b.mid}`);
  assert.strictEqual(b.choice.length, 4, JSON.stringify(b.choice));
  assert.strictEqual(b.choice[1] - b.choice[0], 32);
  assert.ok(b.log > a.log && b.step === 38 && a.step === 26, JSON.stringify([a, b]));
};

tests["스킨은 2배 글자를 줄여서 놓고 글자마다 제 폭이에요"] = () => {
  const r = open(SKIN);
  r.run(WINDOW);
  const g = r.say("장첩첩", "안녕, i가 W보다 좁아요.", NAME16).filter(Boolean);
  assert.ok(g.every((e) => Math.abs(e.sx - KX) < 1e-6 && Math.abs(e.sy - KY) < 1e-6 && e.font && e.font.glyphs), "2배 글자가 아니에요");
  const step = Object.fromEntries(g.slice(0, -1).map((e, i) => [e.text, g[i + 1].x - e.x]));
  assert.ok(step.i < 12 && step.i < step["안"] && step["안"] < 26, JSON.stringify(step));
  assert.strictEqual(r.msg().view.element.kind, "container", "대사 판이 효과판이면 또렷하지 않아요");
  const pic = r.ctx.tv.canvas.GamePictrue[10].element;
  assert.ok(/shape_maedan\/meok\//.test(pic.url) && pic.sx === 0.5, pic.url);
  const tag = r.msg().nameText;
  const [bx, by, bw, bh] = SHAPE.name_tag.left;
  assert.ok(tag.x >= bx && tag.x + tag.textWidth <= bx + bw && tag.y >= by - 1 && tag.y < by + bh, `${tag.x} ${tag.y}`);
  errors(r);
};

tests["아주 긴 이름은 이름표 안에 들어갈 때까지 작아져요"] = () => {
  const r = open(SKIN);
  r.run(WINDOW);
  r.say("이름이 아주 긴 저승사자", "가", NAME16);
  const n = r.msg().nameText;
  assert.ok(n.x >= SHAPE.name_tag.left[0] - 1 && n.x + n.textWidth <= SHAPE.name_tag.left[0] + SHAPE.name_tag.left[2] + 2 && n.size !== 0, `${n.x} ${n.textWidth}`);
  assert.strictEqual(n.text, "이름이 아주 긴 저승사자");
};

tests["창이 없는 해설은 원작 자리에 두고 스킨 글자색만 입혀요"] = () => {
  const plain = seen(open({}).say("", "창 없는 말"))[0];
  const g = seen(open({ shape: "maedan", theme: "meok" }).say("", "창 없는 말"))[0];
  assert.strictEqual(g[1], plain[1]);
  assert.deepStrictEqual(g.slice(5).map((v) => v.toString(16)).join(""), SKIN_TEXT);
};

tests["고르면 바로 바뀌고 원작으로 돌리면 흔적이 없어요"] = () => {
  const show = (r) => {
    r.run(WINDOW);
    const glyphs = seen(r.say("장첩첩", LINE, NAME16));
    r.run('tv.canvas.TextChoice.setupChoice([{text:"하나",index:0},{text:"둘",index:1}])');
    const name = r.msg().nameText;
    const pic = r.ctx.tv.canvas.GamePictrue[10].element;
    return JSON.stringify([glyphs, labels(r.ctx.tv.canvas.TextChoice).map((b) => [b.x, b.y, b.width, b.height]), name.x, name.y, name.textWidth, r.msg().view.element.kind, pic.url, pic.sx, pic.x, pic.y]);
  };
  const clean = show(open({}));
  const r = open({});
  const data = r.run("JSON.stringify(tv.data)");
  show(r);
  apply(r, SKIN);
  // 떠 있던 대사 · 그림 · 선택지가 그 자리에서 바뀌어요
  assert.strictEqual(r.msg().view.element.kind, "container");
  assert.strictEqual(r.ctx.tv.canvas.GamePictrue[10].element.sx, 0.5);
  assert.ok(/shape_maedan/.test(JSON.stringify(labels(r.ctx.tv.canvas.TextChoice).map((b) => (b.btn || b).element.url))));
  assert.notStrictEqual(show(r), clean);
  apply(r, { shape: "original", theme: "original" });
  assert.strictEqual(r.msg().view.element.kind, "show");
  assert.strictEqual(r.ctx.tv.canvas.GamePictrue[10].element.sx, 1);
  assert.strictEqual(show(r), clean);
  assert.strictEqual(r.run("JSON.stringify(tv.data)"), data, "엔진 자료를 고쳤어요");
  assert.ok(Object.keys(r.storage).every((k) => k.startsWith("touqi_mod")), Object.keys(r.storage).join());
  errors(r);
};

tests["선택지: 다섯 개 · 긴 글 · 제한 시간 · 자리가 정해진 단추"] = () => {
  const r = open(SKIN);
  const long = "아주아주 길어서 한 줄에 다 안 들어갈 것 같은 선택지 글이에요";
  const list = [0, 1, 2, 3, 4].map((i) => ({ text: i === 2 ? long : "선택 " + i, index: i }));
  r.ctx.__list = list;
  r.run('tv.canvas.TextChoice.setupChoice(__list); tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,0,338,420);');
  const items = labels(r.ctx.tv.canvas.TextChoice);
  const plate = (b) => b.btn || b;
  const { row: high, rows: papers } = SHAPE.choice;
  items.forEach((b, i) => {
    const paper = papers[i % papers.length];
    const top = b.y + (plate(b).height - high) / 2; // 종이는 살짝 기울어서 그림이 줄보다 높아요
    assert.ok(top >= 8 && top + high <= 392, `${i}: ${top}`);
    if (i) assert.ok(b.y >= items[i - 1].y + high, "겹쳐요");
    assert.strictEqual(plate(b).width, 520);
    assert.ok(b.label.x === paper.pad && b.label.textWidth <= paper.room[1] + 1, `${i}: ${b.label.x} ${b.label.textWidth}`);
    assert.ok(plate(b).upBtn.endsWith(`/${paper.long && b.label.textWidth > paper.room[0] ? paper.long : paper.art}.png`), `${i}: ${plate(b).upBtn}`);
  });
  const threads = r.ctx.tv.canvas.TextChoice._touqiThreads;
  assert.strictEqual(r.ctx.tv.canvas.TextChoice.sp.childList[0], threads, "실은 종이 뒤예요");
  assert.strictEqual(items.map((b) => b.label.text)[2], long);
  r.run('tv.canvas.TextChoice.setupChoice([{text:"퍼즐",index:0,args:"0,77,88,1"}])');
  const fixed = labels(r.ctx.tv.canvas.TextChoice)[0];
  assert.deepStrictEqual([fixed.x, fixed.y], [77, 88]);
  assert.strictEqual(r.ctx.tv.canvas.TextChoice._touqiThreads, null);
  errors(r);
};

tests["글꼴을 읽는 동안은 원래 글자로 보이고, 다 읽으면 바뀌어요"] = () => {
  const r = open(SKIN, { faceDelay: true });
  r.run(WINDOW);
  assert.strictEqual(r.say("장첩첩", "가나", NAME16)[0].sx, 1);
  for (let i = 0; i < 3; i++) { r.late.splice(0).forEach((go) => go()); r.tick(); }
  assert.ok(Math.abs(r.say("장첩첩", "가나", NAME16)[0].sx - KX) < 1e-6);
  errors(r);
};

tests["재료가 안 깔렸으면 원작 그대로예요"] = () => {
  const r = buildReal(SKIN, { have: [] });
  r.start();
  r.tick();
  r.run(WINDOW);
  assert.strictEqual(r.say("장첩첩", "가나", NAME16)[0].sx, 1);
  assert.ok(!/shape_/.test(r.ctx.tv.canvas.GamePictrue[10].element.url));
  errors(r);
};

tests["촘촘한 그림: 배율 · 자리 · 9조각 · 잘라 내기 · 움직임이 함께 맞고, 다른 그림이 되면 돌아가요"] = () => {
  const r = open(SKIN);
  const url = r.run('fileListFato("Graphics/Button/选项框A.png")');
  assert.ok(/shape_maedan/.test(url), url);
  r.ctx.__u = url;
  const e = r.run("var __s = SALSprite(__u, function () {}); __s");
  assert.deepStrictEqual([e.sx, r.ctx.SAL_getElementWidth(e), r.ctx.SAL_getElementHeight(e)], [0.5, 520, 62]);
  r.ctx.SAL_setElementScale(e, 2, 1);
  assert.deepStrictEqual([e.sx, e.sy], [1, 0.5]);
  r.ctx.SAL_setElementClip(e, 100, 20, 5, 6);
  assert.deepStrictEqual(e.clip, [200, 40, 10, 12]);
  r.run('SAL_runAction(__s, SALAction({ type: "sequence", actions: [SALAction({ type: "zoomTo", targetX: 1, targetY: 1, duration: 1 }), SALAction({ type: "moveTo", targetX: 30, targetY: 40, duration: 1 })] }))');
  assert.deepStrictEqual(Array.from(e.actions[0].actions, (a) => [a.spec.targetX, a.spec.targetY]), [[0.5, 0.5], [30, 40]]);
  r.run('SAL_resetElement(__s, "https://cdn.orig/graphics/ui/姓名框.png")');
  assert.deepStrictEqual([e.sx, e.sy, e.x, e.y, e.clip], [1, 1, 30, 40, [100, 20, 5, 6]]);
  const n = r.run("var __n = SALSprite(__u, function () {}); SAL_ninePartDivide(__n, [10, 10, 10, 10], 600, 80); __n");
  assert.deepStrictEqual([n.nine, n.sx, r.ctx.SAL_getElementWidth(n)], [[[20, 20, 20, 20], 1200, 160], 0.5, 600]);
};

tests["얼굴 그림 · 206/211 제어문자 · plan.dead 대사에서도 자간 · 줄 간격 · 꼴 자리 보정이 유지돼요"] = () => {
  const sayFace = (r, text, a16 = "") => {
    r.ctx.__args = ["", "", text, "face.png", "0", "0", "0", "0", "", "", "", "", "", "", "", "", a16, ""];
    r.run("tv.canvas.message[0].Talk(__args, false); for (var i = 0; i < 4 && (i === 0 || tv.canvas.message[0].isTalking()); i++) { tv.canvas.message[0].drawSpeed = 0; onTouchLong = true; tv.canvas.message[0].updateMessage(true); } onTouchLong = false;");
    return Array.from(r.ctx.tv.canvas.message[0].bitMapFontArr);
  };
  // 1) _touqiHasFace 대사(plan=null): 자간 · 빈칸 · 줄 간격 복원
  const rFace = open({ letterSpacing: 5, lineHeight: 46 });
  const blankBefore = rFace.run("BitmapFont.getInstance().blankSpaceW");
  const gFace = sayFace(rFace, "가 나\\n다 라").filter(Boolean);
  assert.strictEqual(rFace.msg()._touqiStyle.plan, null);
  assert.strictEqual(gFace[1].x - gFace[0].x, 31 + Math.max(1, blankBefore + Math.round(5 * blankBefore / 26)), JSON.stringify(seen(gFace)));
  assert.strictEqual(gFace[2].y - gFace[0].y, 46);
  assert.strictEqual(rFace.run("BitmapFont.getInstance().blankSpaceW"), blankBefore);
  assert.strictEqual(open({}).msg()._touqiStyle, undefined);
  const rFaceDefault = open({});
  sayFace(rFaceDefault, "가 나\\n다 라");
  assert.strictEqual(rFaceDefault.msg()._touqiStyle, null);

  // 2) 꼴 스킨 + _touqiHasFace: 2배 글자 자간 · 창 자리 보정(shift) · 줄 간격
  const rShapeFace = open({ shape: "maedan", theme: "meok", letterSpacing: 4 });
  rShapeFace.run(WINDOW);
  const gShapeFace = sayFace(rShapeFace, "가나\\n다라", NAME16).filter(Boolean);
  const rShapeFace0 = open({ shape: "maedan", theme: "meok", letterSpacing: 0 });
  rShapeFace0.run(WINDOW);
  const gShapeFace0 = sayFace(rShapeFace0, "가나\\n다라", NAME16).filter(Boolean);
  assert.strictEqual(rShapeFace.msg()._touqiStyle.plan, null);
  assert.ok((gShapeFace[1].x - gShapeFace[0].x) > (gShapeFace0[1].x - gShapeFace0[0].x) + 3, `${gShapeFace[1].x - gShapeFace[0].x} vs ${gShapeFace0[1].x - gShapeFace0[0].x}`);
  assert.strictEqual(gShapeFace[2].y - gShapeFace[0].y, SHAPE.text.line);
  assert.strictEqual(gShapeFace[0].y, 450 + SHAPE.dialog.shift[1]);

  // 3) 211(\k[n]) 제어문자 대사(plan=null): 자간 · 줄 간격 유지
  const r211 = open({ letterSpacing: 5, lineHeight: 46 });
  const g211 = r211.say("", "가나\\k[2]다라\\n마바").filter(Boolean);
  assert.strictEqual(r211.msg()._touqiStyle.plan, null);
  assert.strictEqual(g211.map((e) => e.text).join(""), "가나□□마바");
  assert.strictEqual(g211[1].x - g211[0].x, 31);
  assert.strictEqual(g211[3].x - g211[2].x, 31);
  assert.strictEqual(g211[4].y - g211[0].y, 46);
  assert.strictEqual(r211.run("BitmapFont.getInstance().blankSpaceW"), blankBefore);

  // 4) 206(\>) 제어문자 대사(plan=null): 206 직전 글자까지 자간 · 줄 간격 유지
  const r206 = open({ letterSpacing: 5, lineHeight: 46 });
  r206.ctx.__args = ["", "", "가나\\n다라\\>마", "", "0", "0", "0", "0", "", "", "", "", "", "", "", "", "", ""];
  r206.run("tv.canvas.message[0].Talk(__args, false); tv.canvas.message[0].updateMessage(false);");
  assert.strictEqual(r206.msg()._touqiStyle.plan, null);
  for (let step = 0; step < 4; step++) r206.run("tv.canvas.message[0].drawSpeed = 0; tv.canvas.message[0].updateMessage(false);");
  const g206 = Array.from(r206.msg().bitMapFontArr).filter(Boolean);
  assert.strictEqual(g206.map((e) => e.text).join(""), "가나다라");
  assert.strictEqual(g206[1].x - g206[0].x, 31);
  assert.strictEqual(g206[2].y - g206[0].y, 46);
  assert.strictEqual(g206[3].x - g206[2].x, 31);

  // 5) 도중에 변수가 바뀌어 plan.dead 가 돼도 남은 글자에 자간 · 줄 간격 유지
  const rDead = open({ letterSpacing: 5, lineHeight: 46 });
  rDead.ctx.__args = ["", "", "가\\v[1]나\\n다라", "", "0", "0", "0", "0", "", "", "", "", "", "", "", "", "", ""];
  rDead.run("tv.canvas.message[0].Talk(__args, false); tv.canvas.message[0].updateMessage(false);");
  assert.ok(rDead.msg()._touqiStyle.plan && !rDead.msg()._touqiStyle.plan.dead);
  rDead.run("tv.system.vars.getVar = function () { return 9; }; for (var i = 0; i < 3 && tv.canvas.message[0].isTalking(); i++) { tv.canvas.message[0].drawSpeed = 0; onTouchLong = true; tv.canvas.message[0].updateMessage(true); } onTouchLong = false;");
  const gDead = Array.from(rDead.msg().bitMapFontArr).filter(Boolean);
  assert.strictEqual(rDead.msg()._touqiStyle.plan.dead, true);
  assert.strictEqual(gDead.map((e) => e.text).join(""), "가9나다라");
  assert.strictEqual(gDead[1].x - gDead[0].x, 31);
  assert.strictEqual(gDead[3].y - gDead[0].y, 46);
  assert.strictEqual(gDead[4].x - gDead[3].x, 31);
  assert.strictEqual(rDead.run("BitmapFont.getInstance().blankSpaceW"), blankBefore);

  // 6) plan 없는 대사의 긴 줄은 넓은 자간에서도 창을 넘지 않게 자간을 줄이고, plan.dead 도 줄인 자간을 유지해요
  const medFaceText = "가나다라마바사아자차카타파하가";
  const rMedFace = open({ letterSpacing: 10 });
  const gMedFace = sayFace(rMedFace, medFaceText).filter(Boolean);
  assert.strictEqual(rMedFace.msg()._touqiStyle.plan, null);
  assert.ok(rMedFace.msg()._touqiStyle.spacing > 0 && rMedFace.msg()._touqiStyle.spacing < 10, `얼굴 대사 자간이 창에 맞게 줄어야 해요: ${rMedFace.msg()._touqiStyle.spacing}`);
  assert.ok(Math.max(...gMedFace.map((e) => e.x + 26)) <= 810, `얼굴 대사 가로 넘침: ${Math.max(...gMedFace.map((e) => e.x + 26))}`);

  const longFaceText = "가나다라마바사아자차카타파하가나다";
  const rLongFace = open({ letterSpacing: 10 });
  const gLongFace = sayFace(rLongFace, longFaceText).filter(Boolean);
  assert.strictEqual(rLongFace.msg()._touqiStyle, null, "아주 긴 얼굴 대사는 자간 0(원작)으로 돌아가야 해요");
  assert.ok(Math.max(...gLongFace.map((e) => e.x + 26)) <= 810, `얼굴 대사 긴 줄 가로 넘침: ${Math.max(...gLongFace.map((e) => e.x + 26))}`);

  const rLong211 = open({ letterSpacing: 10 });
  const gLong211 = rLong211.say("", "가나다라마바사아자차카타파하\\k[2]가나다라마").filter(Boolean);
  assert.ok(!rLong211.msg()._touqiStyle || (rLong211.msg()._touqiStyle.plan === null && rLong211.msg()._touqiStyle.spacing < 10));
  assert.ok(Math.max(...gLong211.map((e) => e.x + 26)) <= 810, `211 긴 줄 가로 넘침: ${Math.max(...gLong211.map((e) => e.x + 26))}`);

  const rLong206 = open({ letterSpacing: 10 });
  rLong206.ctx.__args = ["", "", "가나다라마바사아자차카타파하가나다라\\>마", "", "0", "0", "0", "0", "", "", "", "", "", "", "", "", "", ""];
  rLong206.run("tv.canvas.message[0].Talk(__args, false); for (var i = 0; i < 20; i++) { tv.canvas.message[0].drawSpeed = 0; tv.canvas.message[0].updateMessage(false); }");
  const gLong206 = Array.from(rLong206.msg().bitMapFontArr).filter(Boolean);
  assert.ok(!rLong206.msg()._touqiStyle || (rLong206.msg()._touqiStyle.plan === null && rLong206.msg()._touqiStyle.spacing < 10));
  assert.ok(Math.max(...gLong206.map((e) => e.x + 26)) <= 810, `206 긴 줄 가로 넘침: ${Math.max(...gLong206.map((e) => e.x + 26))}`);

  const rLongDead = open({ letterSpacing: 10 });
  rLongDead.ctx.__args = ["", "", "가\\v[1]나다라마바사아자차카타파하가나다라\\n둘째 줄도 꽤 길어서 창에 맞게요", "", "0", "0", "0", "0", "", "", "", "", "", "", "", "", "", ""];
  rLongDead.run("tv.canvas.message[0].Talk(__args, false); tv.canvas.message[0].updateMessage(false);");
  const plannedSp = rLongDead.msg()._touqiStyle.plan.spacing;
  assert.strictEqual(rLongDead.msg()._touqiStyle.spacing, plannedSp, "plan 이 정한 자간이 st.spacing 에 반영돼야 해요");
  rLongDead.run("tv.system.vars.getVar = function () { return 9; }; for (var i = 0; i < 3 && tv.canvas.message[0].isTalking(); i++) { tv.canvas.message[0].drawSpeed = 0; onTouchLong = true; tv.canvas.message[0].updateMessage(true); } onTouchLong = false;");
  assert.strictEqual(rLongDead.msg()._touqiStyle.plan.dead, true);
  assert.strictEqual(rLongDead.msg()._touqiStyle.spacing, plannedSp);

  // 7) countLines() 실패 시 Infinity 로 처리해 넓힌 줄 간격이 원래 간격(extraLine=0)으로 돌아가요
  const rBadCount = open({ lineHeight: 55 });
  rBadCount.run("var __origMade = utils.madeString, __madeN = 0; utils.madeString = function () { if (++__madeN > 1) throw new Error('파싱 실패'); return __origMade.apply(this, arguments); };");
  rBadCount.ctx.__args = ["", "", "가\\n나", "face.png", "0", "0", "0", "0", "", "", "", "", "", "", "", "", "", ""];
  rBadCount.run("tv.canvas.message[0].Talk(__args, false); utils.madeString = __origMade;");
  assert.strictEqual(rBadCount.msg()._touqiStyle, null, "countLines 실패 시 extraLine 은 0 이어야 해요");

  errors(rFace);
  errors(rShapeFace);
  errors(r211);
  errors(r206);
  errors(rDead);
  errors(rMedFace);
  errors(rLongFace);
  errors(rLong211);
  errors(rLong206);
  errors(rLongDead);
  errors(rBadCount);
};

tests["색 효과가 걸린 그림은 꼴 전환 · 크기 변경 · 원작 복귀 때 마스크 배율과 오프셋이 복구돼요"] = () => {
  const r = open(SKIN, {
    edit: (src) => { const out = src.replace(/("file":"pick-1\.png"[^}]*"at":)\[0,0\]/g, "$1[3,4]"); assert.notStrictEqual(out, src); return out; },
  });
  const shapeUrl = r.run('fileListFato("Graphics/Button/选项框A.png")');
  const origUrl = "https://cdn.orig/graphics/ui/姓名框.png";
  r.ctx.__su = shapeUrl;
  r.ctx.__ou = origUrl;
  // 원작 그림에 마스크를 건 뒤 꼴 그림으로 교체 -> 꼴 배율(1/2)과 오프셋(+3, +4) 적용
  const e = r.run('var __m = SALSprite(__ou, function () {}); SAL_setMask(__m, "mask.png", { type: 19, zoomX: 1, zoomY: 1, offsetX: 10, offsetY: 20 }); __m');
  assert.deepStrictEqual([e.mask.zoomX, e.mask.zoomY, e.mask.offsetX, e.mask.offsetY], [1, 1, 10, 20]);
  r.run("SAL_resetElement(__m, __su)");
  assert.deepStrictEqual([e.mask.zoomX, e.mask.zoomY, e.mask.offsetX, e.mask.offsetY], [0.5, 0.5, 13, 24]);
  // 크기를 따로 바꾼 그림(2배 크기 -> scaleRatio = 1)에도 마스크 배율이 따라가요
  r.run("SAL_setElementSize(__m, 1040, 124)");
  assert.deepStrictEqual([e.mask.zoomX, e.mask.zoomY, e.mask.offsetX, e.mask.offsetY], [1, 1, 13, 24]);
  // 원작 그림으로 되돌리면 원래 마스크 배율 · 오프셋으로 복구돼요
  r.run("SAL_resetElement(__m, __ou)");
  assert.deepStrictEqual([e.mask.zoomX, e.mask.zoomY, e.mask.offsetX, e.mask.offsetY], [1, 1, 10, 20]);
  // 꼴 그림 상태에서 마스크를 새로 걸고 원작으로 되돌려도 복구돼요
  const e2 = r.run('var __m2 = SALSprite(__su, function () {}); SAL_setMask(__m2, "mask.png", { type: 19, zoomX: 2, zoomY: 2, offsetX: 5, offsetY: 6 }); __m2');
  assert.deepStrictEqual([e2.mask.zoomX, e2.mask.zoomY, e2.mask.offsetX, e2.mask.offsetY], [1, 1, 8, 10]);
  r.run("SAL_resetElement(__m2, __ou)");
  assert.deepStrictEqual([e2.mask.zoomX, e2.mask.zoomY, e2.mask.offsetX, e2.mask.offsetY], [2, 2, 5, 6]);
  // 마스크를 지운 뒤 교체하면 다시 살아나지 않아요
  r.run('SAL_setMask(__m2, "", null); SAL_resetElement(__m2, __su);');
  assert.strictEqual(e2.mask, null);
  errors(r);
};

const READY = Object.keys(JSON.parse(process.env.SHAPES).shapes);

tests["줄을 이어 붙이다 만 낱말 하나짜리 줄이 안 남아요"] = () => {
  const text = "좋은 생각이에요. 옛날에 이 \\n극단이 급히 철수하느라 짐도 \\n미처 못 챙겨 갔거든요. 무대 뒤에 \\n그때 남은 물건이 꽤 있을 거예요.";
  for (const id of READY.filter((n) => JSON.parse(process.env.SHAPES).shapes[n].text.reflow)) {
    const r = open({ shape: id }, { have: [...HAVE, "shape_" + id] });
    const m = r.ctx.__TOUQI_MODS__;
    const { dialog: box, text: t } = JSON.parse(process.env.SHAPES).shapes[id];
    const p = m.planDialog(text, { x0: 320, y0: 405, ...m.dialogStart(box, 320, 405), look: { face: m.readyFace(), size: t.size, spacing: 0 }, step: t.line, right: box.right, top: box.top, bottom: box.bottom, limit: 900, reflow: true, boxed: true });
    const rows = {};
    p.at.forEach((at, i) => { if (at) rows[at[1]] = (rows[at[1]] || "") + p.chars[i]; });
    const lines = Object.keys(rows).map(Number).sort((a, b) => a - b).map((y) => rows[y].trim());
    assert.ok(lines.length <= 3 && lines.slice(0, -1).every((l) => l.length > 8), `${id} ${JSON.stringify(lines)}`);
  }
};

tests["글꼴을 따로 고른 긴 대사는 줄을 붙이기 전에 원작 자리로 물러나거나 줄을 이어서 줄 사이를 벌려요"] = () => {
  const lines = [
    ["\"……여동생은 제 품에 누워 어리광을 부리며 이야기를 \\n들려 달라고 조르곤 했어요. 그런데 그 뒤엔……\"", 160, 460],
    ["\"계단 선생, 남에게 속는 게 얼마나 괴로운지 알아요. 하지만 계속 \\n과거의 고통 속에 살면 버섯 선생의 음모만 이루어질 뿐이에요.\"", 95, 460],
  ];
  for (const id of READY) {
    const m = open({ shape: id }, { have: [...HAVE, "shape_" + id] }).ctx.__TOUQI_MODS__;
    const { dialog: box, text: t } = JSON.parse(process.env.SHAPES).shapes[id];
    const plan = (text, x0, y0, hold = false) => {
      const start = m.dialogStart(box, x0, y0);
      if (hold) start.back = start.x;
      return m.planDialog(text, { x0, y0, ...start, look: { face: null, size: 26, spacing: 0 }, step: t.line, right: box.right, top: box.top, bottom: box.bottom, limit: 952, reflow: false, boxed: true });
    };
    for (const line of lines) {
      const p = plan(...line);
      assert.ok(p.step >= 30 && p.lines <= 4, `${id} ${p.step} ${p.lines}줄 ${line[0]}`);
    }
    // 물러나도 나아지지 않으면 시작 자리와 자간이 한 답에서 나온 값이어야 해요
    const passage = "즈처와 화이윈칭은 다른 얼굴로 바꿔 쓰고 \\n기차에 몰래 탔다. 뒤이어 남들 눈을 피해 익숙한 \\n모습으로 돌아온 채, 가는 내내 당신 옆에 서서 \\n옆자리 사람의 해바라기씨를 까먹었다.";
    const p = plan(passage, 195, 395);
    const start = m.dialogStart(box, 195, 395);
    const pinned = plan(passage, 195, 395, true);
    assert.ok(p.spacing === 0 && [start.x, start.back].includes(p.at[0][0]), `${id} ${p.spacing} ${p.at[0]}`);
    if (p.at[0][0] !== start.x && p.step === pinned.step && p.look.size === pinned.look.size && p.spacing === pinned.spacing) {
      assert.ok(p.lines < pinned.lines, "같은 폭과 크기에서 물러나려면 줄이 줄어야 해요");
    }
  }
};

tests["글꼴을 따로 고른 네 줄 대사는 원작 자리에서 시작하고, 안 들어가면 글자를 조금 줄여요"] = () => {
  const place = (x0, y0) => `0,0|1,${x0 - 260},${y0 - 55}|0,0,0|0,1,0|0,|1,550,365`;
  const text = "(천천히 손을 들어 오른쪽 \\n눈을 가린다) 그런 것 같아요? \\n형의 모습이 이미 제 눈 속에 \\n들어와 사는 것 같아요.";
  const { shapes } = JSON.parse(process.env.SHAPES);
  for (const id of READY) {
    const r = open({ v: 3, shape: id, font: "pixel", textShadow: "soft" }, { have: [...HAVE, "shape_" + id] });
    r.run(WINDOW);
    const g = r.say("수위안", text, place(370, 395)).filter(Boolean);
    const gaps = rows(g).sort((a, b) => a - b).map((y, i, all) => i ? y - all[i - 1] : 99);
    const size = 26 * g[0].sx;
    assert.strictEqual(Math.min(...g.map((e) => e.x)), 370 + shapes[id].dialog.shift[0], id);
    assert.ok(size >= 24 && size <= 26 && g.every((e) => e.sx === g[0].sx && e.sy === g[0].sx) && Math.min(...gaps) >= size + 3 - 0.01, `${id} ${size} ${gaps}`);
    const shadows = r.msg()._touqiShadows;
    assert.ok(shadows.length && shadows.every((e) => e.sx === g[0].sx), `${id} 그림자`);
    assert.strictEqual(r.say("수위안", "짧은 말", place(370, 395))[0].sx, 1, id);
    errors(r);
  }
};

tests["이름 줄에 맞춘 긴 대사가 물러날 때 왼쪽에 선 인물 안으로는 안 들어가요"] = () => {
  const key = require("crypto").createHash("sha1").update("시험.png").digest("hex").slice(0, 8);
  const text = "계단 선생, 남에게 속는 게 얼마나 괴로운지 알아요. 하지만 계속 과거의 고통 속에 살면 버섯 선생의 음모만 이루어질 뿐이에요. 그러니 이제 그만 내려놓고 함께 밖으로 나가요.";
  const first = (id, font, person) => {
    const r = open({ v: 3, shape: id, font }, { have: [...HAVE, "shape_" + id], edit: (src) => { assert.ok(src.includes('"edges":{')); return src.replace('"edges":{', `"edges":{"${key}":[360,650],`); } });
    r.run(WINDOW);
    if (person) r.run('__pic(15,"立绘/시험.png",-370,0)'); // 오른쪽 끝이 280 이에요
    const x = Math.min(...r.say("", text, "0,0|1,-160,405|0,0,0|0,1,0|0,|0,0,0").filter(Boolean).map((e) => e.x));
    errors(r);
    return x;
  };
  let held = 0;
  for (const id of READY) for (const font of ["auto", "pixel"]) {
    const box = JSON.parse(process.env.SHAPES).shapes[id].dialog;
    const back = Math.max(100 + box.shift[0], box.left);
    const [free, stood] = [first(id, font, false), first(id, font, true)];
    assert.ok(free >= back, `${id} ${font} ${free}`);
    if (Math.max(back, box.start || 0) < 272) continue; // 원작 자리가 처음부터 인물 위면 옮기지 않아요
    assert.ok(stood >= 272, `${id} ${font} ${stood}`);
    if (free < 272) held++;
  }
  assert.ok(held > 0, "물러나는 대사가 없어서 가려내지 못했어요");
};

tests["설정 화면이 글꼴 높이를 바꿔 놓은 채로 꼴을 바꿔도 대사 줄 간격이 그대로예요"] = () => {
  const gaps = (r) => { const y = rows(Array.from(r.msg().bitMapFontArr)); return y.slice(1).map((v, i) => v - y[i]); };
  const three = "첫째 줄이에요. \\n둘째 줄이에요. \\n셋째 줄이에요."; // 문장마다 끝나서 이어 붙지 않는 줄
  const finish = "tv.canvas.message.forEach((m) => { for (let i = 0; m && m.view && i < 200; i++) m.updateMessage(true); })";
  for (const id of READY) {
    const have = { have: [...HAVE, "shape_" + id] };
    const want = open({}, have);
    want.say("장첩첩", three, NAME16);
    apply(want, { shape: id });
    want.run(finish);
    assert.ok(gaps(want).length === 2 && gaps(want)[0] >= 34, `${id} ${gaps(want)}`);
    const r = open({}, have);
    r.say("장첩첩", three, NAME16);
    r.run("BitmapFont.getInstance().fontHeight = 18");
    apply(r, { shape: id });
    r.run(finish);
    assert.deepStrictEqual(gaps(r), gaps(want), id);
    assert.strictEqual(r.run("BitmapFont.getInstance().fontHeight"), 18);
  }
};

tests["소리 막대는 화면에 뜬 채로 꼴을 여러 번 바꿔도 채운 만큼이 그대로예요"] = () => {
  for (const id of READY) {
    const other = READY.find((n) => n !== id);
    const r = open({ shape: "original" }, { have: [...HAVE, "shape_" + id, "shape_" + other] });
    r.run('__b = new OScrollBar({ type: 1, bg: "Graphics/UI/滚动条A.png", cover: "Graphics/UI/滚动条B.png", value: 50, max: 100, enableEdit: true })');
    const part = () => r.run("__b").element.kids.find((e) => e.clip);
    const shown = () => { const e = part(); return [e.clip[0] * e.sx, r.ctx.SAL_getElementWidth(e)]; };
    const before = shown();
    assert.ok(Math.abs(before[0] - before[1] / 2) <= 1, String(before));
    for (const shape of [id, other, id, "original"]) {
      apply(r, { shape });
      r.run("__b._touqiReload()");
      const now = shown();
      assert.ok(Math.abs(now[0] - now[1] / 2) <= 1, `${id} → ${shape}: ${now}`);
    }
  }
};

tests["남은 시간이 절반이면 막대도 절반만 보여요"] = () => {
  for (const id of ["original", ...READY]) {
    const r = open({ shape: id }, { have: [...HAVE, "shape_" + id] });
    r.run('tv.canvas.TextChoice.setupChoice([{text:"하나",index:0}]); tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,100,338,504);');
    for (const left of [100, 50, 10]) {
      r.run(`tv.canvas.TextChoice.updateTimeBar(100,${left})`);
      const parts = [];
      (function walk(e) { if (e.clip) parts.push(e.clip[0] * e.sx); e.kids.forEach(walk); })(r.ctx.tv.canvas.TextChoice.sp.element);
      assert.ok(parts.some((w) => Math.abs(w - 284 * left / 100) <= 2), `${id} ${left}%: ${parts}`);
    }
    errors(r);
  }
};

tests["단추 자리를 이야기가 정한 선택지는 남은 시간 막대도 원작 자리예요"] = () => {
  const bar = (r) => JSON.stringify(r.ctx.tv.canvas.TextChoice.sp.element.kids.map((c) => [c.x, c.y]));
  let moved = 0;
  for (const id of READY) {
    const r = open({ shape: id }, { have: [...HAVE, "shape_" + id] });
    const spot = JSON.parse(process.env.SHAPES).shapes[id].choice.timebar;
    const set = (args) => r.run(`tv.canvas.TextChoice.setupChoice([{text:"하나",index:0${args}}]); tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,100,338,504);`);
    set(',args:"0,77,88,1"');
    assert.ok(bar(r).includes("[338,504]"), `${id} 자리가 정해진 단추: ${bar(r)}`);
    apply(r, { shape: "original" });
    apply(r, { shape: id }); // 떠 있는 채 꼴을 바꿔 다시 만들어도 같아요
    assert.ok(bar(r).includes("[338,504]"), `${id} 꼴을 바꾼 뒤: ${bar(r)}`);
    set("");
    assert.ok(bar(r).includes(JSON.stringify(spot || [338, 504])), `${id} 스킨이 놓은 단추: ${bar(r)}`);
    if (spot) moved++;
    errors(r);
  }
  assert.ok(moved > 0, "막대를 옮기는 꼴이 없어서 가려내지 못했어요");
};

tests["자간을 바꿔도 띄어쓰기가 남고, 번호 칸과 글 시작 자리가 안 움직여요"] = () => {
  for (const id of READY) {
    const starts = [-4, 0, 10].map((letterSpacing) => {
      const r = open({ shape: id, letterSpacing }, { have: [...HAVE, "shape_" + id] });
      const m = r.ctx.__TOUQI_MODS__;
      const g = r.say("", "가 나", NAME16);
      assert.ok(g[2].x - g[0].x >= JSON.parse(process.env.SHAPES).shapes[id].text.size * (JSON.parse(process.env.SHAPES).shapes[id].text.wide || 1) * 0.92, `${id} ${letterSpacing}: ${g[2].x - g[0].x}`);
      assert.ok(m.readyFace());
      r.run('tv.canvas.TextChoice.setupChoice([{text:"하나",index:0},{text:"둘째는 조금 더 긴 글이에요",index:1}])');
      errors(r);
      return labels(r.ctx.tv.canvas.TextChoice).map((b) => b.label.x);
    });
    if (JSON.parse(process.env.SHAPES).shapes[id].choice.align === "left") starts.forEach((s) => assert.deepStrictEqual(s, starts[0], id));
  }
};

tests["장평과 자간은 원작 도트에도 스킨에도 먹고, 원작 선택지 단추를 안 넘어요"] = () => {
  const span = (cfg) => {
    const r = open(cfg, { have: [...HAVE, ...READY.map((id) => "shape_" + id)] });
    const g = r.say("", "가나다라", NAME16);
    errors(r);
    return g[3].x - g[0].x;
  };
  for (const cfg of [{ font: "pixel" }, ...READY.map((shape) => ({ shape, theme: "meok" }))]) {
    const base = span(cfg);
    const near = (got, want) => assert.ok(Math.abs(got - want) <= 4, `${JSON.stringify(cfg)} ${got} ${want}`);
    near(span({ ...cfg, textWide: 70 }), base * 0.7);
    near(span({ ...cfg, textWide: 110 }), base * 1.1);
    near(span({ ...cfg, letterSpacing: 10 }), base + 30);
    assert.ok(span({ ...cfg, letterSpacing: -4 }) <= base - 2, `${JSON.stringify(cfg)} ${span({ ...cfg, letterSpacing: -4 })} ${base}`);
  }
  const r = open({ font: "pixel", textWide: 110, letterSpacing: 10 });
  r.run('tv.canvas.TextChoice.setupChoice([{text:"복도 끝의 불빛을 본다",index:0}])');
  errors(r);
  const { box, label } = labels(r.ctx.tv.canvas.TextChoice).map((b) => ({ box: b, label: b.label }))[0];
  const plate = box.btn || box;
  assert.ok(label.x >= 0 && label.x + label.textWidth - 10 <= plate.width, `${label.x} ${label.textWidth} ${plate.width}`);
};

tests["두칠 테마에서 도트를 고르면 긴 이름도 양쪽 이름판 안에 남아요"] = () => {
  const r = open({ ...SKIN, v: 3, font: "pixel", reduceMotion: true });
  r.run(WINDOW);
  for (const [textWide, letterSpacing] of [[100, 0], [70, 10], [110, -4]]) {
    apply(r, { textWide, letterSpacing });
    for (const [side, at] of [["left", 195], ["right", 550]]) {
      const [x, y, w, h] = SHAPE.name_tag[side];
      for (const name of ["하늘", "별빛관 경비대장(야간)", "하늘", '"가 나다라"']) {
        r.say(name, "가", NAME16.replace("195", at));
        const n = r.msg().nameText;
        const paper = r.msg()._touqiTag.element;
        const width = (paper.nine ? paper.nine[1] : paper.w) * paper.sx;
        const last = n.childList[n.childList.length - 1];
        assert.strictEqual(n.text, name);
        assert.ok(n.x >= x && n.x + last.x + r.game[last.text] * last.element.sx <= x + width - 40);
        assert.ok(n.y >= y && n.y + 26 * last.element.sy <= y + h);
        assert.ok(paper.y + paper.h * paper.sy < SHAPE.dialog.top);
        if (name === "하늘") assert.strictEqual(width, w + 40);
        if (name.length === 12 && textWide === 100) {
          assert.ok(width > w + 40);
          assert.strictEqual(last.element.sx, 1);
        }
      }
    }
  }
  errors(r);
};

tests["두칠 테마에서 도트를 고르면 긴 선택지도 종이 안에 남아요"] = () => {
  const r = open({ ...SKIN, v: 3, font: "pixel", reduceMotion: true });
  const text = "가나다 라마바 사아자 차카타 파하가 나다라";
  r.ctx.__list = [0, 1, 2, 3].map((index) => ({ text, index }));
  r.run("tv.canvas.TextChoice.setupChoice(__list)");
  for (const textWide of [100, 70, 110, 100]) {
    apply(r, { textWide });
    const boxes = labels(r.ctx.tv.canvas.TextChoice);
    assert.strictEqual(boxes.length, 4);
    boxes.forEach((box, i) => {
      const label = box.label;
      const paper = SHAPE.choice.rows[i];
      const last = label.childList[label.childList.length - 1];
      const end = last.x + 26 * last.element.sx;
      assert.strictEqual(label.text, text);
      assert.strictEqual(label.childList.length, text.length);
      assert.strictEqual(last.element.sy, 1);
      assert.ok(end <= paper.room[1] && box.x + label.x + end <= 960);
      if (textWide === 70) assert.strictEqual(last.element.sx, 0.7);
    });
  }
  errors(r);
};

tests["저장 칸 글자는 꼴의 바탕에서 읽히는 색이고, 원작이면 그대로예요"] = () => {
  const ink = (cfg) => {
    const r = open(cfg, { have: [...HAVE, ...READY.map((id) => "shape_" + id)] });
    r.run(`tv.data.System.SaveData={showMapName:true,showDate:true,backimage:__name("档案.png"),max:6,column:3,spanRow:205,spanCol:245,showMinPic:false,nameX:5,nameY:119,dateX:40,dateY:145,viewport:{x:35,y:100,width:700,height:410},
      backButton:{index:3,x:0,y:0},closeButton:{index:3,x:740,y:240},turnPageSwitch:1,previousPageBtn:{index:3,x:760,y:135},nextPageBtn:{index:3,x:865,y:135},pageNumberTextPos:{x:805,y:146},fontSize:18};
      tv.data.System.Buttons[3]={image1:__name("档案按钮.png"),image2:__name("档案按钮.png")}; gLoadAssets.isNeedLoad=function(){return false}; operationFrame={loadShot:function(){}}; localProjectPath="x"; hasFileItem=function(){return false}; timerPublish=false;
      GloableData.getInstance().isCloud=0; tv.system.rwFile={buttonState:[],loadHeadData:function(n,cb){cb(n===1?["2026/12/24","복도","",0,0,0]:null)}}; __s=new SSavefile(false,true); if(!__s.childList.length)__s.init();`);
    let got = null;
    (function walk(e) { if (e.kind === "text" && e.text === "복도") got = e.color; e.kids.forEach(walk); })(r.run("__s").element);
    errors(r);
    if (cfg.shape) {
      const s = r.run("__s");
      const cells = s.childList.flatMap((n) => n.childList || []).filter((n) => n.btn && n.text1);
      assert.strictEqual(cells.map((c) => Number(Boolean(c._touqiCover))).join(""), "100000", "찬 칸에만 조각 틀을 덮어요");
      const full = cells[0].childList;
      assert.ok(full.indexOf(cells[0]._touqiCover) > full.indexOf(cells[0].image) && full.indexOf(cells[0]._touqiCover) < full.indexOf(cells[0].text1), "틀은 그림 위 · 글 아래예요");
      assert.strictEqual(new Set(cells.map((c) => c.btn.upBtn)).size, 6, "빈 칸마다 달이 달라요");
      s.changePage(1);
      assert.strictEqual(s._touqiPages.length, 3, "쪽 번호는 큰 숫자예요");
      const page = s.childList.filter((n) => /^\d+ \/ \d+$/.test(n.text || ""))[0];
      assert.strictEqual(page.visible, false);
    }
    return [got.r, got.g, got.b];
  };
  const plain = ink({});
  for (const id of READY) for (const theme of ["meok"]) {
    const want = JSON.parse(process.env.SHAPES).colors[theme].desk; // 찬 칸은 밝은 종이예요
    const hex = "#" + ink({ shape: id, theme }).map((v) => v.toString(16).padStart(2, "0")).join("");
    assert.strictEqual(hex, want.toLowerCase(), `${id} ${theme}`);
  }
  assert.deepStrictEqual(ink({}), plain);
};

// ---- 게임의 모든 대사 · 이름 · 선택지 ----
function everyLine() {
  const all = JSON.parse(fs.readFileSync(process.env.ALL_LINES, "utf8"));
  const out = { lines: all.lines.length, names: all.names.length, choices: all.choices.length, runs: 0, squeezed: 0, air: 3, tight: {}, over_person: 0, shapes: READY };
  const bad = [];
  const count = {};
  const note = (why, text) => { count[why[0]] = (count[why[0]] || 0) + 1; if (count[why[0]] <= 4) bad.push([...why, text]); };
  const source = JSON.parse(process.env.SHAPES).shapes;
  const looks = [];
  for (const spacing of [-4, 3, 10]) for (const step of [32, 39, 60]) looks.push([null, spacing, step]);
  for (const id of out.shapes) for (const [spacing, step] of [[null, null], [10, 60], [-2, 32]]) looks.push([id, spacing, step]); // 꼴마다 제 값으로
  for (const id of out.shapes) for (const [spacing, step] of [[0, null], [-3, null], [10, 60]]) looks.push([id, spacing, step, true]); // 글꼴을 따로 고르면 26칸 글자예요
  const real = {};
  for (const id of out.shapes) {
    real[id] = open({ shape: id, theme: "meok" }, { have: [...HAVE, "shape_" + id] });
    assert.ok(real[id].ctx.__TOUQI_MODS__.readyFace(), "2배 글꼴을 못 읽었어요");
  }
  for (const [id, wantSpacing, wantStep, plain] of looks) {
    out.runs++;
    const m = real[id || READY[0]].ctx.__TOUQI_MODS__;
    const box = id && source[id].dialog;
    const size = id && !plain ? source[id].text.size : 26;
    const spacing = wantSpacing === null ? source[id].text.spacing : wantSpacing;
    const step = wantStep === null ? source[id].text.line : wantStep;
    const where = `${id || "원작"}${plain ? " 26칸 글자" : ""} ${spacing} ${step}`;
    for (const [text, x0, y0, right, left] of all.lines) {
      const boxed = Boolean(id) && m.inShapeWindow(box, x0, y0);
      const o = { x0, y0, x: x0, y: y0, look: { face: id && !plain ? m.readyFace() : null, size, spacing }, step, right: boxed ? box.right : 806, top: boxed ? box.top : 405, bottom: boxed ? box.bottom : 534, limit: right - (spacing > 0 || id ? 8 : 0), reflow: Boolean(spacing || (id && !plain && source[id].text.reflow)), boxed };
      if (boxed) Object.assign(o, m.dialogStart(box, x0, y0, left));
      const p = m.planDialog(text, o);
      if (!p) { note(["셈을 못 해요", where], text); continue; }
      let low = 0;
      let far = 0;
      let had = 0;
      for (let i = 0; i < p.at.length; i++) {
        if (!p.at[i]) { note(["빠진 글자", where], text); break; }
        had++;
        if (p.chars[i] === " ") continue;
        low = Math.max(low, p.at[i][1]);
        far = Math.max(far, p.at[i][0] + m.glyphAdvance(p.chars[i], { ...p.look, spacing: 0 }));
      }
      const parts = text.replace(/\/[cC]\[[^\]]*\]|\\[cCwWsS]\[[^\]]*\]/g, "").split(/\\n/);
      if (!/[\\/|]/.test(parts.join("")) && had !== parts.join("").length) note(["글자 수가 달라요", where], text);
      const was = x0 + Math.max(...parts.map((l) => [...l.trimEnd()].reduce((n, c) => n + m.glyphAdvance(c, { face: null, size: 26, spacing: 0 }), 0)));
      if (far > (boxed ? box.right : Math.max(was, Math.min(o.right, o.limit))) + 1.5) note(["오른쪽 넘침", where, far], text);
      if (low + p.look.size > (boxed ? (plain ? 531 : box.bottom + 1) : 540)) note(["아래 넘침", where, low + p.look.size], text);
      if (boxed ? p.at[0][1] < box.top || p.at[0][0] < box.left : y0 >= 420 && p.at[0][1] < 405) note(["위나 왼쪽 넘침", where, p.at[0]], text);
      if (boxed && p.lines > 1 && p.step < p.look.size + (p.look.face ? 2 : out.air)) note(["줄이 겹쳐요", where, p.step], text);
      if (boxed) {
        // 원작 자리(꼴의 창에 맞춰 옮긴 만큼은 빼고)보다 왼쪽으로 가거나 왼쪽 인물 안으로 물러나면 안 돼요. 8 은 원작도 겹치는 만큼이에요
        const start = Math.min(...p.at.map((at, i) => p.chars[i] === " " ? Infinity : at[0]));
        if (start < Math.max(x0 + box.shift[0], box.left) - 0.5) note(["원작 자리보다 왼쪽", where, start, x0], text);
        if (left && start < left - 8.5) {
          if (o.x >= left - 8) note(["왼쪽 인물 안으로 들어가요", where, start, left], text);
          else if (id === READY[0] && plain && spacing === 0) out.over_person++;
        }
        if (plain && spacing === 0) out.tight[id] = (out.tight[id] || 0) + (p.lines > 1 && p.step <= p.look.size + out.air ? 1 : 0);
      }
      if (p.spacing !== spacing || p.step !== step) out.squeezed++;
    }
  }
  for (const id of out.shapes) {
    const r = real[id];
    const tag = source[id].name_tag;
    for (const letterSpacing of [0, -4, 10]) {
      apply(r, { letterSpacing });
      r.run(WINDOW);
      for (const [side, at] of [["left", 195], ["right", 550]]) for (const name of all.names) {
        r.say(name, "가", NAME16.replace("195", at));
        const n = r.msg().nameText;
        const [x, y, w, h] = tag[side];
        const xs = n.childList.map((c) => c.x);
        const ys = n.childList.map((c) => c.y);
        if (!xs.length) { note(["이름이 사라졌어요", id, side], name); continue; }
        const size = n._touqiInk?.size || tag.size || 26;
        const wide = tag.vertical ? Math.max(...xs) + size : n.textWidth - Math.max(0, n._touqiInk?.spacing || 0);
        const tall = tag.vertical ? Math.max(...ys) + size : size;
        if (n.x < x - 1 || n.x + wide > x + w + 1 || n.y < y - 1 || n.y + tall > y + h + 1) note(["이름 넘침", id, side, letterSpacing, n.x, n.y, wide, tall], name);
      }
      for (let i = 0; i < all.choices.length; i += 4) {
        r.ctx.__list = all.choices.slice(i, i + 4).map((text, index) => ({ text, index }));
        r.run("tv.canvas.TextChoice.setupChoice(__list)");
        const buttons = labels(r.ctx.tv.canvas.TextChoice);
        if (buttons.length !== r.ctx.__list.length) note(["선택지가 사라졌어요", id, letterSpacing], all.choices[i]);
        buttons.forEach((b, k) => {
          const plate = (b.btn || b).width;
          if (!Number.isFinite(plate) || plate <= 0) note(["선택지 너비가 없어요", id], all.choices[i + k]);
          if (!b.label || b.label.x < 14 || b.label.x + b.label.textWidth > plate - 10) note(["선택지 넘침", id, letterSpacing, b.label && b.label.textWidth], all.choices[i + k]);
        });
      }
    }
    errors(r);
  }
  assert.deepStrictEqual([bad, count], [[], {}]);
  return out;
}

// ---- 원작 이야기의 제한 시간 선택지를 엔진이 받는 그대로(1010 은 setupChoiceEX, 1011 은 setupChoiceEX2) 놓아 봐요 ----
function everyTimed() {
  const events = JSON.parse(fs.readFileSync(process.env.ALL_TIMED, "utf8"));
  const shapes = JSON.parse(process.env.SHAPES).shapes;
  const play = (r, [op, a]) => {
    const own = op === 1011;
    const at = a[1] === "1" ? [-2001, -2001] : [parseInt(a[2], 10), parseInt(a[3], 10)];
    const list = [];
    for (let row = 0, i = own ? 15 : 9; i < a.length; row++, i += own ? 3 : 2) {
      if (!a[i]) continue;
      if (a[i].includes("ORGTIMEOVER|")) break;
      list.push(own ? { text: a[i], index: row, needIcon: false, args: a[14] === "1" ? a[i + 2] : null } : { text: a[i], index: row, needIcon: false });
    }
    r.ctx.__a = { a, list, at };
    r.run("for (var k = 0; k < 400; k++) if (!tv.data.System.Buttons[k]) tv.data.System.Buttons[k] = tv.data.System.Buttons[0];");
    r.run(own ? 'tv.canvas.TextChoice.setupChoiceEX2(__a.list, __a.at[0], __a.at[1], __a.a[9] == "1" ? __a.a[10] : "", parseInt(__a.a[11]), parseInt(__a.a[12]))' : "tv.canvas.TextChoice.setupChoiceEX(__a.list, __a.at[0], __a.at[1])");
    r.run("tv.canvas.TextChoice.setupTimeBar(__a.a[5], __a.a[6], 60, 60, parseInt(__a.a[7]), parseInt(__a.a[8]))");
    const tc = r.ctx.tv.canvas.TextChoice;
    const items = Array.from(tc.usedList);
    const btns = items.map(({ btn }) => {
      const plate = btn.btn || btn;
      const rect = [btn.x, btn.y, plate.width, plate.height];
      assert.ok(rect.every(Number.isFinite) && plate.width > 0 && plate.height > 0, "선택지 단추의 자리나 크기가 없어요");
      return rect;
    });
    return { fixed: items.filter((i) => i.btnPos).length, count: items.length, btns, kids: tc.sp.element.kids.map((c) => [c.x, c.y]) };
  };
  const bars = (r) => JSON.stringify(r.ctx.tv.canvas.TextChoice.sp.element.kids.map((c) => [c.x, c.y]));
  const out = { events: events.length, fixed: 0, free: 0, shapes: READY };
  const bad = [];
  const bare = open({}, { runtime: false });
  const still = open({});
  for (const ev of events) if (JSON.stringify(play(bare, ev)) !== JSON.stringify(play(still, ev))) bad.push(["원작 꼴인데 모드가 없을 때와 달라요", ev]);
  for (const id of READY) {
    const r = open({ shape: id }, { have: [...HAVE, "shape_" + id] });
    events.forEach((ev, n) => {
      const got = play(r, ev);
      const told = [parseInt(ev[1][7], 10), parseInt(ev[1][8], 10)];
      const fixed = got.fixed > 0;
      if (fixed && got.fixed !== got.count) bad.push(["자리가 섞였어요", id, ev]);
      if (id === READY[0]) out[fixed ? "fixed" : "free"]++;
      const spot = fixed ? told : shapes[id].choice.timebar || told;
      const right = () => bars(r).includes(JSON.stringify(spot));
      if (!right()) bad.push(["막대 자리", id, spot, bars(r), ev]);
      if (got.btns.some(([x, y, w, h]) => x < spot[0] + 284 && x + w > spot[0] && y < spot[1] + 36 && y + h > spot[1])) bad.push(["막대가 단추를 덮어요", id, spot, got.btns, ev]);
      if (n % 8) return;
      apply(r, { shape: "original" });
      apply(r, { shape: id });
      if (!right()) bad.push(["꼴을 바꿨다 되돌린 뒤 막대 자리", id, spot, bars(r), ev]);
    });
    errors(r);
  }
  assert.deepStrictEqual(bad.slice(0, 4), [], `${bad.length}건`);
  return out;
}

tests["대화방의 이름 목록 · 제목도 글꼴 · 장평 · 자간을 따라가고, 되돌리면 원작과 같아요"] = () => {
  const r = open({});
  r.run('tv.data.DFloatButton = [{ x: 0, y: 0, event: [], DFloatItem: [{ type: 1, x: 10, y: 20, stringIndex: 1, color: new OColorVal(158, 34, 20) }] }]; tv.canvas.sFloatButton = new SFloatButton;');
  const node = () => r.ctx.tv.canvas.sFloatButton._touqiItems()[0];
  const look = () => [node().textWidth, ...Array.from(node().childList).map((k) => [k.text, k.x, k.element.sx])];
  const plain = look();
  assert.strictEqual(plain[0], 52);
  apply(r, { textWide: 70 });
  assert.ok(Math.abs(node().textWidth - 52 * 0.7) < 1.5 && node().childList[0].element.sx === 0.7, JSON.stringify(look()));
  apply(r, { textWide: 100, letterSpacing: 4 });
  assert.strictEqual(node().childList[1].x, 30);
  apply(r, { letterSpacing: 0 });
  assert.deepStrictEqual(look(), plain);
  apply(r, SKIN);
  r.tick();
  assert.ok(node().childList[0].element.sx < 1 && node().textWidth < 52, JSON.stringify(look()));
  errors(r);
};

let failed = 0;
const wanted = process.env.ALL_LINES || process.env.ALL_TIMED ? {} : tests;
for (const [name, fn] of Object.entries(wanted)) {
  if (process.env.ONLY && !name.includes(process.env.ONLY)) continue;
  try {
    fn();
  } catch (err) {
    failed++;
    console.error(`\n[FAIL] ${name}\n${String(err.stack).split("\n").filter((l) => l.trim() && l.length < 400).join("\n")}`); // 엔진은 한 줄이 80만 자라 긴 줄은 버려요
  }
}
if (failed) process.exit(1);
// ---- 글꼴 모음의 글꼴로 놓은 모든 대사 · 이름 · 선택지. 글자마다의 진짜 폭으로 셈해요 ----
function everyFace() {
  const all = JSON.parse(fs.readFileSync(process.env.ALL_LINES, "utf8"));
  const out = { faces: {}, lines: all.lines.length };
  const bad = [];
  const count = {};
  const note = (why, text) => { const k = why.slice(0, 2).join(); count[k] = (count[k] || 0) + 1; if (count[k] <= 2) bad.push([...why, text]); };
  for (const font of process.env.FACE_IDS.split(",")) {
    out.faces[font] = { shrunk: 0, dots: 0 };
    for (const shape of [READY[0], "original"]) {
      const skin = shape !== "original";
      const r = open(skin ? { shape, theme: "meok", font } : { font }, { faces: true });
      const m = r.ctx.__TOUQI_MODS__;
      const face = m.readyFace();
      assert.ok(face && face.slots, font);
      const { dialog: box, text: t, name_tag: tag } = JSON.parse(process.env.SHAPES).shapes[READY[0]];
      for (const [size, spacing, step] of skin ? [[t.size, 0, t.line], [Math.round(t.size * 1.15), 10, 60]] : [[24, 0, 39], [28, -2, 32]]) {
        for (const [text, x0, y0, right, left] of all.lines) {
          const boxed = skin && m.inShapeWindow(box, x0, y0);
          const o = { x0, y0, left, x: x0, y: y0, look: { face, size, spacing }, step, right: boxed ? box.right : 806, top: boxed ? box.top : 405, bottom: boxed ? box.bottom : 534, limit: right - (spacing > 0 || skin ? 8 : 0), reflow: true, boxed };
          if (boxed) Object.assign(o, m.dialogStart(box, x0, y0, left));
          const p = m.planDialog(text, o);
          if (!p) { note(["셈을 못 해요", font, shape], text); continue; }
          if (!skin && left && x0 >= left - 8 && y0 >= 340 && p.at[0][0] < left) note(["왼쪽 인물 겹침", font, shape, x0, left], text);
          let low = 0, far = 0;
          p.at.forEach((at, i) => {
            if (p.chars[i] === " ") return;
            if (!Object.prototype.hasOwnProperty.call(face.adv, p.chars[i])) out.faces[font].dots++;
            low = Math.max(low, at[1]);
            far = Math.max(far, at[0] + m.glyphAdvance(p.chars[i], { ...p.look, spacing: 0 }));
          });
          const was = x0 + Math.max(...text.replace(/\/[cC]\[[^\]]*\]|\\[cCwWsS]\[[^\]]*\]/g, "").split(/\\n/).map((l) => [...l.trimEnd()].reduce((n, c) => n + m.glyphAdvance(c, { face: null, size: 26, spacing: 0 }), 0)));
          if (far > (boxed ? box.right : Math.max(was, Math.min(o.right, o.limit))) + 1.5) note(["오른쪽 넘침", font, shape, size, far], text);
          if (low + p.look.size > (boxed ? box.bottom + 1 : 540)) note(["아래 넘침", font, shape, size, low + p.look.size], text);
          if (boxed && p.lines > 1 && p.step < p.look.size + 2) note(["줄이 겹쳐요", font, shape, p.step], text);
          if (p.look.size < size) out.faces[font].shrunk++;
        }
      }
      for (const patch of [{ letterSpacing: 0 }, { letterSpacing: 4, fontSize: "large" }]) {
        apply(r, patch);
        if (skin) {
          r.run(WINDOW);
          for (const [side, at] of [["left", 195], ["right", 550]]) for (const name of all.names) {
            r.say(name, "가", NAME16.replace("195", at));
            const n = r.msg().nameText;
            const [x, , w] = tag[side];
            if (n.x < x - 1 || n.x + n.textWidth - Math.max(0, n._touqiInk.spacing) > x + w + 1) note(["이름 넘침", font, side, n.textWidth], name);
          }
        }
        for (let i = 0; i < all.choices.length; i += 4) {
          r.ctx.__list = all.choices.slice(i, i + 4).map((text, index) => ({ text, index }));
          r.run("tv.canvas.TextChoice.setupChoice(__list)");
          labels(r.ctx.tv.canvas.TextChoice).forEach((b, k) => {
            const plate = (b.btn || b).width;
            if (!b.label || b.label.x < 14 || b.label.x + b.label.textWidth > plate - 10) note(["선택지 넘침", font, shape, b.label && b.label.textWidth, plate], all.choices[i + k]);
          });
        }
      }
      errors(r);
    }
  }
  assert.deepStrictEqual([bad, count], [[], {}]);
  return out;
}
console.log(JSON.stringify(process.env.FACE_IDS ? everyFace() : process.env.ALL_LINES ? everyLine() : process.env.ALL_TIMED ? everyTimed() : { tests: Object.keys(tests).length }));
