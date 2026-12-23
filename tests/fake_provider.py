"""A pretend provider on this computer that speaks both api shapes and plays a fixed script, so tests need no account."""
import asyncio
import json
import re
import threading

from aiohttp import web

SEEN = []      # every request body, in order
TROUBLE = []   # status codes to answer first


def last(body):
    """The newest thing the agent was told, as (kind, text, has_picture)."""
    ms = body["messages"]
    m = ms[-1]
    if m["role"] == "user" and isinstance(m["content"], list) and m["content"][0].get("text") == "(the picture)":
        return "result", ms[-2]["content"], m["content"][-1]["type"] == "image_url"
    if m["role"] == "tool":
        return "result", m["content"], False
    if isinstance(m["content"], str):
        return "user", m["content"], False
    b = m["content"][-1]
    if b["type"] == "tool_result":
        return "result", b["content"][0]["text"], any(x["type"] == "image" for x in b["content"])
    return "user", b["text"], False


def script(body):
    """Decides the next move: open the form, tick the box, report."""
    kind, text, pic = last(body)
    if kind == "user":
        if cmd := re.search(r"form at (.+)", text):
            return "", ("open", {"app": "powershell", "args": cmd[1], "room": "test"})
        return f"you said {text}", None
    if opened := re.match(r"w(\d+)", text):
        return "", ("act", {"target": f"w{opened[1]}", "steps": [{"do": "click", "x": 10, "y": 10}, {"do": "wait", "seconds": 0.1}]})
    return f"done, picture {pic}, {text[:60]}", None


async def answer(req):
    body = await req.json()
    SEEN.append(body)
    if TROUBLE:
        s = TROUBLE.pop(0)
        return web.json_response({"error": {"message": f"trouble {s} with key sk-secretsecret123, no image input"}}, status=s, headers={"retry-after": "0"})
    text, call = script(body)
    if req.path.endswith("/messages"):
        assert req.headers["x-api-key"] and req.headers["anthropic-version"]
        blocks = [{"type": "thinking", "thinking": "", "signature": "s"}, *([{"type": "text", "text": text}] if text else []),
                  *([{"type": "tool_use", "id": f"c{len(SEEN)}", "name": call[0], "input": call[1]}] if call else [])]
        return web.json_response({"content": blocks, "stop_reason": "tool_use" if call else "end_turn"})
    calls = [{"id": f"c{len(SEEN)}", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}] if call else None
    return web.json_response({"choices": [{"message": {"role": "assistant", "content": text or None, "tool_calls": calls}}]})


async def models(_):
    return web.json_response({"data": [{"id": "models/tiny"}, {"id": "big-embedding"}]})


def start():
    """Runs in the background; returns its address."""
    ready, port = threading.Event(), []

    async def run():
        app = web.Application(client_max_size=64 << 20)
        app.add_routes([web.post("/v1/chat/completions", answer), web.post("/v1/messages", answer), web.get("/v1/models", models)])
        r = web.AppRunner(app)
        await r.setup()
        s = web.TCPSite(r, "127.0.0.1", 0)
        await s.start()
        port.append(s._server.sockets[0].getsockname()[1])
        ready.set()
        await asyncio.Event().wait()
    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()
    ready.wait(10)
    return f"http://127.0.0.1:{port[0]}/v1"
