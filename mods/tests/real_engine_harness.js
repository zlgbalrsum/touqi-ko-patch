"use strict";
// 진짜 엔진 대본(원본 백업의 engine.cg 를 푼 것)을 노드 안에서 돌리는 무대. 게임은 켜지 않아요.
// 화면에 그리는 함수(SAL_*)만 흉내 내서, 엔진이 무엇을 어디에 놓는지 적어 둬요.
//   FACES = 글꼴 모음의 표와 글자마다의 폭을 적은 파일(faces: true 로 열 때만 읽어요)
//   REAL_ENGINE = 푼 엔진, ENGINE_HARNESS_RUNTIME = settings.load_runtime_js(), FONT_ROOT = mods/assets/fonts
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const engineSrc = fs.readFileSync(process.env.REAL_ENGINE, "utf8");
const runtimeSrc = fs.readFileSync(process.env.ENGINE_HARNESS_RUNTIME, "utf8");
const FONT_ROOT = process.env.FONT_ROOT;
const buffer = (fp) => { const b = fs.readFileSync(fp); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };

const SIZES = { // 원작 그림의 크기(이름과 크기만)
  "graphics/half/对话框0.png": [960, 180], "graphics/half/对话框1.png": [960, 180], "graphics/half/对话框2.png": [960, 180],
  "graphics/button/选项框a.png": [450, 60], "graphics/button/选项框b.png": [450, 60],
  "graphics/ui/对话框.png": [960, 145], "graphics/ui/姓名框.png": [157, 62],
  "graphics/other/限时条a.png": [284, 36], "graphics/other/限时条b.png": [284, 36], "graphics/ui/滚动条a.png": [284, 36], "graphics/ui/滚动条b.png": [284, 36],
  "graphics/other/菜单.png": [960, 540], "graphics/ui/档案.png": [960, 540], "graphics/ui/设置.png": [960, 540], "graphics/ui/回顾.png": [960, 540],
  "graphics/half/鬼王立绘/对话框.png": [960, 540], "graphics/half/直播对话框1.png": [960, 161], "graphics/half/直播对话框2.png": [960, 161],
  "graphics/button/菜单返回.png": [99, 32], "graphics/button/回顾返回.png": [63, 134], "graphics/button/设置返回.png": [75, 119], "graphics/button/返回标题.png": [88, 171],
  "graphics/button/档案按钮.png": [204, 165], "graphics/button/档案返回a.png": [216, 271], "graphics/button/档案返回b.png": [216, 271],
  "graphics/button/档案左翻页.png": [45, 48], "graphics/button/档案右翻页.png": [45, 48], "graphics/button/设置选中a.png": [55, 54], "graphics/button/设置选中b.png": [55, 54],
};
for (const n of ["菜单存档", "菜单读档", "菜单回顾", "菜单资料", "菜单设置", "菜单特典", "菜单商城", "操作说明"]) for (const s of ["a", "b"]) SIZES[`graphics/button/${n}${s}.png`] = [222, 76];
for (const s of ["1", "2"]) SIZES[`graphics/button/退出${s}.png`] = [222, 76];

// cfg: 저장된 설정, shapes: runtime 의 꼴 표(그림 크기를 알려고), have: 깔린 재료 폴더
function buildReal(cfg, { have, faceDelay = false, runtime = true, edit = (x) => x, faces = false } = {}) {
  const mix = faces ? JSON.parse(fs.readFileSync(process.env.FACES, "utf8")) : null;
  const calls = {};
  const late = [];
  const real = { calls, late, destroyed: 0, storage: { touqi_mod_cfg: JSON.stringify(cfg || {}) } };
  const naturalSize = (url) => {
    const u = String(url || "").toLowerCase();
    const m = /shape_([a-z]+)\/[a-z]+\/([^/]+)$/.exec(u);
    if (m) {
      const s = real.shapes[m[1]];
      const f = Object.values(s.files).find((x) => x.file === m[2]);
      return [f.w * s.density, f.h * s.density];
    }
    const key = Object.keys(SIZES).find((k) => u.endsWith(k));
    return key ? SIZES[key] : u ? [100, 50] : [0, 0];
  };
  const el = (kind, more) => Object.assign({ kind, x: 0, y: 0, sx: 1, sy: 1, alpha: 1, visible: true, kids: [], z: 0 }, more);
  const sb = { console, Math, JSON, isFinite, parseInt, parseFloat, unescape, encodeURIComponent, decodeURIComponent, encodeURI };
  sb.globalThis = sb;
  sb.window = sb;
  for (const n of new Set(engineSrc.match(/\b_?SAL[A-Za-z_]\w*/g))) sb[n] = function () { calls[n] = (calls[n] || 0) + 1; return {}; };
  const pic = (e, url) => { e.url = url; [e.w, e.h] = naturalSize(Array.isArray(url) ? url[0] : url); };
  Object.assign(sb, {
    SALContainer: (w, h) => el("container", { w, h }),
    SALShowContainer: (w, h) => el("show", { w, h }),
    SALGraphic: (shape, rect, color) => el("graphic", { shape, rect, color, w: rect[2], h: rect[3] }),
    SALSprite(url, ok) { const e = el("sprite", { ok }); pic(e, url); return e; },
    SALButton(u, d, text, ok) { const e = el("button", { ok, text: String(text || ""), bitmap: false, size: 26 }); pic(e, [u, d, text]); return e; },
    SALText: (text, font, bitmap) => el("text", { text: String(text), bitmap: Boolean(bitmap), size: 20 }),
    SALColor: (r, g, b, a) => ({ r, g, b, a: a === undefined ? 255 : a }),
    SALAction: (spec) => ({ spec }),
    SAL_runAction(e, act, done) { (e.actions = e.actions || []).push(act.spec); if (done) done(); if (act.spec.callback) act.spec.callback(); },
    SAL_resetElement(e, v) { if (e.kind === "text") e.text = String(v); else { if (e.kind === "button") e.text = String(v[2] || ""); pic(e, v); if (v && e.ok) e.ok(); } },
    SAL_addElement(p, e) { p.kids.push(e); e.parent = p; },
    SAL_setElementIndex(p, e, z) { if (!e) return; e.z = z; if (p && p.kids && !p.kids.includes(e)) p.kids.push(e); e.parent = p; },
    SAL_removeElement(p, e) { if (p && p.kids) p.kids = p.kids.filter((k) => k !== e); },
    SAL_destroyElement(e) { if (!e) return; e.dead = true; real.destroyed++; if (e.parent && e.parent.kids) e.parent.kids = e.parent.kids.filter((k) => k !== e); },
    SAL_setPosition(e, x, y) { e.x = x; e.y = y; },
    SAL_setElementScale(e, x, y) { e.sx = x; e.sy = y; },
    SAL_setElementSize(e, w, h) { e.w = w; e.h = h; },
    SAL_setElementOpacity(e, a) { e.alpha = a; },
    SAL_setElementVisible(e, v) { e.visible = v; },
    SAL_setElementClip(e, w, h, x, y) { e.clip = [w, h, x, y]; },
    SAL_ninePartDivide(e, grid, w, h) { e.nine = [Array.from(grid), w, h]; },
    SAL_setMask(e, img, mat) { e.mask = mat; },
    SAL_setTextFont(e, f) { e.font = f; },
    SAL_setTextFontSize(e, s) { e.size = s; },
    SAL_setTextColor(e, c) { e.color = c; },
    SAL_getElementWidth: (e) => (e.kind === "text" ? sb.SAL_getTextSize(e)[0] : e.w || 0),
    SAL_getElementHeight: (e) => e.h || 0,
    SAL_getTextSize(e) {
      if (!e.bitmap && mix) return [[...e.text].reduce((n, c) => n + (mix.wide[c] || 0.5), 0) * e.size, e.size];
      if (!e.bitmap) return [e.text.length * e.size, e.size];
      const table = e.font && e.font.glyphs ? e.font.glyphs : real.game;
      return [[...e.text].reduce((n, c) => n + (table[c] || 0), 0), e.font && e.font.glyphs ? 52 : 26];
    },
    SAL_setBitmapFont(_g, glyphs, pages, _cb, isGlobal) {
      const table = Object.fromEntries(glyphs.map((x) => [x.key, x.width]));
      if (isGlobal) { real.game = table; return undefined; }
      return { glyphs: table, pages };
    },
    SAL_request(url, _m, _t, cb) {
      const go = () => url.includes("fonts/") ? cb(200, buffer(path.join(FONT_ROOT, url.split("fonts/")[1]))) : cb(404, null);
      if (faceDelay) late.push(go); else go();
    },
    SAL_getStorage(k, cb) { if (cb) cb(real.storage[k] || ""); return real.storage[k] || ""; },
    SAL_setStorage(k, v) { real.storage[k] = v; },
    isLocalFileExist: (p) => p.startsWith("Asset/mod/fonts/") ? fs.existsSync(path.join(FONT_ROOT, p.slice(16))) : /^Asset\/mod\/shape_/.test(p),
    __TOUQI_MOD_INDEX__: { v: 2, eyes: {}, skin: {}, audio: null, have: mix ? [...have, "fonts/faces"] : have, ...(mix ? { faces: mix.info } : {}) },
  });
  const ctx = vm.createContext(sb);
  vm.runInContext(engineSrc, ctx);
  // 게임 자료 가운데 여기서 쓰는 것만
  ctx.__xfi = buffer(path.join(FONT_ROOT, "notosans", "26.xfi"));
  vm.runInContext(`
    gGameWidth = 960; gGameHeight = 540; gGameX = 0; systemFont = false; quality = 0;
    g = { stage: true, kids: [], canvas: { addEventListener: function () {} } };
    fileListFato = function (t) { return "https://cdn.orig/" + String(t || "").toLowerCase(); };
    fileListFatoObj = function (t) { var u = fileListFato(t); return { obj: { w: -1, h: -1 }, url: function () { return u; } }; };
    stopSpeedRead = function () {}; skipText = function () { return false; };
    var __name = function (n) { return { name: n, IsNil: function () { return !n; }, toString: function () { return n; } }; };
    var __btn = function (n) { return { image1: __name(n + "A.png"), image2: __name(n + "B.png") }; };
    tv = {
      data: { System: {
        FontSize: 26, realFontSize: 26, effectStyle: 0, effectColor: null, FontTalkColor: new OColorVal(212, 174, 168), FontUiColor: new OColorVal(255, 255, 255),
        SEClick: { FileName: { name: "" }, Volume: 0 }, SECancel: { FileName: { name: "" }, Volume: 0 },
        Buttons: [__btn("选项框"), __btn("回顾返回")],
        MessageBox: { FaceStyle: 0, ChoiceButtonIndex: 0, faceInMessageBox: function () { return false; },
          Talk: { backX: 0, backY: 395, textX: 260, textY: 55, talkWidth: 600, backimage: __name("对话框.png"), FaceBorderImage: __name("") },
          Name: { backX: 0, backY: 0, textX: 0, textY: 15, isCenter: false, backimage: __name("姓名框.png") } },
        Replay: { backimage: __name("回顾.png"), closeButton: { index: 1, x: 10, y: 10 }, viewport: { x: 170, y: 100, width: 640, height: 360 } }
      } },
      system: { vars: { getVar: function () { return 7; } }, varsEx: { getVar: function () { return 8; } }, string: { getVar: function () { return "손님"; } },
        replay: { replay: [], Add: function (t) { this.replay.push(t); } }, autoRun: false, quickRun: false },
      imageFontMap: { data: { get: function () { return ""; } } },
      canvas: { GamePictrue: [], message: [], msgIndex: 0, menuIsShow: function () {} }, scene: null, CUIFromIndex: -1
    };
    BitmapFont.getInstance().readFontInfo(new OByteReader(__xfi));
  `, ctx);
  if (runtime) vm.runInContext(edit(runtimeSrc), ctx);
  if (ctx.__TOUQI_MODS_ERROR__) throw new Error("런타임이 멈췄어요: " + ctx.__TOUQI_MODS_ERROR__);
  real.ctx = ctx;
  real.run = (code) => vm.runInContext(code, ctx);
  real.shapes = {};
  if (runtime) real.shapes = JSON.parse(process.env.SHAPES).shapes;
  real.run(`
    var __pic = function (slot, url, x, y) { var b = new OBitmap(""); tv.canvas.GamePictrue[slot] = b; b.setPosition(x, y); b.setUrl("Graphics/" + url); b.setAlpha(1); b.setScale(1, 1); return b; };
    oaudio = oaudio || new OAudio();
    GloableData.getInstance().isMobile = function () { return false; };
    gLoadAssets = { isNeedLoad: function () { return false; } };
  `);
  real.tick = () => real.run("oaudio.update()");
  real.start = () => real.run("for (var e = 0; e < 3; e++) { tv.canvas.message[e] = new CMessage; tv.canvas.message[e].setLevel(3200 + e); tv.canvas.message[e].msgBoxFadeOut(); } tv.canvas.TextChoice = new CTextChoice;");
  real.msg = () => ctx.tv.canvas.message[0];
  // 이야기의 대사 한 줄(op100)과 같은 꼴로 불러요
  real.say = (name, text, a16 = "", color = "") => {
    ctx.__args = [name, color, text, "", "0", "0", "0", "0", "", "", "", "", "", "", "", "", a16, ""];
    real.run("tv.canvas.message[0].Talk(__args, false); for (var i = 0; i < 3 && (i === 0 || tv.canvas.message[0].isTalking()); i++) { tv.canvas.message[0].drawSpeed = 0; onTouchLong = true; tv.canvas.message[0].updateMessage(true); } onTouchLong = false;");
    return Array.from(ctx.tv.canvas.message[0].bitMapFontArr);
  };
  return real;
}

module.exports = { buildReal };
