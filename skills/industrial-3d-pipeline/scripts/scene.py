import hashlib
import json
import shutil
import sys
import time
from array import array
from pathlib import Path

import bpy

t = time.monotonic()
a = json.loads(Path(sys.argv[-1]).read_text(encoding="utf8"))
p = Path(a["file"])
if a["action"] == "demo":
    bpy.ops.wm.read_factory_settings(use_empty=False)
    o = bpy.data.objects["Cube"]
    o.rotation_euler.z = 0
    o.keyframe_insert(data_path="rotation_euler", frame=1)
    o.rotation_euler.z = 0.7
    o.keyframe_insert(data_path="rotation_euler", frame=4)
    bpy.context.scene.frame_end = 4
    bpy.ops.wm.save_as_mainfile(filepath=str(p))
else:
    bpy.ops.wm.open_mainfile(filepath=str(p), use_scripts=False)
s = bpy.context.scene
r = s.render
for setting in r.bl_rna.properties.keys():
    if setting.startswith("use_stamp"):
        setattr(r, setting, False)
r.stamp_note_text = ""
D = bpy.data
loaded = time.monotonic() - t
pref = bpy.context.preferences.addons["cycles"].preferences
devices = {}
for backend in ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI"):
    try:
        pref.compute_device_type = backend
        pref.refresh_devices()
        names = [d.name for d in pref.devices if d.type == backend]
        if names:
            devices[backend] = names
    except (TypeError, RuntimeError):
        pass
# Blender may save a reference to built-in brushes even in a standalone scene.
builtins = [
    Path(bpy.utils.resource_path(k)).resolve() / "datafiles" / "assets"
    for k in ("LOCAL", "SYSTEM")
    if bpy.utils.resource_path(k)
]


def bundled(x):
    path = Path(x).resolve()
    # Moving a .blend may change the obsolete relative path of the default brush.
    if path.name.startswith("essentials_brushes-") and path.parts[-4:-1] == (
        "datafiles",
        "assets",
        "brushes",
    ):
        return any((b / "brushes" / path.name).is_file() for b in builtins)
    return False


external = sorted(
    {
        x
        for x in bpy.utils.blend_paths(absolute=True, packed=False)
        if x and not bundled(x)
    }
)
if a["action"] in ("demo", "audit"):
    groups = {}
    for m in D.meshes:
        h = hashlib.sha256()
        # Compare source geometry in bulk, without allocating a string per vertex.
        for seq, key, count, typ in (
            (m.vertices, "co", 3, "f"),
            (m.edges, "vertices", 2, "i"),
            (m.loops, "vertex_index", 1, "i"),
            (m.polygons, "loop_start", 1, "i"),
        ):
            buf = array(typ, [0]) * (len(seq) * count)
            if buf:
                seq.foreach_get(key, buf)
            h.update(len(buf).to_bytes(8, "big"))
            h.update(buf)
            del buf
        groups.setdefault(h.hexdigest(), []).append(m.name)
    report = dict(
        version=bpy.app.version_string,
        devices=devices,
        load_s=loaded,
        bytes=p.stat().st_size,
        objects=len(s.objects),
        faces=sum(len(m.polygons) for m in D.meshes),
        shared={m.name: m.users for m in D.meshes if m.users > 1},
        instances=sum(o.is_instancer for o in s.objects),
        similar=[g for g in groups.values() if len(g) > 1],
        images={i.name: list(i.size) for i in D.images},
        modifiers=[
            (o.name, m.type)
            for o in s.objects
            for m in o.modifiers
            if m.type
            in (
                "SUBSURF",
                "MULTIRES",
                "NODES",
                "CLOTH",
                "FLUID",
                "PARTICLE_SYSTEM",
                "DYNAMIC_PAINT",
                "BEVEL",
                "BOOLEAN",
            )
        ],
        unbaked=[
            o.name
            for o in s.objects
            for m in o.modifiers
            if hasattr(m, "point_cache") and not m.point_cache.is_baked
        ],
        unused=[
            b.name
            for col in (D.meshes, D.materials, D.images)
            for b in col
            if not b.users
        ],
        external=external,
        missing=[x for x in external if not Path(x).exists()],
        units=s.unit_settings.system,
        meters_per_unit=s.unit_settings.scale_length,
        collections=sorted(c.name for c in D.collections),
        resolution=[r.resolution_x, r.resolution_y],
        camera=s.camera.name if s.camera else None,
        fps=r.fps / r.fps_base,
        frames=[s.frame_start, s.frame_end],
    )
else:
    if not s.camera:
        raise ValueError("missing camera")
    if s.node_tree and any(
        n.type == "OUTPUT_FILE" and not n.mute for n in s.node_tree.nodes
    ):
        raise ValueError("disable shared compositor file outputs")
    if any(not Path(x).exists() for x in external):
        raise ValueError("missing external asset; run audit for details")
    mode = a["preset"]
    if a.get("version") and bpy.app.version_string != a["version"]:
        raise ValueError(f"Blender version mismatch: {bpy.app.version_string}")
    if r.use_multiview or (r.use_border and r.use_crop_to_border):
        raise ValueError("single camera uncropped frames required")

    def render(n, out):
        s.frame_set(n)
        if mode in ("preview", "trial", "final", "test"):
            r.resolution_x, r.resolution_y = a["size"]
            r.resolution_percentage = 100
        if mode == "preview":
            r.engine = "BLENDER_WORKBENCH"
            r.image_settings.file_format = "PNG"
            r.image_settings.color_depth = "8"
        else:
            r.engine = "CYCLES"
            c = s.cycles
            backend = a["device"]
            if backend != "CPU":
                if backend not in devices:
                    raise ValueError("unavailable device " + backend)
                pref.compute_device_type = backend
                for d in pref.devices:
                    d.use = d.type == backend
            c.device = "CPU" if backend == "CPU" else "GPU"
            c.samples = {"test": 2, "trial": 64, "final": 128}[mode]
            c.use_adaptive_sampling = True
            c.adaptive_min_samples = 1 if mode == "test" else 24
            c.adaptive_threshold = 0.01
            c.max_bounces = 8
            c.use_denoising = mode != "test"
            c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            c.seed = 42
            s.view_settings.view_transform = "AgX"
            r.image_settings.file_format = "OPEN_EXR"
            r.image_settings.color_depth = "16"
        if a.get("fps"):
            r.fps = a["fps"]
            r.fps_base = 1
        r.filepath = out
        bpy.ops.render.render(write_still=True)
        im = D.images.load(r.filepath, check_existing=False)
        if list(im.size) != a["size"]:
            raise ValueError("wrong dimensions")
        D.images.remove(im)
        return dict(
            version=bpy.app.version_string,
            load_s=loaded,
            total_s=time.monotonic() - started,
            size=a["size"],
            fps=r.fps / r.fps_base,
            device=a["device"],
            engine=r.engine,
        )

    for item in a["batch"]:
        if shutil.disk_usage(Path(item["out"]).parent).free < a.get("reserve", 0):
            raise RuntimeError("磁盘低于预留空间，已停止继续渲染")
        started = time.monotonic()
        info = render(item["frame"], item["out"])
        # A crash on a later frame must not discard already decoded results.
        ready = Path(item["out"]).with_suffix(".ready")
        ready.write_text(json.dumps(info, ensure_ascii=False), encoding="utf8")
    report = {"rendered": len(a["batch"])}
Path(a["report"]).write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
)
