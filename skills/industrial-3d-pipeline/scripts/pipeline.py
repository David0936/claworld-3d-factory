"""Python 3.9+, standard library. One worker per machine by default."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

S = Path(__file__).resolve().parent
P = argparse.ArgumentParser()
P.add_argument(
    "action", choices=["init", "demo", "audit", "plan", "work", "status", "ledger"]
)
P.add_argument("directory", type=Path)
P.add_argument("--pool", default="local")
P.add_argument("--limit", type=int, default=0)
P.add_argument("--node", default=socket.gethostname())
A = P.parse_args()
root = A.directory.resolve()


def save(path, value):
    tmp = path.with_name("." + uuid.uuid4().hex)
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def run(data, base):
    app = os.getenv("BLENDER") or shutil.which("blender")
    mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if not app and mac.is_file():
        app = str(mac)
    if os.getenv("BPY_PYTHON") and not os.getenv("BLENDER"):
        app = None
    py = Path.home() / ".local/share/industrial-3d-pipeline/env/bin/python"
    cmd = (
        [
            app,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(S / "scene.py"),
            "--",
        ]
        if app
        else [
            os.getenv("BPY_PYTHON", str(py) if py.exists() else sys.executable),
            str(S / "scene.py"),
        ]
    )
    report = base.with_suffix(".json")
    data["report"] = str(report)
    with base.with_suffix(".log").open("w") as log:
        subprocess.run(
            cmd + [json.dumps(data)], stdout=log, stderr=subprocess.STDOUT, check=True
        )
    info = json.loads(report.read_text(encoding="utf8"))
    if data["action"] == "render":
        peaks = re.findall(
            r"Peak ([0-9.]+)M", base.with_suffix(".log").read_text(errors="replace")
        )
        info["blender_peak_MiB"] = max(map(float, peaks), default=None)
        report.unlink()
    return info


if A.action == "ledger":
    template = S.parent / "templates" / "settlement.xlsx"
    target = root / "三维商单结算台账.xlsx"
    data = template.read_bytes()
    root.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as file:
            file.write(data)
    except FileExistsError:
        sys.exit(f"已保留原台账，请使用其他目录新建。{target}")
    print(target)
    sys.exit()

if A.action == "init":
    root.mkdir(parents=True, exist_ok=True)
    for d in ["source", "assets", "cache", "renders", "reports", "delivery"]:
        (root / d).mkdir(exist_ok=True)
    for f in (S.parent / "assets").iterdir():
        if f.is_file() and not (root / f.name).exists():
            shutil.copyfile(f, root / f.name)
    print(root)
    sys.exit()
if A.action == "demo":
    p = root / "source/demo.blend"
    if p.exists():
        sys.exit("demo already exists")
    print(run(dict(action="demo", file=str(p)), root / "reports/demo"))
    sys.exit()
sizes = {
    "test": [160, 90],
    "preview": [960, 540],
    "trial": [1920, 1080],
    "final": [3840, 2160],
}
jobs = json.loads((root / "jobs.json").read_text(encoding="utf8"))
seen = set()
tasks = []
for j in jobs:
    name = j["id"]
    if not re.fullmatch(r"[\w-]+", name) or name in seen:
        raise ValueError(name)
    seen.add(name)
    if A.action == "work" and j["pool"] != A.pool:
        continue
    p = (root / j["file"]).resolve()
    if not p.is_relative_to(root) or p.suffix.lower() != ".blend":
        raise ValueError(p)
    if not j.get("pool") or j.get("device") not in (
        "CPU",
        "METAL",
        "CUDA",
        "OPTIX",
        "HIP",
        "ONEAPI",
    ):
        raise ValueError(j)
    if not 0 <= j["start"] <= j["end"] or not j.get("revision"):
        raise ValueError(j)
    mode = j["preset"]
    size = j.get("size", sizes[mode])
    if len(size) != 2 or not all(type(i) == int and i > 0 for i in size):
        raise ValueError(size)
    key = hashlib.sha256(
        (digest(p) + digest(S / "scene.py") + json.dumps(j, sort_keys=True)).encode()
    ).hexdigest()[:16]
    tasks.append((j, p, root / "renders" / (name + "-" + key), size))


def valid(out, meta):
    try:
        return out.is_file() and json.loads(meta.read_text())["sha256"] == digest(out)
    except (OSError, ValueError, KeyError):
        return False


count = failed = 0
for j, p, d, size in tasks:
    name = j["id"]
    if A.action == "audit":
        report = root / "reports" / (name + "-" + str(time.time_ns()))
        info = run(dict(action="audit", file=str(p)), report)
        info.update(
            host=platform.platform(),
            cpu=os.cpu_count(),
            free_GiB=round(shutil.disk_usage(root).free / 2**30, 1),
        )
        if hasattr(os, "sysconf"):
            info["ram_GiB"] = round(
                os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30, 1
            )
        prev = sorted((root / "reports").glob(name + "-[0-9]*.json"))
        if len(prev) > 1:
            old = json.loads(prev[-2].read_text())
            info["delta"] = {
                k: info[k] - old[k] for k in ("objects", "faces", "bytes", "load_s")
            }
        save(report.with_suffix(".json"), info)
        print(info)
        if info["missing"] or not info["camera"]:
            failed += 1
        continue
    if A.action == "plan":
        print(name, j["pool"], j["preset"], size, j["start"], j["end"], d)
        continue
    d.mkdir(exist_ok=True)
    done = busy = missing = 0
    for n in range(j["start"], j["end"] + 1):
        stem = f"{n:06}"
        ext = ".png" if j["preset"] == "preview" else ".exr"
        out = d / (stem + ext)
        meta = d / (stem + ".json")
        lock = d / (stem + ".lock")
        if valid(out, meta):
            done += 1
            continue
        if lock.exists():
            busy += 1
            continue
        if A.action == "status":
            missing += 1
            continue
        if A.limit and count >= A.limit:
            sys.exit(int(bool(failed)))
        if shutil.disk_usage(root).free < 20 * 2**30:
            sys.exit("less than 20 GiB free")
        try:
            lock.mkdir()
        except FileExistsError:
            continue
        try:
            if valid(out, meta):
                continue
            save(
                lock / "owner.json",
                dict(node=A.node, pid=os.getpid(), start=time.time()),
            )
            temp = lock / ("frame" + ext)
            started = time.monotonic()
            info = run(
                dict(
                    action="render",
                    file=str(p),
                    out=str(temp),
                    frame=n,
                    size=size,
                    preset=j["preset"],
                    device=j["device"],
                    fps=j.get("fps"),
                ),
                d / (stem + "-" + uuid.uuid4().hex),
            )
            info.update(
                wall_s=time.monotonic() - started,
                node=A.node,
                sha256=digest(temp),
                bytes=temp.stat().st_size,
                frame=n,
            )
            temp.replace(out)
            save(meta, info)
            print(name, n, "OK", info, flush=True)
            count += 1
        except Exception as e:
            print(name, n, "FAILED", type(e).__name__, d, file=sys.stderr)
            failed += 1
            break
        finally:
            shutil.rmtree(lock)
    if A.action == "status":
        print(name, dict(done=done, busy=busy, missing=missing))
        if missing or busy:
            failed += 1
if A.action == "work" and not any(j["pool"] == A.pool for j, *_ in tasks):
    sys.exit("unknown pool")
sys.exit(int(bool(failed)))
