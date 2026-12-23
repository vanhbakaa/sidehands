"""Agents hired inside the hub: a pretend provider plays the model, everything else is real. Runs its own hub, so your settings stay as they are."""
import json
import os
import sys
import time

import pytest

import fake_provider as fake
from common import FORM, call, ensure_hub, ok, post, viewer


# Prints what the real one prints, and tells what it was given.
FAKE_CLAUDE = """
import json, os, sys, time
a = sys.argv[1:]; said = sys.stdin.buffer.read().decode()
if "sleep" in said: time.sleep(60)
bad = "break" in said
mcp = json.load(open(a[a.index("--mcp-config") + 1], encoding="utf-8"))["mcpServers"]["sidehands"]["env"]["SIDEHANDS_AGENT"]
print("a line that is not json"); print(json.dumps({"type": "system", "subtype": "init"}))
print(json.dumps({"type": "result", "is_error": bad, "result": "Not logged in" if bad else
    f"{mcp}|{'resumed' if '--resume' in a else 'new'}|{a[a.index('--model') + 1]}|{os.environ.get('CLAUDE_CODE_SESSION_ID')}|{said}"}))
"""


@pytest.fixture(scope="module", autouse=True)
def own_hub(tmp_path_factory):
    import sidehands.hub as hub
    home, m = tmp_path_factory.mktemp("home"), pytest.MonkeyPatch()
    (home / "bin").mkdir()
    (home / "bin" / "claude.cmd").write_text(f'@"{sys.executable}" "{home / "bin" / "claude.py"}" %*\n')
    (home / "bin" / "claude.py").write_text(FAKE_CLAUDE, "utf-8")
    for k, v in {"SIDEHANDS_HOME": str(home), "SIDEHANDS_PORT": "47991", "PATH": f"{home / 'bin'};{os.environ['PATH']}", "CLAUDE_CODE_SESSION_ID": "not yours"}.items():
        m.setenv(k, v)
    m.setattr(hub, "STATE", home / "hub.json")
    ensure_hub()
    yield home
    post("/stop", {}, 5)
    m.undo()


def setup(**more):
    return viewer({"do": "brain", "id": "custom", "base": fake.start(), "key": "sk-secretsecret123", "model": "tiny"} | more, want="models")["models"]


def answer(boss, seconds=40):
    return ok(boss, "team", do="read", seconds=seconds)["text"]


def test_nobody_can_be_hired_before_the_person_chose():
    assert "NOT_SET_UP" in call("Boss", "team", do="hire", text="hi")["error"]


def test_a_task_from_start_to_answer(own_hub):
    m = setup()
    assert m["error"] == "" and [x["id"] for x in m["models"]] == ["tiny"]
    saved = (own_hub / "brains.json").read_text()
    assert "secret" not in saved and json.loads(saved)["use"] == "custom"
    assert "secret" not in json.dumps(viewer({"do": "brains"}, want="brains"))

    ok("Boss", "team", do="hire", text=f"form at {FORM}", to="Helper")
    got = answer("Boss")
    assert "Helper: done, picture True" in got, got
    assert "Helper" in ok("Boss", "team", do="who")["text"]
    ok("Boss", "team", do="say", to="Helper", text="thanks")     # wakes it again, and it still knows who asked
    assert "Helper: you said Boss: thanks" in answer("Boss")
    assert len(fake.SEEN[-1]["messages"]) > 6, "the earlier conversation should still be there"
    assert "NAME_TAKEN" in call("Boss", "team", do="hire", text="x", to="Helper")["error"]


def test_trouble_with_the_provider():
    fake.TROUBLE[:] = [429, 503]                                  # busy: waits and goes on
    ok("Boss", "team", do="hire", text="hello", to="Patient")
    assert "Patient: you said Boss: hello" in answer("Boss")
    fake.TROUBLE[:] = [401]                                       # refused: says so, without the key
    ok("Boss", "team", do="hire", text="hello", to="Refused")
    got = answer("Boss")
    assert "refused the key" in got and "secret" not in got, got


def test_stop_and_pause():
    ok("Boss", "team", do="hire", text="hello", to="Quick")
    answer("Boss")
    viewer({"do": "pause", "on": True})
    ok("Boss", "team", do="hire", text="hello", to="Waiting")
    time.sleep(0.6)
    assert "Waiting" not in answer("Boss", 1)                     # paused agents wait instead of failing
    viewer({"do": "pause", "on": False})
    assert "Waiting: you said" in answer("Boss")
    viewer({"do": "pause", "on": True})
    ok("Boss", "team", do="hire", text="hello", to="Gone")
    ok("Boss", "team", do="stop", to="Gone")
    viewer({"do": "pause", "on": False})
    assert "Gone" not in answer("Boss", 1)
    assert "stopped" in ok("Boss", "team", do="who")["text"]


def test_an_installed_claude():
    viewer({"do": "brain", "id": "claude", "model": "haiku"}, want="brains")
    ok("Boss", "team", do="hire", text="xin chào", to="Cli")
    assert "Cli|new|haiku|None|Boss: xin chào" in answer("Boss")
    ok("Boss", "team", do="say", text="again", to="Cli")
    assert "Cli|resumed|haiku|None|Boss: again" in answer("Boss")
    ok("Boss", "team", do="hire", text="break", to="Cli 2")
    assert "could not go on: Not logged in" in answer("Boss")
    ok("Boss", "team", do="hire", text="sleep", to="Cli 3")
    time.sleep(1)
    t = time.time()
    ok("Boss", "team", do="stop", to="Cli 3")
    assert time.time() - t < 1 and "Cli 3 in room main: stopped" in ok("Boss", "team", do="who")["text"]


def test_the_anthropic_shape_and_a_model_without_eyes():
    from sidehands import brains
    import aiohttp
    import asyncio
    base = fake.start()

    class Hub:                                                    # just enough hub for one brain
        async def resumed(self, _):
            pass

        def http(self):
            return self.session

        async def call(self, _, tool, args):
            return {"text": "w5 opened" if tool == "open" else "fine", "image": "aGk=" if tool == "act" else None}

    async def go(kind, trouble):
        h = Hub()
        async with aiohttp.ClientSession() as h.session:
            fake.TROUBLE[:] = []
            b = brains.ApiBrain(h, {"name": "A"}, {"kind": kind, "model": "m", "effort": "low", "base": base, "key": "k"}, [
                {"name": "open", "description": "", "inputSchema": {"type": "object"}}])
            real = b.ask

            async def ask():                                      # the provider refuses the first request that has a picture
                if trouble and b.chat.pictures() and not b.blind:
                    fake.TROUBLE[:] = [400]
                return await real()
            b.ask = ask
            return await b.turn("form at x")

    n = len(fake.SEEN)
    assert asyncio.run(go("anthropic", False)) == "done, picture True, fine"
    body = fake.SEEN[-1]
    assert body["output_config"] == {"effort": "low"} and body["messages"][1]["content"][0]["type"] == "thinking"
    assert sum("cache_control" in b for m in body["messages"] for b in m["content"]) == 1
    assert len(fake.SEEN) - n == 3
    assert asyncio.run(go("openai", True)) == "done, picture False, fine"
