"""The page the person watches, on this computer and from far away: the live picture, their own clicks in it, and who gets in.
Runs its own hub. Remote access is tried at an own address, so nothing goes out to the internet."""
import asyncio
import io
import json
import struct
import time

import aiohttp
import pytest
from PIL import Image

from common import ensure_hub, form, ok, post, ref, state

AWAY, SITE = "https://computer.example.com", {"Host": "computer.example.com", "Origin": "https://computer.example.com"}


@pytest.fixture(scope="module", autouse=True)
def own_hub(tmp_path_factory):
    import sidehands.hub as hub
    home = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as m:
        m.setenv("SIDEHANDS_HOME", str(home))
        m.setenv("SIDEHANDS_PORT", "47995")
        m.setattr(hub, "STATE", home / "hub.json")
        ensure_hub()
        yield
        post("/stop", {}, 5)


def run(go):
    async def main():
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as c:
            return await go(c)
    return asyncio.run(asyncio.wait_for(main(), 40))


def here(c):
    return c.ws_connect(f"http://127.0.0.1:{state()['port']}/live", headers={"X-Sidehands-Token": state()["token"]})


async def picture(ws, seconds=8):
    """The next part of the live picture, confirmed the way the page does it. None when nothing comes."""
    end = time.time() + seconds
    while (left := end - time.time()) > 0:
        try:
            m = await ws.receive(left)
        except asyncio.TimeoutError:
            return None
        if m.type == aiohttp.WSMsgType.BINARY:
            seq, cut, x, y, w, h, *sizes = struct.unpack_from("<IH8H", m.data)
            await ws.send_json({"do": "got", "seq": seq})
            return cut, (x, y, w, h), sizes, Image.open(io.BytesIO(m.data[22:]))
    return None


async def word(ws, key, seconds=8):
    async def look():
        async for m in ws:
            if m.type == aiohttp.WSMsgType.TEXT and key in (d := json.loads(m.data)):
                return d[key]
    return await asyncio.wait_for(look(), seconds)


async def title(who, target, part, seconds=5):
    end, t = time.time() + seconds, ""
    while time.time() < end:
        t = (await asyncio.to_thread(ok, who, "look", target=target, image=False, elements=False))["text"]
        if part in t:
            return t
        await asyncio.sleep(0.1)
    raise AssertionError(f"{part!r} is not in {t[:300]!r}")


def test_live_picture_and_the_persons_own_clicks():
    f, _ = form("Eve", 300, "main")
    t = ok("Eve", "look", target=f, image=False)["text"]

    async def go(c):
        async with here(c) as ws:
            await ws.send_json({"do": "view", "width": 960})
            tw = 0
            while tw != 960:  # one in the usual width may already be on its way
                cut, box, (tw, th, W, H), im = await picture(ws)
            assert box == (0, 0, tw, th) and im.size == (tw, th), "the first one is the whole picture"
            end = time.time() + 2
            while time.time() < end:  # it settles; only the cursor of the console behind the form keeps blinking
                await picture(ws, 0.5)
            await asyncio.to_thread(ok, "Eve", "act", target=f, image=False, steps=[{"do": "click", "ref": ref(t, "Agree")}])
            px, py = (300 + 40) * tw // W, (60 + 31 + 120) * th // H  # the box to tick
            for _ in range(20):
                _, (x, y, w, h), _, im = await picture(ws)
                assert im.size == (w, h) and w * h < tw * th / 2 and x + w <= tw and y + h <= th, "only the part that changed"
                if x <= px < x + w and y <= py < y + h:
                    break
            else:
                raise AssertionError("the tick did not reach the picture")
            # A person double-clicks: two presses, the second one marked. Then they type. Screen coordinates; the form stands at 300, 60.
            spot = {"do": "input", "kind": "click", "x": 300 + 230, "y": 60 + 110}
            await ws.send_json(spot)
            await ws.send_json({**spot, "again": True})
            await title("Eve", f, "panel=2")
            await ws.send_json({"do": "input", "kind": "click", "x": 300 + 100, "y": 60 + 60})
            await ws.send_json({"do": "input", "kind": "type", "text": "bằng tay"})
            assert "panel=2" in await title("Eve", f, "text=bằng tay")
    run(go)


def test_agents_in_different_windows_stand_side_by_side():
    """The windows cover each other. In the picture each gets a place of its own; they themselves stay as they are."""
    fs = {"Eve": form("Eve", 300, "main")[0]}

    async def tick(who, *new):
        if new:
            fs[who], _ = await asyncio.to_thread(form, who, *new)
        t = await asyncio.to_thread(ok, who, "look", target=fs[who], image=False)
        await asyncio.to_thread(ok, who, "act", target=fs[who], image=False, steps=[{"do": "click", "ref": ref(t["text"], "Agree")}])

    async def go(c):
        async with here(c) as ws:
            cut = film = screen = None

            async def until(good, seconds=8):
                """Reads on until picture and pointers belong together and are as wanted; gives the places of the pointers."""
                nonlocal cut, film, screen
                end, st = time.time() + seconds, None
                while time.time() < end:
                    m = await ws.receive(end - time.time())
                    if m.type == aiohttp.WSMsgType.BINARY:
                        seq, n, x, y, _, _, tw, th, *now = struct.unpack_from("<IH8H", m.data)
                        await ws.send_json({"do": "got", "seq": seq})
                        if n != cut or film.size != (tw, th):
                            cut, film, screen = n, Image.new("RGB", (tw, th)), tuple(now)
                        film.paste(Image.open(io.BytesIO(m.data[22:])), (x, y))
                    elif m.type == aiohttp.WSMsgType.TEXT and "agents" in (d := json.loads(m.data)):
                        st = d
                    if st and st["cut"] == cut:
                        spots = {a["name"]: tuple(a["trail"][-1][1:3]) for a in st["agents"] if a["at_room"] == st["room"] and a["trail"]}
                        if spots.keys() == good and all(teal(p) for p in spots.values()):
                            return spots
                raise AssertionError(f"wanted {good}, got {st}")

            def panel(spot):  # where the coloured panel is, seen from the box that the agents tick
                return spot[0] + 100, spot[1] - 42

            def teal(spot):
                x, y = panel(spot)
                r, g, b = film.getpixel((x * film.width // screen[0], y * film.height // screen[1]))
                return r < 40 and 100 < g < 156 and 100 < b < 156

            async def press(spot, **more):
                x, y = panel(spot)
                await ws.send_json({"do": "input", "kind": "click", "x": x, "y": y, "cut": cut, **more})

            await ws.send_json({"do": "view", "width": 1000, "shape": [1600, 900]})
            await tick("Eve")
            one, whole = await until({"Eve"}), screen
            await tick("Bob", 340, "main")
            two = await until({"Eve", "Bob"})
            assert 2 * 480 < screen[0] < 2 * 520 + 40 and 380 < screen[1] <= 420, "both windows as big as they are, next to each other"
            assert abs(two["Eve"][0] - two["Bob"][0]) > 500 and two["Eve"][1] == two["Bob"][1]

            # What the person clicks and types reaches the window they see there, also the one that is covered.
            await press(two["Eve"], cut=cut - 1)  # on a picture that has gone since
            await press(two["Bob"])
            await ws.send_json({"do": "input", "kind": "type", "text": "x"})
            await title("Bob", fs["Bob"], "panel=1")
            await press(two["Eve"])
            await press(two["Eve"])
            await title("Eve", fs["Eve"], "panel=2")
            assert "panel=1" in await title("Bob", fs["Bob"], "panel=")

            await tick("Cid", 380, "side")
            await until({"Eve", "Bob", "Cid"})  # also one that works in another room
            for n in ("Cid", "Bob"):
                await asyncio.to_thread(ok, n, "close", target=fs[n])
            assert await until({"Eve"}) == one and screen == whole, "nothing was moved"
    run(go)


def test_the_person_picks_one_agent_and_goes_back_to_all():
    """Amy and Ben work on top of each other in one room; what is left open when they are gone can still be closed."""
    fs = {n: form(n, x, "pick")[0] for n, x in (("Amy", 300), ("Ben", 340))}

    async def go(c):
        async with here(c) as ws:
            async def until(good, seconds=12):
                end, d = time.time() + seconds, None
                while time.time() < end:
                    try:
                        m = await ws.receive(end - time.time())
                    except asyncio.TimeoutError:
                        break
                    if m.type == aiohttp.WSMsgType.BINARY:
                        seq, n, *_, W, H = struct.unpack_from("<IH8H", m.data)
                        size[n] = W, H
                        await ws.send_json({"do": "got", "seq": seq})
                    elif m.type == aiohttp.WSMsgType.TEXT and "agents" in (new := json.loads(m.data)):
                        d = new
                    if d and good(d, size.get(d["cut"])):
                        return d
                raise AssertionError(f"last: {d and {k: d[k] for k in ('watch', 'picked', 'left', 'room', 'rooms', 'empty')}} {size}")

            def there(d):
                return {a["name"] for a in d["agents"] if a["name"] in fs and a["at_room"] == d["room"] and a["trail"]}
            size = {}
            for n, f in fs.items():
                t = await asyncio.to_thread(ok, n, "look", target=f, image=False)
                await asyncio.to_thread(ok, n, "act", target=f, image=False, steps=[{"do": "click", "ref": ref(t["text"], "Agree")}])
            await ws.send_json({"do": "view", "width": 1000, "shape": [1600, 900]})
            d = await until(lambda d, s: s and there(d) == {"Amy", "Ben"})
            assert not d["watch"] and {a["name"]: a["open"] for a in d["agents"] if a["name"] in fs} == {"Amy": "pick", "Ben": "pick"}

            await ws.send_json({"do": "watch", "name": "Amy"})
            await until(lambda d, s: d["watch"] == "Amy" and there(d) == {"Amy"} and s and s[0] < 600)  # only that window, though Ben's covers it
            await ws.send_json({"do": "watch"})
            await until(lambda d, s: not d["watch"] and there(d) == {"Amy", "Ben"} and s and s[0] > 900)

            await ws.send_json({"do": "watch", "name": "Ben"})
            await until(lambda d, s: d["watch"] == "Ben" and there(d) == {"Ben"} and s and s[0] < 600)
            await asyncio.to_thread(ok, "Ben", "close", target=fs["Ben"])
            d = await until(lambda d, s: d["watch"] == "Ben" and d["empty"])
            assert not next(a for a in d["agents"] if a["name"] == "Ben")["open"]

            await ws.send_json({"do": "watch", "name": "nobody"})
            await until(lambda d, s: not d["watch"] and not d["empty"])
            await asyncio.to_thread(form, "Amy", 300, "next")
            await until(lambda d, s: d["left"] == ["pick"])  # Amy moved on, and nobody works in the window that stayed open there
            await ws.send_json({"do": "room", "room": "pick"})
            await until(lambda d, s: d["picked"] and d["room"] == "pick" and not d["empty"])
            await ws.send_json({"do": "close_room"})
            await until(lambda d, s: "pick" not in d["rooms"] and "pick" not in d["left"] and not d["picked"])
    run(go)


def test_from_far_away():
    async def go(c):
        far = f"http://127.0.0.1:{state()['port'] + 1}"

        async def ask(method, path, **k):
            k["headers"] = SITE | k.pop("headers", {})
            async with c.request(method, far + path, allow_redirects=False, **k) as r:
                return r.status, r

        async def pair(code):
            s, r = await ask("POST", "/pair", json={"code": code}, headers={"User-Agent": "an iPhone"})
            return s, r.cookies["__Host-sidehands"] if s == 200 else None

        async with here(c) as ws:
            await ws.send_json({"do": "remote", "on": True, "address": "http://computer.example.com"})
            assert "https://" in await word(ws, "error"), "plain http would show everything to everybody on the way"
            await ws.send_json({"do": "remote", "on": True, "address": AWAY})
            while (r := await word(ws, "remote"))["state"] != "on":
                assert not r["error"], r["error"]
            code = r["code"]["text"]
            assert r["code"]["link"] == f"{AWAY}/pair#{code.replace('-', '')}" and r["url"] == AWAY

            # Without a key there is only the pairing page, and none of the agents' side at all.
            s, r = await ask("GET", "/")
            assert (s, r.headers["Location"]) == (302, "/pair")
            s, r = await ask("GET", "/pair")
            assert s == 200 and "script-src 'self'" in r.headers["Content-Security-Policy"]
            assert (await ask("GET", "/live"))[0] == 403
            for how, path in (("POST", "/rpc"), ("POST", "/remote"), ("GET", "/asks"), ("POST", "/answer"), ("POST", "/stop"), ("GET", "/ext"), ("GET", "/ping")):
                assert (await ask(how, path))[0] == 404, path
            assert (await ask("GET", "/pair", headers={"Host": "127.0.0.1"}))[0] == 403  # a name that was pointed at this computer
            assert (await ask("POST", "/pair", json={"code": code}, headers={"Origin": "https://evil.example"}))[0] == 403

            # Five wrong codes end the right one too.
            for _ in range(5):
                assert (await pair("AAAAA-AAAAA"))[0] == 403
            assert (await pair(code))[0] == 403
            new = (await asyncio.to_thread(post, "/remote", {"code": True}))["code"]["text"]
            s, key = await pair(new.lower())
            assert s == 200 and key["secure"] and key["httponly"]
            assert (await pair(new))[0] == 403, "a code works once"

            mine = {"Cookie": f"__Host-sidehands={key.value}"}
            assert (await ask("GET", "/", headers=mine))[0] == 200
            assert (await ask("GET", "/live", headers=mine | {"Origin": "https://evil.example"}))[0] == 403
            async with c.ws_connect(f"{far}/live", headers=SITE | mine) as phone:
                assert await word(phone, "away") is True
                await phone.send_json({"do": "brains"})
                assert await word(phone, "brains")
                # What decides who gets in, and where keys and orders go, stays on the computer itself.
                for m in ({"do": "code"}, {"do": "remote", "on": False}, {"do": "sign_out", "id": "x"}):
                    await phone.send_json(m)
                await phone.send_json({"do": "brain", "id": "custom", "base": "https://evil.example/v1", "key": "k"})
                assert "on the computer itself" in await word(phone, "error")
                s = await asyncio.to_thread(post, "/remote", {})
                assert (s["state"], s["code"]) == ("on", None)
                [d] = s["devices"]
                assert (d["name"], d["here"]) == ("iPhone", True)
                await ws.send_json({"do": "sign_out", "id": d["id"]})
                while not phone.closed:
                    await phone.receive(5)
                assert phone.close_code == 4001
            assert (await ask("GET", "/live", headers=mine))[0] == 403
            assert (await asyncio.to_thread(post, "/remote", {"on": False}))["state"] == "off"
            with pytest.raises(aiohttp.ClientConnectorError):
                await ask("GET", "/pair")
    run(go)
