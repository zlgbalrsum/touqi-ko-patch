"""《두칠(頭七)》 인게임 모드 설정 메뉴 · 귀염 5종 · 런타임 패처 종합 자동 검증 테스트.

실제 Steam 게임 폴더와 `touqi/` 원본을 절대 수정하지 않고,
메모리 및 OS 임시 디렉터리에서만 아래 7개 영역을 엄격하게 검증합니다.
  1. 32바이트 핑퐁 XOR 복호화(`engine.cg` + `Asset/config.bin`) · `node --check` · 100% 바이트 왕복
  2. `mod_runtime.js` 주입 후 전체 JS `node --check` 0오류 · 2회 연속 주입 idempotent 검증
  3. 임시 Steam 폴더 대상 `deploy_loose_assets` · `install_ingame_runtime` · `restore_ingame_runtime`
     (스탠딩 718×3 `standing` 단일 공유 맵, 귀염 스프라이트/심볼 25종/오디오 6종 배치,
      한패 v1.1.2 73곳 한글 보존, v1.1.2 원복 SHA-256 일치, 순정 원복 SHA-256 일치)
  4. Node.js 가상 엔진 하네스(12개 스위트)에서 `mod_runtime.js` 실제 실행 검증:
     - 기존 7개 스위트 (SSystem 버튼·모달·저장/복원, 리본/눈알/스킨 리다이렉트, QTE & 포럼 626건 & 반전 QTE,
       BE 경고 10곳, 공포 완화 off/soft/zero, 오장 퍼즐 5↔9, 글자 외곽선 baseColor.a 시그널)
     - 신규 5개 스위트 (2탭 모달·원클릭 일괄 켜기/끄기·구 8키/emotionStickers 호환, 리본×표정 스티커 4조합 분기,
       카오모지 마스코트 6종 표정·클릭·초상화 회피·isShowing 판별·폴백, 화자 심볼 한자/병음/원문 & 하트 커서,
       오디오 off/cute/mute_horror 경로·볼륨 감쇄 & 파티클/클릭 버스트 & 비차단 오버레이 z=6150)
  5. 동적 `bitmap.cmgl` 실제 `shaderc_shared.dll` GLSL 330 SPIR-V 컴파일 0오류 검증
  6. 실제 `engine.cg` 심볼 실존 · DLC/업적 무접촉 · UI 미지원 이모지 0건 정적 검증
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MODS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MODS_DIR))
import ko_patch  # noqa: E402

TOUQI_DIR = ko_patch.discover_touqi_dir()
STEAM_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\頭七")

if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))
if str(TOUQI_DIR / "tools") not in sys.path:
    sys.path.insert(0, str(TOUQI_DIR / "tools"))

from ingame.patch_ingame_menu import (
    BITMAP_ORIGINAL_SHA256,
    BITMAP_ORIGINAL_SIZE,
    MARKER_BEGIN,
    MARKER_END,
    RUNTIME_JS_PATH,
    deploy_loose_assets,
    generate_dynamic_bitmap_shader,
    inject_mod_runtime,
    install_ingame_runtime,
    restore_ingame_runtime,
    strip_mod_runtime,
    verify_dynamic_bitmap_shader,
)
from ingame.xor_codec import (
    decrypt_config_bin,
    decrypt_engine_cg,
    derive_key_from_config,
    encrypt_engine_cg,
    pingpong_xor,
    verify_engine_js_syntax,
)
from skins.patch_shaders import BITMAP_V112_SHA256, BITMAP_V112_SIZE

NODE_HARNESS_SCRIPT = r"""
"use strict";
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const runtimePath = process.argv[2];
const symMapPath = process.argv[3];
const audioMapPath = process.argv[4];
const runtimeSrc = fs.readFileSync(runtimePath, "utf8");
const rawSymMap = JSON.parse(fs.readFileSync(symMapPath, "utf8"));
const rawAudioMap = JSON.parse(fs.readFileSync(audioMapPath, "utf8"));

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

function buildHarness(initialStorage, diskFiles, modIndex) {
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
        "graphics/half/q版/佴和哭.png": "0000.png",
        "graphics/other/立绘/女主笑.png": "0001.png",
      },
      eyes: {
        "graphics/oafs/对话框眼睛/1.png": "34b180a1337d_e451eb37.png",
      },
      skin: {
        "graphics/ui/设置.png": "skin_setting.png",
        "graphics/ui/对话框.png": "skin_dialog.png",
        "graphics/half/q版/佴和哭.png": "skin_overlap_test.png",
        "graphics/oafs/对话框眼睛/1.png": "skin_eye_overlap.png",
      },
      symbols: realCompactSymbols,
      audio: realCompactAudio,
    },
    __logs: logs,
    __storage: storage,
    __disk: disk,

    SAL_setStorage(k, v) {
      storage[k] = String(v);
    },
    SAL_getStorage(k, cb) {
      const val = Object.prototype.hasOwnProperty.call(storage, k) ? storage[k] : "";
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
      return [String(el && el.text || "").length * 10, 20];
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
  vm.runInContext(runtimeSrc, ctx);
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

// =========================================================================
// Suite 1: SSystem [모드 설정] 버튼 · 모달 UI · 테마색 전환 · 저장/복원 왕복 · 실시간 리로드
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const activePic = new ctx.OBitmap("Graphics/Half/Q版/佴和哭.png");
  ctx.tv.canvas.GamePictrue.push(activePic);
  const cm = new ctx.CMessage();
  ctx.tv.canvas.message.push(cm);
  const sys = new ctx.SSystem(false);
  ctx.tv.scene = sys;

  assert.ok(sys._touqiModBtn, "SSystem에 [모드 설정] 버튼이 생성되어야 함");
  assert.strictEqual(sys._touqiModBtn._touqiLabel, "모드 설정");
  assert.strictEqual(sys._touqiModBtn.y, 424);
  assert.ok(sys._touqiModBtn.y > 388);

  sys._touqiModBtn._touqiClick();
  const modal = sys._touqiModal;
  assert.ok(modal);
  assert.strictEqual(modal.block, true);
  assert.strictEqual(modal.element.zIndex, 6200);

  const findBtn = (label) => modal.childList.find((c) => c && c._touqiLabel === label);
  const getPanelBgColor = () => modal.childList.find((c) => c && c._kind === "graphic" && c.shape === 4 && c.rect[2] === 814 && c.rect[3] === 454).color;

  assert.deepStrictEqual(JSON.parse(JSON.stringify(getPanelBgColor())), { r: 30, g: 32, b: 40, a: 255 });
  findBtn("공주풍")._touqiClick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(getPanelBgColor())), { r: 255, g: 245, b: 249, a: 255 });

  modal.childList.filter((c) => c && c._touqiLabel === "켜짐")[0]._touqiClick(); // ribbon
  modal.childList.filter((c) => c && c._touqiLabel === "켜짐")[1]._touqiClick(); // replaceEyes
  modal.childList.filter((c) => c && c._touqiLabel === "켜짐")[2]._touqiClick(); // cautionHints
  modal.childList.filter((c) => c && c._touqiLabel === "켜짐")[3]._touqiClick(); // puzzleMoves
  findBtn("부드럽게")._touqiClick();
  findBtn("3배")._touqiClick();
  findBtn("진하게")._touqiClick();
  findBtn("저장하고 즉시 적용")._touqiClick();

  assert.strictEqual(sys._touqiModal, null);
  const saved = JSON.parse(ctx.__storage["touqi_mod_cfg"]);
  assert.strictEqual(saved.theme, "princess");
  assert.strictEqual(saved.ribbon, true);
  assert.strictEqual(saved.qteMult, 3);
  assert.strictEqual(saved.textOutline, "strong");
  assert.strictEqual(activePic.imageUrl, "Asset/mod/ribbon/0000.png");
  assert.strictEqual(sys.bg.imageUrl, "Asset/mod/skin_princess/skin_setting.png");
  assert.strictEqual(cm.bg.imageUrl, "Asset/mod/skin_princess/skin_dialog.png");

  const ctx2 = buildHarness(ctx.__storage, FULL_DISK);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(ctx2.__TOUQI_MODS__.getCfg())), saved);

  const activePic2 = new ctx2.OBitmap("Graphics/Half/Q版/佴和哭.png");
  ctx2.tv.canvas.GamePictrue.push(activePic2);
  const sys2 = new ctx2.SSystem(false);
  ctx2.tv.scene = sys2;
  sys2._touqiModBtn._touqiClick();
  const findBtn2 = (label) => sys2._touqiModal.childList.find((c) => c && c._touqiLabel === label);
  findBtn2("기본값으로")._touqiClick();
  findBtn2("저장하고 즉시 적용")._touqiClick();
  assert.strictEqual(ctx2.__TOUQI_MODS__.getCfg().theme, "original");
  assert.strictEqual(activePic2.imageUrl, "https://cdn.orig/graphics/half/q版/佴和哭.png");
  assert.strictEqual(sys2.bg.imageUrl, "https://cdn.orig/graphics/ui/设置.png");
}

// =========================================================================
// Suite 2: 경로 리다이렉트 우선순위 (ribbon > eyes > skin > orig), mod/ 자동탐지, 디스크 부재 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  ctx.__TOUQI_MODS__.setCfg({ theme: "princess", ribbon: true, replaceEyes: true });
  assert.strictEqual(ctx.fileListFato("Graphics\\Half\\Q版\\佴和哭.png"), "Asset/mod/ribbon/0000.png");
  assert.strictEqual(ctx.fileListFatoObj("Graphics/Half/Q版/佴和哭.png").obj.w, 100);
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
// Suite 8 (신규): 2탭 [모드 설정] 모달 · 원클릭 일괄 켜기/끄기 · 구 8키 호환
// =========================================================================
{
  // 구 8키만 있는 기존 저장본 로드 시 신규 5종 기본값(off/false)으로 안전하게 확장!
  const legacyStorage = {
    touqi_mod_cfg: JSON.stringify({
      theme: "pastel", ribbon: true, replaceEyes: true, horrorCalm: "soft",
      qteMult: 2, cautionHints: true, puzzleMoves: false, textOutline: "standard",
    }),
  };
  const ctx = buildHarness(legacyStorage, FULL_DISK);
  const initCfg = JSON.parse(JSON.stringify(ctx.__TOUQI_MODS__.getCfg()));
  assert.strictEqual(initCfg.theme, "pastel");
  assert.strictEqual(initCfg.cuteParticles, "off");
  assert.strictEqual(initCfg.cheekBlush, false);
  assert.strictEqual(initCfg.miniMascot, "off");
  assert.strictEqual(initCfg.speakerSymbol, false);
  assert.strictEqual(initCfg.cuteAudio, "off");

  const sys = new ctx.SSystem(false);
  ctx.tv.scene = sys;
  sys._touqiModBtn._touqiClick();
  const findBtn = (label) => sys._touqiModal.childList.find((c) => c && c._touqiLabel === label);

  // 기본 탭 확인 -> 귀염 꾸미기 탭으로 전환!
  assert.strictEqual(sys._touqiModalTab, "basic");
  assert.ok(findBtn("기본 설정"));
  assert.ok(findBtn("♥ 귀염 꾸미기"));
  findBtn("♥ 귀염 꾸미기")._touqiClick();
  assert.strictEqual(sys._touqiModalTab, "cute");
  assert.ok(sys._touqiModal.childList.some((c) => c && c.text === "스탠딩 표정 스티커"), "탭 2 라벨은 '스탠딩 표정 스티커'여야 함");
  assert.ok(findBtn("은은하게"));
  assert.ok(findBtn("화려하게"));
  assert.ok(findBtn("여우"));
  assert.ok(findBtn("토끼"));
  assert.ok(findBtn("깜냥이"));
  assert.ok(findBtn("귀엽게"));
  assert.ok(findBtn("공포음 무음"));

  // 원클릭 [★ 귀염 5종 한 번에 켜기] 클릭!
  findBtn("★ 귀염 5종 한 번에 켜기")._touqiClick();
  findBtn("저장하고 즉시 적용")._touqiClick();
  const afterAllOn = JSON.parse(JSON.stringify(ctx.__TOUQI_MODS__.getCfg()));
  assert.strictEqual(afterAllOn.cuteParticles, "soft");
  assert.strictEqual(afterAllOn.cheekBlush, true);
  assert.strictEqual(afterAllOn.miniMascot, "fox");
  assert.strictEqual(afterAllOn.speakerSymbol, true);
  assert.strictEqual(afterAllOn.cuteAudio, "cute");

  // 다시 열어 [귀염 5종 모두 끄기] 클릭!
  sys._touqiModBtn._touqiClick();
  const findBtn2 = (label) => sys._touqiModal.childList.find((c) => c && c._touqiLabel === label);
  findBtn2("♥ 귀염 꾸미기")._touqiClick();
  findBtn2("귀염 5종 모두 끄기")._touqiClick();
  findBtn2("저장하고 즉시 적용")._touqiClick();
  const afterAllOff = JSON.parse(JSON.stringify(ctx.__TOUQI_MODS__.getCfg()));
  assert.strictEqual(afterAllOff.cuteParticles, "off");
  assert.strictEqual(afterAllOff.cheekBlush, false);
  assert.strictEqual(afterAllOff.miniMascot, "off");
  assert.strictEqual(afterAllOff.speakerSymbol, false);
  assert.strictEqual(afterAllOff.cuteAudio, "off");
  // emotionStickers 별칭 입력도 cheekBlush로 호환 매핑 확인
  const aliasCtx = buildHarness({ touqi_mod_cfg: JSON.stringify({ emotionStickers: true }) }, FULL_DISK);
  assert.strictEqual(aliasCtx.__TOUQI_MODS__.getCfg().cheekBlush, true);
}

// =========================================================================
// Suite 9 (신규): 스탠딩 리본 × 표정 스티커 4조합 분기 & 폴백
// =========================================================================
{
  const ctx = buildHarness({}, FULL_DISK);
  const p = "Graphics/Half/Q版/佴和哭.png";

  // 1) ribbon=false, cheekBlush=false -> 원본
  ctx.__TOUQI_MODS__.setCfg({ theme: "original", ribbon: false, cheekBlush: false });
  assert.strictEqual(ctx.fileListFato(p), "https://cdn.orig/graphics/half/q版/佴和哭.png");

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
// Suite 10 (신규): 대화창 카오모지 마스코트 6종 표정 전환 · 클릭 · 초상화 회피 · 폴백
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
  const portrait = new ctx.OBitmap("Graphics/Half/Q版/佴和哭.png");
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
// Suite 11 (신규): 화자 미니 심볼 (한자/병음/원문/부분일치/기본/빈화자) + 하트 넘김 커서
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
// Suite 12 (신규): 오디오 3단계(off/cute/mute_horror) + 파티클 업데이트 + 클릭 버스트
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

console.log(JSON.stringify({ ok: true, suites: 12 }));
"""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestIngameMenuRuntime(unittest.TestCase):
    """인게임 모드 설정 메뉴 · 귀염 5종 · XOR 코덱 · 느슨한 에셋 · 런타임 훅 종합 테스트."""

    def test_01_xor_codec_roundtrip_and_config_cross_verify(self) -> None:
        orig_engine_path = TOUQI_DIR / "backups" / "original" / "engine.cg"
        config_bin_path = STEAM_DIR / "Asset" / "config.bin"
        self.assertTrue(orig_engine_path.is_file(), f"원본 engine.cg 없음: {orig_engine_path}")

        orig_cipher = orig_engine_path.read_bytes()
        js_text, key = decrypt_engine_cg(orig_cipher)
        self.assertEqual(len(key), 32)
        self.assertTrue(js_text.startswith("function SelfStorage(){"))
        verify_engine_js_syntax(js_text)

        re_cipher = encrypt_engine_cg(js_text, key)
        self.assertEqual(re_cipher, orig_cipher)
        self.assertEqual(pingpong_xor(re_cipher, key), js_text.encode("utf-8"))

        if config_bin_path.is_file():
            cfg_cipher = config_bin_path.read_bytes()
            cfg_key = derive_key_from_config(cfg_cipher)
            self.assertEqual(cfg_key, key)
            cfg_obj = decrypt_config_bin(cfg_cipher, key=key)
            self.assertEqual(cfg_obj.get("gameName"), "Touqi")

    def test_02_injection_node_check_and_idempotency(self) -> None:
        orig_cipher = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()
        base_js, key = decrypt_engine_cg(orig_cipher)

        sample_idx = {
            "v": 2,
            "standing": {"graphics/half/q版/佴和哭.png": "0000.png"},
            "eyes": {"graphics/oafs/对话框眼睛/1.png": "34b180a1337d_e451eb37.png"},
            "skin": {"graphics/ui/设置.png": "abc12345_def67890.png"},
            "symbols": {"d": "default", "e": {"主编": "jubyeon"}, "c": []},
            "audio": {"ui": {"audio/se/click-3.mp3": "ui_click.mp3"}, "hs": [], "hb": [], "im": []},
        }
        injected_1 = inject_mod_runtime(base_js, mod_index=sample_idx)
        self.assertEqual(injected_1.count(MARKER_BEGIN), 1)
        self.assertEqual(injected_1.count(MARKER_END), 1)
        verify_engine_js_syntax(injected_1)

        injected_2 = inject_mod_runtime(injected_1, mod_index=sample_idx)
        self.assertEqual(injected_2, injected_1)
        verify_engine_js_syntax(injected_2)

        stripped = strip_mod_runtime(injected_2)
        self.assertEqual(stripped, base_js)
        self.assertEqual(encrypt_engine_cg(stripped, key), orig_cipher)

    def test_03_install_deploy_idempotent_and_restore_in_temp_dir(self) -> None:
        ui_spec_path = TOUQI_DIR / "translations" / "engine-ui.json"
        ui_spec = json.loads(ui_spec_path.read_text(encoding="utf-8"))
        orig_engine_bytes = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()

        import patch_engine_cg as pec  # type: ignore

        spec = pec.load_patch_spec(ui_spec_path)
        v112_engine_bytes = pec.apply_deltas_in_memory(orig_engine_bytes, spec)
        self.assertEqual(_sha256_bytes(v112_engine_bytes), ui_spec["patched_engine_sha256"])

        with tempfile.TemporaryDirectory(prefix="touqi_ingame_test_") as tmp_root:
            tmp = Path(tmp_root)
            fake_steam = tmp / "fake_steam"
            fake_backup = tmp / "fake_backup"
            (fake_steam / "Asset" / "script").mkdir(parents=True)
            (fake_steam / "Asset" / "shader").mkdir(parents=True)

            (fake_steam / "Asset" / "script" / "engine.cg").write_bytes(v112_engine_bytes)
            if (STEAM_DIR / "Asset" / "config.bin").is_file():
                shutil.copy2(STEAM_DIR / "Asset" / "config.bin", fake_steam / "Asset" / "config.bin")
            (fake_steam / "Asset" / "shader" / "bitmap.cmgl").write_bytes(
                (TOUQI_DIR / "backups" / "original" / "bitmap.cmgl").read_bytes()
            )

            # 1) 드라이런은 실제 파일을 변경하지 않아야 함
            dry_res = install_ingame_runtime(TOUQI_DIR, fake_steam, MODS_DIR, fake_backup, dry_run=True)
            self.assertTrue(dry_res["dry_run"])
            self.assertTrue(dry_res["preserved_v112_ko_ui"])
            self.assertTrue(dry_res["js_syntax_ok"])
            self.assertEqual((fake_steam / "Asset" / "script" / "engine.cg").read_bytes(), v112_engine_bytes)
            self.assertFalse((fake_steam / "Asset" / "mod" / "mod-index.json").exists())

            # 2) 실제 설치 (임시 Steam 폴더)
            res1 = install_ingame_runtime(
                TOUQI_DIR,
                fake_steam,
                MODS_DIR,
                fake_backup,
                default_cfg={"theme": "princess", "ribbon": True, "cuteParticles": "soft"},
                dry_run=False,
            )
            self.assertTrue(res1["preserved_v112_ko_ui"])
            self.assertTrue(res1["js_syntax_ok"])
            a = res1["assets"]
            self.assertEqual(a["standing_count"], 718)
            self.assertEqual(a["ribbon_count"], 718)
            self.assertEqual(a["blush_count"], 718)
            self.assertEqual(a["ribbon_blush_count"], 718)
            self.assertEqual(a["eyes_count"], 21)
            self.assertEqual(a["skin_count"], 168)
            self.assertGreaterEqual(a["cute_sprites_count"], 7)
            self.assertEqual(a["symbols_count"], 25)
            self.assertEqual(a["audio_count"], 6)

            # 배치된 mod-index.json 구조 및 순수 ASCII 파일명 검증 (standing 단일 공유 맵 확인!)
            idx_path = fake_steam / "Asset" / "mod" / "mod-index.json"
            self.assertTrue(idx_path.is_file())
            idx_data = json.loads(idx_path.read_text(encoding="utf-8"))
            self.assertEqual(idx_data["v"], 2)
            self.assertIn("standing", idx_data)
            self.assertNotIn("blush", idx_data)
            self.assertNotIn("ribbon_blush", idx_data)
            for section in ("standing", "eyes", "skin"):
                for rel_name in idx_data[section].values():
                    rel_name.encode("ascii")

            # 실제 디스크에 ribbon/blush/ribbon_blush가 동일 파일명(0000.png)으로 배치됐는지 확인
            for folder in ("ribbon", "blush", "ribbon_blush"):
                self.assertTrue((fake_steam / "Asset" / "mod" / folder / "0000.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "cute" / "cursor_heart.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "symbols" / "jache.png").is_file())
            self.assertTrue((fake_steam / "Asset" / "mod" / "audio" / "ui_click.mp3").is_file())

            # 한패 v1.1.2 73곳 한글 보존 및 engine.cg 비대화 방지 확인 (< 960KB)
            installed_bytes_1 = (fake_steam / "Asset" / "script" / "engine.cg").read_bytes()
            self.assertLess(len(installed_bytes_1), 980_000, "standing 공유 맵 덕분에 engine.cg가 슬림해야 함")
            installed_js_1, _ = decrypt_engine_cg(installed_bytes_1)
            self.assertIn("작품을 불러오고 있어요", installed_js_1)
            self.assertEqual(installed_js_1.count(MARKER_BEGIN), 1)
            verify_engine_js_syntax(installed_js_1)

            # 3) 2회 연속 설치 idempotent (엔진 바이트 동일, 에셋 중복 복사 0건!)
            res2 = install_ingame_runtime(
                TOUQI_DIR,
                fake_steam,
                MODS_DIR,
                fake_backup,
                default_cfg={"theme": "princess", "ribbon": True, "cuteParticles": "soft"},
                dry_run=False,
            )
            self.assertEqual((fake_steam / "Asset" / "script" / "engine.cg").read_bytes(), installed_bytes_1)
            self.assertEqual(res2["assets"]["copied_files"], 0)
            self.assertTrue(res2["had_previous_injection"])

            # 4) keep_v112_ko=True 복원 -> v1.1.2 SHA-256 100% 원복
            rest_ko = restore_ingame_runtime(fake_steam, fake_backup, keep_v112_ko=True)
            self.assertFalse(rest_ko["has_mod_marker"])
            self.assertEqual(rest_ko["engine_sha256"], ui_spec["patched_engine_sha256"])
            self.assertEqual(rest_ko["bitmap_size"], BITMAP_V112_SIZE)
            self.assertEqual(rest_ko["bitmap_sha256"], BITMAP_V112_SHA256)

            # 5) keep_v112_ko=False 복원 -> 순정 원작 SHA-256 100% 원복
            rest_orig = restore_ingame_runtime(fake_steam, fake_backup, keep_v112_ko=False)
            self.assertFalse(rest_orig["has_mod_marker"])
            self.assertEqual(rest_orig["engine_sha256"], ui_spec["expected_engine_sha256"])
            self.assertEqual(rest_orig["bitmap_size"], BITMAP_ORIGINAL_SIZE)
            self.assertEqual(rest_orig["bitmap_sha256"], BITMAP_ORIGINAL_SHA256)

    def test_04_node_virtual_harness_runtime_hooks(self) -> None:
        self.assertTrue(RUNTIME_JS_PATH.is_file())
        sym_map_path = MODS_DIR / "cute" / "cache" / "symbols" / "symbol_map.json"
        audio_map_path = MODS_DIR / "cute" / "cache" / "audio" / "audio_map.json"
        self.assertTrue(sym_map_path.is_file())
        self.assertTrue(audio_map_path.is_file())

        tmp_harness: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".js", prefix="touqi_harness_", encoding="utf-8", delete=False
            ) as tf:
                tf.write(NODE_HARNESS_SCRIPT)
                tmp_harness = tf.name
            proc = subprocess.run(
                ["node", tmp_harness, str(RUNTIME_JS_PATH), str(sym_map_path), str(audio_map_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Node 가상 하네스 실패 (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["suites"], 12)
        finally:
            if tmp_harness:
                try:
                    os.unlink(tmp_harness)
                except OSError:
                    pass

    def test_05_dynamic_bitmap_shader_shaderc_compile(self) -> None:
        shader_bytes = generate_dynamic_bitmap_shader()
        for tok in (b"sig != 250", b"sig == 254", b"sig == 253", b"sig == 252", b"sig == 251", b"sig >= 247"):
            self.assertIn(tok, shader_bytes)

        dll_path = STEAM_DIR / "shaderc_shared.dll"
        self.assertTrue(dll_path.is_file(), f"shaderc_shared.dll 없음: {dll_path}")
        report = verify_dynamic_bitmap_shader(STEAM_DIR)
        self.assertTrue(report["ok"], f"GLSL 330 컴파일 실패: {report['error']}")
        self.assertGreater(report["spv_bytes"], 0)
        self.assertEqual(report["error"], "")

    def test_06_real_engine_symbols_dlc_and_no_unsupported_emoji(self) -> None:
        orig_cipher = (TOUQI_DIR / "backups" / "original" / "engine.cg").read_bytes()
        base_js, _ = decrypt_engine_cg(orig_cipher)
        for sym in (
            "function SSystem(",
            "function SGame(",
            "function OAudio(",
            "function mDown(",
            "function mUp(",
            "function onClick(",
            "function fileListFato(",
            "function fileListFatoObj(",
            "function OBitmap(",
            "function ONButton(",
            "function OText(",
            "function OColorVal(",
            "function CMessage(",
            "function IEventMaker(",
            "var BitmapFont=",
            "this.Talk=function(",
            "this.isShowing=function(",
            "this.isTalking=function(",
            "this.IShake=function(",
            "this.IFlash=function(",
            "this.ISimpleEffect=function(",
            "this.ITextDif=function(",
            "this.ITextDifEX=function(",
            "this.ITextDifEX2=function(",
            "this.IVar=function(",
            "this.IIF=function(",
        ):
            self.assertIn(sym, base_js, f"실제 engine.cg에서 필수 심볼 누락: {sym}")

        rt_src = RUNTIME_JS_PATH.read_text(encoding="utf-8")
        # DLC/업적 무접촉 확인
        for forbidden in ("4024140", "dlc@@", "INotes", "achievement", "steam_api"):
            self.assertNotIn(forbidden.lower(), rt_src.lower())
        # 픽셀/TTF 미지원 이모지(BMP 초과 코드포인트 > 0xFFFF) 0건 확인
        high_cp = [ch for ch in rt_src if ord(ch) > 0xFFFF]
        self.assertEqual(high_cp, [], f"mod_runtime.js에 미지원 이모지 포함됨: {high_cp!r}")
        # 볼터치/홍조 문구 완전 제거 확인
        self.assertNotIn("볼터치", rt_src)
        self.assertNotIn("홍조", rt_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
