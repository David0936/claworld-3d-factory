"""Run against the installed Blender runtime in a disposable project."""

import json
import subprocess as sp
import sys
import tempfile
from pathlib import Path

script = (
    Path(__file__).resolve().parents[1]
    / "skills/industrial-3d-pipeline/scripts/pipeline.py"
)
with tempfile.TemporaryDirectory() as folder:
    p = Path(folder)

    def cmd(action, *args):
        return [sys.executable, str(script), action, folder, *args]

    def run(*args):
        sp.run(cmd(*args), check=True)

    run("init")
    run("demo")
    run("audit")
    run("audit")
    run("plan")
    workers = [sp.Popen(cmd("work", "--node", node)) for node in ["A", "B"]]
    assert [x.wait() for x in workers] == [0, 0]
    run("status")
    frames = sorted((p / "renders").glob("*/*.exr"))
    assert len(frames) == 4
    before = [f.stat().st_mtime_ns for f in frames]
    frames[0].write_bytes(b"bad")
    assert sp.run(cmd("status")).returncode == 1
    run("work", "--node", "repair")
    run("status")
    assert before[1:] == [f.stat().st_mtime_ns for f in frames[1:]]
    assert json.loads(frames[0].with_suffix(".json").read_text())["node"] == "repair"
    assert sp.run(cmd("work", "--pool", "missing")).returncode != 0
    print("PASS")
