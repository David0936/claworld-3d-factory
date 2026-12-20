"""Validate each namespace and price observed machine time separately from elapsed time."""

import html
import shutil
import statistics
import time
from collections import Counter

from core import inside, save
from orders import SUPPORTED, request


def inspect_job(task):
    counts = Counter()
    versions = set()
    rates = set()
    seconds = []
    lengths = []
    peaks = []
    missing = busy = 0
    examples = []
    for n in task.frames:
        info = task.valid(n)
        if task.paths(n)[2].exists():
            busy += 1
        if info is None:
            missing += 1
            if len(examples) < 16:
                examples.append(n)
            continue
        versions.add(info["version"])
        rates.add(info["fps"])
        counts[str(info.get("node", "unknown"))] += 1
        lengths.append(info["bytes"])
        seconds.append(info["wall_s"])
        if info.get("blender_peak_MiB") is not None:
            peaks.append(info["blender_peak_MiB"])
    j = task.job
    conflicts = []
    if len(versions) > 1 or (
        versions and j.get("version") and j["version"] not in versions
    ):
        conflicts.append("Blender 版本不一致")
    if len(rates) > 1:
        conflicts.append("帧率不一致")
    total = len(task.frames)
    return dict(
        id=task.name,
        pool=j["pool"],
        preset=j["preset"],
        device=j["device"],
        size=task.size,
        namespace=task.directory.name,
        frames=total,
        done=total - missing,
        missing=missing,
        missing_first=examples,
        busy=busy,
        conflicts=conflicts,
        versions=sorted(versions),
        fps=next(iter(rates)) if len(rates) == 1 else None,
        nodes=dict(counts),
        measured_seconds=sum(seconds) if seconds else None,
        estimated_total_seconds=statistics.mean(seconds) * total if seconds else None,
        estimated_extra_bytes=round(statistics.mean(lengths) * missing)
        if lengths
        else None,
        blender_peak_MiB=max(peaks, default=None),
        ok=not (missing or busy or conflicts),
    )


def summary(root, tasks):
    o = request(root)
    jobs = [inspect_job(t) for t in tasks]
    external = (
        sorted({d["format"] for d in o["deliver"] if d["format"] not in SUPPORTED})
        if o
        else []
    )
    return dict(
        jobs=jobs,
        free_bytes=shutil.disk_usage(root).free,
        needs_external=external,
        frames_complete=all(j["ok"] for j in jobs),
        utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )


def present(stats):
    for j in stats["jobs"]:
        print(
            j["id"],
            j["pool"],
            f"{j['done']}/{j['frames']}",
            f"占用 {j['busy']}",
            " ".join(j["conflicts"]),
            f"缺失或损坏前16帧 {j['missing_first']}" if j["missing"] else "",
        )
    if not stats["jobs"]:
        print("此订单不需要渲染，模型仍须通过 pack 回读验证。")
    if stats["needs_external"]:
        print("仍需外部交付", ", ".join(stats["needs_external"]))


def report(root, tasks):
    stats = summary(root, tasks)
    dest = inside(root, "reports/production.json")
    save(dest, stats)
    present(stats)

    def fmt(x, d=1):
        return "待采样" if x is None else f"{x / d:.2f}"

    def esc(text):
        return html.escape(str(text))

    rows = []
    for j in stats["jobs"]:
        values = [
            j["id"],
            j["pool"],
            j["preset"],
            j["device"],
            "×".join(map(str, j["size"])),
            f"{j['done']}/{j['frames']}",
            j["busy"],
            fmt(j["measured_seconds"]),
            fmt(j["estimated_total_seconds"], 3600),
            fmt(j["estimated_extra_bytes"], 2**20),
            ", ".join(f"{k} × {v}" for k, v in j["nodes"].items()),
            " ".join(j["conflicts"]) or ("帧完整" if j["ok"] else "待续渲或解锁"),
        ]
        rows.append("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in values) + "</tr>")
    body = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>三维生产进度</title>
    <style>body{font:15px/1.6 system-ui;background:#f2f6fa;color:#132c3c;margin:5%}
    table{background:white;border-collapse:collapse;width:100%}th{background:#12364a;color:white}
    td,th{text-align:left;padding:12px;border-bottom:1px solid #dee7ec;white-space:nowrap}h1{font-size:28px}section{overflow:auto}</style>"""
    body += f"<h1>三维生产进度</h1><p>{esc(stats['utc'])} · 本地可用 {fmt(stats['free_bytes'], 2**30)} GiB</p>"
    body += (
        "<section><table><tr>"
        + "".join(
            f"<th>{x}</th>"
            for x in "镜头 任务池 预设 设备 画幅 完成 占用 实测机器秒 预计总机时(h) 预计新增(MiB) 节点 状态".split()
        )
        + "</tr>"
        + "".join(rows)
        + "</table></section>"
    )
    if stats["needs_external"]:
        body += (
            "<p>待用目标软件制作及复验　"
            + esc(", ".join(stats["needs_external"]))
            + "</p>"
        )
    body += "<p>机时按同一镜头的有效帧均值外推，包含进程开销。并发机器秒会累加，不能当作交期或云端账单。磁盘估算仅含待渲帧。帧完整后仍需验图、回读和交付确认。</p></html>"
    dest.with_suffix(".html").write_text(body, encoding="utf8")
    print(dest)
    return stats
