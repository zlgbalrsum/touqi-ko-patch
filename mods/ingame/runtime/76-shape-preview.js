  // =========================================================================
  // 76. 설정 창 견본에 꼴 스킨 얹기
  //   안 B 초대형 무대에서는 75-preview.js 가 꼴 스킨 대화창을 중복 없이 직접 그려요.
  //   구운 꼴 그림이 깔려 있으면 스킨 탭 상단 요약 바 옆에 작은 꼴 배지 표시만 얹어요.
  // =========================================================================
  addPreview(function (box) {
    var shape = box.tab === "skin" ? shapeOf(box.draft) : null;
    if (!shape) return;
    var norm = Object.keys(shape.files).filter(function (n) { return shape.files[n].window; }).sort()[0];
    var path = norm && probeModFile("shape_" + shape.id + "/" + partPaletteId(box.draft, "dialog") + "/" + shape.files[norm].file);
    if (!path) return;
    box._touqiShapeArtReady = true;
  });
