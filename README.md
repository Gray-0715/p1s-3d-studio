# P1S 3D Studio — AI Agent Skills, Blender MCP & Bambu Lab P1S Pipeline

**Give your AI coding agents (Antigravity, T3 Code, Claude Code, OpenAI Codex, Gemini CLI, Cursor) a complete 3D design, Blender MCP, visual validation, slicing, and printing studio for a Bambu Lab P1S Combo (0.4 mm nozzle + 4-color AMS).**

Talk to your agent in plain English — *"Make me a desk dock for my wireless mic"*, *"Turn this logo into a 2-color flush keychain"*, or *"Sculpt a stylized desk mascot in Blender"* — and go from prompt to validated, visually inspected, sliced, and printed 3D objects.

---

## What's Inside

```text
p1s-3d-studio/
├── skills/
│   └── p1s-3d-studio/SKILL.md          # Cross-agent Skill loaded by Antigravity, Codex, Claude Code, T3 Code
├── mcp/
│   ├── mcp_config.example.json         # Blender MCP config (Antigravity / T3 Code / Claude / Cursor)
│   ├── codex_config.example.toml       # Blender MCP config (OpenAI Codex)
│   └── README.md                       # Step-by-step Blender MCP setup guide
├── blender_addon/
│   └── blender_mcp.py                  # Blender 5.x add-on bridge for mcp-for-blender
├── AGENTS.md                           # Master autonomous 3D pipeline & safety rules (universal)
├── GEMINI.md                           # Gemini / Antigravity workspace rules
├── install.ps1                         # One-command Windows setup (venv + Skill + .env)
├── .env.example                        # Optional local printer & tool path overrides
└── p1s-3d-studio/
    ├── requirements.txt                # Full CAD/mesh/vision/MQTT Python stack
    ├── tools/
    │   ├── image_to_3d.py              # PNG/JPG/SVG → raised logo, flush inlay, cutout, relief, lithophane
    │   ├── validate_and_preview.py     # Watertight/manifold/Z=0/volume check + 4-angle studio PNG render
    │   ├── slice_p1s.py                # Headless Bambu Studio CLI slicer for P1S (0.4 mm + 4-color AMS)
    │   └── p1s_printer.py              # SSDP discovery, live TLS MQTT telemetry/AMS, FTPS print upload
    ├── profiles/                       # Resolved Bambu Studio JSON profiles (P1S 0.4 mm, PLA/PETG, Draft–Fine)
    ├── scripts/                        # Example parametric build123d scripts
    ├── inputs/                         # Example reference files
    ├── previews/                       # Example 4-angle studio preview renders
    └── exports/                        # Example print-ready .stl, .3mf, .step, and sliced .gcode.3mf files
```

---

## How the Pipeline Works

1. **Automatic Engine Routing** (`AGENTS.md` + `skills/p1s-3d-studio/SKILL.md`):
   - **Functional / Mechanical / Parametric Parts** → `build123d` Python CAD scripts with editable dimensions and tight FDM clearances.
   - **Logos / Icons / Photos** → `image_to_3d.py` (multi-color flush inlays, raised plaques, cutouts, reliefs, lithophanes) matched to live AMS filament slots.
   - **Organic / Sculpted / Artistic Models** → Live **Blender 5.3** control via **Blender MCP** (`mcp-for-blender`) or headless Blender scripts.
2. **Mandatory 4-Angle Visual Self-Check** (`validate_and_preview.py`):
   - Checks watertightness, manifold integrity, `Z = 0` bed seating, and P1S build volume (`256 × 256 × 250 mm`).
   - Renders a 4-angle studio preview PNG that the AI agent **must visually inspect** before presenting the design to you.
3. **Strict Printer Safety Gate**:
   - The agent **never** slices, heats, moves, or starts the physical printer until you explicitly approve the preview and authorize printing (e.g., `"print it"`).
4. **Headless Slicing & Wi-Fi Printing** (`slice_p1s.py` + `p1s_printer.py`):
   - Slices with Bambu Studio CLI and reports exact print time, filament grams, and layer count.
   - Uploads and starts prints via local LAN FTPS (`990`) + TLS MQTT (`8883`), or hands off cleanly to Bambu Studio in Cloud Mode.

---

## Quick Start (Windows)

### 1. Clone & Run the Setup Script

```powershell
git clone https://github.com/Gray-0715/p1s-3d-studio.git
cd p1s-3d-studio
.\install.ps1
```

`install.ps1` will:
- Create `p1s-3d-studio\.venv` and install all packages from `p1s-3d-studio/requirements.txt`
- Install the cross-agent Skill into `~/.agents/skills/p1s-3d-studio/SKILL.md` pointing to your local `AGENTS.md`
- Create `.env` from `.env.example` (leave printer fields blank to auto-discover via LAN SSDP + `BambuStudio.conf`)

### 2. Enable Blender MCP (All Agents)

Follow [`mcp/README.md`](mcp/README.md):
1. In **Blender 5.x**, install [`blender_addon/blender_mcp.py`](blender_addon/blender_mcp.py) via **Edit → Preferences → Add-ons → Install from Disk...** and enable **MCP for Blender**.
2. Add the `blender` MCP server (`uvx mcp-for-blender`) to your agent config using [`mcp/mcp_config.example.json`](mcp/mcp_config.example.json) or [`mcp/codex_config.example.toml`](mcp/codex_config.example.toml).

### 3. Manual CLI Usage (Optional)

```powershell
# Convert a logo/image into a 2-color flush 3D model
p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\image_to_3d.py p1s-3d-studio\inputs\logo.png --mode flush --width 80 --colors 2

# Validate geometry and render a 4-angle preview
p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\validate_and_preview.py p1s-3d-studio\exports\model.3mf

# Slice headlessly for Bambu Lab P1S
p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\slice_p1s.py p1s-3d-studio\exports\model.3mf --quality standard --material pla

# Check live printer & 4-slot AMS status
p1s-3d-studio\.venv\Scripts\python.exe p1s-3d-studio\tools\p1s_printer.py status
```

---

## Tech Stack

- **Agent Integration**: Cross-agent Skill (`SKILL.md`), `AGENTS.md` / `GEMINI.md`, Blender MCP (`mcp-for-blender` + `blender_mcp.py`)
- **CAD & Geometry**: Python 3, `build123d`, `manifold3d`, `trimesh`, `shapely`, `svgpathtools`, `vtracer`, `opencv-python-headless`, `numpy`
- **Rendering & Slicing**: Blender 5.3, Bambu Studio CLI, `Pillow`, `matplotlib`
- **Printer Telemetry & Control**: `paho-mqtt`, TLS MQTT (`8883`), FTPS (`990`), LAN SSDP discovery

---

## Example Previews

| Model | 4-Angle Studio Preview |
| --- | --- |
| Parametric Desk Dock | ![Desk Dock Preview](p1s-3d-studio/previews/ulanzi_wm10_dock_single_preview.png) |
| Student Desk Nameplate | ![Nameplate Preview](p1s-3d-studio/previews/student_desk_nameplate_assembled_preview.png) |
| Company Wax Seal | ![Wax Seal Preview](p1s-3d-studio/previews/company_seal_25mm_final_preview.png) |

## Credits

- Blender MCP bridge (`blender_addon/blender_mcp.py` & `mcp-for-blender`) by [Siddharth Ahuja (`ahujasid/blender-mcp`)](https://github.com/ahujasid/blender-mcp).
