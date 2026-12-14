# Build a Windows executable with PyInstaller. Run on Windows 10/11 in PowerShell.
# The artifact is not smoke-tested by this script: launch it and verify the app
# window and the local API before distributing it.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

python -m pip install --upgrade pip
python -m pip install -e ".[desktop,packaging]"

Remove-Item -Recurse -Force build, dist, release -ErrorAction SilentlyContinue

pyinstaller --noconfirm --clean --windowed `
  --name "QUADTON NOVA" `
  --add-data "config;config" `
  --collect-submodules uvicorn `
  --collect-submodules sqlalchemy.dialects.sqlite `
  packaging/desktop_entry.py

New-Item -ItemType Directory -Force release | Out-Null
Compress-Archive -Path "dist/QUADTON NOVA" -DestinationPath "release/quadton-nova-windows.zip" -Force

Write-Host "Built dist/QUADTON NOVA and release/quadton-nova-windows.zip"
Write-Host "Run the executable on this machine before publishing the release."
