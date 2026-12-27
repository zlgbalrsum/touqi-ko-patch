  // =========================================================================
  // 30. 활성 `OBitmap` / `ONButton` / `CMessage` 실시간 갱신 훅
  // =========================================================================
  var activeMessages = [];

  // 장면이 닫히면 껍데기만 남거나 내부 요소를 읽을 때 예외가 날 수 있어요.
  function isLiveNode(node) {
    try {
      if (!node || node.disposed) return false;
      var el = node.element;
      return !el || !el.disposed;
    } catch (_e) { return false; }
  }

  function isLiveMessage(msg) {
    try {
      if (!isLiveNode(msg)) return false;
      var view = msg.view;
      return view === undefined || isLiveNode(view);
    } catch (_e) { return false; }
  }

  function trackActiveMessage(msg) {
    if (!isLiveMessage(msg)) return;
    if (activeMessages.indexOf(msg) === -1) {
      activeMessages.push(msg);
      if (activeMessages.length > 16) {
        activeMessages.shift();
      }
    }
  }

  function reloadBitmapInstance(bmp) {
    try {
      if (!isLiveNode(bmp) || !bmp.element) return false;
      var logical = bmp._touqiLogicalUrl || bmp.url;
      if (!logical || typeof logical !== "string") return false;
      if (logical.toLowerCase().indexOf("graphics/") === -1) return false;
      if (typeof root.fileListFatoObj !== "function") return false;

      var nextObj = root.fileListFatoObj(logical);
      var nextImgUrl = nextObj && typeof nextObj.url === "function" ? nextObj.url() : "";
      if (nextImgUrl && nextImgUrl !== bmp.imageUrl && typeof root.SAL_resetElement === "function") {
        // 그림을 읽는 중 바로 불린 크기 계산에도 새 주소가 보여야 해요.
        var beforeObj = bmp.pathObj, beforeUrl = bmp.imageUrl, applied = false;
        bmp.pathObj = nextObj;
        bmp.imageUrl = nextImgUrl;
        try {
          applied = root.SAL_resetElement(bmp.element, nextImgUrl) !== false;
        } finally {
          // 실패했으면 다음번에 다시 시도해요. 그새 다른 그림을 골랐다면 그대로 둬요.
          if (!applied && bmp.pathObj === nextObj && bmp.imageUrl === nextImgUrl) {
            bmp.pathObj = beforeObj;
            bmp.imageUrl = beforeUrl;
          }
        }
        return applied;
      }
    } catch (_e) {}
    return false;
  }

  function reloadButtonInstance(btn) {
    try {
      if (!isLiveNode(btn) || typeof btn.setInfo !== "function") return false;
      if (!btn._touqiUpLogical && !btn._touqiDownLogical) return false;
      btn.setInfo(btn._touqiUpLogical || "", btn._touqiDownLogical || "", btn._touqiBtnText);
      return true;
    } catch (_e) {}
    return false;
  }

  if (typeof root.OBitmap === "function") {
    var OrigOBitmap = root.OBitmap;
    var WrappedOBitmap = function (t, e, i) {
      OrigOBitmap.apply(this, arguments);
      try {
        this._touqiLogicalUrl = typeof t === "string" ? t : "";
        var origSetUrl = this.setUrl;
        if (typeof origSetUrl === "function") {
          this.setUrl = function (nextUrl) {
            this._touqiLogicalUrl = typeof nextUrl === "string" ? nextUrl : "";
            return origSetUrl.apply(this, arguments);
          };
        }
        this._touqiReload = function () {
          return reloadBitmapInstance(this);
        };
      } catch (_e) {}
    };
    WrappedOBitmap.prototype = OrigOBitmap.prototype;
    root.OBitmap = WrappedOBitmap;
  }

  if (typeof root.ONButton === "function") {
    var OrigONButton = root.ONButton;
    var WrappedONButton = function (t, e, i, s, a) {
      OrigONButton.apply(this, arguments);
      try {
        this._touqiUpLogical = typeof t === "string" ? t : "";
        this._touqiDownLogical = typeof e === "string" ? e : "";
        this._touqiBtnText = i;
        var origSetInfo = this.setInfo;
        if (typeof origSetInfo === "function") {
          this.setInfo = function (u, d, txt) {
            this._touqiUpLogical = typeof u === "string" ? u : "";
            this._touqiDownLogical = typeof d === "string" ? d : "";
            this._touqiBtnText = txt;
            return origSetInfo.apply(this, arguments);
          };
        }
        this._touqiReload = function () {
          return reloadButtonInstance(this);
        };
      } catch (_e) {}
    };
    WrappedONButton.prototype = OrigONButton.prototype;
    root.ONButton = WrappedONButton;
  }

  // 막대 그림(설정 화면의 음량 점 등)은 OBitmap 을 안 쓰고 엔진이 그림 조각을 바로 만들어요. 만들 때 조각을 적어 뒀다가 새 주소를 넣어요
  function reloadScrollBarInstance(bar) {
    var changed = false;
    try {
      if (!isLiveNode(bar) || !Array.isArray(bar._touqiParts)) return false;
      bar._touqiParts.forEach(function (part) {
        try {
          if (!part || !isLiveNode(part.el)) return;
          var next = root.fileListFato(part.logical);
          if (!next || next === part.url) return;
          if (root.SAL_resetElement(part.el, next) === false) return;
          part.url = next;
          changed = true;
        } catch (_e) {} // 이 조각만 다음 갱신 때 다시 시도해요.
      });
      if (changed) bar._touqiClipPending = true;
      if (bar._touqiClipPending && typeof bar.moveBar === "function") {
        // 엔진은 값이 같으면 자르기를 건너뛰어요. 실패해도 임시 값을 남기지 않아요.
        var value = bar.value;
        try {
          bar.value = value ? 0 : bar.max;
          bar.moveBar();
        } finally {
          bar.value = value;
          bar.moveBar();
        }
        bar._touqiClipPending = false;
      }
    } catch (_e) {}
    return changed;
  }

  if (typeof root.OScrollBar === "function" && typeof root.SAL_resetElement === "function") {
    var OrigOScrollBar = root.OScrollBar;
    var WrappedOScrollBar = function (o) {
      var seen = [];
      var reset = root.SAL_resetElement;
      root.SAL_resetElement = function (el, url) {
        seen.push({ el: el, url: url });
        return reset.apply(this, arguments);
      };
      try {
        OrigOScrollBar.apply(this, arguments);
      } finally {
        root.SAL_resetElement = reset;
      }
      if (!o || o.type !== 1) return;
      var urls = [o.bg, o.cover].filter(function (u) { return /graphics\//i.test(u || ""); })
        .map(function (u) { return { logical: u, url: root.fileListFato(u) }; });
      this._touqiParts = seen.map(function (s) {
        for (var i = 0; i < urls.length; i++) if (urls[i].url === s.url) return { el: s.el, url: s.url, logical: urls[i].logical };
        return null;
      }).filter(Boolean);
      this._touqiReload = function () {
        return reloadScrollBarInstance(this);
      };
    };
    WrappedOScrollBar.prototype = OrigOScrollBar.prototype;
    root.OScrollBar = WrappedOScrollBar;
  }

  // 쪽지 말풍선. 아홉 조각으로 늘린 그림이라 엔진 함수로 다시 입혀야 크기가 안 깨져요
  var chatItems = [];

  function isLiveBubble(item) {
    try { return isLiveNode(item) && isLiveNode(item.bubbleViewport); }
    catch (_e) { return false; }
  }

  // 말풍선 크기는 만들 때 정해져요. 엔진의 setColor 는 글을 새로 놓아서 그 사이 장평 · 자간이 바뀌었으면 글이 잘려요. 놓인 글자의 색만 바꿔요
  function recolorBubble(text, color) {
    if (!Array.isArray(text.childList) || !text.childList.length) return text.setColor(color);
    text.currentColor = color;
    text.childList.forEach(function (ch) { ch.setColor(color); });
  }

  function refreshChatItems() {
    chatItems = chatItems.filter(isLiveBubble);
    chatItems.forEach(function (item) {
      // 엔진의 setUrl 은 같은 주소면 아무것도 안 해요. 새 그림을 먼저 올리고 늘려요
      try {
        if (item.image && reloadBitmapInstance(item.image) && item.info && item.info.content) item.setContentBg();
        if (item.text) recolorBubble(item.text, item.getContentColor());
      } catch (_e) {}
    });
  }

  if (typeof root.CChatItem === "function") {
    var OrigCChatItem = root.CChatItem;
    var WrappedCChatItem = function () {
      OrigCChatItem.apply(this, arguments);
      chatItems = chatItems.filter(isLiveBubble);
      chatItems.push(this);
    };
    WrappedCChatItem.prototype = OrigCChatItem.prototype;
    root.CChatItem = WrappedCChatItem;
  }

  // 화면에 늘 떠 있는 항목(쪽지의 쪽 번호 · 이름 등). 엔진이 자식 목록에 안 적어서 여기서 모아요
  var floatInk = false; // 지금 칠하는 글자가 떠 있는 항목의 글인지. 56-skin-text.js 가 검은 글자를 살릴지 정해요

  function paintingFloat(fn) {
    var before = floatInk;
    floatInk = true;
    try {
      return fn();
    } finally {
      floatInk = before;
    }
  }

  function refreshFloatItems(box) {
    var items;
    try { items = isLiveNode(box) && box._touqiItems && box._touqiItems(); }
    catch (_e) { return; }
    if (!Array.isArray(items)) return;
    items.forEach(function (item) {
      try { // 하나가 이미 버려진 것이어도 나머지는 칠해요
        if (!isLiveNode(item)) return;
        if (typeof item._touqiReload === "function") item._touqiReload();
        else if (item.url) reloadBitmapInstance(item);
        else if (item.tag && item.tag.color && typeof item.setColor === "function") paintingFloat(function () { item.setColor(item.tag.color); });
      } catch (_e) {}
    });
  }

  if (typeof root.SFloatButton === "function" && typeof root.SAL_setElementIndex === "function") {
    var OrigSFloatButton = root.SFloatButton;
    var WrappedSFloatButton = function () {
      var self = this;
      var args = arguments;
      var items = [];
      var setIndex = null;
      function note(node) {
        items = items.filter(function (n) { return n !== node && isLiveNode(n) && n.element; });
        if (isLiveNode(node) && node.element) items.push(node);
        dressFloat(node);
      }
      // 엔진은 생성자 안에서 항목까지 다 만들어요. 자식을 올리는 함수가 붙는 순간 감싸요
      Object.defineProperty(self, "setChildIndex", {
        configurable: true, enumerable: true,
        get: function () { return setIndex; },
        set: function (fn) {
          setIndex = function (node) {
            note(node);
            return fn.apply(this, arguments);
          };
        }
      });
      paintingFloat(function () { OrigSFloatButton.apply(self, args); });
      ["init", "updateControl", "loadData", "showButtonByIndex"].forEach(function (name) {
        var orig = self[name];
        if (typeof orig !== "function") return;
        self[name] = function () {
          var me = this;
          var a = arguments;
          return paintingFloat(function () { return orig.apply(me, a); });
        };
      });
      self._touqiItems = function () { return items; };
    };
    WrappedSFloatButton.prototype = OrigSFloatButton.prototype;
    root.SFloatButton = WrappedSFloatButton;
  }

  // 움직이는 그림(눈알 등)은 만들 때 장면마다의 그림 주소를 굳혀요. 그중 모드가 바꾸는 것만 모아 지금 모습을 적어요
  function animationLook(data) {
    var idx = getModIndex();
    var seen = {};
    ((data && data.picList) || []).forEach(function (p) {
      var norm = normLogicalPath("graphics/oafs/" + p);
      if ((idx.eyes && idx.eyes[norm]) || (idx.skin && idx.skin[norm])) seen[norm] = resolveModPath(norm);
    });
    return JSON.stringify(seen);
  }

  // 스킨이 바뀌었으면 떠 있는 움직이는 그림도 새 주소로 다시 만들어요. 모습이 그대로면 손대지 않아요
  function reloadAnimationInstance(ani) {
    try {
      var data = ani._touqiAniData;
      if (!data || !ani.element || !Array.isArray(ani.animationList)) return false;
      var look = animationLook(data);
      if (look === ani._touqiAniLook) return false;
      var made = ani.animationList.map(function (_item, i) {
        var type = ani.typeList[i];
        var frames = data.getActionData(ani.actionList[i]);
        if (type === 0 && frames && frames.length > 1) return null; // 한 번짜리는 다시 만들면 처음부터 또 재생돼요
        return root.SALAnimation(JSON.stringify({ width: data.MaxWidth, height: data.MaxHeight, loop: type === 2 ? 1 : type, frames: frames }));
      });
      ani._touqiAniLook = look;
      made.forEach(function (el, i) {
        if (!el) return;
        var item = ani.animationList[i];
        root.SAL_setElementIndex(ani.element, el, ani.actionList[i]);
        root.SAL_destroyElement(item.animation);
        item.animation = el;
      });
      ani.pauseFollowNameAnimation(ani.followName);
      if (cfg.reduceMotion) fxPlayLoops(ani, false);
      return true;
    } catch (_e) {}
    return false;
  }

  if (typeof root.CAnimation === "function" && typeof root.SALAnimation === "function") {
    var OrigCAnimation = root.CAnimation;
    var WrappedCAnimation = function () {
      OrigCAnimation.apply(this, arguments);
      var origBuild = this.buildAnimation;
      if (typeof origBuild !== "function") return;
      this.buildAnimation = function (data) {
        var res = origBuild.apply(this, arguments);
        try {
          this._touqiAniData = data;
          this._touqiAniLook = animationLook(data);
        } catch (_e) {}
        return res;
      };
      this._touqiReload = function () {
        return reloadAnimationInstance(this);
      };
    };
    WrappedCAnimation.prototype = OrigCAnimation.prototype;
    root.CAnimation = WrappedCAnimation;
  }
