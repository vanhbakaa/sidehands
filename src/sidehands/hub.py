"""The hub: one local process shared by every agent. Owns rooms, cursors, window leases, the board and the viewer."""
import asyncio
import json
import os
import re
import secrets
import socket
import sys
import time
import webbrowser
from collections import deque

from aiohttp import ClientSession, web

from . import brains, viewer
from . import win32 as w
from .errors import SideError
from .notice import VI, Notice
from .paths import HOME, OWN_BROWSER, PORT
from .remote import Remote
from .rooms import DESKTOP, Room, split

STATE = HOME / "hub.json"
COOKIE = f"sidehands-{PORT}"  # browsers share cookies between the ports of one address
MAX_HIRED = 8
LEASE = 20          # seconds a window stays with the agent that last touched it
IDLE_EXIT = 30 * 60  # no agent and no viewer for this long: close everything
TIDY = float(os.environ.get("SIDEHANDS_TIDY", 120))  # this long after an agent's processes ended, the pages it opened are closed; 0: never
COLORS = ["#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444", "#06b6d4", "#f97316", "#84cc16"]
MAY_USE_BROWSER = ("Cho AI mở cửa sổ riêng trong trình duyệt của bạn, có sẵn các tài khoản bạn đang đăng nhập? Đồng ý một lần là dùng luôn về sau." if VI else
                   "May AI agents open windows of their own in your browser, signed in to your accounts? One yes counts from now on.")


class Hub:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.rooms, self.room_lock = {}, asyncio.Lock()
        self.agents, self.leases, self.board, self.log, self.log_n, self.spot = {}, {}, [], [], 0, 0
        self.paused, self.seen = False, time.time()
        self.born, self.shared = time.time(), set()
        self.news = asyncio.Condition()
        self.asks, self.rev, self.told, self.notice = {}, int(self.born), 0, None  # rev: grows with every change of asks; told: the last rev an app has read
        self.home, self.settings, self._http = HOME, brains.Settings(HOME / "brains.json"), None
        self.remote = Remote(self)

    def http(self):
        if not self._http:
            self._http = ClientSession(trust_env=True)
        return self._http

    # ----- people and agents -----
    def agent(self, name):
        name = re.sub(r"[\x00-\x1f]", "", name)[:40] or "agent"
        a = self.agents.setdefault(name, {"name": name, "color": COLORS[len(self.agents) % len(COLORS)], "room": "main",
                                          "trail": deque(maxlen=16), "at_room": None, "in": None, "doing": "", "read": len(self.board), "paused": False,
                                          "seen": 0, "brain": None, "task": None, "state": "", "win": None, "busy": 0, "knows": {}, "pages": [], "keep": set(), "pids": set(), "gone": 0,
                                          "root": None, "works": None})  # root: the main window that the trail is in; works: (room, main window, when) of its last look or step
        a["seen"] = self.seen = time.time()
        return a

    def note(self, who, kind, **more):
        """One line of the story the viewer tells."""
        self.log_n += 1
        self.log.append({"i": self.log_n, "t": round(time.time(), 1), "who": who, "kind": kind, **more})
        del self.log[:-600]

    def lease(self, key, name):
        who, until = self.leases.get(key, (None, 0))
        if who not in (None, name) and until > time.time():
            raise SideError("BUSY", f"{who} is working in that window right now; pick another one, or ask with team say")
        self.leases[key] = (name, max(until if who == name else 0, time.time() + LEASE))

    async def say(self, who, text, to="", wake=True, quiet=False):
        text = str(text)[:8000]
        async with self.news:
            self.board.append({"t": time.time(), "from": who, "to": to, "text": text})
            self.news.notify_all()
        if not quiet:
            self.note(who, "say", to=to, text=text)
        a = self.agents.get(to)
        if wake and a and a["brain"] and not a["task"]:
            a["task"] = asyncio.create_task(self.work(a))

    def unread(self, a):
        return [m for m in self.board[a["read"]:] if m["from"] != a["name"] and m["to"] in ("", a["name"])]

    async def resumed(self, a):
        while self.paused or a["paused"]:
            await asyncio.sleep(0.2)

    # ----- agents that run inside the hub -----
    async def hire(self, by, text, name="", provider="", model="", room="main"):
        pid = provider or self.settings.d["use"]
        if not pid:
            raise SideError("NOT_SET_UP", "no model chosen yet; the person picks one in the viewer (sidehands watch)")
        self.settings.of(pid)
        if not str(text).strip():
            raise SideError("BAD_ARGS", "say in text what to do")
        if name and not re.fullmatch(r"\w[\w .-]{0,23}", name):
            raise SideError("BAD_ARGS", "agent names are up to 24 letters, digits, spaces, dots and dashes")
        if name in self.agents or name.lower() in ("person", "you", "everyone"):
            raise SideError("NAME_TAKEN", f"there already is a {name}; use team say to talk to them")
        if sum(1 for x in self.agents.values() if x["task"]) >= MAX_HIRED:
            raise SideError("TOO_MANY", f"{MAX_HIRED} agents are already working; wait for one or stop one")
        short = "Agent" if pid == "custom" else brains.PROVIDERS[pid][0].split()[0]
        name = name or next(n for i in range(1, 9999) if (n := f"{short} {i}") not in self.agents)
        a = self.agent(name)
        try:
            a["brain"] = brains.make(self, a, pid, model, tools_for_hired())
        except SideError:
            del self.agents[name]
            raise
        a["room"], a["model"] = room, a["brain"].cfg["model"] or "default"
        await self.say(by, text, name)
        return name

    async def work(self, a):
        """Take turns until nobody has anything more to say to this agent."""
        a["state"], boss = "working", "person"
        hired = lambda who: who in self.agents and self.agents[who]["brain"]
        try:
            while todo := self.unread(a):
                a["read"] = len(self.board)
                boss = next((m["from"] for m in reversed(todo) if not hired(m["from"])), todo[-1]["from"])
                answer = await a["brain"].turn("\n\n".join(f'{m["from"]}: {m["text"]}' for m in todo))
                await self.say(a["name"], answer, boss, wake=False)  # answers never start another round, or two agents could chat forever
            a["state"] = "done"
        except asyncio.CancelledError:
            a["state"] = "stopped"
        except Exception as e:  # noqa: BLE001  one broken agent must not take the hub down
            a["state"] = "failed"
            await self.say(a["name"], f"could not go on: {e if isinstance(e, SideError) else brains.clean(repr(e))}", boss, wake=False)
        finally:
            a["task"], a["doing"] = None, ""
            for k in [k for k, (who, _) in self.leases.items() if who == a["name"]]:
                del self.leases[k]
        if a["state"] == "done" and self.unread(a):
            a["task"] = asyncio.create_task(self.work(a))

    # ----- questions only the person can answer -----
    async def ask(self, a, text, window):
        """A question, or the wish to use one of the person's windows. Waits a while; an answer after that comes as a message."""
        text, hwnd, title = " ".join(str(text).split())[:500], None, ""
        if not text:
            raise SideError("BAD_ARGS", "say in text what you need it for")
        if window:
            open_now = await (await self.room(DESKTOP)).call("windows")
            hwnd = next((w.root_owner(x["hwnd"]) for x in open_now if str(window).lower() in x["title"].lower()), None)
            if not hwnd:
                raise SideError("NOT_FOUND", f'the person has no open window with "{window}" in its title; ask them with team say to open it')
            title = w.title(hwnd)
            if hwnd in self.shared:
                return f'd{hwnd} "{title}" is already shared with you'
        q = next((q for q in self.asks.values() if q["who"] == a["name"]), None)
        if q and (q["hwnd"] != hwnd or not hwnd and q["text"] != text):
            await self.settle(q, "you asked something else instead")
            q = None
        if not q:
            self.rev += 1
            q = self.asks[self.rev] = {"id": self.rev, "who": a["name"], "text": text, "window": title, "hwnd": hwnd, "late": False,
                                       "answer": asyncio.get_running_loop().create_future()}
            self.note(a["name"], "ask", window=title, text=text)
            await self.changed()
            q["alarm"] = asyncio.create_task(self.alarm(q))
        q["late"], a["doing"] = False, "asking the person"
        done, _ = await asyncio.wait([q["answer"]], timeout=50)
        a["doing"] = ""
        if done:
            return q["answer"].result()
        q["late"] = True
        return "no answer yet. The person has been told; team read with seconds waits for the answer"

    async def changed(self):
        async with self.news:
            self.news.notify_all()

    async def alarm(self, q):
        """An app that reads /asks tells the person itself. Without one, Windows does."""
        await asyncio.sleep(1.5)
        if self.told < q["id"]:
            self.notice = self.notice or Notice(self.show_viewer)
            about = f'{q["window"][:80]}: {q["text"]}' if q["window"] else q["text"]
            self.notice.show(f'Sidehands: {q["who"]} ' + ("xin phép bạn" if VI else "asks you"), about)

    def show_viewer(self):
        webbrowser.open(f"http://127.0.0.1:{PORT}/?t={self.token}")

    async def settle(self, q, out):
        del self.asks[q["id"]]
        self.rev += 1
        q["alarm"].cancel()
        q["answer"].set_result(out)
        if self.notice and not self.asks:
            self.notice.hide()
        await self.changed()

    async def answer(self, i, yes):
        q = self.asks.get(i)
        if not q:
            raise SideError("GONE", "that question is not open any more")
        h = q["hwnd"]
        if not yes:
            out = "the person said no; do not look for a way around it"
        elif h and not w.user32.IsWindow(h):
            out = "the person said yes, but that window is closed now"
        else:
            out = "the person said yes" + (f': d{h} "{q["window"]}" is shared with you' if h else "")
            self.shared |= {h} if h else set()
            if q["text"] == MAY_USE_BROWSER:
                OWN_BROWSER.touch()
        self.note("person", "allowed" if yes else "refused", to=q["who"], window=q["window"], text=q["text"])
        await self.settle(q, out)
        if q["late"]:
            await self.say("person", f'about "{q["window"] or q["text"]}": {out}', q["who"], quiet=True)

    async def fire(self, name):
        a = self.agents.get(name)
        if not a or not a["brain"]:
            raise SideError("NO_AGENT", "that is not an agent working for you here")
        if a["task"]:
            a["brain"].stop()
            a["task"].cancel()
        for q in [q for q in self.asks.values() if q["who"] == name]:
            await self.settle(q, "you were stopped")

    async def room(self, name):
        if name != DESKTOP and not re.fullmatch(r"[a-z0-9_-]{1,24}", name):
            raise SideError("BAD_ROOM", "room names use a-z, 0-9, - and _")
        real = "Default" if name == DESKTOP else f"sidehands-{PORT}-{name}"  # two hubs, two sets of rooms
        async with self.room_lock:
            r = self.rooms.get(name)
            if not r or r.dead:
                loop = asyncio.get_running_loop()
                r = self.rooms[name] = await loop.run_in_executor(None, Room, real, loop)
            return r

    async def allowed(self, place, tid):
        root = w.root_owner(tid) if place == DESKTOP else 0  # dialogs come with their window
        if root and root not in self.shared and not await (await self.room(DESKTOP)).call("ours", hwnd=tid):
            raise SideError("NOT_SHARED", "that window is not shared; team ask with window asks the person for it")
        if place == DESKTOP and re.match(r"(\(\d+\) )?Sidehands( - |$)", w.title(tid)):
            raise SideError("NOT_ALLOWED", "this window shows the Sidehands page, where the person decides what you may do")

    # ----- tools -----
    async def call(self, who, tool, args):
        a = self.agent(who)
        if a["brain"] and tool != "team":
            await self.resumed(a)  # it works for the person here, so it waits instead of asking a model what to do about it
        if tool != "team" and (self.paused or a["paused"]):
            raise SideError("PAUSED", "the person paused you from the viewer; wait, or read the board")
        fn = getattr(self, f"tool_{tool}", None)
        if not fn:
            raise SideError("NO_TOOL", f"unknown tool {tool}")
        a["busy"] += tool != "team"
        try:
            out = await fn(a, **args)
        finally:
            a["busy"] -= tool != "team"
        if tool != "team" and (new := self.unread(a)):  # messages reach a busy agent with its next result
            a["read"] = len(self.board)
            out["text"] += "\n\nNew messages for you:\n" + "\n".join(f'{m["from"]}: {m["text"]}' for m in new)
        return out

    async def tool_look(self, a, target=None, room=None, image=None, elements=True):
        a["room"] = room or a["room"]
        if not target:
            r = await self.room(a["room"])
            out = []
            for x in await r.call("windows"):
                who, until = self.leases.get((a["room"], x["hwnd"]), (None, 0))
                busy = f"  ({who} is here)" if who not in (None, a["name"]) and until > time.time() else ""
                out.append(f'w{x["hwnd"]} "{x["title"]}"{busy}')
            if DESKTOP in self.rooms:
                for x in await (await self.room(DESKTOP)).call("windows"):
                    if (h := w.root_owner(x["hwnd"])) in self.shared or x["ours"]:
                        out.append(f'd{x["hwnd"]} "{x["title"]}"  ({"person" + chr(39) + "s window" if h in self.shared else "opened behind the person" + chr(39) + "s windows"})')
            return {"text": f'room {a["room"]}:\n' + ("\n".join(out) or "empty; use open to start an app or a page")}
        await self.allowed(*split(target))
        res = await self.view(a, target, image, elements)
        return {"text": res["head"] + "\n" + "\n".join([*([res["asked"]] if "asked" in res else []), *res["elements"]]), "image": res.get("image")}

    async def view(self, a, target, image=None, elements=True, settle=False):
        """What a window shows now. news: what of it this agent has not read yet."""
        place, tid = split(target)
        res = await (await self.room(place or a["room"])).call("look", agent=a["name"], hwnd=tid, image=image is not False, elements=elements, settle=settle)
        res["head"] = f'"{res["window"]["title"]}"'
        a["works"] = place or a["room"], res["window"]["root"], time.time()
        self.popups(a, (place or a["room"], res["window"]["root"]), res.get("opened"))
        rows, key = res.setdefault("elements", []), (place or a["room"], tid)
        if elements:
            still = [re.sub(r" @-?\d+,-?\d+( disabled)?( \(scroll\))?$", r"\1", x) for x in rows]  # moving is no news
            ids = [m[0] if (m := re.match(r"e\d+ ", x)) else x for x in still]
            was = a["knows"].pop(key, {})
            now = a["knows"][key] = dict(zip(ids, still))
            for old in list(a["knows"])[:-12]:
                del a["knows"][old]
            res["news"] = [x for x, k, v in zip(rows, ids, still) if was.get(k) != v]
            res["gone"] = [k.strip() for k in was if k not in now and re.fullmatch(r"e\d+ ", k)]
        return res

    def popups(self, a, main, opened):
        """What a page of the agent opens is a page of the agent too."""
        if opened and main in a["pages"]:
            new = [(main[0], int(m[1])) for x in opened if (m := re.match(r'[dw](\d+) "', x))]
            a["pages"] += [x for x in new if x not in a["pages"]]
            a["keep"].update(new if main in a["keep"] else ())

    async def report(self, a, target, most=40, **kw):
        """The end of an answer: what is new or different in the window, so that the agent need not look again."""
        try:
            res = await self.view(a, target, **kw)
        except SideError as e:
            return f" ({e})", None
        news, gone = res["news"], res["gone"]
        out = f"; opened: {', '.join(res['opened'])}" if "opened" in res else ""
        out += f". {res['asked']}" if "asked" in res else ""
        out += "".join("\n" + x for x in (["New or different now:"] if news else []) + news[:most])
        out += f"\nand {len(news) - most} more; look shows them all" if len(news) > most else ""
        out += f"\nGone: {' '.join(gone[:most])}" + (f" and {len(gone) - most} more" if len(gone) > most else "") if gone else ""
        return out, res.get("image")

    async def tool_open(self, a, app=None, url=None, args="", where="", room=None, steps=None, image=None, new_window=False, keep=False):
        if steps:
            check(steps)
        target, out = await self.start(a, app, url, args, where, room, not steps or steps[0].get("do") != "wait" and not steps[0].get("name"), new_window, bool(keep))
        if not steps:
            more, pic = await self.report(a, target, most=200, image=image)
            return {"text": out + more, "image": pic}
        try:
            res = await self.tool_act(a, target, steps, image)
        except SideError as e:
            raise SideError(e.code, f"{out}, but {e}") from None
        return {**res, "text": f'{out}\n{res["text"]}'}

    async def start(self, a, app, url, args, where, room, settle, new_window, keep):
        """Opens an app or page. Returns its target and what to tell the agent. A page goes into the window that the agent already has
        for pages: one job needs one window. There it takes the place of the page before, so tabs do not pile up, except where
        the pages are kept. Pages to keep and pages to close later do not share a window."""
        what = re.split(r"[?#]", url)[0] if url else str(app)  # the rest of a url can hold secrets
        a["doing"] = "opening " + what
        self.note(a["name"], "open", what=what)
        if url and not re.match(r"https?://", url):
            raise SideError("BAD_URL", "only http and https pages")
        if url and (re.match(rf"https?://127\.0\.0\.1:{PORT}(?!\d)", url) or self.remote.host and self.remote.host in url.lower()):
            raise SideError("NOT_ALLOWED", "the Sidehands page is where the person decides what you may do")
        if where == "chrome":
            app, where = app or "chrome", "desktop"
        a["room"] = room or a["room"]
        if url and '"' in url:
            raise SideError("BAD_URL", "quotes are not allowed in a url")
        what = {"app": app or "chrome", "args": f'{args} "{url}"' if url else args, "settle": settle}
        place = DESKTOP if where == "desktop" else a["room"]
        if url and not args and not new_window and (into := [h for p, h in a["pages"] if p == place and ((p, h) in a["keep"]) == keep and self.leases.get((p, h), (a["name"],))[0] == a["name"]]):
            if res := await (await self.room(place)).call("new_tab", into=into, replace=not keep, **what):
                how = "in the tab you had, in place of the page before" if res["replaced"] else "in a new tab of this window, which you had already; the page before is in its own tab"
                return await self.opened(a, place, res, how, url, keep)
        if where != "desktop":
            try:
                return await self.opened(a, place, await (await self.room(place)).call("open", **what), f"in room {place}", url, keep)
            except SideError as e:
                if where or e.code not in ("STORE_APP", "SERVICE_APP"):
                    raise
        desk = await self.room(DESKTOP)
        try:
            res = await desk.call("open_behind", **what)
        except SideError as e:
            if e.code != "ASK_FIRST":
                raise
            said = await self.ask(a, MAY_USE_BROWSER, "")
            if not OWN_BROWSER.exists():
                raise SideError("NOT_ALLOWED", said if "said no" in said else f"{said}. After a yes, open it again") from None
            res = await desk.call("open_behind", **what)
        return await self.opened(a, DESKTOP, res, "on the desktop, behind the person's windows", url, keep)

    async def opened(self, a, place, res, how, url, keep):
        a["in"], h, d = place, res["window"]["hwnd"], "d" if place == DESKTOP else "w"
        self.lease((place, h), a["name"])
        if keep:
            a["keep"].add((place, h))
        else:
            a["keep"].discard((place, h))  # Windows gives the numbers of closed windows to new ones
        out = f'{d}{h} "{res["window"]["title"]}" opened {how}'
        if url:
            there = {x["hwnd"]: x["title"] for x in await (await self.room(place)).call("windows")}
            more = [(p, x) for p, x in a["pages"] if p == place and x != h and x in there]
            a["pages"] = [(place, h), *more, *(x for x in a["pages"] if x[0] != place)]
            if more:
                out += f'. You still have {", ".join(f"{d}{x} {chr(34)}{there[x]}{chr(34)}" for _, x in more)}; close what the job no longer needs'
        return f"{d}{h}", out

    async def tool_act(self, a, target, steps, image=None, keep=False):
        check(steps)
        place, tid = split(target)
        await self.allowed(place, tid)
        key = place or a["room"], tid
        if keep:
            a["keep"].add(key)
        r, a["in"] = await self.room(key[0]), key[0]
        done = []
        for i, s in enumerate(steps, 1):
            if self.paused or a["paused"]:
                raise SideError("PAUSED", f"the person paused you before step {i}; done so far: {'; '.join(done) or 'nothing'}")
            self.lease(key, a["name"])
            a["doing"] = f"{s.get('do')} in {target}"
            try:
                res = await r.call("act", agent=a["name"], hwnd=tid, step_=s, first=i == 1)
                self.popups(a, (key[0], res["root"]), res["opened"])
                if (a["at_room"], a["root"]) != (key[0], res["root"]):
                    a["trail"].clear()
                a["win"], a["at_room"], a["root"], a["works"] = tid, key[0], res["root"], (key[0], res["root"], time.time())
                if res["at"]:
                    self.spot += 1
                    a["trail"].append([self.spot, *res["at"], s.get("do") != "scroll"])
            except SideError as e:
                self.note(a["name"], "fail", step=s.get("do"), text=str(e))
                more, _ = await self.report(a, target, most=80, image=False)
                raise SideError(e.code, f"step {i} ({s.get('do')}): {e}. Done before it: {'; '.join(done) or 'nothing'}{more}") from None
            done.append(res["did"])
            self.note(a["name"], "do", step=s["do"], name=res.get("name", ""), title=res.get("title", ""), keys=s.get("keys", ""))  # typed text itself is never logged
        more, pic = await self.report(a, target, image=image, settle=True)
        return {"text": "; ".join(done) + more, "image": pic}

    async def tool_close(self, a, target, leave=False):
        place, tid = split(target)
        if place == DESKTOP and not await (await self.room(DESKTOP)).call("ours", hwnd=tid):
            raise SideError("NOT_YOURS", "only the person closes their own windows")
        self.lease((place or a["room"], tid), a["name"])
        res = await (await self.room(place or a["room"])).call("close", hwnd=tid, leave=bool(leave))
        return {"text": "closed" if res["closed"] else "still open, it is probably asking something; look at it"}

    async def tidy(self, a):
        """The agent is gone: closes the pages it opened, but those it said to keep."""
        a["pids"].clear()
        for page in [x for x in a["pages"] if x not in a["keep"]]:
            if a["pids"]:  # it is back
                return
            who, until = self.leases.get(page, (None, 0))
            r = self.rooms.get(page[0])
            if not r or r.dead or who not in (None, a["name"]) and until > time.time():
                continue
            try:
                res = await r.call("tidy_away", hwnd=page[1])
            except SideError:  # its page asks about unsaved text, for one
                continue
            if res["closed"] and page in a["pages"]:
                a["pages"].remove(page)
                self.leases.pop(page, None)
                self.note(a["name"], "do", step="close", name="", title="", keys="")

    async def tool_team(self, a, do, text="", to="", target=None, seconds=0, provider="", model="", room=None, window=""):
        if do == "ask":
            return {"text": await self.ask(a, text, window)}
        if do == "say":
            if to and to != "person" and to not in self.agents:
                raise SideError("NO_AGENT", f"nobody here is called {to}; see team who")
            await self.say(a["name"], text, to)
            return {"text": "sent"}
        if do in ("hire", "stop") and a["brain"]:
            raise SideError("NOT_ALLOWED", "you are doing a task yourself; only the person or the agent that hired you does this")
        if do == "hire":
            name = await self.hire(a["name"], text, to, provider, model, room or a["room"])
            return {"text": f"{name} is working on it. Their answer comes as a message: team read with seconds waits for it"}
        if do == "stop":
            await self.fire(to)
            return {"text": f"{to} stopped"}
        if do == "read":
            mine = lambda: self.unread(a)
            if not mine() and seconds:
                async with self.news:
                    try:
                        await asyncio.wait_for(self.news.wait_for(mine), min(float(seconds), 50))
                    except asyncio.TimeoutError:
                        pass
            got = mine()
            a["read"] = len(self.board)
            return {"text": "\n".join(f'{m["from"]}: {m["text"]}' for m in got) or "nothing new"}
        if do == "who":
            return {"text": "\n".join(f'{x["name"]} in room {x["room"]}: {x["doing"] or x["state"] or "idle"}' for x in self.agents.values())}
        if do in ("hold", "release"):
            place, tid = split(target)
            key = (place or a["room"], tid)
            self.lease(key, a["name"])
            self.leases[key] = (a["name"], time.time() + (min(float(seconds or 300), 1800) if do == "hold" else 0))
            return {"text": "ok"}
        raise SideError("BAD_ARGS", "do is one of say, read, ask, who, hold, release, hire, stop")

    # ----- http -----
    def open_asks(self):
        return [{k: q[k] for k in ("id", "who", "text", "window")} for q in self.asks.values()]

    def seeable(self, room):
        """What the picture of a room may show: everything, but on the person's desktop only shared and opened windows."""
        return self.shared if room == DESKTOP else None

    def snapshot(self, room, wins):
        now = time.time()
        return {"rooms": [n for n, r in self.rooms.items() if not r.dead and (n != DESKTOP or self.shared or any(a["in"] == n for a in self.agents.values()))], "room": room, "paused": self.paused,
                "asks": self.open_asks(),
                "empty": wins == {},  # it is open, with no window in it
                "agents": [{k: a[k] for k in ("name", "color", "room", "in", "at_room", "paused", "state")}
                           | {"trail": list(a["trail"]), "busy": bool(a["busy"]), "idle": now - a["seen"] > 20, "model": a.get("model"), "hired": bool(a["brain"]),
                              "box": wins.get(a["win"]) if wins and a["at_room"] == room else None}
                           for a in self.agents.values() if a["task"] or now - a["seen"] < IDLE_EXIT]}


def check(steps):
    if not isinstance(steps, list) or not 0 < len(steps) <= 40 or not all(isinstance(s, dict) for s in steps):
        raise SideError("BAD_ARGS", "steps must be a list of 1 to 40 steps")


def tools_for_hired():
    from .__main__ import TOOLS
    return TOOLS


HUB = web.AppKey("hub", Hub)


@web.middleware
async def guard(req, handler):
    # Only this machine, only by its literal address: defeats DNS rebinding from web pages.
    if req.host != f"127.0.0.1:{PORT}":
        raise web.HTTPForbidden()
    hub = req.app[HUB]
    if req.path == "/" and secrets.compare_digest(req.query.get("t", ""), hub.token):
        res = web.HTTPFound("/")
        res.set_cookie(COOKIE, hub.token, httponly=True, samesite="Strict")
        return res
    given = req.headers.get("X-Sidehands-Token") or req.cookies.get(COOKIE, "")
    if not secrets.compare_digest(given, hub.token):
        raise web.HTTPForbidden(text="Open the viewer with: sidehands watch")
    if req.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}"):
        raise web.HTTPForbidden()
    return await handler(req)


async def rpc(req):
    import base64
    hub, q = req.app[HUB], await req.json()
    try:
        if pid := q.get("pid"):  # the process the agent talks through
            a = hub.agent(q["agent"])
            a["pids"].add(int(pid))
            a["gone"] = 0
        out = await hub.call(q["agent"], q["tool"], q.get("args") or {})
    except SideError as e:
        return web.json_response({"error": f"{e.code}: {e}"})
    except (TypeError, ValueError, KeyError, IndexError) as e:
        return web.json_response({"error": f"BAD_ARGS: {e}"})
    if isinstance(out.get("image"), bytes):
        out["image"] = base64.b64encode(out["image"]).decode()
    return web.json_response(out)


async def asks(req):
    """For an app that tells the person itself. Answers when the open questions are no longer those of rev `after`, or after 25 s."""
    hub, after = req.app[HUB], int(req.query.get("after", 0))
    hub.told = max(hub.told, min(after, hub.rev))
    async with hub.news:
        try:
            await asyncio.wait_for(hub.news.wait_for(lambda: hub.rev != after), 25)
        except asyncio.TimeoutError:
            pass
    return web.json_response({"rev": hub.rev, "asks": hub.open_asks()})


async def answer(req):
    q = await req.json()
    try:
        await req.app[HUB].answer(q["id"], bool(q["yes"]))
    except SideError as e:
        return web.json_response({"error": f"{e.code}: {e}"})
    return web.json_response({"text": "ok"})


async def live(req):
    return await viewer.socket(req, req.app[HUB])


async def remote(req):
    """For the command line. Agents have no tool for this."""
    r, q = req.app[HUB].remote, await req.json()
    try:
        if "on" in q:
            await (r.turn_on(q.get("address", ""), bool(q.get("get"))) if q["on"] else r.turn_off())
        elif q.get("code"):
            r.new_code()
    except SideError as e:
        return web.json_response({"error": str(e)})
    return web.json_response(r.public())


async def ping(_):
    return web.json_response({"text": "ok"})


def leave(hub):
    if hub.notice:
        hub.notice.hide().result(3)  # or its icon would stay behind
    os._exit(0)


async def stop(req):
    asyncio.get_running_loop().call_later(0.2, leave, req.app[HUB])
    return web.json_response({"text": "stopping"})


async def idle(app):
    async def watch():
        hub = app[HUB]
        while True:
            await asyncio.sleep(min(5, TIDY or 30))
            if time.time() - hub.seen > IDLE_EXIT and hub.remote.state != "on":  # somebody may come back to it from far away
                leave(hub)
            for a in list(hub.agents.values()) if TIDY else ():
                if not a["pids"] or a["busy"] or any(map(w.alive, a["pids"])):
                    a["gone"] = 0
                elif not a["gone"]:
                    a["gone"] = time.time()
                elif time.time() - a["gone"] >= TIDY:
                    await hub.tidy(a)
    t = asyncio.create_task(watch())
    yield
    t.cancel()


def serve():
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", PORT))  # before hub.json is written: of two hubs started at once, the other one has to stay out of it
    except OSError:
        raise SystemExit(f"port {PORT} is taken, most likely by another hub")

    async def make():
        app = web.Application(middlewares=[guard], client_max_size=4 << 20)
        app[HUB] = hub = Hub()
        app.add_routes([*viewer.pages("/"), web.get("/live", live), web.get("/ping", ping), web.post("/rpc", rpc), web.get("/asks", asks),
                        web.post("/answer", answer), web.post("/remote", remote), web.post("/stop", stop)])
        app.cleanup_ctx.append(idle)

        async def started(_):
            HOME.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"port": PORT, "token": hub.token, "pid": os.getpid(), "exe": sys.executable}))
        app.on_startup.append(started)
        return app
    web.run_app(make(), sock=sock, print=None, handle_signals=False)
