"""Blender subprocess for color-managed stills, GLB and millimetre STL round trips."""

import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bpy

import bmesh  # isort: skip
import numpy as np
from mathutils import Matrix


def open_model(a):
    bpy.ops.wm.open_mainfile(filepath=a["file"], use_scripts=False)
    s = bpy.context.scene
    if a.get("version") and bpy.app.version_string != a["version"]:
        raise RuntimeError("Blender version mismatch")
    return s


def reset_stamps(s):
    for attr in s.render.bl_rna.properties.keys():
        if attr.startswith("use_stamp"):
            setattr(s.render, attr, False)
    s.render.stamp_note_text = ""


def clean_copy(a, s):
    # Files retain the Shading workspace's recent file-browser directory.
    # Empty the fixed-length UI buffers as well as setting the visible path.
    for screen in bpy.data.screens:
        for area in screen.areas:
            for sp in area.spaces:
                if sp.type == "FILE_BROWSER" and sp.params:
                    p = sp.params
                    p.directory = b" " * 1023
                    p.directory = b"//"
                    p.filename = " " * 254
                    p.filename = ""
    reset_stamps(s)
    if bpy.ops.wm.save_as_mainfile(
        filepath=a["dest"], copy=True, relative_remap=False, compress=False
    ) != {"FINISHED"}:
        raise ValueError("无法保存清理后的工程副本")
    return dict(ui_paths_reset=True)


def images(a):
    s = open_model(a)
    reset_stamps(s)
    s.view_settings.view_transform = "AgX"
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_depth = "8"
    s.render.image_settings.color_mode = "RGBA"
    dst = Path(a["dest"])
    for n in range(a["start"], a["end"] + 1):
        src = Path(a["folder"]) / f"{n:06}.exr"
        path = dst / f"{n:06}.png"
        s.frame_set(n)
        data = bpy.data.images.load(str(src), check_existing=False)
        data.save_render(str(path), scene=s)
        bpy.data.images.remove(data)
        test = bpy.data.images.load(str(path), check_existing=False)
        if list(test.size) != a["size"]:
            raise RuntimeError("PNG dimensions changed")
        bpy.data.images.remove(test)
    return {"converted": a["end"] - a["start"] + 1, "view": "AgX"}


def bounds_m(objects, scale):
    graph = bpy.context.evaluated_depsgraph_get()
    lower = np.full(3, np.inf)
    upper = np.full(3, -np.inf)
    for obj in objects:
        ob = obj.evaluated_get(graph)
        if not ob.data.vertices:
            continue
        xyz = np.empty(len(ob.data.vertices) * 3, dtype=np.float32)
        ob.data.vertices.foreach_get("co", xyz)
        mat = np.array(ob.matrix_world, dtype=np.float64)
        xyz = (xyz.reshape(-1, 3) @ mat[:3, :3].T + mat[:3, 3]) * scale
        lower = np.minimum(lower, xyz.min(axis=0))
        upper = np.maximum(upper, xyz.max(axis=0))
    if not np.isfinite([lower, upper]).all() or not (upper > lower).any():
        raise ValueError("GLB 边界无效")
    return np.array([lower, upper])


def matches(x, y):
    return np.allclose(x, y, rtol=0.00001, atol=0.000001) and np.allclose(
        x[1] - x[0], y[1] - y[0], rtol=0.00001, atol=0.000001
    )


def static_mesh(a, s, c):
    """Bake an explicitly authorized static geometry snapshot in metres."""
    fmt = a["action"]
    if a.get("geometry_only") is not True:
        raise ValueError("OBJ/FBX 需先确认静态几何交付")
    if s.unit_settings.system == "NONE":
        raise ValueError("静态交换需明确场景单位")
    s.frame_set(s.frame_start)
    scale = float(s.unit_settings.scale_length)
    src = list(c.all_objects)
    if not src or any(
        o.type != "MESH"
        or o.constraints
        or o.animation_data
        or o.data.animation_data
        or o.data.shape_keys
        or o.parent
        or o.instance_type != "NONE"
        or any(
            m.type
            in {"ARMATURE", "NODES", "FLUID", "CLOTH", "SOFT_BODY", "PARTICLE_SYSTEM"}
            for m in o.modifiers
        )
        for o in src
    ):
        raise ValueError(
            "静态几何仅接收独立网格。骨骼、层级、实例、动画或模拟要另行确认"
        )
    expected = bounds_m(src, scale)
    col = bpy.data.collections.new("GeometryOnly")
    s.collection.children.link(col)
    graph = bpy.context.evaluated_depsgraph_get()
    triangles = 0
    uv_objects = 0
    for idx, o in enumerate(src):
        ev = o.evaluated_get(graph)
        m = bpy.data.meshes.new_from_object(
            ev, preserve_all_data_layers=True, depsgraph=graph
        )
        if not m.polygons:
            raise ValueError("几何交换遇到空网格")
        m.name = f"Piece{idx + 1:04}"
        m.materials.clear()
        transform = Matrix.Scale(scale, 4) @ ev.matrix_world
        m.transform(transform)
        if transform.to_3x3().determinant() < 0:
            m.flip_normals()
        m.update()
        triangles += sum(len(p.vertices) - 2 for p in m.polygons)
        uv_objects += int(bool(m.uv_layers))
        col.objects.link(bpy.data.objects.new(m.name, m))
    s.unit_settings.scale_length = 1.0
    bpy.context.view_layer.update()
    if not matches(expected, bounds_m(col.objects, 1.0)):
        raise ValueError("静态几何烘焙后尺寸或位置改变")
    path = a["dest"]
    if fmt == "obj":
        result = bpy.ops.wm.obj_export(
            filepath=path,
            collection=col.name,
            global_scale=1.0,
            export_materials=False,
            export_uv=True,
            export_normals=True,
            export_triangulated_mesh=True,
            forward_axis="NEGATIVE_Z",
            up_axis="Y",
        )
    elif fmt == "fbx":
        # Blender's FBX exporter embeds the absolute native file even when
        # use_metadata=False. Load the isolated geometry into an unsaved file.
        with tempfile.TemporaryDirectory() as d:
            handle = col.name
            library = str(Path(d) / "geometry.blend")
            bpy.data.libraries.write(library, {col})
            bpy.ops.wm.read_factory_settings(use_empty=True)
            with bpy.data.libraries.load(library) as (_, data):
                data.collections = [handle]
            col = data.collections[0]
            bpy.context.scene.collection.children.link(col)
            bpy.context.view_layer.update()
        if bpy.data.filepath:
            raise ValueError("FBX 准备场景仍含母版路径")
        result = bpy.ops.export_scene.fbx(
            filepath=path,
            collection=col.name,
            object_types={"MESH"},
            use_custom_props=False,
            bake_anim=False,
            use_metadata=False,
            use_triangles=True,
            apply_unit_scale=True,
            axis_forward="-Z",
            axis_up="Y",
            path_mode="STRIP",
        )
    else:
        raise ValueError(fmt)
    if result != {"FINISHED"}:
        raise RuntimeError(f"{fmt} 导出未完成")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if fmt == "obj":
        result = bpy.ops.wm.obj_import(
            filepath=path, forward_axis="NEGATIVE_Z", up_axis="Y"
        )
    else:
        result = bpy.ops.import_scene.fbx(
            filepath=path, use_image_search=False, use_anim=False
        )
    loaded = list(bpy.context.scene.objects)
    if (
        result != {"FINISHED"}
        or len(loaded) != len(src)
        or any(
            o.type != "MESH" or not o.data.polygons or o.data.materials for o in loaded
        )
    ):
        raise ValueError(f"{fmt} 回读对象数量、类型或材质异常")
    if sum(len(o.data.polygons) for o in loaded) != triangles or any(
        len(p.vertices) != 3 for o in loaded for p in o.data.polygons
    ):
        raise ValueError(f"{fmt} 回读后三角面数变化")
    if sum(bool(o.data.uv_layers) for o in loaded) < uv_objects:
        raise ValueError(f"{fmt} 回读后 UV 丢失")
    actual = bounds_m(loaded, 1.0)
    if not matches(expected, actual):
        raise ValueError(
            f"{fmt} 回读位置或尺寸变化 {expected.tolist()} / {actual.tolist()}"
        )
    return dict(
        mesh_objects=len(loaded),
        triangles=triangles,
        unit="m",
        dimensions_m=(actual[1] - actual[0]).round(8).tolist(),
        world_bounds_checked=True,
        geometry_only=True,
        uv_meshes=uv_objects,
        notes="静态三角网格，Y 向上。无材质、骨架、装配约束或动画。",
    )


def remap_units(path, data, scale):
    # glTF uses metres. A wrapper above the original nodes scales geometry,
    # bind transforms and animated translations consistently without modifying
    # the binary animation or mesh buffers. Never overwrite the source blend.
    for scene in data["scenes"]:
        if not scene.get("nodes"):
            continue
        data["nodes"].append(
            {
                "name": "SceneUnitsToMetres",
                "scale": [scale] * 3,
                "children": scene["nodes"],
            }
        )
        scene["nodes"] = [len(data["nodes"]) - 1]
    buf = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    buf += b" " * (-len(buf) % 4)
    temp = path.with_suffix(".staging")
    with path.open("rb") as f, temp.open("xb") as out:
        magic, version, size, n, chunk = struct.unpack("<4sIIII", f.read(20))
        out.write(
            struct.pack("<4sIIII", magic, version, size - n + len(buf), len(buf), chunk)
        )
        out.write(buf)
        f.seek(n, 1)
        shutil.copyfileobj(f, out, 1024 * 1024)
    temp.replace(path)


def import_glb(path, animated, fps, base):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.render.fps_base = base
    if bpy.ops.import_scene.gltf(filepath=str(path)) != {"FINISHED"}:
        raise RuntimeError("GLB 回读失败")
    imported = [o for o in scene.objects if o.type == "MESH" and len(o.data.polygons)]
    if not imported or (animated and not bpy.data.actions):
        raise ValueError("GLB 回读后缺失网格或动作")
    scene.frame_set(0)
    return imported, bounds_m(imported, 1.0)


def glb(a, s, c):
    path = Path(a["dest"])
    meshes = [obj for obj in c.all_objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("导出集合没有网格")
    scale = (
        float(s.unit_settings.scale_length) if s.unit_settings.system != "NONE" else 1.0
    )
    fps, base = s.render.fps, s.render.fps_base
    s.frame_set(s.frame_start)
    expected = bounds_m(meshes, scale)
    animated = any(
        obj.animation_data
        and (obj.animation_data.action or obj.animation_data.nla_tracks)
        for obj in c.all_objects
    )
    if bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        collection=c.name,
        export_animations=True,
        export_animation_mode="SCENE",
        export_anim_scene_split_object=False,
        export_anim_slide_to_zero=True,
        export_frame_range=True,
        export_cameras=False,
        export_lights=False,
        export_extras=False,
        export_apply=True,
    ) != {"FINISHED"}:
        raise RuntimeError("GLB export failed")
    with path.open("rb") as f:
        magic, version, size, n, chunk = struct.unpack("<4sIIII", f.read(20))
        if (magic, version, size, chunk) != (
            b"glTF",
            2,
            path.stat().st_size,
            0x4E4F534A,
        ):
            raise ValueError("GLB 文件头异常")
        data = json.loads(f.read(n))
    if any(
        x.get("uri") and not x["uri"].startswith("data:")
        for k in ("images", "buffers")
        for x in data.get(k, [])
    ):
        raise ValueError("GLB 链接了外部资源")
    if data.get("cameras") or not data.get("meshes"):
        raise ValueError("GLB 为空或导出了相机")
    names = {o.name for o in c.all_objects}
    unexpected = [
        n.get("name")
        for n in data.get("nodes", [])
        if "mesh" in n and n.get("name") not in names
    ]
    if unexpected:
        raise ValueError(f"GLB 有集合外网格 {unexpected[:4]}")
    if animated and not data.get("animations"):
        raise ValueError("未导出源对象的动作")
    source_names = {obj.name for obj in meshes if len(obj.data.polygons)}
    absent = source_names - {
        node.get("name") for node in data["nodes"] if "mesh" in node
    }
    if absent:
        raise ValueError(f"GLB 缺少约定集合对象 {sorted(absent)[:5]}")
    imported, actual = import_glb(path, animated, fps, base)
    if (
        not matches(expected, actual)
        and scale != 1.0
        and matches(expected, actual * scale)
    ):
        remap_units(path, data, scale)
        imported, actual = import_glb(path, animated, fps, base)
    if not matches(expected, actual):
        raise ValueError(
            f"GLB 首帧世界坐标或尺寸变化 {expected.tolist()} / {actual.tolist()}"
        )
    return dict(
        mesh_objects=len(imported),
        animations=len(data.get("animations", [])),
        actions=len(bpy.data.actions),
        dimensions_m=(actual[1] - actual[0]).round(8).tolist(),
        world_bounds_checked=True,
        triangles=sum(
            sum(len(p.vertices) - 2 for p in o.data.polygons) for o in imported
        ),
    )


def measure(vertices):
    pts = list(vertices)
    spans = [max(v[i] for v in pts) - min(v[i] for v in pts) for i in range(3)]
    if any(not math.isfinite(d) or d <= 0 for d in spans):
        raise ValueError("几何尺寸无效")
    return spans


def stl(a, s, c):
    if s.unit_settings.system == "NONE":
        raise ValueError("STL 需先设置实际场景单位")
    items = list(c.all_objects)
    if len(items) != 1 or items[0].type != "MESH":
        raise ValueError("每个 STL 请选择一个静态网格的独立集合。拆件请分单验证")
    o = items[0]
    if o.animation_data or o.parent or o.constraints:
        raise ValueError("STL 需要独立静态网格")
    mul = s.unit_settings.scale_length * 1000
    obj = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    expected = measure((obj.matrix_world @ v.co) * mul for v in obj.data.vertices)
    if bpy.ops.wm.stl_export(
        filepath=a["dest"],
        collection=c.name,
        use_scene_unit=False,
        global_scale=mul,
        apply_modifiers=True,
        ascii_format=False,
    ) != {"FINISHED"}:
        raise RuntimeError("STL 导出失败")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if bpy.ops.wm.stl_import(
        filepath=a["dest"], use_scene_unit=False, global_scale=1.0
    ) != {"FINISHED"}:
        raise ValueError("STL 回读失败")
    obj = bpy.context.active_object
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.transform(obj.matrix_world)
    bm.normal_update()
    actual = measure(v.co for v in bm.verts)
    if any(abs(x - y) > max(0.001, x * 1e-5) for x, y in zip(expected, actual)):
        raise ValueError(f"STL 毫米尺寸不符 {expected}/{actual}")
    if (
        not bm.faces
        or any(not e.is_manifold or not e.is_contiguous for e in bm.edges)
        or any(not v.is_manifold for v in bm.verts)
    ):
        raise ValueError("STL 包含开口、法向不连续或非流形结构")
    if any(f.calc_area() < 1e-12 for f in bm.faces):
        raise ValueError("STL 有零面积三角形")
    seen = set()
    queue = [next(iter(bm.faces))]
    while queue:
        f = queue.pop()
        if f not in seen:
            seen.add(f)
            queue.extend(nb for e in f.edges for nb in e.link_faces if nb not in seen)
    if len(seen) != len(bm.faces):
        raise ValueError("STL 含多个独立壳体，需要分别确认")
    v = bm.calc_volume(signed=True)
    if not math.isfinite(v) or v <= 0:
        raise ValueError("STL 体积或朝向异常")
    result = dict(
        dimensions_mm=[round(x, 4) for x in actual],
        volume_mm3=round(v, 4),
        triangles=len(bm.faces),
        shells=1,
        checks="单壳、边、法向、体积与三轴尺寸。仍需查自交、壁厚、配合和实机切片",
    )
    bm.free()
    return result


def run(a):
    if a["action"] == "images":
        return images(a)
    scene = open_model(a)
    if a["action"] == "blend":
        return clean_copy(a, scene)
    collection = bpy.data.collections.get(a["collection"])
    if not collection:
        raise ValueError("目标集合不存在")
    return {"glb": glb, "stl": stl, "obj": static_mesh, "fbx": static_mesh}[
        a["action"]
    ](a, scene, collection)


a = json.loads(Path(sys.argv[-1]).read_text(encoding="utf8"))
result = run(a)
Path(a["report"]).write_text(
    json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf8"
)
