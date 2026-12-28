// 12. 화면 미리보기와 저장본을 분리해요. 게임의 진행·발화·저장 슬롯은 건드리지 않아요.
  var livePhase = "";
  var liveOwner = "";
  var liveCommittedBefore = null;
  var liveProblem = "";
  var liveRevision = 0;
  var liveSceneDirty = false;

  function sameOptions(a, b) {
    return OPTIONS.every(function (o) { return sameValue(a[o.key], b[o.key]); });
  }

  function activeFor(value) {
    return copyCfg(value.paused || safeMode || (!bootChecked && (readingSettings || settingsReadFailed)) ? FACTORY : value);
  }

  function repaintSettings(before, after, phase, sysInst, prior) {
    livePhase = phase;
    liveCommittedBefore = prior || before;
    var retry = Boolean(liveProblem);
    var scene = liveSceneDirty || before.theme !== after.theme || before.shape !== after.shape || before.replaceEyes !== after.replaceEyes;
    liveSceneDirty = scene;
    liveProblem = "";
    cfg = after;
    try {
      var failures = hookErrors.length, failedCalls = hookFailures;
      runHook("apply", after, before);
      if (typeof refreshOpenText === "function") refreshOpenText(before, after, phase, retry);
      if (scene) refreshLiveScene(sysInst);
      if (hookErrors.length !== failures || hookFailures !== failedCalls) liveProblem = "일부 효과를 표시하지 못했어요";
      else liveSceneDirty = false;
    } catch (_err) {
      liveProblem = "화면을 다시 그리지 못했어요";
      if (hookErrors.length < 20) hookErrors.push("live: " + liveProblem);
    } finally {
      livePhase = "";
      liveCommittedBefore = null;
    }
    return !liveProblem;
  }

  function previewSettings(value, owner, sysInst) {
    if (readingSettings || settingsReadFailed || safeMode || livePhase || (liveOwner && liveOwner !== owner)) return false;
    var next = normalizeCfg(value);
    var after = activeFor(next);
    // 진행 중인 제한 시간과 퍼즐은 건드리지 않아요. 한 번 멈춘 소리는 되감을 수 없어 저장할 때 바꿔요.
    OPTIONS.forEach(function (o) {
      if (o.apply !== "now" || o.key === "cuteAudio") after[o.key] = cfg[o.key];
    });
    var previous = cfg;
    liveOwner = owner;
    if (sameOptions(previous, after) && !liveProblem) return true;
    return repaintSettings(previous, after, "preview", sysInst);
  }

  function restoreSettings(owner, sysInst) {
    if (liveOwner !== owner || livePhase) return;
    var before = cfg;
    liveOwner = "";
    repaintSettings(before, activeFor(savedCfg), "restore", sysInst);
  }

  function saveLiveSettings(value, owner, sysInst, reset) {
    if (readingSettings || settingsReadFailed || livePhase || (liveOwner && liveOwner !== owner)) return false;
    // 그리는 중 한 번 실패했다면 같은 값이라도 다시 확인한 뒤 저장해요.
    if (liveProblem && liveOwner === owner && !previewSettings(value, owner, sysInst)) return false;
    var next = normalizeCfg(value);
    var before = cfg, prior = activeFor(savedCfg);
    // 확인된 저장본은 성공 뒤에만 바꿔요. 실패하면 미리보기는 취소하거나 다시 저장할 수 있어요.
    if (!writeStorage(STORAGE_KEY, JSON.stringify(next))) return false;
    savedCfg = next;
    if (safeMode) {
      if (!reset) {
        safeMode = false;
        clearBootFails();
      }
    } else if (!reset && !bootChecked && !savedCfg.paused && anyModOn(savedCfg)) {
      startBootCheck(0);
    }
    liveOwner = "";
    liveRevision++;
    var active = computeCfg();
    repaintSettings(before, active, "commit", sysInst, prior);
    return true;
  }
