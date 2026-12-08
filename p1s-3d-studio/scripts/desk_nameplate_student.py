"""
Parametric Personalised Student Desk Nameplate — Bambu Lab P1S Combo (0.4 mm Nozzle, 2-Color AMS)

Design highlights:
- 2-part low-waste AMS architecture:
    1) Faceplate (150 x 42 x 5.2 mm) printed FLAT face-up on Z=0:
       - Base body (Z = 0.0..4.0 mm): Colour 1 (e.g., AMS Slot 2 Black PLA #161616)
       - Raised accent border + bold student name (Z = 4.0..5.2 mm): Colour 2 (e.g., AMS Slot 3 Royal Blue #2850E0)
       - Zero overlapping coplanar volume between Colour 1 and Colour 2; touching cleanly at Z=4.0 mm.
       - Print "By object" in Bambu Studio = 1 single AMS colour swap (~0.5 g waste);
         even batched 4-per-plate "By layer" = only 6 raised layers (~1.2 mm) of Colour 2!
    2) Angled Desk Stand (112 x 32 x 12 mm) printed FLAT on Z=0 in Colour 1:
       - 75 deg display angle (15 deg backward recline — only 15 deg overhang, zero supports needed).
       - 4.30 mm slot width for 4.00 mm faceplate (+0.30 mm snug press-fit clearance per P1S spec).
       - Ships completely flat inside a padded polymailer for cheap, breakage-free Malaysian delivery.

Quick usage to generate a new buyer's custom order:
    python desk_nameplate_student.py --name "AISYAH" --base-color "#161616" --accent-color "#2850E0"
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import trimesh
from build123d import (
    Align,
    Axis,
    Box,
    BuildLine,
    BuildPart,
    BuildSketch,
    FontStyle,
    Locations,
    Mode,
    Plane,
    Polyline,
    RectangleRounded,
    Text,
    chamfer,
    export_step,
    export_stl,
    extrude,
    make_face,
)

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT / "tools"))
from image_to_3d import write_colored_3mf

# ==============================================================================
# LOCKED PRODUCT CONSTANTS (1 Font, 1 Size, 2 Colours — Fast Order Fulfilment)
# ==============================================================================
FONT_PATH = r"C:\Windows\Fonts\arialbd.ttf"  # Arial Bold — thick, crisp >= 2 mm strokes for 0.4 mm nozzle
MAX_CHARS = 10

# Faceplate (mm)
PLATE_W = 150.0
PLATE_H = 42.0
PLATE_T = 4.0
PLATE_CORNER_R = 4.5
PLATE_BOTTOM_CHAMFER = 0.4   # Anti-elephant's-foot chamfer for smooth slot insertion
RAISE_H = 1.2                # 6 layers @ 0.20 mm = 100% opaque Colour 2 over Black base

# Visible face zone above the 8 mm stand insertion depth (y in [-13.0, +21.0])
VISIBLE_CENTER_Y = 4.2
FRAME_OUTER_W = 142.0
FRAME_OUTER_H = 27.6
FRAME_STROKE = 1.8           # >= 4 nozzle widths (0.4 mm nozzle)
FRAME_CORNER_R = 3.0
TEXT_MAX_W = 124.0
TEXT_MAX_H = 16.5
TEXT_BASE_SIZE = 21.5

# Angled Desk Stand (mm)
STAND_W = 112.0
STAND_D = 32.0
STAND_H = 12.0
STAND_CORNER_R = 4.0
TILT_DEG = 15.0              # 75 deg viewing angle from desk (15 deg overhang -> zero supports)
SLOT_CLEARANCE = 0.30        # +0.30 mm total (+0.15 mm/side) snug P1S press-fit
SLOT_FLOOR_Z = 4.2           # Solid 4.2 mm bottom under the slot
SLOT_FLOOR_Y = -4.2          # Centers tilted faceplate over the 32 mm footprint
STAND_TOP_CHAMFER = 1.2
STAND_BOTTOM_CHAMFER = 0.4

# Print-plate layout spacing (mm)
PLATE_GAP_Y = 16.0


def part_to_trimesh(b123d_part, tolerance: float = 0.02, angular_tolerance: float = 0.1) -> trimesh.Trimesh:
    """Export a build123d Part via high-precision STL into a clean trimesh.Trimesh."""
    with tempfile.NamedTemporaryFile(suffix=".stl", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        export_stl(b123d_part, str(tmp_path), tolerance=tolerance, angular_tolerance=angular_tolerance)
        mesh = trimesh.load(str(tmp_path), force="mesh")
        return mesh
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def sanitize_name(raw_name: str) -> str:
    cleaned = " ".join(raw_name.strip().upper().split())
    if not cleaned:
        raise ValueError("Name cannot be empty.")
    if len(cleaned) > MAX_CHARS:
        raise ValueError(f"Name '{cleaned}' has {len(cleaned)} chars; max allowed is {MAX_CHARS}.")
    return cleaned


def build_faceplate_base():
    """Part 1A: Colour 1 flat faceplate base (Z = 0.0 to PLATE_T)."""
    with BuildPart() as bp:
        with BuildSketch(Plane.XY):
            RectangleRounded(PLATE_W, PLATE_H, PLATE_CORNER_R)
        extrude(amount=PLATE_T)
        # Subtle anti-elephant's-foot chamfer on bottom perimeter only (no bottom fillet)
        bottom_edges = bp.edges().filter_by(lambda e: abs(e.center().Z) < 0.05)
        chamfer(bottom_edges, length=PLATE_BOTTOM_CHAMFER)
    return bp.part


def build_faceplate_accent(name_text: str):
    """Part 1B: Colour 2 raised frame + auto-fitted bold name text (Z = PLATE_T to PLATE_T + RAISE_H)."""
    # Step 1: Build raised perimeter accent frame strictly above Z = PLATE_T
    with BuildPart() as frame_bp:
        with BuildSketch(Plane.XY.offset(PLATE_T)):
            with Locations((0.0, VISIBLE_CENTER_Y)):
                RectangleRounded(FRAME_OUTER_W, FRAME_OUTER_H, FRAME_CORNER_R)
                RectangleRounded(
                    FRAME_OUTER_W - 2.0 * FRAME_STROKE,
                    FRAME_OUTER_H - 2.0 * FRAME_STROKE,
                    max(0.8, FRAME_CORNER_R - FRAME_STROKE * 0.7),
                    mode=Mode.SUBTRACT,
                )
        extrude(amount=RAISE_H)

    # Step 2: Measure text at base size, then auto-fit cleanly inside TEXT_MAX_W x TEXT_MAX_H
    with BuildSketch(Plane.XY) as probe_sk:
        Text(
            name_text,
            font_size=TEXT_BASE_SIZE,
            font_path=FONT_PATH,
            font_style=FontStyle.BOLD,
            align=(Align.CENTER, Align.CENTER),
        )
    bb = probe_sk.sketch.bounding_box()
    raw_w = max(bb.size.X, 1.0)
    raw_h = max(bb.size.Y, 1.0)
    scale_factor = min(1.0, TEXT_MAX_W / raw_w, TEXT_MAX_H / raw_h)
    final_font_size = round(TEXT_BASE_SIZE * scale_factor, 2)

    with BuildPart() as text_bp:
        with BuildSketch(Plane.XY.offset(PLATE_T)):
            with Locations((0.0, VISIBLE_CENTER_Y)):
                Text(
                    name_text,
                    font_size=final_font_size,
                    font_path=FONT_PATH,
                    font_style=FontStyle.BOLD,
                    align=(Align.CENTER, Align.CENTER),
                )
        extrude(amount=RAISE_H)

    accent_part = frame_bp.part + text_bp.part
    return accent_part, final_font_size


def build_angled_stand():
    """Part 2: Colour 1 angled desktop stand with 75-deg press-fit slot (Z = 0.0 to STAND_H)."""
    slot_w = PLATE_T + SLOT_CLEARANCE
    theta = math.radians(TILT_DEG)
    # Direction along tilted faceplate going upward from slot floor: (dY, dZ) = (sin(theta), cos(theta))
    # Normal to faceplate pointing backward (+Y, -Z): (cos(theta), -sin(theta))
    uy, uz = math.sin(theta), math.cos(theta)
    ny, nz = math.cos(theta), -math.sin(theta)
    half_sw = slot_w * 0.5

    # Build a generous angled cutter prism from slot floor (s = 0) up past STAND_H (s = 16 mm)
    # Include a small 0.7 mm lead-in bevel at the top opening of the slot for smooth insertion!
    p_bot_front = (SLOT_FLOOR_Y - half_sw * ny, SLOT_FLOOR_Z - half_sw * nz)
    p_bot_back = (SLOT_FLOOR_Y + half_sw * ny, SLOT_FLOOR_Z + half_sw * nz)

    s_lead = (STAND_H - 0.8 - SLOT_FLOOR_Z) / uz
    s_top = (STAND_H + 2.0 - SLOT_FLOOR_Z) / uz

    p_lead_front = (SLOT_FLOOR_Y + s_lead * uy - half_sw * ny, SLOT_FLOOR_Z + s_lead * uz - half_sw * nz)
    p_lead_back = (SLOT_FLOOR_Y + s_lead * uy + half_sw * ny, SLOT_FLOOR_Z + s_lead * uz + half_sw * nz)

    lead_flare = 0.7
    p_top_front = (
        SLOT_FLOOR_Y + s_top * uy - (half_sw + lead_flare) * ny,
        SLOT_FLOOR_Z + s_top * uz - (half_sw + lead_flare) * nz,
    )
    p_top_back = (
        SLOT_FLOOR_Y + s_top * uy + (half_sw + lead_flare) * ny,
        SLOT_FLOOR_Z + s_top * uz + (half_sw + lead_flare) * nz,
    )

    with BuildPart() as stand_bp:
        with BuildSketch(Plane.XY):
            RectangleRounded(STAND_W, STAND_D, STAND_CORNER_R)
        extrude(amount=STAND_H)

        # Crisp top & bottom perimeter chamfers (before cutting the open-ended slot)
        top_edges = stand_bp.edges().filter_by(lambda e: abs(e.center().Z - STAND_H) < 0.05)
        chamfer(top_edges, length=STAND_TOP_CHAMFER)
        bot_edges = stand_bp.edges().filter_by(lambda e: abs(e.center().Z) < 0.05)
        chamfer(bot_edges, length=STAND_BOTTOM_CHAMFER)

        # Cut the open-ended angled slot cleanly through X
        with BuildSketch(Plane.YZ):
            with BuildLine():
                Polyline(
                    p_bot_front,
                    p_lead_front,
                    p_top_front,
                    p_top_back,
                    p_lead_back,
                    p_bot_back,
                    close=True,
                )
            make_face()
        extrude(amount=STAND_W + 6.0, both=True, mode=Mode.SUBTRACT)

    return stand_bp.part


def transform_faceplate_for_assembly(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Rotate flat faceplate into the 75-deg stand slot so buyer/Mum can preview the finished desk item."""
    m = mesh.copy()
    angle_rad = math.radians(90.0 - TILT_DEG)  # +75 deg around X
    rot = trimesh.transformations.rotation_matrix(angle_rad, [1.0, 0.0, 0.0])
    m.apply_transform(rot)

    # Bottom-center of faceplate was (0, -PLATE_H/2, PLATE_T/2) before rotation
    y0, z0 = -PLATE_H * 0.5, PLATE_T * 0.5
    y_rot = y0 * math.cos(angle_rad) - z0 * math.sin(angle_rad)
    z_rot = y0 * math.sin(angle_rad) + z0 * math.cos(angle_rad)

    # Seat bottom-center cleanly at slot floor (SLOT_FLOOR_Y, SLOT_FLOOR_Z + 0.05)
    m.apply_translation([0.0, SLOT_FLOOR_Y - y_rot, (SLOT_FLOOR_Z + 0.05) - z_rot])
    return m


def main() -> int:
    parser = argparse.ArgumentParser(description="Build parametric 2-color Student Desk Nameplate for P1S.")
    parser.add_argument("--name", default="AISYAH", help="Student name (1-10 chars, uppercase)")
    parser.add_argument("--base-color", default="#161616", help="Base PLA hex color (default: AMS Slot 2 Black)")
    parser.add_argument("--accent-color", default="#2850E0", help="Text/Frame PLA hex color (default: AMS Slot 3 Royal Blue)")
    parser.add_argument("--slug", default="student_desk_nameplate", help="Output filename prefix")
    parser.add_argument(
        "--copy-to",
        default="",
        help="Optional second folder to mirror exported models",
    )
    args = parser.parse_args()

    name_text = sanitize_name(args.name)
    print(f"Building Student Desk Nameplate for name='{name_text}'...")

    plate_base_part = build_faceplate_base()
    plate_accent_part, used_font_size = build_faceplate_accent(name_text)
    stand_part = build_angled_stand()

    # Convert to high-res meshes
    plate_base_mesh = part_to_trimesh(plate_base_part)
    plate_accent_mesh = part_to_trimesh(plate_accent_part)
    stand_mesh = part_to_trimesh(stand_part)

    # ---- Layout 1: PRINT PLATE (both parts flat on Z=0, side-by-side in Y) ----
    plate_y_shift = -(STAND_D * 0.5 + PLATE_GAP_Y * 0.5)
    stand_y_shift = +(PLATE_H * 0.5 + PLATE_GAP_Y * 0.5)

    pp_base = plate_base_mesh.copy()
    pp_accent = plate_accent_mesh.copy()
    pp_stand = stand_mesh.copy()

    pp_base.apply_translation([0.0, plate_y_shift, 0.0])
    pp_accent.apply_translation([0.0, plate_y_shift, 0.0])
    pp_stand.apply_translation([0.0, stand_y_shift, 0.0])

    # ---- Layout 2: ASSEMBLED DISPLAY PREVIEW (faceplate inserted at 75 deg in stand) ----
    asm_base = transform_faceplate_for_assembly(plate_base_mesh)
    asm_accent = transform_faceplate_for_assembly(plate_accent_mesh)
    asm_stand = stand_mesh.copy()

    # Export canonical outputs into p1s-3d-studio/exports
    exports_dir = STUDIO_ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)

    print_3mf = exports_dir / f"{args.slug}_print_plate.3mf"
    asm_3mf = exports_dir / f"{args.slug}_assembled.3mf"
    plate_base_stl = exports_dir / f"{args.slug}_faceplate_base.stl"
    plate_accent_stl = exports_dir / f"{args.slug}_faceplate_accent.stl"
    stand_stl = exports_dir / f"{args.slug}_stand.stl"
    step_base = exports_dir / f"{args.slug}_faceplate_base.step"
    step_stand = exports_dir / f"{args.slug}_stand.step"

    write_colored_3mf(
        [
            ("Faceplate_Base_Black", args.base_color, pp_base),
            ("Faceplate_Text_Accent", args.accent_color, pp_accent),
            ("Desk_Stand_Black", args.base_color, pp_stand),
        ],
        print_3mf,
    )
    write_colored_3mf(
        [
            ("Faceplate_Base_Black", args.base_color, asm_base),
            ("Faceplate_Text_Accent", args.accent_color, asm_accent),
            ("Desk_Stand_Black", args.base_color, asm_stand),
        ],
        asm_3mf,
    )

    pp_base.export(str(plate_base_stl))
    pp_accent.export(str(plate_accent_stl))
    pp_stand.export(str(stand_stl))
    export_step(plate_base_part, str(step_base))
    export_step(stand_part, str(step_stand))

    # Mirror outputs into Figure experiment folder if requested
    if args.copy_to:
        mirror_dir = Path(args.copy_to)
        mirror_dir.mkdir(parents=True, exist_ok=True)
        for src in [print_3mf, asm_3mf, plate_base_stl, plate_accent_stl, stand_stl, step_base, step_stand]:
            shutil.copy2(src, mirror_dir / src.name)
        shutil.copy2(Path(__file__).resolve(), mirror_dir / Path(__file__).name)

    summary = {
        "name": name_text,
        "font": Path(FONT_PATH).name,
        "font_size_mm": used_font_size,
        "base_color": args.base_color,
        "accent_color": args.accent_color,
        "faceplate_mm": [PLATE_W, PLATE_H, round(PLATE_T + RAISE_H, 2)],
        "stand_mm": [STAND_W, STAND_D, STAND_H],
        "slot_width_mm": round(PLATE_T + SLOT_CLEARANCE, 2),
        "tilt_deg": TILT_DEG,
        "volumes_cm3": {
            "faceplate_base": round(float(abs(pp_base.volume)) / 1000.0, 3),
            "faceplate_accent": round(float(abs(pp_accent.volume)) / 1000.0, 3),
            "stand": round(float(abs(pp_stand.volume)) / 1000.0, 3),
            "total": round(float(abs(pp_base.volume) + abs(pp_accent.volume) + abs(pp_stand.volume)) / 1000.0, 3),
        },
        "watertight": {
            "faceplate_base": bool(pp_base.is_watertight),
            "faceplate_accent": bool(pp_accent.is_watertight),
            "stand": bool(pp_stand.is_watertight),
        },
        "exports": {
            "print_plate_3mf": str(print_3mf),
            "assembled_3mf": str(asm_3mf),
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
