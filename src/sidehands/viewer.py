"""What people see: the pages, and one live socket per open page. The page on this computer and the ones that come in from far
away (remote.py) use the same code; the second kind may do less."""
import asyncio
import json
import secrets
import struct
import time
from collections import namedtuple
from pathlib import Path

from aiohttp import WSMsgType, web

from . import brains
from . import win32 as w
from .errors import SideError
from .rooms import DESKTOP

WEB = Path(__file__).with_name("web")
FILES = ("app.css", "common.js", "stage.js", "app.js", "pair.js", "icon.svg")
LOCAL_ONLY = ("remote", "code", "sign_out")
IN_FLIGHT = 3  # pictures on their way to a page that has not confirmed them; keeps slow connections from falling behind
SIDE_BY_SIDE, AT_WORK, GAP = 6, 60, 24  # windows in one picture at most; seconds an agent still counts as working after its last step; pixels between windows
Pane = namedtuple("Pane", "room root x y w h")  # a window in a picture of several, and its place there


def shield(res, host):
    """Only our own files run in the page, and no other site can put it in a frame."""
    ws = f"ws://{host}" if host.startswith("127.") else f"wss://{host}"
    res.headers.update({"Content-Security-Policy": f"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self' {ws}; "
                                                   "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
                        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"})
    return res


def file(name):
    async def send(req):
        return shield(web.FileResponse(WEB / name), req.host)
    return send


def pages(home):
    return [web.get(home, file("index.html")), *(web.get(f"/{f}", file(f)) for f in FILES)]


async def socket(req, hub, away=None):
    ws = web.WebSocketResponse(heartbeat=20, timeout=2, compress=False, max_msg_size=64 << 10)
    await ws.prepare(req)
    page, here = Page(hub, ws, away), away["sockets"] if away else set()
    here.add(ws)
    jobs = [asyncio.create_task(j) for j in (page.show(), page.look_round(), page.do_inputs())]
    try:
        async for m in ws:
            if m.type == WSMsgType.TEXT:
                await page.hear(json.loads(m.data))
    finally:
        here.discard(ws)
        for j in [*jobs, *page.film, page.listing]:
            if j:
                j.cancel()
    return ws


def side_by_side(areas, shape):
    """{pane: the corner of its window on its screen}: a grid with as many columns as make the windows look biggest in this shape."""
    best = None
    for n in range(1, len(areas) + 1):
        spots = [(i // n, i % n, r - l, b - t) for i, (l, t, r, b) in enumerate(areas.values())]
        wide = [max(w for _, c, w, _ in spots if c == k) for k in range(n)]
        high = [max(h for k, _, _, h in spots if k == row) for row in range(spots[-1][0] + 1)]
        scale = min(shape[0] / (sum(wide) + GAP * (n - 1)), shape[1] / (sum(high) + GAP * (len(high) - 1)))
        if not best or scale > best[0] * 1.02:
            best = scale, {Pane(room, root, sum(wide[:c]) + GAP * c + (wide[c] - w) // 2, sum(high[:k]) + GAP * k + (high[k] - h) // 2, w, h): area[:2]
                           for ((room, root), area), (k, c, w, h) in zip(areas.items(), spots)}
    return best[1]


class Page:
    def __init__(self, hub, ws, away):
        self.hub, self.ws, self.away = hub, ws, away  # away: the device it runs on, when that is not this computer
        self.room, self.picked, self.width, self.on, self.shape = "main", False, 1280, True, (1280, 720)
        self.who, self.open = "", {}  # who: the one agent the person looks at; open: the windows in each room
        self.film, self.listing = [], None
        self.films = self.cuts = self.sent = self.got = 0
        self.more, self.wins, self.roots, self.inputs = asyncio.Event(), None, {}, asyncio.Queue(200)
        self.panes, self.laid, self.stale, self.last = {}, None, False, None  # panes -> where on their screen their window is; last: the window in them that the person clicked

    # ----- out -----
    async def show(self):
        told, logged, playing = "", 0, None
        while not self.ws.closed:
            hub = self.hub
            hub.seen = time.time()
            await self.arrange()
            if self.who:
                self.room = next((p.room for p in self.panes), self.room)
            elif not self.picked and not any(p.room == self.room for p in self.panes):  # follows the work until the person picks something
                busy = [a for a in hub.agents.values() if a["in"] in hub.rooms]
                self.room = max(busy, key=lambda a: a["seen"])["in"] if busy else self.room
            room = hub.rooms.get(self.room)
            want = (tuple(self.panes) or room, self.width) if room and not room.dead and self.on and (self.panes or not self.who) else None
            if want != playing:
                for f in self.film:
                    f.cancel()
                if not (want and playing and want[0] == playing[0]):
                    self.cuts, self.wins = self.cuts + 1, None
                self.film, playing = [asyncio.create_task(f) for f in (self.films_of(room) if want else ())], want
            now = self.offered(self.placed(hub.snapshot(self.room, self.wins)))
            if self.who not in (a["name"] for a in now["agents"]):
                self.who = ""  # it left
            state = json.dumps(now | {"cut": self.cuts & 0xffff, "watch": self.who, "picked": self.picked, "empty": now["empty"] or bool(self.who and not self.panes),
                                      "away": bool(self.away), "remote": None if self.away else hub.remote.public()})
            if state != told:
                await self.ws.send_str(state)
                told = state
            if hub.log_n > logged:
                await self.ws.send_json({"log": [x for x in hub.log if x["i"] > logged]})
                logged = hub.log[-1]["i"]
            await asyncio.sleep(0.05)

    async def look_round(self):
        """Keeps up with which windows are open. Only the process of a room can tell that about its windows."""
        while not self.ws.closed:
            rooms = {n: r for n, r in self.hub.rooms.items() if not r.dead} if self.on else {}
            found = await asyncio.gather(*(r.call("windows", timeout=5) for r in rooms.values()), return_exceptions=True)
            for name, there in zip(rooms, found):
                if not isinstance(there, BaseException):
                    self.open[name] = {x["hwnd"] for x in there}
            await asyncio.sleep(1)

    def offered(self, d):
        """What the person can choose from: agents with a window (open: its room), and rooms where windows stayed open without an agent."""
        for x in d["agents"]:
            room, win, _ = self.hub.agents[x["name"]]["works"] or ("", 0, 0)
            x["open"] = room if room in d["rooms"] and win in self.open.get(room, ()) else ""
        taken = {x["open"] for x in d["agents"]} | {r for x in d["agents"] if x["busy"] for r in (x["in"], x["room"])}
        d["left"] = [r for r in d["rooms"] if r not in taken and any(r != DESKTOP or w.root_owner(h) in self.hub.shared for h in self.open.get(r, ()))]
        return d

    async def arrange(self):
        """When agents work in different windows, each window gets a place of its own in the picture. They all stand there in the same
        scale, as big as fits. Only the picture is made smaller; the windows themselves stay as they are. Of one agent that the person
        looks at there is only its window, also when it rests."""
        hub, now = self.hub, time.time()
        one, few = hub.agents.get(self.who), 0 if self.who else 1
        at = [a["works"] for a in ([one] if one else hub.agents.values()) if a["works"] and (one or a["busy"] or now - a["works"][2] < AT_WORK)] if self.on else []
        at = [*dict.fromkeys((r, h) for r, h, _ in at if r in hub.rooms and not hub.rooms[r].dead and (not self.picked or r == self.room))][:SIDE_BY_SIDE]
        plan = (at, self.shape) if len(at) > few else None
        if plan == self.laid and not self.stale:
            return
        self.laid, self.stale, self.panes = plan, False, self.panes if plan else {}
        if not plan:
            return
        found = await asyncio.gather(*(hub.rooms[r].call("extent", timeout=3, win=h, only=hub.seeable(r)) for r, h in at), return_exceptions=True)
        areas = {}
        for spot, area in zip(at, found):
            if isinstance(area, SideError):  # closed, or not shared any more
                for a in hub.agents.values():
                    if a["works"] and a["works"][:2] == spot:
                        a["works"] = None
            elif isinstance(area, BaseException):
                raise area
            else:
                areas[spot] = area
        self.panes = side_by_side(areas, self.shape) if len(areas) > few else {}

    def whole(self):
        """The size of the picture with all panes."""
        return max(p.x + p.w for p in self.panes), max(p.y + p.h for p in self.panes)

    def films_of(self, room):
        if not self.panes:
            return [self.play(room, self.width, self.room)]
        W, H = self.whole()
        tw = min(self.width, W)
        return [self.play(self.hub.rooms[p.room], round(p.w * tw / W), p.room, p, ((tw, round(H * tw / W)), (W, H))) for p in self.panes]

    async def play(self, room, width, name, pane=None, whole=None):
        """Sends the live picture: each message is a header and a JPEG of the part that changed. With a pane it is only that window,
        at its place in the whole picture."""
        def viewer():
            self.films += 1
            return f"{id(self)}.{self.films}"
        me, more = viewer(), {"win": pane.root} if pane else {}
        while True:
            while self.sent - self.got >= IN_FLIGHT + max(0, len(self.panes) - 1):
                self.more.clear()
                await self.more.wait()
            try:
                f = await room.call("frame", timeout=10, viewer=me, width=width, only=self.hub.seeable(name), **more)
            except SideError:
                self.stale = self.stale or bool(pane)
                await asyncio.sleep(0.3)
                continue
            if not f:
                continue
            (x, y, *box), size, screen = f["box"], f["size"], f["screen"]
            if not pane:
                self.wins, self.roots = f["wins"], f["roots"]
            elif tuple(screen) != (pane.w, pane.h):  # it has another size now, so it needs another place
                self.stale, me = True, viewer()
                await asyncio.sleep(0.1)
                continue
            else:
                self.panes[pane] = f["at"]
                size, screen = whole
                x, y = x + round(pane.x * size[0] / screen[0]), y + round(pane.y * size[0] / screen[0])
            self.sent += 1
            await self.ws.send_bytes(struct.pack("<IH8H", self.sent, self.cuts & 0xffff, x, y, *box, *size, *screen) + f["image"])

    def placed(self, d):
        """The agents' pointers, where their windows are in the picture. A pointer over the window of somebody else, which covers its
        own, would only look as if its clicks did nothing."""
        works = {(a["at_room"], a["root"]) for a in self.hub.agents.values() if a["root"]}
        for x in d["agents"]:
            a = self.hub.agents[x["name"]]
            mine = a["at_room"], a["root"]
            if self.panes:
                at = next(((p.x - at[0], p.y - at[1]) for p, at in self.panes.items() if (p.room, p.root) == mine), None)
                x |= {"at_room": at and d["room"], "box": None, "trail": [[n, u + at[0], v + at[1], hit] for n, u, v, hit in x["trail"]] if at else x["trail"]}
            elif self.wins and a["at_room"] == d["room"] and a["trail"]:
                _, u, v, _ = a["trail"][-1]
                top = next((self.roots.get(h) for h, (l, t, r, b) in self.wins.items() if l <= u < r and t <= v < b), None)
                if top != a["root"] and (d["room"], top) in works:
                    x |= {"at_room": None, "box": None}
        return d

    async def tell(self, **what):
        if not self.ws.closed:
            await self.ws.send_json(what)

    # ----- in -----
    async def hear(self, d):
        do = d.pop("do", "")
        fn = getattr(self, f"on_{do}", None)
        if not fn or self.away and do in LOCAL_ONLY:
            return
        try:
            await fn(**d)
        except SideError as e:
            await self.tell(error=str(e))
        except (TypeError, ValueError, KeyError) as e:
            await self.tell(error=f"{do}: {e}")

    async def on_got(self, seq):
        self.got = max(self.got, min(int(seq), self.sent))
        self.more.set()

    async def on_view(self, width=None, on=None, shape=None):
        self.width = max(160, min(int(width), 3840)) if width else self.width
        self.shape = tuple(max(1, min(int(n), 10000)) for n in shape[:2]) if shape and len(shape) > 1 else self.shape  # the room there is for the picture
        self.on = self.on if on is None else bool(on)

    async def on_room(self, room):
        if room in self.hub.rooms:
            self.room, self.picked, self.who = room, True, ""

    async def on_watch(self, name=""):
        """One agent's window only, or with no name whatever is being worked on."""
        self.who, self.picked = name if name in self.hub.agents else "", False

    async def on_close_room(self):
        if self.room in self.hub.rooms:
            self.hub.rooms.pop(self.room).close()
            self.picked, self.who = False, ""
            self.hub.note("person", "closed", room=self.room)

    async def on_pause(self, on):
        self.hub.paused = bool(on)
        self.hub.note("person", "paused" if on else "resumed")

    async def on_pause_agent(self, name, on):
        self.hub.agents[name]["paused"] = bool(on)

    async def on_stop_agent(self, name):
        await self.hub.fire(name)

    async def on_say(self, text, to=""):
        if to and to not in self.hub.agents:
            raise SideError("NO_AGENT", f"nobody here is called {to}")
        await self.hub.say("person", text, to)

    async def on_hire(self, text):
        await self.tell(hired=await self.hub.hire("person", text, room=self.room if self.room != DESKTOP else "main"))

    async def on_answer(self, id, yes):
        try:
            await self.hub.answer(id, bool(yes))
        except SideError:
            pass  # answered elsewhere a moment ago

    async def on_windows(self):
        items = await (await self.hub.room(DESKTOP)).call("windows")
        await self.tell(windows=[{"hwnd": x["hwnd"], "title": x["title"], "on": x["hwnd"] in self.hub.shared} for x in items if not x["ours"]])

    async def on_share(self, hwnd, on):
        (self.hub.shared.add if on else self.hub.shared.discard)(int(hwnd))
        self.hub.note("person", "shared" if on else "unshared", title=w.title(int(hwnd))[:80])

    async def on_brains(self):
        await self.tell(brains=self.hub.settings.public())

    async def on_brain(self, id, list=False, **d):
        """Choosing providers and keys happens only here, never through an agent's tools; keys and addresses only on this computer."""
        if self.away:
            if not self.hub.settings.ready(id):
                raise SideError("NOT_ALLOWED", "that one has to be set up on the computer itself")
            d = {k: v for k, v in d.items() if k in ("model", "effort")}
        self.hub.settings.change(id, d)
        await self.on_brains()
        if list or d.keys() & {"key", "base"}:
            self.listing = asyncio.create_task(self.models(id))  # can take seconds; the person keeps clicking meanwhile

    async def models(self, pid):
        got = {"id": pid, "models": [], "error": ""}
        try:
            got["models"] = await brains.models(self.hub.http(), self.hub.settings, pid)
        except SideError as e:
            got["error"] = str(e)
        await self.tell(models=got)

    async def on_input(self, kind, cut=None, **d):
        if cut not in (None, self.cuts & 0xffff) and "x" in d:
            return  # a click on a picture that has just been replaced by another
        d = {k: d[k] for k in ("x", "y", "x2", "y2", "text", "keys", "amount", "button", "again") if k in d}
        room = self.room
        if self.panes:
            if "x" in d:
                self.last = next((p[:2] for p in self.panes if p.x <= d["x"] < p.x + p.w and p.y <= d["y"] < p.y + p.h), None)
            pane = next((p for p in self.panes if p[:2] == self.last), None)
            if not pane:
                raise SideError("NO_WINDOW", "click a window in the picture first")
            room, (left, top) = pane.room, self.panes[pane]
            d |= {k: d[k] + (left - pane.x if k[0] == "x" else top - pane.y) for k in ("x", "y", "x2", "y2") if k in d} | {"win": pane.root}
        if not self.inputs.full():
            self.inputs.put_nowait((room, kind, d))

    async def do_inputs(self):
        """The person's clicks and keys on the picture, one after another."""
        while True:
            name, kind, d = await self.inputs.get()
            try:
                if name in self.hub.rooms:
                    await self.hub.rooms[name].call("person", timeout=5, kind=kind, only=self.hub.seeable(name), **d)
            except SideError as e:
                await self.tell(error=str(e))

    # ----- remote access, switched only from this computer -----
    async def on_remote(self, on, address="", get=False):
        r = self.hub.remote
        await (r.turn_on(address, get) if on else r.turn_off())

    async def on_code(self):
        self.hub.remote.new_code()

    async def on_sign_out(self, id):
        await self.hub.remote.sign_out(id)
