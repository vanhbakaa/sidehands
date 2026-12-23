"""Setting up the clients: ours goes in and out, everything else in their settings stays as it was."""
import json
import os
import shutil
import subprocess
import sys

import pytest


@pytest.fixture
def pc(tmp_path):
    for d in ("home/.cursor", "home/.claude", "roaming/Claude", "roaming/Code/User", "local"):
        (tmp_path / d).mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")}
    # a PATH without claude and codex: the real ones must never be touched from here
    env |= {"USERPROFILE": str(tmp_path / "home"), "APPDATA": str(tmp_path / "roaming"), "LOCALAPPDATA": str(tmp_path / "local"),
            "PATH": os.path.join(os.environ["SystemRoot"], "System32"), "SIDEHANDS_HOME": str(tmp_path / "sh"), "PYTHONIOENCODING": "utf-8"}
    assert not shutil.which("claude", path=env["PATH"]) and not shutil.which("codex", path=env["PATH"])
    env["PYTHONPATH"] = os.pathsep.join(p for p in sys.path if p)

    def run(*args, **kw):
        p = subprocess.run([sys.executable, "-m", "sidehands", *args], env=env, capture_output=True, text=True, encoding="utf-8", timeout=30, **kw)
        return p.returncode, p.stdout + p.stderr
    run.at = tmp_path
    return run


def test_in_and_out(pc):
    desktop, cursor = pc.at / "roaming/Claude/claude_desktop_config.json", pc.at / "home/.cursor/mcp.json"
    before = {"theme": "đêm", "mcpServers": {"other": {"command": "x"}}}
    desktop.write_text(json.dumps(before, ensure_ascii=False), "utf-8-sig")
    for _ in range(2):  # a second time changes nothing
        assert pc("install", "claude-desktop", "cursor", "vscode")[0] == 0
        now = json.loads(desktop.read_text("utf-8"))
        assert now["theme"] == "đêm" and now["mcpServers"]["other"] == {"command": "x"}
        assert now["mcpServers"]["sidehands"]["args"][-1] == "mcp"
        assert json.loads((pc.at / "roaming/Code/User/mcp.json").read_text("utf-8"))["servers"]["sidehands"]["type"] == "stdio"
    assert pc("uninstall", "claude-desktop", "cursor", "vscode")[0] == 0
    assert json.loads(desktop.read_text("utf-8")) == before
    assert json.loads(cursor.read_text("utf-8")) == {"mcpServers": {}}


def test_settings_with_comments_are_left_alone(pc):
    f = pc.at / "roaming/Code/User/mcp.json"
    f.write_text('{\n  // mine\n  "servers": {}\n}', "utf-8")
    code, said = pc("install", "vscode")
    assert code == 1 and "left alone" in said and "// mine" in f.read_text("utf-8")


def test_only_our_skills_are_touched(pc):
    skills = pc.at / "home/.claude/skills"
    (skills / "mine").mkdir(parents=True)
    code, said = pc("install", "claude-code")
    assert code == 1 and "claude mcp add --scope user sidehands -- " in said  # there is no claude on this PATH
    assert "$ARGUMENTS" in (skills / "sidehands/SKILL.md").read_text("utf-8")
    pc("uninstall", "claude-code")
    assert [d.name for d in skills.iterdir()] == ["mine"]
    (skills / "sidehands").mkdir()
    (skills / "sidehands/SKILL.md").write_text("somebody else's", "utf-8")
    assert "not from Sidehands" in pc("install", "claude-code")[1]
    pc("uninstall", "claude-code")
    assert (skills / "sidehands/SKILL.md").read_text("utf-8") == "somebody else's"


def test_a_client_that_is_not_there(pc):
    assert pc("install", "codex")[0] == 1
    assert "unknown client" in pc("install", "nope")[1]


def test_prompts(pc):
    def ask(client):
        lines = [{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": client}}}, {"id": 2, "method": "prompts/list"},
                 {"id": 3, "method": "prompts/get", "params": {"name": "sidehands", "arguments": {"task": "count to three"}}},
                 {"id": 4, "method": "prompts/get", "params": {"name": "nope"}}]
        out = pc("mcp", input="\n".join(map(json.dumps, lines)) + "\n")[1]
        return {m["id"]: m for m in map(json.loads, out.splitlines())}
    got = ask("claude-code")
    assert "prompts" in got[1]["result"]["capabilities"] and len(got[2]["result"]["prompts"]) == 6
    assert "count to three" in got[3]["result"]["messages"][0]["content"]["text"] and "error" in got[4]
    pc("install", "claude-code")  # as skills now, so not a second time as prompts
    assert ask("claude-code")[2]["result"]["prompts"] == [] and len(ask("cursor")[2]["result"]["prompts"]) == 6


@pytest.mark.skipif(sys.version_info < (3, 11), reason="needs python -P")
def test_clients_do_not_lock_the_exe(pc):
    """Windows cannot replace a program that runs, so an update would fail as long as a client is open."""
    pc("install", "cursor")
    ours = json.loads((pc.at / "home/.cursor/mcp.json").read_text("utf-8"))["mcpServers"]["sidehands"]
    assert os.path.basename(ours["command"]).lower() == "python.exe" and ours["args"] == ["-P", "-m", "sidehands", "mcp"]
