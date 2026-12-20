"""Typeset a static, mobile-friendly bilingual preview from approved portfolio stills."""

import argparse
import base64
import io
import os
import re
import tempfile
from pathlib import Path

from portfolio import public_data

try:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFError, TTFont
    from reportlab.pdfgen import canvas
except ImportError as exc:
    raise SystemExit("可选 PDF 功能需要在当前 Python 环境安装 reportlab") from exc

W, H, M = 448, 700, 26
A = W - 2 * M
INK, SOFT, PAPER, RULE = "#172E30", "#485E5E", "#FAF9F4", "#C2CEC7"
TEAL, ORANGE = "#086353", "#D55832"
REG, BOLD = "BookSC", "BookSCBold"
LATIN, HEAVY = "Helvetica", "Helvetica-Bold"


def fonts(regular=None, bold=None, index=0):
    mac = Path("/System/Library/Fonts")
    if not regular:
        regular = mac / "STHeiti Light.ttc"
        bold = bold or mac / "STHeiti Medium.ttc"
        index = 1
    for name, file in ((REG, regular), (BOLD, bold or regular)):
        if not file.is_file():
            raise ValueError("请通过 --font 和 --bold 指定支持中文的 TrueType 字体")
        font = TTFont(name, str(file), subfontIndex=index)
        if ord("模") not in font.face.charWidths:
            raise ValueError("指定的字体缺少中文字符")
        pdfmetrics.registerFont(font)


def image(row):
    return ImageReader(io.BytesIO(base64.b64decode(row["image"].split(",", 1)[1])))


def page(c, brand, num, count, dark=False):
    fg = PAPER if dark else INK
    c.setFillColor(HexColor(INK if dark else PAPER))
    c.rect(0, 0, W, H, stroke=0, fill=1)

    def line(x, top, end, color=RULE, weight=0.6):
        c.setLineWidth(weight)
        c.setStrokeColor(HexColor(color))
        c.line(x, H - top, end, H - top)

    def text(x, top, value, face, size, color=fg, max_w=None):
        if face in (REG, BOLD):
            widths = pdfmetrics.getFont(face).face.charWidths
            missing = sorted({ch for ch in value if ord(ch) not in widths})
            if missing:
                raise ValueError(f"第 {num} 页字体缺少 {missing[:6]}")
        else:
            try:
                value.encode("cp1252")
            except UnicodeEncodeError as exc:
                raise ValueError(f"第 {num} 页英文文案请用西欧字符") from exc
        if pdfmetrics.stringWidth(value, face, size) > (max_w or W - M - x) + 0.1:
            raise ValueError(f"第 {num} 页单行过长，请缩短 {value[:24]}")
        c.setFillColor(HexColor(color))
        c.setFont(face, size)
        c.drawString(x, H - top, value)

    def para(x, top, value, face, size, leading, limit, color=fg):
        words = re.findall(
            r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*|.", " ".join(value.split())
        )
        rows, part = [], ""
        for word in words:
            if pdfmetrics.stringWidth(part + word, face, size) > W - M - x:
                carry = ""
                if word in "。！？；，：、）,.!?":
                    carry, part = part[-1:], part[:-1]
                rows.append(part.rstrip())
                part = carry + word.lstrip()
            else:
                part += word
        rows.append(part.rstrip())
        if len(rows) > limit:
            raise ValueError(f"第 {num} 页文案超过 {limit} 行，请缩短 {value[:24]}")
        for row in rows:
            text(x, top, row, face, size, color)
            top += leading
        return top

    # Same folded cube mark as the interactive portfolio.
    for points, color in (
        ([(0, 5), (9, 0), (18, 5), (9, 10)], "#63C5AD" if dark else TEAL),
        ([(0, 6.6), (8.3, 11.2), (8.3, 20), (0, 15.3)], PAPER if dark else INK),
        ([(9.7, 11.2), (18, 6.6), (18, 15.3), (9.7, 20)], ORANGE),
    ):
        p = c.beginPath()
        p.moveTo(M + points[0][0], H - 17 - points[0][1])
        for x, y in points[1:]:
            p.lineTo(M + x, H - 17 - y)
        p.close()
        c.setFillColor(HexColor(color))
        c.drawPath(p, stroke=0, fill=1)
    text(M + 26, 31, brand, HEAVY, 11.5, max_w=A - 95)
    text(W - M - 39, 31, f"{num:02d} / {count:02d}", HEAVY, 10.5)
    line(M, 50, W - M, "#496364" if dark else RULE)
    return text, para, line


def piece(c, data, item, num, total):
    text, para, line = page(c, data["brand"], num, total)
    c.setFillColor(HexColor(ORANGE))
    c.circle(M + 3, H - 73, 3, stroke=0, fill=1)
    text(M + 12, 77, "   /   ".join(item["category"]), BOLD, 11.5, TEAL)
    text(M, 111, item["title"][0], BOLD, 27)
    text(M, 134, item["title"][1], HEAVY, 17.5, TEAL)
    photo = image(item)
    w, h = photo.getSize()
    height = min(A * h / w, 264)
    width = height * w / h
    y = 151 + (264 - height) / 2
    c.drawImage(photo, (W - width) / 2, H - y - height, width, height, mask="auto")
    top = para(M, 440, item["detail"][0], REG, 14.1, 20.5, 2)
    top = para(M, top + 3, item["detail"][1], LATIN, 13.1, 17, 3, SOFT)
    if top > 540:
        raise ValueError("正文过长")
    line(M, 545, W - M)
    text(M, 568, item["formats"][0].replace("　｜　", "   /   "), BOLD, 13.6, TEAL)
    text(M, 587, item["formats"][1], HEAVY, 11.7, TEAL)
    top = para(M, 614, item["limit"][0], REG, 12.8, 17, 2)
    top = para(M, top + 1, item["limit"][1], LATIN, 11.7, 15.4, 3, SOFT)
    if top > H:
        raise ValueError("范围说明过长")
    c.showPage()


def contact(c, data, total):
    text, para, line = page(c, data["brand"], total, total, True)
    mint = "#8AD2C0"
    text(M, 91, "询价前，请准备这几项", BOLD, 26)
    text(M, 118, "What to send for a quote", HEAVY, 18, mint)
    for i, step in enumerate(data["steps"]):
        t = 153 + i * 102
        line(M, t - 14, W - M, "#496364")
        text(M, t + 5, f"{i + 1:02d}", HEAVY, 13.5, mint)
        x = M + 31
        text(x, t + 5, "  /  ".join(step["title"]), BOLD, 14.8)
        bottom = para(x, t + 27, step["body"][0], REG, 12.6, 16.1, 2)
        para(x, bottom + 2, step["body"][1], LATIN, 11.9, 15.1, 2, "#CBDED8")
    line(M, 551, W - M, "#76A79B")
    bottom = para(M, 575, data["note"][0], REG, 11.8, 15.5, 3, PAPER)
    bottom = para(M, bottom + 3, data["note"][1], LATIN, 11.2, 14.2, 4, "#CBDED8")
    if bottom > H:
        raise ValueError("询价说明过长")
    c.showPage()


def build(config, output, first=1):
    if output.suffix.lower() != ".pdf" or config.resolve() == output.resolve():
        raise ValueError("请另存独立 PDF")
    data = public_data(config, still=True)
    works = data["works"]
    if not 1 <= first <= len(works):
        raise ValueError("--first 必须是有效的作品序号，从 1 开始")
    works = works[first - 1 :] + works[: first - 1]
    total = len(works) + bool(data.get("steps"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".book-") as tmp:
        draft = Path(tmp) / "preview.pdf"
        c = canvas.Canvas(str(draft), pagesize=(W, H), pageCompression=1)
        c.setTitle(data["intro"][1])
        c.setSubject(data["intro"][0])
        c.setAuthor(data["brand"])
        c.setCreator("Claworld 3D")
        for n, item in enumerate(works, 1):
            piece(c, data, item, n, total)
        if data.get("steps"):
            contact(c, data, total)
        c.save()
        os.replace(draft, output)
    print(output, total, "页")


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description="从双语作品集生成手机用静态 PDF。只放图片，影片用配套 HTML 播放。"
    )
    p.add_argument("config", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--first", type=int, default=1)
    p.add_argument("--font", type=Path, help="外部中文 TrueType 常规字体")
    p.add_argument("--bold", type=Path, help="外部中文 TrueType 粗体")
    p.add_argument("--index", type=int, default=0, help="外部 TTC 文件中的字体序号")
    a = p.parse_args()
    try:
        fonts(a.font, a.bold, a.index)
        build(a.config, a.output, a.first)
    except (KeyError, TypeError, ValueError, OSError, TTFError) as e:
        p.error(str(e))
