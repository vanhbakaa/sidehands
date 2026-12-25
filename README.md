# Sidehands

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Windows 10 | 11](https://img.shields.io/badge/windows-10%20%7C%2011-blue.svg)](#installation)

Sidehands is an MCP server that lets AI agents use Windows apps in the background. Agents click, type and open windows without moving your mouse or taking the keyboard focus, so you can keep working on the same PC.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/en-dark.png">
  <img src="docs/en-light.png" alt="The Sidehands viewer: a chat with two agents on the left, a live picture of the windows they work in on the right">
</picture>

## Installation

You need Windows 10 or 11, Python 3.10 or newer, and an MCP client such as Claude Code, Codex, Cursor or VS Code.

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

`sidehands install` adds the MCP server and the [slash commands](docs/guide.md#slash-commands) to every client it finds: Claude Code, Codex, Claude Desktop, Cursor and VS Code. To set up only one, add its name, for example `sidehands install cursor`. Restart the client afterwards.

If Windows cannot find `sidehands`, run `python -m sidehands install`.

`sidehands uninstall` removes both again and leaves the rest of your settings as they were.

To update, ask your agent to follow the [update steps](llms-install.md#updating), or run them yourself.

For other clients, see [manual configuration](docs/guide.md#manual-configuration).

## Usage

Ask your agent for something that needs an app:

> Use Sidehands to open Character Map and find the code of the « symbol.

In Claude Code you can also type `/sidehands` and the task, in Codex `$sidehands`.

To watch agents, give them tasks or take over, run `sidehands watch`. To do the same from your phone, run `sidehands remote`.

## What it can do

- Run apps on hidden desktops, or behind your windows on your own desktop.
- Use your own Chrome, Edge or Brave, with your accounts signed in. No extension needed.
- Work in a window you share with it.
- Run several agents at once.

## Before you use it

- A hidden desktop is not a sandbox. Apps on it run under your Windows account and can reach your files.
- Some apps cannot be used in the background. See [limitations](docs/guide.md#limitations).
- Anti-cheat systems may treat Sidehands as cheating and ban your account.

## Documentation

The [guide](docs/guide.md) covers commands, tools, remote access, security, settings and limitations.

Bug reports and pull requests are welcome. For a bug, include your Windows version, the app the agent was using and the message it got.

## License

[MIT](LICENSE)
