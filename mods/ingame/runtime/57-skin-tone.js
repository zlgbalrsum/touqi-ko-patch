  // =========================================================================
  // 57. 채도 줄이기(desat) · 붉은 창 가라앉히기(redCalm)
  //   엔진에 있는 색조 재질(type 19, hue.cmgl)을 그림에 걸어요.
  //   - 엔진의 materialData 는 저장본에 들어가므로 건드리지 않고 화면에만 걸어요
  //   - 이야기가 그 그림에 효과를 쓰는 중이거나 반투명이면 비켜요
  //   - 재질을 걸면 진하기도 재질이 정해요(엔진도 그림과 재질에 같은 값을 줘요). 그래서 59 의 대화 창 진하기를 같이 넘겨요
  //   - 둘 다 0 이면 아무것도 부르지 않아요
  // =========================================================================
  var SKIN_TONE_BG = /^graphics\/background\/.+\.jpg$/;
  var SKIN_TONE_RED = /^graphics\/(half\/(直播)?对话框\d|ui\/(对话框|姓名框))\.png$/;
  var skinToned = []; // 지금 색조가 걸린 그림

  function skinToneOf(node, c) {
    var path = normLogicalPath(node._touqiLogicalUrl || node.url);
    if (c.desat > 0 && SKIN_TONE_BG.test(path)) return { gray: c.desat / 100, down: 0, alpha: 1 };
    // 다른 판을 고르면 창이 이미 다른 색이라 원작 창에만 걸어요
    if (c.redCalm > 0 && SKIN_TONE_RED.test(path) && !/\/(skin|shape)_/.test(String(node.imageUrl || ""))) {
      return { gray: 0, down: c.redCalm / 100, alpha: fadeKeep(node, c) };
    }
    return null;
  }

  function skinSetTone(node, tone) {
    var key = tone ? tone.gray + "/" + tone.down + "/" + tone.alpha : "";
    if ((node._skinTone || "") === key) return;
    var mat = tone && {
      type: 19, name: "Hue", duration: -1, offsetX: node.x || 0, offsetY: node.y || 0,
      zoomX: node.scale_x || 1, zoomY: node.scale_y || 1, alpha: tone.alpha, mirror: node.mirror || 0,
      r: -tone.down, g: -tone.down, b: -tone.down, gray: tone.gray, hue: 0,
      isLoop: false, strength: -1, durationCount: -1, deltaTime: 0.2, showLayer: 1
    };
    root.SAL_setMask(node.element, "", mat || null);
    node._skinTone = key;
  }

  function skinWatchMask(node) {
    if (node._skinMaskWatched || typeof node.setMask !== "function") return;
    node._skinMaskWatched = true;
    var orig = node.setMask;
    node.setMask = function () {
      node._skinTone = ""; // 엔진이 새로 걸거나 지웠어요
      var res = orig.apply(this, arguments);
      try { skinToneNode(node, cfg); } catch (_e) {}
      return res;
    };
  }

  function skinToneNode(node, c) {
    if (!node || !node.element || node.element.disposed) return;
    var busy = node.materialData || node.maskImg || (node.alpha !== undefined && node.alpha < 1) || (node.sizeGrid && node.sizeGrid.length);
    var tone = busy ? null : skinToneOf(node, c);
    if (!tone && !node._skinTone) return;
    if (node.materialData || node.maskImg) {
      node._skinTone = "";
      return;
    }
    skinWatchMask(node);
    skinSetTone(node, tone);
    if (tone && skinToned.indexOf(node) === -1) skinToned.push(node);
  }

  function skinToneTree(node, c, depth) {
    if (!node || depth > 6) return;
    skinToneNode(node, c);
    var kids = node.childList;
    if (Array.isArray(kids)) for (var i = 0; i < kids.length; i++) skinToneTree(kids[i], c, depth + 1);
  }

  onTick(function (c) {
    var on = c.desat > 0 || c.redCalm > 0;
    if ((!on && !skinToned.length) || typeof root.SAL_setMask !== "function") return;
    var canvas = root.tv && root.tv.canvas;
    if (on && canvas) {
      var pics = canvas.GamePictrue || [];
      for (var k in pics) if (hasOwn(pics, k)) skinToneNode(pics[k], c);
      for (var m = 0; m < activeMessages.length; m++) skinToneTree(activeMessages[m] && activeMessages[m].view, c, 0);
    }
    // 끄거나 그림이 바뀐 것은 되돌리고 명단에서 빼요
    skinToned = skinToned.filter(function (node) {
      skinToneNode(node, c);
      return Boolean(node._skinTone) && node.element && !node.element.disposed;
    });
  });
