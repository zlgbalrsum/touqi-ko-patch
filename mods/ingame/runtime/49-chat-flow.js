  // =========================================================================
  // 49. 떠 있는 대화방 — 글꼴 · 굵기 · 자간 · 장평을 바꾸면 이미 온 말도 새 모양으로 다시 놓아요
  //   말풍선의 크기는 만들 때 글을 재서 정해요. 그래서 글자만 바꾸지 않고 방 안의 말풍선을 위에서부터 새로 만들어요.
  //   새로 만들어도 지난 대화에 또 적히거나 소리 · 나타나는 움직임이 다시 나오지 않아요. 보던 자리도 그대로예요
  // =========================================================================
  var CHAT_WAIT = 4; // 막대를 끄는 동안에는 기다렸다가, 값이 이만큼 가만히 있으면 한 번만 다시 놓아요
  var chatKey = "";
  var chatRest = 0;

  // 말풍선의 크기나 글자 모습이 달라지는 값만 모아요
  function chatLookKey(c) {
    if (c.paused) return "paused";
    var shape = shapeOf(c);
    return [faceIdOf(c), c.font, c.fontWeight, c.letterSpacing, c.textWide, c.sharpText, shape ? shape.id : ""].join();
  }

  // 글에 든 이름 · 숫자 변수는 온 순간의 값으로 굳혀요. 다시 만들 때 그 사이 바뀐 값이 들어가지 않아요
  function chatSaid(item) {
    var info = item.chatItem;
    if (!info || parseInt(info.type, 10) !== 1 || !root.utils) return null;
    return root.utils.madeString(root.utils.TextAnalysis(info.content), 0, 0, true);
  }

  // 엔진은 지난 대화에 적기 전에 빗금을 모두 지워서 6/17이 617이 돼요. 숫자 사이의 빗금만 되살려요
  function keepLogSlash(item) {
    var log = root.tv && root.tv.system && root.tv.system.replay && root.tv.system.replay.replay;
    var info = item.chatItem;
    if (!log || log.length < 3 || !info || !/\d ?[\\\/] ?\d/.test(String(info.content))) return;
    function strip(text) { return text.replace(/\//g, "").replace(/.\[([0-9]+,[0-9]+,[0-9]+)\]/g, ""); }
    function asLogged(text) { return root.utils.madeString(text, 0, 0, true); }
    var said = root.utils.madeString(info.content, 0);
    if (log[log.length - 2] !== asLogged(strip(said))) return;
    var mark = "\uE000";
    var kept = strip(said.replace(/(\d ?)\/(?= ?\d)/g, "$1" + mark));
    log[log.length - 2] = asLogged(kept).split(mark).join("/");
  }

  if (typeof root.CChatItem === "function") {
    var FrozenChatItem = root.CChatItem;
    root.CChatItem = function (info) {
      FrozenChatItem.apply(this, arguments);
      var item = this;
      var init = item.init;
      item._touqiLook = chatLookKey(cfg);
      if (typeof init !== "function") return;
      item.init = function () {
        item._touqiSource = info && info._touqiSource || info;
        try { item._touqiSaid = chatSaid(item); } catch (_e) { item._touqiSaid = null; }
        var high = init.apply(this, arguments);
        if (arguments[2] !== false) {
          try { keepLogSlash(item); } catch (err) {
            if (hookErrors.length < 20) hookErrors.push("chat log: " + err.message);
          }
        }
        return high;
      };
    };
    root.CChatItem.prototype = FrozenChatItem.prototype;
  }

  function relayChat(layer, key) {
    var view = layer.content;
    var old = layer.chatItemList;
    if (!old.length || old.every(function (item) { return item._touqiLook === key; })) return;
    var was = { height: layer.contentHeight, offset: view.currentOffsetY };
    var bottom = layer.scrollValue < layer.scrollFrames || view.height - was.height - was.offset >= -2;
    // 맨 아래를 보던 게 아니면 화면 맨 위에 걸린 말풍선을 붙잡아요
    var held = -1;
    var gap = 0;
    if (!bottom) old.some(function (item, i) {
      if (!item.info || item.info.viewport.Y + item.info.viewport.H + was.offset <= 0) return false;
      held = i;
      gap = item.info.viewport.Y + was.offset;
      return true;
    });
    var fresh = [];
    layer.contentHeight = 0;
    try {
      old.forEach(function (item) {
        var info = item._touqiSource || item.chatItem;
        if (item._touqiSaid != null) {
          var said = Object.create(info);
          said.content = item._touqiSaid;
          said._touqiSource = info;
          info = said;
        }
        var next = new root.CChatItem(info);
        fresh.push(next);
        layer.contentHeight += next.init(layer.contentHeight, view, false);
      });
    } catch (err) {
      fresh.forEach(function (item) { dropBubble(view, item); });
      layer.contentHeight = was.height;
      old.forEach(function (item) { item._touqiLook = key; }); // 같은 값으로는 다시 해 보지 않아요
      throw err;
    }
    layer.chatItemList = fresh;
    old.forEach(function (item) { dropBubble(view, item); });
    view.currentHeight = layer.contentHeight;
    layer.scrollValue = layer.scrollFrames;
    var to = bottom ? view.height - layer.contentHeight : held < 0 ? was.offset : gap - fresh[held].info.viewport.Y;
    view.touchScrollBar(0, to - view.currentOffsetY);
  }

  function dropBubble(view, item) {
    if (item.bubbleViewport && view.childList.indexOf(item.bubbleViewport) >= 0) view.removeChild(item.bubbleViewport);
    try { item.dispose(); } catch (_e) {}
  }

  onTick(function (c) {
    var pics = root.tv && root.tv.canvas && root.tv.canvas.GamePictrue;
    if (!pics) return;
    var key = chatLookKey(c);
    if (key !== chatKey) {
      chatKey = key;
      chatRest = CHAT_WAIT;
    }
    if (!chatRest || --chatRest) return;
    for (var k in pics) {
      var layer = hasOwn(pics, k) ? pics[k] : null;
      if (!layer || !Array.isArray(layer.chatItemList) || !layer.content || !layer.element) continue;
      try { relayChat(layer, key); } catch (err) { // 한 방이 고장 나도 다른 방은 바꿔요
        if (hookErrors.length < 20) hookErrors.push("chat: " + err.message);
      }
    }
  });
