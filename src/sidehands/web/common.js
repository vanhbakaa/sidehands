// What both pages use: the language, a short way to build elements, icons, and safe Markdown.
"use strict";
const ASKED = location.hash.slice(1).split("&");  // #vi: in Vietnamese. #watch: only watching, for an app that shows the page in its own window
const only = ASKED.includes("watch");
const VI = ASKED.includes("vi") || navigator.language.startsWith("vi") ? {
  // chrome of the page
  "Pause everyone": "Tạm dừng tất cả", "Resume everyone": "Cho tất cả chạy tiếp", "Remote access": "Dùng từ xa", Settings: "Cài đặt", Models: "Model", "Shared windows": "Cửa sổ chia sẻ", Close: "Đóng",
  "Take control": "Tự điều khiển", "Stop controlling": "Thôi điều khiển", Keyboard: "Bàn phím", "Follow the work": "Tự phóng tới chỗ đang làm", "Full screen": "Toàn màn hình", "Leave full screen": "Thoát toàn màn hình",
  "Close the apps here": "Đóng các ứng dụng ở đây", "Close every app that is open here?": "Đóng mọi ứng dụng đang mở ở đây?", Cancel: "Thôi", "Close them": "Đóng hết", Copy: "Chép", Copied: "Đã chép",
  Background: "Màn nền", "Your windows": "Cửa sổ của bạn", "Nothing is open here yet": "Ở đây chưa mở gì", Everything: "Tất cả", "Left open": "Còn mở", "Left open: {what}": "Còn mở: {what}", "{who} has no window open right now": "“{who}” đang không mở cửa sổ nào", "Not running. Open it again with: sidehands watch": "Sidehands chưa chạy. Mở lại bằng lệnh: sidehands watch",
  "Connection lost, trying again…": "Mất kết nối, đang thử lại…", "Turn on Take control to click in the picture": "Bật Tự điều khiển để bấm vào hình",
  // welcome
  "What should get done?": "Bạn muốn làm việc gì?", "Agents work in the background. Your mouse, keyboard and windows stay yours.": "AI làm việc ở nền. Chuột, bàn phím và cửa sổ vẫn là của bạn.",
  "Compare three wireless headphones under $100 and tell me which one to get": "So sánh ba tai nghe không dây dưới 2 triệu rồi nói mình nên mua cái nào",
  "Look up the weather for tomorrow and tell me what to wear": "Xem thời tiết ngày mai rồi gợi ý mình nên mặc gì", "Open Calculator and work out 18% of 2,450": "Mở Máy tính rồi tính 18% của 2.450",
  "Use an agent you already have": "Nối AI bạn đang dùng", "Claude Code, Codex or any MCP client": "Claude Code, Codex hay app MCP bất kỳ", "Give orders from your phone": "Ra lệnh từ điện thoại", "Scan a code, then use it from anywhere": "Quét mã một lần, ở đâu cũng dùng được",
  "Choose a model first": "Chọn model trước đã", "It takes a minute, once": "Chỉ cần làm một lần",
  // talking
  "New agent": "AI mới", Everyone: "Tất cả", "Give it a task": "Giao một việc", "Message {who}": "Nhắn cho {who}", "Message everyone": "Nhắn cho tất cả", Send: "Gửi", "Stop {who}": "Dừng {who}", "Choose a model": "Chọn model",
  You: "Bạn", "to {who}": "gửi {who}", "to everyone": "gửi tất cả", "Allow": "Cho phép", "Don't allow": "Không", Yes: "Đồng ý", No: "Không", "{who} asks to use “{what}”": "{who} xin dùng “{what}”", "{who} asks you": "{who} hỏi bạn",
  // what agents do
  Working: "Đang làm", Thinking: "Đang nghĩ", Paused: "Đang tạm dừng", "Waiting for you": "Đang chờ bạn", Done: "Đã xong", Stopped: "Đã dừng", Failed: "Bị lỗi", Idle: "Đang rảnh", Connected: "Đã kết nối", Pause: "Tạm dừng", Resume: "Chạy tiếp", Stop: "Dừng",
  "Opened {what}": "Mở {what}", Clicked: "Bấm chuột", "Clicked {what}": "Bấm {what}", "Typed text": "Gõ chữ", "Filled in a field": "Điền một ô", "Filled in {what}": "Điền {what}", "Pressed {what}": "Nhấn {what}", Scrolled: "Cuộn", Dragged: "Kéo", Waited: "Chờ", "Closed the page": "Đóng trang", "Did not work: {what}": "Không được: {what}",
  // only watching
  "Clicked in the page": "Bấm vào trang", "Waiting for the page": "Đang chờ trang hiện ra", "Could not click": "Chưa bấm được", "Could not type": "Chưa gõ được", "Could not scroll": "Chưa cuộn được", "Could not drag": "Chưa kéo được", "What it waited for did not come": "Chờ mà chưa thấy hiện ra",
  "in {what}": "ở {what}", "{n} agents are working": "{n} việc đang làm cùng lúc", "Last step at {time}": "Làm lần cuối lúc {time}",
  "Nobody is working on the screen right now": "Lúc này không có việc nào đang thao tác trên màn hình", "Last to work: {who}, at {time}": "Làm gần nhất: {who}, lúc {time}", "When an agent opens or clicks something, you see it here": "Khi có việc mở trang hay bấm gì thì sẽ hiện ngay ở đây",
  "You paused everyone": "Bạn tạm dừng tất cả", "You let everyone go on": "Bạn cho tất cả chạy tiếp", "You closed {what}": "Bạn đóng {what}", "You shared “{what}”": "Bạn chia sẻ “{what}”", "You stopped sharing “{what}”": "Bạn thôi chia sẻ “{what}”",
  "{who} asked to use “{what}”: {why}": "{who} xin dùng “{what}”: {why}", "{who} asked: {why}": "{who} hỏi: {why}", "You let {who} use “{what}”": "Bạn cho {who} dùng “{what}”", "You did not let {who} use “{what}”": "Bạn không cho {who} dùng “{what}”", "You said yes to {who}": "Bạn đồng ý với {who}", "You said no to {who}": "Bạn từ chối {who}",
  "Remote access is on": "Đã bật dùng từ xa", "Remote access is off": "Đã tắt dùng từ xa", "{what} connected": "{what} đã kết nối",
  // settings
  "Used for the agents you start here. Agents that connect by themselves bring their own model.": "Dùng cho AI bạn giao việc ở đây. AI tự kết nối vào thì dùng model riêng của nó.",
  Ready: "Sẵn sàng", "Not installed": "Chưa cài", "Needs an API key": "Cần khoá API", "Needs an address": "Cần địa chỉ", "Needs a model": "Chưa chọn model", Address: "Địa chỉ", "API key": "Khoá API", Model: "Model", Effort: "Mức suy nghĩ", Default: "Mặc định", "Saved. Paste a new one to replace it": "Đã lưu. Dán khoá mới để thay", "If it needs one": "Nếu cần", "Paste it here": "Dán vào đây",
  "Loading…": "Đang tải…", "No steps yet": "Chưa thao tác gì", Choose: "Chọn", "Type a name…": "Tự gõ tên…", "Runs the Claude Code you installed and signed in to yourself.": "Dùng Claude Code bạn đã cài và đăng nhập trên máy.", "Runs the Codex you installed and signed in to yourself.": "Dùng Codex bạn đã cài và đăng nhập trên máy.",
  "Keys are encrypted with your Windows account and stay on this computer.": "Khoá được mã hoá bằng tài khoản Windows của bạn và chỉ nằm trên máy này.", "Keys and addresses are changed on the computer itself.": "Khoá và địa chỉ thì đổi ngay trên máy tính.",
  "Agents may work in the windows you switch on, even while they sit behind others. They see nothing else of yours.": "AI được làm trong những cửa sổ bạn bật, kể cả khi nó nằm sau cửa sổ khác. Ngoài ra AI không thấy gì của bạn.", "No windows are open": "Không có cửa sổ nào đang mở",
  "Watch, talk to your agents and answer them from your phone or another computer.": "Xem, nhắn và trả lời AI từ điện thoại hoặc máy khác.", "Turn on": "Bật", "Turn off": "Tắt", "Download and turn on": "Tải và bật",
  "This needs cloudflared, a free tool from Cloudflare. It is downloaded from their GitHub page and checked.": "Cần có cloudflared, công cụ miễn phí của Cloudflare. Nó được tải từ trang GitHub của họ và kiểm tra trước khi dùng.",
  "The address is made by Cloudflare and changes each time. What you see and type passes through their network.": "Địa chỉ do Cloudflare cấp, mỗi lần bật là một địa chỉ mới. Những gì bạn xem và gõ đi qua mạng của họ.",
  "I have my own address": "Mình có địa chỉ riêng", "An https address that already leads to 127.0.0.1:{port} on this computer.": "Địa chỉ https đã trỏ sẵn về 127.0.0.1:{port} trên máy này.",
  "Opening the tunnel…": "Đang mở đường hầm…", "Downloading cloudflared…": "Đang tải cloudflared…", "Scan this with your phone": "Quét mã này bằng điện thoại", "Or open {url} and type": "Hoặc mở {url} rồi gõ", "Works once, for {time} more": "Dùng được một lần, còn {time}", "The code has ended": "Mã đã hết hạn", "New code": "Mã mới",
  "Whoever uses this code can command the agents on this computer. Do not share it.": "Ai có mã này cũng ra lệnh được cho AI trên máy này. Đừng đưa cho người khác.", Devices: "Thiết bị", "No device connected yet": "Chưa có thiết bị nào", "Here now": "Đang mở", "Since {time}": "Từ {time}", "Sign out": "Đăng xuất",
  "Run this once in a terminal, then ask your agent to use Sidehands.": "Chạy lệnh này một lần trong terminal, rồi bảo AI của bạn dùng Sidehands.", "Any other MCP client: command {a}, argument {b}.": "App MCP khác: lệnh {a}, tham số {b}.", "Your agent": "AI của bạn",
  // pairing
  "Connect to your computer": "Kết nối với máy tính của bạn", "On that computer, open Sidehands, then Remote access. Type the code shown there.": "Trên máy tính, mở Sidehands, vào Dùng từ xa rồi gõ mã hiện ở đó.", Connect: "Kết nối", "Connecting…": "Đang kết nối…",
  "The computer did not answer. Try again in a moment.": "Máy tính không trả lời. Lát nữa thử lại nhé.", "That code has ended. Make a new one on the computer.": "Mã đã hết hạn. Tạo mã mới trên máy tính.", "That code is not right.": "Mã chưa đúng.",
} : null;
document.documentElement.lang = VI ? "vi" : "en";

/** The text in the person's language; {name} is filled in from v. */
const tr = (s, v = {}) => (VI?.[s] ?? s).replace(/\{(\w+)\}/g, (_, k) => v[k] ?? "");
const $ = (q, from = document) => from.querySelector(q);

/** h("button", {class: "btn", onclick: f}, "Save") */
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null) continue;
    if (k === "class") e.className = v;
    else if (k === "color") e.style.setProperty("--c", v);
    else if (k in e) e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter((x) => x != null && x !== false));
  return e;
}

const ICONS = {
  up: "M12 19V5M5.5 11.5L12 5l6.5 6.5", stop: "M7.5 7.5h9v9h-9z", pause: "M9 6v12M15 6v12", play: "M8 5.5v13l10.5-6.5z", x: "M6 6l12 12M18 6L6 18", check: "M5 12.5l4.5 4.5L19 7.5", down: "M7 10l5 5 5-5", right: "M10 7l5 5-5 5",
  gear: "M4 7h9M19 7h1M4 17h1M11 17h9M13 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M5 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
  phone: "M8.5 3h7A1.5 1.5 0 0 1 17 4.5v15a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 7 19.5v-15A1.5 1.5 0 0 1 8.5 3zM11 18h2",
  pointer: "M5 4l14.5 6.8-6 1.9-2.7 6.3z", keyboard: "M4.5 6h15A1.5 1.5 0 0 1 21 7.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 16.5v-9A1.5 1.5 0 0 1 4.5 6zM7 10h.01M11 10h.01M15 10h.01M8 14h8",
  follow: "M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3M9.5 12a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0", full: "M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5", small: "M20 10h-6V4M4 14h6v6M14 10l6-6M10 14l-6 6",
  window: "M4.5 5h15A1.5 1.5 0 0 1 21 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-11A1.5 1.5 0 0 1 4.5 5zM3 9h18", scroll: "M12 4v16M8.5 7.5L12 4l3.5 3.5M8.5 16.5L12 20l3.5-3.5", drag: "M12 4v16M4 12h16M9.5 6.5L12 4l2.5 2.5M9.5 17.5L12 20l2.5-2.5M6.5 9.5L4 12l2.5 2.5M17.5 9.5L20 12l-2.5 2.5",
  clock: "M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0M12 7.5V12l3 2", alert: "M12 9v4.5M12 16.8h.01M12 4l9 15.5H3z", spark: "M12 4l1.9 5.6L19.5 11.5l-5.6 1.9L12 19l-1.9-5.6L4.5 11.5l5.6-1.9z", copy: "M9 9h10.5v10.5H9zM5 15V4.5h10.5", terminal: "M5 7l5 5-5 5M12.5 17H19", text: "M5 7V5h14v2M12 5v14M9.5 19h5",
};
function svg(d, size, box = 24) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", `0 0 ${box} ${box}`); s.setAttribute("width", size); s.setAttribute("height", size); s.setAttribute("aria-hidden", "true");
  for (const x of [d].flat()) { const p = document.createElementNS(s.namespaceURI, "path"); p.setAttribute("d", x); s.append(p); }
  return s;
}
const icon = (name, size = 18) => { const s = svg(ICONS[name], size); s.classList.add("i", `i-${name}`); return s; };
/** Two hands on one screen: yours, outlined, and the one beside it. */
const logo = (size = 24) => svg(["M3 3l12.5 6-5.3 1.7L7.7 16z", "M10.5 9.5L23 15.5l-5.4 1.7L15.2 22.5z"], size, 25);

/** Markdown without innerHTML: only text nodes and a few known elements, so nothing an agent writes can run here. */
function markdown(text) {
  const out = h("div", { class: "md" }), inline = /`([^`\n]+)`|\*\*(.+?)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)"]*[^\s<>)".,;:!?])/g;
  const link = (href, label) => h("a", { href, target: "_blank", rel: "noopener noreferrer" }, label);
  const words = (s) => {
    const parts = []; let from = 0;
    for (const m of s.matchAll(inline)) {
      parts.push(s.slice(from, m.index), m[1] ? h("code", {}, m[1]) : m[2] ? h("strong", {}, ...words(m[2])) : m[3] ? link(m[4], m[3]) : link(m[5], m[5]));
      from = m.index + m[0].length;
    }
    return [...parts, s.slice(from)].filter((x) => x !== "");
  };
  String(text).split(/^```[^\n]*\n([\s\S]*?)^```[ \t]*$/m).forEach((part, i) => {
    if (i % 2) return out.append(h("pre", {}, part.replace(/\n$/, "")));
    let list = null, p = null, table = null;
    for (const line of part.split("\n")) {
      const li = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/), head = line.match(/^#{1,6}\s+(.*)/), row = /^\s*\|.*\|\s*$/.test(line);
      if (!row) table = null;
      if (row) {
        p = list = null;
        const cells = line.trim().slice(1, -1).split("|").map((c) => c.trim());
        if (cells.every((c) => /^:?-+:?$/.test(c))) continue;
        if (!table) out.append(h("div", { class: "table" }, table = h("table")));
        table.append(h("tr", {}, cells.map((c) => h(table.children.length ? "td" : "th", {}, ...words(c)))));
      } else if (li) {
        const tag = li[1] ? "OL" : "UL";
        p = null;
        if (list?.tagName !== tag) out.append(list = h(tag, tag === "OL" ? { start: +li[1] } : {}));
        list.append(h("li", {}, ...words(li[2])));
      } else if (!line.trim()) p = list = null;
      else if (head) { p = list = null; out.append(h("h4", {}, ...words(head[1]))); }
      else if (p) p.append(h("br"), ...words(line));
      else { list = null; out.append(p = h("p", {}, ...words(line))); }
    }
  });
  return out;
}
