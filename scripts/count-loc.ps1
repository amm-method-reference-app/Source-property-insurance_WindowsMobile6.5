# Reproducible line counts. "code lines" = non-blank lines that are not comment-only.
# Comment-only rules: Python/PowerShell '#', SQL '--', C#/Java '//' and lines inside /* ... */ blocks.
# Groups: Client application (the mobile app) / Backend (shared PINS Python backend, unchanged) / Tests (client self-test + backend tests) / QA tooling / SQL / Scripts / Project files.
# The scale figure follows the other PINS repos: application + tests code lines, where application = client + backend.
param([switch]$Inventory)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
function Measure-File([string]$path, [string]$kind) {
    $lines = [IO.File]::ReadAllLines($path); $code = 0; $inBlock = $false
    foreach ($l in $lines) {
        $t = $l.Trim(); if ($t -eq '') { continue }
        if ($inBlock) { if ($t -match '\*/$') { $inBlock = $false }; continue }
        switch ($kind) {
            'hash' { if ($t.StartsWith('#')) { continue } }
            'sql'  { if ($t.StartsWith('--')) { continue } }
            'slash' { if ($t.StartsWith('//')) { continue }; if ($t.StartsWith('/*')) { if ($t -notmatch '\*/$') { $inBlock = $true }; continue } }
        }
        $code++
    }
    [pscustomobject]@{ Physical = $lines.Count; Code = $code }
}$groups = @(
    @{ Name = 'Client application (C#)'; Files = (Get-ChildItem "$root\src" -Recurse -Filter *.cs); Kind = 'slash' },
    @{ Name = 'Backend application (Python, shared)'; Files = (Get-ChildItem "$root\backend" -Recurse -Filter *.py); Kind = 'hash' },
    @{ Name = 'Tests (client self-test + backend Python tests)'; Files = @(Get-ChildItem "$root\tests" -Recurse -Include *.cs,*.py); Kind = 'mixed' },
    @{ Name = 'QA tooling (Python + C# stub)'; Files = (Get-ChildItem "$root\tools" -Recurse -Include *.py,*.cs); Kind = 'mixed' },
    @{ Name = 'SQL schema'; Files = (Get-ChildItem "$root\db" -Filter *.sql); Kind = 'sql' },
    @{ Name = 'Scripts (PowerShell)'; Files = (Get-ChildItem "$root\scripts" -Filter *.ps1); Kind = 'hash' },
    @{ Name = 'Project files (csproj, sln)'; Files = @(Get-ChildItem "$root\src" -Recurse -Include *.csproj,*.sln); Kind = 'none' }
)

function Kind-Of($file, $kind) { if ($kind -ne 'mixed') { return $kind }; if ($file.Extension -eq '.py') { return 'hash' } else { return 'slash' } }
$rows = @(); $detail = @()
foreach ($g in $groups) {
    $p = 0; $c = 0
    foreach ($f in $g.Files) { $m = Measure-File $f.FullName (Kind-Of $f $g.Kind); $p += $m.Physical; $c += $m.Code; $detail += [pscustomobject]@{ Group = $g.Name; File = $f.FullName.Substring($root.Length + 1); Physical = $m.Physical; Code = $m.Code } }
    $rows += [pscustomobject]@{ Group = $g.Name; Files = @($g.Files).Count; Physical = $p; Code = $c }
}
$rows | Format-Table -AutoSize
$client = ($rows | Where-Object { $_.Group -like 'Client*' }).Code
$backend = ($rows | Where-Object { $_.Group -like 'Backend*' }).Code
$tests = ($rows | Where-Object { $_.Group -like 'Tests*' }).Code
Write-Host ("Application + tests code lines (the scale figure): {0}  (client {1}, backend {2}, tests {3})" -f ($client + $backend + $tests), $client, $backend, $tests)
Write-Host ("Client code lines alone: {0}   (the part written for this edition)" -f $client)
if ($Inventory) { $detail | Sort-Object Group, File | Format-Table -AutoSize }
