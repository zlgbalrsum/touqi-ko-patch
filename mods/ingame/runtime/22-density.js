  // =========================================================================
  // 22. 촘촘한 그림 — 2배로 구운 꼴 그림을 절반으로 놓아서 창 화소에 또렷하게 그려요
  //   엔진은 그림이 커진 것을 모르고 늘 960×540 자리로 말해요. 여기 한 곳에서만 배율(density)만큼 바꿔서 화면에 전하고, 크기를 물으면 놓을 크기로 답해요.
  //   꼴 그림이 아닌 것은 그대로 지나가요. 다른 그림으로 갈리면 엔진이 준 값으로 돌려놔요.
  //   대사 판처럼 엔진이 960×540 으로 먼저 그리는 효과판(SALShowContainer) 안에서는 또렷해지지 않아요(48-shape-layout.js 가 대사 판을 바꿔요)
  // =========================================================================
  var density = makeElementStore();
  var denseSpecs = typeof WeakMap === "function" ? new WeakMap() : null; // 움직임 → 만들 때 준 값

  (function () {
    if (!HAS_SHAPES || typeof root.SAL_setElementScale !== "function" || typeof root.SAL_resetElement !== "function") return;
    var sal = {};
    function over(name, fn) {
      if (typeof root[name] !== "function") return;
      sal[name] = root[name];
      root[name] = function (el) {
        var st = density.get(el);
        return st ? fn.call(this, st, arguments) : sal[name].apply(this, arguments);
      };
    }
    function pass(name, args) { return sal[name].apply(root, args); }

    function scaleRatio(st) {
      var m = st.meta;
      return [
        m ? (st.size && !st.nine ? st.size[0] / m.w : 1) / m.d : 1,
        m ? (st.size && !st.nine ? st.size[1] / m.h : 1) / m.d : 1
      ];
    }
    function sendScale(el, st) {
      var k = scaleRatio(st);
      sal.SAL_setElementScale(el, st.sx * k[0], st.sy * k[1]);
    }
    function sendPlace(el, st) {
      if (sal.SAL_setPosition) sal.SAL_setPosition(el, st.x + (st.meta ? st.meta.at[0] : 0), st.y + (st.meta ? st.meta.at[1] : 0));
    }
    function sendNine(el, st) {
      var d = st.meta ? st.meta.d : 1;
      sal.SAL_ninePartDivide(el, st.nine.map(function (v) { return v * d; }), st.size[0] * d, st.size[1] * d);
    }
    function sendClip(el, st) {
      var d = st.meta ? st.meta.d : 1;
      sal.SAL_setElementClip.apply(root, [el].concat(st.clip.map(function (v) { return v * d; })));
    }
    function sendMask(el, st) {
      if (!st.mask || !sal.SAL_setMask) return;
      var args = st.mask.slice();
      var copy = cloneObj(args[1]);
      var k = scaleRatio(st);
      if (typeof copy.zoomX === "number") copy.zoomX *= k[0];
      if (typeof copy.zoomY === "number") copy.zoomY *= k[1];
      if (st.meta) {
        if (typeof copy.offsetX === "number") copy.offsetX += st.meta.at[0];
        if (typeof copy.offsetY === "number") copy.offsetY += st.meta.at[1];
      }
      args[1] = copy;
      return pass("SAL_setMask", [el].concat(args));
    }

    // 조각에 든 그림이 바뀔 때마다 불러요
    function metaOf(url) {
      return shapeMetaOfUrl(Array.isArray(url) ? url[0] || url[1] : url);
    }
    function mark(el, url) {
      var st = density.get(el);
      var meta = metaOf(url);
      if (!st || st.meta === meta) return;
      st.meta = meta;
      refit(el, st);
    }
    function refit(el, st) {
      var meta = st.meta;
      if (st.nine) sendNine(el, st);
      else if (st.size) {
        // 크기를 따로 받은 그림: 꼴 그림이면 배율로, 아니면 원래대로 크기로 맞춰요
        if (meta) sal.SAL_setElementSize(el, meta.w * meta.d, meta.h * meta.d);
        else sal.SAL_setElementSize(el, st.size[0], st.size[1]);
      }
      sendScale(el, st);
      sendPlace(el, st);
      if (st.clip) sendClip(el, st);
      if (st.font && sal.SAL_setTextFontSize) sal.SAL_setTextFontSize(el, st.font * (meta ? meta.d : 1));
      if (st.mask) sendMask(el, st);
    }

    ["SALSprite", "SALButton"].forEach(function (name) {
      var orig = root[name];
      if (typeof orig !== "function") return;
      root[name] = function (url) {
        var el = orig.apply(this, arguments);
        density.set(el, { meta: null, x: 0, y: 0, sx: 1, sy: 1, size: null, nine: null, clip: null, font: 0, mask: null });
        mark(el, url);
        return el;
      };
    });

    over("SAL_resetElement", function (st, a) {
      // 이미 읽어 둔 그림이면 엔진의 「다 읽었어요」 가 이 부름 안에서 바로 와요. 거기서 크기를 묻고 잘라 내니 새 그림을 먼저 알아 둬야 해요
      var before = st.meta;
      st.meta = metaOf(a[1]);
      var res = pass("SAL_resetElement", a);
      if (st.meta !== before) refit(a[0], st);
      return res;
    });
    over("SAL_setPosition", function (st, a) {
      st.x = Number(a[1]) || 0;
      st.y = Number(a[2]) || 0;
      return st.meta ? sendPlace(a[0], st) : pass("SAL_setPosition", a);
    });
    over("SAL_setElementScale", function (st, a) {
      st.sx = Number(a[1]);
      st.sy = Number(a[2]);
      return st.meta ? sendScale(a[0], st) : pass("SAL_setElementScale", a);
    });
    over("SAL_setElementSize", function (st, a) {
      st.size = [Number(a[1]), Number(a[2])];
      st.nine = null;
      if (!st.meta) return pass("SAL_setElementSize", a);
      var ret = sendScale(a[0], st);
      if (st.mask) sendMask(a[0], st);
      return ret;
    });
    over("SAL_ninePartDivide", function (st, a) {
      st.nine = Array.prototype.slice.call(a[1]);
      st.size = [Number(a[2]), Number(a[3])];
      if (!st.meta) return pass("SAL_ninePartDivide", a);
      sendNine(a[0], st);
      var ret = sendScale(a[0], st);
      if (st.mask) sendMask(a[0], st);
      return ret;
    });
    over("SAL_setElementClip", function (st, a) {
      st.clip = Array.prototype.slice.call(a, 1).map(function (v) { return Number(v) || 0; });
      return st.meta ? sendClip(a[0], st) : pass("SAL_setElementClip", a);
    });
    over("SAL_resetElementClip", function (st, a) {
      st.clip = null;
      return pass("SAL_resetElementClip", a);
    });
    over("SAL_setTextFontSize", function (st, a) {
      st.font = Number(a[1]) || 0;
      if (!st.meta) return pass("SAL_setTextFontSize", a);
      var b = Array.prototype.slice.call(a);
      b[1] = st.font * st.meta.d;
      return pass("SAL_setTextFontSize", b);
    });
    // 그림을 아직 못 읽었어도 크기를 알아요. 그래서 단추 자리 셈이 늦게 온 그림 때문에 흔들리지 않아요
    [["SAL_getElementWidth", 0, "w"], ["SAL_getElementHeight", 1, "h"]].forEach(function (g) {
      over(g[0], function (st, a) {
        if (!st.meta) return pass(g[0], a);
        return st.size ? st.size[g[1]] : st.meta[g[2]]; // 엔진은 잘라 둔 그림이라도 전체 크기로 답해요
      });
    });
    // 이야기가 색 효과를 걸 때 배율과 자리를 같이 넘겨요
    over("SAL_setMask", function (st, a) {
      var mat = a[2];
      if (!mat || typeof mat !== "object") {
        st.mask = null;
        return pass("SAL_setMask", a);
      }
      st.mask = [a[1], cloneObj(mat)].concat(Array.prototype.slice.call(a, 3));
      return st.meta ? sendMask(a[0], st) : pass("SAL_setMask", a);
    });

    // 움직임. 커지고 옮겨 가는 끝 값에도 배율과 옮길 만큼을 먹여요(묶음 · 차례 안쪽까지)
    if (typeof root.SALAction === "function" && denseSpecs) {
      sal.SALAction = root.SALAction;
      root.SALAction = function (spec) {
        var act = sal.SALAction.apply(this, arguments);
        if (spec && typeof spec === "object" && act && typeof act === "object") denseSpecs.set(act, spec);
        return act;
      };
      var follow = function (spec, st) { // 움직임이 끝난 뒤의 자리를 엔진 값으로 기억해요
        if (spec.type === "moveTo") { st.x = Number(spec.targetX); st.y = Number(spec.targetY); }
        if (spec.type === "zoomTo") { st.sx = Number(spec.targetX); st.sy = Number(spec.targetY); }
        (spec.actions || []).forEach(function (act) {
          var inner = denseSpecs.get(act);
          if (inner) follow(inner, st);
        });
      };
      var rebuilt = function (act, st) {
        var spec = denseSpecs.get(act);
        if (!spec) return act;
        var m = st.meta;
        var next = {};
        for (var k in spec) if (hasOwn(spec, k)) next[k] = spec[k];
        if (spec.type === "zoomTo") {
          next.targetX = spec.targetX * (st.size && !st.nine ? st.size[0] / m.w : 1) / m.d;
          next.targetY = spec.targetY * (st.size && !st.nine ? st.size[1] / m.h : 1) / m.d;
        } else if (spec.type === "moveTo") {
          next.targetX = Number(spec.targetX) + m.at[0];
          next.targetY = Number(spec.targetY) + m.at[1];
        } else if (Array.isArray(spec.actions)) {
          next.actions = spec.actions.map(function (inner) { return rebuilt(inner, st); });
        } else return act;
        return sal.SALAction.call(root, next);
      };
      over("SAL_runAction", function (st, a) {
        var spec = a[1] && typeof a[1] === "object" ? denseSpecs.get(a[1]) : null;
        if (!spec) return pass("SAL_runAction", a);
        follow(spec, st);
        if (!st.meta) return pass("SAL_runAction", a);
        var b = Array.prototype.slice.call(a);
        b[1] = rebuilt(a[1], st);
        return pass("SAL_runAction", b);
      });
    }
  })();
