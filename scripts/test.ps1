# Runs every check that can run on a Windows PC with Python 3 and the .NET Framework 3.5 compiler:
#   1. contract check of the C# client against the live backend (+ -Mutate proves the checker can fail)
#   2. the backend's own Python tests (unchanged copy of the PINS backend)
#   3. compile-only check of the C# sources (scripts/compile-check.ps1) - skipped with a message when the compiler is missing
param([switch]$Mutate)
$ErrorActionPreference = 'Stop'
$env:PYTHONDONTWRITEBYTECODE = '1'
$root = Join-Path $PSScriptRoot '..'
$m = @(); if ($Mutate) { $m = @('--mutate') }
& python -W ignore -I (Join-Path $root 'tools\qa\contract-check.py') @m; if ($LASTEXITCODE) { throw 'contract check failed' }
Push-Location (Join-Path $root 'tests\py'); try { & python -W ignore -I -m unittest discover -s . -p 'test_*.py'; if ($LASTEXITCODE) { throw 'backend python tests failed' } } finally { Pop-Location }
if (Test-Path 'C:\Windows\Microsoft.NET\Framework\v3.5\csc.exe') { & (Join-Path $PSScriptRoot 'compile-check.ps1'); if ($LASTEXITCODE) { throw 'compile check failed' } }
else { Write-Host 'Compile check skipped: the .NET Framework 3.5 C# compiler was not found.' }
Write-Host 'Reminder: nothing above runs the app on Windows Mobile. See docs/STATUS.md for what is and is not verified.'
