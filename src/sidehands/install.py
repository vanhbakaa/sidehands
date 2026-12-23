"""sidehands install, sidehands uninstall: the MCP server and the slash commands, in every client found on this PC."""
import glob
import json
import os
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

from . import commands

MARK = "<!-- written by: sidehands install -->"  # only folders with this line in them are replaced or removed


class Skip(Exception):
    """This client could not be set up. The text says what to do instead."""


def exe():
    for d in (Path(sys.executable).parent, sysconfig.get_path("scripts"), sysconfig.get_path("scripts", "nt_user")):
        if (exe := Path(d, "sidehands.exe")).is_file():
            return str(exe)


def program():
    """How a client starts this copy of Sidehands. A full path, because apps with a window often have another PATH than the shell.
    Not sidehands.exe: Windows locks it while a client runs it, and then no update can replace it."""
    if sys.version_info >= (3, 11):
        return [sys.executable, "-P", "-m", "sidehands"]  # -P: no modules from the folder that the client happens to be in
    return [exe()] if exe() else [sys.executable, "-m", "sidehands"]


def in_shell():
    """The same for a shell. Forward slashes work in PowerShell, cmd programs and Git Bash alike."""
    found = shutil.which("sidehands")
    if found and exe() and Path(found) == Path(exe()):
        return "sidehands"
    line = " ".join(f'"{c}"' if " " in c else c for c in (c.replace("\\", "/") for c in program()))
    return f"& {line}" if line[0] == '"' else line


def run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=60)
    return p.returncode, (p.stderr.strip() or p.stdout.strip())


def skills(folder, on, args):
    for name, (arg, what, unasked, _) in commands.COMMANDS.items():
        d = folder / name
        if d.exists() and not ((d / "SKILL.md").is_file() and MARK in (d / "SKILL.md").read_text("utf-8", "replace")):
            if on:
                raise Skip(f"{d} already exists and is not from Sidehands. Move it, then run this again")
            continue
        if d.exists():
            shutil.rmtree(d)
        if on:
            head = [f"name: {name}", f"description: {json.dumps(what)}"]
            head += [f'argument-hint: "[{arg}]"'] if arg else []
            head += [] if unasked else ["disable-model-invocation: true"]
            (d / "agents").mkdir(parents=True)
            body = commands.text(name, in_shell(), args)
            (d / "SKILL.md").write_text("\n".join(["---", *head, "---", MARK, "", body, ""]), "utf-8")
            if not unasked:  # the same setting for Codex
                (d / "agents" / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n", "utf-8")
    return True


def command_line(name, home, scope, args):
    """Claude Code and Codex: their own command line changes their settings, so a running session does not write over it."""
    def do(on):
        exe = shutil.which(name)
        if not exe and not home().is_dir():
            return None
        skills(home() / "skills", on, args)
        if not exe:
            raise Skip(f"slash commands are done, but the `{name}` command was not found. Run: {name} mcp "
                       + (f"add {' '.join(scope)} sidehands -- {subprocess.list2cmdline(program())} mcp" if on else "remove sidehands").replace("  ", " "))
        run(exe, "mcp", "remove", *scope, "sidehands")  # adding a second time is an error
        if on:
            code, said = run(exe, "mcp", "add", *scope, "sidehands", "--", *program(), "mcp")
            if code:
                raise Skip(said)
        return True
    return do


def settings(files, key, extra):
    """Clients that keep their servers in a JSON file."""
    def do(on):
        found = [f for f in files() if f.parent.is_dir()]
        for f in found:
            entry = {**extra, "command": program()[0], "args": [*program()[1:], "mcp"]}
            old = f.read_text("utf-8-sig") if f.is_file() else ""
            try:
                all_ = json.loads(old) if old.strip() else {}
                servers = all_.setdefault(key, {})
                servers.pop("sidehands", None)
            except (ValueError, AttributeError, TypeError):  # comments, for example: writing it back would lose them
                raise Skip(f"{f} is not plain JSON, so it was left alone. " + (f"Add this under \"{key}\": " + json.dumps({"sidehands": entry})
                                                                               if on else f'Remove "sidehands" under "{key}"')) from None
            if on:
                servers["sidehands"] = entry
            elif not old:
                continue
            new = f.with_name(f.name + ".sidehands-new")
            new.write_text(json.dumps(all_, indent=2, ensure_ascii=False) + "\n", "utf-8")
            os.replace(new, f)
        return bool(found) or None
    return do


def env(name, *rest):
    return Path(os.environ.get(name) or Path.home(), *rest)


def claude_home():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


CLIENTS = {
    "claude-code": ("Claude Code", "/sidehands", command_line("claude", claude_home, ["--scope", "user"], "$ARGUMENTS")),
    "codex": ("Codex", "$sidehands", command_line("codex", codex_home, [], "what I wrote after the command")),
    "claude-desktop": ("Claude Desktop", "", settings(lambda: [env("APPDATA", "Claude", "claude_desktop_config.json"), *(  # the second one: from the Store
        Path(d, "claude_desktop_config.json") for d in glob.glob(str(env("LOCALAPPDATA", "Packages", "Claude_*", "LocalCache", "Roaming", "Claude"))))], "mcpServers", {})),
    "cursor": ("Cursor", "", settings(lambda: [Path.home() / ".cursor" / "mcp.json"], "mcpServers", {})),
    "vscode": ("VS Code", "/mcp.sidehands.sidehands", settings(lambda: [env("APPDATA", "Code", "User", "mcp.json")], "servers", {"type": "stdio"})),
}


def has_skills(client):
    """Claude Code shows prompts as commands too. With the skills in place they would all be there twice."""
    return client == "claude-code" and (claude_home() / "skills" / "sidehands" / "SKILL.md").is_file()


def main(on, wanted):
    if on and "\\uv\\cache\\" in sys.prefix.lower():
        raise SystemExit("uvx runs a temporary copy. Install it first: uv tool install git+https://github.com/vanhbakaa/sidehands")
    if unknown := [w for w in wanted if w not in CLIENTS]:
        raise SystemExit(f"unknown client: {', '.join(unknown)}. Known: {', '.join(CLIENTS)}")
    done = failed = 0
    for key in wanted or CLIENTS:
        name, slash, do = CLIENTS[key]
        try:
            if do(on):
                done += 1
                print(f"{name}: {'added' if on else 'removed'}" + (f". Try {slash}" if on and slash else ""))
            elif wanted:
                failed += 1
                print(f"{name}: not found on this PC")
        except (Skip, OSError, subprocess.SubprocessError) as e:
            failed += 1
            print(f"{name}: {e}")
    if on and done:
        print("Restart the apps above to load it.")
    elif on and not failed:
        print("No supported client found. Add this to your client's MCP settings:\n"
              + json.dumps({"mcpServers": {"sidehands": {"command": program()[0], "args": [*program()[1:], "mcp"]}}}, indent=2))
    raise SystemExit(bool(failed))
