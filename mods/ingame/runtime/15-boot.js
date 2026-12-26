  // =========================================================================
  // 15. 켜지다 멈추는 고장 막기
  //   켤 때 1 을 더하고 화면이 1.5초쯤 돌면 0 으로 돌려요. 두 번 잇달아 못 돌렸으면 모드를 쉬게 하고 켜요.
  //   쉬는 동안은 그대로 두고, 설정 창에서 「적용」 을 누르면 다시 켜져요. 아무것도 안 고른 사람은 세지 않아요
  // =========================================================================
  var BOOT_OK_TICKS = 90;
  var MAX_BOOT_FAILS = 2;
  var bootTicks = 0;
  var bootCounted = false;
  var bootChecked = false;
  var bootRetry = 0;

  function anyModOn(c) {
    return OPTIONS.some(function (o) { return !o.keep && !sameValue(c[o.key], o["default"]); });
  }

  function writeBootFails(n) {
    return writeStorage(BOOT_KEY, JSON.stringify({ n: n, v: PACK_VERSION }));
  }

  function clearBootFails() {
    if (!bootCounted || safeMode) return;
    if (writeBootFails(0)) bootCounted = false;
    else bootRetry = 60;
  }

  function startBootCheck(fails) {
    bootChecked = true;
    bootCounted = true;
    bootTicks = 0;
    bootRetry = 0;
    if (fails >= MAX_BOOT_FAILS) safeMode = true;
    else writeBootFails(fails + 1);
  }

  function checkBoot(incoming, done) {
    if (bootChecked || incoming.paused || !anyModOn(incoming)) return done(false);
    readStorage(BOOT_KEY, function (raw, failed) {
      if (failed) return done(true);
      var fails = 0;
      try {
        var b = typeof raw === "string" ? JSON.parse(raw) : raw;
        // 판이 바뀌었으면 고친 판일 수 있으니 처음부터 세요
        if (b && b.v === PACK_VERSION && typeof b.n === "number" && b.n > 0 && b.n % 1 === 0) fails = b.n;
      } catch (_e) {}
      startBootCheck(fails);
      done(false);
    });
  }

  onTick(function () {
    firstTickSeen = true;
    // 원작 설정으로 기다린 장면은 제외하고 실제 모드가 적용된 뒤부터 세요.
    if (!bootCounted || safeMode || readingSettings || settingsReadFailed) return;
    if (bootTicks < BOOT_OK_TICKS) bootTicks += 1;
    if (bootRetry > 0) bootRetry -= 1;
    if (bootTicks === BOOT_OK_TICKS && !bootRetry) clearBootFails();
  });

  loadCfgFromStorage();
