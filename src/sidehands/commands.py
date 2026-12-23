"""The slash commands. Clients with skills get them as files (install.py), the others as MCP prompts."""

# name: (argument, what it does, the agent may use it unasked, what the agent is told)
COMMANDS = {
    "sidehands": ("task", "Do a task in Windows apps or web pages in the background, without taking the mouse, keyboard or focus", True, """\
Do this with the sidehands tools: {args}

- If there is no task above, ask me what to do.
- Work on the hidden desktop. Use `where: desktop` or `where: chrome` only if the task needs my own apps or accounts.
- Put every step you can foresee into one `open` or `act` call, and refer to buttons and fields by name.
- Read the result from the window before you report it.
- Close what you opened, unless I still need it.
- If Sidehands cannot do something, tell me why. Do not switch to a tool that moves my mouse or types on my keyboard."""),
    "sidehands-look": ("window", "Show what is open, or read one window", False, """\
Use the sidehands `look` tool. Window: {args}

If no window is given, list what is open. Otherwise find the window that matches, look at it and tell me what it shows. Do not click or type anything."""),
    "sidehands-watch": ("", "Open the viewer to watch the agents work", False, """\
Run `{sidehands} watch` in a shell. It opens the viewer in my browser. Do not print the viewer's address: it contains the access token."""),
    "sidehands-hire": ("task", "Start another agent on a task and carry on", False, """\
Start another agent with the sidehands `team` tool, `do: hire`, for this task: {args}

If there is no task above, ask me for one. The new agent has not seen this conversation, so put everything it needs into `text`. Then tell me its name and go on with your own work. When its message arrives (`team`, `do: read`), pass on the result."""),
    "sidehands-remote": ("off", "Watch from a phone: turn remote access on or off", False, """\
Argument: {args}

Run `{sidehands} remote` in a shell, or `{sidehands} remote off` if the argument is `off`.

When it turns remote access on, give me the address and the code it prints. The code works once, for 10 minutes. If it says that cloudflared is missing, ask me before you run `{sidehands} remote --get`, which downloads it."""),
    "sidehands-stop": ("", "Stop Sidehands and the apps on hidden desktops", False, """\
Check with the sidehands `team` tool, `do: who`, whether other agents are working. If they are, ask me first, because this stops them too. Then run `{sidehands} stop` in a shell and tell me what it says."""),
}


def text(name, sidehands, args):
    """args: what the person wrote after the command, or what the client puts in its place."""
    return COMMANDS[name][3].replace("{sidehands}", sidehands).replace("{args}", args)


def prompts():
    return [{"name": name, "description": what, "arguments": [{"name": arg, "required": False}] if arg else []}
            for name, (arg, what, _, _) in COMMANDS.items()]
