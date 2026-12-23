"""sidehands install [client] | uninstall [client] | mcp | watch [--print] | remote [off] [--get] [https://your.own.address] | stop | call <tool> <json>"""
import http.client
import json
import os
import subprocess
import sys
import time
import webbrowser

from . import __version__

STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
STEP = {"type": "object", "required": ["do"], "properties": {
    "do": {"enum": ["click", "type", "set", "key", "scroll", "drag", "wait"]}, "name": {"type": "string", "description": "click, set: what it is called on screen"}, "ref": STR, "x": INT, "y": INT, "x2": INT, "y2": INT,
    "text": STR, "keys": {"type": "string", "description": "enter, ctrl+a, ctrl+shift+t"}, "button": {"enum": ["left", "right", "middle"]},
    "count": INT, "amount": {"type": "integer", "description": "scroll notches, positive = down"}, "seconds": {"type": "number"},
    "leave": {"type": "boolean", "description": "leave a page although it asks about text that is not saved"}}}


STEPS = {"type": "array", "items": STEP}


def tool(name, desc, props, req=()):
    return {"name": name, "description": desc, "inputSchema": {"type": "object", "properties": props, "required": list(req)},
            "_meta": {"anthropic/alwaysLoad": True}}  # else Claude Code spends a turn on finding the tool first


TOOLS = [
    tool("look", "See what is open, or one window. Without target: windows in your room (w...), windows on the person's desktop that you opened or they shared (d..., team ask gets you another one). "
                 "With target: its elements (e1, e2... with x,y) and a picture.",
         {"target": STR, "room": {"type": "string", "description": "switch room; agents in the same room see the same windows"},
          "image": BOOL, "elements": BOOL}),
    tool("open", "Open an app or page without disturbing the person, do steps in it right away (as in act), and get its elements and a picture. "
                 "When you know the names of its buttons and fields, one open with steps does the whole job: "
                 "app=Calculator, steps=[{do:click,name:Five},{do:click,name:Plus},...]. Leave where out: the app runs in your room, a hidden desktop with its own browser profile, or, "
                 "if it is a Store app, which cannot, on the person's desktop behind their windows. where=desktop asks for the second, with the person's own apps as they are, signed in. "
                 "where=chrome is short for their Chrome there, with their accounts. They are asked once whether you may use their browser. "
                 "The first url gets a browser window of your own, later ones take the place of the page in it (with keep=true they are added as tabs). Do one job in one window; new_window=true is for a page you still need while you open another. "
                 "The pages you opened are closed soon after your session ends; keep=true for one that has to stay: the person watches or listens to it, or still has to sign in or confirm something in it.",
         {"app": {"type": "string", "description": "its name in the Start menu, an exe name or a full path"}, "args": STR, "url": STR,
          "where": {"enum": ["room", "desktop", "chrome"]}, "room": STR, "steps": STEPS, "image": BOOL, "new_window": BOOL, "keep": BOOL}),
    tool("act", "Do several steps in one window, then get what is new or different in it and a picture. Put everything you can foresee into one call. "
                "Steps: click (name, ref, or x,y from the last picture), set (name or ref, and text: replaces a field), "
                "type (text into the focused field), key, scroll, drag, wait (text to appear, or seconds). A name waits up to 3 seconds for it to show, so no look or wait is needed before. "
                "Stops at the first step that fails. "
                "The answer says what each step really did, read back from the window: what is on or selected now, what a field shows, what opened. "
                "If it says nothing changed, look before you try again. keep=true: do not close this page when your session ends.",
         {"target": STR, "steps": STEPS, "image": BOOL, "keep": BOOL}, ("target", "steps")),
    tool("close", "Close a window you opened. When a page asks about text that is not saved, it stays open unless leave=true.", {"target": STR, "leave": BOOL}, ("target",)),
    tool("team", "Work with other agents and the person: say (text, to), read (seconds = wait for a message), who, hold/release (target) to keep a window to yourself. "
                 "ask (text = what for) puts a yes/no question to the person at once and waits; with window = part of the title of one of their windows, a yes shares it with you. "
                 "hire (text = the whole task, optional to = a new name, room) starts another agent on the model the person chose, stop (to) ends its work.",
         {"do": {"enum": ["say", "read", "ask", "who", "hold", "release", "hire", "stop"]}, "text": STR, "to": STR, "target": STR, "window": STR, "seconds": {"type": "number"},
          "room": STR, "provider": {"type": "string", "description": "hire: another provider the person already set up"}, "model": STR}, ("do",)),
]


def state():
    from .hub import STATE
    return json.loads(STATE.read_text())


def post(path, body, timeout=3600):
    s = state()
    c = http.client.HTTPConnection("127.0.0.1", s["port"], timeout=timeout)
    try:
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body),
                  {"Content-Type": "application/json", "X-Sidehands-Token": s["token"]})
        r = c.getresponse()
        if r.status != 200:
            raise OSError(f"the hub answered {r.status}")
        return json.load(r)
    finally:
        c.close()


def ensure_hub():
    try:
        return post("/ping", None, 3)
    except (OSError, ValueError, KeyError):
        pass
    from .brains import child_env
    # CREATE_NO_WINDOW | NEW_PROCESS_GROUP | BREAKAWAY_FROM_JOB: outlives the agent that happened to start it
    for flags in (0x08000000 | 0x200 | 0x01000000, 0x08000000 | 0x200):
        try:
            subprocess.Popen([sys.executable, "-m", "sidehands", "hub"], creationflags=flags, close_fds=True, env=child_env(),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break
        except PermissionError:
            continue
    for _ in range(80):
        time.sleep(0.1)
        try:
            return post("/ping", None, 3)
        except (OSError, ValueError, KeyError):
            pass
    raise SystemExit("the hub did not start; run: sidehands hub")


def mcp():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock

    from . import commands, install
    lock, me = Lock(), {"name": os.environ.get("SIDEHANDS_AGENT", "")}

    def reply(i, **kw):
        with lock:
            print(json.dumps({"jsonrpc": "2.0", "id": i, **kw}, ensure_ascii=False), flush=True)

    def call(i, p):
        ask = {"agent": me["name"], "tool": p["name"], "args": p.get("arguments"), "pid": os.getpid()}  # the hub closes pages after this process
        try:
            try:
                out = post("/rpc", ask)
            except (ConnectionRefusedError, FileNotFoundError):  # it was never delivered, so sending it again is safe
                ensure_hub()
                out = post("/rpc", ask)
            content = [{"type": "text", "text": out.get("error") or out.get("text", "")}]
            if out.get("image"):
                content.append({"type": "image", "data": out["image"], "mimeType": "image/jpeg"})
            reply(i, result={"content": content, "isError": "error" in out})
        except (Exception, SystemExit) as e:  # noqa: BLE001
            reply(i, result={"content": [{"type": "text", "text": f"FAILED: {e}"}], "isError": True})

    with ThreadPoolExecutor(8) as pool:
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            i, method, p = m.get("id"), m.get("method"), m.get("params") or {}
            if method == "initialize":
                me["client"] = p.get("clientInfo", {}).get("name", "")
                me["name"] = me["name"] or f'{p.get("clientInfo", {}).get("name", "agent")}-{os.getpid() % 1000}'
                reply(i, result={"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}, "prompts": {}},
                                 "serverInfo": {"name": "sidehands", "version": __version__},
                                 "instructions": "Work on the computer without taking the person's mouse, keyboard or focus. "
                                                 "Do as much as you can foresee in one call: open takes steps, steps take the names of buttons and fields. Prefer names and refs over x,y. "
                                                 "If something cannot be done this way you get an error; tell the person, do not look for a way that grabs their input."})
            elif method == "tools/list":
                reply(i, result={"tools": TOOLS})
            elif method == "tools/call":
                pool.submit(call, i, p)
            elif method == "prompts/list":
                reply(i, result={"prompts": [] if install.has_skills(me.get("client")) else commands.prompts()})
            elif method == "prompts/get" and p.get("name") in commands.COMMANDS:
                said = " ".join(str(v) for v in (p.get("arguments") or {}).values())
                reply(i, result={"messages": [{"role": "user", "content": {"type": "text", "text": commands.text(p["name"], install.in_shell(), said)}}]})
            elif method == "ping":
                reply(i, result={})
            elif i is not None:
                reply(i, error={"code": -32601, "message": f"no method {method}"})


def remote(args):
    """Turns remote access on and shows the way in. Asked again while it is on, it shows a fresh code."""
    sys.stdout.reconfigure(encoding="utf-8")
    ensure_hub()
    if "off" in args:
        post("/remote", {"on": False})
        return print("Remote access is off.")
    s = post("/remote", {})
    if s["state"] == "on":
        s = post("/remote", {"code": True})
    elif s["state"] == "off":
        s = post("/remote", {"on": True, "address": next((a for a in args if a.startswith("https://")), ""), "get": "--get" in args})
        if "error" in s and "state" not in s:
            raise SystemExit(s["error"])
        print("Opening a way in...", flush=True)
    while s["state"] in ("starting", "getting"):
        time.sleep(0.5)
        s = post("/remote", {})
    if s["missing"]:
        raise SystemExit("This needs cloudflared, Cloudflare's free tunnel program. Install it, or let Sidehands download the official build: sidehands remote --get")
    if s["state"] != "on":
        raise SystemExit(f"It did not work: {s['error']}")
    import segno
    segno.make(s["code"]["link"], error="l").terminal(compact=True)
    print(f"Scan this with your phone, or open {s['url']} and type {s['code']['text']}\nThe code works once, for 10 minutes. Turn remote access off with: sidehands remote off")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if sys.platform != "win32":
        raise SystemExit("Sidehands runs on Windows 10 and 11")
    if cmd == "hub":
        from .hub import serve
        serve()
    elif cmd == "mcp":
        mcp()
    elif cmd in ("install", "uninstall"):
        from . import install
        install.main(cmd == "install", sys.argv[2:])
    elif cmd == "watch":
        ensure_hub()
        s = state()
        url = f"http://127.0.0.1:{s['port']}/?t={s['token']}"
        print(url) if "--print" in sys.argv else webbrowser.open(url)  # --print: for apps that show the page in their own window
    elif cmd == "remote":
        remote(sys.argv[2:])
    elif cmd == "stop":
        try:
            print(post("/stop", {}, 3)["text"])
        except (OSError, ValueError):
            raise SystemExit("not running") from None
        for _ in range(50):  # so a start right after this meets no hub that is just leaving
            time.sleep(0.1)
            try:
                post("/ping", None, 1)
            except (OSError, ValueError):
                break
    elif cmd == "call":
        sys.stdout.reconfigure(encoding="utf-8")
        ensure_hub()
        args = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
        out = post("/rpc", {"agent": os.environ.get("SIDEHANDS_AGENT", "cli"), "tool": sys.argv[2], "args": args})
        if out.get("image"):
            import base64
            import tempfile
            f = os.path.join(tempfile.gettempdir(), "sidehands.jpg")
            with open(f, "wb") as o:
                o.write(base64.b64decode(out["image"]))
            out["image"] = f
        print(out.get("error") or out.get("text"), out.get("image") or "", sep="\n")
        raise SystemExit("error" in out)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
