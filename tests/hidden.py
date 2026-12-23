"""Runs a part of a test on a hidden desktop, where windows may do as they like and nobody is disturbed. What Windows says about
the person there is played by the test. Set SIDEHANDS_CHROMIUM to the chrome.exe of a Chromium nobody uses."""
import os
import sys
import time
import traceback
from pathlib import Path

CHROMIUM = os.environ.get("SIDEHANDS_CHROMIUM", "")
ARGS = "--no-first-run --no-default-browser-check --hide-crash-restore-bubble"
PAGE = Path(__file__).with_name("page.html").as_uri()


def on_hidden_desktop(file, part, tmp_path, longest=60):
    """Runs the function `part` of a test file there, with a folder for the browser's profile, and raises what went wrong."""
    from sidehands import win32 as w
    name, out = f"sidehands_test_{os.getpid()}_{part}", tmp_path / "out.txt"
    desktop, job = w.create_desktop(name), w.kill_on_close_job()
    os.environ["SIDEHANDS_TEST_DESKTOP"] = name
    w.spawn(f'"{sys.executable}" "{file}" "{tmp_path}" {part}', name, [job])
    end = time.time() + longest
    while not out.exists() and time.time() < end:
        time.sleep(0.1)
    w.kernel32.CloseHandle(job)
    w.user32.CloseDesktop(desktop)
    assert out.exists(), "it took too long"
    said = out.read_text("utf-8")
    assert said == "fine", said


def main(parts):
    """What the test file does when it is started there."""
    said = "fine"
    try:
        parts[sys.argv[2]](Path(sys.argv[1]) / "profile")
    except BaseException:  # noqa: BLE001
        said = traceback.format_exc()
    part = Path(sys.argv[1]) / "part.txt"
    part.write_text(said, "utf-8")
    part.rename(part.with_name("out.txt"))
    os._exit(0)


def their_browser(home):
    """A window of the browser that the person has open. room.py takes this desktop for the real one."""
    from sidehands import room
    from sidehands import win32 as w
    room.NAME = room.REAL_DESKTOP = os.environ["SIDEHANDS_TEST_DESKTOP"]
    big = lambda: [h for h in w.windows() if w.exe(w.app_of(h)) == CHROMIUM.lower() and w.rect(h)[2] - w.rect(h)[0] > 500]
    w.spawn(f'"{CHROMIUM}" --user-data-dir="{home}" {ARGS} --new-window about:blank', room.NAME)
    assert room.wait_for(big, 15), "the browser did not start"
    time.sleep(1)
    return big()[0]
