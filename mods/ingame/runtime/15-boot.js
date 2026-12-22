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

  function anyModOn(c) {
    return OPTIONS.some(function (o) { return !o.keep && !sameValue(c[o.key], o["default"]); });
  }

  function writeBootFails(n) {
    writeStorage(BOOT_KEY, JSON.stringify({ n: n, v: PACK_VERSION }));
  }

  function clearBootFails() {
    if (bootCounted) writeBootFails(0);
    bootCounted = false;
  }

  function checkBoot() {
    if (bootChecked || !anyModOn(cfg)) return;
    bootChecked = true;
    var fails = 0;
    readStorage(BOOT_KEY, function (raw) {
      try {
        var b = typeof raw === "string" ? JSON.parse(raw) : raw;
        // 판이 바뀌었으면 고친 판일 수 있으니 처음부터 세요
        if (b && b.v === PACK_VERSION && typeof b.n === "number" && b.n > 0 && b.n % 1 === 0) fails = b.n;
      } catch (_e) {}
    });
    bootCounted = true;
    if (fails >= MAX_BOOT_FAILS) {
      safeMode = true;
      computeCfg();
      return;
    }
    writeBootFails(fails + 1);
  }

  onTick(function () {
    firstTickSeen = true;
    if (bootTicks >= BOOT_OK_TICKS) return;
    bootTicks += 1;
    if (bootTicks === BOOT_OK_TICKS && !safeMode) clearBootFails();
  });

  loadCfgFromStorage();
  checkBoot();
