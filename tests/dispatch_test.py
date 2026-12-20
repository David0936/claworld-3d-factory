"""Two production projects, two isolated node copies, no external services."""

import json
import subprocess as sp
import sys
import tempfile
from pathlib import Path

scripts = Path(__file__).resolve().parents[1] / "skills/industrial-3d-pipeline/scripts"
p = scripts / "pipeline.py"
q = scripts / "dispatch.py"


def run(script, *args, should=True):
    cmd = [sys.executable, str(script), *map(str, args)]
    proc = sp.run(cmd, text=True, capture_output=True)
    if (proc.returncode == 0) != should:
        raise RuntimeError(str(args) + "\n" + proc.stderr[-1000:])
    return proc


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    queue = root / "queue.json"
    orderA = root / "first"
    orderB = root / "second"
    bundle = root / "packages"
    run(
        p,
        "showcase",
        orderA,
        "--formats",
        "mp4",
        "--size",
        "192",
        "108",
        "--frames",
        "2",
        "6",
    )
    run(
        p,
        "order",
        orderB,
        "--source",
        orderA / "source/model.blend",
        "--formats",
        "mp4",
        "--frames",
        "1",
        "2",
        "--size",
        "128",
        "72",
        "--preset",
        "preview",
    )
    version = json.loads((orderA / "jobs.json").read_text())[0]["version"]
    (orderA / "private-only.csv").write_text("MUST-NOT-COPY")
    data = {
        "nodes": [
            dict(id=k, pools=["local"], devices=["CPU"], version=version)
            for k in ["N1", "N2"]
        ],
        "orders": [
            dict(alias="P1", project="first", allowed=["N1", "N2"]),
            dict(alias="P2", project="second", allowed=["N2"]),
        ],
    }
    queue.write_text(json.dumps(data))
    run(q, "split", queue, bundle)
    assert not (bundle / "N1/P2").exists()
    assert not list(bundle.rglob("private-only.csv")) and not list(
        bundle.rglob("brief.md")
    )
    fail = run(q, "work", bundle / "N1", "--node", "N2", should=False)
    assert "节点不匹配" in fail.stderr
    workers = [
        sp.Popen(
            [sys.executable, str(q), "work", str(bundle / node), "--node", node],
            stdout=sp.DEVNULL,
        )
        for node in ("N1", "N2")
    ]
    assert [w.wait() for w in workers] == [0, 0]
    run(q, "merge", queue, bundle / "N2")
    run(p, "status", orderA, should=False)
    run(p, "status", orderB)
    run(q, "merge", queue, bundle / "N1")
    run(p, "status", orderA)
    assert json.loads((orderA / "reports/production.json").read_text())["jobs"][0][
        "nodes"
    ] == {"N1": 3, "N2": 2}
    assert json.loads((orderB / "reports/production.json").read_text())["jobs"][0][
        "nodes"
    ] == {"N2": 2}
    data["orders"][0]["allowed"] = ["N1"]
    queue.write_text(json.dumps(data))
    run(q, "merge", queue, bundle / "N2", should=False)
    print(
        "PASS: authorized isolated dispatch on two orders, 3+2 frames and 2 restricted frames, stale queue refused"
    )
