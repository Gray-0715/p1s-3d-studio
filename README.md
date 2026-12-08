# P1S 3D Studio

**Talk to your AI agent in plain English and go from a text idea (or logo/STL) to a real, ready-to-print 3D object on your Bambu Lab P1S.**

## What This Project Does (In Simple Words)

Instead of opening complex CAD software or clicking through slicer menus yourself, this repo gives your AI coding agent everything it needs to act as your 3D design & printing assistant:

1. **Describe what you want in plain text** (for example: *"Make me a desk dock for my wireless mic"* or *"Turn this logo into a 2-color keychain"*).
2. **The AI writes real 3D CAD code** (or converts your image/SVG) to build a watertight, printable 3D model.
3. **It checks its own work visually**: it validates that the model fits your printer, isn't broken, and renders a 4-angle preview image so both you and the AI can *see* the design before printing.
4. **It slices and prints when you say go**: once you approve the preview, it slices the file for your **Bambu Lab P1S (0.4 mm nozzle + 4-color AMS)** and sends it straight to your printer over Wi-Fi.

### What It Can & Can't Do
- **Can do**: Design functional brackets, stands, nameplates, seals, and organizers from text; convert logos/photos into multi-color 3D plaques or keychains; inspect, measure, and remix existing `.stl` files (like cleaning up a draft seal); render 4-angle previews; slice headlessly; and check live printer/AMS spool colors.
- **Can't do**: An AI can't "see" raw `.stl` triangle numbers directly on its own—that's why this studio automatically converts and renders `.stl` / `.3mf` files into 4-angle PNG previews and geometry checks first, so the AI can visually inspect them before you ever print.
- **Safety first**: It will never heat up or start your physical printer until you explicitly say `"print it"`.

---

## Key Features

- **Text-to-CAD (`build123d` & Blender 5.3)**: Parametric Python scripts in `p1s-3d-studio/scripts/` for exact dimensions, clearances, and easy tweaks.
- **Logo / Image-to-3D (`image_to_3d.py`)**: Turns PNG/JPG/SVG files into raised multi-color logos, flush face-down inlays, cutouts, reliefs, or lithophanes.
- **4-Angle Visual Check (`validate_and_preview.py`)**: Checks watertightness, manifold integrity, `Z = 0` bed seating, and P1S build volume (`256 × 256 × 250 mm`), then renders a 4-angle studio preview.
- **Headless P1S Slicing (`slice_p1s.py`)**: Uses Bambu Studio CLI + resolved P1S profiles to output `*_p1s.gcode.3mf` with exact print time, filament grams, and layer counts.
- **Live Printer & 4-Color AMS Control (`p1s_printer.py`)**: Auto-discovers your P1S on LAN via SSDP, reads loaded AMS filament colors over TLS MQTT (`8883`), and uploads prints via FTPS (`990`).

## Tech Stack

- **CAD & Geometry**: Python 3, `build123d`, `manifold3d`, `trimesh`, `shapely`, `svgpathtools`, `vtracer`, `opencv-python-headless`, `numpy`
- **Rendering & Slicing**: Blender 5.3 (headless), Bambu Studio CLI, `Pillow`, `matplotlib`
- **Printer Telemetry & Control**: `paho-mqtt`, TLS MQTT, FTPS (`curl`), SSDP discovery

## Setup & Usage

1. **Clone the repository and create a virtual environment**:
   ```powershell
   python -m venv p1s-3d-studio\.venv
   p1s-3d-studio\.venv\Scripts\Activate.ps1
   pip install build123d manifold3d trimesh shapely svgpathtools rtree fonttools Pillow matplotlib numpy networkx lxml vtracer opencv-python-headless scikit-image paho-mqtt
   ```

2. **Configure local environment variables**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` with your local printer IP, serial number, LAN access code (or leave blank to auto-discover via SSDP + `BambuStudio.conf`), and tool paths if non-default.

3. **Run the studio CLI tools (or let your AI agent run them via `AGENTS.md` / `GEMINI.md`)**:
   ```powershell
   # Convert a logo/image to a 2-color flush 3D model
   p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\image_to_3d.py p1s-3d-studio\inputs\logo.png --mode flush --width 80 --colors 2

   # Validate geometry and render a 4-angle preview
   p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\validate_and_preview.py p1s-3d-studio\exports\model.3mf

   # Slice headlessly for Bambu Lab P1S
   p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\slice_p1s.py p1s-3d-studio\exports\model.3mf --quality standard --material pla

   # Check live printer & 4-slot AMS status
   p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\p1s_printer.py status
   ```

## Example Previews

| Model | 4-Angle Studio Preview |
| --- | --- |
| Parametric Desk Dock | ![Desk Dock Preview](p1s-3d-studio/previews/ulanzi_wm10_dock_single_preview.png) |
| Student Desk Nameplate | ![Nameplate Preview](p1s-3d-studio/previews/student_desk_nameplate_assembled_preview.png) |
| Company Wax Seal | ![Wax Seal Preview](p1s-3d-studio/previews/company_seal_25mm_final_preview.png) |
