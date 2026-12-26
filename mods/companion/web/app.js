"use strict";

/* ==========================================================================
   두칠 로컬 컴패니언 프론트엔드 (바닐라 JS, 오프라인 완결, XSS 안전 DOM 렌더)
   ========================================================================== */

const STORAGE_KEYS = {
  nameMode: "touqi_companion_name_mode",
  spoiler: "touqi_companion_spoiler",
  size: "touqi_companion_read_size",
  notes: "touqi_companion_notes",
};

// 저장소를 막은 브라우저에서도 설정 단추는 작동해요. 저장에 실패한 선택은 이 창에서만 기억해요.
const pendingChoices = new Map();
function readChoice(key) {
  if (pendingChoices.has(key)) return pendingChoices.get(key);
  try { return localStorage.getItem(key); } catch { return null; }
}

function saveChoice(key, value) {
  pendingChoices.set(key, value);
  retryChoices();
}

function retryChoices() {
  for (const [key, value] of pendingChoices) {
    try {
      localStorage.setItem(key, value);
      pendingChoices.delete(key);
    } catch {
      // 한 항목을 쓸 수 없어도 다음 항목은 따로 시도해요.
    }
  }
  const warning = document.getElementById("choice-warning");
  if (warning) warning.hidden = !pendingChoices.size;
}

const state = {
  nameMode: readChoice(STORAGE_KEYS.nameMode) || "hanja",
  spoilerShield: readChoice(STORAGE_KEYS.spoiler) !== "0",
  readSize: readChoice(STORAGE_KEYS.size) || "16",
  notesOn: false,   // 인물 설명 · 용어 풀이. 스포일러가 있어서 처음에는 꺼 두고, 서버와 이어진 뒤에만 고른 값을 따라요
  counts: {},
  activeTab: "forum",

  // 캐시 데이터
  forumData: null,
  graphData: null,
  codexData: null,
  glossaryData: null,
  audioData: null,
  storyIndex: new Map(),

  // 포럼 상태
  forumKind: "all",
  forumTag: "",
  forumQuery: "",
  selectedForumId: null,

  // 분기 지도 상태
  graphChapter: "all",
  graphQuery: "",
  graphFilters: { choice: false, ending: false, forum: false },
  selectedStoryId: null,
  graphHistory: [],

  // 엔딩·CG 도감 상태
  codexSub: "endings",
  codexQuery: "",
  codexChapter: "all",
  revealedSpoilers: new Set(),

  // 인물·용어 사전 상태
  glossarySub: "speakers",
  glossaryQuery: "",
  glossaryCat: "all",
  glossarySpriteOnly: false,

  // 스탠딩 모달 상태
  spriteSpeaker: null,
  spriteVariantIdx: 0,

  // 오디오 플레이어 상태
  audioSub: "bgm",
  audioQuery: "",
  playlist: [],
  playIndex: -1,
  shuffle: false,
  loopMode: "all", // "all" | "one"
};

// ---------------------------------------------------------------------------
// 유틸리티 & 안전한 DOM 헬퍼 (innerHTML 미사용 원칙으로 XSS 완전 차단)
// ---------------------------------------------------------------------------
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  if (attrs.text && tag === "button" && attrs.class === "chip") {
    const name = document.createElement("span");
    name.className = "chip-label";
    name.textContent = attrs.text;
    node.title = name.textContent;
    node.append(name);
  } else if (attrs.text) node.textContent = attrs.text;
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false || k === "text") continue;
    if (k === "class") node.className = v;
    else if (k === "icon") node.prepend(Look.icon(v, "s"));
    else if (k.startsWith("on") && typeof v === "function") {
      node.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (k === "dataset" && typeof v === "object") {
      for (const [dk, dv] of Object.entries(v)) node.dataset[dk] = dv;
    } else if (k === "style" && typeof v === "object") {
      Object.assign(node.style, v);
    } else {
      node.setAttribute(k, v === true ? "" : String(v));
    }
  }
  for (const ch of children) {
    if (ch === null || ch === undefined || ch === false) continue;
    if (typeof ch === "string" || typeof ch === "number") {
      node.appendChild(document.createTextNode(String(ch)));
    } else if (Array.isArray(ch)) {
      for (const sub of ch) {
        if (sub) node.appendChild(typeof sub === "string" ? document.createTextNode(sub) : sub);
      }
    } else {
      node.appendChild(ch);
    }
  }
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function assetUrl(logicalPath, opts = {}) {
  if (!logicalPath) return "";
  const params = new URLSearchParams({ path: logicalPath });
  if (opts.orig) params.set("orig", "1");
  return `/api/asset?${params.toString()}`;
}

function pickMode(obj, hanjaKey, pinyinKey) {
  if (!obj) return "";
  return state.nameMode === "pinyin" ? (obj[pinyinKey] || obj[hanjaKey] || "") : (obj[hanjaKey] || obj[pinyinKey] || "");
}

function formatBytes(bytes) {
  if (!bytes) return "0 KB";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function appendHighlighted(parent, text, query) {
  if (!query) {
    parent.appendChild(document.createTextNode(text));
    return;
  }
  const low = text.toLowerCase();
  const qLow = query.toLowerCase();
  let pos = 0;
  while (pos < text.length) {
    const idx = low.indexOf(qLow, pos);
    if (idx < 0) {
      parent.appendChild(document.createTextNode(text.slice(pos)));
      break;
    }
    if (idx > pos) parent.appendChild(document.createTextNode(text.slice(pos, idx)));
    parent.appendChild(el("mark", { class: "hl", text: text.slice(idx, idx + query.length) }));
    pos = idx + query.length;
  }
}

function renderRuns(container, runs, highlightQuery = "") {
  for (const run of runs || []) {
    const txt = run[0];
    const color = run[1] || null;
    const varKind = run[2] || null;
    if (txt === "\n") {
      container.appendChild(document.createElement("br"));
      continue;
    }
    if (varKind) {
      const chip = el("span", { class: "var-chip" });
      appendHighlighted(chip, txt, highlightQuery);
      container.appendChild(chip);
      continue;
    }
    if (color) {
      const parts = color.split(",").map((x) => Math.max(0, Math.min(255, parseInt(x, 10) || 0)));
      const span = document.createElement("span");
      span.className = "cc";   // 게임의 어두운 바탕에 맞춘 색이라, 낮 · 밤 어디서나 읽히게 글자색과 섞어요
      span.style.setProperty("--c", `rgb(${parts[0]},${parts[1]},${parts[2]})`);
      appendHighlighted(span, txt, highlightQuery);
      container.appendChild(span);
      continue;
    }
    appendHighlighted(container, txt, highlightQuery);
  }
}

// ---------------------------------------------------------------------------
// 글로벌 컨트롤: 테마 / 이름 표기 / 스포일러 가림막 / 탭 전환
// ---------------------------------------------------------------------------
/** 고른 단추 표시. 갈래(tab)와 켜고 끄는 단추가 이 하나를 써요 */
function mark(btn, on) {
  btn.setAttribute(btn.getAttribute("role") === "tab" ? "aria-selected" : "aria-pressed", on ? "true" : "false");
}

function applyNameMode(mode, save = true) {
  state.nameMode = mode === "pinyin" ? "pinyin" : "hanja";
  if (save) saveChoice(STORAGE_KEYS.nameMode, state.nameMode);
  rerenderActiveView();
}

function applyReadSize(px, save = true) {
  state.readSize = ["16", "18", "20"].includes(String(px)) ? String(px) : "16";
  if (save) saveChoice(STORAGE_KEYS.size, state.readSize);
  document.documentElement.style.setProperty("--read", `${state.readSize}px`);
}

function applySpoilerShield(on, save = true) {
  state.spoilerShield = Boolean(on);
  if (state.spoilerShield) {
    state.revealedSpoilers.clear();
    if (!document.getElementById("lightbox-modal").hidden) closeModals();
  }
  if (save) saveChoice(STORAGE_KEYS.spoiler, state.spoilerShield ? "1" : "0");
  const btn = document.getElementById("btn-spoiler");
  mark(btn, state.spoilerShield);
  btn.replaceChildren(Look.icon(state.spoilerShield ? "blind" : "eye"));
  btn.title = state.spoilerShield ? "뒤쪽 이야기를 가려 뒀어요 · 누르면 보여요" : "다 보여 주고 있어요 · 누르면 가려요";
  document.getElementById("codex-spoiler-hint").textContent = state.spoilerShield
    ? "뒤쪽 이야기는 가려 뒀어요. 가려진 카드를 누르면 그것만 보여요."
    : "가림을 풀어서 엔딩과 그림이 바로 보여요.";
  rerenderActiveView();
}

/** 인물 설명 · 용어 풀이를 켜고 꺼요. 꺼져 있으면 인물의 이름과 그림만 보여요 */
function applyNotes(on) {
  state.notesOn = Boolean(on);
  saveChoice(STORAGE_KEYS.notes, state.notesOn ? "1" : "0");
  if (!state.notesOn) {
    state.glossarySub = "speakers";
    state.glossaryCat = "all";
  }
  paintGlossaryBar();
  rerenderActiveView();
}

const hasNotes = () => Boolean(state.counts.terms || state.counts.notes);

function paintGlossaryBar() {
  const c = state.counts;
  const terms = state.notesOn && c.terms > 0;
  document.getElementById("cnt-glossary").textContent = terms ? `${c.speakers}·${c.terms}` : String(c.speakers ?? "");
  document.querySelector("[data-tab=glossary]").childNodes[1].textContent = terms ? "인물 · 용어 " : "인물 ";
  document.getElementById("tab-glossary").setAttribute("aria-label", terms ? "인물과 용어" : "인물");
  const search = document.getElementById("glossary-search");
  search.setAttribute("aria-label", terms ? "인물과 용어 찾기" : "인물 찾기");
  search.placeholder = `한자 독음 · 중국어 발음 · 원문${state.notesOn ? " · 설명" : ""}에서 찾기`;
  for (const b of document.querySelectorAll("[data-gloss-sub]")) {
    if (b.dataset.glossSub === "terms") b.hidden = !terms;
    b.lastChild.textContent = b.dataset.glossSub === "terms" ? `용어 ${c.terms ?? ""}` : `인물 ${c.speakers ?? ""}`;
    mark(b, b.dataset.glossSub === state.glossarySub);
  }
  document.getElementById("glossary-notes-off").hidden = state.notesOn || !hasNotes();
  const option = document.getElementById("notes-option");
  if (option) {
    option.hidden = !hasNotes();
    option.querySelector("#sw-notes").setAttribute("aria-checked", String(state.notesOn));
  }
}

/** 켤 때는 스포일러가 있다고 먼저 알려요 */
async function askNotes() {
  const yes = await Look.ask({
    title: "스포일러가 있어요",
    groups: [
      ["켜면 보이는 것", [`인물 설명 ${state.counts.notes ?? 0}명`, `용어 풀이 ${state.counts.terms ?? 0}개`]],
      ["미리 알게 될 수 있는 것", ["인물의 정체와 서로의 관계", "숨은 이름과 사건의 뒷이야기"]],
    ],
    note: "게임을 끝까지 본 뒤에 켜는 것이 좋아요. 언제든 다시 끌 수 있어요.",
    no: "취소",
    yes: "켜기",
    danger: false,
  });
  if (yes && hasNotes()) applyNotes(true);
  openSettings();
  document.getElementById("sw-notes")?.focus({ focusVisible: false });
}

/** 보기 설정 창: 색 · 낮밤 · 이름 표기 · 가리기 · 설명 · 글자 크기 */
function openSettings() {
  const chips = (name, values, now, pick) => {
    const box = el("div", { class: "chips", role: "group", "aria-label": name });
    for (const [v, text] of values) {
      box.append(el("button", { type: "button", class: "chip", "aria-pressed": String(v === now), text, onclick: (e) => {
        for (const b of box.children) mark(b, b === e.currentTarget);
        pick(v);
      } }));
    }
    return Look.group(name, box);
  };
  const sw = el("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(state.spoilerShield), "aria-label": "뒤쪽 이야기 가리기", onclick: () => {
    applySpoilerShield(!state.spoilerShield);
    sw.setAttribute("aria-checked", String(state.spoilerShield));
  } });
  Look.dialog("보기 설정", [
    ...Look.lookPicker(),
    el("p", { class: "hint", id: "choice-warning", role: "status", hidden: !pendingChoices.size, text: "브라우저에 저장하지 못한 설정은 이 창에서만 유지돼요." }),
    chips("인물 이름 표기", [["hanja", "한국 한자 독음"], ["pinyin", "중국어 발음"]], state.nameMode, applyNameMode),
    chips("읽는 글자 크기", [["16", "보통"], ["18", "크게"], ["20", "아주 크게"]], state.readSize, applyReadSize),
    el("div", { class: "opt" }, el("button", { type: "button", class: "help", "data-help": "아직 안 본 장의 글과 그림을 흐리게 해요. 끄면 끝까지 다 보여요." }, el("span", { text: "뒤쪽 이야기 가리기" })), sw),
    el("div", { class: "opt", id: "notes-option", hidden: !hasNotes() },
          el("button", { type: "button", class: "help", "data-help": "인물이 어떤 사람인지, 낯선 말이 무슨 뜻인지 보여요. 스포일러가 있어서 처음에는 꺼 뒀어요." }, el("span", { text: "인물 설명 · 용어 풀이" })),
          el("button", { type: "button", id: "sw-notes", class: "switch", role: "switch", "aria-checked": String(state.notesOn), "aria-label": "인물 설명과 용어 풀이 보기(스포일러 있음)", onclick: (e) => {
            if (state.notesOn) {
              applyNotes(false);
              e.currentTarget.setAttribute("aria-checked", "false");
            } else askNotes();
          } })),
  ].filter(Boolean));
}

const loadTab = { forum: ensureForumLoaded, graph: ensureGraphLoaded, codex: ensureCodexLoaded,
  glossary: ensureGlossaryLoaded, audio: ensureAudioLoaded };
const loadingTabs = new Map();
let tabTurn = 0;
async function switchTab(tabName) {
  if (!Object.hasOwn(loadTab, tabName)) return false;
  const turn = ++tabTurn;
  state.activeTab = tabName;
  document.querySelectorAll(".tab-btn").forEach((b) => {
    const active = b.dataset.tab === tabName;
    mark(b, active);
    b.tabIndex = active ? 0 : -1;
    if (active) b.scrollIntoView({ block: "nearest", inline: "center" });
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    const active = p.id === `tab-${tabName}`;
    p.hidden = !active;
  });

  if (!loadingTabs.has(tabName)) {
    loadingTabs.set(tabName, loadTab[tabName]().finally(() => loadingTabs.delete(tabName)));
  }
  const panel = document.getElementById(`tab-${tabName}`);
  panel.querySelector(".tab-retry")?.remove();
  try {
    await loadingTabs.get(tabName);
  } catch {
    if (turn === tabTurn) panel.prepend(el("button", { class: "chip tab-retry", type: "button",
      text: "자료를 열지 못했어요 · 다시 불러오기", onclick: () => switchTab(tabName) }));
    return false;
  }
  if (turn !== tabTurn) return false;
  rerenderActiveView();
  return true;
}

function rerenderActiveView() {
  if (state.activeTab === "forum" && state.forumData) {
    renderForumList();
    if (state.selectedForumId !== null) renderForumDetail(state.selectedForumId);
  } else if (state.activeTab === "graph" && state.graphData) {
    renderGraphList();
    if (state.selectedStoryId !== null) renderGraphDetail(state.selectedStoryId);
  } else if (state.activeTab === "codex" && state.codexData) {
    renderCodex();
  } else if (state.activeTab === "glossary" && state.glossaryData) {
    renderGlossary();
  } else if (state.activeTab === "audio" && state.audioData) {
    renderAudioList();
  }
  if (state.spriteSpeaker) {
    renderSpriteModal();
  }
}

// ---------------------------------------------------------------------------
// 데이터 로딩
// ---------------------------------------------------------------------------
async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`불러오기 실패 (${res.status}): ${url}`);
  return res.json();
}

async function loadHealth() {
  const line = document.getElementById("health-badge");
  const lamp = (cls) => el("i", { class: `lamp ${cls}` });
  try {
    const h = await fetchJson("/api/health");
    const c = h.counts || {};
    document.getElementById("cnt-forum").textContent = String(c.forum_stories ?? 150);
    document.getElementById("cnt-graph").textContent = String(c.graph_stories ?? 512);
    document.getElementById("cnt-codex").textContent = `${c.endings ?? 19}·${c.cgs ?? 125}`;
    state.counts = c;
    state.notesOn = hasNotes() && readChoice(STORAGE_KEYS.notes) === "1";   // 설명이 없는 옛 한패면 끈 채예요
    paintGlossaryBar();
    if (state.activeTab === "glossary") rerenderActiveView();   // 기다리는 동안 인물 탭을 먼저 연 때예요
    document.getElementById("cnt-audio").textContent = String(c.bgm ?? 71);
    line.replaceChildren(lamp(""), h.steam_connected ? "게임과 이어졌어요" : "백업에서 읽고 있어요");
  } catch (err) {
    state.counts = {};
    state.notesOn = false;   // 스위치를 못 보여 주는 동안은 스포일러도 안 보여요. 고른 값은 남아서 다시 이어지면 돌아와요
    paintGlossaryBar();
    if (state.activeTab === "glossary") rerenderActiveView();
    line.replaceChildren(lamp("warn"), "이어지지 않았어요 ", el("button", { type: "button", class: "chip", text: "다시 연결", onclick: async (event) => {
      event.currentTarget.disabled = true;
      retryChoices();
      await loadHealth();
    } }));
  }
}

async function ensureForumLoaded() {
  if (state.forumData) return;
  state.forumData = await fetchJson("/data/forum.json");
  const bk = state.forumData.meta.by_kind || {};
  document.getElementById("fkind-all").textContent = String(state.forumData.meta.total_stories);
  document.getElementById("fkind-forum").textContent = String(bk.forum || 0);
  document.getElementById("fkind-dm").textContent = String(bk.dm || 0);
  document.getElementById("fkind-other").textContent = String((bk.special || 0) + (bk.letter || 0));

  // 말머리 칩 구성
  const tags = new Set();
  for (const s of state.forumData.stories) {
    if (s.kind === "forum" && s.tag) tags.add(s.tag);
  }
  const wrap = document.getElementById("forum-tag-chips");
  clear(wrap);
  const mkChip = (label, val) =>
    el("button", {
      type: "button",
      class: "chip",
      "aria-pressed": String(state.forumTag === val),
      text: label,
      dataset: { ftag: val },
      onclick: () => {
        state.forumTag = val;
        wrap.querySelectorAll(".chip").forEach((b) => mark(b, b.dataset.ftag === val));
        renderForumList();
      },
    });
  wrap.appendChild(mkChip("말머리 전체", ""));
  for (const t of Array.from(tags)) wrap.appendChild(mkChip(t, t));

  if (state.selectedForumId === null && state.forumData.stories.length > 0) {
    const firstForum = state.forumData.stories.find((s) => s.kind === "forum") || state.forumData.stories[0];
    state.selectedForumId = firstForum.story_id;
  }
}

async function ensureGraphLoaded() {
  if (state.graphData) return;
  state.graphData = await fetchJson("/data/graph.json");
  state.storyIndex.clear();
  for (const st of state.graphData.stories) {
    state.storyIndex.set(st.story_id, st);
  }
  const sel = document.getElementById("graph-chapter-select");
  clear(sel);
  sel.appendChild(el("option", { value: "all", text: `전체 챕터 (${state.graphData.stories.length})` }));
  for (const ch of state.graphData.chapters) {
    sel.appendChild(el("option", { value: ch.id, text: `${ch.title} (${ch.count})` }));
  }
  if (state.selectedStoryId === null && state.graphData.stories.length > 0) {
    state.selectedStoryId = state.graphData.stories[0].story_id;
  }
}

async function ensureCodexLoaded() {
  if (state.codexData) return;
  state.codexData = await fetchJson("/data/endings_codex.json");
  const sel = document.getElementById("codex-chapter-filter");
  clear(sel);
  sel.appendChild(el("option", { value: "all", text: "전체 챕터" }));
  const seen = new Map();
  for (const it of [...state.codexData.endings, ...state.codexData.cgs]) {
    if (!seen.has(it.chapter_id)) seen.set(it.chapter_id, it.chapter_title);
  }
  for (const [id, title] of seen.entries()) {
    sel.appendChild(el("option", { value: id, text: title }));
  }
}

async function ensureGlossaryLoaded() {
  if (state.glossaryData) return;
  state.glossaryData = await fetchJson("/data/glossary.json");
}

async function ensureAudioLoaded() {
  if (state.audioData) return;
  state.audioData = await fetchJson("/data/audio.json");
}

// ---------------------------------------------------------------------------
// TAB 1: 두칠 포럼 아카이브
// ---------------------------------------------------------------------------
function getFilteredForumStories() {
  const q = state.forumQuery.trim().toLowerCase();
  const out = [];
  for (const s of state.forumData.stories) {
    if (state.forumKind === "forum" && s.kind !== "forum") continue;
    if (state.forumKind === "dm" && s.kind !== "dm") continue;
    if (state.forumKind === "other" && s.kind !== "special" && s.kind !== "letter") continue;
    if (state.forumTag && s.tag !== state.forumTag) continue;

    let hitCount = 0;
    if (q) {
      const titleH = (s.title_hanja || "").toLowerCase();
      const titleP = (s.title_pinyin || "").toLowerCase();
      const nameZ = (s.name_zh || "").toLowerCase();
      const tagL = (s.tag || "").toLowerCase();
      const partL = (s.part_label || "").toLowerCase();
      const metaHit =
        titleH.includes(q) || titleP.includes(q) || nameZ.includes(q) || tagL.includes(q) || partL.includes(q);
      for (const m of s.messages) {
        const txt = (state.nameMode === "pinyin" ? m.text_pinyin : m.text_hanja) || "";
        const snd = (state.nameMode === "pinyin" ? m.sender_pinyin : m.sender_hanja) || "";
        if (txt.toLowerCase().includes(q) || snd.toLowerCase().includes(q) || (m.sender_zh || "").toLowerCase().includes(q)) {
          hitCount++;
        }
      }
      if (!metaHit && hitCount === 0) continue;
    }
    out.push({ story: s, hitCount });
  }
  return out;
}

function renderForumList() {
  if (!state.forumData) return;
  const listEl = document.getElementById("forum-list");
  const infoEl = document.getElementById("forum-match-info");
  const filtered = getFilteredForumStories();
  const q = state.forumQuery.trim();

  infoEl.textContent = q
    ? `검색 결과 ${filtered.length}개`
    : `표시 중 ${filtered.length} / 전체 ${state.forumData.stories.length}개`;

  clear(listEl);
  if (filtered.length === 0) {
    listEl.appendChild(el("div", { class: "empty-state", text: "찾는 글이 없어요." }));
    return;
  }

  const frag = document.createDocumentFragment();
  for (const { story: s, hitCount } of filtered) {
    const title = pickMode(s, "title_hanja", "title_pinyin");
    const isSel = s.story_id === state.selectedForumId;
    const item = el(
      "button",
      {
        type: "button",
        class: `list-item${isSel ? " is-selected" : ""}`,
        role: "option",
        "aria-selected": isSel ? "true" : "false",
        onclick: () => {
          state.selectedForumId = s.story_id;
          document.getElementById("forum-layout").classList.add("mobile-show-detail");
          renderForumList();
          renderForumDetail(s.story_id);
        },
      },
      el(
        "div",
        { class: "list-item-top" },
        el("span", { class: "tag-pill", text: s.tag || (s.kind === "forum" ? "포럼" : s.kind) }),
        s.badge ? el("span", { class: "tag-pill live", text: s.badge }) : null,
        el("span", { class: "list-item-meta", text: `메시지 ${s.message_count}` })
      ),
      el("div", { class: "list-item-title" }),
      el(
        "div",
        { class: "list-item-meta" },
        s.part_label ? el("span", { class: "tag-pill gold", text: s.part_label }) : null,
        el("span", { text: `#${s.story_id} · ${s.chapter_title}` }),
        hitCount > 0 ? el("span", { class: "tag-pill", text: `본문 ${hitCount}건 일치` }) : null
      )
    );
    appendHighlighted(item.querySelector(".list-item-title"), title, q);
    frag.appendChild(item);
  }
  listEl.appendChild(frag);
}

function renderForumDetail(storyId) {
  if (!state.forumData) return;
  const s = state.forumData.stories.find((x) => x.story_id === storyId);
  const reader = document.getElementById("forum-reader");
  clear(reader);
  if (!s) {
    reader.appendChild(el("div", { class: "empty-state", text: "글을 골라 주세요." }));
    return;
  }

  const q = state.forumQuery.trim();
  const title = pickMode(s, "title_hanja", "title_pinyin");

  const backBtn = el("button", {
    type: "button",
    class: "btn mobile-back-btn",
    icon: "back",
    text: "목록으로",
    onclick: () => document.getElementById("forum-layout").classList.remove("mobile-show-detail"),
  });

  const header = el("div", { class: "thread-header" }, backBtn);

  if (s.banner) {
    header.appendChild(
      el("img", {
        class: "thread-banner", role: "button", tabindex: 0,
        src: assetUrl(s.banner),
        alt: `${title} 게시글 배너`,
        loading: "lazy",
        onclick: () => openLightbox(assetUrl(s.banner), title, `${s.tag} · ${s.chapter_title}`),
      })
    );
  }

  header.appendChild(
    el(
      "div",
      { class: "thread-title-row" },
      el(
        "div",
        {},
        el(
          "div",
          { class: "tags", style: { marginBottom: "6px" } },
          s.tag ? el("span", { class: "tag-pill", text: s.tag }) : null,
          s.badge ? el("span", { class: "tag-pill live", text: s.badge }) : null,
          s.part_label ? el("span", { class: "tag-pill gold", text: s.part_label }) : null,
          el("span", { class: "tag-pill", text: `스토리 #${s.story_id}` }),
          el("span", { class: "tag-pill", text: s.chapter_title })
        ),
        el("h2", { class: "thread-title", text: title })
      ),
      el("button", {
        type: "button",
        class: "btn",
        icon: "branch",
        text: "분기에서 보기",
        onclick: () => jumpToStoryInGraph(s.story_id),
      })
    )
  );

  if (s.participants && s.participants.length > 0) {
    const pRow = el("div", { class: "participant-row" });
    for (const p of s.participants.slice(0, 14)) {
      pRow.appendChild(el("span", { class: "tag-pill gold", text: pickMode(p, "ko_hanja", "ko_pinyin") }));
    }
    if (s.participants.length > 14) {
      pRow.appendChild(el("span", { class: "tag-pill", text: `외 ${s.participants.length - 14}명` }));
    }
    header.appendChild(pRow);
  }

  reader.appendChild(header);

  const stream = el("div", { class: "msg-stream" });
  const firstAuthor = s.messages.find((m) => m.align !== "center")?.sender_zh || "";

  if (s.kind === "letter") {
    const sheet = el("article", { class: "msg-letter-sheet" });
    for (const m of s.messages) {
      const runs = state.nameMode === "pinyin" ? m.runs_pinyin : m.runs_hanja;
      const p = el("div", { class: "msg-body" });
      if (m.sender_zh && m.sender_zh !== "提示") {
        p.appendChild(el("strong", { text: `${pickMode(m, "sender_hanja", "sender_pinyin")}: ` }));
      }
      renderRuns(p, runs, q);
      if (m.thumb) p.appendChild(makeMsgThumb(m, title));
      sheet.appendChild(p);
    }
    stream.appendChild(sheet);
  } else if (s.kind === "forum") {
    let floor = 0;
    for (const m of s.messages) {
      const isSys = m.align === "center" || m.sender_zh === "提示";
      if (!isSys) floor++;
      const senderName = pickMode(m, "sender_hanja", "sender_pinyin");
      const runs = state.nameMode === "pinyin" ? m.runs_pinyin : m.runs_hanja;
      const isOp = !isSys && m.sender_zh === firstAuthor;

      const card = el("article", {
        class: `msg-forum-card${isOp ? " is-op" : ""}${isSys ? " is-system" : ""}`,
      });

      if (!isSys) {
        const authorBox = el("div", { class: "msg-author" });
        if (m.avatar) {
          authorBox.appendChild(el("img", { class: "msg-avatar", src: assetUrl(m.avatar), alt: "", loading: "lazy" }));
        }
        authorBox.appendChild(el("span", { text: senderName || "익명" }));
        if (isOp) authorBox.appendChild(el("span", { class: "tag-pill", text: "글쓴이" }));
        if (m.sender_zh === "\\t[1]") authorBox.appendChild(el("span", { class: "tag-pill gold", text: "나" }));

        card.appendChild(el("div", { class: "msg-head" }, authorBox, el("span", { class: "msg-floor", text: `#${floor}층` })));
      }

      const bodyEl = el("div", { class: "msg-body" });
      if (m.type === "image" && m.thumb) {
        bodyEl.appendChild(makeMsgThumb(m, `${title} — ${senderName}`));
      } else {
        renderRuns(bodyEl, runs, q);
      }
      card.appendChild(bodyEl);
      stream.appendChild(card);
    }
  } else {
    // DM / 특수채팅 말풍선
    for (const m of s.messages) {
      const senderName = pickMode(m, "sender_hanja", "sender_pinyin");
      const runs = state.nameMode === "pinyin" ? m.runs_pinyin : m.runs_hanja;
      const row = el("div", { class: `msg-bubble-row align-${m.align}` });

      if (m.align !== "center" && m.avatar) {
        row.appendChild(el("img", { class: "msg-avatar", src: assetUrl(m.avatar), alt: "", loading: "lazy" }));
      }
      const bubble = el("div", { class: "msg-bubble" });
      if (m.align !== "center" && senderName) {
        bubble.appendChild(el("div", { class: "msg-sender-label", text: senderName }));
      }
      const bodyEl = el("div", { class: "msg-body" });
      if (m.type === "image" && m.thumb) {
        bodyEl.appendChild(makeMsgThumb(m, `${title} — ${senderName}`));
      } else {
        renderRuns(bodyEl, runs, q);
      }
      bubble.appendChild(bodyEl);
      row.appendChild(bubble);
      stream.appendChild(row);
    }
  }

  reader.appendChild(stream);
}

function makeMsgThumb(m, caption) {
  const fullPath = m.img || m.thumb;
  return el(
    "button",
    {
      type: "button",
      class: "msg-thumb-btn",
      title: "클릭해서 크게 보기",
      onclick: () => openLightbox(assetUrl(fullPath), caption, fullPath),
    },
    el("img", {
      class: "msg-thumb-img",
      src: assetUrl(m.thumb),
      alt: "첨부 이미지",
      loading: "lazy",
    })
  );
}

// ---------------------------------------------------------------------------
// TAB 2: 분기 지도 & 스토리 탐색 (512개 스토리)
// ---------------------------------------------------------------------------
function getStoryDepth(st) {
  let depth = 0;
  let cur = st;
  const seen = new Set([st.story_id]);
  while (cur && cur.parent_id && !seen.has(cur.parent_id) && depth < 4) {
    seen.add(cur.parent_id);
    cur = state.storyIndex.get(cur.parent_id);
    if (cur) depth++;
  }
  return depth;
}

function renderGraphList() {
  if (!state.graphData) return;
  const listEl = document.getElementById("graph-list");
  const infoEl = document.getElementById("graph-match-info");
  const q = state.graphQuery.trim().toLowerCase();

  const filtered = state.graphData.stories.filter((st) => {
    if (state.graphChapter !== "all" && st.chapter_id !== state.graphChapter) return false;
    if (state.graphFilters.choice && st.choice_count === 0) return false;
    if (state.graphFilters.ending && st.endings.length === 0 && st.cgs.length === 0) return false;
    if (state.graphFilters.forum && !st.has_forum) return false;
    if (q) {
      const hitMeta =
        String(st.story_id) === q ||
        `#${st.story_id}` === q ||
        st.name_hanja.toLowerCase().includes(q) ||
        st.name_pinyin.toLowerCase().includes(q) ||
        st.name_zh.toLowerCase().includes(q) ||
        st.chapter_title.toLowerCase().includes(q);
      if (hitMeta) return true;
      if (hideGraphChoices(st)) return false;
      for (const cb of st.choices) {
        for (const o of cb.options) {
          if (o.hanja.toLowerCase().includes(q) || o.pinyin.toLowerCase().includes(q)) return true;
        }
      }
      return false;
    }
    return true;
  });

  infoEl.textContent = `표시 중 ${filtered.length} / 전체 ${state.graphData.stories.length}개 스토리`;
  clear(listEl);

  if (filtered.length === 0) {
    listEl.appendChild(el("div", { class: "empty-state", text: "조건에 맞는 스토리가 없어요." }));
    return;
  }

  const frag = document.createDocumentFragment();
  let lastCh = "";
  for (const st of filtered) {
    if (st.chapter_id !== lastCh) {
      lastCh = st.chapter_id;
      frag.appendChild(el("div", { class: "tree-chapter-divider", text: st.chapter_title }));
    }
    const depth = getStoryDepth(st);
    const isSel = st.story_id === state.selectedStoryId;
    const title = pickMode(st, "name_hanja", "name_pinyin");

    const item = el(
      "button",
      {
        type: "button",
        class: `list-item story-tree-item${st.is_folder ? " is-folder" : ""}${isSel ? " is-selected" : ""}`,
        style: { marginLeft: `${depth * 10}px`, width: `calc(100% - ${depth * 10}px)` },
        onclick: () => selectStoryNode(st.story_id, true),
      },
      el(
        "div",
        { class: "list-item-top" },
        el("span", { class: "list-item-title", icon: st.is_folder ? "folder" : null, text: `#${st.story_id} ${title}` }),
        el(
          "span",
          { class: "list-item-meta" },
          st.endings.length ? el("span", { class: "tag-pill live", icon: "scroll", title: "엔딩", text: String(st.endings.length) }) : null,
          st.cgs.length ? el("span", { class: "tag-pill gold", icon: "eye", title: "그림", text: String(st.cgs.length) }) : null,
          st.has_forum ? el("span", { class: "tag-pill", icon: "chat", title: "포럼 글이 있어요" }) : null,
          st.choice_count ? el("span", { class: "tag-pill", icon: "branch", title: "선택지", text: String(st.choice_count) }) : null
        )
      ),
      !st.is_folder
        ? el("div", {
            class: "list-item-meta",
            text: `대사 ${st.dialogue_count} · 들어옴 ${st.incoming.length} · 나감 ${st.jumps_to.length + st.calls_to.length}`,
          })
        : null
    );
    frag.appendChild(item);
  }
  listEl.appendChild(frag);
}

function selectStoryNode(storyId, pushHistory = true) {
  state.selectedStoryId = storyId;
  if (pushHistory) {
    if (state.graphHistory[state.graphHistory.length - 1] !== storyId) {
      state.graphHistory.push(storyId);
      if (state.graphHistory.length > 14) state.graphHistory.shift();
    }
  }
  document.getElementById("graph-layout").classList.add("mobile-show-detail");
  renderGraphList();
  renderGraphDetail(storyId);
}

function isLateChapterSpoiler(chapterId) {
  return typeof chapterId !== "string" || /^ch(?:[2-9]|\d{2,})(?:_|$)/.test(chapterId);
}

function hideGraphChoices(st) {
  return state.spoilerShield && !state.revealedSpoilers.has(`graph_${st.story_id}`) &&
    (st.endings.length > 0 || isLateChapterSpoiler(st.chapter_id));
}

function renderGraphDetail(storyId) {
  const detail = document.getElementById("graph-detail");
  clear(detail);
  const st = state.storyIndex.get(storyId);
  if (!st) {
    detail.appendChild(el("div", { class: "empty-state", text: "스토리를 선택해 주세요." }));
    return;
  }

  detail.appendChild(
    el("button", {
      type: "button",
      class: "btn mobile-back-btn",
      icon: "back",
      text: "목록으로",
      onclick: () => document.getElementById("graph-layout").classList.remove("mobile-show-detail"),
    })
  );

  // 이동 발자취 빵부스러기
  if (state.graphHistory.length > 1) {
    const bc = el("div", { class: "graph-breadcrumbs" }, el("span", { text: "이동 기록:" }));
    for (const hid of state.graphHistory) {
      const hst = state.storyIndex.get(hid);
      if (!hst) continue;
      bc.appendChild(
        el("button", {
          type: "button",
          class: "chip",
          text: `#${hid} ${pickMode(hst, "name_hanja", "name_pinyin")}`,
          onclick: () => selectStoryNode(hid, false),
        })
      );
    }
    detail.appendChild(bc);
  }

  const title = pickMode(st, "name_hanja", "name_pinyin");
  const parentSt = st.parent_id ? state.storyIndex.get(st.parent_id) : null;

  // 상단 히어로 카드
  const quickBtns = el("div", { class: "tags" });
  if (st.has_forum) {
    quickBtns.appendChild(
      el("button", {
        type: "button",
        class: "btn pri",
        icon: "chat",
        text: "포럼 글 보기",
        onclick: () => jumpToForumStory(st.story_id),
      })
    );
  }
  if (parentSt) {
    quickBtns.appendChild(
      el("button", {
        type: "button",
        class: "btn",
        text: `윗갈래: #${parentSt.story_id} ${pickMode(parentSt, "name_hanja", "name_pinyin")}`,
        onclick: () => selectStoryNode(parentSt.story_id, true),
      })
    );
  }

  detail.appendChild(
    el(
      "div",
      { class: "graph-hero" },
      el(
        "div",
        { class: "graph-hero-top" },
        el(
          "div",
          {},
          el(
            "div",
            { class: "tags", style: { marginBottom: "6px" } },
            el("span", { class: "tag-pill", text: `스토리 #${st.story_id}` }),
            el("span", { class: "tag-pill gold", text: st.chapter_title }),
            el("span", { class: "tag-pill", text: `원제: ${st.name_zh}` })
          ),
          el("h2", { text: title })
        ),
        quickBtns
      ),
      el(
        "div",
        { class: "stat-pills" },
        el("span", { class: "tag-pill", text: `이벤트 ${st.event_count.toLocaleString()}` }),
        el("span", { class: "tag-pill", text: `대사 ${st.dialogue_count.toLocaleString()}` }),
        st.chat_count ? el("span", { class: "tag-pill", text: `채팅 ${st.chat_count}` }) : null,
        el("span", { class: "tag-pill", text: `선택지 ${st.choice_count}` }),
        st.endings.length ? el("span", { class: "tag-pill live", text: `엔딩 ${st.endings.join(", ")}` }) : null,
        st.cgs.length ? el("span", { class: "tag-pill gold", text: `그림 ${st.cgs.length}장` }) : null
      )
    )
  );

  // 3열 인터랙티브 플로우 그리드: 들어오는 길 | 선택지·조건·연결 | 나가는 길
  const flowGrid = el("div", { class: "graph-flow-grid" });

  // 1) 들어오는 길
  const inCol = el(
    "div",
    { class: "flow-col" },
    el("h3", { class: "flow-col-title", text: `들어오는 길 (${st.incoming.length})` })
  );
  if (st.incoming.length === 0) {
    inCol.appendChild(el("div", { class: "match-info", text: "여기로 오는 스토리가 없어요." }));
  } else {
    for (const edge of st.incoming) {
      const src = state.storyIndex.get(edge.story_id);
      if (!src) continue;
      inCol.appendChild(makeNodeLinkCard(src, edge.kind === "jump" ? "이어지는 길" : "들렀다 오는 길", edge.count));
    }
  }

  // 2) 중앙: 선택지 + 분기 조건 + 연결된 BGM/엔딩/CG
  const midCol = el("div", { class: "flow-col" });
  const spKey = `graph_${st.story_id}`;
  const shouldHideSpoiler = hideGraphChoices(st);

  midCol.appendChild(el("h3", { class: "flow-col-title", text: `선택지 (${st.choices.length}) · 조건 (${st.conditions.length})` }));

  const midBody = el("div", {
    class: `spoiler-box${shouldHideSpoiler ? " is-hidden" : ""}`,
    style: { display: "flex", flexDirection: "column", gap: "10px" },
  });
  const midInner = el("div", {
    class: "spoiler-blur",
    inert: shouldHideSpoiler, "aria-hidden": shouldHideSpoiler ? "true" : null,
    style: { display: "flex", flexDirection: "column", gap: "8px" },
  });

  if (st.choices.length > 0) {
    st.choices.forEach((cb, ci) => {
      const block = el(
        "div",
        { class: "choice-block" },
        el("div", { class: "match-info", text: `선택지 묶음 ${ci + 1}` })
      );
      for (const opt of cb.options) {
        const optEl = el("div", { class: "choice-option", text: pickMode(opt, "hanja", "pinyin") });
        if (opt.cond) optEl.appendChild(el("div", { class: "choice-cond", text: `조건: ${opt.cond}` }));
        block.appendChild(optEl);
      }
      midInner.appendChild(block);
    });
  } else {
    midInner.appendChild(el("div", { class: "match-info", text: "고르는 곳이 없는 스토리예요." }));
  }

  if (st.conditions.length > 0) {
    midInner.appendChild(el("h4", { text: "갈라지는 조건" }));
    for (const c of st.conditions.slice(0, 12)) {
      midInner.appendChild(el("div", { class: "cond-row", text: pickMode(c, "hanja", "pinyin") }));
    }
  }

  if (st.children && st.children.length > 0) {
    midInner.appendChild(el("h4", { text: `하위 스토리 (${st.children.length})` }));
    const chWrap = el("div", { class: "chips" });
    for (const cid of st.children.slice(0, 30)) {
      const cst = state.storyIndex.get(cid);
      if (!cst) continue;
      chWrap.appendChild(
        el("button", {
          type: "button",
          class: "chip",
          text: `#${cid} ${pickMode(cst, "name_hanja", "name_pinyin")}`,
          onclick: () => selectStoryNode(cid, true),
        })
      );
    }
    midInner.appendChild(chWrap);
  }

  midBody.appendChild(midInner);
  if (shouldHideSpoiler) {
    midBody.appendChild(
      el("button", {
        type: "button",
        class: "spoiler-overlay",
        icon: "blind",
        text: "뒤쪽 이야기라 가려 뒀어요 · 눌러서 보기",
        onclick: () => {
          state.revealedSpoilers.add(spKey);
          renderGraphDetail(storyId);
        },
      })
    );
  }
  midCol.appendChild(midBody);

  // 연결된 BGM 바로 재생 버튼
  if (st.bgms && st.bgms.length > 0) {
    midCol.appendChild(el("h4", { text: `이 스토리의 음악 (${st.bgms.length})` }));
    const bgmWrap = el("div", { class: "chips" });
    for (const bpath of st.bgms) {
      const stem = bpath.split("/").pop().replace(/\.mp3$/i, "");
      bgmWrap.appendChild(
        el("button", {
          type: "button",
          class: "chip",
          icon: "play",
          text: stem,
          onclick: () => playTrackByPath(bpath),
        })
      );
    }
    midCol.appendChild(bgmWrap);
  }

  // 3) 나가는 길
  const outTotal = st.jumps_to.length + st.calls_to.length;
  const outCol = el(
    "div",
    { class: "flow-col" },
    el("h3", { class: "flow-col-title", text: `나가는 길 (${outTotal})` })
  );
  if (outTotal === 0) {
    outCol.appendChild(el("div", { class: "match-info", text: "여기서 나가는 스토리가 없어요." }));
  } else {
    for (const edge of st.jumps_to) {
      const dst = state.storyIndex.get(edge.story_id);
      if (dst) outCol.appendChild(makeNodeLinkCard(dst, "이어지는 길", edge.count));
    }
    for (const edge of st.calls_to) {
      const dst = state.storyIndex.get(edge.story_id);
      if (dst) outCol.appendChild(makeNodeLinkCard(dst, "들렀다 오는 길", edge.count));
    }
  }

  flowGrid.append(inCol, midCol, outCol);
  detail.appendChild(flowGrid);
}

function makeNodeLinkCard(st, kindLabel, count) {
  return el(
    "button",
    {
      type: "button",
      class: "node-link-card",
      onclick: () => selectStoryNode(st.story_id, true),
    },
    el(
      "div",
      { class: "list-item-top" },
      el("span", { class: "tag-pill", text: kindLabel }),
      el("span", { class: "match-info", text: count > 1 ? `${count}회` : `#${st.story_id}` })
    ),
    el("div", { class: "list-item-title", text: `#${st.story_id} ${pickMode(st, "name_hanja", "name_pinyin")}` }),
    el("div", { class: "match-info", text: st.chapter_title })
  );
}

async function jumpToStoryInGraph(storyId) {
  if (!await switchTab("graph")) return;
  selectStoryNode(storyId, true);
}

async function jumpToForumStory(storyId) {
  if (!await switchTab("forum")) return;
  state.selectedForumId = storyId;
  state.forumKind = "all";
  state.forumTag = "";
  state.forumQuery = "";
  document.getElementById("forum-search").value = "";
  document.querySelectorAll("#forum-kind-pills .chip").forEach((b) => mark(b, b.dataset.fkind === "all"));
  document.querySelectorAll("[data-ftag]").forEach((b) => mark(b, b.dataset.ftag === ""));
  renderForumList();
  document.getElementById("forum-layout").classList.add("mobile-show-detail");
  renderForumDetail(storyId);
}

// ---------------------------------------------------------------------------
// TAB 3: 엔딩(19) · CG 도감(125)
// ---------------------------------------------------------------------------
function renderCodex() {
  if (!state.codexData) return;
  const endGrid = document.getElementById("codex-endings-grid");
  const cgGrid = document.getElementById("codex-cgs-grid");
  const isEndings = state.codexSub === "endings";
  endGrid.hidden = !isEndings;
  cgGrid.hidden = isEndings;

  const q = state.codexQuery.trim().toLowerCase();
  const ch = state.codexChapter;

  if (isEndings) {
    clear(endGrid);
    const items = state.codexData.endings.filter((e) => {
      if (ch !== "all" && e.chapter_id !== ch) return false;
      if (!q || String(e.num) === q) return true;
      if (state.spoilerShield && !state.revealedSpoilers.has(`end_${e.num}`)) return false;
      return (
        e.name_hanja.toLowerCase().includes(q) ||
        e.name_pinyin.toLowerCase().includes(q) ||
        e.name_zh.toLowerCase().includes(q) ||
        e.story_name_hanja.toLowerCase().includes(q) ||
        e.hint_hanja.toLowerCase().includes(q)
      );
    });
    const frag = document.createDocumentFragment();
    for (const e of items) {
      const spKey = `end_${e.num}`;
      const hidden = state.spoilerShield && !state.revealedSpoilers.has(spKey);
      const name = pickMode(e, "name_hanja", "name_pinyin");
      const storyName = pickMode(e, "story_name_hanja", "story_name_pinyin");
      const hint = pickMode(e, "hint_hanja", "hint_pinyin");

      const card = el("article", { class: `ending-card spoiler-box${hidden ? " is-hidden" : ""}` });
      const inner = el("div", { class: "spoiler-blur", inert: hidden, "aria-hidden": hidden ? "true" : null,
        style: { display: "flex", flexDirection: "column", flex: "1" } });

      inner.appendChild(
        el(
          "div",
          {
            class: "ending-img-wrap", role: "button", tabindex: 0,
            onclick: () => openLightbox(assetUrl(e.card_path), `엔딩 ${e.num} 【${name}】`, `${e.chapter_title} · #${e.story_id} ${storyName}`, { storyId: e.story_id }),
          },
          el("img", { src: assetUrl(e.card_path), alt: `엔딩 ${e.num} 카드`, loading: "lazy" })
        )
      );

      inner.appendChild(
        el(
          "div",
          { class: "ending-body" },
          el(
            "div",
            { class: "tags" },
            el("span", { class: "tag-pill live", text: `엔딩 ${e.num}` }),
            el("span", { class: "tag-pill", text: e.chapter_title })
          ),
          el("h3", { class: "ending-title", text: `【${name}】` }),
          el("p", { class: "ending-hint", text: hint }),
          el(
            "div",
            { class: "list-item-top", style: { marginTop: "auto", paddingTop: "6px" } },
            el("span", { class: "match-info", text: `#${e.story_id} ${storyName}` }),
            el("button", {
              type: "button",
              class: "chip",
              icon: "branch",
              text: "분기에서 보기",
              onclick: () => jumpToStoryInGraph(e.story_id),
            })
          )
        )
      );

      card.appendChild(inner);
      if (hidden) {
        card.appendChild(
          el("button", {
            type: "button",
            class: "spoiler-overlay",
            icon: "blind",
            text: `엔딩 ${e.num} · 눌러서 보기`,
            onclick: () => {
              state.revealedSpoilers.add(spKey);
              renderCodex();
            },
          })
        );
      }
      frag.appendChild(card);
    }
    endGrid.appendChild(frag);
  } else {
    clear(cgGrid);
    const items = state.codexData.cgs.filter((c) => {
      if (ch !== "all" && c.chapter_id !== ch) return false;
      if (!q || String(c.num) === q || String(c.ex_id) === q) return true;
      if (state.spoilerShield && !state.revealedSpoilers.has(`cg_${c.ex_id}`)) return false;
      return (
        c.name_hanja.toLowerCase().includes(q) ||
        c.name_pinyin.toLowerCase().includes(q) ||
        c.name_zh.toLowerCase().includes(q) ||
        c.story_name_hanja.toLowerCase().includes(q)
      );
    });
    const frag = document.createDocumentFragment();
    for (const c of items) {
      const spKey = `cg_${c.ex_id}`;
      const hidden = state.spoilerShield && !state.revealedSpoilers.has(spKey);
      const name = pickMode(c, "name_hanja", "name_pinyin");
      const storyName = pickMode(c, "story_name_hanja", "story_name_pinyin");

      const card = el("article", { class: `cg-card spoiler-box${hidden ? " is-hidden" : ""}` });
      const inner = el("div", { class: "spoiler-blur", inert: hidden, "aria-hidden": hidden ? "true" : null });

      const frames = [c.full_path, ...(c.extra_paths || [])].filter(Boolean);
      inner.appendChild(
        el(
          "div",
          {
            class: "cg-thumb-wrap", role: "button", tabindex: 0,
            onclick: () =>
              openLightbox(
                assetUrl(c.full_path || c.thumb_path),
                `그림 ${c.num} · ${name}`,
                `${c.chapter_title} · #${c.story_id} ${storyName}`,
                { storyId: c.story_id, frames }
              ),
          },
          el("img", { src: assetUrl(c.thumb_path || c.full_path), alt: hidden ? "" : name, loading: "lazy" })
        )
      );
      inner.appendChild(
        el(
          "div",
          { class: "cg-body" },
          el(
            "div",
            { class: "list-item-top" },
            el("span", { class: "tag-pill gold", text: `#${c.num}` }),
            el("button", {
              type: "button",
              class: "chip",
              text: `#${c.story_id}`,
              onclick: () => jumpToStoryInGraph(c.story_id),
            })
          ),
          el("h3", { class: "cg-title", text: name }),
          el("div", { class: "match-info", text: `${storyName} (${c.name_zh})` })
        )
      );

      card.appendChild(inner);
      if (hidden) {
        card.appendChild(
          el("button", {
            type: "button",
            class: "spoiler-overlay",
            icon: "blind",
            text: `그림 ${c.num} · 눌러서 보기`,
            onclick: () => {
              state.revealedSpoilers.add(spKey);
              renderCodex();
            },
          })
        );
      }
      frag.appendChild(card);
    }
    cgGrid.appendChild(frag);
  }
}

// ---------------------------------------------------------------------------
// TAB 4: 인물(404) · 용어(148) 사전 + 스탠딩 보기 모달
// ---------------------------------------------------------------------------
const CATEGORY_LABELS = {
  all: "전체",
  person: "인물",
  nickname: "닉네임",
  role: "역할",
  unknown: "정체불명",
  system: "시스템",
  folklore: "민속·괴담",
  place: "지명",
  org: "기관·단체",
  forum: "포럼",
  item: "소품·작품",
  title: "호칭",
  ui: "화면 글자",
};

/** 켜 둔 때만 설명을 돌려줘요. 꺼져 있으면 찾기에도 안 걸려요 */
function noteOf(row) {
  return state.notesOn ? pickMode(row, "note_hanja", "note_pinyin") : "";
}

function renderGlossary() {
  if (!state.glossaryData) return;
  const isSpk = !state.notesOn || state.glossarySub === "speakers";
  const source = isSpk ? state.glossaryData.speakers : state.glossaryData.terms;
  document.getElementById("glossary-sprite-only").hidden = !isSpk;

  // 카테고리 칩 갱신
  const catWrap = document.getElementById("glossary-cat-pills");
  const cats = new Map([["all", source.length]]);
  for (const row of source) {
    cats.set(row.category, (cats.get(row.category) || 0) + 1);
  }
  clear(catWrap);
  catWrap.hidden = !state.notesOn;
  cats.delete("");   // 갈래를 모르는 것은 단추를 안 만들어요
  for (const [cat, cnt] of cats.entries()) {
    catWrap.appendChild(
      el("button", {
        type: "button",
        class: "chip",
        "aria-pressed": String(state.glossaryCat === cat),
        text: `${CATEGORY_LABELS[cat] || cat} (${cnt})`,
        onclick: () => {
          state.glossaryCat = cat;
          renderGlossary();
        },
      })
    );
  }

  const q = state.glossaryQuery.trim().toLowerCase();
  const filtered = source.filter((row) => {
    if (state.glossaryCat !== "all" && row.category !== state.glossaryCat) return false;
    if (isSpk && state.glossarySpriteOnly && !row.sprite) return false;
    if (!q) return true;
    return (
      row.ko_hanja.toLowerCase().includes(q) ||
      row.ko_pinyin.toLowerCase().includes(q) ||
      row.zh.toLowerCase().includes(q) ||
      noteOf(row).toLowerCase().includes(q)
    );
  });

  if (isSpk) filtered.sort((a, b) => Boolean(b.sprite) - Boolean(a.sprite));   // 그림 있는 인물부터
  document.getElementById("glossary-match-info").textContent = `표시 중 ${filtered.length} / 전체 ${source.length}건`;
  const grid = document.getElementById("glossary-grid");
  clear(grid);

  const frag = document.createDocumentFragment();
  for (const row of filtered) {
    const mainName = pickMode(row, "ko_hanja", "ko_pinyin");
    const altName = state.nameMode === "pinyin" ? row.ko_hanja : row.ko_pinyin;
    const altLabel = state.nameMode === "pinyin" ? "독음" : "발음";
    const hasSp = isSpk && Boolean(row.sprite);

    const card = el("article", {
      class: `gloss-card${hasSp ? " has-sprite" : ""}`,
      role: hasSp ? "button" : null, tabindex: hasSp ? 0 : null,
      onclick: hasSp ? () => openSpriteModal(row) : null,
    });

    if (hasSp) {
      card.appendChild(
        el(
          "div",
          { class: "gloss-sprite-thumb" },
          el("img", { src: assetUrl(row.sprite), alt: mainName, loading: "lazy" })
        )
      );
    }

    const info = el(
      "div",
      { class: "gloss-info" },
      el(
        "div",
        { class: "list-item-top" },
        el("h3", { class: "gloss-name", text: mainName })
      ),
      el(
        "div",
        { class: "gloss-alt" },
        `원문: ${row.zh}${altName && altName !== mainName ? ` · ${altLabel}: ${altName}` : ""}`
      ),
      el(
        "div",
        { class: "tags" },
        state.notesOn && CATEGORY_LABELS[row.category] ? el("span", { class: "tag-pill gold", text: CATEGORY_LABELS[row.category] }) : null,
        hasSp ? el("span", { class: "tag-pill", text: `그림 ${row.sprite_variants.length}장` }) : null
      ),
      noteOf(row) ? el("p", { class: "gloss-note", text: noteOf(row) }) : null
    );
    card.appendChild(info);
    frag.appendChild(card);
  }
  grid.appendChild(frag);
}

function openSpriteModal(speaker) {
  state.spriteSpeaker = speaker;
  state.spriteVariantIdx = 0;
  renderSpriteModal();
  showPicture(document.getElementById("sprite-modal"));
}

function renderSpriteModal() {
  const sp = state.spriteSpeaker;
  if (!sp) return;
  const variants = sp.sprite_variants && sp.sprite_variants.length ? sp.sprite_variants : [sp.sprite];
  const curPath = variants[state.spriteVariantIdx] || sp.sprite;

  const mainName = pickMode(sp, "ko_hanja", "ko_pinyin");
  document.getElementById("sprite-title").textContent = `${mainName} (${sp.zh})`;
  document.getElementById("sprite-sub").textContent = `그림 ${state.spriteVariantIdx + 1} / ${variants.length}`;
  document.getElementById("sprite-note").textContent = noteOf(sp);

  const stage = document.getElementById("sprite-stage");
  clear(stage);

  stage.appendChild(
    el("figure", { class: "sprite-figure" }, el("img", { src: assetUrl(curPath, { orig: true }), alt: mainName }))
  );

  // 표정/의상 바리에이션 선택 바
  const varWrap = document.getElementById("sprite-variants");
  clear(varWrap);
  variants.forEach((vp, idx) => {
    const stem = vp.split("/").pop().replace(/\.[^.]+$/, "");
    varWrap.appendChild(
      el(
        "button",
        {
          type: "button",
          class: "variant-btn",
          "aria-pressed": String(idx === state.spriteVariantIdx),
          "aria-label": `그림 ${idx + 1}`,
          onclick: () => {
            state.spriteVariantIdx = idx;
            renderSpriteModal();
          },
        },
        el("img", { src: assetUrl(vp), alt: stem, loading: "lazy" }),
      )
    );
  });
}

// ---------------------------------------------------------------------------
// TAB 5: BGM 감상실 & 하단 미니 오디오 플레이어
// ---------------------------------------------------------------------------
function getCurrentAudioTracks() {
  if (!state.audioData) return [];
  return state.audioData[state.audioSub] || [];
}

function renderAudioList() {
  if (!state.audioData) return;
  const listEl = document.getElementById("audio-list");
  const tracks = getCurrentAudioTracks();
  const q = state.audioQuery.trim().toLowerCase();

  const filtered = tracks.filter((t) => {
    if (!q) return true;
    if (t.title_ko.toLowerCase().includes(q) || t.title_zh.toLowerCase().includes(q)) return true;
    return t.stories.some(
      (s) => s.name_hanja.toLowerCase().includes(q) || s.name_pinyin.toLowerCase().includes(q) || String(s.story_id) === q
    );
  });

  document.getElementById("audio-match-info").textContent = `표시 중 ${filtered.length} / 전체 ${tracks.length}곡`;
  clear(listEl);

  const playingTrack = state.playIndex >= 0 ? state.playlist[state.playIndex] : null;
  const frag = document.createDocumentFragment();
  for (const t of filtered) {
    const isNow = playingTrack && playingTrack.path === t.path;
    const card = el("article", { class: `audio-card${isNow ? " is-playing" : ""}` });

    card.appendChild(
      el(
        "div",
        { class: "audio-card-top" },
        el("button", {
          type: "button",
          class: "audio-play-btn",
                    icon: isNow && !audioEl.paused ? "pause" : "play",
          "aria-label": `${t.title_ko} ${isNow && !audioEl.paused ? "멈추기" : "틀기"}`,
          onclick: () => {
            if (isNow) {
              togglePlayPause();
            } else {
              startPlaylist(filtered, filtered.indexOf(t));
            }
          },
        }),
        el(
          "div",
          { class: "audio-meta" },
          el("div", { class: "audio-title", text: `${String(t.num).padStart(2, "0")}. ${t.title_ko}` }),
          el("div", { class: "audio-sub", text: `${t.title_zh} · ${formatBytes(t.size)} · 등장 ${t.story_count}곳` })
        )
      )
    );

    if (t.stories.length > 0) {
      const chips = el("div", { class: "chips" });
      for (const s of t.stories.slice(0, 6)) {
        chips.appendChild(
          el("button", {
            type: "button",
            class: "chip",
            text: `#${s.story_id} ${pickMode(s, "name_hanja", "name_pinyin")}`,
            onclick: () => jumpToStoryInGraph(s.story_id),
          })
        );
      }
      if (t.stories.length > 6) {
        chips.appendChild(el("span", { class: "match-info", text: `외 ${t.stories.length - 6}곳` }));
      }
      card.appendChild(chips);
    } else {
      card.appendChild(el("div", { class: "match-info", text: "나오는 스토리를 못 찾은 곡이에요" }));
    }

    frag.appendChild(card);
  }
  listEl.appendChild(frag);
}

const audioEl = document.getElementById("audio-el");

function startPlaylist(tracks, index = 0) {
  if (!tracks || tracks.length === 0) return;
  state.playlist = [...tracks];
  state.playIndex = Math.max(0, Math.min(index, tracks.length - 1));
  loadAndPlayCurrent();
}

async function playTrackByPath(logicalPath) {
  await ensureAudioLoaded();
  const allBgm = state.audioData.bgm || [];
  const idx = allBgm.findIndex((t) => t.path === logicalPath);
  if (idx >= 0) {
    startPlaylist(allBgm, idx);
    return;
  }
  const single = { num: 0, path: logicalPath, title_ko: logicalPath.split("/").pop(), title_zh: "" };
  startPlaylist([single], 0);
}

function loadAndPlayCurrent() {
  const track = state.playlist[state.playIndex];
  if (!track) return;
  audioEl.src = assetUrl(track.path);
  audioEl.play().catch(() => {});
  updatePlayerUI();
  if (state.activeTab === "audio") renderAudioList();
}

function togglePlayPause() {
  if (!audioEl.src) {
    if (state.audioData && state.audioData.bgm.length) {
      startPlaylist(state.audioData.bgm, 0);
    }
    return;
  }
  if (audioEl.paused) audioEl.play().catch(() => {});
  else audioEl.pause();
  updatePlayerUI();
  if (state.activeTab === "audio") renderAudioList();
}

function playNextTrack() {
  if (!state.playlist.length) return;
  if (state.shuffle && state.playlist.length > 1) {
    let next = state.playIndex;
    while (next === state.playIndex) next = Math.floor(Math.random() * state.playlist.length);
    state.playIndex = next;
  } else {
    state.playIndex = (state.playIndex + 1) % state.playlist.length;
  }
  loadAndPlayCurrent();
}

function playPrevTrack() {
  if (!state.playlist.length) return;
  if (audioEl.currentTime > 3) {
    audioEl.currentTime = 0;
    return;
  }
  state.playIndex = (state.playIndex - 1 + state.playlist.length) % state.playlist.length;
  loadAndPlayCurrent();
}

function updatePlayerUI() {
  const track = state.playlist[state.playIndex];
  const isPlaying = Boolean(track && !audioEl.paused);
  document.getElementById("player-title").textContent = track ? track.title_ko : "";
  document.getElementById("player-sub").textContent = track
    ? `${track.title_zh || track.path} (${state.playIndex + 1}/${state.playlist.length})`
    : "";
  const play = document.getElementById("player-play");
  play.replaceChildren(Look.icon(isPlaying ? "pause" : "play"));
  play.title = isPlaying ? "멈추기" : "틀기";
  play.setAttribute("aria-label", play.title);
  document.getElementById("audio-player").hidden = !track;   // 곡을 틀 때만 나와요
  syncLayoutOffsets();
  mark(document.getElementById("player-shuffle"), state.shuffle);
  const loopBtn = document.getElementById("player-loop");
  loopBtn.replaceChildren(Look.icon(state.loopMode === "one" ? "loop1" : "loop"));
  loopBtn.title = state.loopMode === "one" ? "한 곡 반복 중" : "전체 연속 재생 중";
  mark(loopBtn, state.loopMode === "one");
}

// ---------------------------------------------------------------------------
// 이미지 라이트박스 모달
// ---------------------------------------------------------------------------
function openLightbox(src, title, sub = "", opts = {}) {
  const modal = document.getElementById("lightbox-modal");
  document.getElementById("lightbox-title").textContent = title || "이미지 보기";
  document.getElementById("lightbox-sub").textContent = sub || "";
  const img = document.getElementById("lightbox-img");
  img.src = src;

  const stBtn = document.getElementById("lightbox-story-btn");
  if (opts.storyId) {
    stBtn.hidden = false;
    stBtn.onclick = () => {
      closeModals();
      jumpToStoryInGraph(opts.storyId);
    };
  } else {
    stBtn.hidden = true;
  }

  const framesWrap = document.getElementById("lightbox-frames");
  clear(framesWrap);
  if (opts.frames && opts.frames.length > 1) {
    framesWrap.hidden = false;
    opts.frames.forEach((fp, idx) => {
      framesWrap.appendChild(
        el("button", {
          type: "button",
          class: "chip",
          "aria-pressed": String(idx === 0),
          text: `장면 ${idx + 1}`,
          onclick: (ev) => {
            img.src = assetUrl(fp);
            framesWrap.querySelectorAll(".chip").forEach((b) => mark(b, false));
            mark(ev.currentTarget, true);
          },
        })
      );
    });
  } else {
    framesWrap.hidden = true;
  }

  showPicture(modal);
}

let pictureFocus = null;
let activePicture = null;
function showPicture(modal) {
  if (!activePicture) pictureFocus = document.activeElement;
  if (activePicture && activePicture !== modal) activePicture.hidden = true;
  activePicture = modal;
  modal.hidden = false;
  modal.querySelector(".win-head .ib")?.focus({ preventScroll: true });
}

function closeModals() {
  document.getElementById("lightbox-modal").hidden = true;
  document.getElementById("sprite-modal").hidden = true;
  state.spriteSpeaker = null;
  activePicture = null;
  if (pictureFocus?.isConnected) pictureFocus.focus({ preventScroll: true });
  pictureFocus = null;
}

// ---------------------------------------------------------------------------
// 이벤트 바인딩 & 초기화
// ---------------------------------------------------------------------------
function bindEvents() {
  document.getElementById("btn-settings").addEventListener("click", openSettings);
  document.getElementById("btn-notes-settings").addEventListener("click", openSettings);
  document.getElementById("main-tabs").addEventListener("keydown", (e) => {
    if (!/^Arrow(Left|Right)$/.test(e.key)) return;
    const all = [...document.querySelectorAll(".tab-btn")];
    const next = all[(all.indexOf(document.activeElement) + (e.key === "ArrowRight" ? 1 : -1) + all.length) % all.length];
    next.focus();
    next.click();
  });
  document.getElementById("player-close").addEventListener("click", () => {
    audioEl.pause();
    audioEl.removeAttribute("src");
    state.playlist = [];
    state.playIndex = -1;
    updatePlayerUI();
    if (state.activeTab === "audio") renderAudioList();
  });

  // 스포일러 가림막 토글
  document.getElementById("btn-spoiler").addEventListener("click", () => {
    applySpoilerShield(!state.spoilerShield);
  });

  // 5탭 전환
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Tab 1: 포럼 검색/필터
  const fSearch = document.getElementById("forum-search");
  const fClear = document.getElementById("forum-search-clear");
  fSearch.addEventListener("input", () => {
    state.forumQuery = fSearch.value;
    fClear.hidden = !fSearch.value;
    renderForumList();
    if (state.selectedForumId !== null) renderForumDetail(state.selectedForumId);
  });
  fClear.addEventListener("click", () => {
    fSearch.value = "";
    state.forumQuery = "";
    fClear.hidden = true;
    renderForumList();
    if (state.selectedForumId !== null) renderForumDetail(state.selectedForumId);
  });
  document.querySelectorAll("[data-fkind]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.forumKind = btn.dataset.fkind;
      if (state.forumKind !== "all" && state.forumKind !== "forum") state.forumTag = "";
      document.querySelectorAll("[data-fkind]").forEach((b) => mark(b, b === btn));
      document.querySelectorAll("[data-ftag]").forEach((b) => mark(b, b.dataset.ftag === state.forumTag));
      renderForumList();
    });
  });

  // Tab 2: 분기 지도 검색/필터
  const gSearch = document.getElementById("graph-search");
  const gClear = document.getElementById("graph-search-clear");
  gSearch.addEventListener("input", () => {
    state.graphQuery = gSearch.value;
    gClear.hidden = !gSearch.value;
    renderGraphList();
  });
  gClear.addEventListener("click", () => {
    gSearch.value = "";
    state.graphQuery = "";
    gClear.hidden = true;
    renderGraphList();
  });
  document.getElementById("graph-chapter-select").addEventListener("change", (e) => {
    state.graphChapter = e.target.value;
    renderGraphList();
  });
  document.querySelectorAll("[data-gfilter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.gfilter;
      state.graphFilters[k] = !state.graphFilters[k];
      mark(btn, state.graphFilters[k]);
      renderGraphList();
    });
  });

  // Tab 3: 엔딩·CG 도감
  document.querySelectorAll("[data-codex-sub]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.codexSub = btn.dataset.codexSub;
      document.querySelectorAll("[data-codex-sub]").forEach((b) => mark(b, b === btn));
      renderCodex();
    });
  });
  document.getElementById("codex-search").addEventListener("input", (e) => {
    state.codexQuery = e.target.value;
    renderCodex();
  });
  document.getElementById("codex-chapter-filter").addEventListener("change", (e) => {
    state.codexChapter = e.target.value;
    renderCodex();
  });

  // Tab 4: 인물·용어 사전
  document.querySelectorAll("[data-gloss-sub]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.glossarySub = btn.dataset.glossSub;
      state.glossaryCat = "all";
      document.querySelectorAll("[data-gloss-sub]").forEach((b) => mark(b, b === btn));
      renderGlossary();
    });
  });
  document.getElementById("glossary-search").addEventListener("input", (e) => {
    state.glossaryQuery = e.target.value;
    renderGlossary();
  });
  document.getElementById("glossary-sprite-only").addEventListener("click", (e) => {
    state.glossarySpriteOnly = !state.glossarySpriteOnly;
    mark(e.currentTarget, state.glossarySpriteOnly);
    renderGlossary();
  });

  // Tab 5: 오디오 감상실
  document.querySelectorAll("[data-audio-sub]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.audioSub = btn.dataset.audioSub;
      document.querySelectorAll("[data-audio-sub]").forEach((b) => mark(b, b === btn));
      renderAudioList();
    });
  });
  document.getElementById("audio-search").addEventListener("input", (e) => {
    state.audioQuery = e.target.value;
    renderAudioList();
  });
  document.getElementById("btn-audio-play-all").addEventListener("click", () => {
    state.shuffle = false;
    startPlaylist(getCurrentAudioTracks(), 0);
  });
  document.getElementById("btn-audio-shuffle-all").addEventListener("click", () => {
    const list = getCurrentAudioTracks();
    if (!list.length) return;
    state.shuffle = true;
    startPlaylist(list, Math.floor(Math.random() * list.length));
  });

  // 미니 플레이어 컨트롤
  document.getElementById("player-play").addEventListener("click", togglePlayPause);
  document.getElementById("player-next").addEventListener("click", playNextTrack);
  document.getElementById("player-prev").addEventListener("click", playPrevTrack);
  document.getElementById("player-shuffle").addEventListener("click", () => {
    state.shuffle = !state.shuffle;
    updatePlayerUI();
  });
  document.getElementById("player-loop").addEventListener("click", () => {
    state.loopMode = state.loopMode === "all" ? "one" : "all";
    updatePlayerUI();
  });

  const seek = document.getElementById("player-seek");
  const vol = document.getElementById("player-vol");
  const muteBtn = document.getElementById("player-mute");
  audioEl.volume = parseFloat(vol.value);

  seek.addEventListener("input", () => {
    if (Number.isFinite(audioEl.duration) && audioEl.duration > 0) {
      audioEl.currentTime = (parseFloat(seek.value) / 100) * audioEl.duration;
    }
  });
  vol.addEventListener("input", () => {
    audioEl.volume = parseFloat(vol.value);
    audioEl.muted = audioEl.volume === 0;
    muteBtn.replaceChildren(Look.icon(audioEl.muted ? "mute" : "sound"));
    mark(muteBtn, audioEl.muted);
  });
  muteBtn.addEventListener("click", () => {
    audioEl.muted = !audioEl.muted;
    muteBtn.replaceChildren(Look.icon(audioEl.muted ? "mute" : "sound"));
    mark(muteBtn, audioEl.muted);
  });

  audioEl.addEventListener("timeupdate", () => {
    document.getElementById("player-cur-time").textContent = formatTime(audioEl.currentTime);
    if (Number.isFinite(audioEl.duration) && audioEl.duration > 0) {
      document.getElementById("player-dur-time").textContent = formatTime(audioEl.duration);
      seek.value = String((audioEl.currentTime / audioEl.duration) * 100);
    }
  });
  audioEl.addEventListener("loadedmetadata", () => {
    document.getElementById("player-dur-time").textContent = formatTime(audioEl.duration);
  });
  audioEl.addEventListener("play", () => {
    updatePlayerUI();
    if (state.activeTab === "audio") renderAudioList();
  });
  audioEl.addEventListener("pause", () => {
    updatePlayerUI();
    if (state.activeTab === "audio") renderAudioList();
  });
  audioEl.addEventListener("ended", () => {
    if (state.loopMode === "one") {
      audioEl.currentTime = 0;
      audioEl.play().catch(() => {});
    } else {
      playNextTrack();
    }
  });

  // 모달 닫기
  document.getElementById("lightbox-close").addEventListener("click", closeModals);
  document.getElementById("sprite-close").addEventListener("click", closeModals);
  document.getElementById("lightbox-modal").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeModals();
  });
  document.getElementById("sprite-modal").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeModals();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeModals(); return; }
    const opener = e.target.closest?.(".thread-banner,.ending-img-wrap,.cg-thumb-wrap,.gloss-card.has-sprite");
    if (opener && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      if (!e.repeat) opener.click();
      return;
    }
    if (!activePicture || e.key !== "Tab") return;
    const buttons = [...activePicture.querySelectorAll("button:not([disabled])")].filter(b => b.offsetParent);
    const i = buttons.indexOf(document.activeElement);
    if (buttons.length && (i < 0 || (e.shiftKey ? i === 0 : i === buttons.length - 1))) {
      e.preventDefault();
      buttons[e.shiftKey ? buttons.length - 1 : 0].focus();
    }
  });
}

function syncLayoutOffsets() {
  const visible = window.visualViewport;
  if (visible && visible.scale === 1) document.documentElement.style.setProperty("--cp-vh", Math.ceil(visible.height) + "px");
  else document.documentElement.style.removeProperty("--cp-vh");
  const header = document.getElementById("app-header");
  if (header && header.offsetHeight > 0) {
    document.documentElement.style.setProperty("--header-h", `${Math.ceil(header.offsetHeight)}px`);
  }
  document.documentElement.style.setProperty("--player-h", `${document.getElementById("audio-player").offsetHeight}px`);
}

function observeLayoutOffsets() {
  syncLayoutOffsets();
  if (typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(() => syncLayoutOffsets());
    const header = document.getElementById("app-header");
    if (header) ro.observe(header);
    ro.observe(document.getElementById("audio-player"));
  }
  window.visualViewport?.addEventListener("resize", syncLayoutOffsets);
  window.addEventListener("resize", syncLayoutOffsets);
  window.addEventListener("load", syncLayoutOffsets);
}

async function init() {
  // 새 판이 기억한 낯선 설정을 화면에 들어오기만 해도 덮어쓰지 않아요.
  applyReadSize(state.readSize, false);
  applyNameMode(state.nameMode, false);
  applySpoilerShield(state.spoilerShield, false);
  observeLayoutOffsets();
  bindEvents();
  await Promise.all([loadHealth(), switchTab("forum")]);
  syncLayoutOffsets();
}

init();
