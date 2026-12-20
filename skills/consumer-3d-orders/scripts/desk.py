"""A private, offline register. No network, messages, payments or external accounts."""

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from pricing import assess, number, show

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
NAMES = {
    "lead": "待筛选",
    "asked": "补问中",
    "quoted": "已报价",
    "funded": "已托管",
    "making": "制作中",
    "preview": "样稿待确认",
    "revising": "返修中",
    "delivered": "已交付",
    "accepted": "已验收",
    "clearing": "待结算",
    "paid": "已到账",
    "dispute": "争议中",
    "cancelled": "已取消",
    "refunded": "已退款",
    "archived": "已归档",
    "passed": "未承接",
}
TRANS = {
    "lead": "asked quoted passed",
    "asked": "asked quoted passed",
    "quoted": "asked quoted funded passed cancelled",
    "funded": "making dispute cancelled refunded",
    "making": "preview delivered dispute refunded",
    "preview": "revising delivered dispute refunded",
    "revising": "preview delivered dispute refunded",
    "delivered": "accepted revising dispute refunded",
    "accepted": "clearing paid dispute refunded",
    "clearing": "paid dispute refunded",
    "paid": "archived dispute refunded",
    "dispute": "revising accepted cancelled refunded paid",
    "cancelled": "archived refunded",
    "refunded": "archived",
    "passed": "archived",
    "archived": "dispute refunded",
}
CHECKS = {
    "rights_confirmed": "素材、肖像和参考图的授权范围",
    "remote_only": "是否完全远程交文件",
    "proven_tools": "当前版本已验证的制作和回读能力",
    "platform_ready": "卖家或个人账号准入",
    "payout_ready": "本人所在地的提现资格与路径",
    "protected_payment": "平台安全交易或托管路径",
}
TEXT = {
    "title": "具体对象",
    "purpose": "用途",
    "inputs": "参考资料、比例和单位",
    "acceptance": "可核对的验收动作",
    "deadline": "时区、起算点和交期",
    "license": "个人、商用、转售、独占与展示授权",
}
FORMATS = {"png", "glb", "stl", "mp4", "blend", "exr", "obj", "fbx"}
SERVICES = {
    "asset": "展示资产",
    "image": "效果图",
    "motion": "动画",
    "print": "打印文件",
    "repair": "模型整理",
}
USES = {
    "personal": "个人使用",
    "commercial": "商业展示或内容创作",
    "resale": "模型或实物转售",
}
PRINT_TEXT = {
    "dimension_basis": "尺寸对应的部位或基准",
    "process": "打印工艺与材料",
    "parts": "分件、间隙与装配方式",
    "slicing": "切片、试印及返修由谁负责",
}


def scope_checks(b, fmts, needs, stop, tips):
    use = b.get("intended_use", "unknown")
    allowed = b.get("licensed_uses", [])
    if (
        use not in [*USES, "unknown"]
        or not isinstance(allowed, list)
        or any(k not in USES for k in allowed)
    ):
        raise ValueError("请按模板分别填写实际用途与许可用途")
    if use == "unknown":
        needs.append("实际使用类型，特别是是否转售数字文件或打印实物")
    if not allowed:
        needs.append("书面许可包含哪些用途")
    elif use != "unknown" and use not in allowed:
        stop.append("客户用途超出已确认的许可范围")
    if b.get("exclusive") is True and b.get("designer_resale") is True:
        needs.append("独占许可与设计方另行上架存在冲突，核双方书面约定")
    if b.get("designer_resale") is not True:
        tips.append("未确认设计方另行销售的权利，交付成果不进入售卖库")
    if b["platform"].strip().casefold() == "cgtrader":
        if b.get("exclusive") is None:
            needs.append("CGTrader 项目是否约定独占，买方用途与设计师的上架权分开确认")
        tips.append("项目素材只按合同范围使用，按平台条款核返还、销毁与留档要求")
    # Explicit fields decide scope. Textual warnings only trigger manual review.
    purpose = b.get("purpose", "")
    restricted = re.search(
        r"personal (?:use )?only|no resale|仅限?个?人?私用|仅限?个人|不得转售|禁止转售|不可转售",
        b.get("license", ""),
        re.I,
    )
    if (
        re.search(
            r"\b(?:resell|resale|reselling)\b|转售|出售成品|批量销售", purpose, re.I
        )
        and use != "resale"
    ):
        needs.append("用途文字涉及转售，核对实际使用类型与许可原文")
    if restricted and (
        use == "resale"
        or "resale" in allowed
        or re.search(
            r"\b(?:resell|resale|reselling)\b|转售|出售成品|批量销售", purpose, re.I
        )
    ):
        needs.append("许可文字有限制，核对是否可转售")
    if use == "resale":
        tips.append("分别约定实物销售、数字文件再分发、数量、地区和独占期限")
    if b["scope"] != "print_file" and b["service"] != "print" and "stl" not in fmts:
        return
    spec = b.get("print_spec", {})
    if not isinstance(spec, dict):
        raise ValueError("print_spec 请按模板填写")
    for k, title in PRINT_TEXT.items():
        if not isinstance(spec.get(k, ""), str):
            raise ValueError(f"{k} 请填文字")
        if not spec.get(k, "").strip():
            needs.append(title)
    for key, title in (
        ("dimension_mm", "至少一处已确认的基准尺寸（毫米）"),
        ("wall_mm", "按选定工艺确认的最小壁厚（毫米）"),
    ):
        v = number(spec.get(key), key)
        if v is None:
            needs.append(title)
        elif v <= 0:
            raise ValueError(title + "应为正数")
    tips.append(
        "按基准尺寸回读，再核最薄壁、可拆件、工艺和切片截图。未经实机验证不承诺打印成功"
    )


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def identifier(s):
    if not isinstance(s, str) or not re.fullmatch(r"[\w-]{1,70}", s):
        raise ValueError("编号限文字、数字、下划线和短横线")
    return s


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def write(path, text):
    tmp = path.with_name("." + uuid.uuid4().hex)
    try:
        tmp.write_text(text, encoding="utf8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def dumps(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def classify(b):
    if not isinstance(b, dict):
        raise ValueError("brief.json 需为对象")
    identifier(b["id"])
    if any(
        not isinstance(b.get(k), str) or not b[k].strip()
        for k in ("platform", "reference")
    ):
        raise ValueError("请填写平台和唯一项目编号")
    for k in [*TEXT, "platform", "reference"]:
        if not isinstance(b.get(k, ""), str):
            raise ValueError(f"{k} 需为文字")
    for k, options in {
        "buyer": ["unknown", "individual", "creator", "business"],
        "scope": ["unknown", "visual", "print_file", "regulated", "native", "physical"],
        "workflow": ["manual", "assisted", "generated"],
        "platform_ai": ["unknown", "allow", "forbid", "disclose"],
        "buyer_ai": ["unknown", "allow", "forbid", "disclose"],
        "service": SERVICES,
    }.items():
        if b[k] not in options:
            raise ValueError(f"{k} 可取 {', '.join(options)}")
    needs = []
    stop = []
    tips = []
    for k, title in TEXT.items():
        if not b.get(k, "").strip():
            needs.append(title)
    if b["buyer"] == "business":
        stop.append("企业采购转交负责人")
    if b["buyer"] == "unknown":
        needs.append("个人用途、个人创作还是企业采购")
    if b["scope"] == "unknown":
        needs.append("只做展示或数字文件，还是涉及生产、报审或实物")
    if b["scope"] in {"regulated", "native", "physical"}:
        stop.append(
            {
                "regulated": "涉及受监管成果，转给匹配资质的专业方",
                "native": "需目标软件原生工程，转专业制作验证",
                "physical": "含实物或现场履约，转线下核算",
            }[b["scope"]]
        )
    for key in [
        *CHECKS,
        "source_included",
        "geometry_only",
        "exclusive",
        "designer_resale",
    ]:
        if b.get(key) is not None and type(b[key]) is not bool:
            raise ValueError(f"{key} 只能填 true、false 或 null")
    for k, title in CHECKS.items():
        if b.get(k) is None:
            needs.append(title)
        elif not b[k]:
            stop.append(title + "未满足")
    if not isinstance(b["formats"], list):
        raise ValueError("formats 用数组")
    fmts = [identifier(f) for f in b["formats"]]
    if len(set(fmts)) != len(fmts) or any(x != x.lower() for x in fmts):
        raise ValueError("后缀请小写且不重复")
    if not fmts:
        needs.append("文件清单、目标软件版本和测试方式")
    if set(fmts) - FORMATS:
        stop.append("需外部格式首件验证 " + ", ".join(sorted(set(fmts) - FORMATS)))
    if set(fmts) & {"fbx", "obj"}:
        if b.get("geometry_only") is None:
            needs.append("买方能否接收只含静态几何的 OBJ/FBX，需明确单位与软件")
        elif not b["geometry_only"]:
            stop.append("OBJ/FBX 需材质、层级、绑定或动画，转专业首件验证")
        else:
            tips.append("OBJ/FBX 仅静态网格。核目标软件尺寸、UV、轴向和面数")
    if b.get("source_included") is None:
        needs.append("是否交可编辑工程")
    elif b["source_included"] != ("blend" in fmts):
        stop.append("源文件授权与 BLEND 清单不一致")
    if b.get("revision_rounds") is None:
        needs.append("所含修改轮数")
    elif type(b["revision_rounds"]) is not int or not 0 <= b["revision_rounds"] <= 100:
        raise ValueError("改稿次数请填 0–100 的整数")
    if b["workflow"] != "manual":
        for k, title in [("platform_ai", "平台"), ("buyer_ai", "客户")]:
            if b[k] == "unknown":
                needs.append(title + "的 AI 使用条件")
            if b[k] == "forbid":
                stop.append(title + "禁止当前 AI 制作方式")
            if b[k] == "disclose":
                tips.append(title + "要求说明 AI 参与范围，请按其规则披露并保留记录")
    scope_checks(b, fmts, needs, stop, tips)
    if "mp4" in fmts:
        tips.append("核对帧数、分辨率、帧率、镜头数及音频权利")
    if "glb" in fmts:
        tips.append("确认贴图、三角面数、动画数量、模型尺寸与最终播放器")
    p = assess(b["pricing"])
    if p["gaps"]:
        needs += p["gaps"]
    if p["meets_target"] is False:
        tips.append("当前预算没有达到目标毛利，建议拆小首件或调整报价")
    if p["budget"] is None:
        tips.append("预算未定，可按内部底价准备范围明确的报价")
    verdict = (
        "暂缓或转交"
        if stop
        else "先补问"
        if needs
        else "缩小范围或重谈"
        if p["meets_target"] is False
        else "可准备报价"
    )
    return dict(verdict=verdict, stop=stop, needs=needs, tips=tips, pricing=p)


def event_files(folder):
    return sorted((folder / "events").glob("*.json"))


def current(folder):
    b = load(folder / "brief.json")
    if identifier(b["id"]) != folder.name:
        raise ValueError("目录与订单代号不同")
    seq = event_files(folder)
    if not seq:
        raise ValueError("缺少首条跟进记录")
    events = [load(p) for p in seq]
    for i, e in enumerate(events):
        if (
            seq[i].stem != f"{i:05}"
            or e["seq"] != i
            or (i == 0 and e["stage"] != "lead")
            or (i and e["stage"] not in TRANS[events[i - 1]["stage"]].split())
        ):
            raise ValueError("请检查事件顺序")
        if (e["platform"], e["reference"], e["currency"]) != (
            b["platform"],
            b["reference"],
            b["pricing"]["currency"],
        ):
            raise ValueError("已登记的平台、项目编号或币种不能原地切换")
        if (
            fingerprint(e["snapshot"]) != e["brief_hash"]
            or e["snapshot"]["id"] != b["id"]
        ):
            raise ValueError("事件快照或单号已改变，请核对原始记录")
    return b, events


def append(folder, b, position, stage, proof, amount=None):
    item = dict(
        seq=position,
        utc=stamp(),
        platform=b["platform"],
        reference=b["reference"],
        stage=stage,
        proof=proof,
        amount=amount,
        currency=b["pricing"]["currency"],
        brief_hash=fingerprint(b),
        snapshot=b,
    )
    with (folder / "events" / f"{position:05}.json").open("x", encoding="utf8") as f:
        f.write(dumps(item))


def create(root, b):
    classify(b)
    root.mkdir(exist_ok=True, parents=True)
    dest = root / b["id"]
    if dest.exists():
        raise FileExistsError(dest)
    for f in root.glob("*/brief.json"):
        other = load(f)
        if (
            other["platform"].strip().casefold(),
            other["reference"].strip().casefold(),
        ) == (b["platform"].strip().casefold(), b["reference"].strip().casefold()):
            raise ValueError(f"同平台同项目已登记 {f.parent.name}")
    with tempfile.TemporaryDirectory(dir=root, prefix=".desk-") as tmp:
        stage = Path(tmp) / dest.name
        (stage / "events").mkdir(parents=True)
        write(stage / "brief.json", dumps(b))
        append(stage, b, 0, "lead", "来源编号 " + b["reference"])
        stage.rename(dest)
    screen(dest)
    return dest


def screen(folder):
    b, events = current(folder)
    r = classify(b)
    p = r["pricing"]
    lines = [
        f"# {b['id']} · {b['title'] or '新线索'}",
        f"{b['platform']} · {NAMES[events[-1]['stage']]} · **{r['verdict']}**",
        "## 接单判断",
    ]
    for k, title in [("stop", "暂缓原因"), ("needs", "待补信息"), ("tips", "执行提示")]:
        if r[k]:
            lines.append(f"### {title}\n" + "\n".join("- " + x for x in r[k]))
    lines += ["## 内部试算（" + p["currency"] + "）", "|口径|金额或数值|\n|---|---:|"]
    for key, title in [
        ("budget", "预算或拟报价"),
        ("hours", "总工时"),
        ("cost", "人工与其他成本"),
        ("platform_commission", "比例佣金（含最低和封顶）"),
        ("after_commission", "仅扣比例佣金的余额"),
        ("fee", "佣金和其他扣费合计"),
        ("net", "预计净回款"),
        ("profit", "预计毛利"),
        ("margin_pct", "预计毛利率 %"),
        ("net_hourly_after_direct", "扣直接成本后每小时可分配"),
        ("max_whole_minutes", "保留目标毛利的总人工上限（整分钟，含沟通和改稿）"),
        ("minimum_quote", "达到目标的最低毛报价"),
    ]:
        lines.append(f"|{title}|{p[key] if p[key] is not None else '待核'}|")
    lines += [
        "金额为本次试算。佣金规则或分摊未核实前仅作情景参考。到账以平台结算记录和收款流水为准。",
        "## 记录",
    ]
    lines += [
        "\n".join(
            f"- {x['utc']}　{NAMES[x['stage']]}　{x['amount'] or ''}　{x['proof']}"
            for x in events
        )
    ]
    write(folder / "screen.json", dumps(r))
    write(folder / "判断与试算.md", "\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n")
    print(
        b["id"],
        r["verdict"],
        "底价",
        p["minimum_quote"] or "待核",
        p["currency"],
        folder / "判断与试算.md",
    )
    return r


def record(folder, stage, proof, amount):
    b, events = current(folder)
    previous = events[-1]["stage"]
    if stage not in TRANS[previous].split():
        raise ValueError(f"当前为 {previous}，后续允许 {TRANS[previous]}")
    if not proof.strip():
        raise ValueError("填写站内凭证编号或本地记录索引")
    if stage in ("quoted", "funded", "paid", "refunded"):
        value = number(amount, "金额", amount=True)
        if value is None or value <= 0:
            raise ValueError("该状态请附实际金额 --amount")
        amount = show(value)
    elif amount is not None:
        raise ValueError("金额只随报价、托管、到账、退款记录")
    classify(b)
    if stage == "funded" and (
        amount != events[-1]["amount"] or fingerprint(b) != events[-1]["brief_hash"]
    ):
        raise ValueError(
            "托管金额或约定与最近报价不符，先登记同一节点的最终报价，分期另建里程碑"
        )
    if stage in ("making", "revising"):
        locked = check_funded(b, events)
        if stage == "revising":
            rounds = locked["snapshot"].get("revision_rounds")
            if (
                rounds is None
                or sum(e["stage"] == "revising" for e in events) >= rounds
            ):
                raise ValueError(
                    "超过已约定修改轮数或轮数未确认，先核对质量责任，新增需求另立里程碑"
                )
    append(folder, b, len(events), stage, proof.strip(), amount)
    return screen(folder)


def check_funded(b, events):
    funded = next((e for e in reversed(events) if e["stage"] == "funded"), None)
    if not funded or funded["brief_hash"] != fingerprint(b):
        raise ValueError(
            "委托范围已变化或报价条件与托管快照不一致，恢复确认稿或另立里程碑"
        )
    return funded


def handoff(folder, project, source, collection, opts):
    b, events = current(folder)
    state = events[-1]["stage"]
    funds = [e for e in events if e["stage"] == "funded"]
    if state not in ("funded", "making", "preview", "revising") or not funds:
        raise ValueError("尚无该里程碑的托管记录，或当前处于暂停或完成状态")
    r = classify(b)
    if r["stop"] or r["needs"]:
        raise ValueError("待解决 " + "、".join(r["stop"] + r["needs"]))
    if project.resolve().is_relative_to(
        folder.resolve()
    ) or folder.resolve().is_relative_to(project.resolve()):
        raise ValueError("请将生产工程与私人商单目录分开存放")
    locked = check_funded(b, events)
    gross = assess(dict(b["pricing"], budget=locked["amount"]))
    if gross["meets_target"] is False:
        print("已托管金额低于内部目标，请复核此单工时和范围", file=sys.stderr)
    pipeline = ROOT.parent / "industrial-3d-pipeline/scripts/pipeline.py"
    if not pipeline.is_file():
        raise ValueError("请安装配套 industrial-3d-pipeline，或按移交说明手工建单")
    cmd = [
        sys.executable,
        str(pipeline),
        "order",
        str(project),
        "--source",
        str(source),
        "--id",
        b["id"],
        "--industry",
        SERVICES[b["service"]],
        "--purpose",
        "按已确认的数字成果制作",
        "--formats",
        *b["formats"],
    ]
    if collection:
        cmd += ["--collection", collection]
    if b.get("geometry_only") is True:
        cmd += ["--geometry-only"]
    if opts.preset:
        cmd += ["--preset", opts.preset]
    if opts.device:
        cmd += ["--device", opts.device]
    if opts.size:
        cmd += ["--size", *map(str, opts.size)]
    if opts.frames:
        cmd += ["--frames", *map(str, opts.frames)]
    if opts.still is not None:
        cmd += ["--still", str(opts.still)]
    if opts.audio:
        cmd += ["--audio", str(opts.audio)]
    if subprocess.run(cmd).returncode:
        raise ValueError("生产项目未创建，请按上方提示处理")
    # Do not copy platform, private text, budget, payout or credentials into production.
    note = {
        "id": b["id"],
        "formats": b["formats"],
        "revision_rounds": b["revision_rounds"],
        "workflow": b["workflow"],
        "source_included": b["source_included"],
    }
    write(project / "commission.json", dumps(note))
    print(
        "请按本地私有 brief 核对交付范围与验收动作，向生产工程仅补充必要、已脱敏的信息。"
    )


def board(root):
    esc = lambda x: html.escape(str(x), quote=True)
    rows = []
    if not root.is_dir():
        raise ValueError("商单根目录不存在")
    for f in sorted(root.glob("*/brief.json")):
        b, h = current(f.parent)
        r = classify(b)
        p = r["pricing"]
        status = h[-1]["stage"]
        rows.append(
            "<tr><td><a href='"
            + esc(b["id"])
            + "/判断与试算.md'>"
            + esc(b["id"])
            + "</a></td>"
            + "".join(
                "<td>" + esc(x) + "</td>"
                for x in [
                    b["platform"],
                    b["title"],
                    NAMES[status],
                    r["verdict"],
                    p["currency"],
                    p["budget"] or "—",
                    p["minimum_quote"] or "—",
                    (r["stop"] + r["needs"] + r["tips"] + ["查看已确认范围"])[0],
                    h[-1]["utc"][:10],
                ]
            )
            + "</tr>"
        )
    page = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>个人商单</title>
    <style>body{font:15px/1.6 system-ui;color:#153543;background:#f0f4f6;margin:4%}table{width:100%;border-collapse:collapse;background:white}
    td,th{padding:13px;text-align:left;border-bottom:1px solid #ddd}th{background:#143f4f;color:white}a{color:#11746e}</style>
    <h1>个人商单跟进</h1><p>仅供内部查看。按单区分币种，金额来自当前试算。阶段按手工登记的站内凭证显示。</p><table><tr>"""
    page += (
        "".join(
            "<th>" + s + "</th>"
            for s in "编号 渠道 需求 阶段 判断 币种 预算 底价 关注事项 更新日UTC".split()
        )
        + "</tr>"
        + "".join(rows)
        + "</table></html>"
    )
    write(root / "商单跟进.html", page)
    print(root / "商单跟进.html")


def batch(root, inbox):
    if (
        not inbox.is_dir()
        or root == inbox
        or root.is_relative_to(inbox)
        or inbox.is_relative_to(root)
    ):
        raise ValueError("收件目录和订单根目录要分开")
    items = [
        p for p in sorted(inbox.glob("*.json")) if p.is_file() and not p.is_symlink()
    ]
    if not items:
        raise ValueError("收件目录没有可导入的 JSON")
    results = []
    root.mkdir(exist_ok=True, parents=True)
    for f in items:
        try:
            data = load(f)
            classify(data)
            old = root / data["id"]
            if old.is_dir() and current(old)[0] == data:
                state = "完全相同，已跳过"
            else:
                create(root, data)
                state = "已建档"
            results.append(dict(source=f.name, id=data["id"], result=state))
        except (ValueError, TypeError, KeyError, FileExistsError, OSError) as e:
            results.append(dict(source=f.name, result="保留原件，待核", reason=str(e)))
    folder = root / "_imports"
    folder.mkdir(exist_ok=True)
    out = folder / (
        dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid.uuid4().hex[:6]
        + ".json"
    )
    write(out, dumps({"utc": stamp(), "results": results}))
    board(root)
    failed = sum("reason" in r for r in results)
    print(f"读取 {len(items)} 条，待核 {failed} 条", out)
    if failed:
        raise ValueError("部分单据未导入，成功项已保留。按本次日志修正后重跑")
    return results


def main():
    parser = argparse.ArgumentParser(description="个人 3D 商单私有记录，无联网动作")
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("new", "import", "batch", "screen", "record", "board", "handoff"):
        p = subs.add_parser(name)
        p.add_argument(
            "folder",
            type=Path,
            metavar="ROOT" if name in ("new", "import", "batch", "board") else "CASE",
        )
        if name == "new":
            for key in ("id", "platform", "reference"):
                p.add_argument("--" + key, required=True)
            p.add_argument("--currency", default="CNY")
        if name == "import":
            p.add_argument("file", type=Path)
        if name == "batch":
            p.add_argument("inbox", type=Path)
        if name == "record":
            p.add_argument("stage", choices=[k for k in NAMES if k != "lead"])
            p.add_argument("--proof", required=True)
            p.add_argument("--amount")
        if name == "handoff":
            p.add_argument("project", type=Path)
            p.add_argument("--source", required=True, type=Path)
            p.add_argument("--collection")
            p.add_argument("--size", nargs=2, type=int)
            p.add_argument("--frames", nargs=2, type=int)
            p.add_argument("--device")
            p.add_argument("--audio", type=Path)
            p.add_argument("--still", type=int)
            p.add_argument("--preset", choices=("test", "preview", "trial", "final"))
    a = parser.parse_args()
    f = a.folder.expanduser().resolve()
    if a.action == "new":
        b = load(TEMPLATES / "brief.json")
        b.update(id=a.id, platform=a.platform, reference=a.reference)
        b["pricing"]["currency"] = a.currency
        create(f, b)
    elif a.action == "import":
        create(f, load(a.file))
    elif a.action == "batch":
        batch(f, a.inbox.expanduser().resolve())
    elif a.action == "screen":
        screen(f)
    elif a.action == "record":
        record(f, a.stage, a.proof, a.amount)
    elif a.action == "board":
        board(f)
    elif a.action == "handoff":
        handoff(f, a.project, a.source, a.collection, a)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, RuntimeError, OSError) as e:
        print(f"未完成 · {e}", file=sys.stderr)
        sys.exit(2)
