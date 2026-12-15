---
name: p1s-3d-studio
description: Design, modify, validate, preview, and prepare printable 3D models for a Bambu Lab P1S Combo with a 0.4 mm nozzle and four-color AMS. Use for functional CAD (build123d), Blender 5.3 models (via Blender MCP or headless scripts), image/logo-to-3D conversion, headless P1S slicing, and live printer/AMS status.
---

For each task, read and apply `<STUDIO_REPO_ROOT>/AGENTS.md` (replace `<STUDIO_REPO_ROOT>` with your local clone path, or run `install.ps1` to configure it automatically). Use the studio paths in that file from any workspace.

## Core Rules

1. **Engine routing**:
   - Functional / parametric / engineering parts → `build123d` Python scripts in `p1s-3d-studio/scripts/`
   - Logos / icons / images / photos → `p1s-3d-studio/tools/image_to_3d.py` (or `vtracer` + `build123d`)
   - Organic / artistic / sculpted models → Blender 5.3 via the `blender` MCP server (`mcp-for-blender`) or headless `blender --background --python`
2. **Mandatory visual verification**:
   - Always run `p1s-3d-studio/tools/validate_and_preview.py` to verify watertightness, manifold integrity, bed seating (`Z = 0`), and P1S build volume (`256 × 256 × 250 mm`), and generate a 4-angle studio preview PNG.
   - Always visually inspect the actual generated 4-angle PNG before presenting it to the user. Reading only the text/JSON validation output is not enough.
3. **Strict printer safety gate**:
   - Wait for explicit user approval of the previewed model before slicing.
   - Require explicit print authorization (e.g., `"print it"`, `"send to printer"`) before sending a job or issuing any command that moves, heats, or starts the physical printer. Approval to slice alone does not authorize printer commands.
