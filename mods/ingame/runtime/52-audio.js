  // =========================================================================
  // 52. `OAudio` 후킹: 프레임 루프(`oaudio.update`) + 공포음 무음 · 큰 충격음 줄이기(`playSE`, `playBGS`, `fadeSE`, `fadeBGS`)
  // =========================================================================
  function calmVolume(vol, muted, impact) {
    if (muted) return 0;
    if (!impact || vol == null) return vol;
    var v = Number(vol);
    return isFinite(v) ? Math.round(v * 0.25) : vol;
  }

  function patchOAudioInstance(inst) {
    try {
      if (!inst || inst._touqiAudioPatched) return;
      inst._touqiAudioPatched = true;

      if (typeof inst.update === "function") {
        var origUpdate = inst.update;
        inst.update = function () {
          var res = origUpdate.apply(this, arguments);
          // 한 프레임에 들어온 끌기 신호는 마지막 위치로 한 번만 반영해요.
          if (activeModModal && activeModModal._touqiFlush) {
            try { activeModModal._touqiFlush(); } catch (_err) {
              liveProblem = "미리보기를 갱신하지 못했어요";
              if (activeModModal && activeModModal._touqiPreviewFailed) activeModModal._touqiPreviewFailed();
            }
          }
          runHook("tick", cfg);
          return res;
        };
      }
      var fading = null;
      var horrorBgs = false;
      function wrapSound(name, bgs, fade) {
        var original = inst[name];
        if (typeof original !== "function") return;
        inst[name] = function (path) {
          var sets = ensureAudioLookup();
          var norm = typeof path === "string" ? audioResolvedPaths[path] || normLogicalPath(path) : "";
          // 페이드가 같은 소리를 일반 재생에 넘길 때 두 번 줄이지 않아요.
          if (!bgs && !fade && fading && fading.path === norm && !fading.bgs) return original.apply(this, arguments);
          var horror = hasOwn(bgs ? sets.hb : sets.hs, norm);
          var enabled = cfg.cuteAudio !== "off";
          var muted = enabled && (horror || /^(?:asset\/)?mod\/audio\/silence\.mp3$/.test(norm));
          var impact = enabled && !bgs && hasOwn(sets.im, norm);
          var args = arguments;
          if (muted || impact) {
            args = Array.prototype.slice.call(arguments);
            args[1] = calmVolume(args[1], muted, impact);
            if (fade) args[2] = calmVolume(args[2], muted, impact);
          }
          var previous = fading;
          if (fade) fading = { path: norm, bgs: bgs };
          try {
            var result = original.apply(this, args);
            if (bgs && result !== false) {
              var audible = Number(args[1]) !== 0 || (fade && Number(args[2]) !== 0);
              horrorBgs = horror && !muted && audible;
            }
            return result;
          } finally {
            fading = previous;
          }
        };
      }
      wrapSound("playSE", false, false);
      wrapSound("fadeSE", false, true);
      wrapSound("playBGS", true, false);
      wrapSound("fadeBGS", true, true);

      if (typeof inst.stopBGS === "function") {
        var stopBgs = inst.stopBGS;
        inst.stopBGS = function () {
          var result = stopBgs.apply(this, arguments);
          if (result !== false) horrorBgs = false;
          return result;
        };
        inst._touqiMuteHorrorBgs = function () { if (horrorBgs) inst.stopBGS(); };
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
  onApply(function (current, before) {
    if (livePhase && livePhase !== "commit") return;
    before = liveCommittedBefore || before;
    var audio = root.oaudio;
    if (current.cuteAudio !== "off" && before.cuteAudio === "off" && audio && audio._touqiMuteHorrorBgs) {
      audio._touqiMuteHorrorBgs();
    }
  });
