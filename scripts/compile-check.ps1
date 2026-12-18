# Compile-only check of the portable part of PINS Mobile with the C# compiler that ships with the .NET Framework 3.5 on a desktop Windows PC.
# What it proves: the 12 portable source files are valid C# 2.0 (the compiler runs with /langversion:ISO-2) and their references to each other
#   and to System / System.Data / System.Drawing / System.Windows.Forms resolve against the DESKTOP framework.
# What it does NOT prove: that anything compiles against the .NET Compact Framework or Windows Mobile SDK (neither is installed here),
#   or that SqlCeStore.cs and Program.cs compile against the real System.Data.SqlServerCe (not installed). Pass 1 skips them; pass 2 type-checks them
#   against tools/qa/SqlCeStub.cs, a from-memory stand-in, which proves only internal consistency with that stub.
# The output assembly goes to a temporary folder and is never executed.
$ErrorActionPreference = 'Stop'
$src = Join-Path $PSScriptRoot '..\src\PinsMobile'
$csc = 'C:\Windows\Microsoft.NET\Framework\v3.5\csc.exe'
if (-not (Test-Path $csc)) { throw "C# 3.5 compiler not found at $csc (install the .NET Framework 3.5 feature)" }
$skip = @('SqlCeStore.cs', 'Program.cs')
$files = Get-ChildItem $src -Filter *.cs | Where-Object { $skip -notcontains $_.Name } | ForEach-Object { $_.FullName }
$out = Join-Path ([IO.Path]::GetTempPath()) ('pinsmobile-check-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $out | Out-Null
try {
    Write-Host ("Compiling {0} of {1} source files (skipped: {2})" -f $files.Count, (Get-ChildItem $src -Filter *.cs).Count, ($skip -join ', '))
    & $csc /nologo /target:library /langversion:ISO-2 /warn:4 /warnaserror- "/out:$out\PinsMobile.Portable.dll" /r:System.dll /r:System.Data.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll $files
    if ($LASTEXITCODE -ne 0) { throw "compile failed (exit $LASTEXITCODE)" }
    Write-Host 'PASS 1 COMPILED (portable subset, desktop framework, C# 2.0 language level). Not run.'
    $all = (Get-ChildItem $src -Filter *.cs | ForEach-Object { $_.FullName }) + (Join-Path $PSScriptRoot '..\tools\qa\SqlCeStub.cs')
    & $csc /nologo /target:library /langversion:ISO-2 /warn:4 "/out:$out\PinsMobile.WithStub.dll" /r:System.dll /r:System.Data.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll $all
    if ($LASTEXITCODE -ne 0) { throw "pass 2 failed (exit $LASTEXITCODE)" }
    Write-Host 'PASS 2 COMPILED (all 14 files against the from-memory SQL CE stub; proves nothing about the real SQL CE assembly). Not run.'
    $self = Join-Path $PSScriptRoot '..\tests\SelfTest\SelfTest.cs'
    & $csc /nologo /target:exe /langversion:ISO-2 /warn:4 "/out:$out\SelfTest.exe" /r:System.dll /r:System.Data.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll $files $self
    if ($LASTEXITCODE -ne 0) { throw "pass 3 failed (exit $LASTEXITCODE)" }
    Write-Host 'PASS 3 COMPILED (portable files + tests/SelfTest/SelfTest.cs as an executable). NOT RUN: this host blocks running freshly built programs.'
} finally { Remove-Item $out -Recurse -Force -ErrorAction SilentlyContinue }
