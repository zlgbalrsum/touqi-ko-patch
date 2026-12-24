"use strict";
// 꼴 스킨 틀의 시험. 진짜 엔진 대본 위에서 돌려요(real_engine_harness.js). 게임은 켜지 않아요
const assert = require("assert");
const fs = require("fs");
const { buildReal } = require("./real_engine_harness.js");

const HAVE = ["shape_sample", "fonts/notosanshd", "fonts/notoserifhd"];
const SAMPLE = { shape: "sample", theme: "princess" };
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
  const base = seen(open({}).say("", LINE));
  const r = open({ letterSpacing: 5, lineHeight: 46 });
  const g = r.say("", LINE);
  assert.strictEqual(g[1].x - g[0].x, 31);
  assert.deepStrictEqual(rows(g).map((y, i, a) => (i ? y - a[i - 1] : 0)), [0, 46, 46]);
  assert.strictEqual(g.filter(Boolean).length, base.length);
  const wide = open({ letterSpacing: 10, lineHeight: 60 }).say("", "가나다라마바사아자차카타파하 가나다라마바사 \\n가나다라마바사아자차카타파하 가나다라 \\n가나다라마바사아자차카타파하");
  const last = Math.max(...wide.filter(Boolean).map((e) => e.y));
  assert.ok(last + 26 <= 540 && Math.max(...wide.filter(Boolean).map((e) => e.x + 26)) <= 830, String(last));
  errors(r);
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

tests["꼴 스킨은 2배 글자를 절반으로 놓고 글자마다 제 폭이에요"] = () => {
  const r = open(SAMPLE);
  r.run(WINDOW);
  const g = r.say("장첩첩", "안녕, i가 W보다 좁아요.", NAME16).filter(Boolean);
  assert.ok(g.every((e) => e.sx === 0.5 && e.font && e.font.glyphs), "2배 글자가 아니에요");
  const step = Object.fromEntries(g.slice(0, -1).map((e, i) => [e.text, g[i + 1].x - e.x]));
  assert.ok(step.i < 12 && step.i < step["안"] && step["안"] < 26, JSON.stringify(step));
  assert.strictEqual(r.msg().view.element.kind, "container", "대사 판이 효과판이면 또렷하지 않아요");
  const pic = r.ctx.tv.canvas.GamePictrue[10].element;
  assert.ok(/shape_sample\/princess\//.test(pic.url) && pic.sx === 0.5, pic.url);
  const tag = r.msg().nameText;
  assert.ok(tag.x >= 96 && tag.x + tag.textWidth <= 286 && tag.y >= 366 && tag.y < 400, `${tag.x} ${tag.y}`);
  errors(r);
};

tests["아주 긴 이름은 이름표 안에 들어갈 때까지 작아져요"] = () => {
  const r = open(SAMPLE);
  r.run(WINDOW);
  r.say("이름이 아주아주 긴 저승사자 나리님", "가", NAME16);
  const n = r.msg().nameText;
  assert.ok(n.x >= 96 && n.x + n.textWidth <= 288 && n.size !== 0, `${n.x} ${n.textWidth}`);
  assert.strictEqual(n.text, "이름이 아주아주 긴 저승사자 나리님");
};

tests["세로 이름표 · 왼쪽 맞춤 · 번호 · 제한 시간 막대 · 저장과 대사 기록의 자리도 값대로예요"] = () => {
  const swap = (src, pairs) => pairs.reduce((s, [a, b]) => { assert.ok(s.includes(a), a); return s.replace(a, b); }, src);
  const r = open(SAMPLE, { edit: (src) => swap(src, [
    ['"vertical":false,"left":[96,366,190,34]', '"vertical":true,"left":[20,360,34,150]'],
    ['"align":"center","pad":28,"prefix":"","timebar":null', '"align":"left","pad":28,"prefix":"{n}. ","timebar":[111,222]'],
    ['"x":null', '"x":480'],
    ['"screens":{}', '"screens":{"log":{"viewport":{"x":33,"height":300},"closeButton":{"x":7}}}'],
  ]) });
  r.run(WINDOW);
  r.say("장첩첩", "가", NAME16);
  const n = r.msg().nameText;
  const ys = n.childList.map((c) => c.y);
  assert.ok(ys[0] < ys[1] && ys[1] < ys[2] && n.childList.every((c) => c.x === n.childList[0].x), JSON.stringify(ys));
  assert.ok(n.x >= 20 && n.x <= 34 && n.y >= 360 && n.y + ys[2] + 22 <= 510, `${n.x} ${n.y}`);
  const before = r.run("JSON.stringify(tv.data)");
  r.run('tv.canvas.TextChoice.setupChoice([{text:"하나",index:0},{text:"둘",index:1}]); tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,0,338,420);');
  const items = labels(r.ctx.tv.canvas.TextChoice);
  assert.deepStrictEqual(items.map((b) => [b.x, b.label.x, b.label.text]), [[480, 28, "1. 하나"], [480, 28, "2. 둘"]]);
  assert.ok(JSON.stringify(r.ctx.tv.canvas.TextChoice.sp.element.kids.map((c) => [c.x, c.y])).includes("[111,222]"));
  r.run('tv.system.replay.replay = ["가나다"]; tv.scene = {}; tv.scene = new SReplay(0);');
  const s = r.ctx.tv.scene;
  assert.deepStrictEqual([s.opView.x, s.opView.y, s.opView.width, s.opView.height, s.closeButton.x, s.closeButton.y], [33, 100, 640, 300, 7, 10]);
  assert.strictEqual(r.run("JSON.stringify(tv.data)"), before, "엔진 자료를 고쳤어요");
  errors(r);
};

tests["창이 없는 해설은 원작 자리와 색으로 두어요"] = () => {
  const plain = seen(open({}).say("", "창 없는 말"))[0];
  const g = seen(open({ shape: "sample" }).say("", "창 없는 말"))[0];
  assert.strictEqual(g[1], plain[1]);
  assert.deepStrictEqual(g.slice(5), plain.slice(5));
};

tests["색 스킨만 바꿔도 꼴은 그대로이고 그림 · 글자색이 같이 바뀌어요"] = () => {
  const r = open(SAMPLE);
  r.run(WINDOW);
  const a = seen(r.say("장첩첩", "가나다", NAME16));
  apply(r, { theme: "jijeon" });
  const pic = r.ctx.tv.canvas.GamePictrue[10].element;
  assert.ok(/shape_sample\/jijeon\//.test(pic.url), pic.url);
  const b = seen(r.say("장첩첩", "가나다", NAME16));
  assert.deepStrictEqual(a.map((x) => x.slice(0, 5)), b.map((x) => x.slice(0, 5)));
  assert.notDeepStrictEqual(a[0].slice(5), b[0].slice(5));
  errors(r);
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
  apply(r, SAMPLE);
  // 떠 있던 대사 · 그림 · 선택지가 그 자리에서 바뀌어요
  assert.strictEqual(r.msg().view.element.kind, "container");
  assert.strictEqual(r.ctx.tv.canvas.GamePictrue[10].element.sx, 0.5);
  assert.ok(/shape_sample/.test(JSON.stringify(labels(r.ctx.tv.canvas.TextChoice).map((b) => (b.btn || b).element.url))));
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
  const r = open(SAMPLE);
  const long = "아주아주 길어서 한 줄에 다 안 들어갈 것 같은 선택지 글이에요";
  const list = [0, 1, 2, 3, 4].map((i) => ({ text: i === 2 ? long : "선택 " + i, index: i }));
  r.ctx.__list = list;
  r.run('tv.canvas.TextChoice.setupChoice(__list); tv.canvas.TextChoice.setupTimeBar("限时条A.png","限时条B.png",100,0,338,420);');
  const items = labels(r.ctx.tv.canvas.TextChoice);
  const plate = (b) => b.btn || b;
  items.forEach((b, i) => {
    assert.ok(b.y >= 8 && b.y + plate(b).height <= 392, `${i}: ${b.y}`);
    if (i) assert.ok(b.y >= items[i - 1].y + plate(items[i - 1]).height, "겹쳐요");
    assert.strictEqual(plate(b).width, 450);
    assert.ok(b.label.x >= 20 && b.label.x + b.label.textWidth <= 432, `${i}: ${b.label.x} ${b.label.textWidth}`);
  });
  assert.strictEqual(items.map((b) => b.label.text)[2], long);
  r.run('tv.canvas.TextChoice.setupChoice([{text:"퍼즐",index:0,args:"0,77,88,1"}])');
  const fixed = labels(r.ctx.tv.canvas.TextChoice)[0];
  assert.deepStrictEqual([fixed.x, fixed.y], [77, 88]);
  errors(r);
};

tests["색 스킨은 꼴을 안 골라도 예전처럼 돌고, 글자 자리를 안 바꿔요"] = () => {
  const place = (theme) => {
    const r = open({ theme });
    r.run(WINDOW);
    const g = seen(r.say("장첩첩", LINE, NAME16)).map((x) => x.slice(0, 5));
    errors(r);
    return [g, r.msg().view.element.kind, r.ctx.tv.canvas.GamePictrue[10].element.sx];
  };
  const base = place("original");
  for (const theme of ["princess", "jusa", "jijeon", "ikki", "night"]) {
    assert.ok(Object.keys(JSON.parse(process.env.SHAPES).colors).includes(theme), theme);
    assert.deepStrictEqual(place(theme), base, theme);
  }
};

tests["글꼴을 읽는 동안은 원래 글자로 보이고, 다 읽으면 바뀌어요"] = () => {
  const r = open(SAMPLE, { faceDelay: true });
  r.run(WINDOW);
  assert.strictEqual(r.say("장첩첩", "가나", NAME16)[0].sx, 1);
  for (let i = 0; i < 3; i++) { r.late.splice(0).forEach((go) => go()); r.tick(); }
  assert.strictEqual(r.say("장첩첩", "가나", NAME16)[0].sx, 0.5);
  errors(r);
};

tests["재료가 안 깔렸으면 원작 그대로예요"] = () => {
  const r = buildReal(SAMPLE, { have: [] });
  r.start();
  r.tick();
  r.run(WINDOW);
  assert.strictEqual(r.say("장첩첩", "가나", NAME16)[0].sx, 1);
  assert.ok(!/shape_/.test(r.ctx.tv.canvas.GamePictrue[10].element.url));
  errors(r);
};

tests["촘촘한 그림: 배율 · 자리 · 9조각 · 잘라 내기 · 움직임이 함께 맞고, 다른 그림이 되면 돌아가요"] = () => {
  const r = open(SAMPLE);
  const url = r.run('fileListFato("Graphics/Button/选项框A.png")');
  assert.ok(/shape_sample/.test(url), url);
  r.ctx.__u = url;
  const e = r.run("var __s = SALSprite(__u, function () {}); __s");
  assert.deepStrictEqual([e.sx, r.ctx.SAL_getElementWidth(e), r.ctx.SAL_getElementHeight(e)], [0.5, 450, 52]);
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

// ---- 게임의 모든 대사 · 이름 · 선택지 ----
function everyLine() {
  const all = JSON.parse(fs.readFileSync(process.env.ALL_LINES, "utf8"));
  const out = { lines: all.lines.length, names: all.names.length, choices: all.choices.length, runs: 0, squeezed: 0 };
  const bad = [];
  const note = (why, text) => { if (bad.length < 12) bad.push([why, text]); };
  const looks = [];
  for (const spacing of [-4, 3, 10]) for (const step of [32, 39, 60]) looks.push([null, 26, spacing, step, 0]);
  for (const [spacing, step] of [[0, 38], [10, 60], [-4, 32], [4, 44]]) looks.push(["face", 26, spacing, step, 4]);
  const r = open(SAMPLE);
  const m = r.ctx.__TOUQI_MODS__;
  const face = m.readyFace();
  assert.ok(face, "2배 글꼴을 못 읽었어요");
  const plan = m.planDialog;
  for (const [kind, size, spacing, step, shift] of looks) {
    out.runs++;
    for (const [text, x0, y0, right] of all.lines) {
      const o = { x0, y0, x: x0, y: y0 + shift, look: { face: kind ? face : null, size, spacing }, step, right: kind ? 846 : 806, top: kind ? 408 : 405, bottom: kind ? 526 : 534, limit: right - (spacing > 0 || shift ? 8 : 0), reflow: Boolean(kind) };
      const p = plan(text, o);
      if (!p) { note("셈을 못 해요", text); continue; }
      const count = p.at.length;
      let low = 0;
      let far = 0;
      let had = 0;
      for (let i = 0; i < count; i++) {
        if (!p.at[i]) { note("빠진 글자", text); break; }
        had++;
        if (p.chars[i] === " ") continue;
        low = Math.max(low, p.at[i][1]);
        far = Math.max(far, p.at[i][0] + m.glyphAdvance(p.chars[i], p.look) - Math.max(0, p.spacing));
      }
      const parts = text.replace(/\/[cC]\[[^\]]*\]|\\[cCwWsS]\[[^\]]*\]/g, "").split(/\\n/);
      if (!/[\\/|]/.test(parts.join("")) && had !== parts.join("").length) note("글자 수가 달라요", text);
      const was = x0 + Math.max(...parts.map((l) => [...l.trimEnd()].reduce((n, c) => n + m.glyphAdvance(c, { face: null, size: 26, spacing: 0 }), 0)));
      if (far > Math.max(was, Math.min(o.right, o.limit)) + 1.5) note(`오른쪽 넘침 ${far} ${JSON.stringify([kind, spacing, step])}`, text);
      if (low + size > 540) note(`아래 넘침 ${low + size} ${JSON.stringify([kind, spacing, step])}`, text);
      if (y0 >= 420 && p.at[0][1] < 405) note(`이름표에 닿음 ${p.at[0][1]}`, text);
      if (p.spacing !== spacing || p.step !== step) out.squeezed++;
    }
  }
  r.run(WINDOW);
  for (const name of all.names) {
    r.say(name, "가", NAME16);
    const n = r.msg().nameText;
    if (n.x < 96 || n.x + n.textWidth > 288) note(`이름 넘침 ${n.x} ${n.textWidth}`, name);
  }
  for (let i = 0; i < all.choices.length; i += 4) {
    r.ctx.__list = all.choices.slice(i, i + 4).map((text, index) => ({ text, index }));
    r.run("tv.canvas.TextChoice.setupChoice(__list)");
    labels(r.ctx.tv.canvas.TextChoice).forEach((b, k) => { if (!b.label || b.label.x < 14 || b.label.x + b.label.textWidth > 440) note(`선택지 넘침 ${b.label && b.label.textWidth}`, all.choices[i + k]); });
  }
  errors(r);
  assert.deepStrictEqual(bad, []);
  return out;
}

let failed = 0;
const wanted = process.env.ALL_LINES ? {} : tests;
for (const [name, fn] of Object.entries(wanted)) {
  try {
    fn();
  } catch (err) {
    failed++;
    console.error(`\n[FAIL] ${name}\n${String(err.stack).split("\n").filter((l) => l.trim() && l.length < 400).join("\n")}`); // 엔진은 한 줄이 80만 자라 긴 줄은 버려요
  }
}
if (failed) process.exit(1);
console.log(JSON.stringify(process.env.ALL_LINES ? everyLine() : { tests: Object.keys(tests).length }));
