"""Build a Blender 5.2 (EEVEE) scene dynamically from shot_list.json, word_timings.json, and assets/*.glb.

Reusable across future videos (0% hardcoded characters/props/shots):
swap models in assets/ or edit shot_list.json without modifying this script.

Usage:
    blender -b --python roblox-story/scripts/build_scene.py -- --preview
    blender -b --python roblox-story/scripts/build_scene.py -- --script shot_list.json --timings audio/word_timings.json --assets-dir assets
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SCRIPT = BASE_DIR / "shot_list.json"
DEFAULT_TIMINGS = BASE_DIR / "audio" / "word_timings.json"
DEFAULT_ASSETS_DIR = BASE_DIR / "assets"
DEFAULT_OUTPUT = BASE_DIR / "roblox_scene.blend"


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments passed after Blender's `--` separator."""
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    parser = argparse.ArgumentParser(description="Build data-driven 3D scene from JSON + GLB assets.")
    parser.add_argument("--script", type=Path, default=DEFAULT_SCRIPT, help="Path to shot_list.json")
    parser.add_argument("--timings", type=Path, default=DEFAULT_TIMINGS, help="Path to word_timings.json")
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR, help="Directory with .glb assets")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output .blend filepath")
    parser.add_argument("--preview", action="store_true", help="Use 540x960 and fewer samples for fast testing")
    return parser.parse_args(argv)


def reset_scene() -> None:
    """Clear datablocks directly so built-in glTF import add-on remains active."""
    scene = bpy.context.scene
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in (
        bpy.data.meshes,
        bpy.data.materials,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.curves,
        bpy.data.actions,
        bpy.data.worlds,
    ):
        for item in list(collection):
            collection.remove(item)


def configure_render(scene: bpy.types.Scene, scene_cfg: dict, fps: int, total_frames: int, preview: bool) -> None:
    """Configure Blender 5.2 EEVEE for vertical Shorts rendering."""
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 8 if preview else 16
    scene.eevee.use_raytracing = False

    scene.render.resolution_x = 540 if preview else 1080
    scene.render.resolution_y = 960 if preview else 1920
    scene.render.resolution_percentage = 100
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.image_settings.file_format = "PNG"

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = float(scene_cfg.get("exposure", -0.15))

    world = bpy.data.worlds.new("SceneWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = tuple(scene_cfg.get("world_color", [0.04, 0.06, 0.11, 1.0]))
        bg.inputs["Strength"].default_value = float(scene_cfg.get("world_strength", 0.5))


def make_material(
    name: str,
    color: tuple[float, float, float, float],
    roughness: float = 0.4,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
) -> bpy.types.Material:
    """Create a Principled BSDF material compatible with Blender 5.2."""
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
    if parent is not None:
        obj.parent = parent
    return obj


def add_text(
    name: str,
    body: str,
    location: tuple[float, float, float],
    size: float,
    color: tuple[float, float, float, float],
    parent: bpy.types.Object | None = None,
    extrude: float = 0.025,
    emission_strength: float = 4.5,
) -> bpy.types.Object:
    """Create upright glowing 3D text facing -Y."""
    mat = make_material(f"{name}_Mat", color, roughness=0.2, emission_color=color, emission_strength=emission_strength)
    bpy.ops.object.text_add(location=location, rotation=(math.pi / 2, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    obj.data.body = body
    obj.data.align_x = "CENTER"
    obj.data.align_y = "CENTER"
    obj.data.size = size
    obj.data.extrude = extrude
    obj.data.materials.append(mat)
    if parent is not None:
        obj.parent = parent
    return obj


def import_glb(filepath: Path, parent: bpy.types.Object | None = None) -> list[bpy.types.Object]:
    """Import a .glb file and optionally attach its top-level objects under parent."""
    if not filepath.exists():
        raise FileNotFoundError(f"Asset not found: {filepath}")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(filepath))
    imported = [obj for obj in bpy.data.objects if obj not in before]
    for obj in imported:
        if obj.parent is None and parent is not None:
            obj.parent = parent
    return imported


def base_name(name: str) -> str:
    """Strip Blender's .001/.002 duplicate suffix for reliable matching."""
    return name.split(".")[0]


def apply_material_overrides(objs: list[bpy.types.Object], color_map: dict[str, list[float]]) -> None:
    """Clone materials per imported instance before applying JSON color overrides."""
    if not color_map:
        return
    cloned: dict[bpy.types.Material, bpy.types.Material] = {}
    for obj in objs:
        if obj.type != "MESH":
            continue
        for slot in obj.material_slots:
            orig = slot.material
            if orig is None:
                continue
            key = base_name(orig.name)
            if key not in color_map:
                continue
            if orig not in cloned:
                mat_copy = orig.copy()
                bsdf = mat_copy.node_tree.nodes.get("Principled BSDF")
                if bsdf:
                    bsdf.inputs["Base Color"].default_value = tuple(color_map[key])
                cloned[orig] = mat_copy
            slot.material = cloned[orig]


def build_badge(parent: bpy.types.Object, char_id: str, badge_cfg: dict) -> bpy.types.Object:
    """Attach a floating emissive badge above a character."""
    pivot = bpy.data.objects.new(f"{char_id}_BadgePivot", None)
    bpy.context.collection.objects.link(pivot)
    pivot.parent = parent
    pivot.location = (0.0, 0.0, float(badge_cfg.get("height", 3.05)))

    color = tuple(badge_cfg["color"])
    mat_bg = make_material(f"{char_id}_BadgeBg", (0.03, 0.05, 0.09, 1.0), roughness=0.25)
    mat_glow = make_material(
        f"{char_id}_BadgeGlow", color, roughness=0.2, emission_color=color, emission_strength=4.2
    )
    add_box(f"{char_id}_BadgePlate", (0.98, 0.08, 0.44), (0.0, 0.02, 0.0), mat_bg, parent=pivot, bevel=0.04)
    add_box(f"{char_id}_BadgeRim", (1.03, 0.04, 0.49), (0.0, 0.04, 0.0), mat_glow, parent=pivot, bevel=0.04)
    add_text(f"{char_id}_BadgeText", badge_cfg["text"], (0.0, -0.03, -0.01), 0.31, color, parent=pivot, emission_strength=4.5)
    return pivot


def load_environment(scene_cfg: dict, assets_dir: Path) -> dict[str, tuple[bpy.types.Object, float]]:
    """Import environment GLB, optional sign text, dynamic props, and light rig from JSON."""
    env_asset = scene_cfg.get("environment_asset")
    if env_asset:
        env_root = bpy.data.objects.new("Environment", None)
        bpy.context.collection.objects.link(env_root)
        import_glb(assets_dir / env_asset, parent=env_root)

    sign_cfg = scene_cfg.get("sign")
    if sign_cfg:
        add_text(
            "SceneSign",
            sign_cfg["text"],
            tuple(sign_cfg["location"]),
            float(sign_cfg.get("size", 0.72)),
            tuple(sign_cfg.get("color", [0.12, 0.90, 1.0, 1.0])),
            extrude=0.04,
            emission_strength=3.2,
        )

    for prop in scene_cfg.get("props", []):
        prop_root = bpy.data.objects.new(f"Prop_{prop['id']}", None)
        bpy.context.collection.objects.link(prop_root)
        prop_root.location = tuple(prop.get("location", [0.0, 0.0, 0.0]))
        prop_root.rotation_euler = (0.0, 0.0, math.radians(float(prop.get("rot_z", 0.0))))
        import_glb(assets_dir / prop["asset"], parent=prop_root)

        screen_text = prop.get("screen_text")
        if screen_text:
            add_text(
                f"Prop_{prop['id']}_Text",
                screen_text["text"],
                tuple(screen_text["offset"]),
                float(screen_text.get("size", 0.27)),
                tuple(screen_text.get("color", [0.15, 1.0, 0.55, 1.0])),
                parent=prop_root,
                extrude=0.015,
                emission_strength=5.2,
            )

    lights: dict[str, tuple[bpy.types.Object, float]] = {}
    for lcfg in scene_cfg.get("lights", []):
        ltype = lcfg["type"]
        default_energy = float(lcfg.get("energy", 100.0))
        ldata = bpy.data.lights.new(name=lcfg["id"], type=ltype)
        ldata.energy = default_energy
        ldata.color = tuple(lcfg.get("color", [1.0, 1.0, 1.0]))
        if ltype == "AREA":
            ldata.size = float(lcfg.get("size", 2.0))
        elif ltype == "POINT":
            ldata.shadow_soft_size = float(lcfg.get("radius", 0.4))
        lobj = bpy.data.objects.new(name=lcfg["id"], object_data=ldata)
        bpy.context.collection.objects.link(lobj)
        lobj.location = tuple(lcfg.get("location", [0.0, 0.0, 3.0]))
        rot_deg = lcfg.get("rot_deg", [0.0, 0.0, 0.0])
        lobj.rotation_euler = tuple(math.radians(float(v)) for v in rot_deg)
        lights[lcfg["id"]] = (lobj, default_energy)
    return lights


def attach_face_decal(
    cid: str,
    imported: list[bpy.types.Object],
    root: bpy.types.Object,
    image_path: Path,
) -> None:
    """Replace default blocky eyes/brows/mouth with an image decal plane on the front of the head."""
    if not image_path.exists():
        raise FileNotFoundError(f"Face texture not found: {image_path}")

    default_face_parts = {"EyeL", "EyeR", "GlintL", "GlintR", "BrowL", "BrowR", "Mouth"}
    for obj in list(imported):
        if base_name(obj.name) in default_face_parts:
            bpy.data.objects.remove(obj, do_unlink=True)
            imported.remove(obj)

    head_pivot = next((obj for obj in imported if base_name(obj.name) == "Head_Pivot"), root)

    mat = bpy.data.materials.new(name=f"{cid}_FaceDecalMat")
    tree = mat.node_tree
    bsdf = tree.nodes.get("Principled BSDF")
    tex_node = tree.nodes.new(type="ShaderNodeTexImage")
    img = bpy.data.images.load(str(image_path), check_existing=True)
    tex_node.image = img
    if bsdf:
        tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.55
        tree.links.new(tex_node.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.14

    bpy.ops.mesh.primitive_plane_add(
        size=1.0,
        location=(0.0, -0.304, -0.04),
        rotation=(math.pi / 2, 0.0, 0.0),
    )
    plane = bpy.context.active_object
    plane.name = f"{cid}_FaceDecal"
    plane.scale = (0.58, 0.52, 1.0)
    plane.data.materials.append(mat)
    plane.parent = head_pivot


def load_characters(char_list: list[dict], assets_dir: Path) -> dict[str, dict]:
    """Instantiate each character from assets/<asset> with custom colors, tie toggle, badge, and optional prop."""
    characters: dict[str, dict] = {}
    for cfg in char_list:
        cid = cfg["id"]
        root = bpy.data.objects.new(cid, None)
        bpy.context.collection.objects.link(root)
        root.rotation_mode = "XYZ"
        root.location = tuple(cfg.get("default_location", [0.0, 0.0, 0.0]))
        root.rotation_euler = (0.0, 0.0, math.radians(float(cfg.get("default_rot_z", 0.0))))

        imported = import_glb(assets_dir / cfg["asset"], parent=root)
        apply_material_overrides(imported, cfg.get("colors", {}))

        # Remove optional tie meshes if character does not wear a tie
        if not cfg.get("has_tie", False):
            for obj in list(imported):
                if base_name(obj.name) in ("Tie_Collar", "Tie_Body"):
                    bpy.data.objects.remove(obj, do_unlink=True)
                    imported.remove(obj)

        # Optional custom face decal (replaces default blocky eyes/brows/mouth)
        if cfg.get("face_texture"):
            attach_face_decal(cid, imported, root, assets_dir / cfg["face_texture"])

        # Locate ArmR_Pivot for dynamic arm posing and optional hand prop
        arm_r_pivot = next((obj for obj in imported if base_name(obj.name) == "ArmR_Pivot"), None)
        if arm_r_pivot is not None:
            arm_r_pivot.rotation_mode = "XYZ"
            arm_r_pivot.rotation_euler = (0.0, 0.0, 0.0)

        hand_prop_root = None
        arm_rot_deg = (0.0, 0.0, 0.0)
        prop_cfg = cfg.get("hand_prop")
        if prop_cfg and arm_r_pivot is not None:
            hand_prop_root = bpy.data.objects.new(f"{cid}_HandProp", None)
            bpy.context.collection.objects.link(hand_prop_root)
            hand_prop_root.parent = arm_r_pivot
            hand_prop_root.location = tuple(prop_cfg.get("offset", [0.0, -0.18, -0.96]))
            rot = prop_cfg.get("rot_deg", [0.0, 0.0, 0.0])
            hand_prop_root.rotation_euler = tuple(math.radians(float(v)) for v in rot)
            import_glb(assets_dir / prop_cfg["asset"], parent=hand_prop_root)
            arm_rot_deg = tuple(float(v) for v in prop_cfg.get("arm_rot_deg", [62.0, 0.0, -12.0]))

        badge = build_badge(root, cid, cfg["badge"]) if "badge" in cfg else None
        if badge is not None:
            badge.rotation_mode = "XYZ"

        characters[cid] = {
            "cfg": cfg,
            "root": root,
            "arm_r": arm_r_pivot,
            "hand_prop": hand_prop_root,
            "arm_rot_deg": arm_rot_deg,
            "badge": badge,
        }
    return characters


def keyframe_pose(obj: bpy.types.Object, frame: int, loc: tuple[float, float, float], rot_deg: tuple[float, float, float]) -> None:
    obj.location = loc
    obj.rotation_euler = tuple(math.radians(v) for v in rot_deg)
    obj.keyframe_insert(data_path="location", frame=frame)
    obj.keyframe_insert(data_path="rotation_euler", frame=frame)


def add_shot_camera(scene: bpy.types.Scene, shot_id: int, f_start: int, f_end: int, cam_cfg: dict) -> bpy.types.Object:
    """Create a tracked camera from JSON coordinates and bind it via a timeline marker."""
    target = bpy.data.objects.new(f"CamTarget_{shot_id:02d}", None)
    bpy.context.collection.objects.link(target)
    target.location = tuple(cam_cfg["target_start"])
    target.keyframe_insert(data_path="location", frame=f_start)
    target.location = tuple(cam_cfg["target_end"])
    target.keyframe_insert(data_path="location", frame=f_end)

    cam_data = bpy.data.cameras.new(f"Cam_{shot_id:02d}")
    cam_data.lens = float(cam_cfg.get("lens", 32.0))
    cam_obj = bpy.data.objects.new(f"Cam_{shot_id:02d}", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = tuple(cam_cfg["start"])
    cam_obj.keyframe_insert(data_path="location", frame=f_start)
    cam_obj.location = tuple(cam_cfg["end"])
    cam_obj.keyframe_insert(data_path="location", frame=f_end)

    track = cam_obj.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    marker = scene.timeline_markers.new(name=f"Shot_{shot_id:02d}", frame=f_start)
    marker.camera = cam_obj
    return cam_obj


def build_scene(script_path: Path, timings_path: Path, assets_dir: Path, output_path: Path, preview: bool) -> None:
    """Assemble the entire scene purely from JSON configs and GLB assets."""
    script_data = json.loads(script_path.read_text(encoding="utf-8"))
    timings_data = json.loads(timings_path.read_text(encoding="utf-8"))

    fps = int(timings_data.get("fps", script_data.get("fps", 30)))
    total_frames = int(timings_data["total_frames"])
    timing_by_id = {int(s["id"]): s for s in timings_data["shots"]}

    reset_scene()
    scene = bpy.context.scene
    scene_cfg = script_data.get("scene", {})
    configure_render(scene, scene_cfg, fps=fps, total_frames=total_frames, preview=preview)

    lights = load_environment(scene_cfg, assets_dir)
    characters = load_characters(script_data.get("characters", []), assets_dir)

    for shot in script_data["shots"]:
        sid = int(shot["id"])
        timing = timing_by_id[sid]
        f_start = int(timing["start_frame"])
        f_end = int(timing["end_frame"])

        add_shot_camera(scene, sid, f_start, f_end, shot["camera"])

        staging = shot.get("staging", {})
        for cid, char in characters.items():
            cfg = char["cfg"]
            st = staging.get(cid, {})
            loc_start = tuple(st.get("location", cfg.get("default_location", [0.0, 0.0, 0.0])))
            loc_end = tuple(st.get("location_end", loc_start))
            rot_start = float(st.get("rot_z", cfg.get("default_rot_z", 0.0)))
            rot_end = float(st.get("rot_z_end", rot_start))

            keyframe_pose(char["root"], f_start, loc_start, (0.0, 0.0, rot_start))
            keyframe_pose(char["root"], f_end, loc_end, (0.0, 0.0, rot_end))

            badge = char["badge"]
            if badge is not None:
                badge.rotation_euler = (0.0, 0.0, math.radians(-rot_start))
                badge.keyframe_insert(data_path="rotation_euler", frame=f_start)
                badge.rotation_euler = (0.0, 0.0, math.radians(-rot_end))
                badge.keyframe_insert(data_path="rotation_euler", frame=f_end)

            # Raise/lower right arm and toggle hand prop cleanly per shot
            if char["hand_prop"] is not None and char["arm_r"] is not None:
                show_prop = bool(st.get("show_prop", False))
                arm_angles = char["arm_rot_deg"] if show_prop else (0.0, 0.0, 0.0)
                prop_scale = (1.0, 1.0, 1.0) if show_prop else (0.001, 0.001, 0.001)
                for f in (f_start, f_end):
                    char["arm_r"].rotation_euler = tuple(math.radians(v) for v in arm_angles)
                    char["arm_r"].keyframe_insert(data_path="rotation_euler", frame=f)
                    char["hand_prop"].scale = prop_scale
                    char["hand_prop"].keyframe_insert(data_path="scale", frame=f)

        # Light FX overrides per shot
        light_fx = shot.get("fx", {}).get("light_energy", {})
        for lid, (lobj, default_energy) in lights.items():
            energy = float(light_fx.get(lid, default_energy))
            lobj.data.energy = energy
            lobj.data.keyframe_insert(data_path="energy", frame=f_start)
            lobj.data.keyframe_insert(data_path="energy", frame=f_end)

    # Gentle bobbing animation on all floating badges
    for char in characters.values():
        badge = char["badge"]
        if badge is None:
            continue
        base_z = badge.location.z
        for frame in range(1, total_frames + 1, 20):
            offset = 0.08 if ((frame // 20) % 2 == 0) else -0.04
            badge.location = (0.0, 0.0, base_z + offset)
            badge.keyframe_insert(data_path="location", frame=frame)

    first_cam = bpy.data.objects.get("Cam_01")
    if first_cam:
        scene.camera = first_cam

    output_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(output_path))
    mode = "preview 540x960" if preview else "final 1080x1920"
    print(f"Saved {output_path} ({mode}, {len(characters)} chars, {len(script_data['shots'])} shots, {total_frames} frames @ {fps}fps)")


if __name__ == "__main__":
    cli_args = parse_args()
    build_scene(cli_args.script, cli_args.timings, cli_args.assets_dir, cli_args.output, cli_args.preview)
