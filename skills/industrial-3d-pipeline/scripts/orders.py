"""Construct a new job from a packed .blend without modifying the original."""

import csv
import shutil
import tempfile
import time
from pathlib import Path

from core import (
    blender,
    digest,
    event,
    init,
    inside,
    invoke,
    label,
    load_tasks,
    read,
    save,
)

STATIC = {"obj", "fbx"}
SUPPORTED = {"glb", "blend", "png", "mp4", "exr", "stl"} | STATIC
MOVING = {"mp4", "exr"}
ACTIONS = {
    "mp4": "核帧数、尺寸、帧率、连续解码与构图",
    "png": "核像素尺寸、材质和展示角度",
    "exr": "核半精度图像序列、帧号、色彩空间",
    "glb": "重导入，核对模型结构、尺寸与动画",
    "stl": "单壳网格按毫米回读，另核切片、壁厚与配合",
    "obj": "按米回读静态三角网格，无材质或 MTL",
    "fbx": "按物理尺寸回读静态网格，无材质、绑定、层级或动画",
    "blend": "重开独立工程，复核引用与可编辑性",
}


def request(root):
    p = inside(root, "order.json")
    if not p.exists():
        return None
    order = read(p)
    if not isinstance(order, dict):
        raise ValueError("order.json 应为对象")
    label(order["id"])
    label(order["revision"])
    items = order.get("deliver")
    if not isinstance(items, list) or not items:
        raise ValueError("请填写交付项 deliver")
    names = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("交付项必须是对象")
        fmt = label(item["format"])
        if fmt != fmt.lower():
            raise ValueError("格式请使用小写")
        if fmt in STATIC and order.get("geometry_only") is not True:
            raise ValueError("OBJ/FBX 需明确 geometry_only 为 true")
        job = item.get("job", "")
        if fmt in MOVING | {"png"}:
            label(job)
        k = (fmt, job if fmt in MOVING | {"png"} else "")
        if k in names:
            raise ValueError(f"重复交付项 {k}")
        names.add(k)
    return order


def inspect_source(root, src):
    info = invoke(
        dict(action="audit", file=str(src)),
        inside(root, "reports") / f"source-{time.time_ns()}",
    )
    if info["external"]:
        raise ValueError(
            "需独立打包的工程，仍有外部引用："
            + ", ".join(info["external"][:4])
            + "。请在副本中打包资源，或按 init 自管工程和依赖。"
        )
    return info


def stage(project, args):
    init(project)
    demo = args.action == "showcase"
    src = project / "source/model.blend"
    if demo:
        blender("showcase.py", str(src), project / "reports/showcase.log")
    else:
        if (
            args.source is None
            or args.source.suffix.lower() != ".blend"
            or not args.source.is_file()
        ):
            raise ValueError("请通过 --source 提供一个已打包的 .blend")
        shutil.copyfile(args.source, src)
    info = inspect_source(project, src)
    formats = args.formats or (["mp4", "png", "glb", "blend"] if demo else ["mp4"])
    collection = args.collection or ("Product" if demo else None)
    if set(formats) & ({"glb", "stl"} | STATIC) and (
        not collection or collection not in info["collections"]
    ):
        raise ValueError(
            f"模型交换请明确指定 --collection。现有集合 {info['collections']}"
        )
    if set(formats) & STATIC and not args.geometry_only:
        raise ValueError(
            "确认只交静态几何后加 --geometry-only。需要材质、层级、骨架或动作则另走专业验证"
        )
    if args.audio and "mp4" not in formats:
        raise ValueError("音轨需要 MP4 交付项")
    if args.audio:
        if args.audio.suffix.lower() not in (".wav", ".m4a", ".mp3", ".aac", ".flac"):
            raise ValueError("不支持的音频格式")
        audio = "source/audio" + args.audio.suffix.lower()
        shutil.copyfile(args.audio, project / audio)
    order = dict(
        id=label(args.id or ("SAMPLE-01" if demo else project.name)),
        revision=label(args.revision),
        industry=args.industry or ("工业装备" if demo else "待确认"),
        purpose=args.purpose or ("拆解演示样件，不用于生产设计" if demo else "待确认"),
        model="source/model.blend",
        collection=collection,
        deliver=[],
    )
    if set(formats) & STATIC:
        order["geometry_only"] = True
    jobs = []
    start, end = args.frames or info["frames"]
    if args.still is not None and not start <= args.still <= end:
        raise ValueError("海报帧超出帧段")
    if any(f in MOVING | {"png"} for f in formats) and not info["camera"]:
        raise ValueError("视频和图片需要相机")

    def shot(name, mode, a, b):
        j = dict(
            id=name,
            file=order["model"],
            start=a,
            end=b,
            preset=mode,
            pool=label(args.pool),
            revision=order["revision"],
            device=args.device if mode != "preview" else "CPU",
            version=info["version"],
        )
        if args.size:
            j["size"] = args.size
        if demo and name == "poster" and not args.size:
            j["size"] = [1280, 720]
        jobs.append(j)

    if set(formats) & MOVING:
        mode = args.preset or ("trial" if "exr" in formats else "preview")
        if "exr" in formats and mode == "preview":
            raise ValueError("EXR 交付请选择 trial 或 final")
        shot("motion", mode, start, end)
    if "png" in formats:
        still = args.still if args.still is not None else (start + end) // 2
        shot(
            "poster",
            "trial" if demo or jobs else (args.preset or "trial"),
            still,
            still,
        )
    rows = []
    for fmt in formats:
        label(fmt)
        item = {"format": fmt}
        if fmt in MOVING:
            item["job"] = "motion"
        if fmt == "png":
            item["job"] = "poster"
        if fmt == "mp4" and args.audio:
            item["audio"] = audio
        order["deliver"].append(item)
        available = fmt in SUPPORTED
        rows.append(
            [
                order["id"] + "-" + fmt,
                order["industry"],
                item.get("job", "model"),
                "Blender " + info["version"] if available else "目标原生软件待核",
                args.pool if available else "外部专业节点",
                order["revision"],
                "交付回读" if available else "外部制作",
                fmt,
                ACTIONS.get(fmt, "在约定软件中试开、修改、重建并留证"),
                "待制作" if available else "待接入",
                "",
            ]
        )
    save(project / "order.json", order)
    save(project / "jobs.json", jobs)
    request(project)
    load_tasks(project)
    with (project / "routing.csv").open("a", newline="", encoding="utf8") as f:
        csv.writer(f).writerows(
            [
                [
                    ("'" + str(v)) if str(v).startswith(("=", "+", "-", "@")) else v
                    for v in row
                ]
                for row in rows
            ]
        )
    with (project / "brief.md").open("a", encoding="utf8") as f:
        f.write(
            f"\n## {order['id']} · {order['revision']}\n\n行业：{order['industry']}。用途：{order['purpose']}。\\n".replace(
                "\\n", "\n"
            )
        )
        f.write(
            "申请成果："
            + "、".join(formats)
            + "。具体目标软件、精度、交付时间及回款节点按订单补齐。\n"
        )
    event(
        project,
        "intake",
        order=order["id"],
        model_sha256=digest(src),
        formats=formats,
        version=info["version"],
    )


def create(root, args):
    if root.exists():
        raise ValueError("建单需要一个新目录，不会覆盖已有工程")
    if args.action == "order" and not args.id:
        args.id = label(root.name)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".intake-") as tmp:
        path = Path(tmp) / "project"
        stage(path, args)
        if root.exists():
            raise FileExistsError(root)
        path.rename(root)
    print(root / "order.json")
