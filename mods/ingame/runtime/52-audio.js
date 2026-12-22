  // =========================================================================
  // 52. `OAudio` 후킹: 프레임 루프(`oaudio.update`) + 공포음 무음 · 큰 충격음 줄이기(`playSE`, `playBGS`, `fadeSE`, `fadeBGS`)
  // =========================================================================
  function calmVolume(pathOrUrl, vol, isBgs) {
    if (cfg.cuteAudio === "off") return vol;
    var v = Number(vol);
    if (!isFinite(v)) return vol;
    if (typeof pathOrUrl !== "string" || !pathOrUrl) return v;
    if (pathOrUrl.indexOf("silence.mp3") !== -1) return 0;
    var norm = normLogicalPath(pathOrUrl);
    var sets = ensureAudioLookup();
    if (isBgs) return sets.hb[norm] ? 0 : v;
    return impactResolvedUrls[pathOrUrl] || sets.im[norm] ? Math.round(v * 0.25) : v;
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
          var nextVol = calmVolume(t, e, false);
          return origPlaySE.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeSE === "function") {
        var origFadeSE = inst.fadeSE;
        inst.fadeSE = function (t, e, i, s) {
          var v1 = calmVolume(t, e, false);
          var v2 = calmVolume(t, i, false);
          return origFadeSE.call(this, t, v1, v2, s);
        };
      }
      if (typeof inst.playBGS === "function") {
        var origPlayBGS = inst.playBGS;
        inst.playBGS = function (t, e) {
          var nextVol = calmVolume(t, e, true);
          return origPlayBGS.call(this, t, nextVol);
        };
      }
      if (typeof inst.fadeBGS === "function") {
        var origFadeBGS = inst.fadeBGS;
        inst.fadeBGS = function (t, e, i, s) {
          var v1 = calmVolume(t, e, true);
          var v2 = calmVolume(t, i, true);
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
