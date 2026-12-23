"use strict";
// 부분별 판 · 배경 잔무늬 · 덮는 색 · 색조 · 번쩍임 · 눈 편한 판 글자색. 부르는 쪽은 test_skin_look.py 예요
const assert = require("assert");
const { buildHarness, FULL_DISK } = require("./engine_harness.js");

const CFG = "touqi_mod_cfg";
const save = (o) => ({ [CFG]: JSON.stringify(o) });
const DOT = "graphics/background/1/길.jpg";
const INDEX = {
  v: 2, eyes: {}, audio: { hs: [], hb: [], im: [] },
  skin: {
    "graphics/ui/设置.png": "skin_setting.png", "graphics/ui/对话框.png": "skin_dialog.png",
    "graphics/ui/姓名框.png": "skin_name.png", "graphics/button/选项框1.png": "skin_pick.png", [DOT]: "skin_dot.jpg",
  },
};
const DISK = FULL_DISK.concat(
  ["princess", "eyeease", "night"].flatMap((t) => ["setting", "dialog", "name", "pick"].map((n) => `Asset/mod/skin_${t}/skin_${n}.png`)),
  ["Asset/mod/skin_eyeease/skin_dot.jpg", "Asset/mod/skin_night/skin_dot.jpg"]);

function make(cfg, disk = DISK) {
  const masks = [];
  const opacity = [];
  const ctx = buildHarness(save(cfg), disk, INDEX, {
    before(c) {
      c.SAL_setMask = (el, img, mat) => { masks.push({ el, img, mat }); };
      const orig = c.SAL_setElementOpacity;
      c.SAL_setElementOpacity = (el, a) => { opacity.push({ el, a }); orig(el, a); };
      c.tv.canvas.flashSprite = { _kind: "flash" };
      c.tv.canvas.startFlash = function (t, e) {
        c.SAL_setElementOpacity(this.flashSprite, 1);
        c.lastFlash = [t, e];
      };
    },
  });
  const pic = (url) => {
    const p = new ctx.OBitmap(url);
    p.setMask = function (t, e) { this.maskImg = t; this.materialData = e; ctx.SAL_setMask(this.element, t, e); };
    ctx.tv.canvas.GamePictrue.push(p);
    return p;
  };
  const tick = () => ctx.oaudio.update();
  const veils = () => ctx.__logs.zIndexCalls.filter((c) => c.z === 6100 || c.z === 6101);
  return { ctx, masks, opacity, pic, tick, veils, set: (o) => { ctx.__TOUQI_MODS__.setCfg(o); ctx.__TOUQI_MODS__.refreshLiveScene(); tick(); } };
}
const noErrors = (ctx) => assert.strictEqual(ctx.__TOUQI_MODS__.getStatus().errors.length, 0, JSON.stringify(ctx.__TOUQI_MODS__.getStatus().errors));
const tests = {};

tests["떠 있는 눈알 그림도 스킨을 바꾸면 바로 새 그림으로 바뀌고, 상관없는 그림과 설정에는 손대지 않아요"] = () => {
  const EYE = "graphics/oafs/对话框眼睛/1.png";
  const plays = [];
  const ctx = buildHarness(save({ theme: "princess", replaceEyes: true }), FULL_DISK, null, {
    before(c) {
      c.SALAnimation = (json) => ({ _kind: "animation", info: JSON.parse(json) });
      c.SAL_setAnimationPlay = (el, on) => { plays.push([el, on]); };
      // 엔진의 CAnimation 가운데 여기서 쓰는 부분만 같은 순서로 옮겼어요
      c.CAnimation = function () {
        this.element = c.SALContainer(960, 540);
        this.actionList = []; this.typeList = []; this.animationList = []; this.followName = "";
        this.buildAnimation = function (data, list, name) {
          this.followName = name;
          list.forEach((row) => {
            const [n, a] = row.split(",").map(Number);
            this.actionList.push(n); this.typeList.push(a);
            const el = c.SALAnimation(JSON.stringify({ width: data.MaxWidth, height: data.MaxHeight, loop: a === 2 ? 1 : a, frames: data.getActionData(n) }));
            this.animationList.push({ animation: el, followName: a === 2 ? name : null });
            c.SAL_setElementIndex(this.element, el, n);
          });
        };
        this.pauseFollowNameAnimation = function (name) {
          this.animationList.forEach((it, i) => { if (this.typeList[i] === 2 && it.followName === name) c.SAL_setAnimationPlay(it.animation, false); });
        };
      };
    },
  });
  const data = (pic) => ({ MaxWidth: 960, MaxHeight: 540, picList: [pic], getActionData: () => [[{ picPath: ctx.fileListFato("Graphics/Oafs/" + pic) }]] });
  const eye = new ctx.CAnimation();
  eye.buildAnimation(data("对话框眼睛/1.png"), ["0,1", "3,2"], "말하는 이");
  // 이어하기로 불러온 한 번짜리는 멈춰 있어요. 다시 만들면 뜬금없이 재생돼요
  const once = new ctx.CAnimation();
  const pics = data("对话框眼睛/1.png");
  once.buildAnimation({ ...pics, getActionData: (n) => (n ? [...pics.getActionData(), ...pics.getActionData()] : pics.getActionData()) }, ["0,0", "1,0"], "");
  const [oneFrame, oneShot] = once.animationList.map((it) => it.animation);
  const other = new ctx.CAnimation();
  other.buildAnimation(data("비/1.png"), ["0,1"], "");
  ctx.tv.canvas.GamePictrue.push(eye, once, other);
  const shown = () => eye.animationList.map((it) => it.animation.info.frames[0][0].picPath);
  const first = eye.animationList.map((it) => it.animation);
  const still = other.animationList[0].animation;
  assert.deepStrictEqual(shown(), Array(2).fill("Asset/mod/eyes_princess/34b180a1337d_e451eb37.png"));

  const set = (o) => { ctx.__TOUQI_MODS__.setCfg(o); ctx.__TOUQI_MODS__.refreshLiveScene(); };
  set({ theme: "princess", replaceEyes: true, dim: 5 });
  assert.strictEqual(eye.animationList[0].animation, first[0]);
  set({ theme: "pastel", replaceEyes: true });
  assert.deepStrictEqual(shown(), Array(2).fill("Asset/mod/eyes_pastel/34b180a1337d_e451eb37.png"));
  assert.ok(first.every((el) => el.disposed));
  assert.ok(oneFrame.disposed && !oneShot.disposed);
  assert.strictEqual(once.animationList[1].animation, oneShot);
  assert.deepStrictEqual(eye.animationList.map((it) => [it.animation.zIndex, it.animation.info.loop]), [[0, 1], [3, 1]]);
  assert.deepStrictEqual(plays, [[eye.animationList[1].animation, false]]); // 말할 때만 움직이는 것은 멈춘 채예요
  set({ theme: "original", replaceEyes: false });
  assert.deepStrictEqual(shown(), Array(2).fill("https://cdn.orig/" + EYE));
  set({ theme: "princess", replaceEyes: true, reduceMotion: true });
  assert.deepStrictEqual(plays.at(-1), [eye.animationList[0].animation, false]);
  assert.strictEqual(other.animationList[0].animation, still);
  noErrors(ctx);
};

tests["눈알은 고른 스킨의 색을 쓰고, 대화 창 머리 그림의 눈은 테두리와 같은 판을 따라가요"] = () => {
  const FACE = "graphics/oafs/眼-90%/1.png", FRAME = "graphics/oafs/眼-90%/对话头像框.png", BIG = "graphics/oafs/番外眼/1.png";
  const index = { ...INDEX, eyes: { [FACE]: "face.png", [BIG]: "big.png" }, skin: { [FRAME]: "frame.png" } };
  const disk = ["princess", "eyeease", "night"].flatMap((t) => [`Asset/mod/eyes_${t}/face.png`, `Asset/mod/eyes_${t}/big.png`, `Asset/mod/skin_${t}/frame.png`]);
  const look = (cfg) => {
    const ctx = buildHarness(save(cfg), disk, index);
    noErrors(ctx);
    return [FACE, FRAME, BIG].map((p) => ctx.fileListFato(p));
  };
  const at = (t, f) => (f === "frame" ? `Asset/mod/skin_${t}/frame.png` : `Asset/mod/eyes_${t}/${f}.png`);
  const orig = [FACE, FRAME, BIG].map((p) => "https://cdn.orig/" + p);
  for (const t of ["princess", "eyeease", "night"]) {
    assert.deepStrictEqual(look({ theme: t, replaceEyes: true }), [at(t, "face"), at(t, "frame"), at(t, "big")]);
    assert.deepStrictEqual(look({ theme: t, replaceEyes: false }), [orig[0], at(t, "frame"), orig[2]]);
  }
  assert.deepStrictEqual(look({ theme: "original", replaceEyes: true }), orig);
  assert.deepStrictEqual(look({ theme: "princess", partDialog: "night", replaceEyes: true }), [at("night", "face"), at("night", "frame"), at("princess", "big")]);
  assert.deepStrictEqual(look({ theme: "princess", partDialog: "original", replaceEyes: true }), [orig[0], orig[1], at("princess", "big")]);
  assert.deepStrictEqual(look({ theme: "original", partDialog: "night", replaceEyes: true }), [at("night", "face"), at("night", "frame"), orig[2]]);
  // 그림이 아직 없는 스킨이면 원작 눈알이에요
  assert.strictEqual(look({ theme: "pastel", replaceEyes: true })[0], orig[0]);
};

tests["처음 값이면 아무것도 덮거나 걸지 않고 그림도 글자색도 원작이에요"] = () => {
  const h = make({});
  h.pic("Graphics/Background/1/길.jpg");
  h.ctx.tv.canvas.message.push(new h.ctx.CMessage());
  h.tick();
  const mark = h.opacity.length;
  h.ctx.tv.canvas.startFlash("색", 9);
  assert.strictEqual(h.opacity[mark].a, 1);
  assert.strictEqual(h.veils().length, 0);
  assert.strictEqual(h.masks.length, 0);
  assert.strictEqual(h.ctx.fileListFato(DOT), "https://cdn.orig/" + DOT);
  const el = {};
  const col = h.ctx.SALColor(192, 192, 192, 255);
  h.ctx.SAL_setTextColor(el, col);
  assert.strictEqual(el.color, col);
  noErrors(h.ctx);
};

tests["부분별 판: 고른 것만 따로 바뀌고, 스킨이 있어도 원작을 고를 수 있어요"] = () => {
  const { ctx, set } = make({ theme: "princess", partDialog: "original", partName: "night" });
  assert.strictEqual(ctx.fileListFato("Graphics/UI/对话框.png"), "https://cdn.orig/graphics/ui/对话框.png");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/姓名框.png"), "Asset/mod/skin_night/skin_name.png");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "Asset/mod/skin_princess/skin_setting.png");
  set({ theme: "original", partDialog: "auto", partName: "auto", partMenu: "eyeease", partChoice: "eyeease" });
  assert.strictEqual(ctx.fileListFato("Graphics/UI/设置.png"), "Asset/mod/skin_eyeease/skin_setting.png");
  assert.strictEqual(ctx.fileListFato("Graphics/Button/选项框1.png"), "Asset/mod/skin_eyeease/skin_pick.png");
  assert.strictEqual(ctx.fileListFato("Graphics/UI/对话框.png"), "https://cdn.orig/graphics/ui/对话框.png");
  noErrors(ctx);
};

tests["배경 잔무늬: 스킨 따라 · 원작 · 두 세기, 재료가 없으면 원작"] = () => {
  const { ctx, set } = make({ theme: "eyeease" });
  assert.strictEqual(ctx.fileListFato(DOT), "Asset/mod/skin_eyeease/skin_dot.jpg");
  set({ theme: "eyeease", softDots: "off" });
  assert.strictEqual(ctx.fileListFato(DOT), "https://cdn.orig/" + DOT);
  set({ theme: "original", softDots: "strong" });
  assert.strictEqual(ctx.fileListFato(DOT), "Asset/mod/skin_night/skin_dot.jpg");
  set({ theme: "original", softDots: "soft", paused: true });
  assert.strictEqual(ctx.fileListFato(DOT), "https://cdn.orig/" + DOT);
  const bare = make({ softDots: "soft" }, []);
  assert.strictEqual(bare.ctx.fileListFato(DOT), "https://cdn.orig/" + DOT);
};

tests["덮는 색: 설정 창보다 아래, 원작은 15%까지, 0 이면 사라지고, 잠깐 끄기도 먹어요"] = () => {
  const { ctx, set, veils, tick } = make({ dim: 30, warm: 8 });
  tick();
  tick();
  assert.deepStrictEqual(veils().map((c) => c.z), [6100, 6101]);
  const [warm, dim] = veils().map((c) => c.el);
  assert.deepStrictEqual([warm.alpha, dim.alpha, dim.blockTouch], [0.08, 0.15, false]);
  set({ dim: 30, warm: 0, theme: "night" });
  assert.deepStrictEqual([warm.visible, dim.alpha], [false, 0.3]);
  for (const part of ["partDialog", "partName", "partMenu", "partChoice"]) {
    set({ dim: 30, theme: "night", [part]: "original" }); // 한 부분만 원작이어도 그 글자가 묻혀요
    assert.strictEqual(dim.alpha, 0.15, part);
    set({ dim: 30, theme: "night", [part]: "eyeease" });
    assert.strictEqual(dim.alpha, 0.3, part);
    set({ dim: 30, theme: "original", [part]: "night" });
    assert.strictEqual(dim.alpha, 0.15, part);
  }
  set({ dim: 30, warm: 8, paused: true });
  assert.deepStrictEqual([warm.alpha, dim.alpha, dim.visible], [0, 0, false]);
  assert.strictEqual(veils().length, 2);
  dim.disposed = true;
  set({ dim: 10 });
  assert.strictEqual(veils().length, 3);
  noErrors(ctx);
};

tests["색조: 배경과 원작 창에만, 저장본에 안 새고, 이야기 효과가 먼저예요"] = () => {
  const { ctx, masks, pic, tick, set } = make({ desat: 30, redCalm: 40 });
  const bg = pic("Graphics/Background/3/방.jpg");
  const who = pic("Graphics/Half/사람.png");
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  tick();
  cm.Talk(["", ""]);
  tick();
  tick();
  const of = (n) => masks.filter((m) => m.el === n.element);
  assert.strictEqual(of(bg).length, 1);
  assert.deepStrictEqual([of(bg)[0].mat.type, of(bg)[0].mat.gray, of(bg)[0].mat.r], [19, 0.3, -0]);
  assert.deepStrictEqual([of(cm.bg).length, of(cm.bg)[0].mat.r, of(cm.bg)[0].mat.gray], [1, -0.4, 0]);
  assert.strictEqual(of(who).length, 0);
  assert.strictEqual(bg.materialData, undefined);
  bg.setMask("", null); // 엔진이 그림을 바꾸며 지워도 같은 프레임에 다시 걸려요
  assert.strictEqual(of(bg).pop().mat.gray, 0.3);
  const story = { type: 3 };
  bg.setMask("", story);
  tick();
  assert.strictEqual(of(bg).pop().mat, story);
  bg.setMask("가리개.png", null); // 장면 전환 가리개도 지우지 않아요
  tick();
  assert.strictEqual(of(bg).pop().img, "가리개.png");
  bg.setMask("", null);
  set({ desat: 0, redCalm: 0 });
  assert.strictEqual(of(bg).pop().mat, null);
  assert.strictEqual(of(cm.bg).pop().mat, null);
  const n = masks.length;
  tick();
  assert.strictEqual(masks.length, n);
  noErrors(ctx);
};

tests["색조: 다른 판의 창에는 안 걸어요"] = () => {
  const { ctx, masks, tick } = make({ theme: "eyeease", redCalm: 40 });
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  cm.Talk(["", ""]);
  tick();
  assert.strictEqual(masks.length, 0);
};

tests["대화 창 진하기: 창만 옅어지고, 저장되는 값 · 다른 그림은 그대로예요"] = () => {
  const { ctx, opacity, masks, pic, tick, set } = make({ dialogOpacity: 60 });
  const near = (node, want) => assert.ok(Math.abs(node.element.alpha - want) < 1e-9, `${node.url}: ${node.element.alpha} / ${want}`);
  const box = pic("Graphics/Half/对话框2.png");
  const live = pic("Graphics/Half/直播对话框1.png");
  const face = pic("Graphics/Half/对话头像框.png");
  const veil = pic("Graphics/Half/鬼王立绘/对话框.png"); // 원작이 이미 반투명이라 안 건드려요
  const cm = new ctx.CMessage();
  near(box, 0.6);
  near(live, 0.6);
  near(pic("Graphics/UI/姓名框.png"), 0.6);
  near(cm.bg, 0.6);
  for (const node of [face, veil]) near(node, 1);
  // 엔진이 그림을 놓을 때 부르는 순서 그대로: 한 번도 진한 값이 나가면 안 돼요
  const mark = opacity.length;
  box.setAlpha(1);
  assert.deepStrictEqual(opacity.slice(mark).map((o) => o.a), [0.6]);
  assert.strictEqual(box.alpha, 1);
  box.setAlpha(0.5);
  near(box, 0.3);
  assert.strictEqual(box.alpha, 0.5);
  box.setAlpha(1);
  // 같은 자리에 다른 그림이 오면 풀리고, 대화 창이 다시 오면 옅어져요
  box.setUrl("Graphics/Half/사람.png");
  near(box, 1);
  box.setUrl("Graphics/Half/对话框1.png");
  near(box, 0.6);
  // 붉은 창 낮추기와 같이 켜면 재질에도 같은 값이 가요
  set({ dialogOpacity: 80, redCalm: 40 });
  near(box, 0.8);
  assert.strictEqual(masks.filter((m) => m.el === box.element).pop().mat.alpha, 0.8);
  set({ dialogOpacity: 60, theme: "night", paused: true });
  near(box, 1);
  set({ dialogOpacity: 60, theme: "night" });
  near(box, 0.6);
  set({});
  near(box, 1);
  tick();
  noErrors(ctx);
};

tests["대화 창 진하기: 100% 면 엔진 값이 그대로 나가고, 서서히 나타날 때도 옅은 데까지만 가요"] = () => {
  const plainBox = make({});
  const p = plainBox.pic("Graphics/Half/对话框2.png");
  assert.strictEqual(plainBox.opacity.length, 0);
  p.setAlpha(0.7);
  assert.deepStrictEqual(plainBox.opacity.map((o) => o.a), [0.7]);
  const h = make({ dialogOpacity: 60 });
  const runs = [];
  const Orig = h.ctx.OBitmap;
  const node = new Orig("");
  node.fadeTo = function (a, ms, done) { this.alpha = a; runs.push([a, ms]); if (done) done(); };
  node.setUrl("Graphics/Half/对话框2.png");
  node.fadeTo(1, 200);
  assert.deepStrictEqual([runs, node.alpha], [[[0.6, 200]], 1]);
  let done = 0;
  node.fadeTo(0.5, 0, () => { done += node.alpha; });
  assert.deepStrictEqual([node.element.alpha, node.alpha, done], [0.3, 0.5, 0.5]);
  noErrors(h.ctx);
};

tests["번쩍임: 처음 진하기만 낮추고 다른 그림과 엔진 함수는 그대로 둬요"] = () => {
  const { ctx, opacity, tick, set } = make({ flashLimit: 60 });
  tick();
  tick();
  const fn = ctx.SAL_setElementOpacity;
  ctx.tv.canvas.startFlash("색", 9);
  assert.ok(Math.abs(opacity.pop().a - 0.4) < 1e-9);
  assert.deepStrictEqual(ctx.lastFlash, ["색", 9]);
  assert.strictEqual(ctx.SAL_setElementOpacity, fn);
  set({ flashLimit: 0 });
  ctx.tv.canvas.startFlash("색", 9);
  assert.strictEqual(opacity.pop().a, 1);
};

tests["눈 편한 판 글자색: 회색 본문과 붉은 글자만 바꾸고, 외곽선 신호 · 고른 색 · 다른 판은 그대로예요"] = () => {
  const { ctx, set } = make({ theme: "eyeease" });
  const paint = (r, g, b, a = 255) => {
    const el = {};
    ctx.SAL_setTextColor(el, ctx.SALColor(r, g, b, a));
    return [el.color.r, el.color.g, el.color.b, el.color.a];
  };
  assert.deepStrictEqual(paint(192, 192, 192, 250), [232, 221, 213, 250]);
  assert.deepStrictEqual(paint(160, 0, 0), [240, 138, 128, 255]);
  assert.deepStrictEqual(paint(255, 255, 255), [255, 255, 255, 255]);
  assert.deepStrictEqual(paint(200, 220, 255), [200, 220, 255, 255]);
  // 대화 창만 따로 고르면 대사만 그 판을 따라가고, 메뉴 글자는 스킨을 따라요
  const inDialog = (r, g, b) => {
    const cm = new ctx.CMessage();
    ctx.tv.canvas.message.push(cm);
    const glyph = ctx.BitmapFont.getInstance().findBitmapTxt("글", new ctx.OColorVal(r, g, b, 255));
    cm.bitMapFontArr.push(glyph);
    ctx.__TOUQI_MODS__.refreshLiveScene();
    return [glyph.color.r, glyph.color.g, glyph.color.b];
  };
  set({ theme: "original", partDialog: "night" });
  assert.deepStrictEqual(paint(192, 192, 192), [192, 192, 192, 255]);
  assert.deepStrictEqual(inDialog(192, 192, 192), [204, 188, 170]);
  set({ theme: "eyeease", partDialog: "original" });
  assert.deepStrictEqual(paint(160, 0, 0), [240, 138, 128, 255]);
  assert.deepStrictEqual(inDialog(192, 192, 192), [192, 192, 192]);
  assert.deepStrictEqual(inDialog(160, 0, 0), [160, 0, 0]);
  set({ theme: "princess" });
  assert.deepStrictEqual(paint(192, 192, 192), [192, 192, 192, 255]);
  set({ theme: "eyeease", paused: true });
  assert.deepStrictEqual(paint(160, 0, 0), [160, 0, 0, 255]);
  noErrors(ctx);
};

tests["떠 있는 이름표 · 본문 글자색도 스킨을 바꾸거나 끄면 바로 따라와요"] = () => {
  const { ctx, set } = make({ theme: "original" });
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  cm.Talk(["이름", ""]);
  cm.nameText.setColor(new ctx.OColorVal(160, 0, 0, 255));
  const glyph = ctx.BitmapFont.getInstance().findBitmapTxt("글", new ctx.OColorVal(192, 192, 192, 255));
  cm.bitMapFontArr.push(glyph);
  const now = (el) => [el.color.r, el.color.g, el.color.b];
  assert.deepStrictEqual([now(cm.nameText.element), now(glyph)], [[160, 0, 0], [192, 192, 192]]);
  set({ theme: "eyeease" });
  assert.deepStrictEqual([now(cm.nameText.element), now(glyph)], [[240, 138, 128], [232, 221, 213]]);
  set({ theme: "eyeease", paused: true });
  assert.deepStrictEqual([now(cm.nameText.element), now(glyph)], [[160, 0, 0], [192, 192, 192]]);
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try {
    fn();
  } catch (err) {
    failed += 1;
    console.log(`[FAIL] ${name}\n${(err && err.stack) || err}\n`);
  }
}
if (failed) process.exit(1);
console.log(JSON.stringify({ ok: true, tests: Object.keys(tests).length }));
