"""Create per-node portable queues for pre-authorized, packed Blender projects."""

import argparse
import shutil
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

import farm
import orders
from core import DEVICES, digest, event, inside, label, load_tasks, read, save
from reporting import report


def unique(values):
    seen = set()
    for s in values:
        key = label(s).casefold()
        if key in seen:
            raise ValueError(f"编号重复 {s}")
        seen.add(key)
    if not seen:
        raise ValueError("清单为空")


def sources(file):
    data = read(file)
    machines = data["nodes"]
    only = data["orders"]
    if not isinstance(machines, list) or not isinstance(only, list):
        raise ValueError("nodes 与 orders 需为列表")
    unique(x["id"] for x in machines)
    unique(row["alias"] for row in only)
    nodes = {m["id"]: m for m in machines}
    for k, node in nodes.items():
        if not isinstance(node["pools"], list) or not isinstance(node["devices"], list):
            raise ValueError(k)
        unique(node["pools"])
        if (
            type(node.get("workers", 1)) is not int
            or not 1 <= node.get("workers", 1) <= 16
        ):
            raise ValueError(k)
        if not set(node["devices"]) <= set(DEVICES) or not node["version"]:
            raise ValueError(k)
    projects = {}
    for row in only:
        path = (file.parent / row["project"]).expanduser().resolve()
        alias = row["alias"]
        allow = row.get("allowed")
        if not isinstance(allow, list) or not allow or not set(allow) <= set(nodes):
            raise ValueError(f"{alias} 必须明确列出允许的节点")
        unique(allow)
        if path in [v[0] for v in projects.values()]:
            raise ValueError(f"重复的工程路径 {alias}")
        projects[alias] = (path, allow)
    return nodes, projects


def schedule(file, check=False):
    nodes, projects = sources(file)
    alloc = {k: [] for k in nodes}
    tasks = {}
    for alias, (path, allow) in projects.items():
        o = orders.request(path)
        if o is None or o.get("model") != "source/model.blend":
            raise ValueError("离线派单只接受独立打包的标准订单")
        source = inside(path, o["model"])
        for t in load_tasks(path):
            j = t.job
            if (
                t.src != source
                or j["file"] != o["model"]
                or j.get("dependencies")
                or not j.get("version")
            ):
                raise ValueError(
                    f"{alias}/{t.name} 须为独立、锁定 Blender 版本的标准工程"
                )
            tasks[(alias, t.name)] = t
            eligible = sorted(
                k
                for k, m in nodes.items()
                if k in allow
                and j["device"] in m["devices"]
                and j["pool"] in m["pools"]
                and j["version"] == m["version"]
            )
            if not eligible:
                raise ValueError(f"没有匹配设备、版本与授权的节点 {alias}/{t.name}")
            eligible = eligible[: len(t.frames)]
            for i, node in enumerate(eligible):
                alloc[node].append(
                    dict(
                        alias=alias,
                        job=t.name,
                        namespace=t.directory.name,
                        shard=f"{i + 1}/{len(eligible)}",
                        frames=len(t.frames[i :: len(eligible)]),
                    )
                )
        if check:
            info = orders.inspect_source(path, source)
            if info["unbaked"] or not info["camera"]:
                raise ValueError(f"{alias} 缺相机或模拟未烘焙")
            if any(
                info["version"] != t.job["version"]
                for (a, _), t in tasks.items()
                if a == alias
            ):
                raise ValueError(f"{alias} 主机审查版本不符")
    if not tasks:
        raise ValueError("无待分配渲染任务")
    return nodes, projects, {k: v for k, v in alloc.items() if v}, tasks


def split(file, dest):
    if dest.exists():
        raise FileExistsError(f"需要新的派单目录 {dest}")
    nodes, projects, alloc, tasks = schedule(file, True)
    if any(dest.is_relative_to(p) for p, _ in projects.values()):
        raise ValueError("派单目录请设在原始项目之外")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".dispatch-") as tmp:
        stage = Path(tmp) / "queue"
        stage.mkdir()
        for name, assign in alloc.items():
            folder = stage / name
            folder.mkdir()
            save(
                folder / "assignment.json",
                dict(node=name, workers=nodes[name].get("workers", 1), assign=assign),
            )
            for alias in sorted({v["alias"] for v in assign}):
                matches = [v for v in assign if v["alias"] == alias]
                p = folder / alias
                for sub in ["source", "reports", "renders"]:
                    (p / sub).mkdir(parents=True)
                selected = [tasks[alias, v["job"]] for v in matches]
                for t in selected:
                    t.check_inputs()
                save(p / "jobs.json", [t.job for t in selected])
                shutil.copyfile(selected[0].src, p / "source/model.blend")
                if {t.directory.name for t in load_tasks(p)} != {
                    v["namespace"] for v in matches
                }:
                    raise ValueError(f"{name} 复制后输入校验未通过")
            print(
                name,
                "·",
                sum(v["frames"] for v in assign),
                "帧",
                ", ".join(
                    v["alias"] + "/" + v["job"] + " " + v["shard"] for v in assign
                ),
            )
        save(stage / "dispatch.json", dict(queue_sha256=digest(file), nodes=alloc))
        stage.rename(dest)
    for alias, (root, _) in projects.items():
        event(
            root,
            "split",
            assign={
                k: [z for z in a if z["alias"] == alias]
                for k, a in alloc.items()
                if any(z["alias"] == alias for z in a)
            },
        )
    print("只向对应节点传送各自的目录，不含私有队列表。", dest)


def work(folder, args):
    meta = read(folder / "assignment.json")
    node = label(meta["node"])
    if node != args.node:
        raise ValueError(f"此副本分配给 {node}，节点不匹配")
    if type(meta["workers"]) is not int:
        raise ValueError("并发值不正确")
    for a in meta["assign"]:
        root = inside(folder, label(a["alias"]))
        tasks = load_tasks(root, only=label(a["job"]))
        task = tasks[0]
        if task.directory.name != a["namespace"]:
            raise ValueError(f"{task.name} 传输后版本变化")
        farm.audit(root, tasks)
        farm.execute(
            root,
            tasks,
            Namespace(
                action="run",
                pool=task.job["pool"],
                node=node,
                workers=meta["workers"],
                chunk=args.chunk,
                shard=a["shard"],
                limit=0,
                reserve_gib=args.reserve_gib,
            ),
        )
    print("当前节点已扫描分配帧。合并后由主控执行整体状态校验。")


def merge(file, folder):
    _, projects, alloc, tasks = schedule(file)
    data = read(inside(folder, "assignment.json"))
    node = label(data["node"])
    if node not in alloc or data["assign"] != alloc[node]:
        raise ValueError("分片与当前主队列不同，未归并")
    for item in data["assign"]:
        alias = item["alias"]
        task = tasks[alias, item["job"]]
        root = projects[alias][0]
        source = inside(folder, alias)
        i, n = map(int, item["shard"].split("/"))
        expected = task.frames[i - 1 :: n]
        frame_dir = inside(source, "renders/" + task.directory.name)
        if any((task.valid(k, frame_dir) or {}).get("node") != node for k in expected):
            raise ValueError(f"{alias}/{task.name} 副本仍有缺帧或损坏，先在该副本续渲")
        extra = [
            f
            for f in frame_dir.glob("*" + task.ext)
            if f.stem.isdigit() and int(f.stem) not in expected
        ]
        if extra:
            raise ValueError("副本包含其他节点的帧，请先核实包来源")
        farm.collect(root, [task], source, node, expected)
    for alias in sorted({v["alias"] for v in data["assign"]}):
        path = projects[alias][0]
        report(path, load_tasks(path))


def main():
    p = argparse.ArgumentParser(
        description="把多单派给允许的机器。无远程连接、自动上传或计费功能"
    )
    subs = p.add_subparsers(dest="op", required=True)
    for name in ("split", "merge", "work"):
        q = subs.add_parser(name)
        if name != "work":
            q.add_argument("queue", type=Path)
        q.add_argument("folder", type=Path)
        if name == "work":
            q.add_argument("--node", required=True)
            q.add_argument("--reserve-gib", default=20, type=int)
            q.add_argument("--chunk", default=8, type=int)
    a = p.parse_args()
    folder = a.folder.expanduser().resolve()
    if a.op == "work":
        work(folder, a)
    else:
        file = a.queue.expanduser().resolve()
        (split if a.op == "split" else merge)(file, folder)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, KeyError, OSError, TypeError) as e:
        print(f"未完成 · {e}", file=sys.stderr)
        sys.exit(2)
