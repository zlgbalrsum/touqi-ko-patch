  // =========================================================================
  // 79. 「두칠 테마 스킨」의 화면이 열리는 움직임 — 조각이 어긋나게 떨어지고, 별이 나타나고, 띠가 내려와요(메뉴 · 설정 · 이어보기)
  //   바탕 그림에는 별과 조각이 다 그려져 있어요. 떨어지는 동안만 빈 바탕(-bare)과 낱장으로 바꿔 놓고, 끝난 모습은 바탕 그림과 똑같아요.
  //   움직이는 동안에도 단추는 바로 눌려요. 「움직임 줄이기」 면 아무것도 안 움직여요. 두 번째 열 때부터는 짧아요
  // =========================================================================
  var DROP_CUTS = [0, 90, 180, 270, 360]; // 조각마다 늦게 출발하는 만큼(ms)
  var dropSeen = {};
  var dropTimers = []; // { at: 때, run }
  var dropped = null; // 지금 화면에 얹은 것 { page, path, pics }

  function dropLater(ms, run) {
    dropTimers.push({ at: Date.now() + ms, run: run });
  }

  // 빠르게 왔다가 부드럽게 앉아요. 엔진의 움직임은 고르기만 해서 두 토막으로 나눠요
  function dropMove(pic, x, y, ms, up) {
    pic.setPosition(x, y - up);
    pic.moveTo(x, y - up * 0.18, ms * 0.6, function () {
      if (isLiveNode(pic)) pic.moveTo(x, y, ms * 0.4);
    });
  }

  function dropClear() {
    var was = dropped;
    dropped = null;
    dropTimers = [];
    if (!was || !isLiveNode(was.page) || !was.page.parent) return;
    was.pics.forEach(function (pic) { if (isLiveNode(pic) && pic.parent) pic.parent.removeChild(pic); });
  }

  // box = 화면 · page = 바탕 그림 · name = menu · setting · ask · buttons = 위에서 내려올 단추
  function dropIn(box, page, name, buttons) {
    if (cfg.reduceMotion || !box || !page || typeof page.moveTo !== "function") return;
    var bare = stripArt(cfg, name + "-bare");
    var pieces = ["star", "cut-1", "cut-2", "cut-3", "cut-4", "cut-5"].map(function (end) { return stripArt(cfg, name + "-" + end); });
    if (!bare || !pieces.every(Boolean)) return;
    var front = stripArt(cfg, name + "-front");
    var k = dropSeen[name] ? 0.45 : 1;
    dropSeen[name] = true;
    var pics = pieces.concat(front || []).map(function (art) { return stripPicture(art, 0, 0); });
    root.SAL_resetElement(page.element, bare.path); // 이름(url)은 그대로 둬야 엔진이 다시 그릴 때 원래 바탕으로 돌아와요
    var next = box.childList[box.childList.indexOf(page) + 1];
    if (next) slipUnder(box, pics, next);
    else pics.forEach(function (pic) { box.addChild(pic); });
    dropped = { page: page, pics: pics };
    pics.forEach(function (pic, i) {
      if (typeof pic.setMouseEnable === "function") pic.setMouseEnable(false);
      pic.setAlpha(0);
      var cut = i >= 1 && i <= 5;
      if (cut) pic.setPosition(0, -22);
      dropLater((cut ? DROP_CUTS[i - 1] * 0.5 : i ? 260 : 200) * k, function () {
        if (!isLiveNode(pic)) return;
        pic.fadeTo(1, (cut ? 160 : 260) * k);
        if (cut) dropMove(pic, 0, 0, 300 * k, 22);
      });
    });
    (buttons || []).forEach(function (btn, i) {
      var y = btn.y;
      dropMove(btn, btn.x, y, (170 + 24 * i) * k + 40, btn._touqiHang ? 200 : 26);
    });
  }

  onTick(function () {
    if (dropTimers.length) {
      var now = Date.now();
      var due = dropTimers.filter(function (t) { return t.at <= now; });
      dropTimers = dropTimers.filter(function (t) { return t.at > now; });
      due.forEach(function (t) { t.run(); });
    }
    var scene = root.tv && root.tv.scene;
    if (!scene || scene._touqiDrop || !stripsOn(cfg)) return;
    var box = scene.mask || scene.container;
    if (!box || !Array.isArray(box.childList) || !box.childList.length) return;
    var name = "";
    var page = box.childList.filter(function (n) {
      var url = n && typeof n.url === "string" ? n.url : "";
      if (/\/菜单\.png$/.test(url)) name = "menu";
      else if (/\/设置\.png$/.test(url)) name = "setting";
      else return false;
      return n.visible !== false;
    })[0];
    if (!page) return;
    scene._touqiDrop = true;
    dropIn(box, page, name, box.childList.filter(function (n) {
      var from = n && String(n.upBtn || "");
      if (!/\/(?:menu-[1-9]|setting-(?:back|title))[^\/]*$/.test(from) || n.visible === false) return false;
      n._touqiHang = !/\/menu-[1-4]\b/.test(from); // 띠는 위 끝에서, 쪽지는 살짝만
      return true;
    }));
  });

  onApply(function (c) { if (!stripsOn(c) || c.reduceMotion) dropClear(); });
