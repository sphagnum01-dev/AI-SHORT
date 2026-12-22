"""Export reusable standalone 3D assets (.glb) into roblox-story/assets/.

Run once to build the asset library (or swap any .glb with a free CC0 model without changing build_scene.py).

Usage:
    blender -b --python roblox-story/scripts/build_assets.py
    blender -b --python roblox-story/scripts/build_assets.py -- --out-dir roblox-story/assets
"""

import argparse
import sys
from pathlib import Path

import bpy

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = BASE_DIR / "assets"


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments passed after Blender's `--` separator."""
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Export reusable GLB 3D assets for Roblox story pipeline.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Directory for exported .glb files")
    return parser.parse_args(argv)


def reset_scene() -> None:
    """Clear objects, meshes, and materials directly so built-in add-ons (glTF) stay enabled."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh, do_unlink=True)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat, do_unlink=True)


def make_material(
    name: str,
    color: tuple[float, float, float, float],
    roughness: float = 0.45,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
) -> bpy.types.Material:
    """Create a Principled BSDF material compatible with Blender 5.2 and glTF export."""
    mat = bpy.data.materials.new(name=name)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
        if emission_color is not None and emission_strength > 0.0:
            bsdf.inputs["Emission Color"].default_value = emission_color
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def add_box(
    name: str,
    size: tuple[float, float, float],
    location: tuple[float, float, float],
    mat: bpy.types.Material,
    parent: bpy.types.Object | None = None,
    bevel: float = 0.0,
) -> bpy.types.Object:
    """Create a box mesh scaled to exact dimensions."""
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel > 0.0:
        mod = obj.modifiers.new(name="Bevel", type="BEVEL")
        mod.width = bevel
        mod.segments = 2
        bpy.ops.object.modifier_apply(modifier=mod.name)
    if parent is not None:
        obj.parent = parent
    return obj


def export_glb(filepath: Path) -> None:
    """Export all objects in the current scene to a binary glTF (.glb) file."""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_apply=True,
    )
    print(f"Exported: {filepath}")


def build_roblox_base(out_dir: Path) -> None:
    """Export blocky R6 character with standardized material names and ArmR_Pivot for posing."""
    reset_scene()

    root = bpy.data.objects.new("RobloxBase", None)
    bpy.context.collection.objects.link(root)

    mat_skin = make_material("SkinMat", (0.98, 0.80, 0.62, 1.0), roughness=0.35)
    mat_shirt = make_material("ShirtMat", (0.20, 0.55, 0.90, 1.0), roughness=0.4)
    mat_pants = make_material("PantsMat", (0.14, 0.17, 0.24, 1.0), roughness=0.5)
    mat_hair = make_material("HairMat", (0.12, 0.10, 0.10, 1.0), roughness=0.55)
    mat_black = make_material("BlackMat", (0.04, 0.04, 0.05, 1.0), roughness=0.25)
    mat_white = make_material(
        "WhiteMat", (1.0, 1.0, 1.0, 1.0), roughness=0.2, emission_color=(1.0, 1.0, 1.0, 1.0), emission_strength=0.6
    )
    mat_tie = make_material("TieMat", (0.85, 0.12, 0.14, 1.0), roughness=0.35)
    mat_collar = make_material("CollarMat", (0.95, 0.95, 0.97, 1.0), roughness=0.4)

    # Legs (Z: 0.0 to 0.9)
    add_box("LegL", (0.38, 0.42, 0.90), (-0.21, 0.0, 0.45), mat_pants, parent=root, bevel=0.02)
    add_box("LegR", (0.38, 0.42, 0.90), (0.21, 0.0, 0.45), mat_pants, parent=root, bevel=0.02)

    # Torso (Z: 0.9 to 1.8) + optional tie meshes toggled per character
    add_box("Torso", (0.86, 0.44, 0.90), (0.0, 0.0, 1.35), mat_shirt, parent=root, bevel=0.025)
    add_box("Tie_Collar", (0.26, 0.04, 0.28), (0.0, -0.225, 1.66), mat_collar, parent=root)
    add_box("Tie_Body", (0.12, 0.05, 0.56), (0.0, -0.235, 1.44), mat_tie, parent=root)

    # Left arm (relaxed)
    add_box("ArmL", (0.34, 0.40, 0.86), (-0.63, 0.0, 1.34), mat_shirt, parent=root, bevel=0.02)
    add_box("HandL", (0.34, 0.40, 0.22), (-0.63, 0.0, 0.84), mat_skin, parent=root, bevel=0.02)

    # Right arm with shoulder pivot for dynamic prop holding / waving
    arm_r_pivot = bpy.data.objects.new("ArmR_Pivot", None)
    bpy.context.collection.objects.link(arm_r_pivot)
    arm_r_pivot.parent = root
    arm_r_pivot.location = (0.63, 0.0, 1.68)
    add_box("ArmR", (0.34, 0.40, 0.86), (0.0, 0.0, -0.34), mat_shirt, parent=arm_r_pivot, bevel=0.02)
    add_box("HandR", (0.34, 0.40, 0.22), (0.0, 0.0, -0.84), mat_skin, parent=arm_r_pivot, bevel=0.02)

    # Head with front face on local -Y
    head_pivot = bpy.data.objects.new("Head_Pivot", None)
    bpy.context.collection.objects.link(head_pivot)
    head_pivot.parent = root
    head_pivot.location = (0.0, 0.0, 2.14)
    add_box("Head", (0.64, 0.60, 0.64), (0.0, 0.0, 0.0), mat_skin, parent=head_pivot, bevel=0.06)
    add_box("HairTop", (0.69, 0.65, 0.22), (0.0, 0.02, 0.30), mat_hair, parent=head_pivot, bevel=0.04)
    add_box("HairBack", (0.68, 0.20, 0.44), (0.0, 0.24, 0.08), mat_hair, parent=head_pivot, bevel=0.03)
    add_box("EyeL", (0.10, 0.04, 0.13), (-0.14, -0.305, 0.05), mat_black, parent=head_pivot)
    add_box("EyeR", (0.10, 0.04, 0.13), (0.14, -0.305, 0.05), mat_black, parent=head_pivot)
    add_box("GlintL", (0.035, 0.02, 0.04), (-0.12, -0.322, 0.09), mat_white, parent=head_pivot)
    add_box("GlintR", (0.035, 0.02, 0.04), (0.16, -0.322, 0.09), mat_white, parent=head_pivot)
    add_box("BrowL", (0.14, 0.03, 0.035), (-0.14, -0.31, 0.17), mat_hair, parent=head_pivot)
    add_box("BrowR", (0.14, 0.03, 0.035), (0.14, -0.31, 0.17), mat_hair, parent=head_pivot)
    add_box("Mouth", (0.20, 0.03, 0.045), (0.0, -0.308, -0.14), mat_black, parent=head_pivot)

    export_glb(out_dir / "roblox_base.glb")


def build_office_hallway(out_dir: Path) -> None:
    """Export office hallway shell, windows, neon strips, potted plants, desk, and keyboard."""
    reset_scene()

    mat_floor = make_material("FloorMat", (0.14, 0.17, 0.23, 1.0), roughness=0.35)
    mat_carpet = make_material("CarpetMat", (0.10, 0.25, 0.42, 1.0), roughness=0.75)
    mat_wall = make_material("WallMat", (0.20, 0.24, 0.32, 1.0), roughness=0.55)
    mat_trim = make_material("TrimMat", (0.09, 0.11, 0.16, 1.0), roughness=0.4)
    mat_ceiling_light = make_material(
        "CeilingLightMat", (0.9, 0.96, 1.0, 1.0), emission_color=(0.85, 0.94, 1.0, 1.0), emission_strength=4.0
    )
    mat_cyan_glow = make_material(
        "CyanGlowMat", (0.12, 0.90, 1.0, 1.0), emission_color=(0.12, 0.90, 1.0, 1.0), emission_strength=3.0
    )
    mat_window = make_material(
        "WindowGlowMat", (0.18, 0.38, 0.65, 1.0), emission_color=(0.22, 0.50, 0.85, 1.0), emission_strength=1.4
    )
    mat_wood = make_material("DeskWoodMat", (0.36, 0.24, 0.15, 1.0), roughness=0.4)
    mat_dark_metal = make_material("DarkMetalMat", (0.07, 0.08, 0.10, 1.0), roughness=0.3)
    mat_pot = make_material("PotMat", (0.48, 0.30, 0.20, 1.0), roughness=0.6)
    mat_leaf = make_material("LeafMat", (0.14, 0.56, 0.28, 1.0), roughness=0.45)

    add_box("Floor", (7.6, 18.0, 0.2), (0.0, 2.5, -0.1), mat_floor)
    add_box("CarpetRunner", (2.4, 15.0, 0.03), (0.0, 2.0, 0.015), mat_carpet)
    add_box("Ceiling", (7.6, 18.0, 0.2), (0.0, 2.5, 4.9), mat_trim)
    add_box("WallLeft", (0.3, 18.0, 5.0), (-3.65, 2.5, 2.4), mat_wall)
    add_box("WallRight", (0.3, 18.0, 5.0), (3.65, 2.5, 2.4), mat_wall)
    add_box("WallBack", (7.6, 0.3, 5.0), (0.0, 11.15, 2.4), mat_wall)

    for y_pos in (-1.0, 2.5, 6.0, 9.0):
        add_box(f"LightPanel_{y_pos}", (2.2, 0.65, 0.08), (0.0, y_pos, 4.78), mat_ceiling_light)
        add_box(f"WindowL_{y_pos}", (0.08, 1.8, 1.6), (-3.48, y_pos, 2.5), mat_window)
        add_box(f"WindowR_{y_pos}", (0.08, 1.8, 1.6), (3.48, y_pos, 2.5), mat_window)

    add_box("NeonStripL", (0.08, 16.0, 0.09), (-3.46, 2.5, 0.35), mat_cyan_glow)
    add_box("NeonStripR", (0.08, 16.0, 0.09), (3.46, 2.5, 0.35), mat_cyan_glow)

    for px, py in [(-2.6, 4.2), (2.6, 4.2), (-2.6, 9.6), (2.6, 9.6)]:
        add_box(f"Pot_{px}_{py}", (0.6, 0.6, 0.62), (px, py, 0.31), mat_pot, bevel=0.02)
        add_box(f"Plant_{px}_{py}", (0.72, 0.72, 0.85), (px, py, 1.02), mat_leaf, bevel=0.05)

    # Workstation desk and keyboard
    add_box("DeskTop", (2.6, 1.1, 0.12), (0.0, 9.25, 0.96), mat_wood, bevel=0.02)
    add_box("DeskLegL", (0.14, 0.95, 0.94), (-1.12, 9.25, 0.47), mat_dark_metal)
    add_box("DeskLegR", (0.14, 0.95, 0.94), (1.12, 9.25, 0.47), mat_dark_metal)
    add_box("Keyboard", (0.72, 0.24, 0.05), (-0.15, 8.95, 1.05), mat_dark_metal, bevel=0.01)

    export_glb(out_dir / "office_hallway.glb")


def build_monitor_ai(out_dir: Path) -> None:
    """Export wide glowing monitor centered at stand base (0, 0, 0) facing -Y."""
    reset_scene()

    mat_dark_metal = make_material("DarkMetalMat", (0.07, 0.08, 0.10, 1.0), roughness=0.3)
    mat_screen = make_material(
        "ScreenMat", (0.02, 0.10, 0.08, 1.0), roughness=0.2, emission_color=(0.04, 0.32, 0.22, 1.0), emission_strength=1.5
    )
    mat_screen_neon = make_material(
        "ScreenNeonMat", (0.15, 1.0, 0.55, 1.0), roughness=0.15, emission_color=(0.15, 1.0, 0.55, 1.0), emission_strength=5.5
    )

    add_box("MonitorStand", (0.18, 0.18, 0.42), (0.0, 0.0, 0.21), mat_dark_metal)
    add_box("MonitorFrame", (1.68, 0.12, 1.02), (0.0, -0.03, 0.71), mat_dark_metal, bevel=0.03)
    add_box("MonitorScreen", (1.52, 0.03, 0.86), (0.0, -0.095, 0.71), mat_screen)
    add_box("MonitorBarBg", (1.12, 0.02, 0.10), (0.0, -0.115, 0.42), mat_dark_metal)
    add_box("MonitorBarFill", (1.06, 0.02, 0.06), (0.0, -0.130, 0.42), mat_screen_neon)

    export_glb(out_dir / "monitor_ai.glb")


def build_boba_cup(out_dir: Path) -> None:
    """Export bubble tea cup centered at grip origin (0, 0, 0)."""
    reset_scene()

    mat_tea = make_material("MilkTeaMat", (0.82, 0.60, 0.38, 1.0), roughness=0.25)
    mat_lid = make_material("CupLidMat", (0.95, 0.96, 1.0, 1.0), roughness=0.3)
    mat_straw = make_material("StrawMat", (0.12, 0.86, 0.72, 1.0), roughness=0.3)
    mat_pearl = make_material("PearlMat", (0.04, 0.04, 0.05, 1.0), roughness=0.2)

    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.14, depth=0.34, location=(0.0, 0.0, 0.0))
    bpy.context.active_object.name = "BobaCup"
    bpy.context.active_object.data.materials.append(mat_tea)

    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.15, depth=0.04, location=(0.0, 0.0, 0.18))
    bpy.context.active_object.name = "BobaLid"
    bpy.context.active_object.data.materials.append(mat_lid)

    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.025, depth=0.28, location=(0.03, 0.0, 0.30))
    bpy.context.active_object.name = "BobaStraw"
    bpy.context.active_object.data.materials.append(mat_straw)

    for idx, (bx, by, bz) in enumerate([(-0.05, -0.09, -0.11), (0.04, -0.09, -0.10), (0.0, -0.09, -0.13)]):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.038, location=(bx, by, bz))
        pearl = bpy.context.active_object
        pearl.name = f"BobaPearl_{idx}"
        pearl.data.materials.append(mat_pearl)

    export_glb(out_dir / "boba_cup.glb")


def main() -> None:
    args = parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    build_roblox_base(out_dir)
    build_office_hallway(out_dir)
    build_monitor_ai(out_dir)
    build_boba_cup(out_dir)
    print(f"All 4 assets exported to {out_dir}")


if __name__ == "__main__":
    main()
