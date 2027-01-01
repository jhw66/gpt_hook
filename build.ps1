param([switch]$Release)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create .venv and install requirements.txt first.' }
$flags = @()
if ($Release) { $flags += '--release' }
& $python -B (Join-Path $PSScriptRoot 'packaging\build_windows.py') @flags
if ($LASTEXITCODE -ne 0) { throw 'Windows build failed' }
