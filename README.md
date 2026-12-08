# P1S 3D Studio

An end-to-end autonomous 3D CAD design, visual validation, headless slicing, and LAN/AMS printing studio built for the **Bambu Lab P1S Combo** (0.4 mm nozzle + 4-color AMS).

## Key Features

- **Parametric CAD & Logo-to-3D Pipeline**: Generate watertight, print-ready `.stl`, `.step`, and multi-color `.3mf` models using `build123d`, `manifold3d`, `shapely`, and `trimesh`.
- **Image & SVG Conversion (`image_to_3d.py`)**: Convert logos, icons, and photos into raised multi-color plaques, flush face-down inlays, cutouts, reliefs, or lithophanes.
- **Automated Geometry Validation & 4-Angle Previews (`validate_and_preview.py`)**: Verifies watertightness, manifold integrity, `Z = 0` bed seating, and P1S build volume (`256 × 256 × 250 mm`) while rendering 4-angle contact sheets via Blender 5.3 headless (with `matplotlib` fallback).
- **Headless Bambu Studio Slicing (`slice_p1s.py`)**: Resolves BBL JSON profile inheritance chains and slices `.stl` / `.3mf` files into `*_p1s.gcode.3mf` with exact time, filament weight, and layer estimates.
- **LAN Printer & 4-Color AMS Control (`p1s_printer.py`)**: Auto-discovers the P1S via SSDP, inspects live telemetry and loaded AMS spools over TLS MQTT (`8883`), and uploads/starts prints via FTPS (`990`) or hands off to Bambu Studio.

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

3. **Run the studio CLI tools**:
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

## Screenshots

_Placeholder: Add 4-angle preview renders and physical print photos here (e.g., from `p1s-3d-studio/previews/`)._

| Model | Preview |
| --- | --- |
| Parametric Desk Dock | `![Desk Dock Preview](p1s-3d-studio/previews/ulanzi_wm10_dock_single_preview.png)` |
| Student Desk Nameplate | `![Nameplate Preview](p1s-3d-studio/previews/student_desk_nameplate_assembled_preview.png)` |
| Company Wax Seal | `![Wax Seal Preview](p1s-3d-studio/previews/company_seal_25mm_final_preview.png)` |
