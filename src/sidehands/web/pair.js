// A device far away gets in with the one-time code. The code in a scanned link sits behind the #, so it never reaches a server log.
const code = $("#code"), wrong = $("#wrong"), go = $("#pair .main");
$("#pair .logo").append(logo());
$("#pair h1").textContent = tr("Connect to your computer");
$("#pair p").textContent = tr("On that computer, open Sidehands, then Remote access. Type the code shown there.");
go.textContent = tr("Connect");

const tidy = (s) => { const c = s.toUpperCase().replace(/[^0-9A-Z]/g, "").slice(0, 10); return c.length > 5 ? `${c.slice(0, 5)}-${c.slice(5)}` : c; };
code.oninput = () => { code.value = tidy(code.value); wrong.textContent = ""; };

$("#pair").onsubmit = async (e) => {
  e?.preventDefault();
  if (go.disabled || code.value.length < 11) return code.focus();
  go.disabled = true;
  go.textContent = tr("Connecting…");
  let said = "The computer did not answer. Try again in a moment.";
  try {
    const r = await fetch("/pair", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ code: code.value }) });
    if (r.ok) return location.replace("/");
    said = { expired: "That code has ended. Make a new one on the computer.", wrong: "That code is not right." }[(await r.json()).error] || said;
  } catch { /* offline, or the tunnel is gone */ }
  wrong.textContent = tr(said);
  go.disabled = false;
  go.textContent = tr("Connect");
  code.select();
};

if (location.hash.length > 1) {
  code.value = tidy(location.hash.slice(1));
  history.replaceState(null, "", "/pair");
  $("#pair").onsubmit();
} else code.focus();
