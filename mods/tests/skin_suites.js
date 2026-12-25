"use strict";
// 부분별 판 · 배경 잔무늬 · 덮는 색 · 색조 · 번쩍임 · 눈 편한 판 글자색. 부르는 쪽은 test_skin_look.py 예요
const assert = require("assert");
const vm = require("vm");
const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");
const NIGHT = require("../ingame/palettes.json").palettes.find((p) => p.id === "night");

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

// 엔진의 막대 그림 · 여러 줄 글 · 떠 있는 항목 가운데 여기서 쓰는 부분만 같은 순서로 옮겼어요
function addControls(c) {
  vm.runInContext(`
    function OScrollBar(o) {
      this.value = o.value; this.max = o.max; this.element = SALContainer();
      var shown = -1, self = this;
      this.clips = [];
      this.moveBar = function () { if (shown === this.value) return; shown = this.value; this.clips.push(shown / this.max); };
      [o.bg, o.cover].forEach(function (u) {
        var el = SALSprite("");
        SAL_addElement(self.element, el);
        SAL_resetElement(el, fileListFato(u));
      });
      this.moveBar();
    }
    function OFlowText(t) {
      OContainer.call(this);
      this.text = t;
      this.setText = function (s) {
        this.text = s; this.childList = [];
        for (const ch of s) { const a = new OText(ch, true); a.setColor(this.ink); this.addChild(a); }
      };
      this.setColor = function (col) { this.ink = col.getColor(); this.setText(this.text); };
    }
    function SFloatButton() {
      OContainer.call(this);
      this.setChildIndex = function (t, z) { SAL_setElementIndex(this.element, t.element, z); };
      var self = this, list = [];
      this.updateControl = function () {
        list.forEach(function (n) { if (n.tag.text !== undefined && n.tag.text !== n.text) { n.setColor(n.tag.color); n.setText(n.tag.text); } });
      };
      this.items = list;
      [{ text: "", color: new OColorVal(0, 0, 0) }, { text: "", color: new OColorVal(158, 34, 20) }, { url: "Graphics/UI/设置.png" }].forEach(function (d) {
        var n = d.url ? new OBitmap(d.url) : new OFlowText("");
        if (d.color) n.setColor(d.color);
        n.tag = d;
        list.push(n);
        self.setChildIndex(n, list.length);
      });
    }`, c);
}
const rgbOf = (n) => { const c = n.element.color; return [c.r, c.g, c.b]; };

tests["켠 채 스킨을 바꾸면 음량 점도 새 그림으로 바뀌고, 채워진 만큼은 그대로예요"] = () => {
  const ctx = buildHarness(save({ theme: "princess" }), DISK, INDEX, { before: addControls });
  const sys = new ctx.SSystem(false);
  ctx.tv.scene = sys;
  const bar = new ctx.OScrollBar({ type: 1, bg: "Graphics/UI/设置.png", cover: "Graphics/UI/对话框.png", value: 48, max: 100 });
  sys.container.addChild(bar);
  const urls = () => plain(bar.element.children.map((e) => e.url));
  assert.deepStrictEqual(urls(), ["Asset/mod/skin_princess/skin_setting.png", "Asset/mod/skin_princess/skin_dialog.png"]);
  ctx.__TOUQI_MODS__.setCfg({ theme: "night" });
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepStrictEqual(urls(), ["Asset/mod/skin_night/skin_setting.png", "Asset/mod/skin_night/skin_dialog.png"]);
  assert.strictEqual(bar.value, 48);
  assert.strictEqual(bar.clips.at(-1), 0.48);
  noErrors(ctx);
};

tests["밤 판에서 쪽지의 검은 쪽 번호가 보이고, 켠 채 스킨을 바꿔도 떠 있는 글과 그림이 따라 바뀌어요"] = () => {
  for (const live of [false, true]) {
    const ctx = buildHarness(save({ theme: live ? "princess" : "night" }), DISK, INDEX, { before: addControls });
    const hex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
    const box = ctx.tv.canvas.sFloatButton = new ctx.SFloatButton();
    const [page, name, pic] = box.items;
    page.tag.text = "1 / 1"; name.tag.text = "이름";
    box.updateControl();
    const set = (theme) => { ctx.__TOUQI_MODS__.setCfg({ theme }); ctx.__TOUQI_MODS__.refreshLiveScene(); };
    if (live) {
      assert.deepStrictEqual([rgbOf(page.childList[0]), rgbOf(name.childList[0])], [[0, 0, 0], [158, 34, 20]]);
      set("night");
    }
    assert.deepStrictEqual(rgbOf(page.childList[0]), hex(NIGHT.colors.dialogText));
    assert.deepStrictEqual(rgbOf(name.childList[0]), hex(NIGHT.colors.accentText));
    assert.strictEqual(pic.imageUrl, "Asset/mod/skin_night/skin_setting.png");
    const other = new ctx.OFlowText("가"); // 밝은 종이에 적힌 검은 글(기록 화면)은 그대로여야 읽혀요
    other.setColor(new ctx.OColorVal(0, 0, 0));
    assert.deepStrictEqual(rgbOf(other.childList[0]), [0, 0, 0]);
    set("princess");
    assert.deepStrictEqual([rgbOf(page.childList[0]), rgbOf(name.childList[0])], [[0, 0, 0], [158, 34, 20]]);
    noErrors(ctx);
  }
};

tests["켠 채 스킨을 바꾸면 쪽지 말풍선도 새 그림으로 다시 늘려요"] = () => {
  const ctx = buildHarness(save({ theme: "princess" }), DISK, INDEX, { before(c) {
    vm.runInContext(`function CChatItem(){
      this.bubbleViewport = {}; this.info = {content: {W: 90, H: 40}}; this.image = new OBitmap("");
      var set = this.image.setUrl, last = ""; this.image.setUrl = function(u){ if (u !== last) set.call(this, last = u); }; // 진짜 엔진처럼 같은 주소면 안 올려요
      this.getContentColor = function(){ return new OColorVal(0,0,0); };
      this.image.setSizeGrid = function(g, w, h){ this.grid = [this.element.url, w, h]; };
      this.setContentBg = function(){ this.image.setUrl("Graphics/UI/设置.png"); this.image.setSizeGrid([1,1,1,1], this.info.content.W, this.info.content.H); };
      this.dispose = function(){ this.bubbleViewport = this.image = this.info = null; };
    }`, c);
  } });
  const gone = new ctx.CChatItem(), item = new ctx.CChatItem();
  gone.setContentBg(); item.setContentBg();
  gone.dispose();
  ctx.__TOUQI_MODS__.setCfg({ theme: "night" });
  ctx.__TOUQI_MODS__.refreshLiveScene();
  assert.deepStrictEqual(plain(item.image.grid), ["Asset/mod/skin_night/skin_setting.png", 90, 40]);
  noErrors(ctx);
};

tests["글꼴 견본 그림은 밝은 글자라, 어느 스킨에서든 어두운 바탕 위에 놓여요"] = () => {
  const disk = DISK.concat("Asset/mod/preview/font-pixel.png");
  for (const theme of ["original", "jusa", "jijeon", "ikki", "princess", "daylight", "pastel", "eyeease", "night"]) {
    const ctx = buildHarness(save({ theme }), disk, { ...INDEX, have: ["preview"] });
    const { sys } = openTab(ctx, "글자");
    const flat = (list) => list.flatMap((n) => [n, ...(n.childList ? flat(n.childList) : [])]);
    const all = flat(sys._touqiModal.childList);
    const at = all.findIndex((n) => String(n.imageUrl || "").includes("font-pixel"));
    assert.ok(at > 0, theme);
    const pic = all[at];
    const under = all.slice(0, at).filter((n) => n._kind === "graphic" && n.rect[0] <= pic.x && n.rect[1] <= pic.y && n.rect[0] + n.rect[2] > pic.x + 20 && n.rect[1] + n.rect[3] >= pic.y + 26).at(-1);
    const luma = (0.299 * under.color.r + 0.587 * under.color.g + 0.114 * under.color.b) / 255;
    assert.ok(luma < 0.4, `${theme}: 바탕 밝기 ${luma}`);
  }
};

tests["저장된 밤 판 · 눈 편한 판 색이 설정 창 견본의 고른 글자 색을 덮지 않아요"] = () => {
  const hex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
  const nightDialog = hex(NIGHT.colors.dialogText);
  const nightAccent = hex(NIGHT.colors.accentText);
  const nightMuted = hex(NIGHT.modal.muted);
  for (const savedTheme of ["night", "eyeease"]) {
    const ctx = buildHarness(save({ theme: savedTheme }), DISK, { ...INDEX, have: ["preview"] });
    const ui = openTab(ctx, "스킨");
    // 저장본은 어두운 스킨인데, 설정 창에서 원작 · 공주풍으로 견본을 바꿀 때 저장본 색으로 덮이면 안 돼요
    ui.press("원작");
    const sampleNodes = () => ui.sys._touqiModal.childList.filter((n) => n && n.useBitmapFont);
    const origRgb = [212, 174, 168]; // palettes.json original.colors.dialogText (#d4aea8)
    assert.ok(sampleNodes().length > 0);
    assert.ok(sampleNodes().every((n) => {
      const c = n.element.color;
      return c.r === origRgb[0] && c.g === origRgb[1] && c.b === origRgb[2];
    }), JSON.stringify(sampleNodes().map((n) => n.element.color)));

    // 본문 회색(192) · 어두운 붉은색(160,0,0) · 흐린 회색(100)을 견본 · 창 글자에 써도 저장본 스킨 색으로 덮이지 않아요
    const ctx2 = buildHarness(save({ theme: savedTheme }), DISK, { ...INDEX, have: ["preview"] });
    ctx2.tv.data.System.FontUiColor = new ctx2.OColorVal(192, 192, 192, 255);
    const cm = new ctx2.CMessage();
    ctx2.tv.canvas.message.push(cm);
    const glyph = ctx2.BitmapFont.getInstance().findBitmapTxt("글", new ctx2.OColorVal(192, 192, 192, 255));
    cm.bitMapFontArr.push(glyph);
    const ui2 = openTab(ctx2, "글자");
    // 설정 창이 열린 상태에서 창 글자 · 견본 글자의 회색(192) · 붉은색(160,0,0) · 흐린회색(100)은 원색 유지,
    // 반면 창 안 [적용] 시 게임 대사 글자는 여전히 저장된 스킨 색으로 바뀌어야 해요
    const uiGray = ui2.sys._touqiModal.childList.find((n) => n && !n.useBitmapFont && n.text);
    assert.ok(uiGray);
    ctx2.SAL_setTextColor(uiGray.element, ctx2.SALColor(192, 192, 192, 255));
    assert.deepStrictEqual([uiGray.element.color.r, uiGray.element.color.g, uiGray.element.color.b], [192, 192, 192]);
    ctx2.SAL_setTextColor(uiGray.element, ctx2.SALColor(160, 0, 0, 255));
    assert.deepStrictEqual([uiGray.element.color.r, uiGray.element.color.g, uiGray.element.color.b], [160, 0, 0]);
    ctx2.SAL_setTextColor(uiGray.element, ctx2.SALColor(100, 100, 100, 255));
    assert.deepStrictEqual([uiGray.element.color.r, uiGray.element.color.g, uiGray.element.color.b], [100, 100, 100]);
    // 견본 텍스트(useBitmapFont)도 저장본 밤 판 색으로 덮이지 않아요
    const uiPreview = ui2.sys._touqiModal.childList.filter((n) => n && n.useBitmapFont)[0];
    assert.ok(uiPreview);
    ctx2.SAL_setTextColor(uiPreview.element, ctx2.SALColor(192, 192, 192, 255));
    assert.deepStrictEqual([uiPreview.element.color.r, uiPreview.element.color.g, uiPreview.element.color.b], [192, 192, 192]);
    assert.notDeepStrictEqual([uiPreview.element.color.r, uiPreview.element.color.g, uiPreview.element.color.b], nightDialog);
    assert.notDeepStrictEqual([uiPreview.element.color.r, uiPreview.element.color.g, uiPreview.element.color.b], nightAccent);
    assert.notDeepStrictEqual([uiPreview.element.color.r, uiPreview.element.color.g, uiPreview.element.color.b], nightMuted);
    // 창이 열린 채 [적용]을 눌러도 실제 게임 대사 글자는 정상적으로 밤/눈편한 판 색으로 칠해져요
    ui2.press("적용");
    const want = savedTheme === "night" ? nightDialog : [232, 221, 213];
    assert.deepStrictEqual([glyph.color.r, glyph.color.g, glyph.color.b], want, savedTheme);
    noErrors(ctx);
    noErrors(ctx2);
  }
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
