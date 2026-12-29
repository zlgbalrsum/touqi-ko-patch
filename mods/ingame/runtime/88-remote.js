// 88. 사용자가 양쪽 창에서 고른 동안만 같은 PC의 모드 설정을 이어요.
  // 게임은 127.0.0.1에만 묻고, 고정 선택지 이외의 값·이름·저장 자료는 보내지 않아요.
  var liveService = "http://127.0.0.1:28768/touqi-live/v1/";
  var pcLink = null;
  var pcNotice = "";

  function pcUpdate(note) {
    pcNotice = note;
    if (activeModModal && activeModModal._touqiRemoteChanged) activeModModal._touqiRemoteChanged();
  }

  function pcStatus() {
    // Recompute transient blockers when a delayed settings read redraws the dialog.
    var blocked = readingSettings ? "이전 설정을 읽고 있어요. 잠시 뒤 연결해 주세요" :
      settingsReadFailed ? "설정으로 돌아가 적용을 눌러 이전 설정을 다시 읽어 주세요" :
      safeMode ? "설정으로 돌아가 적용을 눌러 보호를 해제해 주세요" : "";
    return { phase: pcLink ? pcLink.phase : "off", label: pcLink ? pcLink.session.slice(-6) : "", note: !pcLink && blocked || pcNotice };
  }

  function pcStop(note, quiet) {
    var link = pcLink;
    pcLink = null; // 늦게 온 답을 무효로 만든 뒤에만 이전 화면으로 돌려요.
    restoreSettings("pc");
    pcUpdate(note || "연결을 끊었어요");
    if (!quiet && link && link.server) {
      try {
        root.SAL_request(liveService + "bye?session=" + link.session + "&server=" + link.server, "get", "arraybuffer", function () {});
      } catch (_ignore) {}
    }
  }

  function pcStart() {
    if (pcLink) return false;
    if (safeMode || readingSettings || settingsReadFailed) {
      pcUpdate("");
      return false;
    }
    if (typeof root.SAL_request !== "function") {
      pcUpdate("이 환경에서 PC 설정 창을 찾을 수 없어요");
      return false;
    }
    // 창을 구별할 공개 번호예요. 권한은 양쪽 창의 직접 확인으로 받아요.
    var session = "";
    for (var i = 0; i < 24; i++) session += Math.floor(Math.random() * 16).toString(16);
    pcLink = { phase: "waiting", session: session, server: "", last: 0, lastResult: "", request: 0,
      deadline: Date.now() + 45000, next: 0, waiting: false, staleAt: 0, draft: null,
      serial: 0, force: true, activeUntil: 0, checkAt: 0 };
    pcUpdate("PC에 같은 번호가 보이면 연결을 허용해 주세요");
    return true;
  }

  function pcConfirm() {
    if (!pcLink || pcLink.phase !== "confirm" || pcLink.deadline <= Date.now()) return false;
    pcLink.phase = "online";
    pcLink.deadline = Date.now() + 5000;
    pcLink.next = 0;
    pcUpdate("연결했어요. 이 창을 닫으면 PC에서 조절할 수 있어요");
    return true;
  }

  function pcReply(buf) {
    var text = "";
    if (typeof buf === "string") text = buf;
    else {
      if (!buf || !(buf.byteLength > 0 && buf.byteLength <= 16384)) return null;
      var raw = new Uint8Array(buf);
      for (var i = 0; i < raw.length; i++) text += String.fromCharCode(raw[i]);
    }
    if (text.length > 16384 || !/^[\x09\x0a\x0d\x20-\x7e]+$/.test(text)) return null;
    return JSON.parse(text);
  }

  function pcView() {
    return safeMode || readingSettings || settingsReadFailed || savedCfg.paused ? "protected" :
      activeModModal ? "editing" : liveOwner === "pc" ? "preview" : "ready";
  }

  function pcState(link) {
    var values = {}, available = [], choices = {};
    var source = link.draft && liveOwner === "pc" ? link.draft : savedCfg;
    OPTIONS.forEach(function (opt) {
      var k = opt.key;
      values[k] = source[k];
      if (k === "theme" || k === "paused" || opt.ready === false || opt.apply === "restart" || !hasAsset(opt.needs)) return;
      if (opt.type === "choice") {
        var allowed = visibleValues(opt).filter(function (v) { return valueReady(opt, v); });
        if (!allowed.length) return;
        choices[k] = allowed.map(function (v) { return v.value; });
      }
      available.push(k);
    });
    return { revision: liveRevision, view: pcView(), values: values, available: available, choices: choices };
  }

  // 차례·편집 상태가 같으면 창 번호와 일련번호만 확인해요. 선택지는 원래 목록 인덱스로 표시해요.
  function pcQuery(link, now) {
    var ping = "&n=" + (++link.serial);
    if (!link.force && now < link.checkAt && liveRevision === link.revision && link.view === pcView() &&
        link.written === savedCfg && link.sentDraft === link.draft) return ping;
    var state = pcState(link);
    var available = Object.keys(state.values).sort().map(function (key) {
      if (state.available.indexOf(key) < 0) return 0;
      if (!hasOwn(state.choices, key)) return 1;
      return OPTION_BY_KEY[key].values.reduce(function (mask, v, i) {
        return state.choices[key].indexOf(v.value) < 0 ? mask : mask + Math.pow(2, i);
      }, 0);
    });
    var wire = JSON.stringify([state.revision, state.view, state.values, available]);
    link.checkAt = now + 3000;
    link.view = state.view;
    link.revision = liveRevision;
    link.written = savedCfg;
    link.sentDraft = link.draft;
    if (!link.force && wire === link.wire) return ping;
    link.force = false;
    link.wire = wire;
    return "&compact=" + encodeURIComponent(wire) + ping;
  }

  function pcAction(link, packet) {
    if (packet.action === "disconnect") return "ok";
    var status = pcState(link);
    if (status.view === "protected" || status.view === "editing" || livePhase) return "busy";
    if (packet.revision !== liveRevision) return "stale";
    if (packet.action === "cancel") {
      link.draft = null;
      restoreSettings("pc");
      return "ok";
    }
    if (packet.action !== "preview" && packet.action !== "commit") return "invalid";
    var patch = packet.patch;
    if (!patch || typeof patch !== "object" || Array.isArray(patch)) return "invalid";
    var keys = Object.keys(patch);
    if (!keys.length || !keys.every(function (key) {
      if (status.available.indexOf(key) < 0) return false;
      var opt = OPTION_BY_KEY[key], val = patch[key];
      if (val === null || coerceValue(opt, val) !== val) return false;
      return !hasOwn(status.choices, key) || status.choices[key].indexOf(val) >= 0;
    })) return "invalid";
    var next = copyCfg(savedCfg);
    keys.forEach(function (key) { next[key] = patch[key]; });
    if (hasOwn(patch, "shape")) linkSkin(next, true);
    next = normalizeCfg(next);
    if (packet.action === "preview") {
      if (!previewSettings(next, "pc")) {
        restoreSettings("pc");
        link.draft = null;
        return "failed";
      }
      link.draft = next;
    } else {
      if (!saveLiveSettings(next, "pc")) return "failed";
      link.draft = null;
    }
    return "ok";
  }

  function pcAsk(link, path, done) {
    var request = ++link.request;
    link.waiting = true;
    link.staleAt = Date.now() + 4000;
    try {
      root.SAL_request(liveService + path, "get", "arraybuffer", function (status, bytes) {
        if (link !== pcLink || request !== link.request || !link.waiting) return;
        link.waiting = false;
        if (Date.now() >= link.deadline) return pcStop("연결 시간이 지나 미리보기를 취소했어요", true);
        if (status !== 200) return pcStop("PC에서 게임에 바로 적용을 열고 다시 연결해 주세요", true);
        try {
          var reply = pcReply(bytes);
          if (!reply || reply.v !== 1 || reply.session !== link.session ||
              typeof reply.server !== "string" || !/^[0-9a-f]{24}$/.test(reply.server) ||
              link.server && link.server !== reply.server) return pcStop("연결한 창이 달라져서 중단했어요", true);
          link.server = reply.server;
          done(reply);
        } catch (_err) { pcStop("연결 응답을 확인하지 못해 중단했어요", true); }
      });
    } catch (_err) { pcStop("PC 설정 창에 연결하지 못했어요", true); }
  }

  function pcPoll() {
    var link = pcLink;
    if (!link) return;
    var now = Date.now();
    if (now >= link.deadline) return pcStop("시간이 지나 연결을 종료했어요", true);
    if (link.waiting) {
      if (now >= link.staleAt) pcStop("응답이 없어 연결을 종료했어요", true);
      return;
    }
    if (link.phase === "confirm" || now < link.next) return;
    if (link.phase === "waiting") {
      link.next = now + 800;
      // 엔진이 같은 주소의 첫 답을 다시 줄 수 있어, 물을 때마다 번호를 바꿔요.
      return pcAsk(link, "hello?session=" + link.session + "&n=" + (++link.serial), function (packet) {
        if (packet.approved !== true) return;
        link.phase = "confirm";
        link.deadline = Date.now() + 40000;
        pcUpdate("PC와 같은 번호일 때만 연결 확인을 눌러 주세요");
      });
    }
    link.next = now + (now < link.activeUntil ? 120 : 350);
    var suffix = "?session=" + link.session + "&server=" + link.server;
    pcAsk(link, "poll" + suffix + pcQuery(link, now), function (packet) {
      link.deadline = Date.now() + 5000;
      var id = packet.id;
      if (id === 0) return;
      if (typeof id !== "number" || id < 1 || id > 2147483647 || id % 1 !== 0) return pcStop("잘못된 변경 요청이에요", true);
      var result;
      if (id <= link.last) result = id === link.last ? link.lastResult : "stale";
      else {
        result = pcAction(link, packet);
        link.last = id;
        link.lastResult = result;
      }
      pcAsk(link, "ack" + suffix + "&id=" + id + "&result=" + result, function () {
        link.force = true;
        link.activeUntil = Date.now() + 1200;
        link.next = 0;
        if (packet.action === "disconnect") pcStop("PC에서 연결을 종료했어요", true);
      });
    });
  }

  onTick(pcPoll);
