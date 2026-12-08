"""
Headless Bambu Studio CLI slicer tailored for Bambu Lab P1S (0.4mm nozzle + 4-color AMS).

Automatically resolves Bambu Studio's installed BBL JSON profile inheritance chains into
standalone profile files under ./p1s-3d-studio/profiles/, slices .stl or .3mf files into
print-ready .gcode.3mf files, and parses exact slicer estimates (time, grams, layers).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

STUDIO_ROOT = Path(os.environ.get("P1S_STUDIO_ROOT") or Path(__file__).resolve().parent.parent)
PROFILES_DIR = STUDIO_ROOT / "profiles"
BAMBU_STUDIO_EXE = Path(os.environ.get("BAMBU_STUDIO_EXE") or r"C:\Program Files\Bambu Studio\bambu-studio.exe")
BBL_SYSTEM_DIR = Path(os.environ.get("APPDATA", "")) / "BambuStudio" / "system" / "BBL"

QUALITY_MAP = {
    "standard": "0.20mm Standard @BBL X1C",
    "optimal": "0.16mm Optimal @BBL X1C",
    "fine": "0.12mm Fine @BBL X1C",
    "draft": "0.24mm Draft @BBL X1C",
}

MATERIAL_MAP = {
    "pla": "Generic PLA",
    "bambu_pla": "Bambu PLA Basic @BBL X1C",
    "petg": "Generic PETG",
}


def resolve_bbl_profile(category: str, name: str, seen: set[str] | None = None) -> dict:
    if seen is None:
        seen = set()
    p = BBL_SYSTEM_DIR / category / f"{name}.json"
    if not p.exists():
        # fallback to Program Files resources
        p = Path(r"C:\Program Files\Bambu Studio\resources\profiles\BBL") / category / f"{name}.json"
    if not p.exists():
        raise FileNotFoundError(f"Bambu Studio profile not found: {category}/{name}.json")
    if name in seen:
        raise RuntimeError(f"Cyclic profile inheritance: {name}")
    seen.add(name)
    data = json.loads(p.read_text(encoding="utf-8"))
    parent = data.get("inherits")
    if parent:
        merged = resolve_bbl_profile(category, parent, seen)
        merged.update(data)
    else:
        merged = dict(data)
    merged.pop("inherits", None)
    return merged


def ensure_flattened_profiles() -> dict[str, Path]:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    # Machine profile
    m_path = PROFILES_DIR / "p1s_04_machine.json"
    if not m_path.exists():
        m = resolve_bbl_profile("machine", "Bambu Lab P1S 0.4 nozzle")
        m["curr_bed_type"] = "Textured PEI Plate"
        m_path.write_text(json.dumps(m, indent=2), encoding="utf-8")
    paths["machine"] = m_path

    # Process profiles
    for key, pname in QUALITY_MAP.items():
        p_path = PROFILES_DIR / f"process_{key}.json"
        if not p_path.exists():
            try:
                d = resolve_bbl_profile("process", pname)
                p_path.write_text(json.dumps(d, indent=2), encoding="utf-8")
            except FileNotFoundError:
                continue
        if p_path.exists():
            paths[f"process_{key}"] = p_path

    # Filament profiles
    for key, fname in MATERIAL_MAP.items():
        f_path = PROFILES_DIR / f"filament_{key}.json"
        if not f_path.exists():
            try:
                d = resolve_bbl_profile("filament", fname)
                f_path.write_text(json.dumps(d, indent=2), encoding="utf-8")
            except FileNotFoundError:
                continue
        if f_path.exists():
            paths[f"filament_{key}"] = f_path

    return paths


def parse_sliced_3mf_stats(threemf_path: Path) -> dict:
    """Extract real print time, filament usage (g), layer count, and plates from sliced .gcode.3mf."""
    stats: dict = {
        "file": str(threemf_path),
        "size_bytes": threemf_path.stat().st_size if threemf_path.exists() else 0,
        "has_gcode": False,
        "plates": [],
    }
    if not threemf_path.exists():
        return stats

    with zipfile.ZipFile(threemf_path, "r") as zf:
        names = zf.namelist()
        gcode_files = [n for n in names if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
        stats["has_gcode"] = len(gcode_files) > 0
        stats["gcode_files"] = gcode_files

        if "Metadata/slice_info.config" in names:
            xml_txt = zf.read("Metadata/slice_info.config").decode("utf-8", errors="ignore")
            try:
                root = ET.fromstring(xml_txt)
                for plate_el in root.findall(".//plate"):
                    pinfo: dict = {"filaments": []}
                    for meta in plate_el.findall("metadata"):
                        k = meta.attrib.get("key", "")
                        v = meta.attrib.get("value", "")
                        if k in ("index", "prediction", "weight", "printer_model_id"):
                            pinfo[k] = v
                    for fil in plate_el.findall("filament"):
                        pinfo["filaments"].append(dict(fil.attrib))
                    if "prediction" in pinfo:
                        sec = int(float(pinfo["prediction"]))
                        hrs, rem = divmod(sec, 3600)
                        mins, _ = divmod(rem, 60)
                        pinfo["estimated_time_human"] = f"{hrs}h {mins}m" if hrs else f"{mins}m"
                    stats["plates"].append(pinfo)
            except Exception as e:
                stats["slice_info_parse_error"] = str(e)

        # Fallback / supplement from plate_1.gcode header
        if gcode_files:
            head = zf.read(gcode_files[0])[:8192].decode("utf-8", errors="ignore")
            m_layers = re.search(r"total layer number:\s*(\d+)", head, re.I)
            m_time = re.search(r"estimated printing time.*?=\s*(.+)", head, re.I)
            m_weight = re.search(r"total filament weight \[g\]\s*:\s*([0-9.,\s]+)", head, re.I)
            if m_layers:
                stats["total_layers"] = int(m_layers.group(1))
            if m_time:
                stats["gcode_time_str"] = m_time.group(1).strip()
            if m_weight:
                stats["gcode_weight_g"] = m_weight.group(1).strip()

    return stats


def patch_assembled_extruders(
    src_3mf: Path,
    dst_3mf: Path,
    extruder_ids: list[int],
    slot_colors: list[str] | None = None,
    slot_count: int = 4,
) -> None:
    """Assign 1-based AMS extruder numbers to each <part> and filament colors inside a Bambu Studio 3MF."""
    default_cols = ["#FFFFFF", "#161616", "#2850E0", "#F72323"]
    cols = []
    for i in range(slot_count):
        if slot_colors and i < len(slot_colors) and slot_colors[i]:
            cols.append(slot_colors[i])
        else:
            cols.append(default_cols[i % len(default_cols)])

    with zipfile.ZipFile(src_3mf, "r") as zin, zipfile.ZipFile(dst_3mf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Metadata/model_settings.config":
                root = ET.fromstring(data.decode("utf-8", errors="ignore"))
                parts = root.findall(".//part")
                for idx, part_el in enumerate(parts):
                    ext_val = str(extruder_ids[idx] if idx < len(extruder_ids) else min(idx + 1, slot_count))
                    existing = None
                    for meta in part_el.findall("metadata"):
                        if meta.attrib.get("key") == "extruder":
                            existing = meta
                            break
                    if existing is not None:
                        existing.set("value", ext_val)
                    else:
                        el = ET.Element("metadata", {"key": "extruder", "value": ext_val})
                        part_el.insert(0, el)
                data = ('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")).encode("utf-8")
            elif item.filename == "Metadata/project_settings.config":
                try:
                    ps = json.loads(data.decode("utf-8", errors="ignore"))
                    ps["filament_colour"] = cols
                    ps["filament_colour_type"] = ["0"] * slot_count
                    ps["filament_multi_colour"] = cols
                    ps["flush_volumes_matrix"] = [
                        "0" if r == c else "280" for r in range(slot_count) for c in range(slot_count)
                    ]
                    ps["flush_volumes_vector"] = ["140"] * (slot_count * 2)
                    data = json.dumps(ps, indent=4).encode("utf-8")
                except Exception:
                    pass
            zout.writestr(item, data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Slice STL/3MF headlessly for Bambu Lab P1S using Bambu Studio CLI.")
    parser.add_argument("inputs", nargs="+", help="Input .stl or .3mf file(s)")
    parser.add_argument("--output", "-o", help="Output sliced .gcode.3mf path")
    parser.add_argument("--quality", choices=["standard", "optimal", "fine", "draft"], default="standard")
    parser.add_argument("--material", choices=["pla", "bambu_pla", "petg"], default="pla")
    parser.add_argument("--slots", type=int, default=1, help="Number of filament slots (1-4 for AMS)")
    parser.add_argument("--extruders", help="Comma-separated 1-based AMS slot numbers per part when using --assemble, e.g. 1,3,4")
    parser.add_argument("--colors", help="Comma-separated hex colors for filament slots, e.g. #FFFFFF,#2850E0,#F72323")
    parser.add_argument("--supports", action="store_true", help="Enable automatic tree supports")
    parser.add_argument("--infill", help="Override sparse infill density, e.g. 20%%")
    parser.add_argument("--brim", action="store_true", help="Enable outer brim for bed adhesion")
    parser.add_argument("--assemble", action="store_true", help="Assemble multiple aligned per-color STLs into one multi-color AMS object")
    args = parser.parse_args()

    if not BAMBU_STUDIO_EXE.exists():
        print(f"ERROR: Bambu Studio not found at {BAMBU_STUDIO_EXE}", file=sys.stderr)
        return 1

    input_paths = [Path(p).resolve() for p in args.inputs]
    for p in input_paths:
        if not p.exists():
            print(f"ERROR: Input file not found: {p}", file=sys.stderr)
            return 1

    profiles = ensure_flattened_profiles()
    machine_json = profiles["machine"]
    process_json = profiles.get(f"process_{args.quality}", profiles["process_standard"])
    filament_json = profiles.get(f"filament_{args.material}", profiles["filament_pla"])

    if args.output:
        out_path = Path(args.output).resolve()
    else:
        stem = input_paths[0].stem
        out_path = STUDIO_ROOT / "exports" / f"{stem}_p1s.gcode.3mf"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    with tempfile.TemporaryDirectory(prefix="p1s_slice_") as tmp:
        tmp_dir = Path(tmp)
        active_process = process_json
        if args.supports or args.infill or args.brim:
            pdict = json.loads(process_json.read_text(encoding="utf-8"))
            if args.supports:
                pdict["enable_support"] = "1"
                pdict["support_type"] = "tree(auto)"
            if args.infill:
                pdict["sparse_infill_density"] = args.infill if args.infill.endswith("%") else f"{args.infill}%"
            if args.brim:
                pdict["brim_type"] = "outer_only"
            active_process = tmp_dir / "process_override.json"
            active_process.write_text(json.dumps(pdict, indent=2), encoding="utf-8")

        slot_count = max(1, min(4, max(args.slots, len(input_paths) if args.assemble else 1)))
        slot_colors = [c.strip() for c in args.colors.split(",")] if args.colors else []
        fil_paths = []
        base_fil = json.loads(filament_json.read_text(encoding="utf-8"))
        for i in range(slot_count):
            fdict = dict(base_fil)
            if i < len(slot_colors) and slot_colors[i]:
                fdict["default_filament_colour"] = [slot_colors[i]]
            fp = tmp_dir / f"filament_slot_{i+1}.json"
            fp.write_text(json.dumps(fdict, indent=2), encoding="utf-8")
            fil_paths.append(str(fp))

        fil_arg = ";".join(fil_paths)
        settings_arg = f"{machine_json};{active_process}"

        import shutil

        tmp_out = tmp_dir / out_path.name
        slice_inputs = [str(p) for p in input_paths]
        if args.assemble and len(input_paths) > 1:
            # Pass 1: let Bambu Studio create a native assembled 3MF with P1S + AMS profiles baked in
            asm_raw = tmp_dir / "assembled_raw.3mf"
            asm_colored = tmp_dir / "assembled_colored.3mf"
            p1_cmd = [
                str(BAMBU_STUDIO_EXE),
                "--load-settings", settings_arg,
                "--load-filaments", fil_arg,
                "--assemble",
                "--arrange", "1",
                "--outputdir", str(tmp_dir),
                "--export-3mf", asm_raw.name,
                *slice_inputs,
            ]
            p1 = subprocess.run(p1_cmd, capture_output=True, text=True, timeout=120)
            if p1.returncode != 0 or not asm_raw.exists():
                print(json.dumps({"ok": False, "stage": "assemble", "exit_code": p1.returncode, "stderr": p1.stderr[-1000:]}, indent=2))
                return 2
            ext_ids = [int(x) for x in args.extruders.split(",")] if args.extruders else list(range(1, len(input_paths) + 1))
            patch_assembled_extruders(asm_raw, asm_colored, ext_ids, slot_colors=slot_colors, slot_count=slot_count)
            # Pass 2: slice the patched native 3MF directly (preserving all AMS extruder & color assignments!)
            cmd = [
                str(BAMBU_STUDIO_EXE),
                "--slice", "0",
                "--debug", "2",
                "--outputdir", str(tmp_dir),
                "--export-3mf", tmp_out.name,
                str(asm_colored),
            ]
        else:
            cmd = [
                str(BAMBU_STUDIO_EXE),
                "--load-settings", settings_arg,
                "--load-filaments", fil_arg,
                "--arrange", "1",
                "--slice", "0",
                "--debug", "2",
                "--outputdir", str(tmp_dir),
                "--export-3mf", tmp_out.name,
                *slice_inputs,
            ]

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if tmp_out.exists():
            shutil.copy2(tmp_out, out_path)
        stats = parse_sliced_3mf_stats(out_path)
        result = {
            "ok": proc.returncode == 0 and out_path.exists() and stats["has_gcode"],
            "exit_code": proc.returncode,
            "quality": args.quality,
            "material": args.material,
            "supports": args.supports,
            "sliced_3mf": str(out_path),
            "stats": stats,
        }
        if not result["ok"]:
            result["stdout_tail"] = proc.stdout[-1500:]
            result["stderr_tail"] = proc.stderr[-1500:]
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
