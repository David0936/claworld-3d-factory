"""Build an original, print-oriented miniature roadster keepsake.

The asset is a small side-profile car badge / luggage tag called ``Route Loop``.
It is deliberately generic and does not copy a production vehicle, logo, or
customer asset.  The print collection contains one fused, static manifold mesh;
the studio camera, ground and lights live outside that collection.

Run either of these forms::

    python keepsake.py /absolute/path/to/output.blend
    blender -b --factory-startup -P keepsake.py -- /absolute/path/to/output.blend

Existing output files are never overwritten.  Geometry is expressed in
millimetres while the scene unit scale is 0.001 m per Blender unit, so the
pipeline's STL exporter reports the intended millimetre dimensions.

The most useful design parameters are grouped in ``build_scene``: base
thickness, panel relief, wheel radius, loop-hole radius, and the camera/light
positions can be adjusted without changing the construction helpers.
This is a digital demonstration sample; it has not been physically printed.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

TAU = math.tau


def _output_path() -> Path:
    if len(sys.argv) < 2:
        raise SystemExit("usage: keepsake.py /absolute/path/to/output.blend")
    target = Path(sys.argv[-1]).expanduser().resolve()
    if target.exists():
        raise FileExistsError(f"refusing to overwrite existing file: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _collection(name: str, parent: bpy.types.Collection) -> bpy.types.Collection:
    collection = bpy.data.collections.new(name)
    parent.children.link(collection)
    return collection


def _move_to_collection(
    obj: bpy.types.Object, collection: bpy.types.Collection
) -> None:
    for old in list(obj.users_collection):
        old.objects.unlink(obj)
    collection.objects.link(obj)


def _material(
    name: str,
    color: tuple[float, float, float, float],
    metallic: float,
    roughness: float,
    *,
    coat: float = 0.0,
) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = color
    material.metallic = metallic
    material.roughness = roughness
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
        if "Coat Roughness" in bsdf.inputs:
            bsdf.inputs["Coat Roughness"].default_value = 0.09
    return material


def _ccw(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Return a polygon in counter-clockwise order as viewed from +Z."""
    area = sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )
    return points if area > 0.0 else list(reversed(points))


def _rounded_rect(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    radius: float,
    segments: int = 8,
) -> list[tuple[float, float]]:
    """Sample a counter-clockwise rounded rectangle in the XY plane."""
    r = min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
    points: list[tuple[float, float]] = [(x0 + r, y0), (x1 - r, y0)]
    corners = (
        ((x1 - r, y0 + r), -math.pi / 2.0),
        ((x1 - r, y1 - r), 0.0),
        ((x0 + r, y1 - r), math.pi / 2.0),
        ((x0 + r, y0 + r), math.pi),
    )
    for corner_index, (center, start) in enumerate(corners):
        for step in range(1, segments + 1):
            angle = start + (math.pi / 2.0) * step / segments
            points.append(
                (center[0] + r * math.cos(angle), center[1] + r * math.sin(angle))
            )
        if corner_index == 0:
            points.append((x1, y1 - r))
        elif corner_index == 1:
            points.append((x0 + r, y1))
        elif corner_index == 2:
            points.append((x0, y0 + r))
    # The extra straight-edge points above make the arcs easier to inspect but
    # are harmless.  Drop consecutive duplicates before creating the mesh.
    cleaned: list[tuple[float, float]] = []
    for point in points:
        if not cleaned or math.dist(point, cleaned[-1]) > 1e-8:
            cleaned.append(point)
    if len(cleaned) > 1 and math.dist(cleaned[0], cleaned[-1]) < 1e-8:
        cleaned.pop()
    return _ccw(cleaned)


def _extruded_polygon(
    name: str,
    points: list[tuple[float, float]],
    z0: float,
    z1: float,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    points = _ccw(points)
    count = len(points)
    vertices = [(x, y, z0) for x, y in points] + [(x, y, z1) for x, y in points]
    faces: list[tuple[int, ...]] = [
        tuple(reversed(range(count))),
        tuple(range(count, count * 2)),
    ]
    for index in range(count):
        nxt = (index + 1) % count
        faces.append((index, nxt, count + nxt, count + index))
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def _cylinder(
    name: str,
    radius: float,
    z0: float,
    z1: float,
    center: tuple[float, float],
    collection: bpy.types.Collection,
    *,
    vertices: int = 64,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=z1 - z0,
        end_fill_type="NGON",
        location=(center[0], center[1], (z0 + z1) / 2.0),
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    return obj


def _discard(obj: bpy.types.Object) -> None:
    mesh = obj.data if obj.type == "MESH" else None
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh is not None and mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def _boolean(
    target: bpy.types.Object,
    cutter: bpy.types.Object,
    operation: str,
    label: str,
) -> None:
    """Apply one exact boolean and remove the temporary operand."""
    bpy.ops.object.select_all(action="DESELECT")
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    modifier = target.modifiers.new(label, "BOOLEAN")
    modifier.operation = operation
    modifier.solver = "EXACT"
    modifier.object = cutter
    result = bpy.ops.object.modifier_apply(modifier=modifier.name)
    if result != {"FINISHED"}:
        raise RuntimeError(f"boolean failed: {label}")
    _discard(cutter)


def _recalculate_normals(obj: bpy.types.Object) -> None:
    # The portable bpy wheel used by the local pipeline omits the optional
    # ``bmesh`` module.  Blender's mesh operator is available in both the wheel
    # and the full application, and keeps this sample runnable in either mode.
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.update()


def _apply_edge_softening(obj: bpy.types.Object) -> None:
    """Apply a modest 0.22 mm bevel suitable for small-scale printing."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bevel = obj.modifiers.new("Applied_print_edge_radius", "BEVEL")
    bevel.width = 0.22
    bevel.segments = 2
    bevel.limit_method = "ANGLE"
    bevel.angle_limit = math.radians(28.0)
    result = bpy.ops.object.modifier_apply(modifier=bevel.name)
    if result != {"FINISHED"}:
        raise RuntimeError("edge bevel failed")
    _recalculate_normals(obj)


def _assign_materials(
    obj: bpy.types.Object,
    base: bpy.types.Material,
    panel: bpy.types.Material,
    relief: bpy.types.Material,
    recess: bpy.types.Material,
) -> None:
    obj.data.materials.clear()
    for material in (base, panel, relief, recess):
        obj.data.materials.append(material)

    wheel_centers = ((-15.0, -7.0), (18.0, -7.0))
    for polygon in obj.data.polygons:
        center = polygon.center
        normal = polygon.normal
        is_hub_floor = any(
            math.hypot(center.x - wx, center.y - wy) < 2.48 and 5.82 <= center.z <= 6.08
            for wx, wy in wheel_centers
        )
        if is_hub_floor:
            polygon.material_index = 3
        elif normal.z > 0.78:
            if center.z >= 5.35:
                polygon.material_index = 2
            elif center.z >= 4.20:
                polygon.material_index = 1
            else:
                polygon.material_index = 0
        elif center.z >= 5.05:
            # Vertical cavity walls inherit the dark window/hub recess colour.
            polygon.material_index = 3
        elif center.z >= 4.25:
            polygon.material_index = 1
        else:
            polygon.material_index = 0


def _look_at(obj: bpy.types.Object, target: tuple[float, float, float]) -> None:
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _area_light(
    name: str,
    location: tuple[float, float, float],
    energy: float,
    color: tuple[float, float, float],
    size: float,
    target: tuple[float, float, float],
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = energy
    data.color = color
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = location
    _look_at(obj, target)
    return obj


def _setup_world(scene: bpy.types.Scene) -> None:
    world = bpy.data.worlds.new("RouteLoop_Studio_World")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.50, 0.61, 0.71, 1.0)
        background.inputs["Strength"].default_value = 0.34
    scene.world = world


def _setup_render(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 640
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False
    scene.render.fps = 24
    scene.render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = 1
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.seed = 42
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.view_settings.exposure = 1.15
    except (AttributeError, TypeError, ValueError):
        pass


def build_scene(output: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Route_Loop_Mini_Roadster_Tag"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.unit_settings.scale_length = 0.001
    _setup_world(scene)
    _setup_render(scene)

    # ------------------------------------------------------------------
    # Geometry parameters.  All dimensions here are millimetres in mesh
    # coordinates (1 Blender unit = 1 mm because scale_length is 0.001).
    # ------------------------------------------------------------------
    base_thickness = 4.0
    panel_top = 4.85
    loop_center = (-34.0, 0.0)
    loop_radius = 10.0
    loop_hole_radius = 4.20
    wheel_radius = 6.20
    wheel_centers = ((-15.0, -7.0), (18.0, -7.0))

    print_collection = _collection("Print", scene.collection)
    build_collection = _collection("_RouteLoop_Build", scene.collection)
    studio_collection = _collection("Studio", scene.collection)

    mat_base = _material(
        "MAT_Base_DeepTeal", (0.028, 0.16, 0.21, 1.0), 0.12, 0.30, coat=0.20
    )
    mat_panel = _material(
        "MAT_Panel_SeaGlass", (0.085, 0.58, 0.45, 1.0), 0.18, 0.28, coat=0.18
    )
    mat_relief = _material(
        "MAT_Relief_SunsetCopper", (0.96, 0.34, 0.075, 1.0), 0.23, 0.34, coat=0.14
    )
    mat_recess = _material("MAT_Recess_Night", (0.010, 0.022, 0.038, 1.0), 0.05, 0.34)

    # Extrude the tab and the main plate as a single outline. This keeps the
    # underside on Z=0 without a coplanar boolean or a protruding loop foot.
    outline = _rounded_rect(-34.0, 39.0, -18.0, 18.0, 6.0, 10)
    left = next(
        i
        for i, (x, y) in enumerate(outline)
        if math.isclose(x, loop_center[0]) and y < 0
    )
    ear = []
    for k in range(33):
        angle = math.pi * (0.5 + k / 32)
        ear.append(
            (
                loop_center[0] + loop_radius * math.cos(angle),
                loop_center[1] + loop_radius * math.sin(angle),
            )
        )
    base = _extruded_polygon(
        "RouteLoop_Base",
        outline[:left] + ear + outline[left:],
        0.0,
        base_thickness,
        build_collection,
    )

    # A shallow raised face plate leaves a readable contour around the car.
    panel = _extruded_polygon(
        "RouteLoop_FacePanel",
        _rounded_rect(-28.0, 34.0, -13.20, 13.20, 4.3, 10),
        3.60,
        panel_top,
        build_collection,
    )
    _boolean(base, panel, "UNION", "Union_face_panel")

    # Raised collar around the through-hole: it reads as a useful keyring
    # feature and joins the face plate at the right-hand edge of the loop ear.
    collar = _cylinder(
        "RouteLoop_HoleCollar", 6.25, 3.55, 5.10, loop_center, build_collection
    )
    _boolean(base, collar, "UNION", "Union_hole_collar")

    # Original generic roadster side silhouette.  The profile is intentionally
    # simplified for a small print and avoids a recognisable marque-specific car.
    car_body_points = [
        (-25.0, -5.0),
        (-23.0, -2.8),
        (-17.0, -1.2),
        (-10.0, 2.0),
        (-8.2, 7.1),
        (-2.5, 10.2),
        (5.4, 10.0),
        (10.4, 5.2),
        (13.0, 2.8),
        (21.8, 1.6),
        (27.7, -1.6),
        (30.0, -4.8),
        (28.0, -6.0),
        (-24.0, -6.0),
    ]
    body = _extruded_polygon(
        "RouteLoop_RoadsterBody", car_body_points, 4.45, 5.85, build_collection
    )
    _boolean(base, body, "UNION", "Union_roadster_body")

    for index, center in enumerate(wheel_centers, start=1):
        wheel = _cylinder(
            f"RouteLoop_Wheel_{index}",
            wheel_radius,
            4.48,
            6.15,
            center,
            build_collection,
        )
        _boolean(base, wheel, "UNION", f"Union_wheel_{index}")

    # The raised route stripe is a print-friendly, brand-neutral graphic cue.
    stripe_points = [
        (-23.2, -1.05),
        (21.8, -1.05),
        (28.4, -2.55),
        (29.0, -1.05),
        (22.0, 0.82),
        (-23.2, 0.82),
    ]
    stripe = _extruded_polygon(
        "RouteLoop_RouteStripe", stripe_points, 5.52, 6.52, build_collection
    )
    _boolean(base, stripe, "UNION", "Union_route_stripe")

    # Two recessed windows create a legible cabin while retaining a 0.7 mm
    # floor for single-material FDM/resin variants.
    rear_window = _extruded_polygon(
        "RouteLoop_RearWindow",
        [(-7.90, 2.65), (-6.25, 7.05), (-2.45, 9.00), (-0.85, 8.88), (-0.90, 2.65)],
        5.20,
        6.80,
        build_collection,
    )
    _boolean(base, rear_window, "DIFFERENCE", "Cut_rear_window")
    front_window = _extruded_polygon(
        "RouteLoop_FrontWindow",
        [(0.55, 2.65), (1.40, 8.72), (5.20, 8.24), (9.05, 4.10), (9.70, 2.65)],
        5.20,
        6.80,
        build_collection,
    )
    _boolean(base, front_window, "DIFFERENCE", "Cut_front_window")

    # Shallow wheel-hub pockets are recesses, not loose decorative parts.
    for index, center in enumerate(wheel_centers, start=1):
        hub = _cylinder(
            f"RouteLoop_HubPocket_{index}",
            2.30,
            5.92,
            6.80,
            center,
            build_collection,
            vertices=48,
        )
        _boolean(base, hub, "DIFFERENCE", f"Cut_hub_pocket_{index}")

    # The only through-hole is subtracted last so every fused layer remains
    # connected around the loop ear.
    through_hole = _cylinder(
        "RouteLoop_ThroughHole",
        loop_hole_radius,
        -1.0,
        8.0,
        loop_center,
        build_collection,
        vertices=64,
    )
    _boolean(base, through_hole, "DIFFERENCE", "Cut_keyring_through_hole")

    base.name = "RouteLoop_PrintMesh"
    _recalculate_normals(base)
    _apply_edge_softening(base)
    _assign_materials(base, mat_base, mat_panel, mat_relief, mat_recess)
    _move_to_collection(base, print_collection)
    base["design_name"] = "Route Loop original miniature roadster luggage tag"
    base["design_intent"] = "single connected print sample; generic vehicle silhouette"
    base["digital_demo_only"] = True
    base["physical_print_tested"] = False
    base["nominal_scale_mm"] = "83 x 36 x 6.52"
    base["adjustable_parameters"] = (
        "base_thickness, panel_top, loop_hole_radius, wheel_radius, camera and light positions"
    )

    # Remove the temporary build collection so Print remains exactly one mesh
    # object with no hidden construction operands.
    bpy.data.collections.remove(build_collection, do_unlink=True)

    # Studio-only ground and lighting.  None of these objects belong to Print.
    ground_material = _material("MAT_Studio_Matte", (0.24, 0.32, 0.37, 1.0), 0.0, 0.47)
    bpy.ops.mesh.primitive_plane_add(size=240.0, location=(0.0, 0.0, -0.001))
    ground = bpy.context.object
    ground.name = "Studio_Ground"
    _move_to_collection(ground, studio_collection)
    ground.data.materials.append(ground_material)

    camera_data = bpy.data.cameras.new("RouteLoop_Camera_Data")
    camera_data.lens = 54.0
    camera_data.sensor_width = 36.0
    camera = bpy.data.objects.new("RouteLoop_Camera", camera_data)
    studio_collection.objects.link(camera)
    camera.location = (-43.0, -82.0, 122.0)
    _look_at(camera, (-2.0, 0.0, 2.2))
    scene.camera = camera

    _area_light(
        "Studio_Key",
        (-64.0, -72.0, 112.0),
        72500.0,
        (1.0, 0.82, 0.70),
        52.0,
        (-2.0, 0.0, 2.0),
        studio_collection,
    )
    _area_light(
        "Studio_Fill",
        (72.0, -28.0, 68.0),
        35000.0,
        (0.58, 0.76, 1.0),
        48.0,
        (-2.0, 0.0, 2.0),
        studio_collection,
    )
    _area_light(
        "Studio_Rim",
        (15.0, 70.0, 94.0),
        34000.0,
        (1.0, 0.80, 0.60),
        38.0,
        (3.0, 2.0, 3.0),
        studio_collection,
    )

    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    print(f"saved {output}")


if __name__ == "__main__":
    build_scene(_output_path())
