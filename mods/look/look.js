// 두칠 화면의 공용 동작 — 색 · 낮밤 고르기, 설명 풍선, 우리 확인 창. 모드 창과 컴패니언이 함께 써요.
"use strict";
const Look = (() => {
  const data = "__LOOK_DATA__";
  const root = document.documentElement, dark = matchMedia("(prefers-color-scheme: dark)"), calm = matchMedia("(prefers-reduced-motion: reduce)");
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];

  // 아이콘: 이름만 받아요. 모르는 이름이면 빈 그림이에요
  function icon(name, cls = "") {
    const box = document.createElement("template");
    box.innerHTML = `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${Object.hasOwn(data.icons, name) ? data.icons[name] : ""}</svg>`;
    return box.content.firstChild;
  }
  // 이름표가 붙은 단추 · 글자 앞에 아이콘을 넣어요. 글은 늘 글자로만 넣어서 안전해요
  function label(node, name, text, cls = "s") {
    node.replaceChildren(icon(name, cls));
    if (text) node.append(text);
    return node;
  }
  // ── 아이콘 움직임 ── 누르면 그 단추가 하는 일을 한 번(go), 마우스를 올리면 살짝(peek). 꼴과 길이는 icons.css 에 있어요
  const resting = new WeakMap();
  function stir(svg, how = "go") {
    if (!svg || calm.matches || (how === "peek" && svg.matches(".go,.lit"))) return;
    svg.classList.remove("go", "peek", "lit");
    svg.getBoundingClientRect();   // 도는 중에 또 눌러도 처음부터 다시 돌아요
    svg.classList.add(how);
    clearTimeout(resting.get(svg));
    resting.set(svg, setTimeout(() => svg.classList.remove(how), 960));   // 가장 긴 움직임 900ms 뒤에 표시를 걷어요
  }
  function stirIn(target, how) {
    const b = target.closest?.("button,a[href],summary");
    if (!b || b.disabled) return;
    let all = $$("svg.ic", b);
    if (!all.length) all = $$(":scope > svg.ic", b.closest(".row,.notice") || b);   // 글자만 있는 단추는 그 줄의 아이콘이 움직여요
    for (const svg of all.slice(0, 4)) stir(svg, how);
  }
  document.addEventListener("pointerdown", e => { if (!e.button) stirIn(e.target); });
  document.addEventListener("keydown", e => { if (!e.repeat && !e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey && (e.key === "Enter" || (e.key === " " && !e.target.closest?.("a[href]")))) stirIn(e.target); });
  document.addEventListener("pointerover", e => {
    if (e.pointerType !== "mouse" || e.buttons) return;
    const b = e.target.closest?.("button,a[href],summary");
    if (b && !b.contains(e.relatedTarget)) stirIn(b, "peek");
  });

  function make(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // 소리는 설정 창과 컴패니언만 공유해요. 게임과 음악 재생기의 음량은 건드리지 않아요.
  let look = { hue: root.dataset.hue, tone: root.dataset.toneSet || "auto", buttonSound: root.dataset.buttonSound };
  const samples = new Map(), voices = new Set();
  let context, quiet = 0, refresh, pendingSound = root.dataset.soundPending || null;
  let soundRevision = root.dataset.soundRevision, soundPick = 0, cancelledThrough = 0;
  // 창을 열 때는 파일만 받아요. 소리 장치는 실제로 누른 순간에만 열어요.
  function preload() {
    if (look.buttonSound !== "on" || !window.AudioContext) return;
    for (const [name, url] of Object.entries(data.sounds || {})) {
      if (samples.has(name)) continue;
      const bytes = fetch(url, { signal: AbortSignal.timeout?.(4000) }).then(r => r.ok ? r.arrayBuffer() : null).catch(() => null);
      const sample = { bytes };
      samples.set(name, sample);
      bytes.then(b => { if (!b && samples.get(name) === sample) samples.delete(name); });
    }
  }
  function fade(voice) {
    const now = voice.source.context.currentTime;
    try {
      voice.gain.gain.setValueAtTime(voice.gain.gain.value, now);
      voice.gain.gain.linearRampToValueAtTime(0, now + .005);
      voice.source.stop(now + .006);
    } catch { /* 장치를 이미 닫았어요. */ }
    voices.delete(voice);
  }
  function hush() {
    quiet++;
    for (const voice of voices) fade(voice);
  }
  async function sound(e, name) {
    if (!e.isTrusted || e.repeat || e.isComposing || document.hidden || look.buttonSound !== "on" || !window.AudioContext) return;
    if (e.type === "click" && (e.detail ? drag : repeating)) return;
    const start = performance.now(), version = quiet;
    try {
      if (!samples.has(name)) preload();
      const sample = samples.get(name);
      if (!sample) return;
      if (!context || context.state === "closed") context = new AudioContext({ latencyHint: "interactive" });
      const audio = context;
      sample.buffer ??= sample.bytes.then(b => b && audio.decodeAudioData(b)).catch(() => {
        if (samples.get(name) === sample) samples.delete(name);
        return null;
      });
      const [buffer] = await Promise.all([sample.buffer, audio.resume(), refresh]);
      if (!buffer || audio !== context || document.hidden || quiet !== version ||
          look.buttonSound !== "on" || performance.now() - start > 220) return;
      if (voices.size >= 4) fade(voices.values().next().value);
      const source = audio.createBufferSource(), gain = audio.createGain(), voice = { source, gain };
      source.buffer = buffer;
      source.connect(gain).connect(audio.destination);
      source.onended = () => { voices.delete(voice); source.disconnect(); gain.disconnect(); };
      source.start();
      voices.add(voice);
    } catch { /* 음원이나 장치가 없어도 누른 동작은 그대로 이어져요. */ }
  }
  function activate(e, target) {
    // 방향키로 옮길 때 생기는 코드상의 click 대신, 실제 키 입력 한 번만 세요.
    if (!target.disabled && !target.matches('[aria-disabled=true],[aria-selected=true],[aria-checked=true]')) {
      sound(e, target.matches('[role=tab],[role=radio]') ? "slide" : "tap");
    }
    target.click();
  }
  function soundControl() {
    const row = make("label", "opt button-sound"), label = make("span"), toggle = make("button", "switch");
    toggle.type = "button";
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-label", "버튼 소리");
    toggle.setAttribute("aria-description", "설정 창과 컴패니언에 함께 적용해요. 게임과 음악 소리는 그대로예요.");
    // 글자 위에서 손가락이 미끄러진 뒤 라벨이 스위치를 대신 누르지 않게 해요.
    row.addEventListener("click", e => {
      if (drag && e.detail) { e.preventDefault(); e.stopPropagation(); }
    }, true);
    toggle.addEventListener("keydown", e => { if (e.key === "Enter" && e.repeat) e.preventDefault(); });
    toggle.addEventListener("click", e => {
      const on = look.buttonSound !== "on";
      pick({ buttonSound: on ? "on" : "off" });
      if (on) sound(e, "tap");
    });
    row.append(label, make("small"), toggle);
    return row;
  }
  function showSound() {
    const on = look.buttonSound === "on";
    root.dataset.buttonSound = on ? "on" : "off";
    if (on) { try { preload(); } catch { /* 이 환경에서는 버튼 소리를 쓸 수 없어요. */ } }
    else hush();
    for (const row of $$(".button-sound")) {
      $("button", row).setAttribute("aria-checked", on);
      $("span", row).replaceChildren(icon(on ? "sound" : "mute"), "버튼 소리");
      $("small", row).textContent = on ? "켜짐" : "꺼짐";
    }
    for (const tip of $$(".button-sound-note")) {
      tip.hidden = !pendingSound;
      tip.textContent = pendingSound === "changed" ? "저장된 설정이 달라져 이 창의 변경을 취소했어요." :
        pendingSound === "local" ? "저장 요청이 닿지 않았어요. 이 창에만 적용했어요." :
        !soundRevision ? "버튼 소리 설정을 읽지 못했어요. 다시 열고 소리를 골라 주세요." :
        "버튼 소리를 저장하지 못했어요. 다른 창에서 바꾸지 않았다면 다시 열 때 저장해요.";
    }
  }
  function paint() {
    showSound();
    root.dataset.hue = look.hue;
    const tab = $('link[rel="icon"]'), href = "/look/lantern-" + look.hue + ".ico";
    if (tab && tab.getAttribute("href") !== href) tab.setAttribute("href", href);
    root.dataset.toneSet = look.tone;
    root.dataset.tone = look.tone === "auto" ? (dark.matches ? "night" : "day") : look.tone;
    for (const b of $$("[data-look-hue]")) b.setAttribute("aria-checked", b.dataset.lookHue === look.hue);
    for (const b of $$("[data-look-tone]")) b.setAttribute("aria-pressed", b.dataset.lookTone === look.tone);
    for (const s of $$(".swatch[data-hue]")) {
      const colors = data.hues.find(h => h.id === s.dataset.hue)[root.dataset.tone];
      s.replaceChildren(...colors.map(c => { const i = document.createElement("i"); i.style.background = c; return i; }));
    }
  }
  let picks = 0, sending = Promise.resolve();   // 누른 차례대로 적고, 고르는 사이에 온 옛 답은 버려요
  function pick(change) {
    look = { ...look, ...change };
    picks++;
    paint();
    // 다른 창에서 고른 낮밤이나 색을 되돌리지 않게 방금 고른 한 칸만 보내요.
    const next = change.buttonSound ? ++soundPick : soundPick;
    sending = sending.then(async () => {
      if (change.buttonSound && next <= cancelledThrough) return;
      const body = JSON.stringify(change.buttonSound ? { ...change, soundRevision } : change);
      const response = await fetch("/api/look", { method: "POST", keepalive: true,
        signal: AbortSignal.timeout?.(5000),
        headers: { "Content-Type": "application/json" }, body });
      if (!response.ok) throw new Error();
      if (change.buttonSound || pendingSound === "server") {
        const saved = await response.json();
        soundRevision = saved.soundRevision ?? (saved.soundPending ? soundRevision : "0");
        if (saved.soundChanged) {
          // 충돌하기 전 고른 다음 값도 옛 판에서 나온 선택이에요.
          cancelledThrough = soundPick;
          pendingSound = "changed";
          look.buttonSound = saved.buttonSound || "on";
        } else if (next !== soundPick) return;
        else if (change.buttonSound) {
          pendingSound = saved.soundPending ? "server" : saved.buttonSound !== change.buttonSound ? "local" : null;
        } else if (!saved.soundPending && saved.buttonSound === look.buttonSound) pendingSound = null;
      }
    }).catch(() => {
      if (change.buttonSound && next === soundPick) {
        pendingSound = "local";
        refresh = readSettings();  // 저장 후 응답만 끊겼을 때도 다음 선택이 옛 판에 묶이지 않아요.
      }
    }).then(showSound);
  }
  dark.addEventListener("change", paint);
  // 다른 창(모드 창 ↔ 컴패니언)에서 색을 바꾸고 돌아오면 맞춰요
  let lastRead = 0;
  async function readSettings() {
    const at = picks, read = ++lastRead;
    await sending;
    try {
      const now = await (await fetch("/api/look", { cache: "no-store", signal: AbortSignal.timeout?.(4000) })).json();
      if (at !== picks || read !== lastRead || !now.hue) return;
      readSize(now);
      const revision = now.soundRevision ?? (now.soundPending ? soundRevision : "0");
      const newer = soundRevision !== revision;
      soundRevision = revision;
      if (now.soundPending) pendingSound ||= "server";
      else if (now.soundChanged || (newer && pendingSound && now.buttonSound !== look.buttonSound)) pendingSound = "changed";
      else if (now.buttonSound && (pendingSound === "server" ||
          now.buttonSound === look.buttonSound)) pendingSound = null;
      const buttonSound = now.soundPending && now.buttonSound === "off" ? "off" :
        pendingSound === "local" || pendingSound === "server" ? look.buttonSound : now.buttonSound || "on";
      if (now.hue !== look.hue || now.tone !== look.tone || buttonSound !== look.buttonSound) {
        look = { ...now, buttonSound };
        paint();
      } else showSound();
    } catch (e) { /* 서버가 꺼졌으면 지금 색 그대로 */ }
  }
  addEventListener("focus", () => { refresh = readSettings(); });
  addEventListener("blur", () => { repeating = false; hush(); });
  addEventListener("pagehide", () => {
    hush();
    context?.close().catch(() => {});
    context = null;
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) hush(); else refresh = readSettings();
  });

  function group(title, ...kids) {
    const f = make("div", "field"), l = make("div", "label");
    l.append(make("span", "", title));
    f.append(l, ...kids);
    return f;
  }
  // 일반 탭은 건드리지 않아요. '전용 창 열기'로 막 만든 빈 창에만 이 창의 표식을 줘요.
  const paneKind = root.dataset.windowKind;
  const paneMark = "touqi-" + paneKind + "-popup";
  const baseSize = paneKind === "gui" ? [1280, 800] : [1366, 768];
  const regular = { width: baseSize[0], height: baseSize[1], locked: false, fit: false, revision: 0 };
  let pane = regular, standalone = false, paneMessage = "", pending, target, timer;
  function validSize(s) {
    return s && [s.width, s.height].every(n => Number.isInteger(n) && n >= 320 && n <= 7680) &&
      Number.isSafeInteger(s.revision) && s.revision >= 0 && typeof s.locked === "boolean" && typeof s.fit === "boolean";
  }
  function measure() {
    const width = window.outerWidth, height = window.outerHeight;
    return { width, height };
  }
  function workArea() {
    const { availWidth: w, availHeight: h } = screen;
    return { width: w > 0 ? Math.min(w, 7680) : pane.width, height: h > 0 ? Math.min(h, 7680) : pane.height };
  }
  function bounds(s) {
    const room = workArea();
    return s.fit ? room : { width: Math.min(room.width, s.width), height: Math.min(room.height, s.height) };
  }
  const sameSize = (a, b) => Math.abs(a.width - b.width) <= 2 && Math.abs(a.height - b.height) <= 2;
  // Windows의 최대화된 창은 보이지 않는 양쪽 테두리만큼 작업 영역보다 커져요.
  const fillsRoom = (size, room) => ["width", "height"].every(k => size[k] >= room[k] - 2 && size[k] <= room[k] + 24);
  const sizeText = size => size.width + " × " + size.height;
  function refreshSize(msg) {
    if (msg !== undefined) paneMessage = msg;
    const form = $("#window-size");
    if (form) form.update();
  }
  function readSize(response) {
    if (!standalone && validSize(response.windowSize) && response.windowSize.revision >= pane.revision) {
      const advanced = response.windowSize.revision > pane.revision;
      pane = response.windowSize;
      saveIssue = "";
      refreshSize(advanced ? "" : undefined);
    }
  }
  // 같은 원래 탭에서 다시 열 때도 전용 창이 방금 저장한 크기와 차례를 써요.
  // 다른 전용 창은 작성 중인 값을 지켜야 해서 알림을 받지 않아요.
  let sizesChannel;
  try {
    if (paneKind && typeof BroadcastChannel !== "undefined") {
      sizesChannel = new BroadcastChannel(paneMark);
      sizesChannel.onmessage = e => {
        if (standalone) return;
        if (e.data === "closing") {
          // 저장 응답을 받기 전에 닫힐 수 있어요. 마지막 번호는 서버에서 다시 읽어요.
          const before = pane.revision;
          setTimeout(() => { refresh = readSettings(); }, 300);
          setTimeout(() => { if (pane.revision === before) refresh = readSettings(); }, 1200);
        } else readSize({ windowSize: e.data });
      };
    }
  } catch { /* 허용하지 않는 브라우저에서는 초점을 받거나 펼칠 때 서버에서 읽어요. */ }
  // 같은 창에서 뒤이어 조절했으면 마지막 크기를 보내요. 닫을 때 앞 요청의 응답을
  // 받기 전이라도, 저장된 값이 방금 보낸 것과 같을 때만 이어 쓸 수 있어요.
  let writing, unconfirmed, saveIssue = "", ready = false, control = false, leaving = false;
  function postSize(value, before) {
    return fetch("/api/look", { method: "POST", keepalive: true, signal: leaving ? undefined : AbortSignal.timeout?.(4000),
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ windowSize: value, beforeSize: before }) });
  }
  async function saveSize(next) {
    pane = next;
    refreshSize();
    if (writing) { pending = next; return; }
    writing = next;
    try {
      const response = await postSize(next, unconfirmed), saved = await response.json();
      if (!response.ok || !validSize(saved.windowSize)) throw new Error();
      unconfirmed = null;
      pane = saved.windowSize;
      saveIssue = "";
      if (saved.windowIssue) {
        pending = null;
        saveIssue = saved.windowIssue === "invalid" ? "크기를 확인하고 다시 골라 주세요." :
          "다른 창의 선택을 유지했어요. 크기를 다시 골라 주세요.";
        moveSize(pane);
      }
      sizesChannel?.postMessage(pane);
    } catch {
      unconfirmed = next;
      saveIssue = "크기를 저장하지 못했어요. 지금 열린 창에만 적용돼요.";
    } finally {
      writing = null;
      const change = pending;
      pending = null;
      if (change) saveSize({ ...change, revision: pane.revision });
      else refreshSize();
    }
  }
  // 브라우저가 창을 맞춘 순간부터 직접 조절한 값은 놓치지 않아요.
  let finishMove, attempt, lastRoom;
  function moveSize(wanted) {
    if (!standalone || window.top !== window || window.name !== paneMark) return;
    clearTimeout(timer); clearTimeout(attempt);
    lastRoom = workArea();
    const size = bounds(wanted);
    target = size;
    control = true;
    finishMove = () => {
      clearTimeout(attempt);
      finishMove = null;
      if (!sameSize(size, measure())) {
        // 브라우저의 최소 폭이 따로 있으면 실제로 허용된 크기를 기준으로 삼아요.
        target = measure();
        refreshSize(fillsRoom(target, lastRoom) ? (wanted.fit ? "" : "최대화를 풀면 고른 크기로 맞출 수 있어요.") :
          "브라우저에서 허용한 크기는 " + sizeText(target) + "예요.");
      } else {
        refreshSize(!wanted.fit && !sameSize(size, wanted) ? "화면에 맞춰 " + sizeText(size) + "로 줄였어요." : "");
      }
      $("#window-size")?.reveal();
    };
    try {
      if (Number.isFinite(screen.availLeft) && Number.isFinite(screen.availTop)) {
        const position = (at, start, room, span) => Math.max(start, Math.min(at, start + room - span));
        const x = position(window.screenX, screen.availLeft, lastRoom.width, size.width);
        const y = position(window.screenY, screen.availTop, lastRoom.height, size.height);
        if (x !== window.screenX || y !== window.screenY) window.moveTo(x, y);
      }
      if (!sameSize(size, measure())) window.resizeTo(size.width, size.height);
    } catch { /* 실제로 맞았는지는 위에서 확인해요. */ }
    if (!finishMove) return;
    if (sameSize(size, measure())) finishMove();
    else attempt = setTimeout(finishMove, 350);
  }
  function manualSize() {
    const actual = measure();
    if (!control || finishMove || document.fullscreenElement || matchMedia("(display-mode: fullscreen)").matches) return;
    const room = workArea(), fit = fillsRoom(actual, room);
    if (!fit && !validSize({ ...pane, ...actual })) return;
    if (!sameSize(lastRoom, room)) {
      const clipped = pane.width > lastRoom.width || pane.height > lastRoom.height;
      lastRoom = room;
      if (pane.locked || pane.fit || clipped || !sameSize(bounds(pane), pane)) return moveSize(pane);
    }
    if (sameSize(target, actual)) return;
    if (pane.locked) return moveSize(pane);
    target = actual;
    refreshSize("");
    saveSize({ ...pane, ...(fit ? {} : actual), fit });
  }
  function resizePane() {
    if (finishMove) {
      if (sameSize(measure(), target)) finishMove();
      return;
    }
    clearTimeout(timer);
    timer = setTimeout(manualSize, 220);
  }
  function openPane(next) {
    if (standalone) {
      moveSize(next);
      saveSize(next);
      return true;
    }
    const { width, height } = bounds(next);
    let other;
    try {
      other = open("about:blank", "_blank", "popup,width=" + width + ",height=" + height);
      if (!other || other === window || other.closed) throw new Error();
      other.name = paneMark;
      other.opener = null;
      other.sessionStorage.setItem(paneMark, JSON.stringify(next));
      other.location.replace(location.href);
      pane = next;
      refreshSize("전용 창을 열었어요.");
      return true;
    } catch {
      if (other && other !== window) other.close();
      refreshSize("전용 창을 열지 못했어요. 팝업이나 브라우저 저장이 차단됐는지 확인해 주세요.");
      return false;
    }
  }
  async function startPane() {
    let wish;
    try {
      if (window.name === paneMark && window.top === window && !window.opener) {
        const raw = sessionStorage.getItem(paneMark);
        if (raw === "open") standalone = true;
        else if (raw) {
          const next = JSON.parse(raw);
          if (validSize(next)) {
            wish = next;
            standalone = true;
            sessionStorage.setItem(paneMark, "open");
          }
        }
      }
    } catch { /* 저장소를 사용할 수 없으면 일반 탭으로 둬요. */ }
    if (standalone) {
      addEventListener("resize", resizePane);
      addEventListener("pageshow", () => { leaving = false; });
      addEventListener("pagehide", () => {
        leaving = true;
        clearTimeout(timer);
        if (!pane.locked) manualSize();
        if (writing && pending) {
          postSize(pending, writing).catch(() => {});
          pending = null;
        } else if (!writing && unconfirmed) {
          postSize(pane, unconfirmed).catch(() => {});
        }
        sizesChannel?.postMessage("closing");
      });
    }
    if (wish) {
      pane = wish;
    } else {
      try {
        const saved = await (await fetch("/api/look", { cache: "no-store", signal: AbortSignal.timeout?.(4000) })).json();
        if (!validSize(saved.windowSize)) throw new Error();
        if (saved.windowSize.revision >= pane.revision) pane = saved.windowSize;
      } catch {
        saveIssue = "저장한 크기를 읽지 못했어요.";
      }
    }
    ready = true;
    refreshSize();
    if (!standalone) return;
    if (saveIssue) {
      // 처음 읽지 못했을 때는 창을 그대로 둬요. 직접 움직여야만 저장을 시도해요.
      lastRoom = workArea();
      target = measure();
      control = true;
      return;
    }
    moveSize(pane);
    if (wish) saveSize(pane);
  }
  if (paneKind) addEventListener("DOMContentLoaded", startPane);
  // 숫자 칸은 원래의 범위 검사와 읽기 역할을 유지하고, 양옆 단추도 같은 한 칸씩 움직여요.
  function pixelField(id, title, minimum, name = title) {
    const box = make("div", "pixel-field"), label = make("label", "", title);
    const row = make("div", "pixel-row"), field = make("input", "in"), spoken = make("span", "pixel-spoken");
    label.htmlFor = field.id = id;
    field.type = "number";
    field.inputMode = "numeric";
    field.min = String(minimum);
    field.max = "7680";
    field.step = "1";
    field.required = true;
    field.setAttribute("aria-label", name);
    field.setAttribute("aria-keyshortcuts", "ArrowUp ArrowDown");
    spoken.setAttribute("aria-live", "polite");
    spoken.setAttribute("aria-atomic", "true");

    function update() {
      const value = field.valueAsNumber;
      // 프리셋으로 돌아가거나 반대 축이 바뀌어도 지난 숫자를 다시 읽지 않아요.
      spoken.textContent = "";
      minus.disabled = plus.disabled = field.disabled;
      minus.setAttribute("aria-disabled", String(field.disabled || value <= Number(field.min)));
      plus.setAttribute("aria-disabled", String(field.disabled || value >= Number(field.max)));
    }
    function move(direction, announce) {
      if (field.disabled) return;
      const before = field.value;
      if (field.validity.badInput) {
        field.focus();
        field.reportValidity();
        return;
      }
      if (!before) field.value = field.min;
      else if (direction > 0) field.stepUp();
      else field.stepDown();
      if (before === field.value) return;
      field.dispatchEvent(new Event("input", { bubbles: true }));
      if (announce) spoken.textContent = name + " " + field.value + "픽셀";
    }
    function stepButton(direction) {
      const button = make("button", "pixel-step");
      button.type = "button";
      button.dataset.step = String(direction);
      button.setAttribute("aria-label", name + (direction > 0 ? " 1픽셀 늘리기" : " 1픽셀 줄이기"));
      button.setAttribute("aria-controls", id);
      button.addEventListener("click", () => {
        update();
        if (button.getAttribute("aria-disabled") !== "true") move(direction, true);
      });
      return button;
    }
    const minus = stepButton(-1), plus = stepButton(1);
    field.addEventListener("input", update);
    field.addEventListener("keydown", e => {
      if (e.defaultPrevented || e.isComposing || e.keyCode === 229 || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
      // Home과 End는 직접 입력 중 커서를 옮길 때 써요.
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      e.preventDefault();
      move(e.key === "ArrowUp" ? 1 : -1, false);
    });
    row.append(minus, field, plus);
    box.append(label, row, spoken);
    update();
    return { box, field, update };
  }

  function windowPicker() {
    const box = make("div", "window-size"), open = make("button", "window-toggle"),
      caption = make("span"), options = make("div", "window-options"),
      presets = make("select", "in"), numbers = make("div", "window-pair"),
      check = make("button", "switch"), row = make("div", "opt"), help = make("p", "hint"),
      apply = make("button", "btn pri"), info = make("p", "hint"), note = make("p", "hint");
    box.id = "window-size";
    options.id = "window-controls";
    options.hidden = true;
    open.type = check.type = apply.type = "button";
    open.setAttribute("aria-expanded", "false");
    open.setAttribute("aria-controls", options.id);
    open.append(icon("tablet", "s"), make("span", "", paneKind === "gui" ? "설정 창 크기" : "컴패니언 창 크기"), caption);
    note.setAttribute("role", "status");
    presets.setAttribute("aria-label", "전용 창 크기");
    const add = (label, value) => presets.add(new Option(label, value));
    add("화면에 맞춤", "fit");
    const sizes = [[440,700],[540,800],[720,960],[800,600],[940,860],[1024,768],[1152,864],
      [1280,720],[1280,800],[1280,960],[1366,768],[1440,900],[1536,864],[1600,900],
      [1680,1050],[1920,1080],[1920,1200],[2048,1152],[2560,1440],[2560,1600],[3440,1440],[3840,2160]];
    for (const [width, height] of sizes) {
      const key = width + "x" + height;
      add(sizeText({ width, height }), key);
    }
    add("직접 입력", "custom");
    const fields = [pixelField("window-width", "가로", 320), pixelField("window-height", "세로", 320)];
    const [w, h] = fields.map(({ box, field }) => {
      numbers.append(box);
      field.addEventListener("input", () => { presets.value = "custom"; changed(); });
      field.addEventListener("keydown", e => {
        if (e.key !== "Enter" || e.isComposing || e.keyCode === 229 || e.repeat) return;
        e.preventDefault();
        apply.click();
      });
      return field;
    });
    let dirty = false, editing;
    const changed = () => {
      if (!dirty) editing = pane;
      dirty = true;
    };
    check.setAttribute("role", "switch");
    check.setAttribute("aria-label", "창 크기 고정");
    check.addEventListener("click", () => {
      check.setAttribute("aria-checked", String(check.getAttribute("aria-checked") !== "true"));
      changed();
    });
    row.append(make("span", "", "창 크기 고정"), check);
    const showFields = () => {
      const fit = presets.value === "fit";
      if (presets.value !== "custom") {
        const [width, height] = fit ? [workArea().width, workArea().height] : presets.value.split("x");
        w.value = width; h.value = height;
      }
      w.disabled = h.disabled = fit;
      fields.forEach(item => item.update());
    };
    presets.addEventListener("change", () => {
      changed();
      showFields();
      if (presets.value === "custom") {
        w.focus(); w.select();
      }
    });
    const edit = () => {
      const key = pane.width + "x" + pane.height;
      presets.value = pane.fit ? "fit" : sizes.some(s => s.join("x") === key) ? key : "custom";
      w.value = pane.width; h.value = pane.height;
      showFields();
      check.setAttribute("aria-checked", String(pane.locked));
    };
    box.update = () => {
      caption.textContent = (pane.fit ? "화면에 맞춤" : sizeText(pane)) + (pane.locked ? " · 고정" : "");
      info.textContent = standalone ? "지금 창  " + sizeText(measure()) : "다른 탭은 그대로 두고 별도 창으로 열어요.";
      apply.disabled = !ready;
      note.hidden = ready && !paneMessage && !saveIssue;
      note.textContent = !ready ? "저장한 크기를 읽고 있어요." : saveIssue || paneMessage;
      if (!dirty) edit();
    };
    apply.textContent = standalone ? "이 창에 적용" : "전용 창 열기";
    help.textContent = "창 테두리를 포함한 크기예요. 직접 조절하면 마지막 크기를 기억하고, 고정하면 고른 크기로 돌아와요.";
    apply.addEventListener("click", () => {
      const fit = presets.value === "fit";
      if (!fit && (!w.reportValidity() || !h.reportValidity())) return;
      if (dirty && editing.revision !== pane.revision &&
          (editing.width !== pane.width || editing.height !== pane.height || editing.locked !== pane.locked || editing.fit !== pane.fit)) {
        editing = pane;
        refreshSize("저장된 크기가 바뀌었어요. 지금 입력한 값을 적용하려면 한 번 더 눌러 주세요.");
        return;
      }
      if (openPane({ ...pane, ...(fit ? {} : { width: w.valueAsNumber, height: h.valueAsNumber }), fit,
        locked: check.getAttribute("aria-checked") === "true" })) {
        dirty = false;
        box.update();
      }
    });
    box.reveal = () => requestAnimationFrame(() => {
      if (!box.isConnected || options.hidden) return;
      const head = box.closest(".dialog")?.querySelector(".win-head");
      box.style.scrollMarginBlockStart = Math.ceil((head?.getBoundingClientRect().height || 0) + 8) + "px";
      box.scrollIntoView({ block: "start", behavior: "instant" });
    });
    open.addEventListener("click", () => {
      options.hidden = !options.hidden;
      open.setAttribute("aria-expanded", String(!options.hidden));
      if (!standalone && !options.hidden) refresh = readSettings();
      if (!options.hidden) box.reveal();
    });
    options.append(info, presets, numbers, row, help, apply, note);
    box.append(open, options);
    box.update();
    return box;
  }

  function lookPicker() {
    const hues = make("div", "picks hues");
    hues.setAttribute("role", "radiogroup");
    hues.setAttribute("aria-label", "색");
    for (const h of data.hues) {
      const b = make("button", "pick-card"), s = make("span", "swatch"), nm = make("span", "nm");
      b.type = "button";
      b.setAttribute("role", "radio");
      b.dataset.lookHue = h.id;
      b.dataset.help = h.help;
      b.setAttribute("aria-description", h.help);
      s.dataset.hue = h.id;
      nm.append(make("span", "mark"), make("span", "", h.name));
      b.append(s, nm);
      b.addEventListener("click", () => pick({ hue: h.id }));
      hues.append(b);
    }
    const tones = make("div", "chips");
    tones.setAttribute("role", "group");
    tones.setAttribute("aria-label", "낮과 밤");
    for (const [id, name] of Object.entries(data.tones)) {
      const b = make("button", "chip", name);
      b.type = "button";
      b.dataset.lookTone = id;
      b.addEventListener("click", () => pick({ tone: id }));
      tones.append(b);
    }
    const note = make("p", "hint button-sound-note");
    note.setAttribute("role", "status");
    note.hidden = !pendingSound;
    return [group("색", hues), group("낮과 밤", tones), soundControl(), note, windowPicker()];
  }

  // 가로로 더 볼 수 있을 때만 세로 휠을 받아요. 끝에서는 페이지로 돌려줘요.
  document.addEventListener("wheel", e => {
    if (e.defaultPrevented || e.ctrlKey || e.shiftKey || e.deltaX || !e.deltaY) return;
    const row = e.target.closest?.(".chips.scroll,.tabs,.graph-breadcrumbs,.sprite-variants");
    if (!row || row.scrollWidth <= row.clientWidth) return;
    const before = row.scrollLeft, unit = e.deltaMode === 2 ? row.clientWidth : e.deltaMode === 1 ? row.clientHeight : 1;
    row.scrollLeft += e.deltaY * unit;
    if (row.scrollLeft !== before) e.preventDefault();
  }, { passive: false });

  // ── 창 ── 브라우저 기본 확인 창 대신 써요
  let closeNow = null;
  // 창과 같은 모양으로 그린 펼침 목록은 Esc와 바깥 누르기가 창에도 와요. 그때는 목록만 닫아요
  const listOpen = () => CSS.supports("selector(:open)") && !!$("select:open");
  function dialog(title, body, { role = "dialog", onClose } = {}) {
    closeNow?.();
    const before = document.activeElement, veil = make("div", "veil"), box = make("section", "win dialog");
    box.setAttribute("role", role);
    box.tabIndex = -1;   // 빈 곳을 눌러도 초점이 창 안에 남아요
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", title);
    const head = make("div", "win-head"), x = make("button", "ib"), inner = make("div", "win-body");
    x.type = "button";
    x.setAttribute("aria-label", "닫기");
    x.append(icon("close"));
    head.append(make("h2", "", title), make("span", "stripes"), x);
    inner.append(...body);
    box.append(head, inner);
    veil.append(box);
    document.body.append(veil);
    const close = () => { if (!veil.isConnected) return; veil.remove(); closeNow = null; hideTip(); before?.focus?.(); onClose?.(); };
    closeNow = close;
    x.addEventListener("click", close);
    let from = null;   // 글을 끌어 고르다 밖에서 손을 떼도 안 닫혀요
    veil.addEventListener("pointerdown", e => { from = listOpen() ? box : e.target; });
    veil.addEventListener("click", e => { if (e.target !== veil) return; if (from === veil) { sound(e, "return"); close(); } else if (from === box) box.focus({preventScroll: true}); });
    veil.addEventListener("keydown", e => {   // 창 안에서만 옮겨 다녀요
      if (e.key !== "Tab" || listOpen()) return;
      const all = $$("button:enabled,input:enabled,select:enabled,a[href]", box).filter(n => n.tabIndex >= 0 && n.offsetParent), i = all.indexOf(document.activeElement);
      if (!all.length) { e.preventDefault(); box.focus({preventScroll: true}); return; }
      if (e.shiftKey && i <= 0) { all.at(-1).focus(); e.preventDefault(); } else if (!e.shiftKey && i === all.length - 1) { all[0].focus(); e.preventDefault(); }
    });
    paint();
    ((role === "alertdialog" && $(".acts .btn", box)) || x).focus({ focusVisible: false });
    return { box, close };
  }
  /** 위험한 일 앞의 물음. 누르면 true */
  function ask({ title, groups = [], note = "", yes, no: stop = "그만두기", danger = true }) {
    return new Promise(done => {
      let answer = false;
      const body = groups.map(([name, items]) => {
        const g = make("div"), ul = make("ul");
        g.append(make("b", "small", name), ul);
        ul.append(...items.map(t => make("li", "", t)));
        return g;
      });
      if (note) body.push(make("p", "hint", note));
      const acts = make("div", "acts"), no = make("button", "btn", stop), ok = make("button", danger ? "btn danger" : "btn pri");
      no.dataset.sound = "return";
      no.type = ok.type = "button";
      danger ? label(ok, "danger", yes) : (ok.textContent = yes);
      acts.append(no, ok);
      body.push(acts);
      const d = dialog(title, body, { role: "alertdialog", onClose: () => done(answer) });
      no.addEventListener("click", d.close);
      ok.addEventListener("click", () => { answer = true; d.close(); });
    });
  }

  // ── 설명 풍선 ── 꾹 누르기 · 마우스 올리기 · 키보드로 옮겨 가기. 톡 눌러도 떠요(.help)
  let tip = null, held = false, wait = 0, at = [0, 0];
  let helpOwner = null, pinned = false, tapped = null;
  function hideTip() {
    clearTimeout(wait);
    if (tip) tip.hidden = true;
    if (helpOwner) {
      helpOwner.setAttribute("aria-expanded", "false");
      helpOwner.removeAttribute("aria-describedby");
      helpOwner = null;
    }
    pinned = false;
  }
  function showTip(el) {
    if (!el.isConnected || (el.closest(".patch-window") && !el.getClientRects().length)) return;
    if (helpOwner && helpOwner !== el) hideTip();
    tip ||= document.body.appendChild(Object.assign(make("div", "tip"), { hidden: true }));
    tip.setAttribute("role", "tooltip");
    if (el.matches(".patch-window .help")) {
      helpOwner = el;
      tip.id = "patch-help";
      el.setAttribute("aria-expanded", "true");
      el.setAttribute("aria-describedby", tip.id);
    }
    tip.replaceChildren(make("b", "", el.dataset.helpName || $(".nm > span:last-child", el)?.textContent || el.textContent.trim()), el.dataset.help);
    document.body.append(tip);
    tip.hidden = false;
    tip.scrollTop = 0;
    placeTip(el);
  }
  function placeTip(el) {
    const r = el.getBoundingClientRect();
    tip.style.maxHeight = helpOwner ? Math.max(52, Math.max(r.top, innerHeight - r.bottom) - 9) + "px" : "";
    const w = tip.offsetWidth, h = tip.offsetHeight, over = r.top - h - 4;
    tip.style.left = Math.max(14, Math.min(r.left, innerWidth - w - 14)) + "px";
    const top = r.bottom + h + 70 > innerHeight && over > 0 ? over : r.bottom + 4;
    tip.style.top = (el.closest(".patch-window") ? Math.max(4, Math.min(top, innerHeight - h - 4)) : top) + "px";
  }
  const helped = e => e.target.closest?.("[data-help]");
  document.addEventListener("pointerdown", e => {
    if (helpOwner && tip.contains(e.target)) { e.preventDefault(); return; }
    held = false;
    at = [e.clientX, e.clientY];
    const el = helped(e);
    tapped = pinned && el === helpOwner ? el : null;
    hideTip();
    if (el && e.pointerType !== "mouse") wait = setTimeout(() => { held = true; showTip(el); }, 420);
  });
  for (const k of ["pointerup", "pointercancel"]) document.addEventListener(k, () => clearTimeout(wait));
  document.addEventListener("pointermove", e => { if (e.pointerType === "touch" && Math.hypot(e.clientX - at[0], e.clientY - at[1]) > 8) clearTimeout(wait); });
  document.addEventListener("pointerover", e => {
    if (e.pointerType !== "mouse" || e.buttons) return;
    // 자판으로 초점을 옮긴 뒤 배경만 움직인 경우에는 마우스가 가리킨 곳으로 바꾸지 않아요.
    if (helpOwner && (pinned || tip.contains(e.target) || helpOwner.matches(":focus-visible"))) return;
    hideTip();
    const el = helped(e);
    if (el) wait = setTimeout(() => showTip(el), 250);
  });
  document.addEventListener("focusin", e => { const el = helped(e); if (el?.matches(":focus-visible")) showTip(el); });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("contextmenu", e => { if (helped(e)) e.preventDefault(); });
  document.addEventListener("scroll", () => {
    // Tab으로 이동하면 브라우저가 초점을 잡은 직후 스크롤할 수 있어요.
    if (helpOwner && (pinned || helpOwner.matches(":focus-visible"))) {
      const r = helpOwner.getBoundingClientRect();
      const limit = helpOwner.closest(".pages")?.getBoundingClientRect();
      if (r.bottom > Math.max(0, limit?.top ?? 0) && r.top < Math.min(innerHeight, limit?.bottom ?? innerHeight)) {
        placeTip(helpOwner);
        return;
      }
    }
    hideTip();
  }, true);
  document.addEventListener("click", e => { if (held) { held = false; e.stopImmediatePropagation(); e.preventDefault(); } }, true);   // 꾹 누른 뒤 손을 떼도 골라지지 않아요
  // 마우스·터치·키보드가 공통으로 만드는 click만 써요. 길게 눌러 도움말을 본 경우는 위에서 멈춰요.
  let down, drag = false, repeating = false;
  document.addEventListener("pointerdown", e => { down = {pointerId: e.pointerId, clientX: e.clientX, clientY: e.clientY}; drag = false; }, true);
  document.addEventListener("pointercancel", e => { if (e.pointerId === down?.pointerId) drag = true; }, true);
  document.addEventListener("pointermove", e => {
    if (e.buttons && e.pointerId === down?.pointerId && Math.hypot(e.clientX - down.clientX, e.clientY - down.clientY) > 8) drag = true;
  }, true);
  document.addEventListener("keydown", e => { repeating = e.key === "Enter" && e.repeat; }, true);
  document.addEventListener("keyup", () => { repeating = false; }, true);
  document.addEventListener("click", e => {
    if (!e.isTrusted || e.defaultPrevented || e.button) return;
    const b = e.target.closest?.('button,a[href],summary,[role=button]');
    if (!b || b.matches(':disabled,[aria-disabled=true],[aria-selected=true],[role=radio][aria-checked=true]') ||
        b.closest(".button-sound,#audio-player,.audio-play-btn")) return;
    if (b.matches('.mobile-back-btn,[aria-label="닫기"],#btn-revert,#btn-close-job,[data-sound=return]') ||
        b.matches("details[open] > summary")) sound(e, "return");
    else if (b.matches(".btn.pri,.btn.danger,#btn-apply,#btn-install")) sound(e, "press");
    else if (b.matches("[role=tab],[role=radio],summary,[data-look-tone],[data-audio-sub]")) sound(e, "slide");
    else sound(e, "tap");
  }, true);
  document.addEventListener("click", e => {
    const el = e.target.closest?.(".help");
    if (!el) return;
    if (el === tapped || (el === helpOwner && pinned)) hideTip();
    else { showTip(el); pinned = el === helpOwner; }
    tapped = null;
  });
  addEventListener("resize", () => {
    const el = helpOwner;
    if (!el) return;
    if (!el.getClientRects().length || !(pinned || el === document.activeElement)) return hideTip();
    // 설정 탭의 설명과 안내지를 옮긴 뒤 최종 줄 위치에서 한 번만 맞춰요.
    requestAnimationFrame(() => {
      if (el !== helpOwner || !el.getClientRects().length) return;
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
      placeTip(el);
    });
  });
  document.addEventListener("keydown", e => {
    held = false;
    if (helpOwner === e.target && (e.key === "PageUp" || e.key === "PageDown") && tip.scrollHeight > tip.clientHeight) {
      tip.scrollTop += (e.key === "PageUp" ? -1 : 1) * (tip.clientHeight - 28);
      e.preventDefault();
      return;
    }
    if (e.key === "Escape") { if (listOpen()) {} else if (tip && !tip.hidden) hideTip(); else if (closeNow) { sound(e, "return"); closeNow(); } else return; e.stopImmediatePropagation(); return; }
    const r = e.target.closest?.("[role=radio]");   // 고르는 카드는 화살표로도 옮겨 가요
    if (!r || !/^Arrow/.test(e.key)) return;
    const all = $$("[role=radio]", r.closest("[role=radiogroup]")), next = all[(all.indexOf(r) + (/Right|Down/.test(e.key) ? 1 : -1) + all.length) % all.length];
    next.focus();
    activate(e, next);
    e.preventDefault();
  });
  addEventListener("DOMContentLoaded", paint);
  return { icon, label, make, dialog, ask, lookPicker, pixelField, group, paint, hideTip, activate, sound, $, $$ };
})();
