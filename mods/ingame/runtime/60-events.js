  // =========================================================================
  // 60. 이벤트 인터프리터 실시간 훅 (`IShake` · `IFlash` · `ISimpleEffect` ·
  //    `ITextDif` · `ITextDifEX` · `ITextDifEX2` · `IVar` · `IIF`)
  // =========================================================================
  var QTE_BAR_IMAGE = "限时条A.png";
  var REVERSED_QTE_KEY = "510:5906";
  var CAUTION_SUFFIX = " [신중]";
  var REVERSED_QTE_SUFFIX = " [주의! 누르지 마세요]";

  var CAUTION_TARGETS = {
    "30:100": true,
    "39:151": true,
    "139:126": true,
    "211:1180": true,
    "399:988": true,
    "450:1635": true,
    "501:2975": true,
    "505:795": true,
    "507:69": true,
    "510:5906": true
  };

  var EXISTING_CAUTION_MARKERS = [
    "[신중]",
    "(신중",
    "（신중",
    "[주의",
    "(주의",
    "（慎选",
    "（重要抉择"
  ];

  var REVERSED_QTE_MARKERS = ["奔跑", "달리기"];

  function makeNoopEvent() {
    return {
      init: function () {
        return false;
      },
      update: function () {},
      finish: function () {
        return true;
      }
    };
  }

  function cloneEventWithArgv(ev, newArgv) {
    return {
      Code: ev.Code,
      Indent: ev.Indent,
      Argv: newArgv
    };
  }

  function isRealQTE(ev) {
    return Boolean(ev && Array.isArray(ev.Argv) && ev.Argv.length > 5 && ev.Argv[5] === QTE_BAR_IMAGE);
  }

  function isReversedQTE(ev, interp) {
    try {
      if (interp && Number(interp.storyId) === 510 && Number(interp.pos) === 5906) {
        return true;
      }
      if (isRealQTE(ev) && ev.Argv.length > 9) {
        var firstChoice = String(ev.Argv[9] || "");
        for (var i = 0; i < REVERSED_QTE_MARKERS.length; i++) {
          if (firstChoice.indexOf(REVERSED_QTE_MARKERS[i]) !== -1) {
            return true;
          }
        }
      }
    } catch (_e) {}
    return false;
  }

  function hasCautionMarker(text) {
    for (var i = 0; i < EXISTING_CAUTION_MARKERS.length; i++) {
      if (text.indexOf(EXISTING_CAUTION_MARKERS[i]) !== -1) {
        return true;
      }
    }
    return false;
  }

  function applyCautionToArgv(opcode, argv, interp) {
    if (!cfg.cautionHints || !interp || !Array.isArray(argv)) {
      return argv;
    }
    var key = String(interp.storyId) + ":" + String(interp.pos);
    if (!CAUTION_TARGETS[key]) {
      return argv;
    }
    var suffix = key === REVERSED_QTE_KEY ? REVERSED_QTE_SUFFIX : CAUTION_SUFFIX;
    var indices = [];
    if (opcode === 101) {
      for (var i = 0; i < argv.length; i++) indices.push(i);
    } else if (opcode === 1010) {
      var isOrgText = argv.length > 0 && String(argv[0]).indexOf("ORGTEXT|") !== -1;
      if (isOrgText) {
        for (var j = 9; j < argv.length; j += 2) indices.push(j);
      } else {
        for (var j2 = 0; j2 < argv.length; j2++) indices.push(j2);
      }
    } else if (opcode === 1011) {
      for (var k = 15; k < argv.length; k += 3) indices.push(k);
    }

    var cloned = argv.slice();
    var changed = false;
    for (var idx = 0; idx < indices.length; idx++) {
      var ai = indices[idx];
      var txt = cloned[ai];
      if (typeof txt !== "string" || !txt.trim()) continue;
      if (txt.indexOf("ORGTIMEOVER|") === 0 || txt.indexOf("ORGTEXT|") === 0) continue;
      if (hasCautionMarker(txt)) continue;
      cloned[ai] = txt + suffix;
      changed = true;
    }
    return changed ? cloned : argv;
  }

  function applyQteToArgv(ev, argv, interp) {
    if (!isRealQTE(ev) || isReversedQTE(ev, interp)) {
      return argv;
    }
    var mult = cfg.qteMult;
    if (mult === 1) {
      return argv;
    }
    var cloned = argv.slice();
    if (mult === 0) {
      cloned[4] = "0";
      return cloned;
    }
    var origSec = parseInt(cloned[4], 10);
    if (isFinite(origSec) && origSec > 0) {
      var scaled = Math.round(origSec * mult);
      var nextSec = Math.min(60, Math.max(origSec + 1, scaled));
      cloned[4] = String(nextSec);
    }
    return cloned;
  }

  function transformSimpleEffectSoft(argv) {
    var cloned = argv.slice();
    var effType = parseInt(cloned[1], 10) || 0;
    var rawStrength = parseInt(cloned[2], 10);
    if (isFinite(rawStrength)) {
      if (effType === 4) {
        var damped = Math.round(100 - (100 - rawStrength) * 0.3);
        cloned[2] = String(Math.max(0, Math.min(100, damped)));
      } else {
        cloned[2] = String(rawStrength > 0 ? Math.max(1, Math.round(rawStrength * 0.3)) : 0);
      }
    }
    return cloned;
  }

  function wrapEventConstructors(target) {
    if (!target || target._touqiEventWrapped) return;
    target._touqiEventWrapped = true;

    // 1) IShake (op=302)
    if (typeof target.IShake === "function") {
      var OrigIShake = target.IShake;
      target.IShake = function (s, t) {
        try {
          triggerMascotSurprised();
          if (cfg.shakeCalm === "zero") {
            try {
              if (root.tv && root.tv.canvas && typeof root.tv.canvas.stopShack === "function") {
                root.tv.canvas.stopShack();
              }
            } catch (_e) {}
            return makeNoopEvent();
          }
          if (cfg.shakeCalm === "soft" && s && Array.isArray(s.Argv)) {
            var a = s.Argv.slice();
            var power = parseInt(a[0], 10);
            if (isFinite(power) && power > 1) a[0] = "1";
            var frames = parseInt(a[3], 10);
            if (isFinite(frames) && frames > 60) a[3] = "30";
            if (a[2] === "1") {
              a[2] = "0";
              if (!isFinite(frames) || frames <= 0 || frames > 30) a[3] = "30";
            }
            return new OrigIShake(cloneEventWithArgv(s, a), t);
          }
        } catch (_e) {}
        return new OrigIShake(s, t);
      };
    }

    // 2) IFlash (op=303)
    if (typeof target.IFlash === "function") {
      var OrigIFlash = target.IFlash;
      target.IFlash = function (i, t) {
        try {
          triggerMascotSurprised();
          if (cfg.flashCalm === "zero") {
            return makeNoopEvent();
          }
          if (cfg.flashCalm === "soft" && i && Array.isArray(i.Argv)) {
            var a = i.Argv.slice();
            a[0] = paletteOf(cfg.theme).flash;
            var origF = parseInt(a[1], 10);
            if (isFinite(origF) && origF > 0) {
              a[1] = String(Math.min(10, Math.max(1, Math.floor(origF / 2))));
            }
            return new OrigIFlash(cloneEventWithArgv(i, a), t);
          }
        } catch (_e) {}
        return new OrigIFlash(i, t);
      };
    }

    // 3) ISimpleEffect (op=310)
    if (typeof target.ISimpleEffect === "function") {
      var OrigISimpleEffect = target.ISimpleEffect;
      target.ISimpleEffect = function (h) {
        try {
          if (h && Array.isArray(h.Argv)) {
            var effType = parseInt(h.Argv[1], 10) || 0;
            if (effType > 0) {
              triggerMascotSurprised();
              if (cfg.effectCalm === "zero") {
                return makeNoopEvent();
              }
              if (cfg.effectCalm === "soft") {
                return new OrigISimpleEffect(cloneEventWithArgv(h, transformSimpleEffectSoft(h.Argv)));
              }
            }
          }
        } catch (_e) {}
        return new OrigISimpleEffect(h);
      };
    }

    // 4) ITextDif (op=101)
    if (typeof target.ITextDif === "function") {
      var OrigITextDif = target.ITextDif;
      target.ITextDif = function (l, c) {
        try {
          if (l && Array.isArray(l.Argv)) {
            var nextArgv = applyCautionToArgv(101, l.Argv, c);
            if (nextArgv !== l.Argv) {
              triggerMascotSurprised();
              return new OrigITextDif(cloneEventWithArgv(l, nextArgv), c);
            }
          }
        } catch (_e) {}
        return new OrigITextDif(l, c);
      };
    }

    // 5) ITextDifEX (op=1010)
    if (typeof target.ITextDifEX === "function") {
      var OrigITextDifEX = target.ITextDifEX;
      target.ITextDifEX = function (l, c) {
        try {
          if (l && Array.isArray(l.Argv)) {
            if (isRealQTE(l)) {
              triggerMascotSurprised();
            }
            var a1 = applyQteToArgv(l, l.Argv, c);
            var a2 = applyCautionToArgv(1010, a1, c);
            if (a2 !== l.Argv) {
              return new OrigITextDifEX(cloneEventWithArgv(l, a2), c);
            }
          }
        } catch (_e) {}
        return new OrigITextDifEX(l, c);
      };
    }

    // 6) ITextDifEX2 (op=1011)
    if (typeof target.ITextDifEX2 === "function") {
      var OrigITextDifEX2 = target.ITextDifEX2;
      target.ITextDifEX2 = function (f, m) {
        try {
          if (f && Array.isArray(f.Argv)) {
            if (isRealQTE(f)) {
              triggerMascotSurprised();
            }
            var a1 = applyQteToArgv(f, f.Argv, m);
            var a2 = applyCautionToArgv(1011, a1, m);
            if (a2 !== f.Argv) {
              return new OrigITextDifEX2(cloneEventWithArgv(f, a2), m);
            }
          }
        } catch (_e) {}
        return new OrigITextDifEX2(f, m);
      };
    }

    // 7) IVar (op=207): 오장 퍼즐 vars[812] 5 <-> 9
    if (typeof target.IVar === "function") {
      var OrigIVar = target.IVar;
      target.IVar = function (n, t) {
        try {
          if (n && Array.isArray(n.Argv) && n.Argv[0] === "812" && n.Argv[1] === "0" && n.Argv[2] === "0") {
            if (cfg.puzzleMoves && n.Argv[3] === "5") {
              var aOn = n.Argv.slice();
              aOn[3] = "9";
              return new OrigIVar(cloneEventWithArgv(n, aOn), t);
            }
            if (!cfg.puzzleMoves && n.Argv[3] === "9") {
              var aOff = n.Argv.slice();
              aOff[3] = "5";
              return new OrigIVar(cloneEventWithArgv(n, aOff), t);
            }
          }
        } catch (_e) {}
        return new OrigIVar(n, t);
      };
    }

    // 8) IIF (op=200): 오장 퍼즐 vars[812] == 5 <-> 9
    if (typeof target.IIF === "function") {
      var OrigIIF = target.IIF;
      target.IIF = function (o, h) {
        try {
          if (o && Array.isArray(o.Argv) && o.Argv[0] === "812" && o.Argv[1] === "0" && o.Argv[2] === "0") {
            if (cfg.puzzleMoves && o.Argv[3] === "5") {
              var bOn = o.Argv.slice();
              bOn[3] = "9";
              return new OrigIIF(cloneEventWithArgv(o, bOn), h);
            }
            if (!cfg.puzzleMoves && o.Argv[3] === "9") {
              var bOff = o.Argv.slice();
              bOff[3] = "5";
              return new OrigIIF(cloneEventWithArgv(o, bOff), h);
            }
          }
        } catch (_e) {}
        return new OrigIIF(o, h);
      };
    }
  }

  if (typeof root.IEventMaker === "function") {
    var OrigIEventMaker = root.IEventMaker;
    var WrappedIEventMaker = function () {
      OrigIEventMaker.apply(this, arguments);
      try {
        wrapEventConstructors(this);
      } catch (_e) {}
    };
    WrappedIEventMaker.prototype = OrigIEventMaker.prototype;
    root.IEventMaker = WrappedIEventMaker;
  }

  if (
    typeof root.IShake === "function" ||
    typeof root.IFlash === "function" ||
    typeof root.ITextDifEX === "function" ||
    typeof root.IVar === "function"
  ) {
    wrapEventConstructors(root);
  }
