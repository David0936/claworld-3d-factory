"""Compare two original pipeline EXR frames. Run with Blender (or bpy Python).

Report scene-linear RGB and alpha separately. This is a read-only diagnostic,
not permission to mix frames or to overwrite a conflicting render.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import digest, read  # noqa: E402


def load(path):
    sidecar = path.with_suffix(".json")
    if path.suffix.lower() != ".exr" or path.is_symlink() or sidecar.is_symlink():
        raise ValueError("需要本机普通 EXR 与同名帧记录")
    meta = read(sidecar)
    size = meta["size"]
    if (
        not isinstance(size, list)
        or len(size) != 2
        or not all(type(n) is int and n > 0 for n in size)
        or size[0] * size[1] > 4096 * 2304
        or meta["engine"] != "CYCLES"
        or type(meta["frame"]) is not int
        or not meta["namespace"]
        or meta["bytes"] != path.stat().st_size
        or meta["sha256"] != digest(path)
    ):
        raise ValueError("帧与记录不匹配，或超过单帧 4096 × 2304 的像素总量")
    image = bpy.data.images.load(str(path.resolve()), check_existing=False)
    try:
        if (
            list(image.size) != size
            or not image.is_float
            or image.file_format != "OPEN_EXR"
        ):
            raise ValueError("解码格式或尺寸不符")
        pixels = np.empty((size[1], size[0], 4), dtype=np.float32)
        image.pixels.foreach_get(pixels.ravel())
        if not np.isfinite(pixels).all():
            raise ValueError("EXR 包含非有限值")
        if meta["sha256"] != digest(path) or meta != read(sidecar):
            raise ValueError("读取期间记录或 EXR 发生变化")
        info = {
            k: meta[k]
            for k in (
                "frame",
                "size",
                "node",
                "namespace",
                "device",
                "version",
                "sha256",
            )
        }
        info["colour_space"] = image.colorspace_settings.name
        return info, pixels
    finally:
        bpy.data.images.remove(image)


def compare(left, right, limit=None):
    a, x = load(left)
    b, y = load(right)
    if any(a[k] != b[k] for k in ("frame", "size", "colour_space")):
        raise ValueError("比较须使用相同帧号、画幅和色彩空间")
    if limit is not None and (not math.isfinite(limit) or limit < 0):
        raise ValueError("请填写非负有限容差")
    np.subtract(x, y, out=x)
    del y
    np.abs(x, out=x)
    if not np.isfinite(x).all():
        raise ValueError("差值超出浮点范围")
    rgb = x[:, :, :3]
    worst = rgb.max(axis=2)
    alpha = x[:, :, 3]
    row, col = np.unravel_index(int(worst.argmax()), worst.shape)
    peak = float(worst[row, col])
    peak_alpha = float(alpha.max())
    return dict(
        schema="frame-comparison-v1",
        reader=bpy.app.version_string,
        a=a,
        b=b,
        same_namespace=a["namespace"] == b["namespace"],
        rgb_mean_absolute=float(rgb.mean(dtype=np.float64)),
        rgb_max_absolute=peak,
        alpha_max_absolute=peak_alpha,
        rgb_different_pixels=int(np.count_nonzero(worst)),
        alpha_different_pixels=int(np.count_nonzero(alpha)),
        pixel_count=worst.size,
        peak_rgb_xy_from_top_left=[int(col), len(worst) - 1 - int(row)]
        if peak
        else None,
        max_abs_limit=limit,
        within_limit=None if limit is None else max(peak, peak_alpha) <= limit,
        warning="只比较 Blender 解码的浮点通道。不同任务先核源文件和设定。继续逐帧观察接缝，不可用容差绕过原始校验。",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p.add_argument(
        "--max-abs", type=float, help="自定所有 RGB 和 alpha 通道的最大绝对差上限"
    )
    p.add_argument("--output", type=Path)
    args = p.parse_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    )
    result = compare(args.a, args.b, args.max_abs)
    s = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        if args.output.suffix.lower() != ".json":
            p.error("--output 需要全新的 JSON 路径")
        with args.output.open("x", encoding="utf8") as f:
            f.write(s)
        print(args.output)
    else:
        print(s, end="")
    if result["within_limit"] is False:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
        print(f"无法比较 · {exc}", file=sys.stderr)
        raise SystemExit(2)
