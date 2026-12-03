$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Push-Location $ProjectRoot
try {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 .\scripts\run_simulation.py
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python .\scripts\run_simulation.py
    } else {
        throw 'Python 3.10+ is required. No packages or database are needed for the offline simulation.'
    }
    if ($LASTEXITCODE -ne 0) { throw "Offline validation failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
