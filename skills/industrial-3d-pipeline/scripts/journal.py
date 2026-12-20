"""Record an inspected local release in the project's existing change table."""

import html
import re
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from core import digest, inside, label, read
from deliver import verify

HEADER = "|日期与版本|输入和修改|受影响交付物|实测与证据路径|未决项|回退版本|"
BORDER = "|---|---|---|---|---|---|"


def cell(value):
    plain = " ".join(value.split())
    if not plain:
        raise ValueError("变更、未决项和回退点均需填写")
    return re.sub(r"([\\|\[\]*_~\x60])", r"\\\1", html.escape(plain, quote=False))


def release_details(root, order, rev):
    stem = f"{label(order)}-r{label(rev)}"
    rel = f"delivery/{stem}"
    package = inside(root, f"{rel}/{stem}.zip")
    data = verify(package)
    if (data["order"], data["revision"]) != (order, rev):
        raise ValueError("交付包编号与修订不匹配")
    with zipfile.ZipFile(package) as z:
        if (
            z.read("manifest.json")
            != inside(root, f"{rel}/files/manifest.json").read_bytes()
        ):
            raise ValueError("展开的清单与交付包不一致")
    for f in data["files"]:
        if digest(inside(root, f"{rel}/files/" + f["path"])) != f["sha256"]:
            raise ValueError("展开的交付物与清单不一致")
    sha = digest(package)
    events = inside(root, "reports/events")
    for path in sorted(events.glob("*.json"), reverse=True):
        if path.is_symlink():
            continue
        row = read(path)
        if (
            row.get("action") == "pack"
            and row.get("order") == order
            and row.get("revision") == rev
            and row.get("sha256") == sha
            and row.get("files") == len(data["files"])
        ):
            day = datetime.fromisoformat(row["utc"].replace("Z", "+00:00"))
            kinds = sorted({f["path"].split(".")[-1].upper() for f in data["files"]})
            evidence = f"[清单]({rel}/files/manifest.json) · [出包记录](reports/events/{path.name}) · SHA-256 \x60{sha[:16]}…\x60"
            return day.astimezone().date().isoformat(), stem, "、".join(kinds), evidence
    raise ValueError("缺少与当前 ZIP 内容一致的本地出包记录")


def record(root, revision, change, pending, rollback):
    order = read(inside(root, "order.json"))
    rev = revision or order["revision"]
    day, stem, kinds, evidence = release_details(root, order["id"], rev)
    key = f"<!-- release {stem} -->"
    row = f"|{day} · {stem}{key}|{cell(change)}|{kinds}|{evidence}|{cell(pending)}|{cell(rollback)}|"
    path = inside(root, "CHANGELOG.md")
    if (root / "CHANGELOG.md").is_symlink():
        raise ValueError("项目日志应为本地普通文件")
    original = path.read_bytes()
    text = original.decode("utf8")
    newline = "\r\n" if "\r\n" in text else "\n"
    title = HEADER + newline + BORDER
    if text.count(title) != 1:
        raise ValueError("原日志使用自定义结构，已保留原件。请按原格式手工登记")
    if key in text:
        if text.count(key) == 1 and row in text.splitlines():
            return "已登记", path
        raise ValueError("同一修订已登记，拒绝改写旧记录。如需勘误请另写说明")
    changed = text.replace(title, title + newline + row, 1).encode("utf8")
    # Only the project owner writes the business log. Workers only emit event files.
    with tempfile.TemporaryDirectory(dir=root, prefix=".journal-") as tmp:
        stage = Path(tmp) / "CHANGELOG.md"
        stage.write_bytes(changed)
        stage.chmod(path.stat().st_mode & 0o777)
        if path.read_bytes() != original:
            raise RuntimeError("写入期间项目记录已变化，请核对再执行")
        stage.replace(path)
    return "已写入", path
