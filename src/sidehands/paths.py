"""Where this installation keeps its things, and the one local port it answers on."""
import os
from pathlib import Path

HOME = Path(os.environ.get("SIDEHANDS_HOME") or Path.home() / ".sidehands")
PORT = int(os.environ.get("SIDEHANDS_PORT", 47900))
OWN_BROWSER = HOME / "own-browser"  # is there once the person let agents use their own browser; deleting it takes that back
