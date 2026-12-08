"""
Validate 3D printable geometry (.stl / .3mf) for Bambu Lab P1S (256x256x256 mm)
and render a crisp 4-angle studio preview contact sheet using Blender 5.3 headless
(with automatic matplotlib fallback).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

P1S_BUILD_MM = (256.0, 256.0, 256.0)
BLENDER_EXE = Path(os.environ.get("BLENDER_EXE") or r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
STUDIO_ROOT = Path(os.environ.get("P1S_STUDIO_ROOT") or Path(__file__).resolve().parent.parent)

DEFAULT_PALETTE = [
    "#E8E8EC",
    "#202226",
    "#2850E0",
    "#F72323",
    "#F59E0B",
    "#10B981",
]


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_str: str, linear: bool = False) -> tuple[float, float, float, float]:
    h = hex_str.strip().lstrip("#")
    if len(h) == 8:
        r, g, b, a = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, int(h[6:8], 16) / 255.0
    elif len(h) == 6:
        r, g, b, a = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, 1.0
    else:
        r, g, b, a = 0.8, 0.8, 0.85, 1.0
    if linear:
        r, g, b = srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b)
    return (r, g, b, a)


def extract_3mf_colors(path: Path) -> dict[str, str]:
    """Read per-object display colors from 3MF XML if present."""
    colors: dict[str, str] = {}
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "3D/3dmodel.model" not in zf.namelist():
                return colors
            root = ET.fromstring(zf.read("3D/3dmodel.model"))
            base_mats: dict[tuple[str, int], str] = {}
            for bm in root.iter():
                if bm.tag.endswith("}basematerials"):
                    pid = bm.attrib.get("id", "")
                    idx = 0
                    for child in bm:
                        if child.tag.endswith("}base"):
                            c = child.attrib.get("displaycolor")
                            if c:
                                base_mats[(pid, idx)] = c
                            idx += 1
            for obj in root.iter():
                if obj.tag.endswith("}object"):
                    name = obj.attrib.get("name") or f"object_{obj.attrib.get('id', '')}"
                    pid = obj.attrib.get("pid")
                    pindex = obj.attrib.get("pindex")
                    if pid is not None and pindex is not None:
                        key = (pid, int(pindex))
                        if key in base_mats:
                            colors[name] = base_mats[key]
    except Exception:
        pass
    return colors


def load_meshes(files: list[Path], override_colors: list[str] | None = None) -> list[dict]:
    """Load one or more STL/3MF files into normalized mesh records."""
    records: list[dict] = []
    color_idx = 0

    for fpath in files:
        ext = fpath.suffix.lower()
        if ext == ".3mf":
            xml_colors = extract_3mf_colors(fpath)
            loaded = trimesh.load(str(fpath))
            if isinstance(loaded, trimesh.Scene):
                for node_name in loaded.graph.nodes_geometry:
                    transform, geom_name = loaded.graph[node_name]
                    mesh = loaded.geometry[geom_name].copy()
                    mesh.apply_transform(transform)
                    col = None
                    if override_colors and color_idx < len(override_colors):
                        col = override_colors[color_idx]
                    elif geom_name in xml_colors:
                        col = xml_colors[geom_name]
                    elif hasattr(mesh.visual, "main_color") and mesh.visual.main_color is not None:
                        mc = mesh.visual.main_color
                        col = f"#{int(mc[0]):02X}{int(mc[1]):02X}{int(mc[2]):02X}"
                    else:
                        col = DEFAULT_PALETTE[color_idx % len(DEFAULT_PALETTE)]
                    records.append({"name": geom_name, "mesh": mesh, "color": col, "source": str(fpath)})
                    color_idx += 1
            else:
                col = (
                    override_colors[color_idx]
                    if override_colors and color_idx < len(override_colors)
                    else DEFAULT_PALETTE[color_idx % len(DEFAULT_PALETTE)]
                )
                records.append({"name": fpath.stem, "mesh": loaded, "color": col, "source": str(fpath)})
                color_idx += 1
        else:
            mesh = trimesh.load(str(fpath), force="mesh")
            col = (
                override_colors[color_idx]
                if override_colors and color_idx < len(override_colors)
                else DEFAULT_PALETTE[color_idx % len(DEFAULT_PALETTE)]
            )
            records.append({"name": fpath.stem, "mesh": mesh, "color": col, "source": str(fpath)})
            color_idx += 1

    return records


def validate_records(records: list[dict]) -> dict:
    """Run watertight, manifold, and P1S build-volume checks."""
    part_reports = []
    all_mins = []
    all_maxs = []
    total_volume_mm3 = 0.0
    all_watertight = True
    all_manifold = True
    warnings = []

    for rec in records:
        m: trimesh.Trimesh = rec["mesh"]
        watertight = bool(m.is_watertight)
        is_vol = bool(m.is_volume)
        vol = float(abs(m.volume)) if watertight else 0.0

        manifold_ok = False
        manifold_err = ""
        try:
            mf = manifold3d.Manifold(
                manifold3d.Mesh(
                    vert_properties=np.asarray(m.vertices, dtype=np.float32),
                    tri_verts=np.asarray(m.faces, dtype=np.uint32),
                )
            )
            status = mf.status()
            manifold_ok = status == manifold3d.Error.NoError
            if not manifold_ok:
                manifold_err = str(status)
        except Exception as e:
            manifold_err = str(e)

        bounds = m.bounds
        bmin = bounds[0].tolist()
        bmax = bounds[1].tolist()
        size = (bounds[1] - bounds[0]).tolist()
        all_mins.append(bounds[0])
        all_maxs.append(bounds[1])
        total_volume_mm3 += vol

        if not watertight:
            all_watertight = False
            warnings.append(f"Part '{rec['name']}' is NOT watertight.")
        if not manifold_ok:
            all_manifold = False
            warnings.append(f"Part '{rec['name']}' failed manifold check: {manifold_err}")

        part_reports.append(
            {
                "name": rec["name"],
                "color": rec["color"],
                "vertices": int(len(m.vertices)),
                "faces": int(len(m.faces)),
                "watertight": watertight,
                "is_volume": is_vol,
                "manifold_ok": manifold_ok,
                "volume_cm3": round(vol / 1000.0, 3),
                "size_mm": [round(x, 2) for x in size],
                "bounds_min_mm": [round(x, 2) for x in bmin],
                "bounds_max_mm": [round(x, 2) for x in bmax],
            }
        )

    global_min = np.min(np.vstack(all_mins), axis=0)
    global_max = np.max(np.vstack(all_maxs), axis=0)
    global_size = global_max - global_min

    fits_p1s = all(float(global_size[i]) <= P1S_BUILD_MM[i] for i in range(3))
    if not fits_p1s:
        warnings.append(
            f"Assembly size {global_size[0]:.1f}x{global_size[1]:.1f}x{global_size[2]:.1f} mm exceeds P1S 256x256x256 mm build volume!"
        )

    seated_on_z0 = abs(float(global_min[2])) <= 0.1
    if not seated_on_z0:
        warnings.append(f"Assembly bottom is at Z={global_min[2]:.2f} mm (not seated at Z=0).")

    solid_grams_pla = (total_volume_mm3 / 1000.0) * 1.24
    est_printed_grams = solid_grams_pla * 0.42  # rough typical 2-wall 15% gyroid infill estimate

    return {
        "ok": all_watertight and all_manifold and fits_p1s,
        "parts_count": len(records),
        "all_watertight": all_watertight,
        "all_manifold": all_manifold,
        "fits_p1s": fits_p1s,
        "seated_on_z0": seated_on_z0,
        "assembly_size_mm": [round(float(x), 2) for x in global_size],
        "assembly_min_mm": [round(float(x), 2) for x in global_min],
        "assembly_max_mm": [round(float(x), 2) for x in global_max],
        "total_volume_cm3": round(total_volume_mm3 / 1000.0, 3),
        "est_pla_grams_range": [round(max(0.5, est_printed_grams), 1), round(max(0.8, solid_grams_pla), 1)],
        "warnings": warnings,
        "parts": part_reports,
    }


BLENDER_RENDER_SCRIPT = r'''
import bpy, json, math, os, sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
manifest_path = argv[0]
out_dir = argv[1]

with open(manifest_path, "r", encoding="utf-8") as f:
    manifest = json.load(f)

# Reset scene
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 12
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4
scene.render.resolution_x = 640
scene.render.resolution_y = 480
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.view_settings.view_transform = 'AgX' if 'AgX' in [i.identifier for i in scene.view_settings.bl_rna.properties['view_transform'].enum_items] else 'Standard'

# Soft studio world
world = bpy.data.worlds.new("StudioWorld")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.04, 0.045, 0.055, 1.0)
    bg.inputs[1].default_value = 0.55

# Import each STL (scale mm -> m for clean Blender camera/lighting precision)
SCALE = 0.001
imported_objs = []
for idx, item in enumerate(manifest["parts"]):
    bpy.ops.wm.stl_import(filepath=item["stl"], global_scale=SCALE)
    obj = bpy.context.selected_objects[0]
    obj.name = item["name"]
    # Smooth auto normals feel crisp on curved surfaces while keeping sharp edges
    mat = bpy.data.materials.new(name=f"Mat_{idx}")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = item["rgba"]
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (rgba[0], rgba[1], rgba[2], 1.0)
        bsdf.inputs["Roughness"].default_value = 0.38
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.45
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    imported_objs.append(obj)

# Compute world bounding box
corners = []
for obj in imported_objs:
    for v in obj.bound_box:
        corners.append(obj.matrix_world @ Vector(v))
min_v = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
max_v = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
center = (min_v + max_v) * 0.5
extents = max_v - min_v
radius = max(extents.length * 0.5, 0.005)

# Add subtle build plate studio floor at min_v.z
plate_size = max(extents.x, extents.y) * 2.4 + 0.04
bpy.ops.mesh.primitive_plane_add(size=plate_size, location=(center.x, center.y, min_v.z - 0.00015))
floor = bpy.context.active_object
floor_mat = bpy.data.materials.new("PlateFloor")
floor_mat.use_nodes = True
fbsdf = floor_mat.node_tree.nodes.get("Principled BSDF")
if fbsdf:
    fbsdf.inputs["Base Color"].default_value = (0.09, 0.095, 0.11, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.65
floor.data.materials.append(floor_mat)

# Three-point studio lighting
def add_light(name, loc, energy, size, color=(1.0, 1.0, 1.0)):
    ldata = bpy.data.lights.new(name=name, type='AREA')
    ldata.energy = energy
    ldata.size = size
    ldata.color = color
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    scene.collection.objects.link(lobj)
    lobj.location = loc
    direction = center - lobj.location
    lobj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()

d = radius * 3.2
add_light("KeyLight", center + Vector((d, -d, d * 1.4)), energy=radius * radius * 280.0, size=radius * 1.6, color=(1.0, 0.98, 0.96))
add_light("FillLight", center + Vector((-d * 1.1, -d * 0.6, d * 0.8)), energy=radius * radius * 110.0, size=radius * 2.0, color=(0.9, 0.94, 1.0))
add_light("RimLight", center + Vector((0.0, d * 1.3, d * 1.1)), energy=radius * radius * 150.0, size=radius * 1.4, color=(1.0, 1.0, 1.0))

# Camera setup
cam_data = bpy.data.cameras.new("StudioCam")
cam_data.lens = 50.0
cam_data.clip_start = 0.001
cam_data.clip_end = 100.0
cam_obj = bpy.data.objects.new("StudioCam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

dist = radius * 3.1
views = [
    ("iso_front", Vector((1.0, -1.0, 0.78)).normalized() * dist),
    ("iso_back",  Vector((-1.0, 1.0, 0.72)).normalized() * dist),
    ("top",       Vector((0.0, -0.02, 1.0)).normalized() * (dist * 1.08)),
    ("front",     Vector((0.0, -1.0, 0.14)).normalized() * (dist * 1.05)),
]

for vname, offset in views:
    cam_obj.location = center + offset
    direction = center - cam_obj.location
    cam_obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = os.path.join(out_dir, f"{vname}.png")
    bpy.ops.render.render(write_still=True)

print("BLENDER_RENDER_OK")
'''


def render_with_blender(records: list[dict], out_png: Path, report: dict) -> bool:
    if not BLENDER_EXE.exists():
        return False

    with tempfile.TemporaryDirectory(prefix="p1s_render_") as tmp:
        tmp_dir = Path(tmp)
        manifest_parts = []
        for idx, rec in enumerate(records):
            stl_p = tmp_dir / f"part_{idx}.stl"
            rec["mesh"].export(str(stl_p))
            manifest_parts.append(
                {
                    "name": rec["name"],
                    "stl": str(stl_p),
                    "rgba": list(hex_to_rgba(rec["color"], linear=True)),
                }
            )
        manifest_path = tmp_dir / "manifest.json"
        manifest_path.write_text(json.dumps({"parts": manifest_parts}), encoding="utf-8")
        script_path = tmp_dir / "render.py"
        script_path.write_text(BLENDER_RENDER_SCRIPT, encoding="utf-8")

        proc = subprocess.run(
            [str(BLENDER_EXE), "--background", "--python", str(script_path), "--", str(manifest_path), str(tmp_dir)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0 or "BLENDER_RENDER_OK" not in proc.stdout:
            return False

        # Composite 2x2 labeled contact sheet
        labels = [
            ("iso_front", "ISO FRONT-RIGHT"),
            ("iso_back", "ISO BACK-LEFT"),
            ("top", "TOP VIEW (XY)"),
            ("front", "FRONT ELEVATION"),
        ]
        imgs = []
        for key, title in labels:
            p = tmp_dir / f"{key}.png"
            if not p.exists():
                return False
            imgs.append((title, Image.open(p).convert("RGB")))

        w, h = imgs[0][1].size
        header_h = 68
        pad = 12
        canvas = Image.new("RGB", (w * 2 + pad * 3, h * 2 + header_h + pad * 3), (20, 22, 26))
        draw = ImageDraw.Draw(canvas)

        try:
            font_lg = ImageFont.truetype("segoeui.ttf", 22)
            font_sm = ImageFont.truetype("segoeui.ttf", 16)
        except Exception:
            font_lg = ImageFont.load_default()
            font_sm = ImageFont.load_default()

        sx, sy, sz = report["assembly_size_mm"]
        g_lo, g_hi = report["est_pla_grams_range"]
        status_txt = "PASS" if report["ok"] else "WARN"
        title_line = (
            f"{out_png.stem.replace('_preview', '')}  |  "
            f"{sx:.1f} x {sy:.1f} x {sz:.1f} mm  |  "
            f"Parts: {report['parts_count']}  |  "
            f"Est PLA: {g_lo}-{g_hi}g  |  Check: {status_txt}"
        )
        draw.text((pad, 18), title_line, fill=(240, 244, 248), font=font_lg)

        positions = [
            (pad, header_h + pad),
            (pad * 2 + w, header_h + pad),
            (pad, header_h + pad * 2 + h),
            (pad * 2 + w, header_h + pad * 2 + h),
        ]
        for (title, im), (px, py) in zip(imgs, positions):
            canvas.paste(im, (px, py))
            draw.rectangle([px + 8, py + 8, px + 185, py + 34], fill=(15, 17, 22))
            draw.text((px + 16, py + 11), title, fill=(220, 226, 234), font=font_sm)

        out_png.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(str(out_png))
        return True


def render_with_matplotlib(records: list[dict], out_png: Path, report: dict) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    fig = plt.figure(figsize=(12, 9), dpi=130, facecolor="#14161a")
    views = [
        ("ISO FRONT-RIGHT", 28, -45),
        ("ISO BACK-LEFT", 28, 135),
        ("TOP VIEW (XY)", 90, -90),
        ("FRONT ELEVATION", 8, -90),
    ]
    gmin = np.array(report["assembly_min_mm"])
    gmax = np.array(report["assembly_max_mm"])
    center = (gmin + gmax) * 0.5
    half = max(float(np.max(gmax - gmin)) * 0.6, 5.0)

    for idx, (title, elev, azim) in enumerate(views, 1):
        ax = fig.add_subplot(2, 2, idx, projection="3d", facecolor="#1e222a")
        for rec in records:
            m = rec["mesh"]
            faces = m.faces
            if len(faces) > 12000:
                step = max(1, len(faces) // 12000)
                faces = faces[::step]
            tris = m.vertices[faces]
            rgba = hex_to_rgba(rec["color"])
            poly = Poly3DCollection(tris, facecolor=rgba[:3], edgecolor="none", alpha=0.98)
            ax.add_collection3d(poly)
        ax.set_xlim(center[0] - half, center[0] + half)
        ax.set_ylim(center[1] - half, center[1] + half)
        ax.set_zlim(max(0.0, center[2] - half), center[2] + half)
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(title, color="#e8ecf2", fontsize=11, pad=6)
        ax.tick_params(colors="#9aa4b2", labelsize=7)
        for pane in (ax.xaxis.pane, ax.yaxis.pane, ax.zaxis.pane):
            pane.set_facecolor((0.12, 0.14, 0.18, 1.0))

    sx, sy, sz = report["assembly_size_mm"]
    fig.suptitle(
        f"{out_png.stem.replace('_preview', '')} | {sx:.1f} x {sy:.1f} x {sz:.1f} mm | Parts: {report['parts_count']}",
        color="#f0f4f8",
        fontsize=13,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_png), facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate STL/3MF geometry for P1S and render 4-angle preview.")
    parser.add_argument("files", nargs="+", help="One or more .stl or .3mf files")
    parser.add_argument("--output", "-o", help="Output preview PNG path")
    parser.add_argument("--colors", help="Comma-separated hex colors (optional)")
    parser.add_argument("--fast", action="store_true", help="Use fast matplotlib renderer instead of Blender")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if validation warnings exist")
    args = parser.parse_args()

    file_paths = [Path(f).resolve() for f in args.files]
    for p in file_paths:
        if not p.exists():
            print(f"ERROR: File not found: {p}", file=sys.stderr)
            return 1

    colors = [c.strip() for c in args.colors.split(",") if c.strip()] if args.colors else None
    records = load_meshes(file_paths, override_colors=colors)
    if not records:
        print("ERROR: No meshes loaded.", file=sys.stderr)
        return 1

    report = validate_records(records)
    out_png = (
        Path(args.output).resolve()
        if args.output
        else STUDIO_ROOT / "previews" / f"{file_paths[0].stem}_preview.png"
    )

    renderer = "matplotlib"
    if not args.fast:
        if render_with_blender(records, out_png, report):
            renderer = "blender_cycles"
        else:
            render_with_matplotlib(records, out_png, report)
    else:
        render_with_matplotlib(records, out_png, report)

    report["preview_png"] = str(out_png)
    report["renderer"] = renderer
    print(json.dumps(report, indent=2))

    if args.strict and not report["ok"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
