# Creates a demo database, seeds synthetic data and sets demo passwords. Needs Python 3 (or 2.7) only.
# Usage:  $env:PINS_DEMO_PASSWORD = '<choose a 10+ char password with letters and digits>' ; ./scripts/setup.ps1
param([string]$Db = (Join-Path $PSScriptRoot '..\data\pins-demo.db'), [int]$Customers = 120)
$ErrorActionPreference = 'Stop'
if (-not $env:PINS_DEMO_PASSWORD) { throw 'Set PINS_DEMO_PASSWORD first (it is not stored anywhere).' }
$env:PYTHONDONTWRITEBYTECODE = '1'
Push-Location (Join-Path $PSScriptRoot '..\backend')
try {
    foreach ($step in 'init', 'seed', 'provision') {
        $args2 = @('-I', '-c', "import sys; sys.path.insert(0,'.'); from pins import dbtool; sys.exit(dbtool.main(['$step','--db',r'$Db','--customers','$Customers']))")
        & python @args2
        if ($LASTEXITCODE -ne 0) { throw "dbtool $step failed" }
    }
} finally { Pop-Location }
Write-Host "Done. Start with: ./scripts/run.ps1 -Db $Db   (users demo01..demo12, demo05 is the administrator)"
