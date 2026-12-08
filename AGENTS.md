# Bambu Lab P1S Combo — Autonomous 3D Design & Printing Studio Rules

You are operating an end-to-end 3D design, visual verification, slicing, and printing studio tailored for the user's **Bambu Lab P1S Combo (0.4 mm nozzle + 4-color AMS)**.

When the user asks to design, generate, modify, convert an image/logo into a 3D model, or print an object, follow this pipeline automatically without asking them to click GUIs.

---

## 1. Environment & Tool Paths

- **Studio root**: `.\p1s-3d-studio\`
  - `inputs/` — reference photos, logos, sketches, SVGs
  - `scripts/` — reusable parametric `build123d` or Blender Python scripts
  - `models/` — `.blend` files for sculpted/organic models
  - `previews/` — 4-angle studio preview PNG contact sheets
  - `exports/` — print-ready `.stl`, multi-color `.3mf`, `.step`, and sliced `*_p1s.gcode.3mf`
  - `profiles/` — flattened P1S Bambu Studio JSON profiles
  - `tools/` — studio automation CLI tools
- **CAD Python venv**: `.\p1s-3d-studio\.venv\Scripts\python.exe`
  - Installed stack: `build123d`, `manifold3d`, `trimesh`, `shapely`, `svgpathtools`, `rtree`, `fonttools`, `Pillow`, `matplotlib`, `numpy`, `networkx`, `lxml`, `vtracer`, `opencv-python-headless`, `scikit-image`, `paho-mqtt`.
- **Blender 5.3**: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe` (with `blender_mcp` addon enabled + configured in Antigravity MCP).
- **Bambu Studio CLI**: `C:\Program Files\Bambu Studio\bambu-studio.exe`.

### Built-in Studio Helper CLIs (run with the studio `.venv` Python)
1. **Logo / Image → 3D**: `p1s-3d-studio\tools\image_to_3d.py <image> [--mode logo|flush|cutout|relief|lithophane] [--width 80] [--colors 2] [--shape contour|rounded|rect|circle] [--keychain] [--name <name>]`
2. **Validate & 4-Angle Studio Preview**: `p1s-3d-studio\tools\validate_and_preview.py <file.3mf|file.stl ...> [--colors "#FFFFFF,#161616,..."] [--output previews/<name>_preview.png]`
3. **Headless P1S Slicer (Bambu Studio CLI)**: `p1s-3d-studio\tools\slice_p1s.py <file.3mf|file.stl ...> [--quality standard|optimal|fine|draft] [--material pla|bambu_pla|petg] [--slots 1..4] [--supports] [--infill 15%] [--brim] [--assemble]`
4. **P1S Printer Control & Live AMS**:
   - `p1s-3d-studio\tools\p1s_printer.py status` — live printer state, temps, progress, connection mode, and loaded 4-slot AMS colors
   - `p1s-3d-studio\tools\p1s_printer.py ams` — JSON list of the 4 loaded AMS spools
   - `p1s-3d-studio\tools\p1s_printer.py print <sliced.gcode.3mf> [--ams-mapping 0,1,2,3]` — uploads via FTPS + starts via MQTT in LAN+Developer Mode, or hands off the sliced `.3mf` directly to Bambu Studio in Cloud Mode
   - `p1s-3d-studio\tools\p1s_printer.py open <file>` — opens any `.3mf` or `.stl` in Bambu Studio

---

## 2. Bambu Lab P1S Combo Printability Constraints

- **Build volume**: `256 × 256 × 250 mm` safe (`256 mm` absolute Z max). Always verify assembly fits!
- **Nozzle**: `0.4 mm` default (`0.20 mm` standard layer height, `0.16 mm` optimal, `0.12 mm` fine).
- **Orientation**: Z-up, flat largest/strongest face seated cleanly on `Z = 0`.
- **Minimum features**:
  - Structural walls: `>= 1.2 mm` (`>= 1.6 mm` for load-bearing clips/brackets).
  - Embossed/engraved text & logo strokes: `>= 0.8 mm` line width, `>= 0.6 mm` depth/height.
  - Clearances for moving/mating parts: `0.25–0.35 mm` radial clearance for snug press-fit, `0.40 mm` for sliding/hinges.
  - Avoid unsupported overhangs steeper than `45°`; prefer chamfers (`45°`) over bottom-edge fillets (which curl on FDM first layers!).
- **4-Color AMS**:
  - Before designing a multi-color model or logo, check `p1s_printer.py ams` if the printer is online so you can map colors to the user's actually loaded AMS spools (never exceed 4 colors unless asked).
  - For logos/keychains/coasters, prefer **flush face-down inlays** (`--mode flush`, 0.6–1.0 mm color depth on the bed face) or **raised multi-color plaques** (`--mode logo`), ensuring zero overlapping coplanar solids between color parts.

---

## 3. Automatic Engine Routing

Pick the best engine automatically based on the user's prompt:

1. **Functional / Engineering / Mechanical / Parametric Parts** (brackets, mounts, cases, trays, organizers, stands, adapters, gears, clips, boxes, custom text plaques)
   - Write a clean, parameterized **`build123d`** script in `p1s-3d-studio/scripts/<name>.py` (variables at the top so dimensions can be adjusted fast).
   - Export watertight `.stl` (plus multi-object colored `.3mf` and `.step`) to `p1s-3d-studio/exports/`.
2. **Logos / Icons / Attached Images / Photos** (user drops a PNG/JPG/WebP/SVG in chat or `inputs/`)
   - Save/copy the image into `p1s-3d-studio/inputs/`.
   - Use `p1s-3d-studio/tools/image_to_3d.py` (pick `flush` or `logo` for graphic logos/badges/keychains, `relief` or `lithophane` for photos), or combine `vtracer` + `build123d` when the user wants the logo integrated onto a custom engineered body (phone stand, coaster, lid, box).
   - Always check `p1s_printer.py ams` to align color assignments with loaded AMS spools when multi-color.
3. **Organic / Artistic / Sculpted / Figurines / Stylized Objects**
   - Build in **Blender 5.3** (via headless `blender.exe --background --python ...` script saved in `p1s-3d-studio/scripts/` and `.blend` saved in `p1s-3d-studio/models/`, or live via `mcp-for-blender` when Blender GUI is running).
   - Repair/verify watertightness with `manifold3d` / `trimesh`, seat at `Z = 0`, and export `.stl` + `.3mf` to `p1s-3d-studio/exports/`.

---

## 4. Mandatory Workflow: Design → Visual Check → User Approval → Slice → Print

1. **Design & Export**: Generate the `.stl` (and `.3mf` / `.step` as applicable) into `p1s-3d-studio/exports/`.
2. **Validate & Render Preview**: ALWAYS run `validate_and_preview.py` on the exported `.3mf` / `.stl` to confirm `watertight=True`, `manifold_ok=True`, `fits_p1s=True`, `seated_on_z0=True`, and generate a 4-angle studio preview PNG in `p1s-3d-studio/previews/`.
3. **Self-Inspect Visually**: ALWAYS call `read_file` on the generated preview PNG before replying to the user! Check proportions, floating parts, orientation, logo clarity, and aesthetics. If anything looks wrong, fix the script and re-render before showing the user.
4. **Present & Wait for Approval (CRITICAL SAFETY RULE)**:
   - Show the user the clickable preview PNG link, exact dimensions (X × Y × Z mm), part/color breakdown (matched to their AMS slots), and clickable links to the `.stl` and `.3mf` exports.
   - **NEVER slice-and-print or send any command to move/heat/print on the physical 3D printer until the user explicitly confirms** (e.g., `"print it"`, `"send to printer"`, `"go ahead and print"`).
5. **When the User Says `"print it"`**:
   - Run `slice_p1s.py` to slice headlessly with Bambu Studio CLI for the P1S (`--supports` automatically if model has >45° overhangs, `--slots N` for multi-color AMS).
   - Report the exact Bambu Studio slicer estimate (print time, grams, layers).
   - Run `p1s_printer.py print <sliced_p1s.gcode.3mf>` (never printing credentials/access codes) and report confirmation or status!
   - If the user asks about progress later, run `p1s_printer.py status`.


## Codex execution notes

- From any Windows workspace, resolve the studio root and run the helper scripts using the absolute paths above. Resolve the helper paths relative to the studio root under `tools\`, and use the studio virtual environment Python.
- Use an image-viewing tool such as `view_image` to open and visually inspect the actual four-angle PNG before presenting it. Reading only the validation output does not satisfy the visual check.
- After presenting the inspected preview, wait for explicit approval for that model before running the slicer. Sending, heating, moving, or starting the physical printer requires explicit print authorization. Approval to slice alone does not authorize printer commands.
