# Makes the skills in ALWAYS-ON.md load in every Claude Code session.
# Copies ALWAYS-ON.md into the Claude config dir and imports it from CLAUDE.md.
# Safe to run twice. Usage: powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = 'Stop'
$dir = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { Join-Path $HOME '.claude' }
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item (Join-Path $PSScriptRoot 'ALWAYS-ON.md') (Join-Path $dir 'ALWAYS-ON.md') -Force

$md = Join-Path $dir 'CLAUDE.md'
$text = if (Test-Path $md) { Get-Content $md -Raw } else { '' }
if ($text -notmatch '(?m)^@ALWAYS-ON\.md\s*$') {
    if (Test-Path $md) { Copy-Item $md "$md.bak" -Force }
    # Append one line; never rewrite the file, so its encoding is left alone.
    $bytes = if (Test-Path $md) { [IO.File]::ReadAllBytes($md) } else { @() }
    $sep = if ($bytes.Length -and $bytes[-1] -ne 10) { "`n" } else { '' }
    [IO.File]::AppendAllText($md, "$sep@ALWAYS-ON.md`n", (New-Object Text.UTF8Encoding $false))
    Write-Host "Added @ALWAYS-ON.md to $md"
} else { Write-Host "$md already imports ALWAYS-ON.md" }

foreach ($s in 'caveman-token-optimizer', 'ponytail', 'antislop', 'stop-slop', 'humanizer') {
    if (-not (Test-Path (Join-Path $dir "skills\$s\SKILL.md"))) { Write-Warning "Skill '$s' is not in $dir\skills. Install it or remove it from ALWAYS-ON.md." }
}
Write-Host 'Done. Start a new Claude Code session to use it.'
