"""
Final 25mm Company Seal Draft — Matte PLA Crisp-Logo Edition
Keeps the exact 25mm subtle organic wax rim from 'Color1_Seal_White 25mm round.stl'
while replacing the heavily filleted/softened center 'e' with a crisp, straight-walled,
flat-topped 'e' (tiny 0.12 mm micro-chamfer, 1.35 mm deep shadow relief) engineered
to print razor-sharp in Matte White PLA on a 0.4 mm nozzle.
"""
from __future__ import annotations

import sys
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from shapely.affinity import scale, translate
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT / "tools"))
from image_to_3d import manifold_to_trimesh, shapely_to_cross_section, write_colored_3mf

# ==============================================================================
# PARAMETRIC SETTINGS (mm)
# ==============================================================================
DRAFT_25MM_STL = STUDIO_ROOT / "inputs" / "Color1_Seal_White_25mm_round.stl"
ORIG_CLEAN_STL = STUDIO_ROOT / "inputs" / "Color1_Seal_White_1.stl"

OUT_STL = STUDIO_ROOT / "exports" / "company_seal_25mm_final.stl"
OUT_3MF = STUDIO_ROOT / "exports" / "company_seal_25mm_final.3mf"

DISH_Z = 1.30            # Exact dish floor height of the 25mm draft
CLEAR_R = 9.55           # Radius inside the inner rim to cleanly remove the old soft 'e'
LOGO_TOP_Z = 2.65        # Crisp flat top (0.15 mm proud of 2.50 mm rim for clean Matte PLA shadow)
LOGO_CHAMFER = 0.12      # Tiny micro-chamfer (keeps full stroke width & crisp top layer!)
LOGO_SCALE_25MM = 1.24   # Matches the 25mm draft's 'e' proportions (~14.5 x 10.8 mm)
LOGO_SHIFT_X = 0.55      # Subtle visual balance shift right so the left tail breathes evenly
LOGO_SHIFT_Y = 0.00
STROKE_BOLDEN = 0.06     # Tiny +0.06 mm outward offset for extra crisp 3-wall Matte PLA strokes

COLOR_WHITE_HEX = "#FFFFFF"


def extract_clean_logo(stl_path: Path, slice_z: float = 1.0) -> Polygon | MultiPolygon:
    """Extract the distortion-free 2D company 'e' logo from the original crisp STL."""
    mesh = trimesh.load(str(stl_path))
    sec = mesh.section(plane_origin=[0.0, 0.0, slice_z], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        raise RuntimeError(f"No cross-section at Z={slice_z}")

    loops: list[Polygon] = []
    for entity in sec.entities:
        pts3d = sec.vertices[entity.points]
        pts2d = [(float(p[0]), float(p[1])) for p in pts3d]
        if len(pts2d) >= 3:
            poly = Polygon(pts2d)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty and poly.area > 0.5:
                loops.append(poly)

    cx = float(mesh.bounds[0][0] + mesh.bounds[1][0]) * 0.5
    cy = float(mesh.bounds[0][1] + mesh.bounds[1][1]) * 0.5
    centered = [translate(p, -cx, -cy) for p in loops]

    inner_loops = []
    for p in centered:
        minx, miny, maxx, maxy = p.bounds
        if max(abs(minx), abs(maxx), abs(miny), abs(maxy)) < 8.0:
            inner_loops.append(p)

    inner_loops.sort(key=lambda g: g.area, reverse=True)
    outer = inner_loops[0]
    logo = outer
    for h in inner_loops[1:]:
        if outer.contains(h.representative_point()):
            logo = logo.difference(h)
        else:
            logo = unary_union([logo, h])

    logo = logo.buffer(0)
    logo = scale(logo, xfact=LOGO_SCALE_25MM, yfact=LOGO_SCALE_25MM, origin=(0.0, 0.0))
    if STROKE_BOLDEN > 0:
        logo = logo.buffer(STROKE_BOLDEN, join_style=2).buffer(0)
    if LOGO_SHIFT_X != 0.0 or LOGO_SHIFT_Y != 0.0:
        logo = translate(logo, LOGO_SHIFT_X, LOGO_SHIFT_Y)
    return logo


def build_final_25mm() -> None:
    # 1. Load the user's exact 25mm organic wax seal draft and center it cleanly at (0, 0, Z>=0)
    draft_mesh = trimesh.load(str(DRAFT_25MM_STL))
    cx = float(draft_mesh.bounds[0][0] + draft_mesh.bounds[1][0]) * 0.5
    cy = float(draft_mesh.bounds[0][1] + draft_mesh.bounds[1][1]) * 0.5
    z0 = float(draft_mesh.bounds[0][2])
    draft_mesh.apply_translation([-cx, -cy, -z0])

    draft_mf = manifold3d.Manifold(
        manifold3d.Mesh(
            vert_properties=np.asarray(draft_mesh.vertices, dtype=np.float32),
            tri_verts=np.asarray(draft_mesh.faces, dtype=np.uint32),
        )
    )

    # 2. Cleanly mill out ONLY the old soft/filleted 'e' inside the recessed dish (above DISH_Z)
    #    preserving 100% of the user's exact 25mm organic outer wax rim & dish floor
    clear_cyl = manifold3d.Manifold.cylinder(
        height=3.0,
        radius_low=CLEAR_R,
        radius_high=CLEAR_R,
        circular_segments=128,
    ).translate([0.0, 0.0, DISH_Z])
    rim_body = draft_mf - clear_cyl

    # 3. Build the razor-sharp, flat-topped company 'e' logo for Matte White PLA:
    #    - Crisp vertical walls from DISH_Z - 0.15 up to LOGO_TOP_Z - LOGO_CHAMFER
    #    - Tiny 0.12 mm top micro-chamfer so top layer stays full-width, flat, and silky clean
    logo_2d = extract_clean_logo(ORIG_CLEAN_STL, slice_z=1.0)
    z_chamfer_start = LOGO_TOP_Z - LOGO_CHAMFER

    cs_main = shapely_to_cross_section(logo_2d)
    main_stem = cs_main.extrude(z_chamfer_start - (DISH_Z - 0.15) + 0.005).translate([0.0, 0.0, DISH_Z - 0.15])

    # Crisp 2-step micro-chamfer on the top 0.12 mm
    top_parts = [main_stem]
    for i, frac in enumerate([0.35, 0.85]):
        z_a = z_chamfer_start + LOGO_CHAMFER * (i * 0.5)
        z_b = z_chamfer_start + LOGO_CHAMFER * ((i + 1) * 0.5)
        p_in = logo_2d.buffer(-LOGO_CHAMFER * frac, join_style=2).buffer(0)
        cs_in = shapely_to_cross_section(p_in)
        if cs_in is not None:
            top_parts.append(cs_in.extrude(z_b - z_a + 0.003).translate([0.0, 0.0, z_a]))

    crisp_logo = manifold3d.Manifold.batch_boolean(top_parts, manifold3d.OpType.Add)

    # 4. Union crisp logo into the exact 25mm wax rim body
    final_mf = rim_body + crisp_logo
    final_mesh = manifold_to_trimesh(final_mf)

    min_z = float(final_mesh.bounds[0][2])
    if abs(min_z) > 1e-6:
        final_mesh.apply_translation([0.0, 0.0, -min_z])

    OUT_STL.parent.mkdir(parents=True, exist_ok=True)
    final_mesh.export(str(OUT_STL))
    write_colored_3mf([("Company_Seal_25mm_Final", COLOR_WHITE_HEX, final_mesh)], OUT_3MF)

    print(f"Exported final 25mm STL: {OUT_STL}")
    print(f"Exported final 25mm 3MF: {OUT_3MF}")
    print(f"Dimensions (XYZ mm):     {final_mesh.extents.round(2).tolist()}")
    print(f"Watertight:              {final_mesh.is_watertight}")


if __name__ == "__main__":
    build_final_25mm()
