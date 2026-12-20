import hashlib
import json
import sys
import time
from pathlib import Path

import bpy

t = time.monotonic()
a = json.loads(sys.argv[-1])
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
if a["action"] in ("demo", "audit"):
    groups = {}
    for m in D.meshes:
        h = hashlib.sha256()
        for v in m.vertices:
            h.update(str(tuple(v.co)).encode())
        for f in m.polygons:
            h.update(str(tuple(f.vertices)).encode())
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
        missing=[
            x
            for x in bpy.utils.blend_paths(absolute=True, packed=False)
            if x and not Path(x).exists()
        ],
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
    mode = a["preset"]
    s.frame_set(a["frame"])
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
    r.filepath = a["out"]
    bpy.ops.render.render(write_still=True)
    im = D.images.load(r.filepath, check_existing=False)
    if list(im.size) != a["size"]:
        raise ValueError("wrong dimensions")
    report = dict(
        version=bpy.app.version_string,
        load_s=loaded,
        total_s=time.monotonic() - t,
        size=list(im.size),
        fps=r.fps / r.fps_base,
        device=a["device"],
        engine=r.engine,
    )
Path(a["report"]).write_text(json.dumps(report, ensure_ascii=False, indent=2))
