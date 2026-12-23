# Installing Sidehands

Instructions for an AI agent that sets up Sidehands on the user's PC.

1. Check the system. Sidehands needs Windows 10 or 11 and Python 3.10 or newer (`python --version`). If Python is missing, ask the user before you install it with `winget install Python.Python.3.13`.

2. Install the package:

   ```
   python -m pip install https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
   ```

   If the user has `uv`, this works too and keeps Sidehands apart from other packages:

   ```
   uv tool install https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
   ```

3. Add the MCP server and the slash commands to the clients on this PC:

   ```
   python -m sidehands install
   ```

   After `uv tool install`, the command is `sidehands install`. To set up one client only, add its name: `claude-code`, `codex`, `claude-desktop`, `cursor` or `vscode`.

   The command prints one line for each client. If a client could not be set up, the line says what to do instead. Do that, or show it to the user.

4. Check that it works. This lists the open windows without changing anything:

   ```
   python -m sidehands call look "{}"
   ```

5. Tell the user to restart the clients that were set up, and to try `/sidehands` in Claude Code or `$sidehands` in Codex. You cannot use the new tools in this session until it is restarted.

## Updating

Replace the package while the clients stay open. After `pip install`:

```
python -m pip install --force-reinstall --no-deps https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
python -m pip install https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
```

The second line adds dependencies that are new in this version.

After `uv tool install`, do not use `uv tool install --force`: it breaks the installed copy when a client is running it. Use the `python.exe` in the `sidehands\Scripts` folder under the path that `uv tool dir` prints:

```
uv pip install --python <that python.exe> --reinstall-package sidehands https://github.com/vanhbakaa/sidehands/archive/refs/heads/main.zip
```

If Windows says that access to `sidehands.exe` is denied, a client was set up to run that file. Ask the user to close that client, then try again.

Then repeat step 3, run `python -m sidehands stop` when no other agent is using Sidehands, and ask the user to restart the clients.

## Removing

Run `python -m sidehands uninstall`, `python -m sidehands stop` and then `python -m pip uninstall sidehands`. After `uv tool install`, close the clients and use `uv tool uninstall sidehands` for the last one.
