"""Build an offline, bilingual client preview. Read only explicitly chosen media."""

import argparse
import base64
import json
import os
import re
import uuid
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "templates/portfolio.html"


def pair(row, key):
    items = row.get(key)
    if (
        not isinstance(items, list)
        or len(items) != 2
        or not all(isinstance(s, str) and s.strip() for s in items)
    ):
        raise ValueError(f"{key} 请填 [中文, English]")
    return items


def public_data(config, *, still=False):
    data = json.loads(config.read_text(encoding="utf-8-sig"))
    title = data["brand"]
    if not isinstance(title, str) or not title.strip():
        raise ValueError("缺少品牌名称")
    if not isinstance(data.get("works"), list) or not data["works"]:
        raise ValueError("请至少选一件作品")
    root = config.resolve().parent
    total = 0

    def asset(filename, film=False):
        nonlocal total
        if not isinstance(filename, str) or Path(filename).is_absolute():
            raise ValueError("媒体请用作品集目录内相对路径")
        p = (root / filename).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            raise ValueError("媒体文件缺失或超出作品集目录")
        total += p.stat().st_size
        if total > 64 * 1024 * 1024:
            raise ValueError("样片与图片合计超过 64 MiB，请另做轻量预览")
        raw = p.read_bytes()
        if film and raw[4:8] == b"ftyp":
            mime = "video/mp4"
        elif not film and raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif not film and raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        else:
            raise ValueError("仅接收 PNG、JPEG 或 MP4 预览")
        if re.search(
            rb"/(?:Users|home|var/folders)/|[A-Za-z]:\\Users\\|/private/var/", raw, re.I
        ):
            raise ValueError("预览中含本机路径标记，先清理导出元数据")
        return "data:" + mime + ";base64," + base64.b64encode(raw).decode()

    public = {
        "brand": title,
        "intro": pair(data, "intro"),
        "note": pair(data, "note"),
        "works": [],
    }
    for work in data["works"]:
        item = {
            k: pair(work, k)
            for k in ("category", "title", "detail", "formats", "limit")
        }
        item["image"] = asset(work["image"])
        if still:
            for k in ("detail", "formats"):
                if work.get("print_" + k):
                    item[k] = pair(work, "print_" + k)
        if work.get("video") and not still:
            item["video"] = asset(work["video"], True)
        public["works"].append(item)
    if still and "print_steps" in data:
        if "print_note" in data:
            public["note"] = pair(data, "print_note")
        steps = data["print_steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
            raise ValueError("询价页需要 1 至 4 项")
        public["steps"] = [
            {"title": pair(row, "title"), "body": pair(row, "body")} for row in steps
        ]
    return public


def share(config, output):
    if output.suffix.lower() != ".html" or output.resolve() == config.resolve():
        raise ValueError("请输出为独立 HTML")
    public = public_data(config)
    payload = (
        json.dumps(public, ensure_ascii=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    tpl = TEMPLATE.read_text(encoding="utf8")
    out = tpl.replace("/*__WORKS__*/null", payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name("." + uuid.uuid4().hex)
    try:
        tmp.write_text(out, encoding="utf8")
        os.replace(tmp, output)
    finally:
        tmp.unlink(missing_ok=True)
    print(output, "·", len(public["works"]), "件 ·", output.stat().st_size, "字节")


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="用指定的图和片生成离线双语作品集，不读取模型、订单、账号或财务文件"
    )
    p.add_argument("config", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    try:
        share(args.config, args.output)
    except (KeyError, TypeError, ValueError, OSError) as e:
        p.error(str(e))
