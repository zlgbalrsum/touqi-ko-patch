"use strict";
const { $, $$ } = Look;

const state = {
  theme: "__DEFAULT_THEME__",
  replace_eyes: true,
  horror_calm: "soft",
  timeout_mult: 2.0,
  caution_hints: true,
  puzzle_moves: true,
  font_preset: "pixel",
  screen_font: "malgun",
  name_mode: "hanja",
  text_outline: "standard",
  cute_audio: "off",
};
const FIRST = { ...state };
let checkingStart = true, readingFont = false, pickedFont = false;
let opened = null;    // 처음 모드를 넣는 경우에도 [고른 것 취소]로 돌아와요
const clock = new Intl.DateTimeFormat("ko-KR", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const today = new Intl.DateTimeFormat("ko-KR", { month: "long", day: "numeric", weekday: "long" });
function tickClock() {
  const now = new Date();
  $("#clock-time").textContent = clock.format(now);
  $("#clock-date").textContent = today.format(now);
  setTimeout(tickClock, 60000 - (now.getTime() % 60000));
}
tickClock();
const narrow = matchMedia("(max-width:900px)");
function placeCredit() {
  const note = $("#thanks");
  if (narrow.matches) $("#tab-mods").append(note);
  else $(".rail").append(note);
}
narrow.addEventListener("change", placeCredit);
placeCredit();


const PICKS = Object.keys(state).filter(k => k !== "name_mode");   // 「바꾼 것 n가지」로 세는 것
let loaded = false;  // 지금 게임의 값을 다 읽어서 고를 수 있는지
let was = null;      // 지금 게임에 들어가 있는 값. 아직 모드를 안 켰으면 null
let status = null;   // 마지막으로 받은 상태
let busy = false;
let recalled = false;
let tab = "";

// 게임 안에서 고른 값 가운데 이 화면이 못 보여 주는 것. 여기서 새로 고르기 전에는 건드리지 않아요
const keepIngame = new Set();
let kept = [];   // 화면을 연 때의 keepIngame. 하나라도 새로 고르면 「바꾼 것」이에요

// 게임 안에서 바꾼 값이 있으면 지난번 적용값보다 그것을 먼저 보여 줘요
function useIngameCfg(c) {
  const known = $$("[data-theme]").map(el => el.dataset.theme);
  if (typeof c.theme === "string") {
    if (known.includes(c.theme)) state.theme = c.theme; else keepIngame.add("theme");
  }
  if (typeof c.flashCalm === "string" && c.flashCalm === c.shakeCalm && c.shakeCalm === c.effectCalm) state.horror_calm = c.flashCalm;
  else if ([c.flashCalm, c.shakeCalm, c.effectCalm].some(v => v != null)) keepIngame.add("horrorCalm");
  useOptions({
    replace_eyes: c.replaceEyes, timeout_mult: c.qteMult, caution_hints: c.cautionHints,
    puzzle_moves: c.puzzleMoves, text_outline: c.textOutline, cute_audio: c.cuteAudio,
  });
}
function useOptions(o) {
  if ($$("[data-theme]").some(el => el.dataset.theme === o.theme)) state.theme = o.theme;
  for (const k of ["replace_eyes", "caution_hints", "puzzle_moves"]) if (typeof o[k] === "boolean") state[k] = o[k];
  if (typeof o.timeout_mult === "number") state.timeout_mult = o.timeout_mult;
  for (const k of ["horror_calm", "font_preset", "screen_font", "name_mode"]) if (o[k]) state[k] = o[k];
  if (typeof o.text_outline === "string") state.text_outline = o.text_outline;
  else if (typeof o.text_outline === "boolean") state.text_outline = o.text_outline ? "standard" : "off";
  if (o.cute_audio) state.cute_audio = o.cute_audio === "off" ? "off" : "mute_horror";  // 옛 판의 「귀엽게」 는 없어졌어요
}

// 카드에 적힌 이름 그대로 보여 줘요
const themeName = id => $(`[data-theme="${CSS.escape(id || "")}"] .nm > span:last-child`)?.textContent || "직접 고른 조합";

const changeLabel = {
  theme: "스킨", replace_eyes: "눈 색", horror_calm: "무서운 화면", cute_audio: "무서운 소리",
  timeout_mult: "제한 시간", caution_hints: "신중 표시", puzzle_moves: "퍼즐", font_preset: "본문 글꼴",
  screen_font: "화면 글꼴", text_outline: "글자 외곽선",
};
function changedPicks() {
  const base = was || opened;
  if (!base) return [];
  const picked = kept.filter(k => !keepIngame.has(k)).map(k => k === "theme" ? "theme" : "horror_calm");
  return PICKS.filter(k => state[k] !== base[k] || picked.includes(k));
}

function syncUI() {
  for (const el of $$("[data-theme]")) el.setAttribute("aria-checked", el.dataset.theme === state.theme && !keepIngame.has("theme"));
  for (const el of $$("[data-name]")) el.setAttribute("aria-checked", el.dataset.name === state.name_mode);
  for (const el of $$("[data-font]")) el.setAttribute("aria-pressed", el.dataset.font === state.font_preset);
  for (const el of $$(".switch[data-key]")) el.setAttribute("aria-checked", state[el.dataset.key]);
  for (const row of $$("[data-seg]")) {
    const kept = row.dataset.seg === "horror_calm" && keepIngame.has("horrorCalm");
    for (const b of $$("[data-val]", row)) b.setAttribute("aria-pressed", !kept && b.dataset.val === String(state[row.dataset.seg]));
  }
  for (const el of $$("[data-scene]")) el.hidden = el.dataset.scene !== state.theme;
  $(".proof").classList.toggle("with-eyes", state.replace_eyes);
  $(".preview-caption").textContent = keepIngame.has("theme") ? "직접 고른 조합 · 예시" : "미리보기";
  for (const el of $$(".pv i")) el.textContent = state.name_mode === "hanja" ? "이우정" : "리위팅";
  for (const g of $$("[role=radiogroup]")) {   // 고르는 묶음은 Tab 한 번에 하나만 서요
    const all = $$("[role=radio]", g), on = all.find(r => r.getAttribute("aria-checked") === "true") || all[0];
    for (const r of all) r.tabIndex = r === on ? 0 : -1;
  }
  $("#own-font").hidden = !status?.own_font;
  $("#own-font").textContent = status?.own_font || "내 글꼴";
  for (const el of $$("[data-theme],[data-name],[data-font],.switch[data-key],[data-seg] [data-val],#btn-phone-set,#btn-own-font")) el.disabled = !loaded || busy || readingFont || !!(status?.lost || status?.unread);   // 다 읽기 전에 고르면 읽은 값에 덮여요
  const edits = changedPicks(), n = edits.length;
  const summary = edits.slice(0, 3).map(k => changeLabel[k]).join(" · ") + (n > 3 ? " 외 " + (n - 3) + "가지" : "");
  const [say, more] = whyLocked() || (!n && was && staleNote()) || (
    n ? [`바꾼 것 ${n}가지`, summary] :
    recalled ? ["빼기 전 조합을 불러왔어요", "[적용]을 눌러야 게임에 들어가요"] :
    !was ? ["아직 모드를 안 켰어요", "[적용]을 눌러야 게임에 들어가요"] :
    ["바꾼 것이 없어요", "지금 게임에 들어가 있는 그대로예요"]
  );
  $("#chg-n").textContent = say;
  $("#chg-t").textContent = more;
  $("#btn-revert").disabled = busy || readingFont || !n;
  lockButtons();
}

/** 바꾼 것이 없어도 [적용]을 누를 까닭. 없으면 null */
function staleNote() {
  if (status?.old_skin_art) return ["스킨 그림이 옛 판 것이에요", "[적용]을 누르면 새 그림으로 바뀌어요"];
  if (status?.new_skins?.length) return ["새 스킨이 생겼어요", "[적용]을 누르면 게임 안에서도 고를 수 있어요"];
  if (status?.active_mods?.dropped_font || status?.active_mods?.dropped_screen_font) return ["전에 고른 글꼴은 빠졌어요", "[적용]을 누르면 지금 고른 글꼴로 정해요"];
  return null;
}

/** [적용]이 잠긴 까닭과 할 일. 안 잠겼으면 null. 잠긴 동안 아래 띠가 [적용]을 누르라고 하면 안 돼요 */
function whyLocked() {
  const st = status;
  if (st?.unread) return ["상태를 읽지 못했어요", "맨 위에서 다시 확인해 주세요"];
  if (st?.lost) return ["연결이 끊겼어요", "맨 위 안내대로 다시 열어 주세요"];
  if (readingFont) return ["글꼴을 살펴보고 있어요", "끝나면 이어서 고를 수 있어요"];
  if (busy) return ["하는 중이에요", "끝나면 이어서 고를 수 있어요"];
  if (!loaded) return ["지금 값을 읽고 있어요", "다 읽으면 고를 수 있어요"];
  if (st.touqi_running_error) return ["게임 실행 상태를 읽지 못했어요", "게임을 닫고 맨 위에서 다시 확인해 주세요"];
  if (!st.game_found) return ["게임 폴더를 못 찾았어요", "맨 위에서 폴더를 알려 주세요"];
  if (st.interrupted) return ["끊긴 작업이 있어요", "먼저 맨 위의 [고치기]를 눌러 주세요"];
  if (st.touqi_running) return ["게임이 켜져 있어요", "위의 [게임에 바로 적용]에서 조절해요. 설치 파일을 바꿀 때만 게임을 닫아 주세요."];
  if (st.steam_build_ok === false) return ["게임이 새 판이에요", "맨 위 안내를 봐 주세요"];
  if (st.restored) return ["원작 상태예요", "「설치」에서 한국어로 바꾸면 켤 수 있어요"];
  if (!st.touqi_backup_ok) return ["한국어 패치가 아직 없어요", "「설치」에서 먼저 깔아 주세요"];
  if (st.missing_packages_help) return ["부품이 아직 없어요", "맨 위의 [지금 받기]를 먼저 눌러 주세요"];
  return null;
}
/** 누르면 게임 파일이 바뀌는 단추를 지금 눌러도 되는지. 까닭은 위 알림이 말해 줘요 */
function lockButtons() {
  const st = status || {}, wait = busy || readingFont || !loaded || st.lost || st.unread;
  const noPlay = wait || !st.game_found || st.interrupted || st.touqi_running || st.touqi_running_error;
  const stop = !!noPlay || st.steam_build_ok === false;
  const noKo = !st.touqi_backup_ok || st.restored;
  $("#btn-install").disabled = stop;
  $("#btn-apply").disabled = Boolean(whyLocked()) || (was !== null && !changedPicks().length && !staleNote());
  $("#btn-restore-ko").disabled = stop || noKo || Boolean(st.missing_packages_help);   // 한국어 패치를 다시 굽는 데 부품이 필요해요
  $("#btn-restore-orig").disabled = stop || !st.touqi_backup_ok || (st.restored && !st.leftovers);
  $("#btn-play").disabled = Boolean(noPlay);
  $("#btn-companion").disabled = Boolean(wait || st.interrupted);
  if (wait) $("#btn-revert").disabled = true;
  for (const b of $$("[data-needs-idle]")) b.disabled = busy || readingFont;
}

// ── 위 상태 줄과 알림 ──
function stateLine(lamp, bold, rest = "", more = []) {
  const box = $("#tq-state"), first = Look.make("span");
  first.append(Look.make("i", `lamp ${lamp}`), Look.make("b", "", bold), rest);
  box.replaceChildren(first, ...more.filter(Boolean).map(t => Look.make("span", "", t)));
}
function notice(kind, icon, title, text, button, todo) {
  const n = Look.make("div", `notice ${kind}`), t = Look.make("span");
  n.setAttribute("role", kind === "info" ? "note" : "alert");
  t.append(Look.make("b", "", title), text);
  n.append(Look.icon(icon), t);
  if (button) {
    const b = Look.make("button", button.pri ? "btn pri" : "btn", button.text);
    b.type = "button";
    b.dataset.needsIdle = "";
    b.addEventListener("click", button.run);
    n.append(b);
  }
  if (todo?.length) {
    const ul = Look.make("ol", "todo");
    ul.append(...todo.map(s => Look.make("li", "", s)));
    n.append(ul);
  }
  return n;
}
const again = { text: "다시 확인", run: () => refreshStatus(true) };
let noticeKey = "";
function showNotices(st) {
  const list = [];
  if (st.unread) list.push(["bad", "danger", "게임 상태를 읽지 못했어요", "지금 선택한 값과 작업 기록은 남아 있어요. 잠시 뒤 다시 확인해 주세요.", again]);
  else if (st.lost) list.push(["bad", "danger", "이 화면과 이어진 까만 창이 닫혔어요", "「모드-설정.bat」을 다시 더블클릭하고 새로 열린 화면에서 이어서 해 주세요. 도중에 닫혔어도 끊긴 곳부터 고칠 수 있어요."]);
  else {
    if (st.touqi_running_error) list.push(["warn", "alert", "게임 실행 상태를 읽지 못했어요", "게임을 완전히 닫고 다시 확인해 주세요.", again]);
    if (!st.game_found) list.push(["warn", "folder", "게임 폴더를 못 찾았어요", "Steam 에서 게임을 다른 곳에 깔았다면 폴더를 알려 주세요.", { text: "폴더 알려 주기", run: askFolder }]);
    if (st.interrupted && !busy && !st.touqi_running && !st.touqi_running_error && st.steam_build_ok !== false) list.push(["bad", "danger", st.interrupted.startsWith("restore") ? "되돌리다가 끊겼어요" : st.interrupted === "install" ? "설치하다가 끊겼어요" : "지난번 적용이 도중에 끊겼어요",
      "게임을 켜기 전에 고쳐 주세요. 바꾸다 만 파일을 깨끗하게 맞춰요.", { text: "고치기", pri: true, run: () => startRequest("/api/repair", st.interrupted === "install" ? { name_mode: state.name_mode } : {}) }]);
    if (st.touqi_running) list.push(["info", "mods", "게임이 켜져 있어요", "「모드」의 [게임에 바로 적용]에서 조절해요. 설치와 복구는 게임을 닫은 뒤에 할 수 있어요.", again]);
    if (st.steam_build_ok === false) list.push(["warn", "alert", "게임이 새 판으로 바뀌었어요", st.game_update_line || "새 한국어 패치가 나올 때까지 설치 · 적용 · 되돌리기를 잠가 뒀어요. 고장이 아니에요.", again, st.game_update_steps]);
    if (st.missing_packages_help && (tab === "mods" || tab === "undo")) list.push(["warn", "chest", "모드에 필요한 부품이 아직 없어요", "처음 한 번만 받아요 · 약 70MB · 1~3분쯤 걸려요. 한국어 패치만 쓰면 없어도 돼요.",
      busy ? null : { text: "지금 받기", pri: true, run: () => startRequest("/api/packages", {}) }]);
    if (st.leftovers && !st.interrupted && !st.touqi_running && st.steam_build_ok !== false && !busy) list.push(["info", "undo", "모드 그림이 조금 남아 있어요", "원작으로 되돌릴 때 다른 프로그램이 쥐고 있어서 못 지웠어요. 게임에는 영향이 없어요.",
      { text: "마저 지우기", run: () => startRequest("/api/restore", { target: "original" }) }]);
    if (tab !== "home" && st.game_found && !st.touqi_backup_ok && !st.interrupted && !busy) list.push(["info", "install", "한국어 패치가 아직 없어요", "「설치」에서 한 번 누르면 깔려요.", { text: "설치로 가기", run: () => go("home") }]);
  }
  const key = JSON.stringify(list.map(l => [l[2], l[3], l[4]?.text, l[5]]));
  if (key === noticeKey) return;   // 같은 알림을 다시 그리면 화면 낭독기가 또 읽어요
  noticeKey = key;
  $("#notices").replaceChildren(...list.map(l => notice(...l)));
}

function showStatus(st) {
  const act = st.active_mods || {}, modded = act.mode === "modded", game = st.game_found ? (st.touqi_running ? "게임 켜짐" : "게임 꺼짐") : "게임 폴더 없음";
  const original = st.restored || act.mode === "original";
  if (st.interrupted) stateLine("warn", "끊긴 작업이 있어요", "", [game]);
  else if (st.steam_build_ok === false) stateLine("warn", "게임이 새 판이에요", "", [game]);
  else if (!st.touqi_backup_ok) stateLine("off", "한국어 패치", "가 아직 없어요", [game]);
  else if (original) stateLine("off", "원작 상태", "예요", ["직접 되돌렸어요", game]);
  else stateLine("", "한국어 패치", "가 깔려 있어요", [game, modded ? `스킨: ${kept.includes("theme") ? "직접 고른 조합" : themeName(was?.theme || act.options?.theme)}` : "모드 없음"]);
  const has = st.touqi_backup_ok && !original;
  $("#home-lead").textContent = original && st.touqi_backup_ok ? "원작으로 되돌려 둔 상태예요" : has ? "한국어 패치가 깔려 있어요" : "게임을 끄고 아래 단추를 누르면 한국어로 바뀌어요";
  $("#btn-install span").textContent = original && st.touqi_backup_ok ? "다시 한국어로" : has ? "이 표기로 다시 깔기" : "한국어 패치 설치";
  $("#btn-install").classList.toggle("pri", !has);
  $("#btn-play").classList.toggle("pri", has);
  $("#play-win").hidden = !st.touqi_backup_ok;
  $("#play-hint").textContent = original ? "원작 그대로 켜져요. 한국어 패치를 다시 깔지 않아요" : "첫 화면 [설정] 아래에 [모드 설정]이 보이면 잘 된 거예요";
  $("#backup-ok").textContent = st.touqi_backup_ok ? "멀쩡해요" : "아직 없어요";
  $("#backup-ok").className = st.touqi_backup_ok ? "ok" : "hint";
  // 배포본에는 큰 미리보기가 없어요. 없으면 단추도 안 보여요
  $("#link-skins").style.display = (st.previews || {}).skins ? "" : "none";
}

function loadPicks(st) {
  const act = st.active_mods || {};
  Object.assign(state, FIRST, { name_mode: state.name_mode });
  keepIngame.clear();
  recalled = false;
  was = null;
  if (st.default_name_mode) state.name_mode = st.default_name_mode;
  if (act.mode === "modded" && act.options) {
    useOptions(act.options);
    if (st.ingame_cfg) useIngameCfg(st.ingame_cfg);
    was = { ...state };
    if (act.dropped_font) state.font_preset = act.dropped_font;   // 덮어 깔면서 빠진 글꼴이에요. [적용]만 누르면 돌아오게 골라 둬요
    if (act.dropped_screen_font) state.screen_font = act.dropped_screen_font;
  } else {
    // 게임 안에서 정할 수 없는 글꼴 묶음은 빼기 전 조합에서 가져와요.
    if (act.last_options) {
      const name = state.name_mode;
      useOptions(act.last_options);
      state.name_mode = name;
      recalled = true;
    }
    if (st.ingame_cfg) useIngameCfg(st.ingame_cfg);
  }
  kept = [...keepIngame];
  opened = { ...state };
  $("#own-font-say").hidden = true;
  // 이전에 스킨 기본값과 다른 글꼴을 따로 고른 경우에는 미리보기를 바꿔도 지켜요.
  const stored = was ? act.options : act.last_options;
  pickedFont = !!(stored?.screen_font || act.dropped_screen_font) &&
    state.screen_font !== (state.theme === "original" ? "malgun" : "chosungu");
}

let asked = 0;
async function refreshStatus(fresh) {
  const me = ++asked;
  try {
    // 새로고침해도 진행 중인 일을 확인하기 전에는 저장 단추가 풀리지 않아요.
    const first = checkingStart;
    const [response, task] = await Promise.all([
      fetch(`/api/status${fresh ? "?fresh=1" : ""}`),
      first ? fetch("/api/job").then(r => r.ok ? r.json() : null).catch(() => null) : null,
    ]);
    const st = await response.json().catch(() => null);
    if (me !== asked) return;   // 그 사이 폴더를 바꿔 다시 물었으면 늦게 온 옛 답은 버려요
    if (!response.ok || !st || st.error || typeof st.game_found !== "boolean" || (first && typeof task?.running !== "boolean")) {
      status = { unread: true };
      stateLine("warn", "게임 상태를 읽지 못했어요");
      showNotices(status);
      syncUI();
      return;
    }
    status = st;
    if (first) { checkingStart = false; busy = task.running; }
    if (!loaded) { loaded = true; loadPicks(st); if (!tab) go(location.hash.slice(1) || (st.touqi_backup_ok && !st.restored ? "mods" : "home")); }
    showStatus(st);
    showNotices(st);
    syncUI();
    if (task?.running) startPolling();
  } catch (e) {
    if (me !== asked) return;
    console.error(e);
    showLost();
  }
}
function showLost() {
  status = { lost: true };
  busy = false;
  stateLine("warn", "연결이 끊겼어요");
  showNotices(status);
  syncUI();
}

// ── 진행 ──
const STEPS = { apply: ["확인", "글", "글꼴", "그림", "묶기", "넣기"], install: ["백업", "만들기", "넣기"] };
let pollTimer = null, pollMisses = 0, lastJob = null, checkingJob = false;
function showJob(job) {
  lastJob = job;
  const box = $("#job"), log = $("#log-box"), text = (job.logs || []).join("\n"), done = job.status === "done", bad = job.status === "error";
  box.hidden = false;
  box.classList.toggle("bad", bad);
  if (log.textContent !== text) { log.textContent = text; log.scrollTop = log.scrollHeight; }
  const all = [...text.matchAll(/\[(\d+)\/(\d+)\]/g)], m = all.at(-1), at = done ? 1 : m ? (m[1] - .5) / m[2] : .04;
  const names = STEPS[job.code] || [];
  $("#job-steps").hidden = !names.length;
  $("#job-steps").replaceChildren(...names.map((n, i) => Look.make("li", done || (m && i < m[1] - 1) ? "done" : m && i === m[1] - 1 ? "now" : "", n)));
  $("#job-bar").classList.toggle("busy", job.running);
  $("#job-bar").setAttribute("aria-valuenow", Math.round(at * 100));
  $("#job-bar i").style.width = at * 100 + "%";
  $("#job-title").textContent = job.kind;
  $("#job-status-text").textContent = job.running ? `하는 중이에요 · ${Math.round(job.elapsed_sec)}초 지났어요 · 까만 창을 닫지 말아 주세요`
    : done ? (job.result?.leftovers ? "원작으로 되돌렸어요. 모드 그림만 조금 남았어요." : DONE[job.code] || "다 됐어요") : bad ? `못 했어요 — ${job.error}` : "";
  $("#btn-copy-log").hidden = !bad;
  if (!bad) $("#btn-copy-log").lastChild.textContent = "문제 글 복사";
  $("#btn-close-job").hidden = job.running;
}
const DONE = { apply: "다 됐어요. 게임을 켜면 바로 보여요.", install: "다 됐어요. 게임을 켜면 한국어로 나와요.", "restore-ko": "모드를 뺐어요. 한국어 패치는 그대로예요.", "restore-original": "원작으로 되돌렸어요. 세이브는 그대로예요.", repair: "깨끗하게 고쳤어요. 이제 게임을 켜도 돼요.", packages: "부품을 다 받았어요. 이제 [적용]을 누를 수 있어요." };

async function pollJob() {
  if (checkingJob) return;
  checkingJob = true;
  try {
    const response = await fetch("/api/job");
    const job = await response.json();
    if (!response.ok || !job || typeof job.running !== "boolean") throw new Error("작업 상태를 읽지 못했어요.");
    pollMisses = 0;
    busy = job.running;
    showJob(job);
    if (job.running) { stateLine("warn", `${job.kind} 중`, "이에요 · 창을 닫지 말아 주세요"); syncUI(); return; }
    stopPolling();
    const mine = job.status === "done" && job.code === "install" && was ? PICKS.filter(k => state[k] !== was[k]).map(k => [k, state[k]]) : [];   // 아직 [적용] 안 한 것
    if (job.status === "done" && job.code !== "packages") loaded = false;   // 끝났으면 게임에 들어간 값을 새로 읽어요. 못 했거나 부품만 받았으면 고르던 것을 그대로 둬요
    syncUI();
    await refreshStatus();
    if (mine.length && was) { Object.assign(state, Object.fromEntries(mine)); syncUI(); }   // 설치는 모드 값을 안 바꾸니 고르던 것을 돌려놔요
  } catch (e) {
    console.error(e);
    if (++pollMisses >= 5) { stopPolling(); pollMisses = 0; showLost(); }
  } finally {
    checkingJob = false;
  }
}
function stopPolling() { clearInterval(pollTimer); pollTimer = null; }
function startPolling() { stopPolling(); pollTimer = setInterval(pollJob, 350); return pollJob(); }

async function post(url, payload) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
  const data = await res.json();
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { told: true });
  return data;
}
async function startRequest(url, payload) {
  busy = true;
  syncUI();
  try {
    await post(url, payload);
    $(".pages").scrollTop = 0;
    scrollTo({ top: 0 });
    showNotices(status);
    await startPolling();
  } catch (e) {
    busy = false;
    if (!e.told) { console.error(e); return showLost(); }
    showJob({ kind: "시작하지 못했어요", code: "", status: "error", error: e.message, logs: [e.message] });
    syncUI();
  }
}

function buildPayload() {
  return { ...state, ingame_menu: true, calm_events: state.horror_calm, keep_ingame: [...keepIngame] };
}

// ── 누르는 것 ──
function go(name) {
  tab = $(`#tab-${CSS.escape(name)}`) ? name : "home";
  for (const b of $$(".tab")) { const on = b.dataset.tab === tab; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; if (on) b.scrollIntoView({ block: "nearest", inline: "nearest" }); }
  for (const p of $$("[role=tabpanel]")) p.hidden = p.id !== `tab-${tab}`;
  $(".applybar").hidden = tab !== "mods";
  document.body.dataset.page = tab;
  $(".pages").scrollTop = 0;
  window.scrollTo({ top: 0 });
  history.replaceState(null, "", `#${tab}`);
  if (status) showNotices(status);
}
// 표를 펼칠 때 맨 위 항목이 드러나고, 줄을 접으면 방금 누른 제목으로 돌아와요.
$("#more").addEventListener("toggle", () => {
  if (tab !== "mods" || document.activeElement?.closest("#more > .win-body")) return;
  $("#more > summary").scrollIntoView({ block: $("#more").open ? "start" : "nearest" });
});
for (const b of $$(".tab")) b.addEventListener("click", () => go(b.dataset.tab));
$(".tabs").addEventListener("keydown", e => {
  const tabs = $$(".tab");
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[e.key];
  if (!step && e.key !== "Home" && e.key !== "End") return;
  e.preventDefault();
  const next = e.key === "Home" ? tabs[0] : e.key === "End" ? tabs.at(-1) :
    tabs[(tabs.indexOf(document.activeElement) + step + tabs.length) % tabs.length];
  next.focus();
  Look.activate(e, next);
});
for (const card of $$("[data-theme]")) card.addEventListener("click", () => {
  const before = state.theme;
  state.theme = card.dataset.theme;
  if (state.theme !== before && !pickedFont) {   // 화면 글꼴까지 한 벌이에요. 직접 넣은 글꼴은 그대로 둬요
    const [from, to] = state.theme === "original" ? ["chosungu", "malgun"] : ["malgun", "chosungu"];
    if (state.screen_font === from) state.screen_font = to;
  }
  keepIngame.delete("theme");
  recalled = false;
  syncUI();
});
for (const card of $$("[data-name]")) card.addEventListener("click", () => { state.name_mode = card.dataset.name; syncUI(); });
for (const b of $$("[data-font]")) b.addEventListener("click", () => { state.font_preset = b.dataset.font; recalled = false; syncUI(); });
for (const b of $$(".switch[data-key]")) b.addEventListener("click", () => { state[b.dataset.key] = !state[b.dataset.key]; recalled = false; syncUI(); });
for (const row of $$("[data-seg]")) {
  for (const b of $$("[data-val]", row)) b.addEventListener("click", () => {
    const key = row.dataset.seg;
    state[key] = key === "timeout_mult" ? Number(b.dataset.val) : b.dataset.val;
    if (key === "horror_calm") keepIngame.delete("horrorCalm");
    if (key === "screen_font") { pickedFont = true; $("#own-font-say").hidden = true; }
    recalled = false;
    syncUI();
  });
}
document.getElementById("btn-phone-set").addEventListener("click", () => {
  state.font_preset = "phone";
  if (state.timeout_mult > 0 && state.timeout_mult < 2) state.timeout_mult = 2.0;  // 0 은 무제한이라 그대로 둬요
  state.caution_hints = true;
  state.puzzle_moves = true;
  recalled = false;
  syncUI();
});
$("#btn-own-font").addEventListener("click", () => $("#own-font-file").click());
$("#own-font-file").addEventListener("change", async e => {
  const file = e.target.files[0], say = $("#own-font-say");
  e.target.value = "";
  if (!file || readingFont || $("#btn-own-font").disabled) return;
  readingFont = true;
  syncUI();
  say.hidden = false;
  say.textContent = "글꼴을 살펴보고 있어요";
  try {
    const res = await fetch("/api/font", { method: "POST", headers: { "Content-Type": "application/octet-stream", "X-Font-Name": encodeURIComponent(file.name) }, body: file });
    const got = await res.json();
    if (!res.ok) throw new Error(got.error);
    status.own_font = got.name;
    if (was?.screen_font === "own") was.screen_font = "";   // 같은 자리의 파일이 바뀌었으니 다시 적용할 것이 생겼어요
    state.screen_font = "own";
    pickedFont = true;
    say.textContent = `「${got.name}」을 골랐어요. [적용]을 누르면 게임에 들어가요`;
  } catch (err) {
    say.textContent = err.message || "글꼴을 넣지 못했어요";
  } finally {
    readingFont = false;
    syncUI();
  }
});
$("#btn-revert").addEventListener("click", () => {
  const name = state.name_mode;   // 모드 탭의 취소는 설치 탭에서 고른 이름 표기까지 취소하지 않아요.
  loadPicks(status);
  state.name_mode = name;
  syncUI();
});
$("#btn-apply").addEventListener("click", () => startRequest("/api/apply", buildPayload()));
$("#btn-install").addEventListener("click", () => startRequest("/api/install", { name_mode: state.name_mode }));
$("#btn-restore-ko").addEventListener("click", async () => {
  const yes = await Look.ask({ title: "모드만 뺄까요?", groups: [["빠지는 것", ["켜 둔 스킨 · 편의"]], ["남는 것", ["한국어 패치 · 게임 안 [모드 설정]", "세이브", "지금 고른 조합(다시 켤 때 불러와요)"]]], yes: "모드만 빼기", danger: false });
  if (yes) startRequest("/api/restore", { target: "ko", name_mode: state.name_mode });
});
$("#btn-restore-orig").addEventListener("click", async () => {
  const yes = await Look.ask({ title: "원작으로 되돌릴까요?", groups: [["빠지는 것", ["한국어 글 · 그림 · 글꼴", "켜 둔 스킨 · 편의"]], ["남는 것", ["세이브", "고른 이름 표기 · 원본 백업"]]], note: "도중에 막히면 아무것도 안 바뀐 채 지금 상태로 남아요.", yes: "원작으로 되돌리기" });
  if (yes) startRequest("/api/restore", { target: "original" });
});
// 게임 안쪽 그림의 크기예요. 설정 창과 컴패니언은 각자의 보기 설정에서 바꿔요.
$("#btn-game-size").addEventListener("click", () => {
  const make = Look.make, box = make("div", "window-size"), form = make("div", "window-options");
  const note = make("p", "hint", "게임 창을 확인하고 있어요."), sizes = make("select", "in");
  const numbers = make("div", "window-pair"), row = make("div", "opt"), aspect = make("button", "switch");
  const apply = make("button", "btn pri", "게임 창에 적용"), undo = make("button", "btn", "처음 크기로 되돌리기");
  const help = make("p", "hint", "제목줄과 테두리를 뺀 크기예요. 지금 열린 게임 창에만 적용해요.");
  let waiting = false, canUndo = false, linked = true, recheck;
  note.setAttribute("role", "status");
  sizes.setAttribute("aria-label", "게임 화면 크기");
  sizes.add(new Option("화면에 맞춤", "fit"));
  for (const unit of [45,60,75,80,90,100,120,150,160,180,210,240]) {
    sizes.add(new Option(unit * 16 + " × " + unit * 9 + (unit === 60 ? " · 기준 크기" : ""), String(unit)));
  }
  sizes.add(new Option("직접 입력", "custom"));
  const [width, height] = ["가로", "세로"].map((title, index) => {
    const field = make("input", "in"), wrap = make("label");
    field.type = "number"; field.required = true; field.inputMode = "numeric";
    field.setAttribute("aria-label", "게임 " + title);
    field.min = index ? "180" : "320"; field.max = "7680";
    field.addEventListener("input", () => {
      sizes.value = "custom";
      if (linked && field.validity.valid) {
        const unit = Math.min(480, Math.round(field.valueAsNumber / (index ? 9 : 16)));
        (index ? width : height).value = unit * (index ? 16 : 9);
      }
    });
    field.addEventListener("keydown", e => {
      if (e.key !== "Enter" || e.isComposing || e.keyCode === 229 || e.repeat) return;
      e.preventDefault(); apply.click();
    });
    wrap.append(title, field); numbers.append(wrap);
    return field;
  });
  const scale = unit => { width.value = unit * 16; height.value = unit * 9; };
  function controls() {
    const fit = sizes.value === "fit";
    numbers.hidden = fit;
    sizes.disabled = aspect.disabled = apply.disabled = waiting;
    undo.disabled = waiting || !canUndo;
    width.disabled = height.disabled = fit || waiting;
    height.max = linked ? "4320" : "7680";
    aspect.setAttribute("aria-checked", String(linked));
    help.textContent = (fit ? "작업표시줄을 가리지 않게 " + (linked ? "원래 비율로 " : "") + "채워요." :
      linked ? "게임 안쪽 그림을 16 × 9 단위로 맞춰요." : "제목줄과 테두리를 뺀 크기예요.") + " 지금 열린 게임 창에만 적용해요.";
  }
  apply.type = undo.type = aspect.type = "button";
  aspect.setAttribute("role", "switch");
  aspect.setAttribute("aria-label", "원래 비율 유지");
  aspect.addEventListener("click", () => {
    linked = !linked;
    if (linked && !width.disabled && width.validity.valid && Number.isFinite(width.valueAsNumber)) scale(Math.round(width.valueAsNumber / 16));
    controls();
  });
  sizes.addEventListener("change", () => {
    if (!["fit", "custom"].includes(sizes.value)) scale(Number(sizes.value));
    controls();
    if (sizes.value === "custom") { width.focus(); width.select(); }
  });
  async function send(action) {
    if (waiting) return;
    const next = { action };
    if (action === "apply" || action === "fit") {
      if (action === "apply") {
        if (!width.reportValidity() || !height.reportValidity()) return;
        if (linked) scale(Math.round(width.valueAsNumber / 16));
      }
      Object.assign(next, {aspect: linked, width: action === "fit" ? 960 : width.valueAsNumber,
        height: action === "fit" ? 540 : height.valueAsNumber});
    }
    clearTimeout(recheck);
    waiting = true;
    controls();
    try {
      const result = await post("/api/game-window", next);
      canUndo = result.restore;
      if (result.pending) {
        note.textContent = "게임 창이 바뀌기를 기다리고 있어요.";
        recheck = setTimeout(() => { if (box.isConnected) send("read"); }, 1200);
      } else {
        note.textContent = (result.limited ? "실제 적용된 크기" : result.clipped ? "화면에 맞춰 줄인 크기" :
          result.rounded ? "화면 배율에 맞춘 크기" : "지금 게임 화면") +
          "  " + result.width + " × " + result.height;
      }
    } catch (error) {
      note.textContent = error.told ? error.message : "게임 창을 확인하지 못했어요. 다시 눌러 주세요.";
    } finally { waiting = false; controls(); }
  }
  apply.addEventListener("click", () => send(sizes.value === "fit" ? "fit" : "apply"));
  undo.addEventListener("click", () => send("restore"));
  row.append(make("span", "", "원래 비율 유지 · 16:9"), aspect);
  scale(60);
  form.append(note, sizes, numbers, row, help, apply, undo);
  box.id = "game-size";
  box.append(form);
  Look.dialog("게임 창 크기", [box]);
  send("read");
});
$("#btn-play").addEventListener("click", async () => {
  try { await post("/api/play", {}); $("#play-hint").textContent = "Steam 에 게임을 켜 달라고 했어요"; } catch (e) { $("#play-hint").textContent = e.message; }
});
$("#btn-companion").addEventListener("click", async () => {
  const page = open("about:blank", "_blank"), hint = $("#btn-companion + .hint");   // 누른 순간에 열어 둬야 브라우저가 안 막아요
  hint.textContent = "준비하고 있어요 · 처음에는 게임 글을 정리하느라 조금 걸려요";
  busy = true;
  syncUI();
  try { const { url } = await post("/api/companion", {}); hint.textContent = "새 탭으로 열었어요 · 이 PC 에서만 보여요"; if (page) page.location = url; else location.href = url; } catch (e) { page?.close(); hint.textContent = e.message; }
  finally { busy = false; syncUI(); }
});
$("#btn-look").addEventListener("click", () => Look.dialog("색과 낮밤", [...Look.lookPicker(), Look.make("p", "hint", "색과 소리는 컴패니언과 함께 쓰고 창 크기는 따로 기억해요. 게임 안 색은 「모드」의 스킨으로 골라요.")]));
$("#btn-close-job").addEventListener("click", () => { $("#job").hidden = true; });
$("#btn-copy-log").addEventListener("click", async e => {
  const st = status || {}, hide = t => t.replace(/([A-Za-z]:[\\/]Users[\\/])[^\\/\n"']+/gi, "$1(가림)");
  const text = hide([`두칠 한국어 패치 v__PACK_VERSION__`, `하던 일: ${lastJob.kind}`, `오류: ${lastJob.error}`, `게임 빌드: ${st.steam_build_game || "모름"} / 패치 빌드: ${st.steam_build_backup || "모름"}`, "", ...(lastJob.logs || []).slice(-60)].join("\n"));
  try { await navigator.clipboard.writeText(text); e.target.closest("button").lastChild.textContent = "복사했어요"; } catch (x) { $("#job details").open = true; }
});
function askFolder() {
  const input = Look.make("input", "in"), msg = Look.make("p", "hint", "Steam 에서 게임을 오른쪽 클릭 → [관리] → [로컬 파일 보기]로 열린 폴더의 주소를 붙여 넣어 주세요."), ok = Look.make("button", "btn pri", "이 폴더로 하기"), acts = Look.make("div", "acts");
  input.type = "text";
  input.setAttribute("aria-label", "게임 폴더 주소");
  input.placeholder = "D:\\SteamLibrary\\steamapps\\common\\頭七";
  ok.type = "button";
  acts.append(ok);
  const d = Look.dialog("게임 폴더 알려 주기", [msg, input, acts]);
  input.focus();
  const send = async () => {
    if (ok.disabled) return;
    ok.disabled = true;
    try {
      await post("/api/game-dir", { path: input.value });
      d.close();
      loaded = false;
      syncUI();
      await refreshStatus(true);
    } catch (e) {
      msg.textContent = e.message;
      msg.setAttribute("role", "alert");
      input.focus();
    } finally { ok.disabled = false; }
  };
  ok.addEventListener("click", send);
  input.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.isComposing && !e.repeat && !ok.disabled) { Look.sound(e, "press"); send(); }
  });
}

syncUI();
if (location.hash) go(location.hash.slice(1));   // 새로 고치면 보던 갈래가 바로 나와요
refreshStatus();
