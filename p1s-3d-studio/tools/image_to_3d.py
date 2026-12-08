"""
Convert any logo, icon, SVG, or photo into print-ready watertight STL & multi-color 3MF
for the Bambu Lab P1S Combo (4-color AMS).

Modes:
  logo       - Backing plaque + raised multi-color extruded logo layers (1-4 AMS colors)
  flush      - Face-down flush multi-color inlay (prints glass-smooth on Textured PEI!)
  cutout     - Standalone extruded 3D logo without backing plate
  relief     - Grayscale/photo 3D bas-relief plaque
  lithophane - Backlit 3D lithophane plaque (0.8mm bright -> 3.2mm dark)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import zipfile
from pathlib import Path

import cv2
import manifold3d
import numpy as np
import trimesh
from PIL import Image
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

STUDIO_ROOT = Path(os.environ.get("P1S_STUDIO_ROOT") or Path(__file__).resolve().parent.parent)


def manifold_to_trimesh(mf: manifold3d.Manifold) -> trimesh.Trimesh:
    mesh = mf.to_mesh()
    verts = np.asarray(mesh.vert_properties[:, :3], dtype=np.float64)
    faces = np.asarray(mesh.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


def shapely_to_cross_section(geom) -> manifold3d.CrossSection | None:
    """Convert Shapely Polygon/MultiPolygon into a Manifold3D CrossSection."""
    if geom is None or geom.is_empty:
        return None
    polys = [geom] if isinstance(geom, Polygon) else list(geom.geoms) if isinstance(geom, MultiPolygon) else []
    contours = []
    for poly in polys:
        if poly.area < 0.15:  # drop tiny unprintable specs < 0.15 mm^2
            continue
        ext = np.asarray(poly.exterior.coords[:-1], dtype=np.float64)
        if len(ext) >= 3:
            # Ensure CCW for outer ring
            if not poly.exterior.is_ccw:
                ext = ext[::-1]
            contours.append(ext)
        for interior in poly.interiors:
            hole = np.asarray(interior.coords[:-1], dtype=np.float64)
            if len(hole) >= 3:
                # Ensure CW for holes
                if interior.is_ccw:
                    hole = hole[::-1]
                contours.append(hole)
    if not contours:
        return None
    cs = manifold3d.CrossSection(contours, manifold3d.FillRule.EvenOdd)
    return cs if not cs.is_empty() else None


def mask_to_shapely(mask_u8: np.ndarray, scale_mm_per_px: float, img_h: int, simplify_mm: float = 0.08) -> MultiPolygon | Polygon | None:
    """Extract clean Shapely polygons (preserving nested holes) from a binary uint8 mask."""
    contours, hierarchy = cv2.findContours(mask_u8, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours or hierarchy is None:
        return None
    hierarchy = hierarchy[0]

    def contour_to_pts(cnt):
        pts = cnt.reshape(-1, 2).astype(np.float64)
        # Flip Y so image top is +Y in CAD coordinates
        xs = pts[:, 0] * scale_mm_per_px
        ys = (img_h - 1 - pts[:, 1]) * scale_mm_per_px
        return list(zip(xs, ys))

    polys = []
    for idx, h in enumerate(hierarchy):
        parent = h[3]
        if parent != -1:
            continue  # hole; handled under its outer contour
        outer_pts = contour_to_pts(contours[idx])
        if len(outer_pts) < 3:
            continue
        holes = []
        child = h[2]
        while child != -1:
            hpts = contour_to_pts(contours[child])
            if len(hpts) >= 3:
                holes.append(hpts)
            child = hierarchy[child][0]
        try:
            poly = Polygon(outer_pts, holes)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if not poly.is_empty and poly.area >= 0.12:
                polys.append(poly)
        except Exception:
            continue

    if not polys:
        return None
    merged = unary_union(polys)
    if simplify_mm > 0:
        merged = merged.simplify(simplify_mm, preserve_topology=True).buffer(0)
    return merged if not merged.is_empty else None


def extract_foreground_and_colors(
    img_path: Path,
    max_fg_colors: int = 2,
    bg_mode: str = "auto",
    max_px: int = 900,
) -> tuple[list[tuple[str, np.ndarray]], np.ndarray, tuple[int, int]]:
    """
    Segment a raster logo/image into clean binary masks per foreground color.
    Returns: ([(hex_color, uint8_mask), ...], combined_fg_mask, (width_px, height_px))
    """
    im = Image.open(img_path).convert("RGBA")
    # Resize large images for fast, smooth vectorization while keeping sharp edges
    w, h = im.size
    if max(w, h) > max_px:
        ratio = max_px / float(max(w, h))
        im = im.resize((max(16, int(w * ratio)), max(16, int(h * ratio))), Image.Resampling.LANCZOS)
        w, h = im.size

    rgba = np.asarray(im)
    rgb = rgba[:, :, :3]
    alpha = rgba[:, :, 3]

    # Determine background mask
    has_transparency = bg_mode == "transparent" or (bg_mode == "auto" and int(np.sum(alpha < 128)) > (w * h * 0.02))
    if has_transparency:
        fg_mask = (alpha >= 128).astype(np.uint8) * 255
    else:
        if bg_mode == "white":
            bg_rgb = np.array([255.0, 255.0, 255.0])
        elif bg_mode == "black":
            bg_rgb = np.array([0.0, 0.0, 0.0])
        else:
            # Sample 4 corners & border median
            border = np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]], axis=0)
            bg_rgb = np.median(border, axis=0)
        dist = np.linalg.norm(rgb.astype(np.float32) - bg_rgb.astype(np.float32), axis=2)
        fg_mask = (dist > 34.0).astype(np.uint8) * 255

    # Clean tiny noise while preserving details
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel)

    ys, xs = np.where(fg_mask > 0)
    if len(xs) < 20:
        raise RuntimeError("Could not detect foreground logo pixels. Try specifying --bg white or --bg black.")

    # Crop tightly with small padding
    pad = 8
    x0, x1 = max(0, int(xs.min()) - pad), min(w, int(xs.max()) + pad + 1)
    y0, y1 = max(0, int(ys.min()) - pad), min(h, int(ys.max()) + pad + 1)
    rgb = rgb[y0:y1, x0:x1]
    fg_mask = fg_mask[y0:y1, x0:x1]
    h, w = fg_mask.shape

    fg_pixels = rgb[fg_mask > 0].astype(np.float32)
    k = max(1, min(max_fg_colors, 3))
    if k == 1:
        mean_col = np.mean(fg_pixels, axis=0).astype(int)
        hex_c = f"#{mean_col[0]:02X}{mean_col[1]:02X}{mean_col[2]:02X}"
        return [(hex_c, fg_mask)], fg_mask, (w, h)

    # K-means color quantization on foreground pixels
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1.0)
    _, labels, centers = cv2.kmeans(fg_pixels, k, None, criteria, 5, cv2.KMEANS_PP_CENTERS)
    labels = labels.flatten()
    centers = centers.astype(np.uint8)

    # Drop tiny noise color clusters (< 1.5% of foreground) and merge into nearest cluster
    counts = np.bincount(labels, minlength=k)
    keep = [i for i in range(k) if counts[i] >= len(labels) * 0.015]
    if not keep:
        keep = [int(np.argmax(counts))]

    # Re-assign all foreground pixels to kept centers
    kept_centers = centers[keep].astype(np.float32)
    dists = np.linalg.norm(fg_pixels[:, None, :] - kept_centers[None, :, :], axis=2)
    best = np.argmin(dists, axis=1)

    label_img = np.full((h, w), -1, dtype=np.int32)
    label_img[fg_mask > 0] = best

    layers = []
    for ci, orig_idx in enumerate(keep):
        cmask = (label_img == ci).astype(np.uint8) * 255
        cmask = cv2.morphologyEx(cmask, cv2.MORPH_CLOSE, kernel)
        cmask = cv2.morphologyEx(cmask, cv2.MORPH_OPEN, kernel)
        if int(np.sum(cmask > 0)) < 25:
            continue
        c = centers[orig_idx]
        hex_c = f"#{int(c[0]):02X}{int(c[1]):02X}{int(c[2]):02X}"
        layers.append((hex_c, cmask))

    return layers, fg_mask, (w, h)


def write_colored_3mf(parts: list[tuple[str, str, trimesh.Trimesh]], out_path: Path) -> None:
    """
    Write a clean standard Core 3MF assembly:
    - Packs all color sub-meshes inside ONE parent assembly object (<components>) so
      Bambu Studio & trimesh preserve exact relative X/Y/Z alignment and per-part colors.
    """
    mat_lines = []
    obj_lines = []
    comp_lines = []

    parent_id = len(parts) + 2
    model_name = out_path.stem

    for idx, (name, hex_col, mesh) in enumerate(parts):
        col = hex_col.strip()
        if not col.startswith("#"):
            col = "#" + col
        if len(col) == 7:
            col = col + "FF"
        mat_lines.append(f'        <base name="{name}" displaycolor="{col}" />')

        obj_id = idx + 2
        v_lines = [f'          <vertex x="{v[0]:.5f}" y="{v[1]:.5f}" z="{v[2]:.5f}" />' for v in mesh.vertices]
        t_lines = [f'          <triangle v1="{f[0]}" v2="{f[1]}" v3="{f[2]}" />' for f in mesh.faces]
        obj_xml = (
            f'    <object id="{obj_id}" name="{name}" type="model" pid="1" pindex="{idx}">\n'
            f'      <mesh>\n'
            f'        <vertices>\n' + "\n".join(v_lines) + "\n        </vertices>\n"
            f'        <triangles>\n' + "\n".join(t_lines) + "\n        </triangles>\n"
            f'      </mesh>\n'
            f'    </object>'
        )
        obj_lines.append(obj_xml)
        comp_lines.append(f'        <component objectid="{obj_id}" transform="1 0 0 0 1 0 0 0 1 0 0 0" />')

    assembly_xml = (
        f'    <object id="{parent_id}" name="{model_name}" type="model">\n'
        f'      <components>\n' + "\n".join(comp_lines) + "\n      </components>\n"
        f'    </object>'
    )
    obj_lines.append(assembly_xml)

    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        '  <resources>\n'
        '    <basematerials id="1">\n' + "\n".join(mat_lines) + "\n    </basematerials>\n"
        + "\n".join(obj_lines) + "\n"
        '  </resources>\n'
        '  <build>\n'
        f'    <item objectid="{parent_id}" />\n'
        '  </build>\n'
        '</model>\n'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml" />\n'
        '</Types>\n'
    )

    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel" />\n'
        '</Relationships>\n'
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model_xml)


def build_logo_model(args) -> dict:
    img_path = Path(args.input).resolve()
    layers, fg_mask, (w, h) = extract_foreground_and_colors(
        img_path, max_fg_colors=args.colors, bg_mode=args.bg
    )
    scale = args.width / float(max(w, h))

    # Convert each color mask to Shapely geometry
    color_geoms: list[tuple[str, object]] = []
    for hex_c, cmask in layers:
        g = mask_to_shapely(cmask, scale, h, simplify_mm=0.07)
        if g is not None and not g.is_empty:
            color_geoms.append((hex_c, g))
    if not color_geoms:
        raise RuntimeError("No valid printable polygons extracted from image.")

    # Ensure strictly disjoint color regions (no overlapping coplanar faces in AMS!)
    occupied = None
    clean_layers: list[tuple[str, object]] = []
    for hex_c, g in color_geoms:
        if occupied is not None:
            g = g.difference(occupied).buffer(0)
        if not g.is_empty and g.area >= 0.15:
            clean_layers.append((hex_c, g))
            occupied = g if occupied is None else unary_union([occupied, g])

    all_fg = unary_union([g for _, g in clean_layers])
    minx, miny, maxx, maxy = all_fg.bounds
    cx, cy = (minx + maxx) * 0.5, (miny + maxy) * 0.5

    # Center all geometries around (0, 0)
    from shapely.affinity import translate

    clean_layers = [(c, translate(g, -cx, -cy)) for c, g in clean_layers]
    all_fg = translate(all_fg, -cx, -cy)
    minx, miny, maxx, maxy = all_fg.bounds
    margin = args.margin

    # Optional backing plate geometry
    base_2d = None
    if args.mode in ("logo", "flush"):
        if args.shape == "circle":
            rad = max(abs(minx), abs(maxx), abs(miny), abs(maxy)) + margin
            from shapely.geometry import Point
            base_2d = Point(0, 0).buffer(rad, resolution=48)
        elif args.shape == "rect":
            from shapely.geometry import box
            base_2d = box(minx - margin, miny - margin, maxx + margin, maxy + margin)
        elif args.shape == "rounded":
            from shapely.geometry import box
            r = min(margin * 0.9, 5.0)
            base_2d = box(minx - margin + r, miny - margin + r, maxx + margin - r, maxy + margin - r).buffer(r, resolution=24)
        else:  # contour
            base_2d = all_fg.buffer(margin, resolution=24).buffer(0)
            # Fill interior holes of the backing plate so it's one solid piece
            if isinstance(base_2d, Polygon):
                base_2d = Polygon(base_2d.exterior)
            elif isinstance(base_2d, MultiPolygon):
                base_2d = unary_union([Polygon(p.exterior) for p in base_2d.geoms])

        if args.keychain:
            from shapely.geometry import Point
            top_y = base_2d.bounds[3]
            ring_outer = Point(0, top_y + 2.2).buffer(5.0, resolution=32)
            ring_hole = Point(0, top_y + 2.2).buffer(2.3, resolution=24)
            base_2d = unary_union([base_2d, ring_outer]).difference(ring_hole)

    parts_out: list[tuple[str, str, manifold3d.Manifold]] = []
    base_hex = args.base_color

    if args.mode == "cutout":
        for idx, (hex_c, g) in enumerate(clean_layers, 1):
            cs = shapely_to_cross_section(g)
            if cs is not None:
                mf = cs.extrude(args.base_height)
                parts_out.append((f"color_{idx}_{hex_c.lstrip('#')}", hex_c, mf))

    elif args.mode == "logo":
        base_cs = shapely_to_cross_section(base_2d)
        base_mf = base_cs.extrude(args.base_height)
        parts_out.append((f"color_1_base", base_hex, base_mf))
        for idx, (hex_c, g) in enumerate(clean_layers, 2):
            cs = shapely_to_cross_section(g)
            if cs is not None:
                mf = cs.extrude(args.logo_height).translate([0.0, 0.0, args.base_height])
                parts_out.append((f"color_{idx}_{hex_c.lstrip('#')}", hex_c, mf))

    elif args.mode == "flush":
        # Face-down multi-color AMS inlay: logo sits at Z=0..inlay_depth (mirrored X so reading face is on bed!)
        from shapely.affinity import scale as shp_scale

        inlay_depth = min(args.logo_height, args.base_height - 0.6)
        if inlay_depth < 0.4:
            inlay_depth = 0.6
        base_2d_m = shp_scale(base_2d, xfact=-1.0, yfact=1.0, origin=(0, 0))
        base_cs = shapely_to_cross_section(base_2d_m)
        base_mf = base_cs.extrude(args.base_height)

        inlay_mfs = []
        for idx, (hex_c, g) in enumerate(clean_layers, 2):
            gm = shp_scale(g, xfact=-1.0, yfact=1.0, origin=(0, 0))
            cs = shapely_to_cross_section(gm)
            if cs is not None:
                mf = cs.extrude(inlay_depth)
                base_mf = base_mf - mf
                inlay_mfs.append((f"color_{idx}_{hex_c.lstrip('#')}", hex_c, mf))

        parts_out.append(("color_1_base", base_hex, base_mf))
        parts_out.extend(inlay_mfs)

    # Convert to Trimesh and export 3MF + per-color STLs + combined STL
    exports_dir = STUDIO_ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    stem = args.name or img_path.stem

    mesh_parts: list[tuple[str, str, trimesh.Trimesh]] = []
    stl_files: list[str] = []
    for pname, hex_c, mf in parts_out:
        tm = manifold_to_trimesh(mf)
        mesh_parts.append((pname, hex_c, tm))
        stl_p = exports_dir / f"{stem}_{pname}.stl"
        tm.export(str(stl_p))
        stl_files.append(str(stl_p))

    threemf_path = exports_dir / f"{stem}.3mf"
    write_colored_3mf(mesh_parts, threemf_path)

    # Also export a single combined watertight STL for single-color printing
    combined_mf = parts_out[0][2]
    for _, _, mf in parts_out[1:]:
        combined_mf = combined_mf + mf
    combined_stl = exports_dir / f"{stem}.stl"
    manifold_to_trimesh(combined_mf).export(str(combined_stl))

    return {
        "mode": args.mode,
        "input": str(img_path),
        "threemf": str(threemf_path),
        "combined_stl": str(combined_stl),
        "per_color_stls": stl_files,
        "colors": [{"name": n, "hex": c} for n, c, _ in mesh_parts],
    }


def build_heightmap_model(args) -> dict:
    """Build a watertight 3D bas-relief or lithophane mesh from a grayscale image."""
    img_path = Path(args.input).resolve()
    im = Image.open(img_path).convert("L")
    w, h = im.size
    # Sample grid at ~0.35 mm pixel pitch for crisp P1S 0.4mm nozzle detail
    target_cols = min(280, max(60, int(args.width / 0.35)))
    target_rows = max(40, int(target_cols * (h / float(w))))
    im = im.resize((target_cols, target_rows), Image.Resampling.LANCZOS)
    gray = np.asarray(im, dtype=np.float64) / 255.0

    # Smooth slight JPEG noise
    gray = cv2.GaussianBlur(gray.astype(np.float32), (3, 3), 0).astype(np.float64)

    if args.mode == "lithophane":
        # Dark areas thicker (3.2mm), bright areas thinner (0.8mm)
        z_top = 0.8 + (1.0 - gray) * 2.4
    else:
        # Bright areas raised above base
        z_top = args.base_height + gray * args.logo_height

    rows, cols = z_top.shape
    width_mm = args.width
    height_mm = width_mm * (rows / float(cols))
    xs = np.linspace(-width_mm * 0.5, width_mm * 0.5, cols)
    ys = np.linspace(height_mm * 0.5, -height_mm * 0.5, rows)
    xx, yy = np.meshgrid(xs, ys)

    # Top grid vertices: 0 .. rows*cols - 1
    top_verts = np.column_stack([xx.ravel(), yy.ravel(), z_top.ravel()])
    # Bottom grid vertices: rows*cols .. 2*rows*cols - 1
    bot_verts = np.column_stack([xx.ravel(), yy.ravel(), np.zeros(rows * cols)])
    verts = np.vstack([top_verts, bot_verts])

    faces = []
    n_top = rows * cols

    # Top surface (CCW looking from +Z)
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = r * cols + c
            b = a + 1
            d = a + cols
            e = d + 1
            faces.append([a, d, b])
            faces.append([b, d, e])

    # Bottom surface (CCW looking from -Z)
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = n_top + r * cols + c
            b = a + 1
            d = a + cols
            e = d + 1
            faces.append([a, b, d])
            faces.append([b, e, d])

    # Perimeter walls (stitched cleanly so mesh is 100% watertight)
    # Top edge (r = 0, c: 0 -> cols-1)
    for c in range(cols - 1):
        t0, t1 = c, c + 1
        b0, b1 = n_top + t0, n_top + t1
        faces.append([t0, t1, b0])
        faces.append([t1, b1, b0])
    # Bottom edge (r = rows-1)
    for c in range(cols - 1):
        t0 = (rows - 1) * cols + c
        t1 = t0 + 1
        b0, b1 = n_top + t0, n_top + t1
        faces.append([t0, b0, t1])
        faces.append([t1, b0, b1])
    # Left edge (c = 0)
    for r in range(rows - 1):
        t0 = r * cols
        t1 = (r + 1) * cols
        b0, b1 = n_top + t0, n_top + t1
        faces.append([t0, b0, t1])
        faces.append([t1, b0, b1])
    # Right edge (c = cols-1)
    for r in range(rows - 1):
        t0 = r * cols + (cols - 1)
        t1 = (r + 1) * cols + (cols - 1)
        b0, b1 = n_top + t0, n_top + t1
        faces.append([t0, t1, b0])
        faces.append([t1, b1, b0])

    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces, dtype=np.int64), process=False)
    trimesh.repair.fix_normals(mesh)

    exports_dir = STUDIO_ROOT / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    stem = args.name or img_path.stem
    stl_path = exports_dir / f"{stem}.stl"
    threemf_path = exports_dir / f"{stem}.3mf"
    mesh.export(str(stl_path))
    write_colored_3mf([(stem, args.base_color, mesh)], threemf_path)

    return {
        "mode": args.mode,
        "input": str(img_path),
        "threemf": str(threemf_path),
        "combined_stl": str(stl_path),
        "per_color_stls": [str(stl_path)],
        "watertight": bool(mesh.is_watertight),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert logo/image to 3D printable STL & multi-color 3MF.")
    parser.add_argument("input", help="Path to input image (PNG, JPG, WebP, BMP)")
    parser.add_argument("--name", help="Output model base name")
    parser.add_argument("--mode", choices=["logo", "flush", "cutout", "relief", "lithophane"], default="logo")
    parser.add_argument("--width", type=float, default=80.0, help="Target max XY width in mm (default 80)")
    parser.add_argument("--base-height", type=float, default=3.0, help="Base thickness in mm (default 3.0)")
    parser.add_argument("--logo-height", type=float, default=1.2, help="Logo raised/inlay height in mm (default 1.2)")
    parser.add_argument("--colors", type=int, default=2, help="Max foreground logo colors 1..3 (default 2)")
    parser.add_argument("--base-color", default="#FFFFFF", help="Backing plate hex color (default #FFFFFF)")
    parser.add_argument("--bg", choices=["auto", "white", "black", "transparent"], default="auto")
    parser.add_argument("--shape", choices=["contour", "rounded", "rect", "circle"], default="contour")
    parser.add_argument("--margin", type=float, default=4.0, help="Margin around logo in mm (default 4.0)")
    parser.add_argument("--keychain", action="store_true", help="Add keychain loop to backing plate")
    args = parser.parse_args()

    if args.mode in ("relief", "lithophane"):
        res = build_heightmap_model(args)
    else:
        res = build_logo_model(args)

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
