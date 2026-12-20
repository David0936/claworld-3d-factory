"""Render an offline market workbook from local, explicit, non-secret records."""

import argparse
import base64
import json
import os
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "templates"


def build(data, dest, image=None):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("channels"), list)
        or not data["channels"]
    ):
        raise ValueError("请提供非空渠道表")
    for k in (
        "leads",
        "rules",
        "search",
        "steps",
        "samples",
        "cards",
        "accounts",
        "fees",
    ):
        if not isinstance(data.get(k, []), list):
            raise ValueError(k)
        data.setdefault(k, [])
    for group in (
        "channels",
        "leads",
        "rules",
        "steps",
        "samples",
        "cards",
        "accounts",
        "fees",
        "search",
    ):
        for row in data[group]:
            if not isinstance(row, dict):
                raise ValueError(group)
    if len({r["platform"] for r in data["channels"]}) != len(data["channels"]):
        raise ValueError("请合并同名渠道")
    data["blank"] = json.loads((HERE / "brief.json").read_text(encoding="utf8"))
    if image:
        raw = image.read_bytes()
        if len(raw) > 8 * 1024 * 1024 or not raw.startswith(
            (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")
        ):
            raise ValueError("封面须为 8 MiB 以内 PNG/JPEG")
        data["cover"] = (
            "data:image/"
            + ("png" if raw[:1] == b"\x89" else "jpeg")
            + ";base64,"
            + base64.b64encode(raw).decode()
        )
    payload = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    tpl = (HERE / "market.html").read_text(encoding="utf8")
    page = tpl.replace("/*__MARKET_DATA__*/null", payload)
    dest.parent.mkdir(exist_ok=True, parents=True)
    tmp = dest.with_name("." + uuid.uuid4().hex)
    try:
        tmp.write_text(page, encoding="utf8")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    print(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="读一份私有市场调研 JSON，生成单文件离线工作台"
    )
    p.add_argument("catalog", type=Path)
    p.add_argument("html", type=Path)
    p.add_argument("--cover", type=Path)
    a = p.parse_args()
    if a.html.suffix.lower() != ".html" or a.html.resolve() == a.catalog.resolve():
        p.error("输出请另存 HTML")
    build(json.loads(a.catalog.read_text(encoding="utf-8-sig")), a.html, a.cover)
