"""Local and shared-directory frame scheduling. No remote shell or service."""

import concurrent.futures as cf
import os
import platform
import re
import shutil
import socket
import time
import uuid

from core import digest, event, inside, invoke, read, save


def audit(root, tasks):
    reports = {}
    errors = []
    for task in tasks:
        if task.src not in reports:
            base = inside(root, f"reports/{task.name}-{time.time_ns()}")
            info = invoke(dict(action="audit", file=str(task.src)), base)
            info.update(
                host=platform.platform(),
                cpu=os.cpu_count(),
                free_GiB=round(shutil.disk_usage(root).free / 2**30, 1),
            )
            if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
                info["ram_GiB"] = round(
                    os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**30, 1
                )
            prev = sorted(
                f
                for f in base.parent.glob(task.name + "-*.json")
                if re.fullmatch(re.escape(task.name) + r"-\d+\.json", f.name)
            )
            if len(prev) > 1:
                old = read(prev[-2])
                info["delta"] = {
                    k: info[k] - old[k] for k in ("objects", "faces", "bytes", "load_s")
                }
            save(base.with_suffix(".json"), info)
            reports[task.src] = info
            print("audit", base.with_suffix(".json"), info, flush=True)
        info = reports[task.src]
        j = task.job
        if not info["camera"]:
            errors.append(f"{task.name} 缺少相机")
        if info["missing"]:
            errors.append(f"{task.name} 缺失依赖 {info['missing']}")
        if info["unbaked"]:
            errors.append(f"{task.name} 存在未烘焙模拟 {info['unbaked']}")
        if j.get("version") and j["version"] != info["version"]:
            errors.append(f"{task.name} 版本不符")
        if (
            j["preset"] != "preview"
            and j["device"] != "CPU"
            and j["device"] not in info["devices"]
        ):
            errors.append(f"{task.name} 当前节点无 {j['device']}")
    if errors:
        raise ValueError("\n".join(errors))
    return reports


def sample_frames(task):
    seq = task.frames
    mid = (len(seq) - 1) // 2
    return sorted({seq[0], seq[mid], seq[min(mid + 1, len(seq) - 1)], seq[-1]})


def claim(task, n, node):
    if task.valid(n):
        return None
    lock = task.paths(n)[2]
    try:
        lock.mkdir()
    except FileExistsError:
        return None
    try:
        if task.valid(n):
            lock.rmdir()
            return None
        token = uuid.uuid4().hex
        save(
            lock / "owner.json",
            dict(
                node=node,
                host=socket.gethostname(),
                pid=os.getpid(),
                start=time.time(),
                token=token,
            ),
        )
        return token
    except BaseException:
        shutil.rmtree(lock, ignore_errors=True)
        raise


def owned(task, n, token):
    path = task.paths(n)[2] / "owner.json"
    try:
        return read(path)["token"] == token
    except (ValueError, OSError, TypeError, KeyError):
        return False


def release(task, held):
    for n, token in held.items():
        if owned(task, n, token):
            shutil.rmtree(task.paths(n)[2])


def render_group(task, held, node, reserve):
    first = next(iter(held))
    base = task.directory / f"{first:06}-{uuid.uuid4().hex}"
    j = task.job
    started = time.monotonic()
    try:
        task.check_inputs(fast=True)
        batch = [
            dict(frame=n, out=str(task.paths(n)[2] / ("frame" + task.ext)))
            for n in held
        ]

        def launched(pid):
            for n, token in held.items():
                owner = task.paths(n)[2] / "owner.json"
                data = read(owner)
                if data.get("token") != token:
                    raise RuntimeError("渲染进程启动前帧锁有变")
                save(owner, dict(data, blender_pid=pid))

        error = None
        try:
            invoke(
                dict(
                    action="render",
                    file=str(task.src),
                    size=task.size,
                    preset=j["preset"],
                    device=j["device"],
                    fps=j.get("fps"),
                    version=j.get("version"),
                    reserve=reserve,
                    batch=batch,
                ),
                base,
                on_start=launched,
            )
        except (OSError, ValueError, RuntimeError) as e:
            error = e
        elapsed = time.monotonic() - started
        task.check_inputs(fast=True)
        ready = {}
        for n, token in held.items():
            if not owned(task, n, token):
                raise RuntimeError(f"{task.name} 第 {n} 帧锁已改变，停止写回")
            path = task.paths(n)[2] / "frame.ready"
            if path.is_file():
                ready[n] = read(path)
        # Amortize only process and scene overhead. A failed batch's uncompleted
        # frame time is not attributed to the successful frames.
        overhead = (
            max(0, elapsed - sum(x["total_s"] for x in ready.values())) / len(held)
            if not error
            else 0
        )
        peak = None
        with base.with_suffix(".log").open(errors="replace") as f:
            for line in f:
                match = re.search(r"Peak ([0-9.]+)M", line)
                if match:
                    peak = max(peak or 0, float(match.group(1)))
        for n, info in ready.items():
            out, meta, lock = task.paths(n)
            temp = lock / ("frame" + task.ext)
            if info["size"] != task.size or not temp.stat().st_size:
                raise ValueError("空帧或尺寸不符")
            info.update(
                wall_s=info["total_s"] + overhead,
                blender_peak_MiB=peak,
                namespace=task.directory.name,
                node=node,
                frame=n,
                bytes=temp.stat().st_size,
                sha256=digest(temp),
                batch=base.name,
            )
            temp.replace(out)
            save(meta, info)
            print(task.name, n, "OK", node, flush=True)
        if error:
            raise error
        if len(ready) != len(held):
            raise RuntimeError("批渲染没有返回全部帧")
        base.with_suffix(".json").unlink(missing_ok=True)
        return len(ready)
    finally:
        release(task, held)


def execute(root, tasks, args):
    if not tasks:
        raise ValueError("无渲染镜头；纯模型任务直接使用 pack")
    if not 1 <= args.workers <= 16 or not 1 <= args.chunk <= 128 or args.limit < 0:
        raise ValueError("workers 须为 1–16，chunk 为 1–128，limit 不能为负数")
    try:
        index, parts = map(int, args.shard.split("/"))
        if not 1 <= index <= parts:
            raise ValueError
    except ValueError:
        raise ValueError("分片写成 1/2、2/2 等，从 1 开始") from None
    if args.reserve_gib < 0:
        raise ValueError("磁盘预留不可为负")
    reserve = args.reserve_gib * 2**30
    started = time.monotonic()
    count = scheduled = 0
    errors = []
    pending = {}

    def harvest():
        nonlocal count
        for fut in cf.wait(pending, return_when=cf.FIRST_COMPLETED).done:
            name = pending.pop(fut)
            try:
                count += fut.result()
            except Exception as exc:
                errors.append(f"{name}: {exc}")

    with cf.ThreadPoolExecutor(max_workers=args.workers) as executor:
        for task in tasks:
            if errors or (args.limit and scheduled >= args.limit):
                break
            task.directory.mkdir(parents=True, exist_ok=True)
            seq = sample_frames(task) if args.action == "pilot" else task.frames
            # Partition by frame index, never by the count of unrendered frames.
            seq = seq[index - 1 :: parts]
            it = iter(seq)
            while not errors and (not args.limit or scheduled < args.limit):
                if len(pending) >= args.workers:
                    harvest()
                    if errors:
                        break
                if shutil.disk_usage(root).free < reserve:
                    errors.append(f"低于预留空间 {args.reserve_gib} GiB")
                    break
                held = {}
                try:
                    for n in it:
                        token = claim(task, n, args.node)
                        if token:
                            held[n] = token
                            scheduled += 1
                            if len(held) >= args.chunk or (
                                args.limit and scheduled >= args.limit
                            ):
                                break
                    if not held:
                        break
                    fut = executor.submit(render_group, task, held, args.node, reserve)
                    pending[fut] = task.name
                except BaseException:
                    release(task, held)
                    raise
        while pending:
            harvest()
    for task in tasks:
        task.check_inputs()
    event(
        root,
        args.action,
        node=args.node,
        pool=args.pool,
        shard=args.shard,
        workers=args.workers,
        chunk=args.chunk,
        claimed=scheduled,
        successful_batches_frames=count,
        elapsed_s=round(time.monotonic() - started, 3),
        errors=errors,
    )
    if errors:
        raise RuntimeError("\n".join(errors))
    print(f"本次完成 {count} 帧。整体结果由 status 校验。")


def collect(root, tasks, other, node, expected_frames=None):
    """Import only verified frames in matching namespaces. Never execute remote code."""
    if other is None:
        raise ValueError("通过 --from-dir 指定另一台机器的项目副本")
    other = other.resolve()
    if other == root or not (other / "renders").is_dir():
        raise ValueError("请提供不同的渲染项目目录")
    copied = same = 0
    for task in tasks:
        src = inside(other, "renders/" + task.directory.name)
        if not src.is_dir():
            continue
        task.directory.mkdir(exist_ok=True, parents=True)
        for n in task.frames if expected_frames is None else expected_frames:
            if n not in task.frames:
                raise ValueError("接收帧超出任务范围")
            out, meta, lock = task.paths(n)
            remote = task.valid(n, src)
            if not remote:
                if (src / out.name).exists() or (src / meta.name).exists():
                    raise ValueError(f"外部副本不完整或校验失败：{src / out.name}")
                continue
            local = task.valid(n)
            if local:
                if local["sha256"] != remote["sha256"]:
                    raise ValueError(f"{task.name} 第 {n} 帧冲突，保留两份原件")
                same += 1
                continue
            token = claim(task, n, node)
            if not token:
                raise RuntimeError(f"本机第 {n} 帧正在写入，请稍后重试")
            try:
                tmp = lock / "incoming"
                shutil.copyfile(src / out.name, tmp)
                if digest(tmp) != remote["sha256"] or not owned(task, n, token):
                    raise ValueError("传输期间内容或锁发生变化")
                tmp.replace(out)
                save(meta, remote)
                copied += 1
            finally:
                release(task, {n: token})
    if not same + copied:
        raise ValueError("无匹配帧，核对任务表、依赖和工程版本")
    event(root, "collect", copied=copied, identical=same)
    print(f"校验导入 {copied} 帧，跳过相同帧 {same}")
