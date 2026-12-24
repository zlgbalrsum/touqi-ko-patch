  // =========================================================================
  // 76. 설정 창 견본에 꼴 스킨 얹기. 고르는 중인 꼴의 대화 창 그림을 그 색으로 보여 줘요
  // =========================================================================
  addPreview(function (box) {
    var shape = box.tab === "skin" ? shapeOf(box.draft) : null;
    if (!shape || typeof root.OBitmap !== "function") return;
    var norm = Object.keys(shape.files).filter(function (n) { return shape.files[n].window; }).sort()[0];
    var path = norm && probeModFile("shape_" + shape.id + "/" + partPaletteId(box.draft, "dialog") + "/" + shape.files[norm].file);
    if (!path) return;
    var file = shape.files[norm];
    var w = box.w - 20;
    var k = w / file.w;
    var h = Math.round(Math.min(file.h, 180) * k) + 8;
    var y = box.y + 44;
    box.add(root.SALGraphic(4, [box.x + 10, y, w, h, 4], rgbCol([70, 72, 80], 255)));
    var pic = new root.OBitmap("");
    setSpriteDirectPath(pic, path);
    pic.setScale(k, k);
    pic.setPosition(box.x + 10 - file.at[0] * (1 - k), y + 4 - file.at[1] * (1 - k));
    box.add(pic);
  });
