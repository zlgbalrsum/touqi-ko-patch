  // =========================================================================
  // 63. 움직임 줄이기 (cfg.reduceMotion)
  //   되풀이해 움직이는 그림은 첫 장면에서 멈추고, 빠른 미끄러짐 · 커짐은 바로 옮긴 뒤 서서히 나타나는 것만 남겨요.
  //   느리게 훑는 그림(1.5초 넘게)은 가운데를 못 보게 되니 그대로 둬요
  // =========================================================================
  var FX_LONG_MOVE_MS = 1500;
  var FX_LOOP = 1; // 엔진의 그림 놀리기 갈래: 0 한 번 · 1 되풀이 · 2 말할 때만

  function fxPlayLoops(anim, on) {
    if (!anim || (anim.element && anim.element.disposed) || !Array.isArray(anim.typeList) || !Array.isArray(anim.animationList)) return;
    for (var i = 0; i < anim.animationList.length; i++) {
      if (anim.typeList[i] !== FX_LOOP) continue;
      try {
        var el = anim.animationList[i] && anim.animationList[i].animation;
        if (el != null && !el.disposed) root.SAL_setAnimationPlay(el, on);
      } catch (_e) {}
    }
  }

  if (typeof root.CAnimation === "function" && typeof root.SAL_setAnimationPlay === "function") {
    var FxOrigCAnimation = root.CAnimation;
    var FxCAnimation = function () {
      FxOrigCAnimation.apply(this, arguments);
      var origBuild = this.buildAnimation;
      if (typeof origBuild !== "function") return;
      this.buildAnimation = function () {
        var res = origBuild.apply(this, arguments);
        if (cfg.reduceMotion) fxPlayLoops(this, false);
        return res;
      };
    };
    FxCAnimation.prototype = FxOrigCAnimation.prototype;
    root.CAnimation = FxCAnimation;

    onApply(function (now, before) {
      if (now.reduceMotion === before.reduceMotion) return;
      var visit = function (node) { fxPlayLoops(node, !now.reduceMotion); };
      var seen = visitScenePictures(visit);
      var scene = root.tv && root.tv.scene;
      var box = root.tv && root.tv.canvas && root.tv.canvas.sFloatButton;
      if (scene) {
        try { walkLiveTree(scene.container, visit, seen); } catch (_e) {}
        try { walkLiveTree(scene.mask, visit, seen); } catch (_e) {}
      }
      if (box) {
        walkLiveTree(box, visit, seen);
        try {
          eachLiveItem(typeof box._touqiItems === "function" && box._touqiItems(), function (item) {
            walkLiveTree(item, visit, seen);
          });
        } catch (_e) {}
      }
    });
  }

  function fxWrapMovePic(maker) {
    var OrigMove = maker.IMovePic;
    if (typeof OrigMove !== "function" || OrigMove._touqiMove) return;
    maker.IMovePic = function (ev, interp) {
      var inst = new OrigMove(ev, interp);
      var origLayer = inst.moveLayer;
      if (typeof origLayer !== "function") return inst;
      inst.moveLayer = function (pic, to) {
        var skipping = root.onTouchLong || (root.tv && root.tv.system && root.tv.system.quickRun);
        if (!cfg.reduceMotion || skipping || !to || !(to.frames > 0) || to.frames > FX_LONG_MOVE_MS ||
            !pic || typeof pic.setPosition !== "function" || typeof pic.setScale !== "function" ||
            typeof pic.setMirror !== "function" || typeof pic.fadeTo !== "function") return origLayer.apply(this, arguments);
        pic.setPosition(to.x, to.y);
        pic.setScale(to.zoom_x, to.zoom_y);
        pic.setMirror(to.mirror);
        pic.fadeTo(to.alpha, to.frames);
      };
      return inst;
    };
    maker.IMovePic.prototype = OrigMove.prototype;
    maker.IMovePic._touqiMove = true;
  }

  fxWrapMovePic(root);
  if (typeof root.IEventMaker === "function") {
    var FxOrigEventMaker = root.IEventMaker;
    var FxEventMaker = function () {
      FxOrigEventMaker.apply(this, arguments);
      fxWrapMovePic(this);
    };
    FxEventMaker.prototype = FxOrigEventMaker.prototype;
    root.IEventMaker = FxEventMaker;
  }
