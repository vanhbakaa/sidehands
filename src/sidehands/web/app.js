// The page around the picture: the story of what happens, giving orders, answering questions, and the settings.
"use strict";
const NEW = "+new", app = $("#app"), story = $("#story"), feed = $("#feed"), text = $("#text"), dock = $("#dock");
let ws, st = { rooms: [], agents: [], asks: [] }, away = location.protocol === "https:", brains = null, to = NEW, draft = "", spoken = false, started = false;
const send = (o) => { if (ws?.readyState === 1) ws.send(JSON.stringify(o)); };
const who = (name) => st.agents.find((a) => a.name === name), colour = (name) => who(name)?.color, roomName = (r) => (r === "main" ? tr("Background") : r === "your windows" ? tr("Your windows") : r);
/** "Shop · Orders" and "Shop · Mail" begin the same; the rest is enough to tell them apart. */
const nick = (name) => { const at = name.indexOf(" · ") + 3; return at > 3 && st.agents.every((a) => a.name.startsWith(name.slice(0, at))) ? name.slice(at) : name; };
/** Rebuilds something only when what it shows is different from last time. */
const shown = new Map(), changed = (what, now) => { const key = JSON.stringify(now); if (shown.get(what) === key) return false; shown.set(what, key); return true; };
const label = (e, name, ic) => { if (ic) e.replaceChildren(icon(ic)); e.title = e.ariaLabel = name; };

function toast(words, stay) {
  for (const t of $("#toasts").children) if (t.textContent === words) return t;
  const t = h("p", {}, words);
  $("#toasts").append(t);
  if (!stay) setTimeout(() => { t.style.opacity = 0; setTimeout(() => t.remove(), 260); }, 3200 + words.length * 35);
  return t;
}
function sure(question, yes, then) {
  const d = $("#sure"), [no, ok] = d.querySelectorAll("button");
  $("p", d).textContent = question; no.textContent = tr("Cancel"); ok.textContent = yes;
  no.onclick = () => d.close(); ok.onclick = () => { d.close(); then(); };
  d.showModal();
}

// ----- the connection -----
let lost = null;
function connect() {
  const mine = ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/live`);
  let told = false;
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    lost?.remove(); lost = null;
    story.replaceChildren(); dock.replaceChildren(); groups.clear(); tales.clear(); shown.clear(); known.clear(); asked = ""; cut = -1; scene = waiting = null; story.classList.add("still");
    send({ do: "view", on: !document.hidden }); send({ do: "brains" }); order();
    if ($("#settings").open) turn(tab);
  };
  ws.onmessage = ({ data }) => {
    if (typeof data !== "string") return picture(mine, data);
    const d = JSON.parse(data);
    if (d.rooms) { hear(d); if (!told) { told = true; setTimeout(begin, 60); } } else if (d.log) { tell(d.log); } else if (d.brains) { brains = d.brains; composer(); ideas(); if (tab === "models") page(); } else if (d.models) { found[d.models.id] = d.models; if (tab === "models") page(); } else if (d.windows) { wins = d.windows; if (tab === "windows") page(); } else if (d.hired) { draft = ""; to = d.hired; composer(); } else if (d.error) {
      toast(d.error);
      if (draft && !text.value) { text.value = draft; grow(); }
      draft = "";
    }
  };
  ws.onclose = async (e) => {
    if (e.code === 4001 || away && (await fetch("/", { redirect: "manual" }).catch(() => ({}))).type === "opaqueredirect") return location.replace("/pair");
    app.classList.remove("loading");
    // Sidehands started again and this page has the key of before. Loading it again tells the app around it to get the new one.
    if (only && (await fetch("/").catch(() => ({}))).status === 403) return location.reload();
    lost ??= toast(tr(away || only ? "Connection lost, trying again…" : "Not running. Open it again with: sidehands watch"), true);
    setTimeout(connect, 1500);
  };
}
/** The first look is complete: show the page, and from now on let things move. */
function begin() {
  feed.scrollTop = feed.scrollHeight;
  requestAnimationFrame(() => {
    app.classList.remove("loading"); story.classList.remove("still"); started = true;
    setTimeout(() => app.classList.add("moves"), 50);
    if (!touch.matches && !only) text.focus();
  });
}
document.addEventListener("visibilitychange", () => send({ do: "view", on: !document.hidden }));

// ----- what is going on now -----
const mood = (a) => (a.paused || st.paused && a.state === "working" ? "Paused" : st.asks.some((q) => q.who === a.name) ? "Waiting for you" : a.busy ? "Working" : a.state === "working" ? "Thinking" : { done: "Done", stopped: "Stopped", failed: "Failed" }[a.state] || (a.idle ? "Idle" : "Connected"));
const lively = (m) => m === "Working" || m === "Thinking";
function hear(d) {
  st = d; away = d.away;
  if (to !== NEW && to && !who(to)) to = NEW;
  fresh();
  choices(d);
  const own = d.watch ? who(d.watch)?.open : d.room, alone = d.watch ? d.agents.filter((a) => a.open === own).length === 1 : d.picked || d.rooms.length === 1;
  if (changed("rooms", [d.rooms, d.room, d.empty, d.watch, alone])) {
    const none = !d.rooms.includes(d.room), bare = none || d.empty;
    if (bare) $("#blank").textContent = d.watch ? tr("{who} has no window open right now", { who: nick(d.watch) }) : tr("Nothing is open here yet");
    if (bare || d.cut === cut) $("#blank").classList.toggle("gone", !bare);  // of another room it shows the picture when that comes
    $("#drive").hidden = none || !!d.watch && bare; $("#shut").hidden = only || bare || d.room === "your windows" || !alone;
    if ($("#drive").hidden && driving) hands(false);
  }
  if (changed("paused", d.paused)) { label($("#pause"), tr(d.paused ? "Resume everyone" : "Pause everyone"), d.paused ? "play" : "pause"); $("#pause").classList.toggle("on", d.paused); }
  $("#phone").hidden = away || only; $("#phone").classList.toggle("live", !!d.remote?.devices.some((x) => x.here));
  if (changed("asks", d.asks)) cards();
  if (changed("agents", [d.watch, d.asks.map((q) => q.who), d.paused, d.agents.map((a) => [a.name, a.state, a.busy, a.paused, a.idle, a.model, a.room])])) { agents(); composer(); }
  if (tab === "remote" && changed("remote", d.remote)) page();
  point(d.agents, d.room, d.cut);
}
/** What there is to look at: everything being worked on, or one agent. With only one thing there is nothing to choose. */
function choices(d) {
  const agents = d.agents.filter((a) => a.open || a.name === d.watch), left = only ? [] : d.left || [];
  const all = d.watch === undefined || agents.length + left.length < 2 && !d.watch && !d.picked ? [] : [
    { text: tr("Everything"), on: !d.watch && !d.picked, go: { do: "watch" } },
    ...agents.map((a) => ({ text: nick(a.name), title: a.name, color: a.color, live: lively(mood(a)), on: a.name === d.watch, go: { do: "watch", name: a.name } })),
    ...left.map((r) => ({ text: r === "your windows" ? tr("Shared windows") : r === "main" ? tr("Left open") : tr("Left open: {what}", { what: r }), on: d.picked && r === d.room, go: { do: "room", room: r } }))];
  if (!changed("choices", all)) return;
  $("#rooms").replaceChildren(...all.map((x) => h("button", { role: "tab", ariaSelected: String(x.on), title: x.title || "", class: x.live ? "works" : "", color: x.color, onclick: () => send(x.go) }, x.color && h("i", { class: "dot" }), h("span", {}, x.text))));
  $("#rooms").hidden = !all.length;
}
let isFresh = true;
const fresh = () => {
  const f = !only && !spoken && !st.rooms.length && !st.agents.length, go = () => { app.classList.toggle("fresh", isFresh); fit(); };
  if (f === isFresh) return;
  isFresh = f;
  if (started && !calm.matches && !document.hidden && document.startViewTransition) document.startViewTransition(go); else go();
};

function agents() {
  if (only) return board();
  const old = new Map([...dock.children].map((e) => [e.name, e]));
  st.agents.forEach((a, i) => {
    let e = old.get(a.name);
    old.delete(a.name);
    if (!e) {
      e = h("article", { class: "agent", color: a.color }, h("header", {}, h("i", { class: "dot" }), h("div", {}, h("b", {}, a.name), h("small")), h("button", { class: "icon" }), h("button", { class: "icon" })), h("ol", { "data-none": tr("No steps yet") }, (tales.get(a.name) || []).map(row).reverse()));
      e.name = a.name;
      const [hold, stop] = e.querySelectorAll("button");
      e.hold = hold; e.stop = stop;
      label(stop, tr("Stop {who}", { who: a.name }), "stop");
      hold.onclick = () => send({ do: "pause_agent", name: a.name, on: !who(a.name).paused });
      stop.onclick = () => send({ do: "stop_agent", name: a.name });
    }
    const m = mood(a), s = $("small", e);
    e.title = [a.name, a.model, roomName(a.room)].filter(Boolean).join(" · ");
    s.textContent = tr(m); s.className = lively(m) ? "shine" : ""; e.classList.toggle("works", lively(m));
    label(e.hold, tr(a.paused ? "Resume" : "Pause"), a.paused ? "play" : "pause");
    e.stop.hidden = a.state !== "working"; e.hold.hidden = !!a.state && a.state !== "working";
    if (dock.children[i] !== e) dock.insertBefore(e, dock.children[i] || null);
  });
  for (const e of old.values()) e.remove();
  if (only) fit();
  const at = near();
  const busy = st.agents.filter((a) => lively(mood(a)) || mood(a) === "Waiting for you"), now = $("#now"), lines = new Map([...now.children].map((e) => [e.name, e]));
  for (const a of busy) {
    let p = lines.get(a.name);
    lines.delete(a.name);
    if (!p) { p = h("p", { color: a.color }, h("i", { class: "dot" }), h("span", {})); p.name = a.name; now.append(p); }
    const m = mood(a);
    $("span", p).textContent = `${a.name} · ${tr(m)}`; $("span", p).className = lively(m) ? "shine" : "";
  }
  for (const e of lines.values()) e.remove();
  if (at) bottom();
}

function cards() {
  const n = st.asks.length, box = $("#asks"), at = near();
  document.title = (n ? `(${n}) ` : "") + "Sidehands";
  for (const e of [...box.children]) if (!st.asks.some((q) => q.id === e.ask)) e.remove();
  for (const q of st.asks) {
    if ([...box.children].some((e) => e.ask === q.id)) continue;
    const answer = (yes) => () => send({ do: "answer", id: q.id, yes });
    const e = h("div", { class: "ask", color: colour(q.who), role: "alertdialog" }, h("div", { class: "name" }, h("i", { class: "dot" }), q.window ? tr("{who} asks to use “{what}”", { who: q.who, what: q.window }) : tr("{who} asks you", { who: q.who })), h("p", {}, q.text),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: answer(false) }, tr(q.window ? "Don't allow" : "No")), h("button", { class: "btn main", onclick: answer(true) }, tr(q.window ? "Allow" : "Yes"))));
    e.ask = q.id;
    box.append(e);
  }
  if (at) bottom();
}

// ----- the story so far -----
const groups = new Map(), tales = new Map(), LOOK = { click: "pointer", type: "text", set: "text", key: "keyboard", scroll: "scroll", drag: "drag", wait: "clock" };
const short = (s) => String(s).replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""), clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
function words(e) {
  if (e.kind === "open") return tr("Opened {what}", { what: short(e.what) });
  if (e.kind === "fail") return tr("Did not work: {what}", { what: e.text });
  const what = e.step === "key" ? e.keys : e.name;
  return tr(what ? { click: "Clicked {what}", set: "Filled in {what}", key: "Pressed {what}" }[e.step] || "" : "", { what }) || tr({ click: "Clicked", type: "Typed text", set: "Filled in a field", key: "Pressed {what}", scroll: "Scrolled", drag: "Dragged", wait: "Waited", close: "Closed the page" }[e.step] || e.step || "");
}
const row = (e) => h("li", { class: e.kind === "fail" ? "step bad" : "step", title: e.title || "" }, icon(e.kind === "open" ? "window" : e.kind === "fail" ? "alert" : LOOK[e.step] || "pointer", 15), h("span", {}, words(e)), h("time", {}, clock(e.t)));
const NOTES = {
  paused: () => [tr("You paused everyone"), "pause"], resumed: () => [tr("You let everyone go on"), "play"], closed: (e) => [tr("You closed {what}", { what: roomName(e.room) }), "x"],
  shared: (e) => [tr("You shared “{what}”", { what: e.title }), "window"], unshared: (e) => [tr("You stopped sharing “{what}”", { what: e.title }), "window"],
  ask: (e) => [e.window ? tr("{who} asked to use “{what}”: {why}", { who: e.who, what: e.window, why: e.text }) : tr("{who} asked: {why}", { who: e.who, why: e.text })],
  allowed: (e) => [e.window ? tr("You let {who} use “{what}”", { who: e.to, what: e.window }) : tr("You said yes to {who}", { who: e.to }), "check"], refused: (e) => [e.window ? tr("You did not let {who} use “{what}”", { who: e.to, what: e.window }) : tr("You said no to {who}", { who: e.to }), "x"],
  remote_on: () => [tr("Remote access is on"), "phone"], remote_off: () => [tr("Remote access is off"), "phone"], paired: (e) => [tr("{what} connected", { what: e.name }), "phone"],
};
const near = () => feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90, bottom = () => feed.scrollTo({ top: feed.scrollHeight, behavior: started && !calm.matches && !document.hidden ? "smooth" : "instant" });

function tell(log) {
  const at = near();
  for (const e of log) {
    if (e.kind === "say") {
      spoken = true;
      groups.delete(e.who); groups.delete(e.to);
      if (!e.to) groups.clear();
      if (e.who === "person") story.append(h("div", { class: "mine" }, h("small", {}, e.to ? tr("to {who}", { who: e.to }) : tr("to everyone")), e.text));
      else story.append(h("div", { class: "theirs", color: colour(e.who) }, h("div", { class: "name" }, h("i", { class: "dot" }), e.who, e.to && e.to !== "person" && h("em", {}, tr("to {who}", { who: e.to }))), markdown(e.text)));
    } else if (e.kind === "do" || e.kind === "open" || e.kind === "fail") work(e);
    else if (NOTES[e.kind]) { const [s, ic] = NOTES[e.kind](e); story.append(h("p", { class: "note", color: colour(e.who) }, ic ? icon(ic, 15) : h("i", { class: "dot" }), h("span", {}, s))); }
  }
  if (only) board();
  fresh();
  if (at || log.some((e) => e.kind === "say" && e.who === "person")) bottom();
}
/** Steps in a row by one agent are one line that opens up. */
function work(e) {
  const tale = tales.get(e.who) || tales.set(e.who, []).get(e.who), card = [...dock.children].find((c) => c.name === e.who);
  tale.push(e);
  if (tale.length > (only ? 80 : 14)) tale.shift();
  if (only) return;
  if (card) { const ol = $("ol", card); ol.prepend(row(e)); while (ol.children.length > 14) ol.lastChild.remove(); }
  let g = groups.get(e.who);
  if (!g) {
    const list = h("ol"), last = h("span"), n = h("small"), el = h("div", { class: "steps", color: colour(e.who) }, h("button", { ariaExpanded: "false", onclick: (c) => { const open = el.classList.toggle("open"); c.currentTarget.ariaExpanded = open; } }, h("i", { class: "dot" }), h("b", {}, e.who), last, n, icon("right", 16)), h("div", {}, list));
    groups.set(e.who, g = { list, last, n, count: 0 });
    story.append(el);
  }
  g.last.textContent = words(e); g.n.textContent = ++g.count;
  g.list.append(row(e));
  if (g.list.children.length > 200) g.list.firstChild.remove();
}

// ----- only watching: what is going on in one line, and the steps of each agent under the window they were made in -----
const FAILED = { click: "Could not click", set: "Could not type", type: "Could not type", key: "Could not type", scroll: "Could not scroll", drag: "Could not drag", wait: "What it waited for did not come" };
const plainly = (e, last) => (e.kind === "fail" && FAILED[e.step] ? tr(FAILED[e.step]) : e.step === "wait" && last ? tr("Waiting for the page") : e.step === "click" && !e.name ? tr("Clicked in the page") : words(e));
/** The steps, newest first, in groups by window. The same step again only counts up, and waiting shows only while it lasts. */
function chapters(tale, live) {
  const out = [];
  let where = "";
  for (let i = tale.length - 1; i >= 0; i--) {
    const e = tale[i], last = i === tale.length - 1 && live;
    if (e.kind === "do" && e.step === "wait" && !last) continue;
    let part = out.at(-1);
    if (e.kind === "open" && !e.title) { if (!part) out.push(part = { where: "", steps: [], opens: true }); }  // it leads to the window of the steps after it
    else {
      where = (e.title || "").replace(/^\(\d+\+?\) /, "") || where;
      if (!part || part.where !== where) if (part && !part.where && !part.opens) part.where = where; else out.push(part = { where, steps: [] });
    }
    const text = plainly(e, last), same = part.steps.at(-1);
    if (same?.text === text) { same.n++; continue; }
    part.steps.push({ text, n: 1, t: e.t, bad: e.kind === "fail", more: e.kind === "fail" ? e.text : "", ic: e.kind === "open" ? "window" : e.kind === "fail" ? "alert" : LOOK[e.step] || "pointer" });
  }
  return out;
}
const opened = new Set();  // cards of agents at rest that the person opened
function board() {
  const now = Date.now() / 1000, all = st.agents.filter((a) => !st.watch || a.name === st.watch).map((a) => {
    const tale = tales.get(a.name) || [], last = tale.at(-1)?.t || 0, m = mood(a);
    // Between two steps an agent thinks for a while, and that is work too.
    const live = lively(m) || m === "Waiting for you" || m === "Paused" || now - last < 60 && m !== "Done" && m !== "Stopped" && m !== "Failed";
    return { a, last, live, state: live && !lively(m) && m !== "Waiting for you" && m !== "Paused" ? "Working" : m, parts: chapters(tale, live) };
  }).filter((x) => x.live || x.parts.length || st.watch);
  const live = all.filter((x) => x.live), rest = all.filter((x) => !x.live).sort((x, y) => y.last - x.last), newest = [...live].sort((x, y) => y.last - x.last)[0];
  const step = (x) => { const p = x.parts[0], s = p?.steps[0]; return s ? [s.text, p.where && tr("in {what}", { what: p.where })].filter(Boolean).join(" ") : ""; };
  const [head, more] = live.length > 1 ? [tr("{n} agents are working", { n: live.length }), step(newest) && `${nick(newest.a.name)}: ${step(newest)}`]
    : newest || st.watch && rest[0] ? [`${nick((newest || rest[0]).a.name)} · ${tr((newest || rest[0]).state)}`, step(newest || rest[0])]
      : [tr("Nobody is working on the screen right now"), rest[0] ? tr("Last to work: {who}, at {time}", { who: nick(rest[0].a.name), time: clock(rest[0].last) }) : tr("When an agent opens or clicks something, you see it here")];
  if (changed("doing", [head, more, newest?.a.color])) {
    const e = $("#doing");
    e.hidden = false; e.title = [head, more].filter(Boolean).join("\n"); e.classList.toggle("works", !!newest); e.style.setProperty("--c", newest?.a.color || "var(--faint)");
    e.replaceChildren(h("i", { class: "dot" }), h("div", {}, h("b", {}, head), more && h("span", {}, more)));
  }
  dock.classList.toggle("many", live.length > 1);
  const old = new Map([...dock.children].map((e) => [e.name, e]));
  [...live, ...rest].forEach((x, i) => {
    const { a } = x, open = x.live || opened.has(a.name) || !live.length && !i;
    let e = old.get(a.name);
    old.delete(a.name);
    if (!e) {
      shown.delete(`card ${a.name}`);
      e = h("article", { class: "agent", color: a.color }, h("header", {}, h("i", { class: "dot" }), h("div", {}, h("b", {}, a.name), h("small")), h("button", { class: "icon" }), h("button", { class: "icon" })), h("ol"));
      e.name = a.name;
      [e.hold, e.stop] = e.querySelectorAll("button");
      label(e.stop, tr("Stop {who}", { who: a.name }), "stop");
      e.hold.onclick = () => send({ do: "pause_agent", name: a.name, on: !who(a.name).paused });
      e.stop.onclick = () => send({ do: "stop_agent", name: a.name });
      $("header > div", e).onclick = () => { if (!opened.delete(a.name)) opened.add(a.name); board(); };
    }
    if (dock.children[i] !== e) dock.insertBefore(e, dock.children[i] || null);
    if (!changed(`card ${a.name}`, [nick(a.name), x.live, x.state, open, a.paused, a.state, x.parts])) return;
    e.classList.toggle("works", x.live && x.state !== "Paused"); e.classList.toggle("shut", !open);
    $("b", e).textContent = nick(a.name); e.title = a.name;
    $("small", e).textContent = x.live ? tr(x.state) : tr("Last step at {time}", { time: clock(x.last) });
    label(e.hold, tr(a.paused ? "Resume" : "Pause"), a.paused ? "play" : "pause");
    e.hold.hidden = !x.live && !a.paused; e.stop.hidden = a.state !== "working";
    $("ol", e).replaceChildren(...x.parts.flatMap((p) => [p.where && h("li", { class: "where", title: p.where }, p.where),
      ...p.steps.map((s) => h("li", { class: s.bad ? "step bad" : "step", title: s.more }, icon(s.ic, 15), h("span", {}, s.text, s.n > 1 && h("em", {}, ` ×${s.n}`)), h("time", {}, clock(s.t))))]).filter(Boolean));
  });
  for (const e of old.values()) e.remove();
  fit();
}

let stuck = true;
feed.addEventListener("scroll", () => { stuck = near(); }, { passive: true });
new ResizeObserver(() => { if (stuck) feed.scrollTop = feed.scrollHeight; }).observe(feed);

// ----- giving orders -----
const chosen = () => brains?.list.find((x) => x.id === brains.use), plain = (x) => x.name.split(" (")[0];
function grow() { text.style.height = "auto"; text.style.height = `${text.scrollHeight}px`; button(); }
function composer() {
  const a = who(to), x = chosen();
  $("#to").replaceChildren(...(a ? [h("i", { class: "dot", color: a.color }), h("span", {}, a.name)] : [h("span", {}, tr(to === NEW ? "New agent" : "Everyone"))]), icon("down", 14));
  $("#model").hidden = to !== NEW;
  $("#model").replaceChildren(h("span", {}, x?.ready ? [x.id !== "custom" && plain(x), x.model].filter(Boolean).join(" · ") : tr("Choose a model")));
  text.placeholder = to === NEW ? tr("Give it a task") : a ? tr("Message {who}", { who: a.name }) : tr("Message everyone");
  text.ariaLabel = text.placeholder;
  button();
}
/** The round button sends, and while the chosen agent works and nothing is typed it stops that agent. */
function button() {
  const stop = !text.value.trim() && who(to)?.state === "working", b = $("#send");
  if (changed("send", stop)) b.replaceChildren(icon(stop ? "stop" : "up", 18));
  b.title = b.ariaLabel = stop ? tr("Stop {who}", { who: to }) : tr("Send"); b.disabled = !stop && !text.value.trim();
}
text.addEventListener("input", grow);
text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); $("#composer").requestSubmit(); } });
$("#composer").onsubmit = (e) => {
  e.preventDefault();
  const words = text.value.trim();
  if (!words) return void (who(to)?.state === "working" && send({ do: "stop_agent", name: to }));
  if (ws.readyState !== 1) return;
  if (to === NEW && !chosen()?.ready) { toast(tr("Choose a model first")); return turn("models"); }
  send(to === NEW ? { do: "hire", text: draft = words } : { do: "say", text: words, to });
  text.value = ""; grow();
};
$("#model").onclick = () => turn("models");
$("#to").onclick = (e) => menu(e.currentTarget, [[NEW, tr("New agent"), h("i", { class: "dot" })], ...(st.agents.length > 1 ? [["", tr("Everyone"), h("i", { class: "dot" })]] : []), ...st.agents.map((a) => [a.name, a.name, h("i", { class: "dot", color: a.color })])], to, (v) => { to = v; composer(); text.focus(); });
function menu(from, items, now, pick) {
  const m = h("div", { class: "menu", role: "menu" }, items.map(([v, name, mark]) => h("button", { role: "menuitemradio", ariaChecked: String(v === now), onclick: () => { shut(); pick(v); } }, mark, h("span", {}, name), v === now && icon("check", 16))));
  const shut = () => { m.remove(); removeEventListener("pointerdown", out, true); removeEventListener("keydown", key, true); };
  const out = (e) => { if (!m.contains(e.target)) { shut(); if (from.contains(e.target)) from.addEventListener("click", (c) => c.stopImmediatePropagation(), { once: true, capture: true }); } };
  const key = (e) => {
    const all = [...m.children], i = all.indexOf(document.activeElement);
    if (e.key === "Escape") { shut(); from.focus(); } else if (e.key === "ArrowDown") all[(i + 1) % all.length].focus(); else if (e.key === "ArrowUp") all[(i - 1 + all.length) % all.length].focus(); else return;
    e.preventDefault();
  };
  document.body.append(m);
  const r = from.getBoundingClientRect();
  m.style.left = `${Math.max(12, Math.min(r.left, innerWidth - m.offsetWidth - 12))}px`; m.style.bottom = `${innerHeight - r.top + 6}px`;
  (m.querySelector("[aria-checked=true]") || m.firstChild).focus({ preventScroll: true });
  addEventListener("pointerdown", out, true); addEventListener("keydown", key, true);
}
function ideas() {
  const link = (ic, name, more, to) => h("button", { type: "button", class: "link", onclick: () => turn(to) }, icon(ic, 20), h("span", {}, h("b", {}, tr(name)), h("small", {}, tr(more))));
  const own = !away && link("terminal", "Use an agent you already have", "Claude Code, Codex or any MCP client", "own"), far = !away && link("phone", "Give orders from your phone", "Scan a code, then use it from anywhere", "remote");
  if (!changed("ideas", [away, !!chosen()?.ready])) return;
  const tasks = ["Compare three wireless headphones under $100 and tell me which one to get", "Look up the weather for tomorrow and tell me what to wear", "Open Calculator and work out 18% of 2,450"];
  $("#ideas").replaceChildren(...(chosen()?.ready ? tasks.map((t) => h("button", { type: "button", onclick: () => { text.value = tr(t); grow(); text.focus(); } }, tr(t))) : [link("spark", "Choose a model first", "It takes a minute, once", "models")]), ...[own, far].filter(Boolean));
  $("#ideas").classList.toggle("three", !chosen()?.ready);
}

// ----- settings -----
const TABS = [["models", "Models", "spark"], ["own", "Your agent", "terminal"], ["remote", "Remote access", "phone"], ["windows", "Shared windows", "window"]], found = {};
const ABOUT = { claude: "Runs the Claude Code you installed and signed in to yourself.", codex: "Runs the Codex you installed and signed in to yourself." };
let tab = "", wins = null, typing = false, polling = 0;
function turn(t) {
  tab = only ? "windows" : away && (t === "remote" || t === "own") ? "models" : t;
  shown.delete("remote");
  if (tab === "models" && brains?.use && !found[brains.use]) send({ do: "brain", id: brains.use, list: true });
  clearInterval(polling);
  const again = { windows: () => send({ do: "windows" }), remote: tick1 }[tab];
  if (again) { again(); polling = setInterval(again, tab === "windows" ? 3000 : 1000); }
  const list = $("#settings .tabs");
  list.replaceChildren(...TABS.filter(([i]) => (only ? i === "windows" : !away || i === "models" || i === "windows")).map(([i, name, ic]) => h("button", { role: "tab", ariaSelected: String(i === tab), onclick: () => turn(i) }, phone.matches ? null : icon(ic, 18), tr(name))));
  $("[aria-selected=true]", list)?.scrollIntoView({ block: "nearest", inline: "center" });
  $("#page").replaceChildren();
  page();
  if (!$("#settings").open) $("#settings").showModal();
  $("#page").scrollTop = 0;
  $("#page .fields")?.scrollIntoView({ block: "nearest" });
}
/** Draws the open tab again and keeps what is being typed. */
function page() {
  const had = document.activeElement?.id, el = had && had.startsWith("f_") && document.getElementById(had), kept = el && el.tagName === "INPUT" ? el.value : null;
  $("#page").replaceChildren(...PAGES[tab]().flat().filter(Boolean));
  const now = el && document.getElementById(had);
  if (now) { if (kept != null && now.tagName === "INPUT" && now.type !== "checkbox") now.value = kept; now.focus(); }
}
const title = (name, about) => [h("h3", {}, tr(name)), h("p", { class: "about" }, tr(about))];
const copy = (value) => h("button", { class: "icon", title: tr("Copy"), ariaLabel: tr("Copy"), onclick: (e) => { const b = e.currentTarget; navigator.clipboard.writeText(value).then(() => { b.replaceChildren(icon("check")); setTimeout(() => b.replaceChildren(icon("copy")), 1200); toast(tr("Copied")); }); } }, icon("copy"));

const PAGES = {
  models() {
    if (!brains) return [];
    const state = (x) => (x.ready ? "Ready" : ABOUT[x.kind] ? "Not installed" : x.id === "custom" && !x.base ? "Needs an address" : x.id !== "custom" && !x.key ? "Needs an API key" : "Needs a model");
    const rows = brains.list.filter((x) => !away || x.ready).map((x) => {
      const on = x.id === brains.use;
      return h("div", {}, h("button", { class: "item", role: "radio", ariaChecked: String(on), onclick: () => { if (!on) { delete found[x.id]; send({ do: "brain", id: x.id, list: true }); } } }, h("i", { class: "radio" }), h("span", {}, x.name), h("small", { class: x.ready ? "good" : "" }, tr(state(x)))), on && fields(x));
    });
    return [title("Models", "Used for the agents you start here. Agents that connect by themselves bring their own model."), h("div", { class: "list", role: "radiogroup" }, rows), h("p", { class: "small" }, tr(away ? "Keys and addresses are changed on the computer itself." : "Keys are encrypted with your Windows account and stay on this computer."))];
  },
  own() {
    const line = "claude mcp add sidehands -- sidehands mcp";
    return [title("Your agent", "Run this once in a terminal, then ask your agent to use Sidehands."), h("div", { class: "link-row" }, h("code", { class: "cmd" }, line), copy(line)), h("p", { class: "small" }, tr("Any other MCP client: command {a}, argument {b}.", { a: "sidehands", b: "mcp" }))];
  },
  remote() {
    const r = st.remote, top = title("Remote access", "Watch, talk to your agents and answer them from your phone or another computer.");
    if (!r) return top;
    if (r.state === "starting" || r.state === "getting") return [top, h("div", { class: "wait" }, h("i", { class: "spin" }), tr(r.state === "getting" ? "Downloading cloudflared…" : "Opening the tunnel…")), h("button", { class: "btn", onclick: () => send({ do: "remote", on: false }) }, tr("Cancel"))];
    if (r.state !== "on") {
      const own = h("input", { class: "field", id: "f_own", type: "url", placeholder: "https://computer.example.com", value: localStorage.address || "", onchange: () => { localStorage.address = own.value.trim(); } });
      return [top, r.error && h("p", { class: "oops" }, r.error), h("button", { class: "btn main", onclick: () => send({ do: "remote", on: true, address: own.value.trim(), get: r.missing }) }, tr(r.missing ? "Download and turn on" : "Turn on")),
        h("p", { class: "small" }, tr(r.missing ? "This needs cloudflared, a free tool from Cloudflare. It is downloaded from their GitHub page and checked." : "The address is made by Cloudflare and changes each time. What you see and type passes through their network.")),
        h("details", { open: typing || !!localStorage.address, ontoggle: (e) => { typing = e.currentTarget.open; } }, h("summary", {}, tr("I have my own address")), own, h("p", { class: "small" }, tr("An https address that already leads to 127.0.0.1:{port} on this computer.", { port: +location.port + 1 })))];
    }
    const c = r.code, again = h("button", { class: "btn", onclick: () => send({ do: "code" }) }, tr("New code"));
    const scan = c ? h("div", { class: "scan" }, h("img", { src: c.qr, alt: "" }), h("div", {}, h("b", {}, tr("Scan this with your phone")), h("p", {}, tr("Or open {url} and type", { url: short(r.url) })), h("div", { class: "code" }, c.text), h("p", { id: "left" }), h("p", {}, tr("Whoever uses this code can command the agents on this computer. Do not share it.")))) : again;
    const list = r.devices.map((d) => h("div", { class: "item" }, icon("phone"), h("span", {}, d.name), h("small", { class: d.here ? "good" : "" }, d.here ? tr("Here now") : tr("Since {time}", { time: clock(d.since) })), h("button", { class: "btn", onclick: () => send({ do: "sign_out", id: d.id }) }, tr("Sign out"))));
    setTimeout(tick1);
    return [top, h("div", { class: "link-row" }, h("code", { class: "cmd" }, r.url), copy(r.url), h("button", { class: "btn bad", onclick: () => send({ do: "remote", on: false }) }, tr("Turn off"))), scan, h("h4", {}, tr("Devices")), list.length ? h("div", { class: "list" }, list) : h("p", { class: "small" }, tr("No device connected yet"))];
  },
  windows() {
    const top = title("Shared windows", "Agents may work in the windows you switch on, even while they sit behind others. They see nothing else of yours.");
    if (!wins) return [top, h("p", { class: "small" }, tr("Loading…"))];
    if (!wins.length) return [top, h("p", { class: "small" }, tr("No windows are open"))];
    return [top, h("div", { class: "list" }, wins.map((x) => h("label", { class: "item" }, icon("window"), h("span", {}, x.title), h("input", { type: "checkbox", class: "switch", id: `f_w${x.hwnd}`, checked: x.on, onchange: (e) => { x.on = e.currentTarget.checked; send({ do: "share", hwnd: x.hwnd, on: x.on }); } }))))];
  },
};
function fields(x) {
  const got = found[x.id], out = [], save = (o) => send({ do: "brain", id: x.id, ...o }), own = ABOUT[x.kind];
  const field = (name, e) => { e.classList.add("field"); out.push(h("label", { htmlFor: e.id }, tr(name)), e); }, pick = (id, options, value, onchange) => { const s = h("select", { id, onchange: () => onchange(s) }, options.map(([v, n]) => h("option", { value: v }, n))); s.value = value; return s; };
  if (!own && !away) {
    if (x.id === "custom") field("Address", h("input", { id: "f_base", type: "url", value: x.base, placeholder: "http://localhost:11434/v1", onchange: (e) => save({ base: e.target.value }) }));
    field("API key", h("input", { id: "f_key", type: "password", autocomplete: "off", placeholder: tr(x.key ? "Saved. Paste a new one to replace it" : x.id === "custom" ? "If it needs one" : "Paste it here"), onchange: (e) => { const key = e.target.value; e.target.value = ""; save({ key }); } }));
  }
  if (own || x.key || x.base && x.id === "custom") {
    const ids = (got?.models || []).map((m) => m.id);
    const model = pick("f_model", [...(own || !x.model ? [["", tr(own ? "Default" : got ? "Choose" : "Loading…")]] : []), ...(x.model && !ids.includes(x.model) ? [[x.model, x.model]] : []), ...ids.map((i) => [i, i]), ["+", tr("Type a name…")]], x.model, (s) => {
      if (s.value !== "+") return save({ model: s.value });
      const name = h("input", { id: "f_name", class: "field", value: x.model, onchange: () => save({ model: name.value.trim() }) });
      s.replaceWith(name); name.select();
    });
    field("Model", model);
    if (x.efforts.length) field("Effort", pick("f_effort", [["", tr("Default")], ...x.efforts.map((e) => [e, e])], x.effort, (s) => save({ effort: s.value })));
  }
  if (own && x.ready) out.push(h("p", {}, tr(own)));
  if (got?.error) out.push(h("p", { class: "bad" }, got.error));
  return h("div", { class: "fields" }, out);
}
function tick1() {
  const c = st.remote?.code, left = c && Math.round(c.until - Date.now() / 1000);
  if ($("#left")) { $("#left").textContent = left > 0 ? tr("Works once, for {time} more", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` }) : tr("The code has ended"); }
}
$("#settings").addEventListener("close", () => { tab = ""; clearInterval(polling); });
for (const d of document.querySelectorAll("dialog")) d.addEventListener("click", (e) => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close(); } });

// ----- the buttons that are always there -----
function hands(on) {
  drive(on);
  const b = $("#drive");
  b.replaceChildren(icon("pointer", 16), h("span", {}, tr(on ? "Stop controlling" : "Take control"))); b.classList.toggle("on", on);
  $("#typing").hidden = !on || !touch.matches;
}
function wide(on) {
  app.classList.toggle("wide", on);
  label($("#full"), tr(on ? "Leave full screen" : "Full screen"), on ? "small" : "full");
  if (on) document.documentElement.requestFullscreen?.().catch(() => {}); else if (document.fullscreenElement) document.exitFullscreen();
  fit();
}
$("#top .logo").append(logo(24));
$("#hello").append(h("h1", {}, tr("What should get done?")), h("p", {}, tr("Agents work in the background. Your mouse, keyboard and windows stay yours.")));
label($("#phone"), tr("Remote access"), "phone"); label($("#gear"), tr(only ? "Shared windows" : "Settings"), only ? "window" : "gear"); label($("#settled"), tr("Close"), "x"); label($("#typing"), tr("Keyboard"), "keyboard"); label($("#follow"), tr("Follow the work"), "follow"); label($("#shut"), tr("Close the apps here"), "x");
$("#settings h2").textContent = tr("Settings");
$("#follow").classList.toggle("on", follows);
$("#phone").onclick = () => turn("remote");
$("#gear").onclick = () => turn("models");
$("#settled").onclick = () => $("#settings").close();
$("#pause").onclick = () => send({ do: "pause", on: !st.paused });
$("#drive").onclick = () => hands(!driving);
$("#typing").onclick = () => (document.activeElement === keys ? keys.blur() : keys.focus({ preventScroll: true }));
$("#typing").addEventListener("pointerdown", (e) => e.preventDefault());
$("#follow").onclick = () => { follows = !follows; cam.free = false; $("#follow").classList.toggle("on", follows); aim(); };
$("#full").onclick = () => wide(!app.classList.contains("wide"));
$("#shut").onclick = () => sure(tr("Close every app that is open here?"), tr("Close them"), () => send({ do: "close_room" }));
document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && app.classList.contains("wide")) wide(false); });
const height = () => { app.style.setProperty("--h", `${visualViewport.height}px`); if (visualViewport.scale === 1) scrollTo(0, 0); fit(); };
if (window.visualViewport) { visualViewport.addEventListener("resize", height); height(); }
app.classList.toggle("only", only);
if (only) { $("#tools").prepend($("#doing")); $("#tools").after($("#rooms")); $("#full").after($("#pause"), $("#gear")); $("#stage").append($("#asks")); setInterval(() => { if (!document.hidden && ws.readyState === 1) board(); }, 5000); }
hands(false); wide(false); composer(); ideas(); connect();
