# Run in PowerShell on a computer with local Docker Desktop and Python 3.10+.
# The Python driver validates a local Docker endpoint and never reads .env.
$ErrorActionPreference = 'Stop'
$DriverPath = Join-Path $PSScriptRoot 'run_postgres_sandbox.py'
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $DriverPath @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $DriverPath @args
} else {
    throw 'Python is unavailable. PostgreSQL verification was not executed.'
}
exit $LASTEXITCODE

