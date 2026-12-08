"""
Parametric Redesign of Company Seal — Subtle Organic Wax Seal (Single-Color White)
Preserves the exact 2D company 'e' logo from the original uploaded STL inside a
smooth, pillowy, subtly wavy melted-wax seal rim (~22.6 x 22.4 x 3.1 mm),
designed for crisp support-free single-color White PLA printing on Bambu Lab P1S.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.ops import unary_union

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT / "tools"))
from image_to_3d import manifold_to_trimesh, shapely_to_cross_section, write_colored_3mf

# ==============================================================================
# PARAMETRIC DIMENSIONS (mm) — tweak any value and re-run
# ==============================================================================
INPUT_STL = STUDIO_ROOT / "inputs" / "Color1_Seal_White_1.stl"
OUT_STL = STUDIO_ROOT / "exports" / "company_seal_white.stl"
OUT_3MF = STUDIO_ROOT / "exports" / "company_seal_white.3mf"

# Organic subtle melted-wax rim (gentle ~8-wave natural silhouette, ~21.5-22.8 mm)
WAX_BASE_R = 10.65          # Mean outer radius (~21.3 mm avg diameter)
WAX_WAVE1_N = 8             # Primary gentle lobes (like a hand-poured wax seal)
WAX_WAVE1_AMP = 0.52        # Subtle wave amplitude
WAX_WAVE2_N = 5             # Secondary slight organic irregularity
WAX_WAVE2_AMP = 0.14
WAX_WAVE3_N = 3             # Tertiary gentle organic asymmetry
WAX_WAVE3_AMP = 0.10

# Stamped inner circular medallion
STAMP_OUTER_R = 8.20        # Circular rim where the brass stamp pressed into wax
RING_OUTER_R = 7.95         # Subtle raised inner stamp ring outer radius
RING_INNER_R = 7.20         # Subtle raised inner stamp ring inner radius (0.75 mm base)

# Vertical heights (Z = 0 on build plate)
DISH_FLOOR_Z = 1.80         # Solid flat stamped dish floor
WAX_RIM_TOP_Z = 3.10        # Peak of plump rounded wax cushion rim
RING_TOP_Z = 2.45           # Subtle inner stamp ring height (+0.65 mm above dish)
LOGO_TOP_Z = 2.75           # Subtle stamped company 'e' logo height (+0.95 mm above dish)
LOGO_BEVEL_H = 0.22         # Soft wax-pressed top bevel on logo
RING_BEVEL_H = 0.18         # Soft rounded bevel on inner ring

# Logo placement & scaling
LOGO_SCALE = 0.96           # Slight refinement to breathe nicely inside the subtle ring
LOGO_OFFSET_X = 0.35        # Visual centering shift to balance left tail
LOGO_OFFSET_Y = 0.00

# Single AMS color (AMS Slot 1 — White PLA)
COLOR_WHITE_HEX = "#FFFFFF"


def wax_outer_radius(theta: np.ndarray) -> np.ndarray:
    """Smooth, subtly undulating organic melted-wax outer contour."""
    return (
        WAX_BASE_R
        + WAX_WAVE1_AMP * np.cos(WAX_WAVE1_N * theta)
        + WAX_WAVE2_AMP * np.sin(WAX_WAVE2_N * theta + 0.65)
        + WAX_WAVE3_AMP * np.cos(WAX_WAVE3_N * theta - 1.10)
    )


def build_organic_wax_body(n_theta: int = 240) -> manifold3d.Manifold:
    """
    Construct a watertight, silky-smooth pillowed melted-wax body directly as a
    revolved/swept polar mesh with:
    - Flat Z=0 base with 45-deg print-safe rounded lower belly (zero supports needed)
    - Plump smoothly rounded cushion rim rising to WAX_RIM_TOP_Z
    - Clean circular recessed stamped dish at DISH_FLOOR_Z
    """
    thetas = np.linspace(0.0, 2.0 * math.pi, n_theta, endpoint=False)
    r_outs = wax_outer_radius(thetas)

    # Define normalized cross-section profile (u in [0,1] from STAMP_OUTER_R to r_out, z in mm)
    # Profile goes from:
    #   bottom center -> bottom edge -> lower print-safe curve -> outer equator ->
    #   plump rounded top cushion -> inner circular dish wall -> dish center
    # Parameterize the outer cushion cross-section cleanly with smooth points:
    # Each entry is (mode, val, z) where:
    #   mode='abs' -> absolute radius val
    #   mode='rel' -> STAMP_OUTER_R + val * (r_out - STAMP_OUTER_R)
    #   mode='off' -> r_out + val
    profile_pts: list[tuple[str, float, float]] = []

    # 1. Flat bottom edge & print-safe 45-deg curved lower wax belly (Z = 0.0 -> 1.15)
    #    Keep slope <= 45 deg (dr <= dz) for flawless overhang printing on Textured PEI
    belly_steps = 8
    belly_h = 1.15
    belly_inset = 0.65  # max dr = 0.65 over dz = 1.15 -> max angle ~30-42 deg!
    for i in range(belly_steps + 1):
        t = i / belly_steps
        # Smooth ease-out curve from (r_out - belly_inset, 0) to (r_out, belly_h)
        ang = t * (math.pi * 0.5)
        dr = -belly_inset * (1.0 - math.sin(ang))
        z = belly_h * (1.0 - math.cos(ang))
        profile_pts.append(("off", dr, z))

    # 2. Plump rounded upper wax cushion dome from outer equator (u=1, z=belly_h)
    #    arching over crest (u~0.50, z=WAX_RIM_TOP_Z) down to inner dish wall (u=0, z=DISH_FLOOR_Z)
    dome_steps = 22
    for i in range(1, dome_steps + 1):
        t = i / dome_steps  # 0 at outer equator -> 1 at inner stamp edge
        # Use smooth cosine blending for u from 1.0 down to 0.0
        u = 0.5 * (1.0 + math.cos(math.pi * t))
        # Smooth asymmetric arch: rises quickly from equator to WAX_RIM_TOP_Z, then dips gently into DISH_FLOOR_Z
        # Base linear interpolation from belly_h to DISH_FLOOR_Z + plump sine arch
        z_base = belly_h * (1.0 - t) + DISH_FLOOR_Z * t
        arch = math.sin(math.pi * t) ** 0.85
        # Peak boost so max z hits WAX_RIM_TOP_Z nicely
        peak_boost = (WAX_RIM_TOP_Z - (belly_h + DISH_FLOOR_Z) * 0.5)
        z = z_base + peak_boost * arch
        profile_pts.append(("rel", u, z))

    # 3. Slight flat transition inside dish
    profile_pts.append(("abs", STAMP_OUTER_R - 0.15, DISH_FLOOR_Z))

    n_prof = len(profile_pts)
    verts = []

    # Ring vertices: [n_theta, n_prof]
    for ti, th in enumerate(thetas):
        c, s = math.cos(th), math.sin(th)
        r_out = float(r_outs[ti])
        for mode, val, z in profile_pts:
            if mode == "abs":
                r = val
            elif mode == "rel":
                r = STAMP_OUTER_R + val * (r_out - STAMP_OUTER_R)
            else:  # "off"
                r = r_out + val
            verts.append([r * c, r * s, z])

    # Center vertices: bottom center (index idx_bot) and top dish center (index idx_top)
    idx_bot = len(verts)
    verts.append([0.0, 0.0, 0.0])
    idx_top = len(verts)
    verts.append([0.0, 0.0, DISH_FLOOR_Z])

    faces = []
    for ti in range(n_theta):
        ti_next = (ti + 1) % n_theta
        base0 = ti * n_prof
        base1 = ti_next * n_prof

        # Bottom cap triangle (normal pointing -Z)
        faces.append([idx_bot, base1 + 0, base0 + 0])

        # Side & top cushion quads
        for pi in range(n_prof - 1):
            v00 = base0 + pi
            v01 = base0 + pi + 1
            v10 = base1 + pi
            v11 = base1 + pi + 1
            faces.append([v00, v10, v11])
            faces.append([v00, v11, v01])

        # Top dish cap triangle (normal pointing +Z)
        last = n_prof - 1
        faces.append([idx_top, base0 + last, base1 + last])

    tm = trimesh.Trimesh(vertices=np.asarray(verts, dtype=np.float64), faces=np.asarray(faces, dtype=np.int64), process=True)
    if not tm.is_winding_consistent or tm.volume < 0:
        tm.invert()
        trimesh.repair.fix_normals(tm)

    m_mesh = manifold3d.Mesh(
        vert_properties=np.asarray(tm.vertices, dtype=np.float32),
        tri_verts=np.asarray(tm.faces, dtype=np.uint32),
    )
    return manifold3d.Manifold(m_mesh)


def extract_logo_polygon(stl_path: Path, slice_z: float = 1.0) -> Polygon | MultiPolygon:
    """Extract the exact 2D company 'e' logo polygon from the original uploaded STL."""
    mesh = trimesh.load(str(stl_path))
    sec = mesh.section(plane_origin=[0.0, 0.0, slice_z], plane_normal=[0.0, 0.0, 1.0])
    if sec is None:
        raise RuntimeError(f"No cross-section found at Z={slice_z} mm in {stl_path}")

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
    if LOGO_SCALE != 1.0:
        from shapely.affinity import scale
        logo = scale(logo, xfact=LOGO_SCALE, yfact=LOGO_SCALE, origin=(0.0, 0.0))
    if LOGO_OFFSET_X != 0.0 or LOGO_OFFSET_Y != 0.0:
        logo = translate(logo, LOGO_OFFSET_X, LOGO_OFFSET_Y)

    return logo


def extrude_soft_emboss(
    poly: Polygon | MultiPolygon,
    z_bottom: float,
    z_top: float,
    top_bevel: float = 0.20,
    bevel_steps: int = 5,
) -> manifold3d.Manifold:
    """Extrude a 2D stamped feature with a soft rounded wax-pressed top bevel."""
    solids: list[manifold3d.Manifold] = []
    z_mid = z_top - top_bevel

    if z_mid > z_bottom:
        cs = shapely_to_cross_section(poly)
        if cs is not None:
            solids.append(cs.extrude(z_mid - z_bottom + 0.005).translate([0.0, 0.0, z_bottom]))

    if top_bevel > 1e-4:
        for i in range(bevel_steps):
            t0 = i / bevel_steps
            t1 = (i + 1) / bevel_steps
            z0 = z_mid + top_bevel * t0
            z1 = z_mid + top_bevel * t1
            # Rounded quarter-circle bevel profile (feels like pressed wax!)
            tm = (t0 + t1) * 0.5
            inset = top_bevel * (1.0 - math.sqrt(max(0.0, 1.0 - tm * tm)))
            p = poly.buffer(-inset, join_style=1).buffer(0)
            cs = shapely_to_cross_section(p)
            if cs is not None:
                solids.append(cs.extrude(z1 - z0 + 0.002).translate([0.0, 0.0, z0]))

    return manifold3d.Manifold.batch_boolean(solids, manifold3d.OpType.Add)


def build_seal() -> None:
    # 1. Smooth pillowy organic melted-wax body
    wax_body = build_organic_wax_body(n_theta=240)

    # 2. Subtle thin inner stamped circular ring
    ring_2d = Point(0.0, 0.0).buffer(RING_OUTER_R, resolution=96).difference(
        Point(0.0, 0.0).buffer(RING_INNER_R, resolution=96)
    )
    ring_solid = extrude_soft_emboss(
        ring_2d,
        z_bottom=DISH_FLOOR_Z - 0.20,
        z_top=RING_TOP_Z,
        top_bevel=RING_BEVEL_H,
        bevel_steps=5,
    )

    # 3. Exact company 'e' logo with soft wax-stamped relief
    logo_2d = extract_logo_polygon(INPUT_STL, slice_z=1.0)
    logo_solid = extrude_soft_emboss(
        logo_2d,
        z_bottom=DISH_FLOOR_Z - 0.20,
        z_top=LOGO_TOP_Z,
        top_bevel=LOGO_BEVEL_H,
        bevel_steps=5,
    )

    # Union into a single clean watertight solid
    unified_mf = wax_body + ring_solid + logo_solid
    unified_mesh = manifold_to_trimesh(unified_mf)

    min_z = float(unified_mesh.bounds[0][2])
    if abs(min_z) > 1e-6:
        unified_mesh.apply_translation([0.0, 0.0, -min_z])

    OUT_STL.parent.mkdir(parents=True, exist_ok=True)
    unified_mesh.export(str(OUT_STL))
    write_colored_3mf([("Company_Seal_White", COLOR_WHITE_HEX, unified_mesh)], OUT_3MF)

    print(f"Exported single-color White STL: {OUT_STL}")
    print(f"Exported single-color White 3MF: {OUT_3MF}")
    print(f"Dimensions (XYZ mm):             {unified_mesh.extents.round(2).tolist()}")
    print(f"Watertight:                      {unified_mesh.is_watertight}")


if __name__ == "__main__":
    build_seal()
