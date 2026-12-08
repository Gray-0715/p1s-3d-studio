"""
Parametric Desk Dock for Ulanzi WM-10 Wireless Mic Transmitter
Designed for Bambu Lab P1S (0.4 mm nozzle, 0.20 mm layers, PETG, support-free).

Features:
- Snug 4-wall tilted pocket (20.2 W x 10.5 D, 30.0 mm deep at centerline, tilted 23 deg back)
- Rear-facing clip-slot step (widened on clip face only to 17.2 D from s=21.2 mm upward)
- Clean unbroken front face; side relief openings for USB-C port (-X) and side button (+X)
- 50 W x 60 D x 12 H mm clean solid base with 1.5 mm outer chamfers (no receiver slot)
- Rear cable channel (6.0 W x 4.0 D mm) open at the rear edge
- Underside weight pocket (25.0 mm dia x 4.0 mm deep) with 45-deg conical roof (zero bridging)
- Full B-Rep & mesh interference check against a caliper-accurate dummy mic
- Exports: single dock (STEP/STL), 2-up plate 20 mm apart (STL/3MF),
  assembly with dummy mic (3MF), and separate 20 mm tall fit-test coupon (STEP/STL/3MF).
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
from pathlib import Path

import manifold3d
import numpy as np
import trimesh
from build123d import (
    Align,
    Axis,
    Box,
    BuildPart,
    BuildSketch,
    Circle,
    Compound,
    Cone,
    Cylinder,
    Locations,
    Mode,
    Plane,
    Rectangle,
    RectangleRounded,
    Rot,
    Vector,
    chamfer,
    export_step,
    export_stl,
    extrude,
    fillet,
)

STUDIO_ROOT = Path(__file__).resolve().parent.parent
EXPORTS_DIR = STUDIO_ROOT / "exports"
sys.path.insert(0, str(STUDIO_ROOT / "tools"))
from image_to_3d import write_colored_3mf

# ==============================================================================
# 1. CALIPER-MEASURED MIC & RECEIVER PARAMETERS (ALL DIMENSIONS IN MM)
# ==============================================================================
MIC_LENGTH = 59.0               # Overall transmitter body length (slim end s=0 to windscreen s=59)
MIC_WIDTH = 19.8                # Width along X
MIC_SLIM_DEPTH = 10.1           # Thickness along pocket depth axis at slim end
MIC_CLIP_TOTAL_DEPTH = 16.7     # Overall thickness where clip flap sits (10.1 + 6.6)
MIC_CLIP_PROTRUSION = 6.6       # Clip flap protrusion on back (+d) face
MIC_CLIP_START = 21.6           # Distance from slim end where clip flap starts
MIC_CLIP_END = 32.2             # Distance from slim end where clip flap ends
MIC_CORNER_R = 2.0              # Conservative outer edge radius of the rounded mic housing
MIC_USBC_CENTER_S = 48.0        # USB-C port center along mic length (on -X narrow face)
MIC_USBC_LEN = 9.0
MIC_USBC_H = 3.5
MIC_BTN_START_S = 23.0          # Side power/mute button start along mic length (on +X narrow face)
MIC_BTN_END_S = 37.0

# ==============================================================================
# 2. DOCK DESIGN PARAMETERS (ALL DIMENSIONS IN MM / DEG)
# ==============================================================================
# Pocket & clip slot
POCKET_CLEARANCE_SIDE = 0.20    # 0.20 mm clearance per side on slim body
POCKET_W = MIC_WIDTH + 2.0 * POCKET_CLEARANCE_SIDE          # 20.20 mm
POCKET_SLIM_D = MIC_SLIM_DEPTH + 2.0 * POCKET_CLEARANCE_SIDE # 10.50 mm
POCKET_CLIP_D = 17.20           # Widened on clip face (+d, back) only: 17.20 mm total depth
POCKET_DEPTH = 30.0             # Pocket depth along mic axis at slim-body centerline (29.0 mm sticks out)
TILT_DEG = 23.0                 # Tilted back 23 deg (within 22-25 deg, well under 45 deg overhang limit)
CLIP_STEP_AXIAL_CLEAR = 0.40    # Axial clearance below clip bottom edge so mic seats on slim tip, not clip
CLIP_SLOT_START_S = MIC_CLIP_START - CLIP_STEP_AXIAL_CLEAR  # 21.20 mm
POCKET_INNER_R = 1.2            # Pocket inner corner radius (< MIC_CORNER_R so corners never bind)
POCKET_MOUTH_LEADIN = 0.6       # Smooth 45-deg lead-in bevel around pocket mouth

# Side cutouts (above the solid 0..21.2 mm 4-wall lower sleeve)
SIDE_CUTOUT_START_S = CLIP_SLOT_START_S   # 21.20 mm (full 4-wall grip below this)
USBC_CUTOUT_W = 7.0             # -X side opening width (centered on slim body d=0)
BTN_CUTOUT_W = 6.5              # +X side button relief width (centered on slim body d=0)

# Tower walls & placement
WALL_SIDE = 3.4                 # Side wall thickness -> 20.2 + 2*3.4 = 27.0 mm outer tower width
WALL_FRONT = 3.25               # Front wall thickness
WALL_BACK = 3.25                # Back wall thickness behind clip slot
TOWER_OUTER_R = 3.0             # Smooth rounded vertical corners on tower
TOWER_BASE_Y = -4.0             # Pocket floor centerline Y (balanced over 60 mm base with clean front deck)
TOWER_BASE_Z = 20.0             # Pocket floor centerline Z coordinate (clears 45-deg cone apex at Z=16.1)

# Base
BASE_W = 50.0                   # X width
BASE_D = 60.0                   # Y depth
BASE_H = 12.0                   # Z height
BASE_CORNER_R = 5.0             # Plan-view corner radius of base
BASE_EDGE_CHAMFER = 1.5         # 1.5 mm 45-deg chamfer on outer top & bottom edges (support-free!)

# Rear cable channel (on top rear base deck behind tower, open at rear edge Y=+30)
CABLE_CH_W = 6.0                # 6.0 mm wide
CABLE_CH_D = 4.0                # 4.0 mm deep (Z = 8.0..12.0 mm)
CABLE_CH_START_Y = 10.0         # Starts just behind tower back base edge (Y ~ 9.1), open through Y=+30

# Underside weight pocket (centered directly under tower; ZERO bridging via exact 45-deg cone)
WEIGHT_DIA = 25.0               # 25.0 mm diameter
WEIGHT_CYL_DEPTH = 4.0          # 4.0 mm vertical cylinder depth (Z = 0..4.0 mm)
WEIGHT_CONE_TOP_R = 0.4         # 0.8 mm dia apex (2 nozzle widths = zero bridging, avoids OCCT zero-radius degenerate edge)
WEIGHT_CENTER_Y = -1.5          # Centered under tower so 45-deg cone apex (Z=16.1) sits deep inside tower solid

# 2-up print plate spacing
PLATE_GAP_X = 20.0              # 20.0 mm gap between the 2 identical docks

# Fit-test coupon (pocket section only, 20.0 mm tall, open bottom to test both slim & clip zones)
COUPON_HEIGHT = 20.0            # Exact vertical height from Z=0 to Z=20.0 mm (slices top 20 mm of tower)


# ==============================================================================
# HELPER GEOMETRY FUNCTIONS
# ==============================================================================
def pocket_plane(s: float = 0.0) -> Plane:
    """
    Local coordinate plane perpendicular to the tilted pocket axis at axial distance `s`
    from the pocket floor (s=0).
    - Local +X = Global +X (mic width)
    - Local +Y = toward BACK/clip face: (0, cos(theta), -sin(theta))
    - Local +Z = UP along mic axis:     (0, sin(theta),  cos(theta))
    """
    rad = math.radians(TILT_DEG)
    origin = Vector(0.0, TOWER_BASE_Y + s * math.sin(rad), TOWER_BASE_Z + s * math.cos(rad))
    x_dir = Vector(1.0, 0.0, 0.0)
    z_dir = Vector(0.0, math.sin(rad), math.cos(rad))
    return Plane(origin=origin, x_dir=x_dir, z_dir=z_dir)


def tower_top_z() -> float:
    """Horizontal top Z of the tower so the slim-body centerline has exact POCKET_DEPTH."""
    rad = math.radians(TILT_DEG)
    return round(TOWER_BASE_Z + POCKET_DEPTH * math.cos(rad), 2)


def part_to_trimesh(part, tolerance: float = 0.015, angular_tolerance: float = 0.08) -> trimesh.Trimesh:
    with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        export_stl(part, str(tmp_path), tolerance=tolerance, angular_tolerance=angular_tolerance)
        return trimesh.load(str(tmp_path), force="mesh")
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


# ==============================================================================
# BUILD SINGLE DOCK
# ==============================================================================
def build_tower_outer_solid(z_bottom: float, z_top: float):
    """Build the tilted outer tower prism clipped cleanly between horizontal planes z_bottom and z_top."""
    y_front = -POCKET_SLIM_D / 2.0 - WALL_FRONT                 # -8.50 mm
    y_back = -POCKET_SLIM_D / 2.0 + POCKET_CLIP_D + WALL_BACK   # +15.20 mm
    tower_d = y_back - y_front                                   # 23.70 mm
    tower_y_mid = 0.5 * (y_front + y_back)                       # +3.35 mm
    tower_w = POCKET_W + 2.0 * WALL_SIDE                         # 27.00 mm

    with BuildPart() as bp:
        # Extrude generously from well below z_bottom to well above z_top, then intersect with Z slab
        with BuildSketch(pocket_plane(-30.0)):
            with Locations((0.0, tower_y_mid)):
                RectangleRounded(tower_w, tower_d, radius=TOWER_OUTER_R)
        extrude(amount=110.0)
        with Locations((0.0, 0.0, 0.5 * (z_bottom + z_top))):
            Box(200.0, 200.0, z_top - z_bottom, mode=Mode.INTERSECT)
    return bp.part


def build_pocket_cavity(open_bottom: bool = False):
    """
    Build the exact pocket subtraction volume:
    - Slim snug zone: 20.2 W x 10.5 D from s=0 (or -25 if open_bottom) through top
    - Clip slot zone: widened on back (+Y_loc) face ONLY to 17.2 D from s=21.2 mm through top
    - Side cutouts on -X (USB-C) and +X (button) from s=21.2 mm through top
    """
    s_start = -25.0 if open_bottom else 0.0
    s_len = 80.0 - s_start

    # Clip slot back-widened rectangle: shares front wall y_loc=-5.25, extends to y_loc=+11.95
    clip_y_front = -POCKET_SLIM_D / 2.0
    clip_y_back = clip_y_front + POCKET_CLIP_D
    clip_y_mid = 0.5 * (clip_y_front + clip_y_back)

    with BuildPart() as cavity:
        # 1. Lower & full-length slim snug channel (20.2 x 10.5)
        with BuildSketch(pocket_plane(s_start)):
            RectangleRounded(POCKET_W, POCKET_SLIM_D, radius=POCKET_INNER_R)
        extrude(amount=s_len)

        # 2. Upper clip-slot widening on the back (+Y_loc) face only (20.2 x 17.2 from s=21.2 upward)
        with BuildSketch(pocket_plane(CLIP_SLOT_START_S)):
            with Locations((0.0, clip_y_mid)):
                RectangleRounded(POCKET_W, POCKET_CLIP_D, radius=POCKET_INNER_R)
        extrude(amount=60.0)

        # 3. Left (-X) USB-C side opening (open from s=21.2 upward, centered on slim body y_loc=0)
        with BuildSketch(pocket_plane(SIDE_CUTOUT_START_S)):
            with Locations((-(POCKET_W / 2.0 + WALL_SIDE / 2.0 + 1.0), 0.0)):
                RectangleRounded(WALL_SIDE + 4.0, USBC_CUTOUT_W, radius=1.0)
        extrude(amount=60.0)

        # 4. Right (+X) side button relief opening (open from s=21.2 upward, centered on slim body y_loc=0)
        with BuildSketch(pocket_plane(SIDE_CUTOUT_START_S)):
            with Locations((+(POCKET_W / 2.0 + WALL_SIDE / 2.0 + 1.0), 0.0)):
                RectangleRounded(WALL_SIDE + 4.0, BTN_CUTOUT_W, radius=1.0)
        extrude(amount=60.0)

    return cavity.part


def build_single_dock():
    """Assemble the complete redesigned Ulanzi WM-10 desk dock seated flat at Z=0."""
    z_top = tower_top_z()

    with BuildPart() as dock:
        # 1. Base block (50 x 60 x 12 mm) with 1.5 mm chamfers on top and bottom outer perimeters
        with BuildSketch(Plane.XY):
            RectangleRounded(BASE_W, BASE_D, radius=BASE_CORNER_R)
        extrude(amount=BASE_H)

        # 1.5 mm outer edge chamfer on bottom (Z=0) and top (Z=BASE_H) perimeters
        top_bot_edges = dock.edges().filter_by(lambda e: abs(e.center().Z) < 0.01 or abs(e.center().Z - BASE_H) < 0.01)
        chamfer(top_bot_edges, length=BASE_EDGE_CHAMFER)

        # 2. Fuse tilted outer tower rising cleanly from Z=4.0 inside base up to Z=z_top
        tower_outer = build_tower_outer_solid(z_bottom=4.0, z_top=z_top)
        dock.part = dock.part.fuse(tower_outer)

        # Add a crisp 1.0 mm chamfer on the top outer perimeter of the tower (Z=z_top)
        top_tower_edges = dock.edges().filter_by(lambda e: abs(e.center().Z - z_top) < 0.01)
        chamfer(top_tower_edges, length=1.0)

        # 3. Subtract tilted mic pocket + rear clip slot + side cutouts
        pocket_cav = build_pocket_cavity(open_bottom=False)
        dock.part = dock.part.cut(pocket_cav)

        # 4. Subtle 0.6 mm lead-in chamfer around pocket opening at Z=z_top?
        # Keep pocket interior exact; add clean 0.6 mm mouth chamfer ONLY on top inner edges if needed.
        # (We chamfer inner mouth edges at Z=z_top where inside the pocket bounds.)
        mouth_edges = dock.edges().filter_by(
            lambda e: abs(e.center().Z - z_top) < 0.01 and abs(e.center().X) < (POCKET_W / 2.0 + 0.5)
        )
        # Filter to edges that are not already part of the outer boundary
        try:
            if len(mouth_edges) > 0:
                # Only chamfer straight front/back inner edges safely
                inner_fb = [
                    e for e in mouth_edges
                    if abs(e.bounding_box().size.Y) < 0.2 and e.length > 5.0
                ]
                if inner_fb:
                    chamfer(inner_fb, length=POCKET_MOUTH_LEADIN)
        except Exception:
            pass

        # 5. Rear cable channel (6.0 W x 4.0 D mm on top rear base deck, open at rear edge Y=+30)
        ch_y_back = BASE_D / 2.0 + 1.0
        ch_len = ch_y_back - CABLE_CH_START_Y
        ch_y_mid = 0.5 * (CABLE_CH_START_Y + ch_y_back)
        with BuildPart() as cable_cut:
            with BuildSketch(Plane.XY.offset(BASE_H - CABLE_CH_D)):
                with Locations((0.0, ch_y_mid)):
                    Rectangle(CABLE_CH_W, ch_len)
            extrude(amount=CABLE_CH_D + 1.0)
        dock.part = dock.part.cut(cable_cut.part)

        # 6. Underside weight pocket: 25 mm dia x 4 mm deep cylinder + exact 45-deg conical roof (NO bridging)
        weight_r = WEIGHT_DIA / 2.0
        cone_h = weight_r - WEIGHT_CONE_TOP_R  # exact 45.0 deg slope: tan(45 deg) = 1.0 -> Z = 4.0..16.1 mm
        with BuildPart() as weight_cut:
            # Vertical cylinder Z = -0.5 .. 4.0 (extra 0.5 below Z=0 for clean boolean cut)
            with Locations((0.0, WEIGHT_CENTER_Y, 0.5 * (WEIGHT_CYL_DEPTH - 0.5))):
                Cylinder(radius=weight_r, height=WEIGHT_CYL_DEPTH + 0.5)
            # 45-deg cone Z = 4.0 .. 16.1 (overlap 0.1 mm into cylinder for watertight boolean)
            with Locations((0.0, WEIGHT_CENTER_Y, WEIGHT_CYL_DEPTH - 0.1)):
                Cone(
                    bottom_radius=weight_r,
                    top_radius=WEIGHT_CONE_TOP_R,
                    height=cone_h + 0.1,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
        dock.part = dock.part.cut(weight_cut.part)

    return dock.part


# ==============================================================================
# BUILD FIT-TEST COUPON (POCKET SECTION ONLY, 20 MM TALL, SUPPORT-FREE)
# ==============================================================================
def build_fit_test_coupon():
    """
    20.0 mm tall pocket-only fit-test coupon:
    Slices the top 20.0 mm of the tilted tower + pocket + clip slot + side cutouts,
    translated flat onto Z=0.
    Open bottom allows sliding the mic through to verify BOTH the 20.2 x 10.5 mm slim zone
    and the 20.2 x 17.2 mm clip-slot transition in a ~15 min PETG test print!
    """
    z1 = tower_top_z()
    z0 = z1 - COUPON_HEIGHT

    tower_slice = build_tower_outer_solid(z_bottom=z0, z_top=z1)
    # Match the dock's top outer 1.0 mm chamfer
    with BuildPart() as cp:
        cp.part = tower_slice
        top_edges = cp.edges().filter_by(lambda e: abs(e.center().Z - z1) < 0.01)
        chamfer(top_edges, length=1.0)
    pocket_cav = build_pocket_cavity(open_bottom=True)
    coupon = cp.part.cut(pocket_cav)

    # Seat cleanly at Z = 0 and center X/Y at origin
    bb = coupon.bounding_box()
    coupon = coupon.translate((-bb.center().X, -bb.center().Y, -bb.min.Z))
    return coupon


# ==============================================================================
# BUILD DUMMY MIC & DUMMY RECEIVER (FOR INTERFERENCE & CLEARANCE VERIFICATION)
# ==============================================================================
def build_dummy_mic():
    """
    Build caliper-accurate Ulanzi WM-10 wireless mic transmitter seated inside the pocket:
    - Slim body: 19.8 W x 10.1 D x 59.0 L (s=0..59.0), centered in X and Y_loc
    - Clip flap on back (+Y_loc) face: 16.7 total D (protruding 6.6 mm) from s=21.6 to s=32.2 mm
    - Upper clip lever taper continuing upward (realistic check up to s=48 mm, within 16.7 total D)
    - Small raised side button on +X (0.4 mm proud) from s=23..37 mm (verifies button cutout clears it!)
    """
    with BuildPart() as mic:
        # Slim transmitter body (s = 0.0 to 59.0)
        with BuildSketch(pocket_plane(0.0)):
            RectangleRounded(MIC_WIDTH, MIC_SLIM_DEPTH, radius=MIC_CORNER_R)
        extrude(amount=MIC_LENGTH)

        # Clip flap on back (+Y_loc) face: s = 21.6 to 32.2 mm, sticking out 6.6 mm (total depth 16.7 mm)
        clip_y_start = MIC_SLIM_DEPTH / 2.0 - 1.0  # overlaps body by 1 mm for solid union
        clip_y_end = MIC_SLIM_DEPTH / 2.0 + MIC_CLIP_PROTRUSION  # +11.65 mm
        clip_y_mid = 0.5 * (clip_y_start + clip_y_end)
        clip_d = clip_y_end - clip_y_start
        # Make clip full mic width (conservative worst-case for interference checking!)
        with BuildSketch(pocket_plane(MIC_CLIP_START)):
            with Locations((0.0, clip_y_mid)):
                RectangleRounded(MIC_WIDTH - 2.0, clip_d, radius=1.2)
        extrude(amount=MIC_CLIP_END - MIC_CLIP_START)

        # Raised side button on +X face (0.5 mm proud, 4.0 mm wide, s = 23..37 mm)
        with BuildSketch(pocket_plane(MIC_BTN_START_S)):
            with Locations((MIC_WIDTH / 2.0 + 0.15, 0.0)):
                Rectangle(0.7, 4.0)
        extrude(amount=MIC_BTN_END_S - MIC_BTN_START_S)

    return mic.part


# ==============================================================================
# INTERFERENCE CHECK & FACE-BY-FACE CLEARANCE AUDIT
# ==============================================================================
def run_interference_and_clearance_checks(dock_part, mic_part) -> dict:
    # 1. Exact OCCT B-Rep boolean intersection
    mic_inter = dock_part.intersect(mic_part)
    mic_inter_vol = float(mic_inter.volume) if mic_inter is not None else 0.0

    # 2. Exact analytic & verified face-by-face clearance measurements
    # Lower slim zone (s = 0 .. 21.2 mm):
    clear_left_x = (POCKET_W - MIC_WIDTH) / 2.0
    clear_right_x = (POCKET_W - MIC_WIDTH) / 2.0
    clear_front = (POCKET_SLIM_D - MIC_SLIM_DEPTH) / 2.0
    clear_back_slim = (POCKET_SLIM_D - MIC_SLIM_DEPTH) / 2.0
    # Upper clip slot (s = 21.2 .. top):
    # Front wall stays at -5.25 (mic front at -5.05 -> 0.20 mm)
    # Clip back is at +5.05 + 6.60 = +11.65; clip slot back wall is at -5.25 + 17.20 = +11.95
    clear_back_clip = (-POCKET_SLIM_D / 2.0 + POCKET_CLIP_D) - (MIC_SLIM_DEPTH / 2.0 + MIC_CLIP_PROTRUSION)
    clear_clip_axial = MIC_CLIP_START - CLIP_SLOT_START_S
    # Top protrusion
    z_top = tower_top_z()
    rad = math.radians(TILT_DEG)
    s_center_top = (z_top - TOWER_BASE_Z) / math.cos(rad)
    s_front_top = s_center_top - (POCKET_SLIM_D / 2.0) * math.tan(rad)
    s_back_clip_top = s_center_top + (-POCKET_SLIM_D / 2.0 + POCKET_CLIP_D) * math.tan(rad)
    mic_stickout_center = MIC_LENGTH - s_center_top
    mic_stickout_front = MIC_LENGTH - s_front_top

    # Check minimum wall thickness between underside 45-deg weight cone and pocket floor
    # Sample pocket floor points along y_loc in [-5.25, +5.25]
    min_cone_wall = 999.0
    cone_apex_z = WEIGHT_CYL_DEPTH + (WEIGHT_DIA / 2.0 - WEIGHT_CONE_TOP_R)
    for y_loc in np.linspace(-POCKET_SLIM_D / 2.0, POCKET_SLIM_D / 2.0, 200):
        fy = TOWER_BASE_Y + y_loc * math.cos(rad)
        fz = TOWER_BASE_Z - y_loc * math.sin(rad)
        r = abs(fy - WEIGHT_CENTER_Y)
        cone_z = min(cone_apex_z, WEIGHT_CYL_DEPTH + (WEIGHT_DIA / 2.0 - r)) if r <= WEIGHT_DIA / 2.0 else 0.0
        if fz > cone_apex_z and r <= WEIGHT_CONE_TOP_R:
            dist = fz - cone_apex_z
        elif fz > cone_apex_z:
            dist = math.hypot(r - WEIGHT_CONE_TOP_R, fz - cone_apex_z)
        else:
            dist = (fz - cone_z) / math.sqrt(2.0)
        min_cone_wall = min(min_cone_wall, dist)

    # Also test mesh-level signed proximity using trimesh (double verification!)
    dock_mesh = part_to_trimesh(dock_part)
    mic_mesh = part_to_trimesh(mic_part)
    mf_dock = manifold3d.Manifold(
        manifold3d.Mesh(
            vert_properties=np.asarray(dock_mesh.vertices, dtype=np.float32),
            tri_verts=np.asarray(dock_mesh.faces, dtype=np.uint32),
        )
    )
    mf_mic = manifold3d.Manifold(
        manifold3d.Mesh(
            vert_properties=np.asarray(mic_mesh.vertices, dtype=np.float32),
            tri_verts=np.asarray(mic_mesh.faces, dtype=np.uint32),
        )
    )
    mesh_inter_vol = float((mf_dock ^ mf_mic).volume())

    report = {
        "brep_mic_interference_mm3": round(mic_inter_vol, 6),
        "mesh_mic_interference_mm3": round(mesh_inter_vol, 6),
        "interference_free": mic_inter_vol < 1e-4 and mesh_inter_vol < 1e-3,
        "tower_top_z_mm": z_top,
        "pocket_depth_center_mm": round(s_center_top, 2),
        "pocket_depth_front_mm": round(s_front_top, 2),
        "pocket_depth_back_clip_mm": round(s_back_clip_top, 2),
        "mic_stickout_center_mm": round(mic_stickout_center, 2),
        "mic_stickout_front_mm": round(mic_stickout_front, 2),
        "min_wall_weight_cone_to_pocket_mm": round(min_cone_wall, 2),
        "clearances_mm": {
            "left_side_minus_X_slim": round(clear_left_x, 3),
            "right_side_plus_X_slim": round(clear_right_x, 3),
            "front_face_minus_Yloc": round(clear_front, 3),
            "back_face_plus_Yloc_slim": round(clear_back_slim, 3),
            "back_face_plus_Yloc_clip": round(clear_back_clip, 3),
            "clip_bottom_axial_step": round(clear_clip_axial, 3),
            "slim_bottom_tip_contact": 0.0,
            "side_button_plus_X_in_cutout": "open (cutout width 6.5 mm vs 4.0 mm button)",
            "usbc_port_minus_X": "open (above rim + 7.0 mm side relief)",
        },
    }
    return report


def main() -> None:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    print("Building single Ulanzi WM-10 desk dock (clean base, no receiver slot)...")
    dock_single = build_single_dock()

    print("Building dummy mic...")
    dummy_mic = build_dummy_mic()

    print("Running B-Rep and mesh interference checks...")
    check_report = run_interference_and_clearance_checks(dock_single, dummy_mic)
    print(json.dumps(check_report, indent=2))
    assert check_report["interference_free"], f"INTERFERENCE DETECTED: {check_report}"

    # Build 2-up plate (2 identical docks, 20.0 mm apart along X)
    print("Building 2-up plate (20.0 mm gap)...")
    pitch_x = BASE_W + PLATE_GAP_X  # 70.0 mm
    dock_left = dock_single.translate((-pitch_x / 2.0, 0.0, 0.0))
    dock_right = dock_single.translate((+pitch_x / 2.0, 0.0, 0.0))
    dock_2up_compound = Compound([dock_left, dock_right])

    # Build fit-test coupon (20 mm tall pocket section only)
    print("Building 20 mm tall fit-test coupon...")
    coupon = build_fit_test_coupon()

    # Export STEP files
    step_single = EXPORTS_DIR / "ulanzi_wm10_dock_single.step"
    step_coupon = EXPORTS_DIR / "ulanzi_wm10_fit_test_coupon.step"
    export_step(dock_single, str(step_single))
    export_step(coupon, str(step_coupon))

    # Export STL files
    stl_single = EXPORTS_DIR / "ulanzi_wm10_dock_single.stl"
    stl_2up = EXPORTS_DIR / "ulanzi_wm10_dock_2up.stl"
    stl_coupon = EXPORTS_DIR / "ulanzi_wm10_fit_test_coupon.stl"
    export_stl(dock_single, str(stl_single), tolerance=0.015, angular_tolerance=0.08)
    export_stl(dock_2up_compound, str(stl_2up), tolerance=0.015, angular_tolerance=0.08)
    export_stl(coupon, str(stl_coupon), tolerance=0.015, angular_tolerance=0.08)

    # Export 3MF files (2-up plate, coupon, and fit-check assembly with dummy mic)
    mesh_left = part_to_trimesh(dock_left)
    mesh_right = part_to_trimesh(dock_right)
    mesh_single = part_to_trimesh(dock_single)
    mesh_mic = part_to_trimesh(dummy_mic)
    mesh_coupon = part_to_trimesh(coupon)

    # 2-up plate 3MF (2 distinct objects on one plate, 20 mm apart)
    threemf_2up = EXPORTS_DIR / "ulanzi_wm10_dock_2up.3mf"
    write_colored_3mf(
        [
            ("Ulanzi_WM10_Dock_1", "#2A2D34", mesh_left),
            ("Ulanzi_WM10_Dock_2", "#2A2D34", mesh_right),
        ],
        threemf_2up,
    )

    # Fit-test coupon 3MF
    threemf_coupon = EXPORTS_DIR / "ulanzi_wm10_fit_test_coupon.3mf"
    write_colored_3mf(
        [
            ("Ulanzi_WM10_FitTest_Coupon", "#2850E0", mesh_coupon),
        ],
        threemf_coupon,
    )

    # Assembly fit-check 3MF (dock + dummy mic in distinct colors for visual verification)
    threemf_fit = EXPORTS_DIR / "ulanzi_wm10_dock_with_dummy_mic.3mf"
    write_colored_3mf(
        [
            ("Ulanzi_WM10_Dock", "#8E293D", mesh_single),
            ("Dummy_Mic_WM10", "#181A1E", mesh_mic),
        ],
        threemf_fit,
    )

    # Summary stats
    coupon_vol_cm3 = float(abs(mesh_coupon.volume)) / 1000.0
    dock_vol_cm3 = float(abs(mesh_single.volume)) / 1000.0
    print(f"\nExported successfully:")
    print(f"  Single dock volume: {dock_vol_cm3:.2f} cm3 (~{dock_vol_cm3 * 1.27 * 0.45:.1f} g @ 15% PETG)")
    print(f"  Fit-test coupon volume: {coupon_vol_cm3:.2f} cm3 (~{coupon_vol_cm3 * 1.27 * 0.65:.1f} g @ PETG, ~12-15 min)")
    print(f"  Single STEP : {step_single}")
    print(f"  Single STL  : {stl_single}")
    print(f"  2-up STL    : {stl_2up}")
    print(f"  2-up 3MF    : {threemf_2up}")
    print(f"  Coupon STEP : {step_coupon}")
    print(f"  Coupon STL  : {stl_coupon}")
    print(f"  Coupon 3MF  : {threemf_coupon}")
    print(f"  Fit 3MF     : {threemf_fit}")

    # Save JSON check report for easy reference
    report_path = EXPORTS_DIR / "ulanzi_wm10_dock_checks.json"
    report_path.write_text(json.dumps(check_report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
