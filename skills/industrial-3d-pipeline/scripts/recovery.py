"""Inspect frame leases. Only an explicit request can quarantine a stale lock."""

import math
import os
import re
import socket
import time

from core import event, inside, read


def alive(pid):
    if type(pid) is not int or not 0 < pid < 2**31:
        return None
    # os.kill(..., 0) is not a liveness probe on Windows.
    if os.name != "posix":
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError):
        return None
    return True


def inspect(path):
    if path.is_symlink() or not path.is_dir() or (path / "owner.json").is_symlink():
        raise ValueError("帧锁缺失或是链接，未改动")
    owner = read(path / "owner.json")
    if not isinstance(owner, dict) or not re.fullmatch(
        "[0-9a-f]{32}", str(owner.get("token", ""))
    ):
        raise ValueError("锁记录不完整，请在原机器核对")
    start = owner.get("start")
    if type(start) not in (float, int) or not math.isfinite(start) or start < 0:
        raise ValueError("锁时间异常")
    age = (time.time() - start) / 60
    if owner.get("host") != socket.gethostname():
        state = "非本机或主机未知"
    else:
        pids = [alive(owner.get(k)) for k in ("pid", "blender_pid")]
        if any(pids):
            state = "进程仍在运行"
        elif None in pids:
            state = "进程状态无法判断"
        else:
            state = "本机两个进程已停止"
    return owner, age, state


def inspect_locks(tasks):
    total = 0
    for task in tasks:
        for lock in sorted(task.directory.glob("*.lock")):
            total += 1
            try:
                owner, age, state = inspect(lock)
                print(
                    task.name,
                    lock.stem,
                    owner.get("node"),
                    str(round(age, 1)) + " 分钟",
                    state,
                )
            except (ValueError, OSError) as exc:
                print(task.name, lock.stem, str(exc))
    if not total:
        print("当前任务无帧锁")


def recover(root, task, args):
    n = args.frame
    if n not in task.frames or args.min_age_minutes < 1:
        raise ValueError("需指定有效帧和至少 1 分钟的等待时间")
    lock = task.paths(n)[2]
    owner, age, state = inspect(lock)
    if owner.get("node") != args.node:
        raise ValueError("锁不属于指定的节点")
    if state != "本机两个进程已停止":
        raise ValueError(state + "，不能隔离帧锁")
    if age < args.min_age_minutes:
        raise ValueError("锁龄不足，暂不处理")
    archive = inside(root, "reports/retired-locks")
    archive.mkdir(exist_ok=True, parents=True)
    dest = archive / f"{task.directory.name}-{n:06}-{owner['token']}"
    latest, _, now = inspect(lock)
    if dest.exists() or latest != owner or now != state:
        raise ValueError("锁已变化，请重新检查")
    lock.rename(dest)
    event(root, "recover", job=task.name, frame=n, node=args.node, retired=dest.name)
    print("已保留原锁和临时帧，可执行续渲", dest)
