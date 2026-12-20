"""Build an original, presentation-ready miniature artist studio interior.

This is a self-contained concept sample for furniture and interior
visualisation.  It uses only procedural Blender materials: there are no
external textures, logos, fonts, customer assets, or machine-specific paths.
The main room geometry lives in ``Room``; the floor and open two-wall studio
backdrop, camera, and lights are kept in separate collections so the room can
be inspected or exported independently.

Run either of these forms::

    python studio.py /absolute/path/to/studio.blend
    blender -b --factory-startup -P studio.py -- /absolute/path/to/studio.blend

The last command-line argument is the only input.  Existing output files are
never overwritten.  Dimensions are expressed in metres and the scene is a
single still frame.  This sample is intended for BLEND and PNG presentation;
GLB export can be useful for geometry review, but procedural wood and fabric
materials may need replacement in a target viewer.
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
        raise SystemExit("usage: studio.py /absolute/path/to/output.blend")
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


def _set_input(node: bpy.types.Node, name: str, value) -> None:
    socket = node.inputs.get(name)
    if socket is not None:
        socket.default_value = value


def _simple_material(
    name: str,
    color: tuple[float, float, float, float],
    roughness: float,
    *,
    metallic: float = 0.0,
    coat: float = 0.0,
) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = color
    nodes = material.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    _set_input(bsdf, "Base Color", color)
    _set_input(bsdf, "Roughness", roughness)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Coat Weight", coat)
    _set_input(bsdf, "Coat Roughness", 0.08)
    return material


def _wood_material(
    name: str,
    dark: tuple[float, float, float, float],
    light: tuple[float, float, float, float],
    *,
    scale: float = 5.0,
    distortion: float = 7.0,
) -> bpy.types.Material:
    """Create warm procedural grain with a small-scale bump."""
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = light
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()

    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (620, 40)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (360, 40)
    _set_input(bsdf, "Roughness", 0.34)
    _set_input(bsdf, "Coat Weight", 0.12)
    _set_input(bsdf, "Coat Roughness", 0.12)

    coordinates = nodes.new("ShaderNodeTexCoord")
    coordinates.location = (-900, 40)
    mapping = nodes.new("ShaderNodeMapping")
    mapping.location = (-720, 40)
    mapping.vector_type = "POINT"
    _set_input(mapping, "Scale", (1.3, scale, 1.0))

    wave = nodes.new("ShaderNodeTexWave")
    wave.location = (-510, 130)
    wave.wave_type = "BANDS"
    wave.bands_direction = "Y"
    _set_input(wave, "Scale", 3.0)
    _set_input(wave, "Distortion", distortion)
    _set_input(wave, "Detail", 5.0)
    _set_input(wave, "Detail Scale", 2.0)

    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-510, -130)
    _set_input(noise, "Scale", 3.2)
    _set_input(noise, "Detail", 5.0)
    _set_input(noise, "Roughness", 0.68)

    multiply = nodes.new("ShaderNodeMixRGB")
    multiply.location = (-260, 70)
    multiply.blend_type = "MULTIPLY"
    _set_input(multiply, "Fac", 0.78)

    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-30, 100)
    ramp.color_ramp.elements.remove(ramp.color_ramp.elements[1])
    first = ramp.color_ramp.elements[0]
    first.position = 0.27
    first.color = dark
    second = ramp.color_ramp.elements.new(0.59)
    second.color = tuple(
        dark[index] * 0.45 + light[index] * 0.55 for index in range(3)
    ) + (1.0,)
    third = ramp.color_ramp.elements.new(0.82)
    third.color = light

    bump = nodes.new("ShaderNodeBump")
    bump.location = (130, -130)
    _set_input(bump, "Strength", 0.17)
    _set_input(bump, "Distance", 0.075)

    links.new(coordinates.outputs["Generated"], mapping.inputs["Vector"])
    links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    links.new(wave.outputs["Color"], multiply.inputs[1])
    links.new(noise.outputs["Fac"], multiply.inputs[2])
    links.new(multiply.outputs["Color"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    return material


def _fabric_material(
    name: str,
    color: tuple[float, float, float, float],
    accent: tuple[float, float, float, float],
) -> bpy.types.Material:
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    material.diffuse_color = color
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = (470, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (210, 0)
    _set_input(bsdf, "Roughness", 0.72)
    _set_input(bsdf, "Coat Weight", 0.035)
    texcoord = nodes.new("ShaderNodeTexCoord")
    texcoord.location = (-720, 0)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.location = (-500, 0)
    _set_input(noise, "Scale", 22.0)
    _set_input(noise, "Detail", 3.0)
    _set_input(noise, "Roughness", 0.8)
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-240, 110)
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = color
    ramp.color_ramp.elements[1].position = 0.76
    ramp.color_ramp.elements[1].color = accent
    bump = nodes.new("ShaderNodeBump")
    bump.location = (-5, -130)
    _set_input(bump, "Strength", 0.22)
    _set_input(bump, "Distance", 0.025)
    links.new(texcoord.outputs["Generated"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    return material


def _assign(
    obj: bpy.types.Object, material: bpy.types.Material, role: str
) -> bpy.types.Object:
    obj.data.materials.append(material)
    obj["component_role"] = role
    return obj


def _bevel(obj: bpy.types.Object, width: float, segments: int = 3) -> None:
    modifier = obj.modifiers.new("Soft_Rounded_Edges", "BEVEL")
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
    *,
    bevel_width: float = 0.06,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    obj.rotation_euler = rotation
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    if bevel_width > 0.0:
        _bevel(obj, bevel_width, 4)
    return obj


def _cylinder(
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
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=depth,
        end_fill_type="NGON",
        location=location,
        rotation=rotation,
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    if bevel_width > 0.0:
        _bevel(obj, bevel_width, 3)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _cone(
    name: str,
    radius_bottom: float,
    radius_top: float,
    depth: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    *,
    vertices: int = 48,
    bevel_width: float = 0.018,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices,
        radius1=radius_bottom,
        radius2=radius_top,
        depth=depth,
        end_fill_type="NGON",
        location=location,
        rotation=rotation,
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    if bevel_width > 0.0:
        _bevel(obj, bevel_width, 3)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _sphere(
    name: str,
    dimensions: tuple[float, float, float],
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    *,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=32,
        ring_count=16,
        location=location,
        rotation=rotation,
    )
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _torus(
    name: str,
    major_radius: float,
    minor_radius: float,
    location: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
    *,
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bpy.ops.mesh.primitive_torus_add(
        major_segments=48,
        minor_segments=16,
        major_radius=major_radius,
        minor_radius=minor_radius,
        location=location,
        rotation=rotation,
    )
    obj = bpy.context.object
    obj.name = name
    _move_to_collection(obj, collection)
    _assign(obj, material, role)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj


def _cylinder_between(
    name: str,
    radius: float,
    start: tuple[float, float, float],
    end: tuple[float, float, float],
    collection: bpy.types.Collection,
    material: bpy.types.Material,
    role: str,
) -> bpy.types.Object:
    a = Vector(start)
    b = Vector(end)
    direction = b - a
    length = direction.length
    if length <= 1e-6:
        raise ValueError(f"zero-length cylinder: {name}")
    midpoint = (a + b) / 2.0
    obj = _cylinder(
        name,
        radius,
        length,
        tuple(midpoint),
        collection,
        material,
        role,
        vertices=32,
        bevel_width=min(radius * 0.28, 0.018),
    )
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    return obj


def _parent_keep_world(obj: bpy.types.Object, parent: bpy.types.Object) -> None:
    """Parent an object without changing its current world transform."""
    world_matrix = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_parent_inverse = parent.matrix_world.inverted()
    obj.matrix_world = world_matrix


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


def _point_light(
    name: str,
    location: tuple[float, float, float],
    energy: float,
    color: tuple[float, float, float],
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    data = bpy.data.lights.new(name, type="POINT")
    data.energy = energy
    data.color = color
    data.shadow_soft_size = 0.16
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = location
    return obj


def _world_setup(scene: bpy.types.Scene) -> None:
    world = bpy.data.worlds.new("World_Warm_Studio_Gradient")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.035, 0.027, 0.022, 1.0)
        background.inputs["Strength"].default_value = 0.22


def _render_setup(scene: bpy.types.Scene) -> None:
    scene.render.engine = "CYCLES"
    render = scene.render
    render.resolution_x = 900
    render.resolution_y = 600
    render.resolution_percentage = 100
    render.image_settings.file_format = "PNG"
    render.image_settings.color_depth = "8"
    render.image_settings.color_mode = "RGBA"
    render.film_transparent = False
    render.use_file_extension = True
    render.fps = 24
    render.fps_base = 1.0
    scene.frame_start = 1
    scene.frame_end = 1

    cycles = scene.cycles
    cycles.samples = 40
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.02
    cycles.max_bounces = 7
    cycles.use_denoising = True
    cycles.seed = 17

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.view_settings.exposure = 0.25
    except (AttributeError, TypeError, ValueError):
        pass

    # Workbench remains useful for a quick structural review if a reviewer
    # switches engines after opening the blend.
    try:
        shading = scene.display.shading
        shading.light = "STUDIO"
        shading.color_type = "MATERIAL"
        shading.show_shadows = True
        shading.show_cavity = True
        shading.cavity_type = "WORLD"
        shading.curvature_ridge_factor = 1.2
        shading.curvature_valley_factor = 1.0
    except (AttributeError, TypeError, ValueError):
        pass


def _make_books(
    room: bpy.types.Collection,
    materials: list[bpy.types.Material],
    x: float,
    y: float,
    z: float,
    *,
    count: int,
    width: float = 0.22,
) -> None:
    for index in range(count):
        material = materials[index % len(materials)]
        depth = 0.28 + 0.03 * ((index + 1) % 3)
        height = 0.28 + 0.035 * (index % 4)
        offset = (index - count / 2.0) * (width + 0.018)
        _rounded_box(
            f"Shelf_Book_{x:+.1f}_{index + 1:02d}",
            (width, depth, height),
            (x + offset, y, z + height / 2.0),
            room,
            material,
            "decorative book; no text",
            bevel_width=0.018,
            rotation=(
                0.0,
                0.0,
                math.radians((-4.0 + index * 2.5) if index % 3 else 0.0),
            ),
        )


def _make_plant(
    room: bpy.types.Collection,
    pot_material: bpy.types.Material,
    soil_material: bpy.types.Material,
    stem_material: bpy.types.Material,
    leaf_material: bpy.types.Material,
) -> None:
    px, py = 2.48, 2.18
    _cone(
        "Plant_Pot_Rounded",
        0.32,
        0.245,
        0.48,
        (px, py, 0.26),
        room,
        pot_material,
        "handmade ceramic planter",
        vertices=48,
        bevel_width=0.02,
    )
    _cylinder(
        "Plant_Soil",
        0.235,
        0.028,
        (px, py, 0.51),
        room,
        soil_material,
        "visible soil surface",
        vertices=48,
        bevel_width=0.004,
    )

    stems = (
        ((px, py, 0.50), (2.39, 2.17, 1.72)),
        ((px, py, 0.50), (2.55, 2.15, 1.48)),
        ((px, py, 0.52), (2.66, 2.19, 1.16)),
        ((px, py, 0.50), (2.29, 2.23, 1.23)),
    )
    for index, (start, end) in enumerate(stems, 1):
        _cylinder_between(
            f"Plant_Stem_{index:02d}",
            0.026,
            start,
            end,
            room,
            stem_material,
            "plant stem",
        )

    leaves = (
        ((2.34, 2.16, 1.48), (0.26, 0.10, 0.54), (-0.28, 0.35, -0.44)),
        ((2.50, 2.14, 1.28), (0.25, 0.10, 0.52), (0.18, -0.25, 0.34)),
        ((2.61, 2.18, 1.02), (0.22, 0.10, 0.48), (0.24, 0.42, 0.52)),
        ((2.30, 2.22, 1.12), (0.23, 0.10, 0.50), (-0.32, -0.18, -0.48)),
        ((2.38, 2.17, 1.70), (0.22, 0.09, 0.50), (-0.10, 0.25, 0.12)),
        ((2.67, 2.19, 1.41), (0.24, 0.10, 0.51), (0.20, -0.30, 0.62)),
    )
    for index, (location, dimensions, rotation) in enumerate(leaves, 1):
        _sphere(
            f"Plant_Leaf_{index:02d}",
            dimensions,
            location,
            room,
            leaf_material,
            "broad indoor plant leaf",
            rotation=rotation,
        )


def _make_wall_art(
    room: bpy.types.Collection,
    frame_material: bpy.types.Material,
    canvas_material: bpy.types.Material,
    accent_a: bpy.types.Material,
    accent_b: bpy.types.Material,
    accent_c: bpy.types.Material,
) -> None:
    # The painting is abstract, original, and deliberately contains no text.
    x, y, z = 1.24, 3.04, 2.15
    _rounded_box(
        "Art_Canvas",
        (1.46, 0.055, 1.10),
        (x, y - 0.10, z),
        room,
        canvas_material,
        "abstract art canvas without text",
        bevel_width=0.025,
    )
    _rounded_box(
        "Art_Frame_Top",
        (1.64, 0.10, 0.095),
        (x, y - 0.15, z + 0.61),
        room,
        frame_material,
        "solid wood art frame",
        bevel_width=0.024,
    )
    _rounded_box(
        "Art_Frame_Bottom",
        (1.64, 0.10, 0.095),
        (x, y - 0.15, z - 0.61),
        room,
        frame_material,
        "solid wood art frame",
        bevel_width=0.024,
    )
    _rounded_box(
        "Art_Frame_Left",
        (0.095, 0.10, 1.13),
        (x - 0.77, y - 0.15, z),
        room,
        frame_material,
        "solid wood art frame",
        bevel_width=0.024,
    )
    _rounded_box(
        "Art_Frame_Right",
        (0.095, 0.10, 1.13),
        (x + 0.77, y - 0.15, z),
        room,
        frame_material,
        "solid wood art frame",
        bevel_width=0.024,
    )
    _rounded_box(
        "Art_Geometry_Terracotta",
        (0.42, 0.045, 0.48),
        (x - 0.35, y - 0.145, z + 0.18),
        room,
        accent_a,
        "abstract art geometric accent",
        bevel_width=0.012,
        rotation=(0.0, 0.0, math.radians(-16)),
    )
    _cylinder(
        "Art_Geometry_Circle",
        0.19,
        0.045,
        (x + 0.31, y - 0.155, z + 0.20),
        room,
        accent_b,
        "abstract art circular accent",
        vertices=48,
        bevel_width=0.009,
        rotation=(math.pi / 2.0, 0.0, 0.0),
    )
    _rounded_box(
        "Art_Geometry_Slate",
        (0.28, 0.045, 0.58),
        (x + 0.34, y - 0.15, z - 0.26),
        room,
        accent_c,
        "abstract art geometric accent",
        bevel_width=0.01,
        rotation=(0.0, 0.0, math.radians(21)),
    )


def _wall_with_window(
    name: str,
    x_center: float,
    thickness: float,
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
    window_y0: float,
    window_y1: float,
    window_z0: float,
    window_z1: float,
    collection: bpy.types.Collection,
    material: bpy.types.Material,
) -> bpy.types.Object:
    """Create one solid wall mesh with a rectangular opening, no seam gaps."""
    ys = (y_min, window_y0, window_y1, y_max)
    zs = (z_min, window_z0, window_z1, z_max)
    xs = (x_center - thickness / 2.0, x_center + thickness / 2.0)
    vertices = [(x, y, z) for x in xs for z in zs for y in ys]

    def vertex(side: int, iy: int, iz: int) -> int:
        return side * 16 + iz * 4 + iy

    faces: list[tuple[int, ...]] = []
    # Front and back faces contain every grid cell except the window opening.
    for side in (0, 1):
        for iz in range(3):
            for iy in range(3):
                if iy == 1 and iz == 1:
                    continue
                a = vertex(side, iy, iz)
                b = vertex(side, iy + 1, iz)
                c = vertex(side, iy + 1, iz + 1)
                d = vertex(side, iy, iz + 1)
                faces.append((a, d, c, b) if side == 0 else (a, b, c, d))

    # Outer boundary sides close the wall volume.
    for iz in range(3):
        a, b = vertex(0, 0, iz), vertex(1, 0, iz)
        c, d = vertex(1, 0, iz + 1), vertex(0, 0, iz + 1)
        faces.append((a, b, c, d))
        a, b = vertex(0, 3, iz), vertex(0, 3, iz + 1)
        c, d = vertex(1, 3, iz + 1), vertex(1, 3, iz)
        faces.append((a, b, c, d))
    for iy in range(3):
        a, b = vertex(0, iy, 0), vertex(0, iy + 1, 0)
        c, d = vertex(1, iy + 1, 0), vertex(1, iy, 0)
        faces.append((a, b, c, d))
        a, b = vertex(0, iy, 3), vertex(1, iy, 3)
        c, d = vertex(1, iy + 1, 3), vertex(0, iy + 1, 3)
        faces.append((a, b, c, d))

    # Reveal the four inner jamb surfaces of the window opening.
    faces.extend(
        (
            (vertex(0, 1, 1), vertex(0, 1, 2), vertex(1, 1, 2), vertex(1, 1, 1)),
            (vertex(0, 2, 1), vertex(1, 2, 1), vertex(1, 2, 2), vertex(0, 2, 2)),
            (vertex(0, 1, 1), vertex(1, 1, 1), vertex(1, 2, 1), vertex(0, 2, 1)),
            (vertex(0, 1, 2), vertex(0, 2, 2), vertex(1, 2, 2), vertex(1, 1, 2)),
        )
    )

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata(vertices, [], faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    _assign(obj, material, "solid wall with recessed window opening")
    return obj


def _make_window(
    backdrop: bpy.types.Collection,
    frame_material: bpy.types.Material,
    glass_material: bpy.types.Material,
    tree_material: bpy.types.Material,
) -> None:
    """Build a recessed left-wall window with a four-pane daylight opening."""
    # Extend the exterior beyond the aperture. At the oblique camera angle,
    # an aperture-sized plane leaves the outside edges of the view uncovered.
    x_back, y_center, z_center = -4.65, 1.28, 2.70
    _rounded_box(
        "Window_Exterior_Sky",
        (0.05, 7.2, 5.4),
        (x_back, y_center, z_center),
        backdrop,
        glass_material,
        "recessed window exterior backing",
        bevel_width=0.018,
    )
    # A few flattened, untextured silhouettes keep the outside view hazy and
    # natural without importing a photographic asset.
    _sphere(
        "Window_Exterior_Tree_Left",
        (0.06, 0.58, 1.16),
        (-4.00, 0.78, 2.30),
        backdrop,
        tree_material,
        "hazy tree silhouette beyond window",
    )
    _sphere(
        "Window_Exterior_Tree_Right",
        (0.06, 0.72, 1.36),
        (-4.00, 1.93, 2.56),
        backdrop,
        tree_material,
        "hazy tree silhouette beyond window",
    )
    _sphere(
        "Window_Exterior_Tree_Low",
        (0.06, 0.82, 0.48),
        (-4.00, 1.34, 1.98),
        backdrop,
        tree_material,
        "hazy low foliage silhouette beyond window",
    )
    x_frame = -3.56
    _rounded_box(
        "Window_Frame_Top",
        (0.12, 2.08, 0.13),
        (x_frame, y_center, z_center + 0.98),
        backdrop,
        frame_material,
        "solid wood window frame top",
        bevel_width=0.025,
    )
    _rounded_box(
        "Window_Frame_Bottom",
        (0.12, 2.08, 0.13),
        (x_frame, y_center, z_center - 0.98),
        backdrop,
        frame_material,
        "solid wood window frame sill rail",
        bevel_width=0.025,
    )
    _rounded_box(
        "Window_Frame_Left",
        (0.12, 0.13, 1.90),
        (x_frame, y_center - 0.98, z_center),
        backdrop,
        frame_material,
        "solid wood window frame left stile",
        bevel_width=0.025,
    )
    _rounded_box(
        "Window_Frame_Right",
        (0.12, 0.13, 1.90),
        (x_frame, y_center + 0.98, z_center),
        backdrop,
        frame_material,
        "solid wood window frame right stile",
        bevel_width=0.025,
    )
    _rounded_box(
        "Window_Mullion_Vertical",
        (0.095, 0.075, 1.78),
        (x_frame - 0.015, y_center, z_center),
        backdrop,
        frame_material,
        "window central vertical mullion",
        bevel_width=0.018,
    )
    _rounded_box(
        "Window_Mullion_Horizontal",
        (0.095, 1.88, 0.075),
        (x_frame - 0.015, y_center, z_center),
        backdrop,
        frame_material,
        "window central horizontal mullion",
        bevel_width=0.018,
    )
    _rounded_box(
        "Window_Sill_Interior",
        (0.26, 2.20, 0.12),
        (x_frame + 0.08, y_center, z_center - 1.06),
        backdrop,
        frame_material,
        "deep interior window sill",
        bevel_width=0.028,
    )


def build_scene(output: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Warm_Artist_Studio_Concept"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "METERS"
    scene.unit_settings.scale_length = 1.0
    _world_setup(scene)
    _render_setup(scene)

    room = _collection("Room", scene.collection)
    backdrop = _collection("Studio_Backdrop", scene.collection)
    camera_collection = _collection("Camera", scene.collection)
    lights = _collection("Lights", scene.collection)

    # Material palette: warm walnut, mineral green, clay, linen, and quiet
    # wall tones keep the composition sophisticated without visual clutter.
    mat_walnut = _wood_material(
        "MAT_Walnut_Procedural_Grain",
        (0.045, 0.012, 0.004, 1.0),
        (0.52, 0.20, 0.065, 1.0),
        scale=5.8,
    )
    mat_oak = _wood_material(
        "MAT_Oak_Procedural_Grain",
        (0.12, 0.040, 0.012, 1.0),
        (0.68, 0.33, 0.10, 1.0),
        scale=4.4,
    )
    mat_walnut_dark = _simple_material(
        "MAT_Walnut_Dark_Satin", (0.055, 0.022, 0.012, 1.0), 0.36, coat=0.12
    )
    mat_linen = _fabric_material(
        "MAT_Linen_Chair", (0.22, 0.27, 0.22, 1.0), (0.34, 0.39, 0.30, 1.0)
    )
    mat_rug = _fabric_material(
        "MAT_Rug_Sand_Clay", (0.38, 0.22, 0.13, 1.0), (0.57, 0.38, 0.22, 1.0)
    )
    mat_wall = _simple_material(
        "MAT_Wall_Warm_Parchment", (0.50, 0.39, 0.29, 1.0), 0.91
    )
    mat_floor = _wood_material(
        "MAT_Floor_Quiet_Oak_Grain",
        (0.080, 0.028, 0.009, 1.0),
        (0.205, 0.082, 0.024, 1.0),
        scale=4.6,
        distortion=1.5,
    )
    mat_floor_seam = _simple_material(
        "MAT_Floor_Subtle_Plank_Seams", (0.045, 0.014, 0.005, 1.0), 0.62
    )
    mat_window_frame = _wood_material(
        "MAT_Window_Frame_Warm_Oak",
        (0.08, 0.024, 0.008, 1.0),
        (0.46, 0.19, 0.052, 1.0),
        scale=4.2,
    )
    mat_window_glass = _simple_material(
        "MAT_Window_Deep_Blue_Glass", (0.050, 0.160, 0.210, 1.0), 0.78, coat=0.05
    )
    mat_window_tree = _simple_material(
        "MAT_Window_Hazy_Tree_Green", (0.080, 0.240, 0.110, 1.0), 0.86
    )
    for material, emission_color, emission_strength in (
        (mat_window_glass, (0.025, 0.095, 0.140, 1.0), 0.42),
        (mat_window_tree, (0.030, 0.110, 0.045, 1.0), 0.24),
    ):
        shader = material.node_tree.nodes.get("Principled BSDF")
        if shader is not None:
            _set_input(shader, "Emission Color", emission_color)
            _set_input(shader, "Emission Strength", emission_strength)
    mat_metal_dark = _simple_material(
        "MAT_Lamp_Dark_Bronze",
        (0.045, 0.025, 0.016, 1.0),
        0.24,
        metallic=0.72,
        coat=0.20,
    )
    mat_metal_brass = _simple_material(
        "MAT_Lamp_Brushed_Brass",
        (0.68, 0.32, 0.075, 1.0),
        0.24,
        metallic=0.82,
        coat=0.14,
    )
    mat_ceramic = _simple_material(
        "MAT_Ceramic_Cream", (0.72, 0.57, 0.40, 1.0), 0.25, coat=0.18
    )
    mat_ceramic_blue = _simple_material(
        "MAT_Ceramic_Blue", (0.07, 0.18, 0.22, 1.0), 0.28, coat=0.15
    )
    mat_plant = _simple_material(
        "MAT_Plant_Leaf_Green", (0.055, 0.22, 0.095, 1.0), 0.58
    )
    mat_stem = _simple_material("MAT_Plant_Stem", (0.045, 0.11, 0.035, 1.0), 0.70)
    mat_soil = _simple_material("MAT_Potting_Soil", (0.055, 0.025, 0.012, 1.0), 0.90)
    mat_terracotta = _simple_material(
        "MAT_Art_Terracotta", (0.63, 0.18, 0.075, 1.0), 0.48, coat=0.08
    )
    mat_sage = _simple_material("MAT_Art_Sage", (0.19, 0.34, 0.24, 1.0), 0.53)
    mat_slate = _simple_material(
        "MAT_Art_Slate", (0.035, 0.11, 0.14, 1.0), 0.36, coat=0.08
    )
    mat_canvas = _fabric_material(
        "MAT_Art_Canvas", (0.59, 0.46, 0.31, 1.0), (0.70, 0.58, 0.42, 1.0)
    )

    # Studio backdrop: a floor plus two open walls establishes a clean,
    # gradient-friendly presentation corner without making a ceiling box.
    _rounded_box(
        "Backdrop_Floor",
        (14.0, 14.0, 0.12),
        (0.0, 0.0, -0.08),
        backdrop,
        mat_floor,
        "studio floor and shadow surface",
        bevel_width=0.04,
    )
    _rounded_box(
        "Backdrop_Back_Wall",
        (12.0, 0.16, 5.8),
        (1.0, 3.22, 2.82),
        backdrop,
        mat_wall,
        "open room back wall",
        bevel_width=0.035,
    )
    # A single watertight wall mesh keeps the window opening free of coplanar
    # overlaps and black segmentation seams.
    _wall_with_window(
        "Backdrop_Left_Wall_With_Window",
        -3.72,
        0.16,
        -3.205,
        3.245,
        -0.08,
        5.72,
        0.24,
        2.32,
        1.84,
        3.56,
        backdrop,
        mat_wall,
    )
    _rounded_box(
        "Backdrop_Back_Baseboard",
        (11.82, 0.08, 0.16),
        (1.0, 3.11, 0.10),
        backdrop,
        mat_walnut_dark,
        "back wall baseboard",
        bevel_width=0.025,
    )
    _rounded_box(
        "Backdrop_Left_Baseboard",
        (0.08, 6.30, 0.16),
        (-3.61, 0.02, 0.10),
        backdrop,
        mat_walnut_dark,
        "left wall baseboard",
        bevel_width=0.025,
    )
    _make_window(backdrop, mat_window_frame, mat_window_glass, mat_window_tree)

    # Low-contrast plank seams sit exactly on the floor surface.  They are
    # sparse around the rug and staggered across the open foreground so the
    # floor reads as timber without becoming a distracting grid.
    for seam_index, seam_y in enumerate(
        (-3.0, -2.25, -1.50, -0.75, 0.0, 0.75, 1.50, 2.25, 3.0), 1
    ):
        _rounded_box(
            f"Floor_Plank_Seam_H_{seam_index:02d}",
            (12.8, 0.014, 0.006),
            (0.0, seam_y, -0.017),
            backdrop,
            mat_floor_seam,
            "recessed-look floor plank seam",
            bevel_width=0.002,
        )
        offset = 0.75 if seam_index % 2 else 0.0
        for joint_index, joint_x in enumerate(
            (-5.25 + offset, -2.25 + offset, 0.75 + offset, 3.75 + offset), 1
        ):
            _rounded_box(
                f"Floor_Plank_Joint_{seam_index:02d}_{joint_index:02d}",
                (0.014, 0.75, 0.006),
                (joint_x, seam_y + 0.37, -0.017),
                backdrop,
                mat_floor_seam,
                "staggered floor plank joint",
                bevel_width=0.002,
            )

    # Soft floor rug anchors the furniture while preserving visible floor and
    # contact shadows around the legs.
    _rounded_box(
        "Rug_Main",
        (4.55, 3.15, 0.055),
        (0.0, -0.02, 0.015),
        room,
        mat_rug,
        "woven area rug",
        bevel_width=0.11,
    )
    _rounded_box(
        "Rug_Border",
        (4.25, 2.85, 0.065),
        (0.0, -0.02, 0.05),
        room,
        mat_canvas,
        "subtle rug inset border",
        bevel_width=0.10,
    )

    # Desk: broad solid top, rounded edges, one drawer pedestal and slim legs.
    _rounded_box(
        "Desk_Top_Walnut",
        (2.92, 1.14, 0.16),
        (0.0, 0.58, 1.42),
        room,
        mat_walnut,
        "primary solid walnut desk top",
        bevel_width=0.075,
    )
    _rounded_box(
        "Desk_Apron",
        (2.64, 0.98, 0.14),
        (0.0, 0.58, 1.29),
        room,
        mat_walnut_dark,
        "desk apron",
        bevel_width=0.035,
    )
    for index, (x, y) in enumerate(
        ((-1.18, 0.18), (-1.18, 0.98), (1.18, 0.18), (1.18, 0.98)), 1
    ):
        _rounded_box(
            f"Desk_Leg_{index:02d}",
            (0.16, 0.16, 1.20),
            (x, y, 0.67),
            room,
            mat_walnut_dark,
            "desk tapered visual leg",
            bevel_width=0.035,
        )
    _rounded_box(
        "Desk_Drawer_Pedestal",
        (0.66, 0.93, 1.17),
        (-0.89, 0.58, 0.69),
        room,
        mat_oak,
        "two-drawer desk pedestal",
        bevel_width=0.075,
    )
    for drawer_index, drawer_z in enumerate((0.42, 0.78, 1.14), 1):
        _rounded_box(
            f"Desk_Drawer_Front_{drawer_index:02d}",
            (0.54, 0.045, 0.25),
            (-0.89, 0.094, drawer_z),
            room,
            mat_walnut,
            "drawer front with inset shadow",
            bevel_width=0.025,
        )
        _cylinder(
            f"Desk_Drawer_Pull_{drawer_index:02d}",
            0.023,
            0.18,
            (-0.89, 0.045, drawer_z),
            room,
            mat_metal_brass,
            "brass drawer pull",
            vertices=24,
            bevel_width=0.008,
            rotation=(math.pi / 2.0, 0.0, 0.0),
        )

    # A modest stack of blank sketchbooks and a hand-thrown cup provide scale
    # and layering without readable branding or text.
    for index, (x, y, z, dims, material, rot) in enumerate(
        (
            (-0.37, 0.62, 1.54, (0.63, 0.43, 0.045), mat_slate, math.radians(-3)),
            (-0.34, 0.62, 1.60, (0.58, 0.39, 0.045), mat_terracotta, math.radians(2)),
            (-0.31, 0.62, 1.66, (0.52, 0.36, 0.045), mat_canvas, math.radians(-1)),
        ),
        1,
    ):
        _rounded_box(
            f"Desk_Sketchbook_{index:02d}",
            dims,
            (x, y, z),
            room,
            material,
            "blank sketchbook prop; no text",
            bevel_width=0.018,
            rotation=(0.0, 0.0, rot),
        )
    _cylinder(
        "Desk_Ceramic_Cup",
        0.105,
        0.16,
        (-0.77, 0.66, 1.64),
        room,
        mat_ceramic,
        "small ceramic cup",
        vertices=40,
        bevel_width=0.018,
    )
    _torus(
        "Desk_Ceramic_Cup_Handle",
        0.075,
        0.018,
        (-0.88, 0.66, 1.65),
        room,
        mat_ceramic,
        "ceramic cup handle",
        rotation=(math.pi / 2.0, 0.0, 0.0),
    )

    # Desk lamp with a visible stem, brass pivot and soft practical light.
    _cylinder(
        "Desk_Lamp_Base",
        0.17,
        0.055,
        (0.91, 0.65, 1.54),
        room,
        mat_metal_dark,
        "desk lamp weighted base",
        vertices=48,
        bevel_width=0.025,
    )
    _cylinder_between(
        "Desk_Lamp_Stem",
        0.035,
        (0.91, 0.65, 1.57),
        (0.87, 0.67, 2.02),
        room,
        mat_metal_dark,
        "desk lamp articulated stem",
    )
    _cylinder(
        "Desk_Lamp_Pivot",
        0.07,
        0.08,
        (0.87, 0.67, 2.02),
        room,
        mat_metal_brass,
        "desk lamp brass pivot",
        vertices=32,
        bevel_width=0.012,
        rotation=(math.pi / 2.0, 0.0, 0.0),
    )
    _cone(
        "Desk_Lamp_Shade",
        0.245,
        0.105,
        0.23,
        (0.82, 0.68, 2.12),
        room,
        mat_metal_brass,
        "desk lamp spun brass shade",
        vertices=48,
        bevel_width=0.018,
        rotation=(math.radians(-13), math.radians(8), math.radians(-8)),
    )
    _sphere(
        "Desk_Lamp_Bulb",
        (0.085, 0.085, 0.085),
        (0.81, 0.68, 2.00),
        room,
        mat_ceramic,
        "lamp bulb diffuser",
    )

    # The chair is pulled close to the desk, faces +Y toward the work surface,
    # and is rotated as one assembly so the angled upholstery remains legible.
    chair_x, chair_y = 1.25, -0.42
    chair_parts: list[bpy.types.Object] = []
    chair_root = bpy.data.objects.new("Chair_Assembly_Angled", None)
    room.objects.link(chair_root)
    chair_root.location = (chair_x, chair_y, 0.0)
    chair_root["component_role"] = "chair assembly facing desk"
    chair_root["facing_note"] = (
        "seat faces desk; slight twelve degree presentation turn"
    )
    chair_parts.append(
        _rounded_box(
            "Chair_Seat_Frame",
            (0.94, 0.84, 0.16),
            (chair_x, chair_y, 0.68),
            room,
            mat_walnut_dark,
            "chair wood seat frame",
            bevel_width=0.06,
        )
    )
    chair_parts.append(
        _rounded_box(
            "Chair_Seat_Cushion",
            (0.80, 0.70, 0.14),
            (chair_x, chair_y + 0.01, 0.83),
            room,
            mat_linen,
            "rounded linen seat cushion",
            bevel_width=0.10,
        )
    )
    chair_parts.append(
        _rounded_box(
            "Chair_Back_Frame",
            (0.94, 0.16, 1.03),
            (chair_x, chair_y - 0.32, 1.32),
            room,
            mat_walnut_dark,
            "chair back wood frame toward camera",
            bevel_width=0.065,
        )
    )
    chair_parts.append(
        _rounded_box(
            "Chair_Back_Cushion",
            (0.78, 0.115, 0.84),
            (chair_x, chair_y - 0.38, 1.35),
            room,
            mat_linen,
            "rounded linen back cushion toward camera",
            bevel_width=0.095,
        )
    )
    for index, (x, y) in enumerate(
        (
            (chair_x - 0.34, chair_y - 0.26),
            (chair_x + 0.34, chair_y - 0.26),
            (chair_x - 0.34, chair_y + 0.25),
            (chair_x + 0.34, chair_y + 0.25),
        ),
        1,
    ):
        chair_parts.append(
            _rounded_box(
                f"Chair_Leg_{index:02d}",
                (0.11, 0.11, 0.58),
                (x, y, 0.33),
                room,
                mat_walnut_dark,
                "chair wood leg",
                bevel_width=0.024,
                rotation=(
                    math.radians(-5 if x < chair_x else 5),
                    math.radians(4 if y < chair_y else -4),
                    0.0,
                ),
            )
        )
    for chair_part in chair_parts:
        _parent_keep_world(chair_part, chair_root)
    chair_root.rotation_euler.z = math.radians(-12.0)

    # Tall shelf on the back-left gives the frame a clear interior-design read.
    sx, sy = -2.38, 2.90
    _rounded_box(
        "Shelf_Back_Panel",
        (1.34, 0.10, 2.72),
        (sx, sy + 0.18, 1.39),
        room,
        mat_walnut_dark,
        "open shelf rear panel",
        bevel_width=0.035,
    )
    for index, shelf_z in enumerate((0.18, 0.78, 1.38, 1.98, 2.58), 1):
        _rounded_box(
            f"Shelf_Plank_{index:02d}",
            (1.52, 0.52, 0.10),
            (sx, sy, shelf_z),
            room,
            mat_oak,
            "solid oak shelf plank",
            bevel_width=0.032,
        )
    for x in (sx - 0.69, sx + 0.69):
        _rounded_box(
            f"Shelf_Side_{x:+.1f}",
            (0.11, 0.54, 2.78),
            (x, sy, 1.39),
            room,
            mat_walnut,
            "shelf vertical side",
            bevel_width=0.035,
        )
    book_mats = [mat_terracotta, mat_sage, mat_slate, mat_ceramic, mat_walnut]
    _make_books(room, book_mats, sx, sy - 0.03, 0.21, count=5, width=0.19)
    _make_books(
        room,
        [mat_slate, mat_terracotta, mat_ceramic],
        sx - 0.04,
        sy - 0.04,
        0.81,
        count=4,
        width=0.22,
    )
    _make_books(
        room,
        [mat_walnut, mat_sage, mat_slate],
        sx + 0.08,
        sy - 0.02,
        1.41,
        count=4,
        width=0.21,
    )
    _make_books(
        room,
        [mat_ceramic, mat_terracotta, mat_sage],
        sx - 0.05,
        sy - 0.03,
        2.01,
        count=3,
        width=0.20,
    )
    _sphere(
        "Shelf_Ceramic_Vase",
        (0.30, 0.30, 0.40),
        (sx + 0.43, sy - 0.04, 2.28),
        room,
        mat_ceramic_blue,
        "small ceramic shelf vase",
    )

    _make_wall_art(room, mat_walnut, mat_canvas, mat_terracotta, mat_sage, mat_slate)
    _make_plant(room, mat_ceramic, mat_soil, mat_stem, mat_plant)

    # Camera uses a high three-quarter interior view to show the desk top,
    # rounded furniture silhouettes, floor shadows, and both open walls.
    camera_data = bpy.data.cameras.new("Camera_Studio_Axonometric")
    camera = bpy.data.objects.new("Camera_Studio_Axonometric", camera_data)
    camera_collection.objects.link(camera)
    camera.location = (7.35, -9.80, 6.15)
    camera_data.lens = 48.0
    camera_data.sensor_width = 36.0
    camera_data.clip_start = 0.05
    camera_data.clip_end = 100.0
    _look_at(camera, (0.0, 0.95, 1.35))
    scene.camera = camera

    # Large, warm key from the open-left side acts like afternoon window light;
    # a restrained cool fill and a warm wall rim keep the backdrop graduated.
    _area_light(
        "Light_Window_Key",
        (-4.8, -3.7, 5.8),
        1050.0,
        (1.0, 0.78, 0.56),
        4.6,
        (0.0, 0.75, 1.25),
        lights,
    )
    _area_light(
        "Light_Window_Daylight",
        (-4.20, 1.28, 3.18),
        900.0,
        (1.0, 0.72, 0.48),
        1.65,
        (0.0, 0.72, 1.10),
        lights,
    )
    _area_light(
        "Light_Soft_Fill",
        (5.0, -4.8, 3.8),
        380.0,
        (0.66, 0.78, 1.0),
        3.5,
        (0.0, 0.75, 1.25),
        lights,
    )
    _area_light(
        "Light_Back_Wall_Rim",
        (2.2, 4.0, 5.3),
        560.0,
        (1.0, 0.48, 0.28),
        3.0,
        (0.4, 2.5, 1.5),
        lights,
    )
    _point_light(
        "Light_Desk_Lamp_Practical", (0.81, 0.68, 1.94), 62.0, (1.0, 0.42, 0.16), lights
    )

    # Plain metadata travels with the blend and contains no private path.
    scene["showcase_asset"] = "original warm artist studio interior concept"
    scene["showcase_scope"] = (
        "personal-space concept sample; not engineering design or as-built documentation"
    )
    scene["format_scope"] = (
        "BLEND and PNG recommended; GLB geometry review possible, procedural materials may be limited"
    )
    scene["units_note"] = "metric metres; single still frame"
    scene["room_collection"] = "Room"
    scene["camera_note"] = (
        "high three-quarter interior camera, horizontal 3:2 composition"
    )
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))


def main() -> None:
    build_scene(_output_path())


if __name__ == "__main__":
    main()
