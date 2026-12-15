# Blender MCP Setup (`mcp-for-blender`)

This studio uses **[MCP for Blender](https://github.com/ahujasid/blender-mcp)** (`mcp-for-blender`) so any MCP-compatible AI agent (Antigravity, T3 Code, Claude Code, Claude Desktop, OpenAI Codex, Cursor) can inspect the live Blender scene, run Python directly inside Blender, render views, and build/sculpt organic 3D models.

## 1. Prerequisites

- **Blender 5.x** (tested with Blender 5.3)
- **`uv` / `uvx`** installed and on your `PATH` (`pip install uv` or `winget install astral-sh.uv`)

## 2. Install the Blender Add-on

1. Open **Blender**.
2. Go to **Edit → Preferences → Add-ons**.
3. Click the drop-down menu (top-right) → **Install from Disk...**
4. Select [`blender_addon/blender_mcp.py`](../blender_addon/blender_mcp.py).
5. Enable **Interface: MCP for Blender**.
6. In the 3D Viewport, press `N` to open the sidebar → open the **BlenderMCP** tab → click **Connect to MCP server** (default local socket port `9876`).

## 3. Connect Your AI Agent(s)

### Antigravity / T3 Code / Claude Desktop / Claude Code / Cursor

Merge [`mcp_config.example.json`](./mcp_config.example.json) into your agent's MCP configuration file:

```json
{
  "mcpServers": {
    "blender": {
      "command": "uvx",
      "args": ["mcp-for-blender"]
    }
  }
}
```

> **Windows tip:** If your agent does not inherit `PATH`, replace `"uvx"` with the full path to `uvx.exe` (for example, `C:/Users/<you>/AppData/Local/Programs/Python/Python312/Scripts/uvx.exe` or `C:/Users/<you>/.local/bin/uvx.exe`).

### OpenAI Codex

Append [`codex_config.example.toml`](./codex_config.example.toml) to `~/.codex/config.toml`:

```toml
[mcp_servers.blender]
command = "uvx"
args = ["mcp-for-blender"]
```

## 4. Available MCP Tools

Once connected, agents can call:
- `get_scene_info` — inspect objects, transforms, and collections in the open `.blend` scene
- `execute_blender_code` — run parametric or sculpting `bpy` Python scripts directly in Blender
- `look` — capture viewport renders for visual inspection
- `generate_3d` / `search_assets` / `import_asset` — generate or bring in organic 3D assets
- `get_addon_status` — verify the live Blender bridge is healthy
