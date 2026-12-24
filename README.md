# Sidehands

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Windows 10 | 11](https://img.shields.io/badge/windows-10%20%7C%2011-blue.svg)](#requirements)

Sidehands is an MCP server that lets AI agents use Windows apps in the background. Agents click, type and open windows without moving your mouse or taking the keyboard focus, so you can keep working on the same PC.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/en-dark.png">
  <img src="docs/en-light.png" alt="The Sidehands viewer: a chat with two agents on the left, a live picture of the windows they work in on the right">
</picture>

## Features

- Runs apps on hidden desktops, each with its own browser profile.
- Opens windows in your own Chrome, Edge or Brave, with your accounts signed in. No extension needed.
- Works in a window you share, even while other windows cover it.
- Reads the window again after each step and tells the agent what changed, or that nothing did.
- Shows a Windows notification when an agent needs your permission.
- Includes a viewer where you can watch agents live, give them tasks, pause them or take over.
- Opens the same viewer on your phone, if you turn on remote access.
- Lets several agents work at once. Only one at a time can use a window.

## Requirements

- Windows 10 or 11
- Python 3.10 or newer
- An MCP client such as Claude Code, Codex, Cursor or VS Code. You can also start agents from the viewer.

## Installation

### With your agent

Paste this into Claude Code, Codex, Cursor or any other agent that can run commands:

```
Install Sidehands by following https://raw.githubusercontent.com/vanhbakaa/sidehands/main/llms-install.md
```

### By hand

```
pip install https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
sidehands install
```

`sidehands install` adds the MCP server and the [slash commands](#slash-commands) to every client it finds: Claude Code, Codex, Claude Desktop, Cursor and VS Code. To set up only one, add its name, for example `sidehands install cursor`. Restart the client afterwards.

If Windows cannot find `sidehands`, run `python -m sidehands install`.

`sidehands uninstall` removes both again and leaves the rest of your settings as they were.

To update, ask your agent to follow the [update steps](llms-install.md#updating), or run them yourself.

### Manual configuration

If your client is not in the list, or you prefer to edit its settings yourself, this configuration works in most clients:

```json
{
  "mcpServers": {
    "sidehands": {
      "command": "sidehands",
      "args": ["mcp"]
    }
  }
}
```

If the client cannot find `sidehands`, use the full path that `where.exe sidehands` prints.

<details>
<summary>Claude Code</summary>

```
claude mcp add --scope user sidehands -- sidehands mcp
```

</details>

<details>
<summary>Claude Desktop</summary>

Open Settings > Developer > Edit Config, add the configuration above and restart the app.

</details>

<details>
<summary>Codex</summary>

```
codex mcp add sidehands -- sidehands mcp
```

Or add this to `~/.codex/config.toml`:

```toml
[mcp_servers.sidehands]
command = "sidehands"
args = ["mcp"]
```

</details>

<details>
<summary>Cursor</summary>

Add the configuration above to `~/.cursor/mcp.json`.

</details>

<details>
<summary>VS Code</summary>

Add this to `.vscode/mcp.json` in your project:

```json
{
  "servers": {
    "sidehands": {
      "type": "stdio",
      "command": "sidehands",
      "args": ["mcp"]
    }
  }
}
```

</details>

## Getting started

Ask your agent for something that needs an app:

> Use Sidehands to open Character Map and find the code of the « symbol.

In Claude Code you can also type `/sidehands` and the task, in Codex `$sidehands`.

To see what it is doing, open the viewer:

```
sidehands watch
```

In the viewer you can:

- give a task to a new agent, or write to one that is already working
- look at everything that is being worked on side by side, or pick one agent above the picture
- follow each agent's steps, and pause one agent or all of them
- press **Take control** to click and type in the picture yourself
- answer permission requests
- share one of your windows, or stop sharing it

Agents started from the viewer can run on Claude Code or Codex, through the command-line apps you are signed in to. They can also use an API key for Anthropic, OpenAI, Gemini, OpenRouter, DeepSeek or Groq, or any OpenAI-compatible address, including a local one.

### Slash commands

| Command | Description |
| --- | --- |
| `/sidehands <task>` | Do a task in the background |
| `/sidehands-look [window]` | Show what is open, or read one window |
| `/sidehands-watch` | Open the viewer |
| `/sidehands-hire <task>` | Start another agent on a task and carry on |
| `/sidehands-remote [off]` | Turn [remote access](#remote-access) on or off |
| `/sidehands-stop` | Stop Sidehands |

This is how they look in Claude Code. Codex uses `$` in place of `/`. Other clients get the same commands as MCP prompts, if they support them. In VS Code, for example, the first one is `/mcp.sidehands.sidehands`.

### Command line

| Command | Description |
| --- | --- |
| `sidehands install [client]` | Add the MCP server and the slash commands to your clients |
| `sidehands uninstall [client]` | Remove them |
| `sidehands mcp` | Run the MCP server. Your client does this for you |
| `sidehands watch` | Open the viewer. `--print` prints its address instead |
| `sidehands remote` | Turn on [remote access](#remote-access) and show a sign-in code |
| `sidehands remote off` | Turn off remote access and sign out every device |
| `sidehands call <tool> <json>` | Call a tool without an MCP client, for example `sidehands call look "{}"` |
| `sidehands stop` | Stop Sidehands and the apps on hidden desktops. Apps on your own desktop stay open |

## Tools

| Tool | Description |
| --- | --- |
| `look` | List windows, or read one: its elements and a picture |
| `open` | Open an app or a page, and optionally run steps in it |
| `act` | Run up to 40 steps in a window: click, type, set, key, scroll, drag, wait |
| `close` | Close a window the agent opened |
| `team` | Message other agents, ask you for permission, reserve a window, start another agent |

`open` takes a `where` argument:

| `where` | Where the app runs |
| --- | --- |
| `room` (default) | On a hidden desktop. Agents in the same `room` see the same windows |
| `desktop` | On your desktop, behind your windows |
| `chrome` | In a new window of your own Chrome, behind your windows |

Agents can refer to buttons and fields by name, so a whole job often fits in one call:

```json
{
  "app": "Calculator",
  "steps": [
    { "do": "click", "name": "Five" },
    { "do": "click", "name": "Plus" },
    { "do": "click", "name": "Three" },
    { "do": "click", "name": "Equals" }
  ]
}
```

## Using your own browser

The browser on a hidden desktop is not signed in to anything. For tasks that need your accounts, an agent can open a window in the browser you use every day.

You are asked the first time, and a yes applies from then on. To take it back, delete `%USERPROFILE%\.sidehands\own-browser`.

Agents can see the browser windows they opened, but not yours. Each new page replaces the last one in the agent's window, unless it asks for a second window with `new_window`. Two minutes after the agent's session ends, its pages are closed. Pages opened with `keep` and windows you have used stay open.

If you have several browser profiles, the window opens in the one you used last. Agents can choose another with `args`, for example `--profile-directory="Profile 1"`.

## Remote access

<img src="docs/en-phone.png" alt="The viewer on a phone" width="240" align="right">

Run `sidehands remote`, or press the phone button in the viewer. Scan the QR code with your phone, or open the address and type the code.

By default this uses a [Cloudflare quick tunnel](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), which is free, needs no account and has a new address each time. It requires `cloudflared`. If you don't have it, `sidehands remote --get` downloads the official build.

To use your own address, point your tunnel or HTTPS proxy to `http://127.0.0.1:47901` and run:

```
sidehands remote https://computer.example.com
```

Remote access is off until you turn it on at the PC. A code works once and expires after 10 minutes or five wrong tries. The viewer lists the devices that are signed in, and you can sign out any of them.

<br clear="right">

## Security

**A hidden desktop is not a sandbox.** Apps on it run under your Windows account and can reach your files. Only give agents tasks you would trust them with.

- In your own browser, an agent can open any site with your accounts.
- A device signed in through remote access can do anything your agents can do. Treat a sign-in code like a password. Cloudflare carries the quick tunnel and could technically read the traffic.
- Remote devices can reach the viewer only. The address agents connect to accepts connections from this PC only, and requires a token.
- API keys are encrypted with your Windows account, and can only be changed at the PC.

## Configuration

Set these as environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `SIDEHANDS_AGENT` | name of the MCP client | Name of the agent in the viewer |
| `SIDEHANDS_HOME` | `%USERPROFILE%\.sidehands` | Folder for settings and browser profiles |
| `SIDEHANDS_PORT` | `47900` | Local port. Remote access with your own address uses the next one |
| `SIDEHANDS_TIDY` | `120` | Seconds before the pages of a finished agent are closed. `0` keeps them open |

## How it works

All agents share one background process, the hub, which starts when it is first needed. It keeps track of who is using which window and serves the viewer.

Each room is a separate Windows desktop with its own worker process. The worker reads windows through UI Automation, takes pictures of them even when they are covered, and sends clicks and keys straight to the window. Sidehands never calls `SendInput`, `SetCursorPos` or `SetForegroundWindow`, and a test checks that it stays that way.

## Performance

Median times on one desktop PC, from the call to the answer. They include checking what each step did.

| Action | Time |
| --- | --- |
| Click | 200 ms |
| 10 clicks in one call | 390 ms |
| Click that changes nothing | 470 ms |
| Type 40 characters | 205 ms |
| Read a window as text | 60 ms |
| Read a window as text, with a picture | 80 ms |
| Open Calculator, press five buttons and read the result | 1 s (1.8 s the first time) |

The hub and one room use about 55 MB of memory, not counting the apps in the room.

## Limitations

**Apps**

- Microsoft Store apps cannot run on a hidden desktop. They open on your desktop, behind your windows.
- If an app allows only one copy and you already have it open, the agent has to ask you for that window.
- Windows blocks input to apps that run as administrator.
- Some apps only listen to the real mouse. Drawing and dragging do not work in Store apps such as Paint, and Tk apps work by keyboard only.
- In older .NET apps, some controls ignore clicks while another window covers them.
- A click with no visible effect, such as saving a file, can be reported as having changed nothing.
- Editors such as Notepad may reopen unsaved notes. Agents are stopped from typing into them without looking first, but this does not work in web-based editors such as VS Code.

**Your windows**

- A minimized window has no picture. It is restored behind your windows while an agent uses it, then minimized again.
- All windows of a browser share one keyboard. While you are using that browser, agents can still click, scroll and fill in fields in their own window. Enter, shortcuts, drags and double clicks wait up to 10 seconds for you to switch to another app.

**Not tested**

- A locked PC.
- A full session in a remote-control app such as UltraViewer.

### Games

Agents play from the picture and click by position. Results with a small card game built on several engines:

| Engine | Hidden desktop | Your desktop, behind other windows |
| --- | --- | --- |
| Godot 4, Direct3D 12 | Works | Works |
| Godot 4, Vulkan | Works | Not tested |
| SDL, Direct3D 11 | Works | Works |
| SDL, Direct3D 12 | Works | Not tested |
| pygame, mouse events | Works | Works |
| raylib (OpenGL) | Clicks work, picture is blank | Works |
| pyglet (OpenGL) | Clicks work, picture is blank | Not tested |

Games that ask Windows for the position of the real mouse get the wrong point. This includes `pygame.mouse.get_pos()` and Godot's `get_mouse_position()`. Unity and Unreal have not been tested.

> [!WARNING]
> Anti-cheat systems such as Vanguard and ACE may treat Sidehands as cheating and ban your account. It has not been tested with them and does nothing to hide from them.

## Embedding the viewer

`sidehands watch --print` prints an address you can load in your own app. Add `#watch` to hide the task box and settings, or `#vi&watch` for the same in Vietnamese. The address contains the access token, so keep it on your PC.

Your app can also show permission requests in place of the Windows notification. Read the port and token from `%USERPROFILE%\.sidehands\hub.json` and send the token in the `X-Sidehands-Token` header.

| Request | Description |
| --- | --- |
| `GET /asks?after=<rev>` | Waits up to 25 seconds for a change, then returns `{"rev", "asks": [{"id", "who", "text", "window"}]}`. Start with `0`, then call again right away with the last `rev` |
| `POST /answer` | Answers a request, for example `{"id": 1, "yes": true}` |

## Contributing

Bug reports and pull requests are welcome. For a bug, include your Windows version, the app the agent was using and the message it got.

To run the tests:

```
pip install -e . pytest
sidehands stop
pytest tests
```

Some tests use the same hub as your agents, which is why it is stopped first. Tests that need more setup are skipped by default:

| Variable | Enables |
| --- | --- |
| `SIDEHANDS_CHROMIUM` | Browser tests on hidden desktops. Set it to the `chrome.exe` of a Chromium you don't use, such as the one from `npx playwright install chromium` |
| `SIDEHANDS_REAL=1` | Tests that open windows on your own desktop. Leave the mouse and keyboard alone while they run |

`test_browser.py` needs both.

## License

[MIT](LICENSE)
