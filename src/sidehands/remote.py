"""Remote access: the viewer at an address on the internet, for the person's own phone or another computer.

Off until the person turns it on from this computer. The tunnel ends at a second, smaller server that knows only the pages, the
pairing and the live socket, so the agents' side of the hub cannot be reached through it. A device gets in with a one-time code
that is shown only on this computer; after that it holds a random key, of which the hub keeps just the hash, until it is signed
out or remote access ends."""
import asyncio
import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientTimeout, web

from . import viewer
from . import win32 as w
from .brains import child_env
from .errors import SideError
from .paths import HOME, PORT

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_LIFE, TRIES = 600, 5
COOKIE = "__Host-sidehands"  # browsers take this name only over https, for exactly this host
RELEASE = "https://api.github.com/repos/cloudflare/cloudflared/releases/latest"
NAMES = "kevin.ns.cloudflare.com"  # one of the two name servers that decide about trycloudflare.com
KINDS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"), ("Macintosh", "Mac"), ("Linux", "Linux"))


def find_cloudflared():
    places = [shutil.which("cloudflared"), HOME / "bin" / "cloudflared.exe",
              *(os.path.join(os.environ.get(v, ""), "cloudflared", "cloudflared.exe") for v in ("ProgramFiles", "ProgramFiles(x86)"))]
    return next((str(p) for p in places if p and os.path.isfile(p)), None)


async def get_cloudflared(http):
    """The official build, checked against the hash GitHub publishes for it."""
    try:
        async with http.get(RELEASE, timeout=ClientTimeout(total=30)) as r:
            assets = (await r.json())["assets"]
        a = next(x for x in assets if x["name"] == "cloudflared-windows-amd64.exe")
        good = a["digest"].removeprefix("sha256:")
        async with http.get(a["browser_download_url"], timeout=ClientTimeout(total=900)) as r:
            r.raise_for_status()
            data = await r.read()
    except (ClientError, asyncio.TimeoutError, KeyError, StopIteration, AttributeError, ValueError):
        raise SideError("NO_DOWNLOAD", "cloudflared could not be downloaded; check the internet connection") from None
    if hashlib.sha256(data).hexdigest() != good:
        raise SideError("NO_DOWNLOAD", "the downloaded cloudflared does not match its published hash, so it was thrown away")
    path = HOME / "bin" / "cloudflared.exe"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


async def in_dns(host):
    """Waits until a new address can be found, some seconds after Cloudflare names it. Asks at the source: a resolver asked too early
    would keep telling everybody behind it, the person's phone too, that there is no such address."""
    ask = secrets.token_bytes(2) + b"\0\0\0\1\0\0\0\0\0\0" + b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\0\0\1\0\1"

    def found():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1)
            s.sendto(ask, (NAMES, 53))
            return s.recv(512)[6:8] != b"\0\0"
    end = time.time() + 25  # where such questions are blocked, this is long enough for the address to be there
    while time.time() < end:
        try:
            if await asyncio.to_thread(found):
                return
        except OSError:
            pass
        await asyncio.sleep(0.5)


class Remote:
    def __init__(self, hub):
        self.hub, self.state, self.error, self.missing = hub, "off", "", False
        self.host, self.code, self.devices = "", None, {}  # devices: hash of the key -> who holds it
        self.runner = self.job = self.starting = None

    def public(self):
        """For pages on this computer only: whoever sees the code can let a device in."""
        c = self.code if self.code and self.code["until"] > time.time() else None
        return {"state": self.state, "error": self.error, "missing": self.missing, "url": self.host and f"https://{self.host}",
                "code": c and {k: c[k] for k in ("text", "until", "link", "qr")},
                "devices": [{k: d[k] for k in ("id", "name", "since")} | {"here": bool(d["sockets"])} for d in self.devices.values()]}

    # ----- on and off -----
    async def turn_on(self, address="", get=False):
        """address: the person's own https address that already leads to port PORT + 1 here. Without one, Cloudflare gives us a random one."""
        if self.state != "off":
            return
        u = urlsplit(address.strip())
        if address and (u.scheme != "https" or not u.netloc or u.path.strip("/") or u.query or "@" in u.netloc):
            raise SideError("BAD_ARGS", "the address has to look like https://computer.example.com")
        self.state, self.error = "starting", ""
        self.starting = asyncio.create_task(self.start(u.netloc.lower(), get))

    async def start(self, own, get):
        try:
            exe = own or find_cloudflared()
            self.missing = not exe
            if not exe:
                if not get:
                    self.state = "off"
                    return
                self.state = "getting"
                exe = await get_cloudflared(self.hub.http())
                self.missing, self.state = False, "starting"
            port = await self.serve(PORT + 1 if own else 0)
            self.host = own or await self.dig(exe, port)
            w.kernel32.SetThreadExecutionState(0x80000001)  # the computer stays awake; the screen may still turn off
            self.state = "on"
            self.new_code()
            self.hub.note("person", "remote_on")
        except SideError as e:
            await self.turn_off(str(e))
        except Exception as e:  # noqa: BLE001 - the person needs to see the reason
            await self.turn_off(f"{type(e).__name__}: {e}")

    async def serve(self, port):
        app = web.Application(middlewares=[self.guard], client_max_size=4096)
        app.add_routes([*viewer.pages("/"), web.get("/pair", viewer.file("pair.html")), web.post("/pair", self.pair), web.get("/live", self.live)])
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            raise SideError("PORT_TAKEN", f"port {port} is used by another program") from None
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await self.runner.setup()
        await web.SockSite(self.runner, s).start()
        return s.getsockname()[1]

    async def dig(self, exe, port):
        """Runs cloudflared and returns the address it got. Its own configuration, if the person has one, is left out of this."""
        blank = HOME / "tunnel.yml"
        blank.write_text("no-autoupdate: true\n")
        env = {k: v for k, v in child_env().items() if not k.upper().startswith("TUNNEL_")}
        p = await asyncio.create_subprocess_exec(exe, "tunnel", "--config", str(blank), "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
                                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env, creationflags=0x08000000)
        self.job = w.kill_on_close_job()
        w.adopt(self.job, p.pid)
        host, last, ready = "", "", asyncio.Event()

        async def listen():
            nonlocal host, last
            while line := (await p.stderr.readline()).decode(errors="replace"):
                if m := re.search(r"https://((?!api\.)[a-z0-9-]+\.trycloudflare\.com)", line):
                    host = m[1]
                if " ERR " in line:
                    last = line.split(" ERR ", 1)[1].strip()[:200]
                if host and "Registered tunnel connection" in line:
                    ready.set()
            if ready.is_set() and self.state == "on":
                asyncio.create_task(self.turn_off(f"the tunnel ended. {last}"))
            ready.set()
        self.listening = asyncio.create_task(listen())
        try:
            await asyncio.wait_for(ready.wait(), 45)
        except asyncio.TimeoutError:
            pass
        if not host or p.returncode is not None or not ready.is_set():
            raise SideError("NO_TUNNEL", f"Cloudflare gave no address. {last}".strip())
        await in_dns(host)
        return host

    async def turn_off(self, error=""):
        if self.starting and self.starting is not asyncio.current_task():
            self.starting.cancel()
        was, self.state, self.error, self.host, self.code, self.starting = self.state, "off", error, "", None, None
        await asyncio.gather(*(self.sign_out(d["id"]) for d in list(self.devices.values())))
        if self.job:
            w.kernel32.CloseHandle(self.job)
        if self.runner:
            await self.runner.cleanup()
        self.job = self.runner = None
        w.kernel32.SetThreadExecutionState(0x80000000)
        if was == "on":
            self.hub.note("person", "remote_off")

    # ----- who gets in -----
    def new_code(self):
        if self.state != "on":
            return
        import segno
        text = "".join(secrets.choice(ALPHABET) for _ in range(10))
        link = f"https://{self.host}/pair#{text}"  # after the #, so it is never sent to anybody on the way
        self.code = {"text": f"{text[:5]}-{text[5:]}", "until": time.time() + CODE_LIFE, "tries": 0, "link": link,
                     "qr": segno.make(link, error="m").svg_data_uri(scale=4, border=2, dark="#000", light="#fff")}

    async def sign_out(self, i):
        for k, d in list(self.devices.items()):
            if d["id"] == i:
                del self.devices[k]
                for ws in list(d["sockets"]):
                    await ws.close(code=4001)

    def device(self, req):
        return self.devices.get(hashlib.sha256(req.cookies.get(COOKIE, "").encode()).hexdigest())

    @web.middleware
    async def guard(self, req, handler):
        if not self.host or req.host.lower() != self.host:
            raise web.HTTPForbidden()
        if req.path in ("/live", "/pair") and (req.path == "/live" or req.method == "POST") and req.headers.get("Origin", "").lower() != f"https://{self.host}":
            raise web.HTTPForbidden()  # another website in the same browser
        if req.path in ("/", "/live") and not self.device(req):
            raise web.HTTPForbidden() if req.path == "/live" else web.HTTPFound("/pair")
        return await handler(req)

    async def pair(self, req):
        try:
            given = re.sub(r"[^0-9A-Z]", "", str((await req.json())["code"]).upper())
        except (ValueError, KeyError, TypeError):
            raise web.HTTPBadRequest() from None
        c = self.code
        if not c or c["until"] < time.time():
            return web.json_response({"error": "expired"}, status=403)
        if not secrets.compare_digest(given, c["text"].replace("-", "")):
            c["tries"] += 1
            if c["tries"] >= TRIES:
                self.code = None
            return web.json_response({"error": "wrong"}, status=403)
        self.code, key, agent = None, secrets.token_urlsafe(32), req.headers.get("User-Agent", "")
        name = next((n for k, n in KINDS if k in agent), "Browser")
        self.devices[hashlib.sha256(key.encode()).hexdigest()] = {"id": secrets.token_hex(4), "name": name, "since": round(time.time()), "sockets": set()}
        self.hub.note("person", "paired", name=name)
        res = web.json_response({"text": "ok"})
        res.set_cookie(COOKIE, key, max_age=30 * 86400, secure=True, httponly=True, samesite="Lax", path="/")
        return res

    async def live(self, req):
        d = self.device(req)
        return await viewer.socket(req, self.hub, d)
