// 두칠 화면의 공용 동작 — 색 · 낮밤 고르기, 설명 풍선, 우리 확인 창. 모드 창과 컴패니언이 함께 써요.
"use strict";
const Look = (() => {
  const data = "__LOOK_DATA__";
  const root = document.documentElement, dark = matchMedia("(prefers-color-scheme: dark)");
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
  function make(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // ── 색 · 낮밤 ──
  let look = { hue: root.dataset.hue, tone: root.dataset.toneSet || "auto" };
  function paint() {
    root.dataset.hue = look.hue;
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
    const body = JSON.stringify(change);
    sending = sending.then(() => fetch("/api/look", { method: "POST", headers: { "Content-Type": "application/json" }, body })).catch(() => { /* 못 적어도 이 화면에서는 바뀐 채로 있어요 */ });
  }
  dark.addEventListener("change", paint);
  // 다른 창(모드 창 ↔ 컴패니언)에서 색을 바꾸고 돌아오면 맞춰요
  addEventListener("focus", async () => {
    const at = picks;
    await sending;
    try {
      const now = await (await fetch("/api/look")).json();
      if (at === picks && now.hue && (now.hue !== look.hue || now.tone !== look.tone)) { look = now; paint(); }
    } catch (e) { /* 서버가 꺼졌으면 지금 색 그대로 */ }
  });

  function group(title, ...kids) {
    const f = make("div", "field"), l = make("div", "label");
    l.append(make("span", "", title));
    f.append(l, ...kids);
    return f;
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
    return [group("색", hues), group("낮과 밤", tones)];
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
    veil.addEventListener("pointerdown", e => { from = e.target; });
    veil.addEventListener("click", e => { if (e.target === veil && from === veil) close(); });
    veil.addEventListener("keydown", e => {   // 창 안에서만 옮겨 다녀요
      if (e.key !== "Tab") return;
      const all = $$("button:not([disabled]),input:not([disabled]),select,a[href]", box).filter(n => n.tabIndex >= 0 && n.offsetParent), i = all.indexOf(document.activeElement);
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
  function hideTip() { clearTimeout(wait); if (tip) tip.hidden = true; }
  function showTip(el) {
    if (!el.isConnected) return;
    tip ||= document.body.appendChild(Object.assign(make("div", "tip"), { hidden: true }));
    tip.setAttribute("role", "tooltip");
    tip.replaceChildren(make("b", "", el.dataset.helpName || $(".nm > span:last-child", el)?.textContent || el.textContent.trim()), el.dataset.help);
    document.body.append(tip);
    tip.hidden = false;
    const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight, over = r.top - h - 4;
    tip.style.left = Math.max(14, Math.min(r.left, innerWidth - w - 14)) + "px";
    tip.style.top = (r.bottom + h + 70 > innerHeight && over > 0 ? over : r.bottom + 4) + "px";
  }
  const helped = e => e.target.closest?.("[data-help]");
  document.addEventListener("pointerdown", e => { held = false; at = [e.clientX, e.clientY]; hideTip(); const el = helped(e); if (el && e.pointerType !== "mouse") wait = setTimeout(() => { held = true; showTip(el); }, 420); });
  for (const k of ["pointerup", "pointercancel"]) document.addEventListener(k, () => clearTimeout(wait));
  document.addEventListener("pointermove", e => { if (e.pointerType === "touch" && Math.hypot(e.clientX - at[0], e.clientY - at[1]) > 8) clearTimeout(wait); });
  document.addEventListener("pointerover", e => { if (e.pointerType !== "mouse" || e.buttons) return; hideTip(); const el = helped(e); if (el) wait = setTimeout(() => showTip(el), 250); });
  document.addEventListener("focusin", e => { const el = helped(e); if (el?.matches(":focus-visible")) showTip(el); });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("contextmenu", e => { if (helped(e)) e.preventDefault(); });
  document.addEventListener("scroll", hideTip, true);
  document.addEventListener("click", e => { if (held) { held = false; e.stopImmediatePropagation(); e.preventDefault(); } }, true);   // 꾹 누른 뒤 손을 떼도 골라지지 않아요
  document.addEventListener("click", e => { const el = e.target.closest?.(".help"); if (el) showTip(el); });
  document.addEventListener("keydown", e => {
    held = false;
    if (e.key === "Escape") { if (tip && !tip.hidden) hideTip(); else if (closeNow) closeNow(); else return; e.stopImmediatePropagation(); return; }
    const r = e.target.closest?.("[role=radio]");   // 고르는 카드는 화살표로도 옮겨 가요
    if (!r || !/^Arrow/.test(e.key)) return;
    const all = $$("[role=radio]", r.closest("[role=radiogroup]")), next = all[(all.indexOf(r) + (/Right|Down/.test(e.key) ? 1 : -1) + all.length) % all.length];
    next.focus();
    next.click();
    e.preventDefault();
  });
  addEventListener("DOMContentLoaded", paint);
  return { icon, label, make, dialog, ask, lookPicker, group, paint, hideTip, $, $$ };
})();
