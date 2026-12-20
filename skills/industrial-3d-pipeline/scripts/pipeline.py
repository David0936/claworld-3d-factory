"""One entry point for local, shared and offline production jobs."""

import argparse
import socket
import sys
from pathlib import Path

import farm
import orders
import reporting
from core import DEVICES, SIZES, S, init, inside, invoke, load_tasks


def arguments():
    parser = argparse.ArgumentParser(
        description="三维生产、分派与交付。对每个子命令使用 -h 查看参数。"
    )
    subs = parser.add_subparsers(dest="action", required=True)
    commands = {
        "init": "初始化手工项目",
        "ledger": "在私有目录生成空白结算账本",
        "demo": "在 init 项目创建四帧样例",
        "order": "用已打包的 .blend 建立独立订单",
        "showcase": "创建原创拆解演示订单",
        "plan": "列出任务池和镜头",
        "audit": "实际打开文件核对依赖和设备",
        "pilot": "试渲首、中、相邻和末帧",
        "run": "按帧段并行续渲",
        "work": "兼容单帧工人",
        "collect": "合并其他副本的校验合格帧",
        "locks": "检查遗留锁和进程状态",
        "recover": "在原主机上隔离已停止进程留下的单帧锁",
        "status": "校验当前帧，缺失返回 1",
        "report": "生成本地进度和机时报告",
        "pack": "按订单白名单出包并回读",
        "verify": "重新校验已交付 ZIP 路径和内容",
        "journal": "复核交付包、本机出包记录和展开文件，登记项目变更",
    }
    for action, help_text in commands.items():
        p = subs.add_parser(action, help=help_text, description=help_text)
        p.add_argument(
            "directory", type=Path, metavar="ZIP" if action == "verify" else "PROJECT"
        )
        if action == "journal":
            p.add_argument("--revision", help="默认读取订单当前修订号")
            p.add_argument("--change", required=True, help="修改内容及依据")
            p.add_argument("--pending", required=True, help="待确认和未测范围")
            p.add_argument("--rollback", required=True, help="恢复点或首版说明")
        if action in ("order", "showcase"):
            if action == "order":
                p.add_argument("--source", type=Path, required=True)
            p.add_argument(
                "--formats",
                nargs="+",
                type=str.lower,
                metavar="FORMAT",
                help="例如 png mp4 glb blend exr。外部格式只登记分流",
            )
            p.add_argument("--id")
            p.add_argument("--revision", default="1")
            p.add_argument("--industry")
            p.add_argument("--purpose")
            p.add_argument("--collection", help="只将指定集合导出为模型")
            p.add_argument(
                "--geometry-only",
                action="store_true",
                help="明确接受 OBJ/FBX 仅交静态三角网格，无材质、绑定、层级或动画",
            )
            p.add_argument("--audio", type=Path)
            p.add_argument("--frames", nargs=2, type=int, metavar=("START", "END"))
            p.add_argument("--still", type=int)
            p.add_argument("--pool", default="local")
            p.add_argument("--device", choices=DEVICES, default="CPU")
            p.add_argument("--size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"))
            p.add_argument("--preset", choices=list(SIZES))
        if action in ("audit", "status", "plan", "run", "work", "pilot", "collect"):
            p.add_argument(
                "--pool",
                default="local" if action in ("run", "work", "pilot") else None,
            )
            p.add_argument("--job", help="仅处理指定镜头")
        if action in ("run", "work", "pilot", "collect"):
            p.add_argument("--node", default=socket.gethostname())
        if action == "recover":
            p.add_argument("--job", required=True)
            p.add_argument("--node", required=True)
            p.add_argument("--frame", required=True, type=int)
            p.add_argument("--min-age-minutes", default=30, type=int)
        if action in ("run", "work", "pilot"):
            p.add_argument(
                "--limit", type=int, default=0, help="最多领取的帧数，0 为全部"
            )
            p.add_argument("--workers", type=int, default=1)
            p.add_argument("--chunk", type=int, default=1 if action == "work" else 8)
            p.add_argument("--shard", default="1/1", help="离线副本分片，例如 1/2")
            p.add_argument("--reserve-gib", type=int, default=20)
        if action == "collect":
            p.add_argument("--from-dir", type=Path, required=True)
    return parser.parse_args()


def main():
    args = arguments()
    a = args.action
    root = args.directory.expanduser().resolve()
    if a == "ledger":
        root.mkdir(parents=True, exist_ok=True)
        dest = root / "三维商单结算台账.xlsx"
        data = (S.parent / "templates/settlement.xlsx").read_bytes()
        with dest.open("xb") as f:
            f.write(data)
        print(dest)
        return
    if a == "init":
        init(root)
        print(root)
        return
    if a in ("order", "showcase"):
        return orders.create(root, args)
    if a == "journal":
        from journal import record

        print(*record(root, args.revision, args.change, args.pending, args.rollback))
        return
    if a == "verify":
        from deliver import verify

        print("已校验", len(verify(root)["files"]), "个文件", root)
        return
    if a == "demo":
        src = inside(root, "source/demo.blend")
        if src.exists():
            raise FileExistsError(src)
        print(invoke(dict(action="demo", file=str(src)), inside(root, "reports/demo")))
        return
    tasks = load_tasks(root, getattr(args, "pool", None), getattr(args, "job", None))
    if a == "plan":
        for t in tasks:
            print(
                t.name,
                t.job["pool"],
                t.job["preset"],
                t.job["device"],
                t.size,
                len(t.frames),
                "帧",
                t.directory.name,
            )
        o = orders.request(root)
        if o:
            for d in o["deliver"]:
                print(d["format"], orders.ACTIONS.get(d["format"], "等待原生工具完成"))
    elif a == "audit":
        if tasks:
            farm.audit(root, tasks)
        else:
            print(
                orders.inspect_source(root, inside(root, orders.request(root)["model"]))
            )
    elif a in ("work", "run", "pilot"):
        farm.execute(root, tasks, args)
        if a == "pilot":
            reporting.report(root, load_tasks(root))
    elif a == "collect":
        farm.collect(root, tasks, args.from_dir, args.node)
    elif a in ("locks", "recover"):
        from recovery import inspect_locks, recover

        if a == "locks":
            inspect_locks(tasks)
        else:
            recover(root, tasks[0], args)
    elif a == "status":
        stats = reporting.summary(root, tasks)
        reporting.present(stats)
        return 0 if stats["frames_complete"] else 1
    elif a == "report":
        reporting.report(root, tasks)
    elif a == "pack":
        from deliver import pack

        pack(root, tasks)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, TypeError, KeyError, OSError) as e:
        print(f"未完成 · {e}", file=sys.stderr)
        sys.exit(2)
