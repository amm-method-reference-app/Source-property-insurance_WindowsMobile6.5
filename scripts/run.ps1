# Starts the PINS server on http://127.0.0.1:8085/ (loopback only).
param([string]$Db = (Join-Path $PSScriptRoot '..\data\pins-demo.db'), [int]$Port = 8085)
$ErrorActionPreference = 'Stop'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PINS_DB_PATH = (Resolve-Path $Db).Path
$env:PINS_PORT = "$Port"
Push-Location (Join-Path $PSScriptRoot '..\backend')
try { & python -I -c "import sys; sys.path.insert(0,'.'); from pins import server; server.main()" } finally { Pop-Location }
