
// 설치 화면과 분리된 편집기예요. 켜진 게임에서 읽은 설정만 바꾸고 닫으면 저장 전으로 돌아가요.
;(() => {
  const make = Look.make;
  const button = (label, run, cls = "btn") => {
    const b = make("button", cls, label);
    b.type = "button";
    b.addEventListener("click", run);
    return b;
  };
  const notes = {
    busy: "게임 안에서 설정을 보고 있어요. 그 창을 닫은 뒤 다시 골라 주세요.",
    stale: "게임에서 값이 바뀌었어요. 새 값을 확인하고 다시 골라 주세요.",
    failed: "게임이 변경을 마치지 못했어요. 다시 시도해 주세요.",
    invalid: "지금 게임에서는 쓸 수 없는 값이에요. 다른 값을 골라 주세요.",
  };
  const title = "게임에 바로 적용";
  const launcher = $("#btn-live");

  // 같은 값이 올 때마다 글자를 갈아 끼우면 복사하려고 고른 숫자도 풀려요.
  function textIfChanged(el, text) {
    if (el.textContent !== text) el.textContent = text;
  }
  function attrIfChanged(el, name, value) {
    if (el.getAttribute(name) !== value) el.setAttribute(name, value);
  }
  function disable(el, value) {
    if (el.disabled !== value) el.disabled = value;
  }

  function start() {
    const owner = Array.from(crypto.getRandomValues(new Uint8Array(12)), n => n.toString(16).padStart(2, "0")).join("");
    let closed = false, waiting = false, seq = 0, timer, queue, outcome, link, schema;
    let base, draft, current, group = "text", ack = 0, lock = false, saving = false;
    let savedDraft, wasEditing = false, mustRead = false, reopen = 0;
    const rows = new Map();
    const root = make("div", "live-panel");
    root.id = "live-settings";
    const message = make("p", "hint");
    message.id = "live-status";
    message.setAttribute("role", "status");
    function say(text) {
      textIfChanged(message, text);
    }
    const intro = make("div", "live-intro");
    const steps = make("div", "live-wait");
    const path = make("strong", "live-path");
    path.append(make("span", "", "모드 설정"), " → ", make("span", "", "PC 연결"), " → ", make("span", "", "연결 요청"));
    steps.append(make("p", "", "같은 PC에서 두칠을 켜고 이 순서로 눌러 주세요."), path,
      make("p", "hint", "PC 연결이 안 보이면 최신 모드를 먼저 적용해 주세요."));
    const pairing = make("div", "live-pair");
    const mark = make("strong", "live-mark");
    mark.id = "live-mark";
    mark.setAttribute("dir", "ltr");
    pairing.append(make("p", "live-caption", "창 번호"), mark);
    intro.append(steps, pairing);
    const promptActions = make("div", "live-prompt");
    const approve = button("이 창 허용", () => {
      dialog.box.focus({preventScroll: true});
      approve.disabled = true;
      schedule({action: "approve", link});
    }, "btn pri");
    approve.id = "live-approve";
    approve.setAttribute("aria-describedby", mark.id + " " + message.id);
    const decline = button("취소", () => dialog.close());
    // Keep the disconnect button out of the path of a double click on approve.
    const approved = make("span", "live-approved", "허용했어요");
    promptActions.append(decline, approve, approved);
    pairing.hidden = promptActions.hidden = approve.hidden = approved.hidden = true;
    const groups = make("div", "live-groups"), parts = make("div", "live-parts");
    groups.setAttribute("role", "group");
    groups.setAttribute("aria-label", "조절할 항목");
    const editor = make("section", "live-editor");
    const actions = make("div", "live-actions");
    const cancel = button("변경 취소", () => {
      draft = {...base}; paint();
      dialog.box.scrollTop = 0;
      schedule({action: "cancel", revision: current.revision});
    });
    const commit = button("게임에 저장", () => {
      const patch = diff();
      if (Object.keys(patch).length) schedule({action: "commit", patch, revision: current.revision});
    }, "btn pri");
    cancel.id = "live-cancel";
    commit.id = "live-commit";
    const retry = button("다시 미리보기", () => {
      if (!savedDraft || retry.disabled) return;
      draft = {...base, ...savedDraft};
      savedDraft = null;
      paint();
      if (Object.keys(diff()).length) schedule({action: "preview", patch: diff(), revision: current.revision});
    });
    retry.id = "live-retry";
    retry.hidden = true;
    const leave = button("연결 끊기", () => dialog.close());
    leave.id = "live-stop";
    actions.append(leave, retry, cancel, commit);
    editor.hidden = actions.hidden = true;
    editor.append(groups, parts);
    root.append(intro, message, promptActions, editor, actions);
    const dialog = Look.dialog("PC 연결", [root], {onClose: stop});
    dialog.box.classList.add("live-dialog", "live-link");
    dialog.box.setAttribute("aria-describedby", message.id);
    function setConnected(online) {
      const heading = online ? title : "PC 연결";
      dialog.box.classList.toggle("live-link", !online);
      dialog.box.querySelector(".win-head h2").textContent = heading;
      dialog.box.setAttribute("aria-label", heading);
      dialog.box.scrollTop = 0;
    }
    const exit = dialog.box.querySelector(".win-head .ib");
    const waitForSave = e => {
      if (!saving || e.type === "keydown" && e.key !== "Escape") return;
      if (e.type === "click" && e.target !== dialog.box.parentElement) return;
      e.preventDefault(); e.stopImmediatePropagation();
      say("게임의 저장 결과를 기다리고 있어요.");
    };
    dialog.box.parentElement.addEventListener("click", waitForSave, true);
    window.addEventListener("keydown", waitForSave, true);
    say("게임의 연결 요청을 기다리고 있어요.");

    // 같은 설정 창의 다른 탭에서 임시 값을 바꾸거나 설치를 시작할 수 없어요.
    async function send(command, keepalive = false) {
      const res = await fetch("/api/live", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...command, window: owner, seq: ++seq}), keepalive, signal: AbortSignal.timeout(3000)});
      const data = await res.json();
      if (!res.ok) throw Object.assign(new Error(data.error || "게임 연결을 확인해 주세요."),
        {refresh: data.refresh, retry: data.retry, told: true});
      return data;
    }

    function stop(event) {
      if (closed) return;
      clearTimeout(timer); closed = true;
      window.removeEventListener("pagehide", stop);
      document.removeEventListener("visibilitychange", checkVisibility);
      window.removeEventListener("keydown", waitForSave, true);
      if (event?.type === "pagehide") dialog.close();
      // 탭을 닫는 순간에도 저장 요청을 연결 끊기로 덮지 않아요.
      if (saving && event?.type === "pagehide") {
        if (queue?.action === "commit") send(queue, true).catch(() => {});
        return;
      }
      send({action: "close"}, true).catch(() => {});
    }

    function diff() {
      return Object.fromEntries(current.available.filter(k => draft[k] !== base[k]).map(k => [k, draft[k]]));
    }
    function edit(key, value) {
      if (lock || !current?.available.includes(key)) return;
      savedDraft = null;
      draft[key] = value;
      const patch = diff();
      paint();
      schedule(Object.keys(patch).length ? {action: "preview", patch, revision: current.revision}
                                         : {action: "cancel", revision: current.revision});
    }

    function draw() {
      parts.replaceChildren(); rows.clear();
      parts.scrollTop = 0;
      for (const b of groups.children) b.setAttribute("aria-pressed", String(b.dataset.group === group));
      for (const item of schema.options.filter(o => o.tab === group)) {
        const {key, type} = item;
        const row = make("div", "live-row"), desc = make("div");
        const id = "live-" + key;
        const label = make("label", "", item.label);
        label.htmlFor = id;
        desc.append(label);
        const hint = make("small", "hint", [item.apply === "next" ? "다음 장면부터" : "", item.help].filter(Boolean).join(" · "));
        hint.id = id + "-hint";
        if (hint.textContent) desc.append(hint);
        row.append(desc);
        let control, update;
        if (type === "choice") {
          control = make("select", "in");
          const values = item.values.map(v => v.value);
          for (const entry of item.values) control.add(new Option(entry.text, String(entry.value)));
          control.addEventListener("change", () => edit(key, values[control.selectedIndex]));
          const options = Array.from(control.options);
          update = value => {
            const choices = current.choices[key];
            options.forEach((o, i) => disable(o, !choices?.includes(values[i])));
            if (control.value !== String(value)) control.value = String(value);
          };
          row.append(control);
        } else if (type === "bool") {
          control = button("", () => edit(key, !draft[key]), "btn live-toggle");
          control.setAttribute("role", "switch");
          update = value => {
            attrIfChanged(control, "aria-checked", String(value));
            textIfChanged(control, value ? "켜짐" : "꺼짐");
          };
          row.append(control);
        } else {
          const slider = make("div", "live-slider");
          const amount = make("span", "num");
          amount.setAttribute("aria-hidden", "true");
          control = make("input");
          Object.assign(control, {type: "range", min: item.min, max: item.max, step: item.step});
          control.addEventListener("input", () => edit(key, control.valueAsNumber));
          update = value => {
            if (control.valueAsNumber !== value) control.value = value;
            const part = 100 * (control.valueAsNumber - item.min) / (item.max - item.min || 1);
            control.style.setProperty("--at", part.toFixed(1) + "%");
            const text = String(value) + (item.unit || (key === "textWide" ? "%" : ""));
            textIfChanged(amount, text);
            attrIfChanged(control, "aria-valuetext", text);
          };
          slider.append(control, amount);
          row.append(slider);
        }
        control.id = id;
        control.setAttribute("aria-label", item.label);
        if (hint.textContent) control.setAttribute("aria-describedby", hint.id);
        rows.set(key, {row, control, update, label: item.label});
        parts.append(row);
      }
      paint();
    }

    function paint() {
      const can = current.view === "ready" || current.view === "preview";
      for (const [key, row] of rows) {
        const enabled = current.available.includes(key);
        disable(row.control, lock || !can || !enabled);
        row.row.classList.toggle("live-unavailable", !enabled);
        row.row.classList.toggle("live-changed", draft[key] !== base[key]);
        attrIfChanged(row.control, "aria-label", row.label + (draft[key] !== base[key] ? " · 변경" : "") + (!enabled ? " · 지금은 잠김" : ""));
        row.update(draft[key]);
      }
      const clean = !Object.keys(diff()).length;
      const inactive = Object.keys(draft).some(k => draft[k] !== base[k] && !current.available.includes(k));
      disable(commit, lock || !can || clean || inactive);
      disable(cancel, lock || !can || clean && current.view !== "preview");
      disable(leave, saving);
      disable(exit, saving);
      if (retry.hidden !== !savedDraft) retry.hidden = !savedDraft;
      disable(retry, !can || lock || !savedDraft || Object.keys(savedDraft).some(k =>
        !current.available.includes(k) || current.choices[k] && !current.choices[k].includes(savedDraft[k])));
      if (inactive && can) outcome = "미리 본 항목이 잠겼어요. 변경을 취소한 뒤 다시 골라 주세요.";
      if (!dialog.box.contains(document.activeElement)) {
        (saving ? dialog.box : groups.querySelector('[aria-pressed="true"]') || exit).focus({preventScroll: true});
      }
    }

    function update(data) {
      if (data.schema) schema = data.schema;
      if (!data.state) {
        if (link !== data.link) {
          mark.textContent = data.link || "";
          // Keep the six characters intact for copying, and read them separately.
          mark.setAttribute("aria-label", Array.from(mark.textContent).join(" "));
          dialog.box.scrollTop = 0;
        }
        link = data.link;
        steps.hidden = !!link;
        pairing.hidden = promptActions.hidden = !link;
        approve.hidden = !link || data.approved;
        approved.hidden = !data.approved;
        if (data.approved) {
          if (decline.textContent !== "연결 끊기") decline.textContent = "연결 끊기";
          say("게임에서 같은 번호를 확인하고 [연결 확인]을 눌러 주세요.");
        } else if (link) say("게임 창과 여섯 글자가 모두 같을 때만 허용해 주세요.");
        return;
      }
      const first = !current;
      const different = current && current.revision !== data.state.revision;
      const changes = current && diff();
      current = data.state;
      const other = current.view === "editing" || current.view === "protected";
      const result = data.result;
      const changed = result && result.id > ack;
      if (changed) ack = result.id;
      const refreshed = mustRead;
      const committed = changed && result.action === "commit" && result.code === "ok";
      const rejected = changed && result.code !== "ok" && !queue;
      const superseded = different && !committed;
      if (rejected || superseded || other || mustRead) {
        if (!committed && changes && Object.keys(changes).length) savedDraft = changes;
        queue = null;
        outcome = rejected ? notes[result.code] : savedDraft ? notes.stale : "";
      }
      if (first || other || wasEditing || superseded || (!queue && !data.pending && current.view === "ready")) {
        base = {...current.values};
        draft = {...base};
      }
      // In short windows the whole sheet scrolls. Bring terminal results and
      // newly locked states back into view without interrupting a slider drag.
      if ((other && !wasEditing) || superseded || refreshed || rejected || committed) dialog.box.scrollTop = 0;
      wasEditing = other;
      mustRead = false;
      if (rejected || refreshed) {
        draft = {...current.values};
      } else if (changed && !queue && (!other || committed) && !superseded) {
        savedDraft = null;
        outcome = result.action === "commit" ? "게임에 저장했어요." :
          result.action === "cancel" ? "저장 전으로 돌렸어요." : "게임에 미리 보여요. 저장하지 않고 닫으면 원래대로 돌아가요.";
      }
      saving = data.pending === "commit" || queue?.action === "commit";
      lock = saving;
      if (first) {
        intro.hidden = promptActions.hidden = true;
        mark.textContent = "";
        mark.removeAttribute("aria-label");
        setConnected(true);
        editor.hidden = actions.hidden = false;
        for (const tab of schema.tabs) {
          const b = button(tab.label, () => { group = tab.id; draw(); });
          b.dataset.group = tab.id;
          groups.append(b);
        }
        draw();
        groups.querySelector('[aria-pressed="true"]').focus({preventScroll: true});
      } else paint();
      say(current.view === "protected" ? "모드가 쉬고 있어요. 게임에서 다시 켜 주세요." :
          other ? "게임에서 [설정으로] → [닫기]를 누르면 여기서 조절할 수 있어요." :
          lock ? "게임에서 확인하고 있어요." : data.pending || queue ? "미리보기를 바꾸고 있어요." :
          outcome || "고르면 게임에서 바로 보여요. 닫으면 저장 전으로 돌아가요.");
    }

    function schedule(command) {
      if (closed || lock) return;
      // 계속 끌어도 첫 40ms 뒤에는 보내요. 매번 시간을 다시 세면 손을 뗄 때까지 보이지 않아요.
      const dragging = queue?.action === "preview" && command.action === "preview";
      queue = command;
      lock = saving = command.action === "commit";
      if (current) paint();
      if (dragging) return;
      clearTimeout(timer);
      if (!waiting && command.action === "commit") void pump();
      else if (!waiting) timer = setTimeout(pump, command.action === "preview" ? 40 : 0);
    }
    async function pump() {
      if (closed || waiting) return;
      const cmd = queue || (document.hidden ? {action: "read", hidden: true} : {action: "read"});
      queue = null; waiting = true;
      try {
        const data = await send(cmd, cmd.action === "commit");
        if (closed && cmd.action === "open") void send({action: "close"}, true).catch(() => {});
        if (!closed) update(data);
      } catch (e) {
        if (closed) return;
        if (cmd.action === "open" && e.retry && reopen++ < 7) {
          queue = cmd;
          say("앞서 연 게임 창이 닫히면 다시 연결해요.");
          return;
        }
        if (e.refresh && current) {
          queue = null;
          mustRead = true;
          lock = true;
          paint();
          say(e.message);
          return;
        }
        exit.disabled = false;
        saving = false;
        stop();
        editor.hidden = actions.hidden = promptActions.hidden = true;
        setConnected(false);
        intro.replaceChildren(make("p", "", e.told ? e.message : "설정 서버의 응답을 받지 못했어요."),
          button("다시 연결", () => { dialog.close(); start(); }, "btn pri"));
        intro.hidden = false;
        intro.querySelector("button").focus();
        say("게임에서 변경 상태를 확인해 주세요. 저장하지 않은 값은 연결이 끝나면 돌아가요.");
      } finally {
        waiting = false;
        if (!closed) timer = setTimeout(pump, queue?.action === "open" ? 250 : queue || mustRead ? 0 : current ? 260 : 450);
      }
    }
    function checkVisibility() {
      if (!waiting && !closed && !queue) { clearTimeout(timer); void pump(); }
    }
    document.addEventListener("visibilitychange", checkVisibility);
    window.addEventListener("pagehide", stop);
    schedule({action: "open"});
  }
  launcher.addEventListener("click", start);
})();
