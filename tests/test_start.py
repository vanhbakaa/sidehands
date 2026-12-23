"""Several agents start at the same moment: they have to end up with one hub that all of them can reach."""
import json
import os
import subprocess
import sys


def run(env, *args):
    return subprocess.Popen([sys.executable, "-m", "sidehands", *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def test_many_at_once(tmp_path):
    env = os.environ | {"SIDEHANDS_HOME": str(tmp_path), "SIDEHANDS_PORT": "47992"}
    try:
        for _ in range(3):
            many = [run(env | {"SIDEHANDS_AGENT": f"a{i}"}, "call", "team", json.dumps({"do": "say", "text": f"hi {i}"})) for i in range(6)]
            for p in many:
                out = p.communicate(timeout=30)[0]
                assert p.returncode == 0, out
            who = run(env, "call", "team", '{"do": "who"}').communicate(timeout=20)[0]
            assert all(f"a{i} " in who for i in range(6)), who
            assert "stopping" in run(env, "stop").communicate(timeout=20)[0]  # and the next round starts right after
    finally:
        run(env, "stop").communicate(timeout=20)
