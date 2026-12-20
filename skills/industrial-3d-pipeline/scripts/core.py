"""Project identity, Blender subprocesses and portable frame validation."""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

S = Path(__file__).resolve().parent
SIZES = {
    "test": [160, 90],
    "preview": [960, 540],
    "trial": [1920, 1080],
    "final": [3840, 2160],
}
DEVICES = ("CPU", "METAL", "OPTIX", "CUDA", "HIP", "ONEAPI")
# Versioned frame metadata and a clean render stamp. v0.2 caches stay intact.
RECIPE = "v3-2026-12-no-local-stamps"


def save(path, value):
    tmp = path.with_name("." + uuid.uuid4().hex)
    try:
        tmp.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf8",
        )
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w-]{1,100}", value):
        raise ValueError(f"编号或任务池仅支持文字、数字、下划线和短横线：{value!r}")
    return value


def inside(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError(f"需要项目内相对路径：{relative!r}")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"路径超出项目：{relative}")
    return target


def init(root):
    root.mkdir(parents=True, exist_ok=True)
    for d in ("source", "assets", "cache", "renders", "reports", "delivery"):
        inside(root, d).mkdir(exist_ok=True)
    for f in (S.parent / "assets").iterdir():
        if f.is_file() and not (root / f.name).exists():
            with (root / f.name).open("xb") as out:
                out.write(f.read_bytes())


def blender(script, arg, log, on_start=None):
    app = os.getenv("BLENDER") or shutil.which("blender")
    mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if not app and mac.is_file():
        app = str(mac)
    if os.getenv("BPY_PYTHON") and not os.getenv("BLENDER"):
        app = None
    py = Path.home() / ".local/share/industrial-3d-pipeline/env/bin/python"
    if app:
        cmd = [
            app,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(S / script),
            "--",
        ]
    else:
        cmd = [
            os.getenv("BPY_PYTHON", str(py) if py.exists() else sys.executable),
            str(S / script),
        ]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    with log.open("w", encoding="utf8") as f:
        with subprocess.Popen(
            cmd + [arg], stdout=f, stderr=subprocess.STDOUT, env=env
        ) as res:
            try:
                if on_start:
                    on_start(res.pid)
                res.wait()
            except BaseException:
                if res.poll() is None:
                    res.terminate()
                raise
    if res.returncode:
        with log.open("rb") as f:
            f.seek(max(0, log.stat().st_size - 850))
            tail = f.read().decode("utf8", errors="replace")
        raise RuntimeError(f"Blender 失败，详见 {log}\n{tail}")


def invoke(data, base, script="scene.py", on_start=None):
    # A separate request file avoids command-line length limits on Windows.
    report = base.parent / (base.name + ".json")
    request = base.parent / ("." + uuid.uuid4().hex + ".request")
    save(request, dict(data, report=str(report)))
    try:
        blender(script, str(request), base.parent / (base.name + ".log"), on_start)
        return read(report)
    finally:
        request.unlink(missing_ok=True)


@dataclass
class Task:
    job: dict
    src: Path
    directory: Path
    size: list
    inputs: dict

    @property
    def name(self):
        return self.job["id"]

    @property
    def frames(self):
        return range(self.job["start"], self.job["end"] + 1)

    @property
    def ext(self):
        return ".png" if self.job["preset"] == "preview" else ".exr"

    def paths(self, n):
        stem = f"{n:06}"
        return tuple(
            self.directory / (stem + suffix) for suffix in (self.ext, ".json", ".lock")
        )

    def valid(self, n, base=None):
        out, meta, _ = self.paths(n)
        if base is not None:
            out, meta = base / out.name, base / meta.name
        try:
            if not out.is_file() or out.is_symlink() or meta.is_symlink():
                return None
            info = read(meta)
            if (
                not isinstance(info, dict)
                or info.get("frame") != n
                or info.get("size") != self.size
                or info.get("device") != self.job["device"]
                or info.get("engine")
                != ("BLENDER_WORKBENCH" if self.ext == ".png" else "CYCLES")
                or info.get("bytes") != out.stat().st_size
                or not info["bytes"]
                or not isinstance(info.get("version"), str)
                or not info["version"].strip()
                or (self.job.get("version") and info["version"] != self.job["version"])
                or info.get("namespace") != self.directory.name
                or any(
                    type(info.get(k)) not in (int, float)
                    or not math.isfinite(info[k])
                    or info[k] <= 0
                    for k in ("fps", "wall_s")
                )
                or ("fps" in self.job and abs(info["fps"] - self.job["fps"]) > 1e-5)
                or info.get("sha256") != digest(out)
            ):
                return None
            return info
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            return None

    def check_inputs(self, fast=False):
        for p, (expected, stamp) in self.inputs.items():
            st = p.stat()
            if file_stamp(st) != stamp or (not fast and digest(p) != expected):
                raise RuntimeError(f"执行期间输入发生变化，请重新计划：{p.name}")


def file_stamp(st):
    return st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino


def load_tasks(root, pool=None, only=None):
    jobs = read(inside(root, "jobs.json"))
    if not isinstance(jobs, list):
        raise ValueError("jobs.json 应为数组")
    if not jobs and not (root / "order.json").exists():
        raise ValueError("任务表为空")
    seen = set()
    tasks = []
    hashes = {}

    def fingerprint(p):
        if p not in hashes:
            stamp = file_stamp(p.stat())
            hashes[p] = (digest(p), stamp)
            if file_stamp(p.stat()) != stamp:
                raise RuntimeError(f"散列时输入发生变化：{p.name}")
        return hashes[p]

    for j in jobs:
        if not isinstance(j, dict):
            raise ValueError("每个镜头必须是一个对象")
        name = label(j["id"])
        if name.casefold() in seen:
            raise ValueError(f"重复任务：{name}")
        seen.add(name.casefold())
        label(j["pool"])
        if (pool is not None and j["pool"] != pool) or (only and name != only):
            continue
        p = inside(root, j["file"])
        if p.suffix.lower() != ".blend" or not p.is_file():
            raise ValueError(f"{name} 缺工程：{p}")
        if j["device"] not in DEVICES or j["preset"] not in SIZES:
            raise ValueError(f"{name} 的渲染后端或预设无效")
        if (
            any(type(j[x]) is not int for x in ("start", "end"))
            or not 0 <= j["start"] <= j["end"] <= 1048574
            or not str(j.get("revision") or "").strip()
            or type(j.get("priority", 0)) is not int
        ):
            raise ValueError(f"{name} 请检查起止帧、优先级和版本")
        size = j.get("size", SIZES[j["preset"]])
        if (
            not isinstance(size, list)
            or len(size) != 2
            or not all(type(i) is int and 4 <= i <= 65536 for i in size)
        ):
            raise ValueError(f"{name} 的宽高需为 4 到 65536 的整数")
        if "fps" in j and (type(j["fps"]) is not int or not 1 <= j["fps"] <= 32767):
            raise ValueError(f"{name} 的 fps 应为正整数；沿用源帧率请省略")
        if not isinstance(j.get("dependencies", []), list):
            raise ValueError("dependencies 需为项目内文件列表")
        inputs = {p: fingerprint(p)}
        signature = fingerprint(p)[0] + RECIPE + json.dumps(j, sort_keys=True)
        for rel in j.get("dependencies", []):
            dep = inside(root, rel)
            inputs[dep] = fingerprint(dep)
            signature += inputs[dep][0]
        key = hashlib.sha256(signature.encode()).hexdigest()[:16]
        directory = inside(root, "renders/" + name + "-" + key)
        tasks.append(Task(j, p, directory, size, inputs))
    if not tasks and (pool is not None or only):
        raise ValueError("当前任务池或镜头没有匹配的任务")
    return sorted(tasks, key=lambda t: -t.job.get("priority", 0))


def event(root, action, **fields):
    # Each invocation owns a new file; different nodes never append to the same log.
    path = inside(root, "reports/events")
    path.mkdir(parents=True, exist_ok=True)
    save(
        path / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.json",
        dict(
            action=action,
            utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **fields,
        ),
    )
