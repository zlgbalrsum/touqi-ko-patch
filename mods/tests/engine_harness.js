"use strict";
// 게임 엔진을 흉내 낸 작은 무대. 런타임을 올려 설정 창 · 경로 · 효과를 시험해요.
//   const { buildHarness, FULL_DISK, openTab, plain } = require("./engine_harness.js");
const fs = require("fs");
const vm = require("vm");

// 부르는 쪽(파이썬)이 환경 변수로 자리를 알려 줘요. ENGINE_HARNESS_RUNTIME 은 settings.load_runtime_js() 를 적은 파일이에요
const readJson = (p) => (p ? JSON.parse(fs.readFileSync(p, "utf8")) : {});
const runtimeSrc = fs.readFileSync(process.env.ENGINE_HARNESS_RUNTIME, "utf8");
const rawSymMap = readJson(process.env.ENGINE_HARNESS_SYMBOLS);
const rawAudioMap = readJson(process.env.ENGINE_HARNESS_AUDIO);

const realCompactSymbols = {
  d: rawSymMap.default_symbol || "default",
  e: rawSymMap.exact || {},
  c: rawSymMap.contains || [],
};
const realCompactAudio = {
  ui: Object.fromEntries(Object.entries(rawAudioMap.ui_se_map || {}).map(([k, v]) => [k.toLowerCase(), v])),
  hs: (rawAudioMap.horror_se || []).map((x) => x.toLowerCase()),
  hb: (rawAudioMap.horror_bgs || []).map((x) => x.toLowerCase()),
  im: (rawAudioMap.impact_se || []).map((x) => x.toLowerCase()),
};

// options: { asyncStorage: 저장소가 나중에 답함, brokenSave: 저장 실패, before(ctx): 런타임을 올리기 전 }
function buildHarness(initialStorage, diskFiles, modIndex, options = {}) {
  const storage = Object.assign({}, initialStorage || {});
  const disk = new Set(diskFiles || []);
  const logs = {
    resetCalls: [],
    textColorCalls: [],
    shakeCalls: [],
    flashCalls: [],
    simpleEffectCalls: [],
    choiceCalls: [],
    timeBarCalls: [],
    zIndexCalls: [],
    sePlays: [],
    bgsPlays: [],
    vars: {},
    iifResults: [],
  };

  const sandbox = {
    console,
    Math,
    JSON,
    Object,
    Array,
    Number,
    String,
    Boolean,
    Date,
    RegExp,
    Error,
    Map,
    WeakMap,
    Set,
    isFinite,
    parseInt,
    parseFloat,
    FPS: 60,
    gameState: 1,
    g: { _stage: true },
    gGameWidth: 960,
    gGameHeight: 540,
    gGameX: 0,
    localProjectPath: "",
    systemFont: false,
    onTouchDown: false,
    onTouchUp: false,
    onTouchClick: false,
    onTouchImageClick: false,
    onTouchX: 0,
    onTouchY: 0,
    __TOUQI_MOD_INDEX__: modIndex || {
      v: 2,
      standing: {
        "graphics/half/q版/测试哭.png": "0000.png",
        "graphics/other/立绘/女主笑.png": "0001.png",
      },
      eyes: {
        "graphics/oafs/对话框眼睛/1.png": "34b180a1337d_e451eb37.png",
      },
      skin: {
        "graphics/ui/设置.png": "skin_setting.png",
        "graphics/ui/对话框.png": "skin_dialog.png",
        "graphics/half/q版/测试哭.png": "skin_overlap_test.png",
        "graphics/oafs/对话框眼睛/1.png": "skin_eye_overlap.png",
      },
      symbols: realCompactSymbols,
      audio: realCompactAudio,
    },
    __logs: logs,
    __storage: storage,
    __disk: disk,

    __late: [],
    SAL_setStorage(k, v) {
      if (options.brokenSave) throw new Error("저장 실패");
      storage[k] = String(v);
    },
    SAL_getStorage(k, cb) {
      const val = Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : "";
      if (options.asyncStorage) {
        sandbox.__late.push(() => cb(val));
        return undefined;
      }
      if (typeof cb === "function") cb(val);
      return val;
    },
    isLocalFileExist(p) {
      return disk.has(p);
    },
    SALColor(r, g, b, a) {
      return { r: r | 0, g: g | 0, b: b | 0, a: a == null ? 255 : (a | 0) };
    },
    SALGraphic(shape, rect, color) {
      return { _kind: "graphic", shape, rect: rect.slice(), color };
    },
    SALContainer(w, h) {
      return { _kind: "container", w, h, children: [], clicks: [], touchDowns: [], blockTouch: false, mouseEnable: true, visible: true, x: 0, y: 0, disposed: false };
    },
    SALSprite(url) {
      return { _kind: "sprite", url, visible: true, x: 0, y: 0, alpha: 1 };
    },
    SALText(text, _font, useBmp) {
      return { _kind: "text", text, useBmp: Boolean(useBmp), color: null, size: 20 };
    },
    SAL_addElement(parent, child) {
      if (parent && Array.isArray(parent.children)) parent.children.push(child);
    },
    SAL_removeElement(parent, child) {
      if (parent && Array.isArray(parent.children)) {
        const idx = parent.children.indexOf(child);
        if (idx >= 0) parent.children.splice(idx, 1);
      }
    },
    SAL_destroyElement(el) {
      if (el) el.disposed = true;
    },
    SAL_setElementIndex(stage, el, z) {
      if (el) el.zIndex = z;
      logs.zIndexCalls.push({ el, z });
    },
    SAL_setPosition(el, x, y) {
      if (el) { el.x = x; el.y = y; }
    },
    SAL_setElementVisible(el, flag) {
      if (el) el.visible = Boolean(flag);
    },
    SAL_setElementOpacity(el, a) {
      if (el) el.alpha = a;
    },
    SAL_setElementBlockTouch(el, flag) {
      if (el) el.blockTouch = Boolean(flag);
    },
    SAL_setElementMouseEnable(el, flag) {
      if (el) el.mouseEnable = Boolean(flag);
    },
    SAL_addClick(el, fn) {
      if (el) {
        el.clicks = el.clicks || [];
        el.clicks.push(fn);
      }
    },
    SAL_addTouchDown(el, fn) {
      if (el) {
        el.touchDowns = el.touchDowns || [];
        el.touchDowns.push(fn);
      }
    },
    SAL_addTouchUp(el, fn) {
      if (el) {
        el.touchUps = el.touchUps || [];
        el.touchUps.push(fn);
      }
    },
    SAL_resetElement(el, val) {
      if (el) el.url = val;
      logs.resetCalls.push({ el, val });
    },
    SAL_setTextColor(el, col) {
      if (el) el.color = col;
      logs.textColorCalls.push({ el, col });
    },
    SAL_setTextFontSize(el, sz) {
      if (el) el.size = sz;
    },
    SAL_getTextSize(el) {
      const size = (el && el.size) || 20;
      const units = [...String((el && el.text) || "")].reduce((n, ch) => n + (ch.charCodeAt(0) > 0x2000 ? 0.92 : 0.5), 0);
      return [Math.round(units * size), Math.round(size * 1.3)];
    },
    fileListFato(t) {
      return "https://cdn.orig/" + String(t || "").toLowerCase();
    },
    fileListFatoObj(t) {
      const u = "https://cdn.orig/" + String(t || "").toLowerCase();
      return { fileName: String(t || "").toLowerCase(), fileSize: 123, md5: "abc", obj: { w: 100, h: 50 }, url: () => u };
    },
  };

  sandbox.globalThis = sandbox;
  sandbox.window = sandbox;

  const mockEngineDefs = `
    function OColorVal(r, g, b, a) {
      this.R = r; this.G = g; this.B = b; this.A = a == null ? 255 : a;
      this.getColor = function() { return SALColor(this.R, this.G, this.B, this.A); };
    }
    function OContainer(w, h) {
      this.width = w; this.height = h; this.x = 0; this.y = 0;
      this.visible = true; this.mouseEnable = true; this.block = false;
      this.element = SALContainer(w, h);
      this.childList = [];
      this.setPosition = function(x, y) { this.x = x; this.y = y; SAL_setPosition(this.element, x, y); };
      this.setVisible = function(flag) { this.visible = Boolean(flag); SAL_setElementVisible(this.element, this.visible); };
      this.setAlpha = function(a) { this.alpha = a; SAL_setElementOpacity(this.element, a); };
      this.setBlockTouch = function(flag) { this.block = Boolean(flag); SAL_setElementBlockTouch(this.element, this.block); };
      this.setMouseEnable = function(flag) { this.mouseEnable = Boolean(flag); SAL_setElementMouseEnable(this.element, this.mouseEnable); };
      this.addChild = function(ch) {
        if (ch && ch.element) { ch.parent = this; SAL_addElement(this.element, ch.element); }
        else { SAL_addElement(this.element, ch); }
        this.childList.push(ch);
      };
      this.removeChild = function(ch) {
        const idx = this.childList.indexOf(ch);
        if (idx >= 0) this.childList.splice(idx, 1);
        SAL_removeElement(this.element, ch && ch.element ? ch.element : ch);
        SAL_destroyElement(ch && ch.element ? ch.element : ch);
      };
      this.clearChildren = function() {
        for (const ch of this.childList) {
          SAL_removeElement(this.element, ch && ch.element ? ch.element : ch);
          SAL_destroyElement(ch && ch.element ? ch.element : ch);
        }
        this.childList.length = 0;
      };
      this.dispose = function() {
        this.clearChildren();
        SAL_destroyElement(this.element);
      };
    }
    function OBitmap(t) {
      this.url = "";
      this.imageUrl = "";
      this.pathObj = null;
      this.x = 0; this.y = 0; this.visible = true; this.alpha = 1; this.scale_x = 1; this.scale_y = 1; this.rotation = 0;
      this.element = SALSprite("");
      this.setPosition = function(x, y) { this.x = x; this.y = y; SAL_setPosition(this.element, x, y); };
      this.setVisible = function(flag) { this.visible = Boolean(flag); SAL_setElementVisible(this.element, this.visible); };
      this.setAlpha = function(a) { this.alpha = a; SAL_setElementOpacity(this.element, a); };
      this.setScale = function(sx, sy) { this.scale_x = sx; this.scale_y = sy; };
      this.setRotation = function(deg) { this.rotation = deg; };
      this.setUrl = function(u) {
        this.imageUrl = u;
        if (u && u.toLowerCase().indexOf("graphics/") !== -1) {
          this.pathObj = fileListFatoObj(u);
          this.imageUrl = this.pathObj ? this.pathObj.url() : "";
        }
        if (this.url !== u) {
          this.url = u;
          SAL_resetElement(this.element, this.imageUrl);
        }
      };
      this.setUrl(t);
    }
    function ONButton(u, d, txt) {
      this.element = { _kind: "button" };
      this.upBtn = ""; this.downBtn = ""; this.text = txt || "";
      this.setInfo = function(a, b, c) {
        this.upBtn = a && a.toLowerCase().indexOf("graphics/") !== -1 ? fileListFatoObj(a).url() : a;
        this.downBtn = b && b.toLowerCase().indexOf("graphics/") !== -1 ? fileListFato(b) : b;
        this.text = c;
        SAL_resetElement(this.element, [this.upBtn, this.downBtn, this.text]);
      };
      if (u) this.setInfo(u, d || "", txt || "");
    }
    function OText(t, useBmp, size) {
      this.text = String(t);
      this.useBitmapFont = Boolean(useBmp);
      this.size = size || 20;
      this.x = 0; this.y = 0; this.visible = true;
      this.element = SALText(this.text, null, this.useBitmapFont);
      SAL_setTextFontSize(this.element, this.size);
      const sz = SAL_getTextSize(this.element);
      this.textWidth = sz[0]; this.textHeight = sz[1];
      this.setPosition = function(x, y) { this.x = x; this.y = y; SAL_setPosition(this.element, x, y); };
      this.setVisible = function(flag) { this.visible = Boolean(flag); };
      this.setColor = function(c) {
        if (c instanceof OColorVal) SAL_setTextColor(this.element, c.getColor());
        else SAL_setTextColor(this.element, c);
      };
    }
    var BitmapFont = (function() {
      function BF() {
        this.findBitmapTxt = function(ch, col) {
          var el = SALText(ch, null, true);
          SAL_setTextColor(el, col);
          return el;
        };
      }
      BF.getInstance = function() {
        if (!BF._instance) BF._instance = new BF();
        return BF._instance;
      };
      return BF;
    })();
    function OAudio() {
      this.seV = 80; this.bgsV = 80;
      this.updateCount = 0;
      this.update = function() { this.updateCount += 1; };
      this.playSE = function(path, vol) { __logs.sePlays.push({ path, vol }); };
      this.fadeSE = function(path, v1, v2) { if (path) this.playSE(path, v1); };
      this.playBGS = function(logicalPath, vol) {
        var resolved = fileListFato(logicalPath);
        __logs.bgsPlays.push({ logicalPath, resolved, vol });
      };
      this.fadeBGS = function(logicalPath, v1, v2) { if (logicalPath) this.playBGS(logicalPath, v1); };
    }
    var oaudio = null;
    function mDown(t) {
      onTouchDown = true; onTouchUp = false; onTouchClick = false; onTouchImageClick = true;
      onTouchX = t.x - gGameX; onTouchY = t.y;
    }
    function mUp(t) {
      onTouchUp = true;
      if (onTouchDown) onTouchClick = true;
      onTouchDown = false; onTouchImageClick = false;
    }
    function onClick() {
      return onTouchClick;
    }
    function SGame() {
      this.isGameScene = true;
    }
    function CMessage() {
      this.view = new OContainer(960, 540);
      this.bg = new OBitmap("Graphics/UI/对话框.png");
      this.view.addChild(this.bg);
      this.bitMapFontArr = [];
      this.nameText = new OText("", false, 20);
      this.nameText.setPosition(600, 372);
      this._showing = false;
      this._talking = false;
      // 원작 버그 재현: isShow()는 Argv[7]="0"으로 항상 false!
      this.isShow = function() { return false; };
      this.isShowing = function() { return this._showing; };
      this.isTalking = function() { return this._talking; };
      this.Talk = function(t, e) {
        this.view.setVisible(true);
        this._showing = true;
        this._talking = true;
        var rawSpeaker = t[0] || "";
        // \\t[1] 은 게임에서 주인공 이름으로 치환되거나 그대로 전달될 수 있음
        this.nameText.text = rawSpeaker === "\\t[1]" ? "플레이어" : rawSpeaker;
        this.nameText.setVisible(rawSpeaker.length > 0);
        // 기본은 좌측 스탠딩(우측 이름표 x=600); 테스트에서 nameText.x를 별도 조정 가능
        this.nameText.setPosition(this._nextNameX != null ? this._nextNameX : 600, 372);
      };
    }
    function SSystem(fromTitle) {
      this.container = new OContainer(gGameWidth, gGameHeight);
      this.init = function() {
        var bg = new OBitmap("Graphics/UI/设置.png");
        this.container.addChild(bg);
        this.bg = bg;
      };
      this.dispose = function() {
        if (this.container) { this.container.dispose(); this.container = null; }
      };
      this.init();
    }
    function IEventMaker() {
      this.IShake = function(s) {
        this.init = function() { __logs.shakeCalls.push(s.Argv.slice()); return false; };
        this.update = function() {};
        this.finish = function() { return true; };
      };
      this.IFlash = function(i) {
        this.init = function() { __logs.flashCalls.push(i.Argv.slice()); return false; };
        this.update = function() {};
        this.finish = function() { return true; };
      };
      this.ISimpleEffect = function(h) {
        this.init = function() { __logs.simpleEffectCalls.push(h.Argv.slice()); return false; };
        this.update = function() {};
        this.finish = function() { return true; };
      };
      this.ITextDif = function(l, c) {
        this.init = function() { __logs.choiceCalls.push({ op: 101, storyId: c.storyId, pos: c.pos, argv: l.Argv.slice() }); return false; };
        this.update = function() {};
        this.finish = function() { return true; };
      };
      this.ITextDifEX = function(l, c) {
        var u = parseInt(l.Argv[4], 10) * FPS;
        var d = u;
        if (u === 0) u = d = -200;
        this.init = function() {
          __logs.choiceCalls.push({ op: 1010, storyId: c.storyId, pos: c.pos, argv: l.Argv.slice(), u, d });
          if ((l.Argv[5].length > 0 || l.Argv[6].length > 0) && u > 0) {
            __logs.timeBarCalls.push({ bar: l.Argv[5], sec: parseInt(l.Argv[4], 10), frames: u });
          }
          return false;
        };
        this.update = function() { if (d > 0) d -= 1; };
        this.finish = function() { return d === 0; };
        this._getFrames = function() { return { u, d }; };
      };
      this.ITextDifEX2 = function(f, m) {
        var g = parseInt(f.Argv[4], 10) * FPS;
        var v = g;
        if (g === 0) g = v = -200;
        this.init = function() {
          __logs.choiceCalls.push({ op: 1011, storyId: m.storyId, pos: m.pos, argv: f.Argv.slice(), u: g, d: v });
          return false;
        };
        this.update = function() { if (v > 0) v -= 1; };
        this.finish = function() { return v === 0; };
        this._getFrames = function() { return { u: g, d: v }; };
      };
      this.IVar = function(n) {
        this.init = function() {
          if (n.Argv[1] === "0" && n.Argv[2] === "0") {
            __logs.vars[parseInt(n.Argv[0], 10)] = parseInt(n.Argv[3], 10);
          }
          return false;
        };
        this.update = function() {};
        this.finish = function() { return true; };
      };
      this.IIF = function(o) {
        this.init = function() {
          var idx = parseInt(o.Argv[0], 10);
          var target = parseInt(o.Argv[3], 10);
          var cur = __logs.vars[idx];
          __logs.iifResults.push({ idx, cur, target, matched: cur === target });
          return false;
        };
        this.update = function() {};
        this.finish = function() { return true; };
      };
    }
    var tv = {
      data: {
        System: {
          FontUiColor: new OColorVal(255, 255, 255, 255),
          FontTalkColor: new OColorVal(255, 255, 255, 255),
          SEClick: { FileName: { name: "click-3.mp3" }, Volume: 80 },
        },
      },
      canvas: {
        GamePictrue: [],
        message: [],
        msgIndex: 0,
        stopShackCalls: 0,
        stopShack: function() { this.stopShackCalls += 1; },
      },
      scene: null,
    };
  `;

  const ctx = vm.createContext(sandbox);
  vm.runInContext(mockEngineDefs, ctx);
  if (options.before) options.before(ctx);
  vm.runInContext(runtimeSrc, ctx);
  if (ctx.__TOUQI_MODS_ERROR__) throw new Error("런타임이 멈췄어요: " + ctx.__TOUQI_MODS_ERROR__);
  // startEngine()와 동일하게 런타임 로드 후 oaudio = new OAudio() 생성
  vm.runInContext("oaudio = new OAudio();", ctx);
  return ctx;
}

const FULL_DISK = [
  "Asset/mod/ribbon/0000.png",
  "Asset/mod/blush/0000.png",
  "Asset/mod/ribbon_blush/0000.png",
  "Asset/mod/ribbon/0001.png", // 0001은 ribbon_blush 부재 -> 폴백 테스트용
  "Asset/mod/eyes_princess/34b180a1337d_e451eb37.png",
  "Asset/mod/eyes_pastel/34b180a1337d_e451eb37.png",
  "Asset/mod/skin_princess/skin_setting.png",
  "Asset/mod/skin_princess/skin_dialog.png",
  "Asset/mod/skin_princess/skin_overlap_test.png",
  "Asset/mod/skin_princess/skin_eye_overlap.png",
  "Asset/mod/skin_daylight/skin_setting.png",
  "Asset/mod/skin_pastel/skin_setting.png",
  "Asset/mod/cute/petal_sakura.png",
  "Asset/mod/cute/sparkle_stars.png",
  "Asset/mod/cute/pop_heart.png",
  "Asset/mod/cute/cursor_heart.png",
  "Asset/mod/cute/mascot_fox_normal.png",
  "Asset/mod/cute/mascot_fox_happy.png",
  "Asset/mod/cute/mascot_fox_wink.png",
  "Asset/mod/cute/mascot_fox_surprised.png",
  "Asset/mod/cute/mascot_fox_shy.png",
  "Asset/mod/cute/mascot_fox_love.png",
  "Asset/mod/cute/mascot_bunny.png", // 표정 6종 미존재 시 기본 폴백 테스트용
  "Asset/mod/symbols/jache.png",
  "Asset/mod/symbols/jubyeon.png",
  "Asset/mod/symbols/nohwe.png",
  "Asset/mod/symbols/protagonist.png",
  "Asset/mod/symbols/default.png",
  "Asset/mod/audio/ui_click.mp3",
  "Asset/mod/audio/ui_hover.mp3",
  "Asset/mod/audio/chat_ping.mp3",
  "Asset/mod/audio/mascot_boop.mp3",
  "Asset/mod/audio/horror_soft_chime.mp3",
  "Asset/mod/audio/silence.mp3",
];

const plain = (x) => JSON.parse(JSON.stringify(x));

// 설정 창을 열고 탭을 골라요. btn("이름") 은 그 단추, press("이름", 번째) 는 누르기, texts() 는 보이는 글이에요
function openTab(ctx, tabLabel) {
  const sys = new ctx.SSystem(false);
  ctx.tv.scene = sys;
  sys._touqiModBtn._touqiClick();
  const kids = () => (sys._touqiModal ? sys._touqiModal.childList : []);
  const ui = {
    sys,
    btns: (label) => kids().filter((c) => c && c._touqiLabel === label),
    btn: (label) => ui.btns(label)[0],
    press(label, nth = 0) {
      const b = ui.btns(label)[nth];
      if (!b) throw new Error(`단추가 없어요: ${label} [${nth}] / 있는 것: ${kids().map((c) => c && c._touqiLabel).filter(Boolean)}`);
      b._touqiClick();
      return ui;
    },
    texts: () => kids().map((c) => c && c.text).filter(Boolean),
    // 이름표가 label 인 줄에서 value 단추를 눌러요
    pick(label, value) {
      const find = () => kids().find((c) => c && c.text === label);
      let row = find();
      // 다른 쪽에 있으면 첫 쪽부터 넘겨 가며 찾아요
      for (let i = 0; !row && ui.btns("◀").length && i < 9; i++) ui.btns("◀").at(-1)._touqiClick();
      for (let i = 0; !(row = find()) && ui.btns("▶").length && i < 9; i++) ui.btns("▶").at(-1)._touqiClick();
      if (!row) throw new Error(`줄이 없어요: ${label} / ${ui.texts()}`);
      const b = ui.btns(value).find((c) => Math.abs(c.y - row.y) < 30);
      if (!b) throw new Error(`${label} 줄에 ${value} 단추가 없어요`);
      b._touqiClick();
      return ui;
    },
  };
  if (tabLabel) ui.press(tabLabel);
  return ui;
}

module.exports = { buildHarness, FULL_DISK, openTab, plain };
