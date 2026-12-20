"""Parametric, open-backed card frame. Units are mm. No client artwork.

    python photo_frame.py out.blend --card 63 88 --gap 0.3
    blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
        -P photo_frame.py -- out.blend --card 63 88

The only export object is in Print, with its flat presentation face on Z=0.
The studio supplies both a rear view and an illustrative paper landscape.
The pocket is open. Tape/backing are separate and not modelled or supplied.
"""

import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from keepsake import (  # noqa: E402
    _area_light,
    _collection,
    _material,
    _rounded_rect,
    _setup_render,
    _setup_world,
)


def shape(name, vertices, faces, collection, materials, indices=()):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    if data.validate(verbose=False):
        raise ValueError("unexpected correction while building " + name)
    data.update()
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    for m in materials:
        data.materials.append(m)
    for p, idx in zip(data.polygons, indices):
        p.material_index = idx
    return obj


def moulding(w, h, gap, collection):
    # Each loop below follows the same rounded-rectangular path. Offset is
    # per edge relative to the card. Flat gold bands are preview materials.
    jade = _material("Jade enamel", (0.014, 0.155, 0.146, 1), 0.13, 0.28, coat=0.23)
    gold = _material("Brass accent", (0.92, 0.48, 0.13, 1), 0.67, 0.25)
    pine = _material("Pine shadow", (0.007, 0.068, 0.077, 1), 0.05, 0.34)
    shell = _material("Matte inlay", (0.18, 0.42, 0.34, 1), 0.04, 0.41)
    # (offset, z, radius, material to the next profile loop)
    profile = [
        (-1.55, 0, 3.45, 1),
        (-0.75, 0, 4.25, 0),
        (5.7, 0, 8.9, 1),
        (6.25, 0, 9.45, 0),
        (8.4, 0, 11.6, 0),
        (9, 0.6, 12.2, 2),
        (9, 4.4, 12.2, 0),
        (8.6, 4.8, 11.8, 0),
        (gap + 0.35, 4.8, gap + 0.55, 3),
        (gap, 4.45, gap + 0.20, 2),
        (gap, 2.4, gap + 0.20, 3),
        (-2, 2.4, 3, 2),
        (-2, 0.45, 3, 1),
    ]
    verts, faces, matids = [], [], []
    for off, z, radius, _ in profile:
        x, y = w / 2 + off, h / 2 + off
        loop = _rounded_rect(-x, x, -y, y, radius, 12)
        verts.extend((u, v, z) for u, v in loop)
    n = len(loop)
    if len(verts) != n * len(profile):
        raise ValueError("mismatched section vertex counts")
    for ring, (_, _, _, material) in enumerate(profile):
        a, b = ring * n, ((ring + 1) % len(profile)) * n
        for j in range(n):
            k = (j + 1) % n
            faces.append((a + j, a + k, b + k, b + j))
            matids.append(material)
    obj = shape(
        "Print_Open_Back_Frame",
        verts,
        faces,
        collection,
        [jade, gold, pine, shell],
        matids,
    )
    obj["card_width_height_mm"] = [w, h]
    obj["pocket_width_height_mm"] = [w + 2 * gap, h + 2 * gap]
    obj["pocket_depth_mm"] = 2.4
    obj["narrow_window_mm"] = [w - 4, h - 4]
    obj["test_printed"] = False
    obj["retention"] = "Open back. Apply separate backing or tape. No clasp."
    return obj


def landscape(w, h, studio):
    # A few layers of flat paper, separate from the printable frame.
    colours = {
        "sky": (0.97, 0.64, 0.36),
        "sun": (1.0, 0.93, 0.61),
        "far": (0.56, 0.19, 0.11),
        "near": (0.15, 0.31, 0.28),
        "lake": (0.13, 0.49, 0.48),
        "land": (0.016, 0.089, 0.104),
        "glint": (0.98, 0.83, 0.49),
        "peak": (0.95, 0.83, 0.62),
    }
    mats = {k: _material("Paper_" + k, (*c, 1), 0.0, 0.85) for k, c in colours.items()}

    def patch(name, color, pts, layer):
        verts = [(-x * w / 2, y * h / 2, 2.58 - 0.016 * layer) for x, y in pts]
        shape(name, verts, [tuple(range(len(pts)))], studio, [mats[color]])

    patch("Card_sky", "sky", [(-1, -1), (1, -1), (1, 1), (-1, 1)], 0)
    r = 0.23 * min(w, h)
    patch(
        "Card_sun",
        "sun",
        [
            (
                0.34 + r / w * math.cos(math.tau * i / 80),
                0.39 + r / h * math.sin(math.tau * i / 80),
            )
            for i in range(80)
        ],
        1,
    )
    patch(
        "Card_range",
        "far",
        [
            (-1, -1),
            (1, -1),
            (1, 0.19),
            (0.67, 0.37),
            (0.41, 0.2),
            (0.15, 0.1),
            (-0.41, 0.55),
            (-0.56, 0.4),
            (-0.65, 0.41),
            (-1, 0.09),
        ],
        2,
    )
    patch(
        "Card_snow",
        "peak",
        [
            (-0.65, 0.41),
            (-0.56, 0.4),
            (-0.41, 0.55),
            (-0.17, 0.357),
            (-0.32, 0.39),
            (-0.38, 0.35),
            (-0.43, 0.41),
            (-0.51, 0.31),
        ],
        3,
    )
    patch(
        "Card_foothills",
        "near",
        [
            (-1, -1),
            (1, -1),
            (1, 0.09),
            (0.85, 0.15),
            (0.56, 0.07),
            (0.26, 0.019),
            (-0.14, -0.18),
            (-0.38, 0.04),
            (-0.69, 0.19),
            (-1, 0.31),
        ],
        4,
    )
    patch("Card_water", "lake", [(-1, -1), (1, -1), (1, -0.16), (-1, -0.16)], 5)
    for i, (x, y, d) in enumerate(
        [
            (0.3, -0.22, 0.18),
            (0.36, -0.28, 0.11),
            (0.32, -0.34, 0.06),
            (0.24, -0.45, 0.13),
        ]
    ):
        patch(
            "Reflection_%d" % i,
            "glint",
            [
                (x - d, y),
                (x + d, y),
                (x + d * 0.8, y + 0.016),
                (x - d * 0.8, y + 0.016),
            ],
            6,
        )
    patch(
        "Card_shore",
        "land",
        [
            (-1, -1),
            (1, -1),
            (1, -0.67),
            (0.69, -0.72),
            (0.2, -0.8),
            (-0.58, -0.47),
            (-0.81, -0.39),
            (-1, -0.35),
        ],
        7,
    )
    for i, (x, y, s) in enumerate(
        [
            (-0.7, -0.48, 0.37),
            (-0.53, -0.58, 0.6),
            (-0.29, -0.71, 0.29),
            (0.75, -0.77, 0.34),
        ]
    ):
        patch(
            "Pine_%d" % i,
            "land",
            [
                (x + s * a, y + s * b)
                for a, b in [
                    (-0.23, 0),
                    (0.23, 0),
                    (0.115, 0.34),
                    (0.18, 0.34),
                    (0.08, 0.63),
                    (0.12, 0.63),
                    (0, 1),
                    (-0.12, 0.63),
                    (-0.08, 0.63),
                    (-0.18, 0.34),
                    (-0.115, 0.34),
                ]
            ],
            8 + i,
        )


def build(output, w, h, gap):
    if output.suffix.lower() != ".blend" or output.exists():
        raise ValueError("choose a new .blend path")
    if not (35 <= w <= 200 and 35 <= h <= 200 and 0.20 <= gap <= 1.0):
        raise ValueError(
            "card edges must be 35–200 mm and clearance per side 0.20–1 mm"
        )
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Open_Back_Frame"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.unit_settings.scale_length = 0.001
    _setup_world(scene)
    _setup_render(scene)
    scene.world.name = "Paper_Studio"
    scene.view_settings.exposure = 0.8
    printing = _collection("Print", scene.collection)
    studio = _collection("Studio", scene.collection)
    frame = moulding(w, h, gap, printing)
    landscape(w, h, studio)
    reverse = frame.copy()
    reverse.name = "Rear_view_only"
    studio.objects.link(reverse)
    offset = w + 30 + h * 0.13
    reverse.location = (-offset, 2.5, 4.8)
    reverse.rotation_euler = (math.pi, 0, math.radians(9.0))
    size = max((w + 18 + offset + 0.18 * h) * 1.12, (h + 18 + w * 0.20) * 1.82)
    floor = _material("Warm gallery paper", (0.68, 0.54, 0.39, 1), 0, 0.76)
    shape(
        "Backdrop",
        [(x * size, y * size, 4.805) for x, y in [(-2, -2), (-2, 2), (2, 2), (2, -2)]],
        [(0, 1, 2, 3)],
        studio,
        [floor],
    )
    data = bpy.data.cameras.new("Front_and_back")
    data.type = "ORTHO"
    data.ortho_scale = size
    camera = bpy.data.objects.new("Gallery", data)
    studio.objects.link(camera)
    center = Vector((-offset / 2, 0, 2.4))
    normal = Vector((0.20, -0.35, -1.0)).normalized()
    x = Vector((0, 1, 0)).cross(normal).normalized()
    y = normal.cross(x).normalized()
    camera.location = center + normal * size * 1.45
    camera.rotation_euler = Matrix((x, y, normal)).transposed().to_euler()
    data.clip_end = size * 5
    scene.camera = camera
    for key, position, energy, color, radius in [
        ("Window", (0.62, 0.55, -0.74), 3.2, (1.0, 0.83, 0.67), 0.41),
        ("Bounce", (-0.72, -0.28, -0.56), 0.92, (0.75, 0.9, 1.0), 0.45),
        ("Rim", (-0.25, 0.73, -0.32), 0.85, (1.0, 0.96, 0.8), 0.26),
    ]:
        _area_light(
            key,
            center + Vector(position) * size,
            energy * size**2,
            color,
            size * radius,
            center,
            studio,
        )
    scene.frame_set(1)
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--card",
        type=float,
        nargs=2,
        default=[63, 88],
        metavar=("WIDTH_MM", "HEIGHT_MM"),
    )
    parser.add_argument(
        "--gap", type=float, default=0.3, help="clearance on each side in mm"
    )
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    )
    build(args.file.expanduser().resolve(), *args.card, args.gap)
