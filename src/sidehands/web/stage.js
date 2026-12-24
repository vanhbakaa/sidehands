// The live picture: drawing it as it streams in, the camera, the agents' pointers, and the person's own hands on it.
"use strict";
const calm = matchMedia("(prefers-reduced-motion: reduce)"), phone = matchMedia("(max-width: 899px) and (max-aspect-ratio: 5/4)"), touch = matchMedia("(pointer: coarse)");
const view = $("#view"), film = $("#film"), ghost = $("#ghost"), keys = $("#keys"), pen = film.getContext("2d", { alpha: false });

/** A critically damped spring: it can be sent somewhere else at any moment and never jerks or overshoots. */
class Spring {
  constructor(speed, near) { this.w = speed; this.near = near; this.jump(0); }
  jump(v) { this.v = this.to = v; this.s = 0; }
  step(dt) {
    const d = this.v - this.to, c = this.s + this.w * d, e = Math.exp(-this.w * dt);
    this.v = this.to + (d + c * dt) * e; this.s = (this.s - this.w * c * dt) * e;
    if (!calm.matches && (Math.abs(this.v - this.to) > this.near || Math.abs(this.s) > this.near * 9)) return true;
    this.jump(this.to);
    return false;
  }
}

let vw = 0, vh = 0, W = 1920, H = 1080, cut = -1, driving = false, follows = phone.matches, asked = "", free = [0, 0], looping = false, before = 0, lead = null;
const cam = { x: new Spring(9, .05), y: new Spring(9, .05), z: new Spring(9, .0004), free: false }, all = () => Math.min(vw / W, vh / H), scale = () => all() * Math.exp(cam.z.v);
const pointers = new Map(), rings = new Map(), reel = [];

// ----- pictures: decoded side by side, drawn in order -----
function picture(ws, data) {
  const d = new DataView(data), [n, x, y, w, h, tw, th, sw, sh] = Array.from({ length: 9 }, (_, i) => d.getUint16(4 + i * 2, true)), f = { ws, seq: d.getUint32(0, true), n, x, y, w, h, tw, th, sw, sh };
  reel.push(f);
  createImageBitmap(new Blob([new Uint8Array(data, 22)], { type: "image/jpeg" })).then((b) => { f.image = b; }, () => { f.image = false; }).then(wake);
}
function draw(f) {
  const other = f.n !== cut, sized = film.width !== f.tw || film.height !== f.th;
  if (other && film.width > 1) {
    ghost.width = film.width; ghost.height = film.height;
    ghost.getContext("2d").drawImage(film, 0, 0);
    ghost.style.transform = film.style.transform;
    if (cut >= 0) ghost.animate([{ opacity: 1 }, { opacity: 0 }], { duration: calm.matches ? 1 : 240, easing: "ease-out" });
  }
  if (sized) {
    const old = !other && h("canvas", { width: film.width, height: film.height });  // stays until the parts of the new one have come
    if (old) old.getContext("2d").drawImage(film, 0, 0);
    film.width = f.tw; film.height = f.th;
    if (old) pen.drawImage(old, 0, 0, f.tw, f.th);
  }
  if (other) { pen.fillStyle = "#16171b"; pen.fillRect(0, 0, f.tw, f.th); }
  if (f.image) { pen.drawImage(f.image, f.x, f.y); f.image.close(); }
  if (W !== f.sw || H !== f.sh) { W = f.sw; H = f.sh; fit(); }
  if (other) {
    cut = f.n; cam.free = false;
    $("#blank").classList.toggle("gone", !st.empty);
    if (waiting?.[2] === cut) point(...waiting);
    aim(true);
  }
  if (f.ws.readyState === 1) f.ws.send(JSON.stringify({ do: "got", seq: f.seq }));
}

// ----- one loop, running only while something moves -----
function wake() {
  if (looping) return;
  looping = true; before = performance.now();
  requestAnimationFrame(tick);
}
function tick(now) {
  const dt = Math.min(.05, Math.max(0, (now - before) / 1000));
  before = now;
  while (reel.length && reel[0].image !== undefined) draw(reel.shift());
  let moving = false;
  for (const s of [cam.x, cam.y, cam.z]) moving = s.step(dt) || moving;
  for (const p of pointers.values()) {
    steer(p, now);
    moving = p.x.step(dt) || moving; moving = p.y.step(dt) || moving;
    moving ||= p.way.length > 0;
  }
  paint(!moving);
  if (moving) requestAnimationFrame(tick); else { looping = false; if (reel.length && reel[0].image !== undefined) wake(); }
}
function place() {
  const k = scale(), dpr = devicePixelRatio, side = (size, whole, c) => (whole * k <= size + .5 ? (size - whole * k) / 2 : Math.min(0, Math.max(size - whole * k, size / 2 - c * k)));
  return { k, x: Math.round(side(vw, W, cam.x.v) * dpr) / dpr, y: Math.round(side(vh, H, cam.y.v) * dpr) / dpr };
}
function paint() {
  const { k, x, y } = place();
  film.style.transform = `translate(${x}px,${y}px) scale(${(k * W) / film.width})`;
  for (const p of pointers.values()) p.el.style.transform = `translate(${x + p.x.v * k}px,${y + p.y.v * k}px)`;
  for (const [ring, at] of rings) ring.style.translate = `${x + at[0] * k}px ${y + at[1] * k}px`;
}

// ----- the camera -----
/** Sends the camera to the work, or back to the whole screen. */
function aim(now) {
  const box = follows && !cam.free ? lead?.box : null, before = view.style.height;
  if (!cam.free) {
    let z = 0;
    if (box) {
      const [l, t, r, b] = box, k = Math.min(vw / (r - l + 40), vh / (b - t + 40), Math.max(1, all()));
      z = Math.max(0, Math.log(k / all()));
      if (z > .12) { cam.x.to = (l + r) / 2; cam.y.to = (t + b) / 2; } else z = 0;
    }
    if (!z) { cam.x.to = W / 2; cam.y.to = H / 2; }
    cam.z.to = z;
  }
  if (now) for (const s of [cam.x, cam.y, cam.z]) s.jump(s.to);
  if (phone.matches) { fit(); if (view.style.height !== before) return; }
  order(); wake();
}
/** Moves the camera by hand, keeping the point (px, py) of the view where it is. */
function zoom(px, py, by, dx = 0, dy = 0) {
  const p = place(), sx = (px - p.x) / p.k, sy = (py - p.y) / p.k, z = Math.min(Math.log(4 / Math.min(1, all())), Math.max(0, cam.z.v + Math.log(by))), k = all() * Math.exp(z);
  const keep = (size, whole, c) => (whole * k <= size ? whole / 2 : Math.min(whole - size / 2 / k, Math.max(size / 2 / k, c)));
  cam.free = z > 0;
  cam.z.jump(z); cam.x.jump(keep(vw, W, sx - (px + dx - vw / 2) / k)); cam.y.jump(keep(vh, H, sy - (py + dy - vh / 2) / k));
  if (!cam.free) aim(); else { order(); wake(); }
}
/** Asks for a picture with as many pixels as the screen can show, and tells how much room there is for it. */
let ordering;
function order() {
  clearTimeout(ordering);
  ordering = setTimeout(() => {
    const need = W * all() * Math.exp(cam.z.to) * devicePixelRatio, width = Math.min(W, away ? 1600 : 3840, cam.z.to ? Math.ceil(need / 320) * 320 : Math.round(need));
    if (width > 0 && asked !== `${width} ${free}`) { asked = `${width} ${free}`; send({ do: "view", width, shape: free }); }
  }, 220);
}
/** The picture is as big as the room it has allows, always in the shape of the screen it shows. */
function fit() {
  const space = $("#space"), s = getComputedStyle(space), wide = $("#app").classList.contains("wide"), dock = $("#dock"), beside = only && s.flexDirection === "row", none = getComputedStyle(dock).display === "none";
  const full = space.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - (beside && !none ? dock.offsetWidth + parseFloat(s.columnGap) : 0);
  let w = full, h, high;
  if (phone.matches && !wide) {
    high = Math.max($("#app").clientHeight * (keysUp() ? .34 : .46), only ? (dock.children.length ? $("#app").clientHeight * .52 : $("#app").clientHeight - 210) : 0);
    h = Math.min(w * (follows && lead?.box ? .8 : H / W), high);
  } else {
    high = Math.max(80, space.clientHeight - parseFloat(s.paddingTop) - parseFloat(s.paddingBottom) - (wide || beside || none ? 0 : 118));
    h = Math.min(w * H / W, high); w = h * W / H;
  }
  view.style.width = `${Math.floor(w)}px`; view.style.height = `${Math.floor(h)}px`;
  free = [Math.round(full), Math.round(high)];
  order();
}
const keysUp = () => window.visualViewport && visualViewport.height < screen.height * .68;
new ResizeObserver(fit).observe($("#space"));
new ResizeObserver(() => { vw = view.clientWidth; vh = view.clientHeight; if (vw) { aim(!cam.z.to && !cam.z.v); paint(); } }).observe(view);

// ----- the agents' pointers -----
let scene = null, waiting = null;
const known = new Map();  // agent -> the number of its last step that was shown
/** n: the picture that these places are in. When it is still on its way, the pointers wait and come with it. */
function point(agents, room, n) {
  const none = !st.rooms.includes(room), fresh = scene === null;
  waiting = none || n === cut ? null : [agents, room, n];
  if (waiting) return;
  if (none) agents = [];
  if (scene !== n) { for (const p of pointers.values()) p.el.remove(); pointers.clear(); }
  let first = null;
  scene = n;
  for (const a of agents) {
    let p = pointers.get(a.name);
    const last = a.trail.at(-1), seen = known.get(a.name) ?? (fresh && last ? last[0] : 0), here = last && a.at_room === room;  // who has just come to watch does not see old clicks again
    known.set(a.name, here || !last ? last?.[0] ?? seen : Math.max(seen, last[0] - 1));
    if (!here) { p?.el.remove(); pointers.delete(a.name); continue; }
    if (!p) {
      const arrow = svg("M2 2l16 7-6.8 2.3L8.6 18z", 20, 20);
      p = { el: h("div", { class: "cursor", color: a.color }, h("div", {}, arrow, h("span", {}, nick(a.name)))), color: a.color, x: new Spring(13, .05), y: new Spring(13, .05), way: [], n: 0, hit: 0, seen: 0, key: "" };
      const from = a.trail.find((t) => t[0] > seen) || last;
      p.x.jump(from[1]); p.y.jump(from[2]);
      p.n = seen;
      pointers.set(a.name, p); $("#cursors").append(p.el);
    }
    p.way.push(...a.trail.filter((t) => t[0] > p.n));
    p.n = last[0]; p.box = a.box;
    const key = `${p.n} ${a.busy}`;
    if (key !== p.key) { p.key = key; p.seen = performance.now(); }
    p.el.classList.toggle("idle", a.idle || a.state === "done" || a.state === "stopped" || a.state === "failed");
    if (a.box && (!first || p.seen > first.seen)) first = p;
  }
  for (const [n, p] of pointers) if (!agents.some((a) => a.name === n)) { p.el.remove(); pointers.delete(n); }
  const was = lead && `${lead.box}`, had = !!lead;
  lead = first;
  if (had !== !!first || first && `${first.box}` !== was) aim();
  wake();
}
/** Clicks where the pointer has come to and sends it on in full swing, so that many steps are one movement. */
function steer(p, now) {
  const k = scale();
  while (p.way.length) {
    const [, x, y, hit] = p.way[0], left = Math.hypot(p.x.v - x, p.y.v - y) * k;
    if (left > (p.way.length > 1 ? 5 : 2.5) || hit && now - p.hit < 90) break;
    p.way.shift();
    if (hit) { p.hit = now; press(p, [x, y]); }
  }
  if (p.way.length) [, p.x.to, p.y.to] = p.way[0];
  p.x.w = p.y.w = Math.min(52, 16 + 6 * Math.max(1, p.way.length));  // as quick as a sure hand, quicker when it is behind
}
function press(p, at) {
  const ring = h("i", { class: "ripple", color: p.color, onanimationend: () => { ring.remove(); rings.delete(ring); } });
  rings.set(ring, at);
  $("#cursors").prepend(ring); p.el.classList.add("press");
  setTimeout(() => p.el.classList.remove("press"), 140);
}

// ----- the person's hands -----
const NAMES = { Enter: "enter", Tab: "tab", Escape: "esc", Backspace: "backspace", Delete: "delete", Insert: "insert", Home: "home", End: "end", PageUp: "pageup", PageDown: "pagedown", ArrowLeft: "left", ArrowUp: "up", ArrowRight: "right", ArrowDown: "down" };
const put = (kind, more) => send({ do: "input", kind, cut, ...more }), spot = (e) => { const r = view.getBoundingClientRect(), p = place(); return { x: Math.round((e.clientX - r.x - p.x) / p.k), y: Math.round((e.clientY - r.y - p.y) / p.k) }; };
const onIt = ({ x, y }) => x >= 0 && y >= 0 && x < W && y < H;
function drive(on) {
  driving = on;
  view.classList.toggle("drive", on);
  if (on && !touch.matches) keys.focus({ preventScroll: true });
  if (!on) keys.blur();
}

const down = new Map();  // the fingers or buttons on the picture now
let moved, held, tapped = { t: 0 }, rolled = 0;
view.addEventListener("pointerdown", (e) => {
  if (e.pointerType === "mouse" && e.button === 1) e.preventDefault();
  view.setPointerCapture(e.pointerId);
  down.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (down.size > 1) { moved = true; clearTimeout(held); return; }
  moved = false; rolled = 0;
  down.from = spot(e); down.at = [e.clientX, e.clientY];
  if (driving && e.pointerType === "touch") held = setTimeout(() => { moved = true; navigator.vibrate?.(15); if (onIt(down.from)) put("click", { ...down.from, button: "right" }); }, 520);
});
view.addEventListener("pointermove", (e) => {
  const p = down.get(e.pointerId);
  if (!p) return;
  const r = view.getBoundingClientRect(), dx = e.clientX - p.x, dy = e.clientY - p.y;
  if (down.size === 2) {
    const other = [...down].find(([i]) => i !== e.pointerId)[1], was = Math.hypot(p.x - other.x, p.y - other.y), now = Math.hypot(e.clientX - other.x, e.clientY - other.y);
    zoom((p.x + other.x) / 2 - r.x, (p.y + other.y) / 2 - r.y, was > 10 ? now / was : 1, dx / 2, dy / 2);
  } else if (!moved && Math.hypot(e.clientX - down.at[0], e.clientY - down.at[1]) > (e.pointerType === "touch" ? 9 : 5)) { moved = true; clearTimeout(held); } else if (moved && down.size === 1) {
    if (!driving) { if (cam.z.v > 0) zoom(e.clientX - r.x, e.clientY - r.y, 1, dx, dy); } else if (e.pointerType === "touch") roll(-dy / 40, down.from);
  }
  if (moved || down.size > 1) { p.x = e.clientX; p.y = e.clientY; }
});
const lift = (e) => {
  clearTimeout(held);
  if (!down.delete(e.pointerId) || down.size || e.type === "pointercancel") return;
  const here = spot(e);
  if (moved) { if (driving && e.pointerType !== "touch" && onIt(down.from) && onIt(here)) put("drag", { ...down.from, x2: here.x, y2: here.y }); return; }
  if (!driving) return toast(tr("Turn on Take control to click in the picture"));
  if (!onIt(here)) return;
  const again = e.timeStamp - tapped.t < 450 && Math.hypot(e.clientX - tapped.x, e.clientY - tapped.y) < 14 && e.button === tapped.button;
  tapped = again ? { t: 0 } : { t: e.timeStamp, x: e.clientX, y: e.clientY, button: e.button };
  put("click", { ...here, button: ["left", "middle", "right"][e.button] || "left", again });
  if (!touch.matches) keys.focus({ preventScroll: true });
};
view.addEventListener("pointerup", lift);
view.addEventListener("pointercancel", lift);
view.addEventListener("contextmenu", (e) => e.preventDefault());
function roll(by, at) {
  rolled += by;
  const whole = Math.trunc(rolled);
  if (whole) { rolled -= whole; put("scroll", { ...at, amount: whole }); }
}
view.addEventListener("wheel", (e) => {
  e.preventDefault();
  const r = view.getBoundingClientRect(), by = e.deltaY * (e.deltaMode ? 33 : 1);
  if (e.ctrlKey || !driving) return zoom(e.clientX - r.x, e.clientY - r.y, Math.exp(-by / (e.ctrlKey && Math.abs(by) < 50 ? 120 : 500)));
  roll(by / 100, spot(e));
}, { passive: false });

// Keys go through a hidden text field, so every keyboard and input method works; what changes in the field is sent.
const EMPTY = "\u2009".repeat(12);  // something to delete, for phone keyboards that only say what they changed
let typed = EMPTY;
const clean = () => { keys.value = typed = EMPTY; keys.setSelectionRange(EMPTY.length, EMPTY.length); };
clean();
keys.addEventListener("focus", clean);
keys.addEventListener("keydown", (e) => {
  if (e.isComposing || e.keyCode === 229) return;
  const mod = e.ctrlKey !== e.altKey || e.metaKey, one = [...e.key].length === 1;  // both together is AltGr, which types a letter
  if (mod && e.key.toLowerCase() === "v" && !e.altKey) return;  // arrives as a paste
  const name = NAMES[e.key] || (/^F\d+$/.test(e.key) ? e.key.toLowerCase() : one && mod ? (e.key === " " ? "space" : e.key.toLowerCase()) : null);
  if (!name) return;
  e.preventDefault();
  put("key", { keys: [e.ctrlKey && "ctrl", e.altKey && "alt", e.shiftKey && "shift", name].filter(Boolean).join("+") });
});
keys.addEventListener("input", (e) => {
  const was = [...typed], now = [...keys.value];
  let same = 0;
  while (same < was.length && was[same] === now[same]) same++;
  for (let i = same; i < was.length; i++) put("key", { keys: "backspace" });
  const more = now.slice(same).join("");
  if (more) put("type", { text: more });
  typed = keys.value;
  if (!e.isComposing && (typed.length > 60 || typed.length < 6 || !phone.matches)) clean();
});
keys.addEventListener("paste", (e) => {
  e.preventDefault();
  const text = e.clipboardData.getData("text");
  if (text) put("type", { text: text.slice(0, 15000) });
});
