<#
.SYNOPSIS
    One-time setup after cloning: Python, UI packages, and the pre-push gate.
#>
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)

function Invoke-Checked {
    param([scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Failed: $Command" }
}

if (-not (Test-Path '.venv\Scripts\python.exe')) { Invoke-Checked { py -3.11 -m venv .venv } }
Invoke-Checked { .\.venv\Scripts\python.exe -m pip install -q -e '.[dev,ui]' }
Push-Location ui
try { Invoke-Checked { npm ci --no-audit --no-fund } } finally { Pop-Location }
Invoke-Checked { git config core.hooksPath .githooks }
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }

Write-Host 'Ready. The pre-push gate is on. Read CONTRIBUTING.md before your first branch.'
