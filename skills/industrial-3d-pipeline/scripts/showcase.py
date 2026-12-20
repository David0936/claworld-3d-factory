"""Build a small, self-contained industrial showcase asset.

This is intentionally a presentation model rather than a manufacturing model.  It
creates a desktop planetary gear reducer, gives each visible component a stable
name, and animates a clean axial exploded view.  The script can be run with the
bundled bpy Python or with Blender's ``-P`` option::

    python showcase.py /absolute/path/to/showcase.blend
    blender -b --factory-startup -P showcase.py -- /absolute/path/to/showcase.blend

The last command-line argument is the only input.  Existing output files are
never overwritten.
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
        raise SystemExit("usage: showcase.py /absolute/path/to/output.blend")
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
    for old_collection in list(obj.users_collection):
        old_collection.objects.unlink(obj)
    collection.objects.link(obj)


def _material(
    name: str,
    color: tuple[float, float, float, float],
    metallic: float,
    roughness: float,
    *,
    coat: float = 0.0,
    coat_roughness: float = 0.08,
) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = color
    material.metallic = metallic
    material.roughness = roughness
    nodes = material.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
        if "Coat Roughness" in bsdf.inputs:
            bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    return material


def _assign(
    obj: bpy.types.Object, material: bpy.types.Material, role: str
) -> bpy.types.Object:
    obj.data.materials.append(material)
    obj["component_role"] = role
    return obj


def _bevel(obj: bpy.types.Object, width: float, segments: int = 3) -> None:
    modifier = obj.modifiers.new("Precision_edge_radius", "BEVEL")
    modifier.width = width
    modifier.segments = segments
    modifier.limit_method = "ANGLE"


def _rounded_box(
    name: str,
    dimensions: tuple[float, float, float],
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    bevel_width: float = 0.10,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    _bevel(obj, bevel_width, 3)
    return obj


def _cylinder_x(
    name: str,
    radius: float,
    depth: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    *,
    vertices: int = 48,
    bevel_width: float = 0.025,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        end_fill_type="NGON",
        location=location,
        rotation=(0.0, math.pi / 2.0, 0.0),
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    if bevel_width > 0:
        _bevel(obj, bevel_width, 2)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _torus_x(
    name: str,
    major_radius: float,
    minor_radius: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(
        major_segments=48,
        minor_segments=12,
        major_radius=major_radius,
        minor_radius=minor_radius,
        location=location,
        rotation=(0.0, math.pi / 2.0, 0.0),
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _gear(
    name: str,
    radius: float,
    teeth: int,
    thickness: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    *,
    root_ratio: float = 0.78,
) -> bpy.types.Object:
    """Create a low-poly but unmistakable spur gear along the X axis."""
    # Four stations per tooth give short flats on the root and a readable tooth.
    points = teeth * 4
    ring: list[tuple[float, float]] = []
    for index in range(points):
        phase = index % 4
        angle = TAU * index / points
        radial = radius if phase in (1, 2) else radius * root_ratio
        ring.append((radial * math.cos(angle), radial * math.sin(angle)))

    vertices: list[tuple[float, float, float]] = []
    half = thickness / 2.0
    for x in (-half, half):
        vertices.extend((x, y, z) for y, z in ring)
    faces: list[tuple[int, ...]] = []
    faces.append(tuple(range(points - 1, -1, -1)))
    faces.append(tuple(range(points, points * 2)))
    for index in range(points):
        nxt = (index + 1) % points
        faces.append((index, nxt, points + nxt, points + index))

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    _assign(obj, material, role)
    _bevel(obj, min(0.035, thickness * 0.17), 2)
    return obj


def _annular_disc(
    name: str,
    outer_radius: float,
    inner_radius: float,
    thickness: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
) -> bpy.types.Object:
    """Create a true annular plate without a boolean dependency."""
    segments = 64
    vertices: list[tuple[float, float, float]] = []
    half = thickness / 2.0
    for x in (-half, half):
        for radius in (outer_radius, inner_radius):
            for index in range(segments):
                angle = TAU * index / segments
                vertices.append((x, radius * math.cos(angle), radius * math.sin(angle)))

    # Index sets: bottom outer, bottom inner, top outer, top inner.
    bo, bi, to, ti = 0, segments, segments * 2, segments * 3
    faces: list[tuple[int, ...]] = []
    for index in range(segments):
        nxt = (index + 1) % segments
        faces.extend(
            (
                (bo + index, bo + nxt, to + nxt, to + index),
                (bi + nxt, bi + index, ti + index, ti + nxt),
                (to + index, to + nxt, ti + nxt, ti + index),
                (bo + nxt, bo + index, bi + index, bi + nxt),
            )
        )

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = location
    _assign(obj, material, role)
    _bevel(obj, 0.018, 2)
    return obj


def _animate_axial(
    obj: bpy.types.Object,
    offset: float,
    *,
    influence: float = 1.0,
    max_start: int = 48,
    max_end: int = 55,
) -> None:
    """Animate axial separation with a symmetric, eased return."""
    origin = obj.location.copy()
    displacement = Vector((offset * influence, 0.0, 0.0))
    keys = (
        (1, 0.0),
        (38, 0.0),
        (42, 0.34),
        (max_start, 1.0),
        (max_end, 1.0),
        (70, 0.34),
        (96, 0.0),
    )
    for frame, factor in keys:
        obj.location = origin + displacement * factor
        obj.keyframe_insert(data_path="location", frame=frame)
    if obj.animation_data and obj.animation_data.action:
        for fcurve in obj.animation_data.action.fcurves:
            for key in fcurve.keyframe_points:
                key.interpolation = "BEZIER"
                key.handle_left_type = "AUTO_CLAMPED"
                key.handle_right_type = "AUTO_CLAMPED"


def _look_at(camera: bpy.types.Object, target: tuple[float, float, float]) -> None:
    direction = Vector(target) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _area_light(
    name: str,
    location: tuple[float, float, float],
    energy: float,
    color: tuple[float, float, float],
    size: float,
    target: tuple[float, float, float],
) -> bpy.types.Object:
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = energy
    data.color = color
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    _look_at(obj, target)
    return obj


def _world_setup(scene: bpy.types.Scene) -> None:
    world = bpy.data.worlds.new("World_Studio_Navy")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.008, 0.014, 0.028, 1.0)
        background.inputs["Strength"].default_value = 0.24


def _render_setup(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    render = scene.render
    render.resolution_x = 960
    render.resolution_y = 540
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.film_transparent = False
    render.fps = 24
    render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = 96
    render.use_file_extension = True
    render.image_settings.color_mode = "RGBA"

    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.seed = 42

    # Display settings are deliberately useful when a reviewer switches to
    # Workbench.  Each assignment is guarded because studio-light names vary.
    try:
        shading = scene.display.shading
        shading.light = "STUDIO"
        shading.color_type = "MATERIAL"
        shading.show_shadows = True
        shading.show_cavity = True
        shading.cavity_type = "WORLD"
        shading.curvature_ridge_factor = 1.4
        shading.curvature_valley_factor = 1.1
        shading.show_specular_highlight = True
    except (AttributeError, TypeError, ValueError):
        pass

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except (AttributeError, TypeError, ValueError):
        pass


def build_scene(output: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Planetary_Reducer_Showcase"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "METERS"

    _world_setup(scene)
    _render_setup(scene)

    # Product is the only top-level collection containing product geometry.
    product = _collection("Product", scene.collection)
    housing = _collection("Housing", product)
    gearset = _collection("Gearset", product)
    shafts = _collection("Shafts", product)
    fasteners = _collection("Fasteners", product)
    support = _collection("Support", product)

    mat_housing = _material(
        "MAT_Housing_Matte_Navy", (0.028, 0.095, 0.17, 1.0), 0.72, 0.28, coat=0.18
    )
    mat_housing_edge = _material(
        "MAT_Housing_Edge_Blue", (0.045, 0.18, 0.30, 1.0), 0.68, 0.24, coat=0.22
    )
    mat_steel = _material("MAT_Steel_Satin", (0.32, 0.40, 0.46, 1.0), 0.92, 0.2)
    mat_dark_steel = _material("MAT_Steel_Dark", (0.035, 0.055, 0.068, 1.0), 0.86, 0.24)
    mat_gear = _material("MAT_Gear_Steel", (0.44, 0.53, 0.59, 1.0), 0.94, 0.18)
    mat_gear_warm = _material(
        "MAT_Gear_Bronze", (0.78, 0.24, 0.045, 1.0), 0.82, 0.22, coat=0.12
    )
    mat_accent = _material(
        "MAT_Accent_Copper", (0.80, 0.16, 0.035, 1.0), 0.88, 0.2, coat=0.18
    )
    mat_fastener = _material("MAT_Fastener_Steel", (0.48, 0.55, 0.58, 1.0), 0.96, 0.16)
    mat_rubber = _material("MAT_Support_Rubber", (0.018, 0.023, 0.028, 1.0), 0.08, 0.72)

    center_z = 1.48

    # Split shell halves leave a legible central window during the exploded view.
    shell_front = _rounded_box(
        "Housing_Shell_Front",
        (1.56, 2.96, 2.60),
        (0.79, 0.0, center_z),
        housing,
        mat_housing,
        "outer housing front half",
        0.20,
    )
    shell_rear = _rounded_box(
        "Housing_Shell_Rear",
        (1.56, 2.96, 2.60),
        (-0.79, 0.0, center_z),
        housing,
        mat_housing,
        "outer housing rear half",
        0.20,
    )
    seam_front = _rounded_box(
        "Housing_Seam_Front",
        (0.12, 2.74, 2.34),
        (1.54, 0.0, center_z),
        housing,
        mat_housing_edge,
        "front shell seam",
        0.055,
    )
    seam_rear = _rounded_box(
        "Housing_Seam_Rear",
        (0.12, 2.74, 2.34),
        (-1.54, 0.0, center_z),
        housing,
        mat_housing_edge,
        "rear shell seam",
        0.055,
    )

    flange_front = _cylinder_x(
        "Housing_Front_Flange",
        1.62,
        0.24,
        (1.78, 0.0, center_z),
        housing,
        mat_housing_edge,
        "front output flange",
    )
    flange_rear = _cylinder_x(
        "Housing_Rear_Flange",
        1.52,
        0.22,
        (-1.78, 0.0, center_z),
        housing,
        mat_housing_edge,
        "rear input flange",
    )
    front_face = _cylinder_x(
        "Housing_Front_Face",
        1.27,
        0.11,
        (1.94, 0.0, center_z),
        housing,
        mat_dark_steel,
        "front flange face",
        vertices=64,
        bevel_width=0.018,
    )
    rear_face = _cylinder_x(
        "Housing_Rear_Face",
        1.18,
        0.10,
        (-1.94, 0.0, center_z),
        housing,
        mat_dark_steel,
        "rear flange face",
        vertices=64,
        bevel_width=0.018,
    )
    front_lip = _torus_x(
        "Housing_Front_Lip",
        1.42,
        0.065,
        (2.01, 0.0, center_z),
        housing,
        mat_accent,
        "front flange accent lip",
    )
    rear_lip = _torus_x(
        "Housing_Rear_Lip",
        1.30,
        0.052,
        (-2.00, 0.0, center_z),
        housing,
        mat_accent,
        "rear flange accent lip",
    )

    # Two internal bearing plates make the open assembly read as a real gearbox.
    plate_front = _annular_disc(
        "Housing_Internal_BearingPlate_Front",
        1.18,
        0.84,
        0.12,
        (0.98, 0.0, center_z),
        housing,
        mat_dark_steel,
        "front internal bearing plate",
    )
    plate_rear = _annular_disc(
        "Housing_Internal_BearingPlate_Rear",
        1.18,
        0.84,
        0.12,
        (-0.98, 0.0, center_z),
        housing,
        mat_dark_steel,
        "rear internal bearing plate",
    )

    # A coaxial input/output shaft and a smaller carrier shaft.
    shaft_input = _cylinder_x(
        "Shaft_Input",
        0.18,
        4.55,
        (-0.42, 0.0, center_z),
        shafts,
        mat_steel,
        "input shaft",
        vertices=32,
        bevel_width=0.018,
    )
    shaft_output = _cylinder_x(
        "Shaft_Output",
        0.23,
        4.90,
        (0.42, 0.0, center_z),
        shafts,
        mat_steel,
        "output shaft",
        vertices=32,
        bevel_width=0.022,
    )
    shaft_collar_front = _cylinder_x(
        "Shaft_Output_Collar",
        0.36,
        0.25,
        (1.76, 0.0, center_z),
        shafts,
        mat_accent,
        "output shaft collar",
        vertices=40,
        bevel_width=0.028,
    )
    shaft_collar_rear = _cylinder_x(
        "Shaft_Input_Collar",
        0.29,
        0.22,
        (-1.76, 0.0, center_z),
        shafts,
        mat_accent,
        "input shaft collar",
        vertices=40,
        bevel_width=0.025,
    )

    # A compact planetary set: sun, three planets and a ring/carrier.
    gear_sun = _gear(
        "Gear_Sun_12T",
        0.54,
        12,
        0.30,
        (-0.05, 0.0, center_z),
        gearset,
        mat_gear_warm,
        "sun gear",
    )
    gear_planet_a = _gear(
        "Gear_Planet_A_10T",
        0.34,
        10,
        0.24,
        (0.0, 0.78, center_z),
        gearset,
        mat_gear,
        "planet gear A",
    )
    gear_planet_b = _gear(
        "Gear_Planet_B_10T",
        0.34,
        10,
        0.24,
        (0.0, -0.78, center_z),
        gearset,
        mat_gear,
        "planet gear B",
    )
    gear_planet_c = _gear(
        "Gear_Planet_C_10T",
        0.34,
        10,
        0.24,
        (0.0, 0.0, center_z + 0.78),
        gearset,
        mat_gear,
        "planet gear C",
    )
    ring_gear = _annular_disc(
        "Gear_Ring_28T",
        1.12,
        0.88,
        0.22,
        (0.02, 0.0, center_z),
        gearset,
        mat_gear,
        "internal ring gear",
    )
    carrier = _cylinder_x(
        "Gear_Carrier",
        0.96,
        0.15,
        (0.25, 0.0, center_z),
        gearset,
        mat_steel,
        "planet carrier",
        vertices=48,
        bevel_width=0.02,
    )
    carrier_hub = _cylinder_x(
        "Gear_Carrier_Hub",
        0.30,
        0.38,
        (0.25, 0.0, center_z),
        gearset,
        mat_accent,
        "planet carrier hub",
        vertices=40,
        bevel_width=0.025,
    )

    # Six front and six rear captive bolts, deliberately independent objects.
    for side, x, sign in (("Front", 2.105, 1.0), ("Rear", -2.055, -1.0)):
        for index in range(6):
            angle = TAU * index / 6.0 + math.pi / 6.0
            y = 1.08 * math.cos(angle)
            z = center_z + 1.08 * math.sin(angle)
            bolt = _cylinder_x(
                f"Fastener_{side}_{index + 1:02d}",
                0.105,
                0.13,
                (x, y, z),
                fasteners,
                mat_fastener,
                f"{side.lower()} flange captive bolt",
                vertices=6,
                bevel_width=0.012,
            )
            # The offset is on the same side as its flange, keeping the bolt
            # attached visually while the assembly opens.
            _animate_axial(bolt, 2.50 * sign)

    # Product support stays on the bench while the housing opens above it.
    _rounded_box(
        "Support_BasePlate",
        (3.80, 2.10, 0.24),
        (0.0, 0.0, 0.18),
        support,
        mat_dark_steel,
        "support base plate",
        0.08,
    )
    _rounded_box(
        "Support_Foot_Left",
        (0.62, 2.42, 0.28),
        (-1.15, 0.0, 0.43),
        support,
        mat_rubber,
        "left vibration foot",
        0.10,
    )
    _rounded_box(
        "Support_Foot_Right",
        (0.62, 2.42, 0.28),
        (1.15, 0.0, 0.43),
        support,
        mat_rubber,
        "right vibration foot",
        0.10,
    )

    # Axial separation offsets.  The 48--55 plateau is intentionally the most
    # open view so a reviewer can inspect each component without a label card.
    for obj, offset in (
        (shell_front, 1.65),
        (seam_front, 1.65),
        (flange_front, 2.35),
        (front_face, 2.55),
        (front_lip, 2.60),
        (plate_front, 1.25),
        (shaft_output, 2.20),
        (shaft_collar_front, 2.40),
        (shell_rear, -1.65),
        (seam_rear, -1.65),
        (flange_rear, -2.35),
        (rear_face, -2.55),
        (rear_lip, -2.60),
        (plate_rear, -1.25),
        (shaft_input, -2.20),
        (shaft_collar_rear, -2.40),
        (gear_sun, 0.34),
        (gear_planet_a, 0.46),
        (gear_planet_b, 0.46),
        (gear_planet_c, 0.46),
        (ring_gear, -0.28),
        (carrier, 0.18),
        (carrier_hub, 0.18),
    ):
        _animate_axial(obj, offset)

    # Bench and studio helpers intentionally live outside Product so the asset
    # collection can later be exported as a clean GLB root.
    environment = _collection("Environment", scene.collection)
    mat_ground = _material("MAT_Studio_Ground", (0.014, 0.021, 0.032, 1.0), 0.05, 0.55)
    bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 0.0, 0.0))
    ground = bpy.context.object
    ground.name = "Studio_Ground"
    _move_to_collection(ground, environment)
    _assign(ground, mat_ground, "studio ground")

    # A very low pedestal shadow catcher shape makes the feet readable without
    # adding a distracting second product.
    _rounded_box(
        "Studio_Pedestal",
        (5.5, 3.8, 0.16),
        (0.0, 0.0, 0.08),
        environment,
        mat_ground,
        "studio pedestal",
        0.06,
    )

    camera_data = bpy.data.cameras.new("Camera_Showcase_ThreeQuarter")
    camera = bpy.data.objects.new("Camera_Showcase_ThreeQuarter", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (10.4, -14.0, 8.0)
    camera_data.lens = 58.0
    camera_data.sensor_width = 36.0
    _look_at(camera, (0.0, 0.0, 1.38))
    scene.camera = camera

    _area_light(
        "Light_Key_Warm",
        (5.5, -7.5, 10.5),
        1150.0,
        (1.0, 0.78, 0.58),
        5.0,
        (0.0, 0.0, 1.2),
    )
    _area_light(
        "Light_Fill_Cool",
        (-6.0, -4.0, 6.0),
        850.0,
        (0.42, 0.62, 1.0),
        4.0,
        (0.0, 0.0, 1.3),
    )
    _area_light(
        "Light_Rim", (3.5, 5.8, 8.2), 1300.0, (0.50, 0.72, 1.0), 3.5, (0.2, 0.0, 1.5)
    )
    _area_light(
        "Light_Front_Soft",
        (8.0, -2.0, 4.0),
        420.0,
        (1.0, 0.38, 0.18),
        2.2,
        (1.0, 0.0, 1.4),
    )

    # Helpful metadata is inside the blend and contains no machine-specific path.
    scene["showcase_asset"] = "desktop planetary gear reducer"
    scene["showcase_scope"] = "presentation model; not a manufacturing design"
    scene["showcase_animation"] = "axial explode and reset, frames 1-96 at 24 fps"
    scene["product_collection"] = "Product"
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))


def main() -> None:
    build_scene(_output_path())


if __name__ == "__main__":
    main()
