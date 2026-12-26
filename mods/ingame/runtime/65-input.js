  // =========================================================================
  // 65. 설정 창의 키보드 · 패드 · 휠. 창이 열려 있는 동안에는 게임으로 넘기지 않아요
  //   창은 uiPanel = { act(할 일, 되풀이인지), device(기기), wheel(방향) } 을 걸어 두고, 닫을 때 null 로 돌려요
  //   할 일: up · down · left · right · ok · back · tabPrev · tabNext · pagePrev · pageNext · apply
  // =========================================================================
  var uiPanel = null;
  var uiTick = 0;
  onTick(function () { uiTick += 1; });

  // 엔진은 GLFW 키 번호를 줘요. 글자로 오는 기기도 있어서 둘 다 받아요
  var UI_KEYS = {
    256: "back", 257: "ok", 335: "ok", 32: "ok", 262: "right", 263: "left", 264: "down", 265: "up",
    258: "tabNext", 81: "tabPrev", 69: "tabNext", 266: "pagePrev", 267: "pageNext",
    q: "tabPrev", Q: "tabPrev", e: "tabNext", E: "tabNext",
    Escape: "back", Esc: "back", Enter: "ok", " ": "ok", Spacebar: "ok", ArrowRight: "right", ArrowLeft: "left",
    ArrowDown: "down", ArrowUp: "up", Tab: "tabNext", PageUp: "pagePrev", PageDown: "pageNext"
  };
  var UI_PAD = {
    A: "ok", B: "back", X: "apply", START: "apply", LEFT_BUMPER: "tabPrev", RIGHT_BUMPER: "tabNext",
    DPAD_UP: "up", DPAD_DOWN: "down", DPAD_LEFT: "left", DPAD_RIGHT: "right"
  };
  var UI_REPEAT = { up: true, down: true, left: true, right: true };
  var KEY_OPEN = { 77: true, m: true, M: true }; // 게임 설정 화면에서 창 열기. 엔진이 안 쓰는 키예요
  var PAD_OPEN = "RIGHT_BUMPER";
  var PAD_GAP = 10; // 매 장면 알려 주는 패드에서 이만큼 소식이 없으면 뗀 것으로 봐요
  var PAD_MIRROR_TICKS = 12; // 가상 패드와 실제 패드의 같은 선택이 조금씩 어긋나도 한 번이에요.
  var PAD_WAIT = 24;
  var PAD_EVERY = 7;

  function uiSettingsScene() {
    var scene = root.tv && root.tv.scene;
    return scene && scene._touqiModBtn && !scene._touqiModal ? scene : null;
  }

  function uiSend(name, repeat, device, batch, padIndex) {
    if (!uiPanel || !name || batch.acted || (repeat && !UI_REPEAT[name])) return;
    // 같은 묶음에 여러 선택이 들어와도 확인은 다음 누름에만 받아요.
    if (!UI_REPEAT[name]) batch.acted = true;
    if (device === "pad" && !UI_REPEAT[name]) {
      var last = uiPanel.lastPadChoice;
      if (last && last.index !== padIndex && last.name === name && uiTick - last.at <= PAD_MIRROR_TICKS) return;
      uiPanel.lastPadChoice = { name: name, index: padIndex, at: uiTick };
    }
    try {
      uiPanel.device(device);
      uiPanel.act(name, repeat);
    } catch (err) {
      if (hookErrors.length < 20) hookErrors.push("input: " + String((err && err.message) || err));
    }
  }

  // 키 하나. 게임으로 넘기지 않을 것이면 true.
  // 누름이 0 인지 1 인지 확인하지 못해서, 짝의 앞쪽을 누름으로 봐요. 창에서 누른 키는 뗄 때까지 우리가 받아요
  var uiKeyDown = Object.create(null);
  var pressCode = null;
  function uiKey(ev, batch) {
    var key = ev.key;
    var held = hasOwn(uiKeyDown, key) ? uiKeyDown[key] : null;
    if (ev.status === 2) {
      if (held && held.ours) uiSend(UI_KEYS[key], true, "key", batch);
      return Boolean(uiPanel || (held && held.ours));
    }
    var phase = ev.status === 0 || ev.status === 1;
    if (phase && held && held.status === ev.status) return Boolean(held.ours || uiPanel || batch.wasOpen);
    if (held && held.status !== ev.status) {
      delete uiKeyDown[key];
      if (phase && held.status === 1 - ev.status) pressCode = held.status;
      // 게임에서 누르던 키는 뗀 것도 게임이 알아야 해요(Z 넘기기). 창이 쓰는 키는 게임 화면을 닫을 수 있어 막아요
      return Boolean(held.ours || (uiPanel && hasOwn(UI_KEYS, key)));
    }
    if (phase && pressCode === 1 - ev.status) return Boolean(uiPanel || batch.wasOpen);
    var open = !batch.wasOpen && !uiPanel && hasOwn(KEY_OPEN, key) ? uiSettingsScene() : null;
    if (open) batch.acted = Boolean(openModModal(open));
    else if (uiPanel) uiSend(UI_KEYS[key], false, "key", batch);
    uiKeyDown[key] = { status: ev.status, ours: Boolean(uiPanel || batch.wasOpen) };
    return uiKeyDown[key].ours;
  }

  // 패드 하나. 바뀔 때만 알려 주는지 매 장면 알려 주는지 몰라서 둘 다 되게 해요. 게임에 넘길 것을 돌려줘요
  var uiPads = {};
  function uiPad(raw, index, batch) {
    var state = uiPads[index] || (uiPads[index] = {});
    var now = {};
    for (var name in raw) {
      if (hasOwn(raw, name) && typeof raw[name] === "boolean") now[name] = raw[name];
    }
    var hasStick = hasOwn(raw, "AXIS_LEFT_X") || hasOwn(raw, "AXIS_LEFT_Y");
    if (hasStick) {
      var ax = Number(raw.AXIS_LEFT_X) || 0;
      var ay = Number(raw.AXIS_LEFT_Y) || 0;
      var stick = Math.abs(ax) > Math.abs(ay) ? (ax > 0 ? "RIGHT" : "LEFT") : ay > 0 ? "DOWN" : "UP";
      var tilt = Math.max(Math.abs(ax), Math.abs(ay));
      ["UP", "DOWN", "LEFT", "RIGHT"].forEach(function (d) {
        var was = state["STICK_" + d] && state["STICK_" + d].on;
        now["STICK_" + d] = stick === d && tilt > (was ? 0.4 : 0.6);
      });
    }

    var pass = raw;
    var first = batch.wasOpen ? "B" : PAD_OPEN;
    var order = Object.keys(now).concat(Object.keys(state));
    if (now[first]) order.unshift(first);
    order.forEach(function (name, i, all) {
      if (all.indexOf(name) !== i) return;
      var axis = name.indexOf("STICK_") === 0;
      if (axis && !hasStick) return;
      var s = state[name] || (state[name] = { on: false, seen: 0, since: 0, fired: 0, ours: false, says: false });
      if (hasOwn(now, name) && !now[name] && (!axis || (s.on && tilt <= 0.4))) s.says = true;
      var on = Boolean(now[name]);
      var act = axis ? name.slice(6).toLowerCase() : hasOwn(UI_PAD, name) ? UI_PAD[name] : "";
      // 잠깐 빠진 프레임은 방향 이동에서만 새 누름으로 봐요. 선택·닫기는 손을 떼야 해요.
      var fresh = on && (!s.on || (UI_REPEAT[act] && !s.says && uiTick - s.seen > PAD_GAP));
      if (!on) {
        s.on = s.ours = false;
        return;
      }
      s.on = true;
      s.seen = uiTick;
      if (fresh) {
        s.since = s.fired = uiTick;
        var open = !batch.wasOpen && !uiPanel && name === PAD_OPEN ? uiSettingsScene() : null;
        s.ours = Boolean(uiPanel || batch.wasOpen);
        if (open) {
          s.ours = batch.acted = Boolean(openModModal(open));
          if (uiPanel) uiPanel.device("pad");
        } else uiSend(act, false, "pad", batch, index);
      } else if (s.ours && uiTick - s.since > PAD_WAIT && uiTick - s.fired > PAD_EVERY) {
        s.fired = uiTick;
        uiSend(act, true, "pad", batch, index);
      }
      if (!s.ours) return;
      if (pass === raw) pass = cloneObj(raw);
      if (axis) pass.AXIS_LEFT_X = pass.AXIS_LEFT_Y = 0; // 창에서 기울인 스틱은 놓을 때까지 우리 것이에요
      else pass[name] = false;
    });
    return pass;
  }

  function uiWheel(ev) {
    try {
      var e = typeof ev === "string" ? JSON.parse(ev) : ev;
      var turn = e && (Number(e.wheelDelta) || -Number(e.detail));
      if (uiPanel && turn) uiPanel.wheel(turn > 0 ? -1 : 1);
    } catch (_e) {}
  }

  if (typeof root.OnKeyDown === "function") {
    var uiOrigKeyDown = root.OnKeyDown;
    root.OnKeyDown = function (packet) {
      var rest = packet;
      try {
        var p = typeof packet === "string" ? JSON.parse(packet) : packet;
        var batch = { wasOpen: Boolean(uiPanel), acted: false };
        var next = null;
        if (p && Array.isArray(p.data)) {
          var keys = p.data.filter(function (ev) { return !(ev && uiKey(ev, batch)); });
          if (keys.length < p.data.length) {
            next = cloneObj(p);
            next.data = keys;
          }
        }
        if (p && Array.isArray(p.joysticks)) {
          var pads = p.joysticks.slice();
          // 여러 패드가 섞여도 떠 있는 창은 닫기를, 닫힌 창은 열기를 먼저 처리해요.
          var first = batch.wasOpen ? "B" : PAD_OPEN;
          var head = [], tail = [];
          pads.forEach(function (j, i) {
            if (j && typeof j === "object") (j[first] === true ? head : tail).push(i);
          });
          head.concat(tail).forEach(function (i) { pads[i] = uiPad(pads[i], i, batch); });
          if (batch.wasOpen || uiPanel || pads.some(function (j, i) { return j !== p.joysticks[i]; })) {
            next = next || cloneObj(p);
            next.joysticks = batch.wasOpen || uiPanel ? [] : pads;
          }
        }
        if (next) {
          if (!(next.data && next.data.length) && !(next.joysticks && next.joysticks.length)) return undefined;
          rest = typeof packet === "string" ? JSON.stringify(next) : next;
        }
      } catch (_e) {
        rest = packet;
      }
      if (rest === packet) return uiOrigKeyDown.apply(this, arguments);
      var args = Array.prototype.slice.call(arguments);
      args[0] = rest;
      return uiOrigKeyDown.apply(this, args);
    };
  }
