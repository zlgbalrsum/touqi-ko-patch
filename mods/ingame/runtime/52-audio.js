  // =========================================================================
  // 52. `OAudio` 후킹: 프레임 루프(`oaudio.update`) + 공포음 순화/감쇄(`playSE`, `playBGS`, `fadeSE`, `fadeBGS`)
  // =========================================================================
  function adjustAudioVolumeForCute(pathOrUrl, vol, isBgs) {
    if (cfg.cuteAudio === "off") return vol;
    var v = Number(vol);
    if (!isFinite(v)) return vol;
    if (typeof pathOrUrl !== "string" || !pathOrUrl) return v;

    if (pathOrUrl.indexOf("silence.mp3") !== -1) {
      return 0;
    }
    if (pathOrUrl.indexOf("horror_soft_chime.mp3") !== -1) {
      return Math.round(v * 0.35);
    }
    var norm = normLogicalPath(pathOrUrl);
    var sets = ensureAudioLookup();
    if (isBgs && sets.hb[norm]) {
      return cfg.cuteAudio === "mute_horror" ? 0 : Math.round(v * 0.35);
    }
    if (!isBgs && (impactResolvedUrls[pathOrUrl] || sets.im[norm])) {
      return Math.round(v * (cfg.cuteAudio === "mute_horror" ? 0.25 : 0.45));
    }
    return v;
  }

  function patchOAudioInstance(inst) {
    try {
      if (!inst || inst._touqiAudioPatched) return;
      inst._touqiAudioPatched = true;

      if (typeof inst.update === "function") {
        var origUpdate = inst.update;
        inst.update = function () {
          var res = origUpdate.apply(this, arguments);
          runHook("tick", cfg);
          return res;
        };
      }
      if (typeof inst.playSE === "function") {
        var origPlaySE = inst.playSE;
        inst.playSE = function (t, e) {
          var nextVol = adjustAudioVolumeForCute(t, e, false);
          return origPlaySE.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeSE === "function") {
        var origFadeSE = inst.fadeSE;
        inst.fadeSE = function (t, e, i, s) {
          var v1 = adjustAudioVolumeForCute(t, e, false);
          var v2 = adjustAudioVolumeForCute(t, i, false);
          return origFadeSE.call(this, t, v1, v2, s);
        };
      }
      if (typeof inst.playBGS === "function") {
        var origPlayBGS = inst.playBGS;
        inst.playBGS = function (t, e) {
          var nextVol = adjustAudioVolumeForCute(t, e, true);
          return origPlayBGS.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeBGS === "function") {
        var origFadeBGS = inst.fadeBGS;
        inst.fadeBGS = function (t, e, i, s) {
          var v1 = adjustAudioVolumeForCute(t, e, true);
          var v2 = adjustAudioVolumeForCute(t, i, true);
          return origFadeBGS.call(this, t, v1, v2, s);
        };
      }
    } catch (_e) {}
  }

  if (typeof root.OAudio === "function") {
    var OrigOAudio = root.OAudio;
    var WrappedOAudio = function () {
      OrigOAudio.apply(this, arguments);
      patchOAudioInstance(this);
    };
    WrappedOAudio.prototype = OrigOAudio.prototype;
    root.OAudio = WrappedOAudio;
  }
  if (root.oaudio) {
    patchOAudioInstance(root.oaudio);
  }
