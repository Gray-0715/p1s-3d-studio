<#
.SYNOPSIS
    Installs the P1S 3D Studio Python environment and registers the p1s-3d-studio Agent Skill.
.DESCRIPTION
    1. Creates p1s-3d-studio\.venv and installs p1s-3d-studio\requirements.txt
    2. Copies skills\p1s-3d-studio\SKILL.md to ~\.agents\skills\p1s-3d-studio\SKILL.md
       with the absolute path to this clone's AGENTS.md wired in automatically
    3. Creates .env from .env.example if not already present
#>
[CmdletBinding()]
param(
    [switch]$SkipVenv,
    [switch]$SkipSkill
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$StudioRoot = Join-Path $RepoRoot "p1s-3d-studio"
$VenvDir = Join-Path $StudioRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$Requirements = Join-Path $StudioRoot "requirements.txt"

Write-Host "==> P1S 3D Studio Setup ($RepoRoot)" -ForegroundColor Cyan

if (-not $SkipVenv) {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "Creating Python virtual environment at $VenvDir ..."
        python -m venv $VenvDir
    }
    Write-Host "Installing CAD & studio Python packages..."
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r $Requirements
}

if (-not $SkipSkill) {
    $SkillDestDir = Join-Path $env:USERPROFILE ".agents\skills\p1s-3d-studio"
    New-Item -ItemType Directory -Force -Path $SkillDestDir | Out-Null
    $SkillSrc = Join-Path $RepoRoot "skills\p1s-3d-studio\SKILL.md"
    $SkillContent = (Get-Content $SkillSrc -Raw).Replace("<STUDIO_REPO_ROOT>/AGENTS.md", (Join-Path $RepoRoot "AGENTS.md"))
    Set-Content -Path (Join-Path $SkillDestDir "SKILL.md") -Value $SkillContent -Encoding UTF8
    Write-Host "Installed Agent Skill -> $SkillDestDir\SKILL.md" -ForegroundColor Green
}

$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created .env from .env.example (edit if you want to pin printer IP/credentials)." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Next step — enable Blender MCP (optional, for organic/sculpted 3D models):" -ForegroundColor Cyan
Write-Host "  1. In Blender 5.x: Edit -> Preferences -> Add-ons -> Install from Disk -> blender_addon\blender_mcp.py"
Write-Host "  2. Add mcp\mcp_config.example.json (or mcp\codex_config.example.toml) to your agent's MCP config."
Write-Host "Done!" -ForegroundColor Green
