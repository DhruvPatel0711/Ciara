# One-command local start: builds the UI if needed, then runs the backend, which serves it on http://127.0.0.1:8010.
# Needs uv and Node 24 on PATH. Pass -Rebuild after pulling frontend changes.
param([switch]$Rebuild)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

if ($Rebuild -or -not (Test-Path "$root\frontend\dist\index.html")) {
    Push-Location "$root\frontend"
    try {
        npm ci; if ($LASTEXITCODE) { throw 'npm ci failed' }
        npm run build; if ($LASTEXITCODE) { throw 'frontend build failed' }
    } finally { Pop-Location }
}

Push-Location "$root\backend"
try {
    uv sync; if ($LASTEXITCODE) { throw 'uv sync failed' }
    Write-Host 'Ciara: http://127.0.0.1:8010'
    uv run ciara
} finally { Pop-Location }
