  // =========================================================================
  // 55. 화면 위에 덮는 색 판: 어둡게(dim) · 노란 기(warm)
  //   게임이 화면 번쩍임에 쓰는 것과 같은 방법(한 색 네모 + 투명도)이라 색이 어긋나지 않아요.
  //   모드 설정 창(z=6200)보다 아래, 게임 화면 전체보다 위예요. 둘 다 0 이면 만들지도 않아요
  // =========================================================================
  var SKIN_VEILS = [
    { key: "warm", rgb: [150, 100, 20], z: 6100, node: null, shown: 0 },
    { key: "dim", rgb: [0, 0, 0], z: 6101, node: null, shown: 0 }
  ];
  var SKIN_DIM_MAX_ORIGINAL = 15; // 원작 그림은 더 어두우면 붉은 글자가 안 읽혀요

  // 스킨이 원작이거나, 「화면」 탭에서 한 부분이라도 원작 그림으로 돌려 두었는지
  function showsOriginalArt(c) {
    return c.theme === "original" || Object.keys(PART_KEYS).some(function (part) { return partPaletteId(c, part) === "original"; });
  }

  function skinVeilPercent(key, c) {
    var v = Number(c[key]) || 0;
    if (key === "dim" && showsOriginalArt(c)) v = Math.min(v, SKIN_DIM_MAX_ORIGINAL);
    return v;
  }

  function applySkinVeils(c) {
    SKIN_VEILS.forEach(function (veil) {
      var want = skinVeilPercent(veil.key, c);
      if (want === veil.shown && (!veil.node || !veil.node.disposed)) return;
      if (!veil.node || veil.node.disposed) {
        if (!want || typeof root.SALGraphic !== "function" || !root.g) return;
        var gx = typeof root.gGameX === "number" ? root.gGameX : 0;
        var node = root.SALGraphic(0, [gx, 0, root.gGameWidth || 960, root.gGameHeight || 540], rgbCol(veil.rgb, 255));
        root.SAL_setElementIndex(root.g, node, veil.z);
        if (typeof root.SAL_setElementBlockTouch === "function") root.SAL_setElementBlockTouch(node, false);
        if (typeof root.SAL_setElementMouseEnable === "function") root.SAL_setElementMouseEnable(node, false);
        veil.node = node; // 다 만든 뒤에만 적어 둬요. 중간에 실패하면 다음 프레임에 다시 해요
      }
      root.SAL_setElementOpacity(veil.node, want / 100);
      if (typeof root.SAL_setElementVisible === "function") root.SAL_setElementVisible(veil.node, want > 0);
      veil.shown = want;
    });
  }

  onApply(applySkinVeils);
  onTick(applySkinVeils); // 저장본은 켜진 뒤에 읽힐 수 있어서 매 프레임 견줘요(같으면 바로 끝나요)
