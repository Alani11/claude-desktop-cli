# Claude desktop Code tab in this terminal: chat, new chats, model/effort/permission pickers.
# First run creates a local .venv and installs Textual; later runs start immediately.
#   .\run.ps1              live view
#   .\run.ps1 --no-probe   skip the read-only claude CLI probe (no context/connectors)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "Setting up Python environment (first run)..."
    python -m venv (Join-Path $root ".venv")
    & $py -m pip install --disable-pip-version-check -q -r (Join-Path $root "requirements.txt")
}
$env:COLORTERM = "truecolor"
$env:PYTHONIOENCODING = "utf-8"
Push-Location $root
try { & $py -m cdcli @args } finally { Pop-Location }
