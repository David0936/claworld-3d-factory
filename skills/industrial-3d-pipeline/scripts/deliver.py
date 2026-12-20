"""Produce only requested files and a manifest. Inspect archives without extracting."""

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import zipfile
from fractions import Fraction
from pathlib import Path, PurePosixPath

import orders
from core import digest, event, inside, invoke, label, read, save
from reporting import report


def tool(name):
    path = os.environ.get(name.upper())
    if not path and name == "ffmpeg":
        # The optional standalone bpy environment can provide a stable H.264
        # encoder without changing the user's system-wide FFmpeg installation.
        local = Path.home() / ".local/share/industrial-3d-pipeline/env/bin/python"
        if local.is_file():
            result = subprocess.run(
                [
                    str(local),
                    "-I",
                    "-c",
                    "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())",
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0 and Path(result.stdout.strip()).is_file():
                path = result.stdout.strip()
    path = path or shutil.which(name) or str(Path.home() / ".local/bin" / name)
    if not Path(path).is_file() and not shutil.which(path):
        raise FileNotFoundError(f"未找到 {name}，请设置 {name.upper()}")
    return path


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, encoding="utf8", errors="replace")
    if p.returncode:
        raise RuntimeError(p.stderr[-1250:] or "媒体命令失败")
    return p.stdout


def video(folder, t, info, out, audio):
    if any(i % 2 for i in t.size):
        raise ValueError("MP4 需要偶数宽高")
    ff = tool("ffmpeg")
    probe = tool("ffprobe")
    encoders = run([ff, "-hide_banner", "-encoders"])
    codec = (
        ["-c:v", "libx264", "-crf", "17", "-preset", "medium"]
        if " libx264 " in encoders
        else ["-c:v", "mpeg4", "-q:v", "2"]
    )
    rate = Fraction(info["fps"]).limit_denominator(100000)
    duration = len(t.frames) / float(rate)
    cmd = [
        ff,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-framerate",
        str(rate),
        "-start_number",
        str(t.frames.start),
        "-i",
        str(folder / "%06d.png"),
    ]
    if audio:
        cmd += [
            "-i",
            str(audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-af",
            "apad",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
        ]
    else:
        cmd += ["-an"]
    run(
        cmd
        + codec
        + [
            "-map_metadata",
            "-1",
            "-pix_fmt",
            "yuv420p",
            "-t",
            f"{duration:.9f}",
            "-movflags",
            "+faststart",
            str(out),
        ]
    )
    data = json.loads(
        run(
            [
                probe,
                "-v",
                "error",
                "-count_frames",
                "-show_streams",
                "-of",
                "json",
                str(out),
            ]
        )
    )
    streams = data["streams"]
    vs = [s for s in streams if s["codec_type"] == "video"]
    a = [s for s in streams if s["codec_type"] == "audio"]
    if len(vs) != 1 or len(a) != int(bool(audio)):
        raise ValueError("音视频轨数不符")
    v = vs[0]
    if (
        [v["width"], v["height"]] != t.size
        or int(v["nb_read_frames"]) != len(t.frames)
        or abs(float(Fraction(v["avg_frame_rate"])) - info["fps"]) > 0.001
        or abs(float(v["duration"]) - duration) > 0.001
    ):
        raise ValueError("视频帧数、帧率、时长或宽高与订单不符")
    if a and abs(float(a[0]["duration"]) - duration) > 0.1:
        raise ValueError("声音时长不符")
    run([ff, "-nostdin", "-v", "error", "-xerror", "-i", str(out), "-f", "null", "-"])
    return dict(
        codec=v["codec_name"],
        fps=str(rate),
        frames=len(t.frames),
        seconds=duration,
        size=t.size,
        audio=a[0]["codec_name"] if a else None,
        decoded=True,
    )


def archive_path(name):
    if not isinstance(name, str) or "\\" in name or not name:
        raise ValueError("无效文件名")
    parts = PurePosixPath(name).parts
    if (
        not parts
        or "/".join(parts) != name
        or not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", name)
        or any(x in (".", "..") for x in parts)
    ):
        raise ValueError(f"非法包内路径 {name!r}")
    return name


def validate_checks(manifest, z):
    checks = manifest.get("checks")
    if not isinstance(checks, dict):
        raise ValueError("交付包缺少回读记录")
    grouped = {}

    def positive(n):
        return type(n) is int and n > 0

    def dims(d, count=3):
        return (
            isinstance(d, list)
            and len(d) == count
            and all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in d)
            and any(d)
        )

    for row in manifest["files"]:
        path = row["path"]
        key = path
        if path.endswith(".exr"):
            if not re.fullmatch(r"[\w-]+/\d{6,7}\.exr", path):
                raise ValueError("EXR 序列文件名不符合清单")
            key = path.split("/")[0] + "/"
        grouped.setdefault(key, []).append(path)
    if set(checks) != set(grouped):
        raise ValueError("检查项与文件清单不匹配")
    for name, files in grouped.items():
        c = checks[name]
        if not isinstance(c, dict):
            raise ValueError("缺失检查记录")
        ext = files[0].rsplit(".", 1)[-1]
        if ext in ("exr", "png", "mp4"):
            if not dims(c.get("size"), 2) or not all(positive(x) for x in c["size"]):
                raise ValueError("影像宽高异常")
        with z.open(files[0]) as f:
            header = f.read(84)
        ok = False
        if ext == "png":
            ok = (
                header.startswith(b"\x89PNG\r\n\x1a\n")
                and len(header) >= 24
                and list(struct.unpack(">II", header[16:24])) == c["size"]
            )
        elif ext == "mp4":
            ok = (
                header[4:8] == b"ftyp"
                and c.get("decoded") is True
                and positive(c.get("frames"))
                and bool(c.get("codec"))
                and float(Fraction(c["fps"])) > 0
                and math.isclose(
                    c["frames"] / float(Fraction(c["fps"])),
                    float(c["seconds"]),
                    abs_tol=0.001,
                )
            )
        elif ext == "exr":
            numbers = sorted(int(PurePosixPath(n).stem) for n in files)
            ok = (
                header[:4] == b"v/1\x01"
                and c.get("frames") == len(files)
                and numbers == list(range(numbers[0], numbers[0] + len(files)))
                and float(c["fps"]) > 0
            )
        elif ext == "blend":
            ok = (
                header.startswith(b"BLENDER")
                and positive(c.get("objects"))
                and bool(c.get("version"))
            )
        elif ext == "stl":
            ok = (
                len(header) == 84
                and positive(c.get("triangles"))
                and c.get("shells") == 1
                and dims(c.get("dimensions_mm"))
                and struct.unpack("<I", header[80:84])[0] == c["triangles"]
                and z.getinfo(name).file_size == 84 + 50 * c["triangles"]
            )
        elif ext in {"glb", "obj", "fbx"}:
            ok = positive(c.get("mesh_objects")) and positive(c.get("triangles"))
            if ext == "glb":
                ok = (
                    ok
                    and header[:4] == b"glTF"
                    and len(header) >= 12
                    and struct.unpack("<II", header[4:12])
                    == (2, z.getinfo(name).file_size)
                )
                ok = ok and type(c.get("animations")) is int and c["animations"] >= 0
                if manifest["schema"] == "delivery-v2":
                    ok = (
                        ok
                        and c.get("world_bounds_checked") is True
                        and dims(c.get("dimensions_m"))
                    )
            else:
                ok = (
                    ok
                    and c.get("geometry_only") is True
                    and c.get("world_bounds_checked") is True
                    and dims(c.get("dimensions_m"))
                )
                if ext == "fbx":
                    ok = ok and header.startswith(b"Kaydara FBX Binary")
        if not ok:
            raise ValueError(f"回读摘要或文件头无效 {name}")


def verify(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if len({archive_path(n).casefold() for n in names}) != len(names):
                raise ValueError("包内重名")
            if z.getinfo("manifest.json").file_size > 128 * 1024 * 1024:
                raise ValueError("清单过大")
            raw = z.read("manifest.json")
            manifest = json.loads(raw)
            if not isinstance(manifest, dict) or manifest.get("schema") not in (
                "delivery-v1",
                "delivery-v2",
            ):
                raise ValueError("交付清单版本不符")
            if (
                manifest["schema"] == "delivery-v2"
                and z.comment
                != b"manifest.sha256=" + hashlib.sha256(raw).hexdigest().encode()
            ):
                raise ValueError("交付清单校验失败")
            label(manifest["order"])
            label(manifest["revision"])
            files = manifest["files"]
            if not isinstance(files, list) or not files or len(files) + 1 != len(names):
                raise ValueError("包内文件数不匹配")
            if {archive_path(r["path"]) for r in files} != set(names) - {
                "manifest.json"
            }:
                raise ValueError("存在遗漏或额外文件")
            for r in files:
                name = r["path"]
                if name.rsplit(".", 1)[-1] not in orders.SUPPORTED:
                    raise ValueError("不支持的交付文件")
                info = z.getinfo(name)
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("不接收链接")
                if info.file_size != r["bytes"] or not info.file_size:
                    raise ValueError(f"文件大小异常 {name}")
                sha = hashlib.sha256()
                with z.open(name) as f:
                    for b in iter(lambda: f.read(1048576), b""):
                        sha.update(b)
                if sha.hexdigest() != r["sha256"]:
                    raise ValueError(f"文件校验失败 {name}")
            validate_checks(manifest, z)
            return manifest
    except (
        zipfile.BadZipFile,
        KeyError,
        EOFError,
        ZeroDivisionError,
        TypeError,
        OverflowError,
    ) as exc:
        raise ValueError(f"无效交付包 {exc}") from exc


def pack(root, tasks):
    o = orders.request(root)
    if not o:
        raise ValueError("手工工程需先填写 order.json，详见 references/dispatch.md")
    source = inside(root, o["model"])
    if source.suffix.lower() != ".blend":
        raise ValueError("请选择 Blender 源工程")
    config = {
        x: digest(inside(root, x)) for x in ["order.json", "jobs.json", o["model"]]
    }
    for d in o["deliver"]:
        if d.get("audio"):
            config[d["audio"]] = digest(inside(root, d["audio"]))
    stats = report(root, tasks)
    if stats["needs_external"]:
        raise ValueError(
            "仍需外部软件完成指定成果，保留分流清单，不生成冒充完整交付的 ZIP"
        )
    required = {d["job"] for d in o["deliver"] if d["format"] in {"png", "exr", "mp4"}}
    if not required <= {t.name for t in tasks}:
        raise ValueError("交付清单中的镜头未进入任务表")
    if any(not j["ok"] for j in stats["jobs"] if j["id"] in required):
        raise ValueError("请先补齐交付帧、核对锁和版本")
    target = inside(root, "delivery")
    stem = o["id"] + "-r" + o["revision"]
    out = target / stem
    if out.exists():
        raise FileExistsError(f"{out} 已存在，请另建版本")
    entries = {t.name: (t, j) for t, j in zip(tasks, stats["jobs"])}
    info = orders.inspect_source(root, source)
    if info["unbaked"]:
        raise ValueError("模拟未烘焙")
    checks = {}
    with tempfile.TemporaryDirectory(dir=target, prefix=".export-") as temp:
        path = Path(temp)
        release = path / "release"
        data = release / "files"
        data.mkdir(parents=True)
        files = []

        def add(p):
            name = archive_path(p.relative_to(data).as_posix())
            if p.is_symlink() or not p.stat().st_size:
                raise ValueError("无可交付文件")
            files.append(dict(path=name, bytes=p.stat().st_size, sha256=digest(p)))

        for item in o["deliver"]:
            fmt = item["format"]
            name = item["job"] if fmt in {"png", "mp4", "exr"} else "model"
            dest = data / (name + "." + fmt)
            key = dest.name
            if fmt == "blend":
                invoke(
                    dict(action="blend", file=str(source), dest=str(dest)),
                    inside(root, f"reports/blend-{time.time_ns()}"),
                    "exchange.py",
                )
                reopened = orders.inspect_source(root, dest)
                if any(
                    reopened[k] != info[k]
                    for k in (
                        "objects",
                        "faces",
                        "units",
                        "meters_per_unit",
                        "frames",
                        "camera",
                        "collections",
                    )
                ):
                    raise ValueError("工程副本回读与源工程不一致")
                checks[key] = {
                    k: reopened[k]
                    for k in ("version", "objects", "faces", "units", "meters_per_unit")
                }
            elif fmt in ("glb", "stl", "obj", "fbx"):
                if not o.get("collection"):
                    raise ValueError("请选择模型集合")
                checks[key] = invoke(
                    dict(
                        action=fmt,
                        file=str(source),
                        collection=o["collection"],
                        dest=str(dest),
                        geometry_only=o.get("geometry_only"),
                    ),
                    inside(root, f"reports/{fmt}-{time.time_ns()}"),
                    "exchange.py",
                )
            else:
                if name not in entries:
                    raise ValueError(f"找不到镜头 {name}")
                t, j = entries[name]
                if fmt == "exr":
                    if t.ext != ".exr":
                        raise ValueError("预览帧不能替代 EXR")
                    sub = data / name
                    sub.mkdir()
                    for n in t.frames:
                        f = t.paths(n)[0]
                        dst = sub / f.name
                        shutil.copyfile(f, dst)
                        add(dst)
                        if files[-1]["sha256"] != read(t.paths(n)[1])["sha256"]:
                            raise ValueError("EXR 复制失败")
                    checks[name + "/"] = dict(
                        frames=len(t.frames), size=t.size, fps=j["fps"]
                    )
                    continue
                folder = t.directory
                if t.ext == ".exr":
                    folder = path / (name + "-" + fmt)
                    folder.mkdir()
                    invoke(
                        dict(
                            action="images",
                            file=str(t.src),
                            folder=str(t.directory),
                            dest=str(folder),
                            size=t.size,
                            start=t.frames.start,
                            end=t.frames[-1],
                            version=j["versions"][0],
                        ),
                        inside(root, f"reports/png-{time.time_ns()}"),
                        "exchange.py",
                    )
                if fmt == "png":
                    if len(t.frames) != 1:
                        raise ValueError("PNG 单图应对应单帧镜头")
                    shutil.copyfile(folder / f"{t.frames.start:06}.png", dest)
                    with dest.open("rb") as f:
                        header = f.read(24)
                        if (
                            header[:8] != b"\x89PNG\r\n\x1a\n"
                            or list(struct.unpack(">II", header[16:24])) != t.size
                        ):
                            raise ValueError("PNG 文件损坏或尺寸不符")
                    checks[key] = dict(
                        size=t.size, frame=t.frames.start, source=t.job["preset"]
                    )
                else:
                    audio = inside(root, item["audio"]) if item.get("audio") else None
                    checks[key] = video(folder, t, j, dest, audio)
                    checks[key]["source"] = t.job["preset"]
                if folder != t.directory:
                    shutil.rmtree(folder)
            add(dest)
        if {p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file()} != {
            r["path"] for r in files
        }:
            raise ValueError("有未登记的导出副产物，请检查")
        manifest = dict(
            schema="delivery-v2",
            order=o["id"],
            revision=o["revision"],
            files=files,
            checks=checks,
        )
        save(data / "manifest.json", manifest)
        package = release / (stem + ".zip")
        with zipfile.ZipFile(
            package, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=3
        ) as z:
            z.comment = b"manifest.sha256=" + digest(data / "manifest.json").encode()
            for n in ["manifest.json"] + [f["path"] for f in files]:
                z.write(data / n, n)
        if verify(package) != manifest:
            raise RuntimeError("清单回读不符")
        for rel, h in config.items():
            if digest(inside(root, rel)) != h:
                raise RuntimeError("出包期间订单或源文件已改变")
        for t in tasks:
            if t.name not in required:
                continue
            t.check_inputs()
            if any(not t.valid(n) or t.paths(n)[2].exists() for n in t.frames):
                raise RuntimeError("出包期间帧已改变")
        if out.exists():
            raise FileExistsError(out)
        release.rename(out)
    final = out / package.name
    event(
        root,
        "pack",
        order=o["id"],
        revision=o["revision"],
        sha256=digest(final),
        files=len(files),
    )
    print(final)
