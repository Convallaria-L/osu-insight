# Build the standalone Windows desktop build of osu-insight.
#
#   .\scripts\build_exe.ps1                # tests + bridge publish + PyInstaller
#   .\scripts\build_exe.ps1 -SkipTests     # skip pytest
#   .\scripts\build_exe.ps1 -SkipBridge    # reuse tools\osu-pp-bridge\publish
#   .\scripts\build_exe.ps1 -Zip           # also create dist\osu-insight-win64.zip
#
# Output: dist\osu-insight\osu-insight.exe (+ _internal) - copy the whole folder.

param(
    [switch]$SkipTests,
    [switch]$SkipBridge,
    [switch]$Zip
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "virtualenv not found: $python (create it and install the project first)"
}

if (-not $SkipTests) {
    Write-Host "== tests ==" -ForegroundColor Cyan
    & $python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "tests failed" }
}

$bridgeOut = Join-Path $root "tools\osu-pp-bridge\publish\osu-pp-bridge.exe"
if (-not $SkipBridge -or -not (Test-Path $bridgeOut)) {
    Write-Host "== publish osu-pp-bridge (self-contained win-x64) ==" -ForegroundColor Cyan
    $dotnet = Join-Path $env:LOCALAPPDATA "Microsoft\dotnet\dotnet.exe"
    if (-not (Test-Path $dotnet)) {
        $cmd = Get-Command dotnet -ErrorAction SilentlyContinue
        if ($cmd) { $dotnet = $cmd.Source }
    }
    if (-not (Test-Path $dotnet)) {
        throw "dotnet SDK not found. Install .NET 10 SDK, or run with -SkipBridge if tools\osu-pp-bridge\publish\osu-pp-bridge.exe already exists."
    }
    # The .NET 10 SourceLink target rejects 64-character Git object IDs.
    $sourceOptions = @()
    if ((Get-Command git -ErrorAction SilentlyContinue) -and
        (Test-Path (Join-Path $root ".git")) -and
        ((git rev-parse --show-object-format) -eq "sha256")) {
        $sourceOptions = @("-p:EnableSourceControlManagerQueries=false", "-p:EnableSourceLink=false")
    }
    & $dotnet publish tools\osu-pp-bridge\osu-pp-bridge.csproj @sourceOptions `
        -c Release -r win-x64 --self-contained true `
        -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true `
        -p:EnableCompressionInSingleFile=true -o tools\osu-pp-bridge\publish
    if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }
}

Write-Host "== pyinstaller ==" -ForegroundColor Cyan
& $python -m pip show pyinstaller *> $null
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "could not install pyinstaller" }
}
& $python -m PyInstaller osu-insight.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "pyinstaller failed" }

$dist = Join-Path $root "dist\osu-insight"
$exe = Join-Path $dist "osu-insight.exe"
if (-not (Test-Path $exe)) { throw "build output missing: $exe" }
# Ship the user-facing documentation (the README references docs/ images).
foreach ($docFile in @("README.md", "THIRD_PARTY_NOTICES.md", "LICENSE", "CHANGELOG.md")) {
    $source = Join-Path $root $docFile
    if (Test-Path $source) {
        Copy-Item $source (Join-Path $dist $docFile) -Force
    }
}
$docsSource = Join-Path $root "docs"
$docsTarget = Join-Path $dist "docs"
if (Test-Path $docsSource) {
    if (Test-Path $docsTarget) { Remove-Item $docsTarget -Recurse -Force }
    Copy-Item $docsSource $docsTarget -Recurse -Force
}
foreach ($extraDir in @("licenses")) {
    $src = Join-Path $root $extraDir
    $dst = Join-Path $dist $extraDir
    if (Test-Path $src) {
        if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
        Copy-Item $src $dst -Recurse -Force
    }
}

$size = (Get-ChildItem $dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Built: {0} ({1:N0} MB)" -f $exe, $size) -ForegroundColor Green

if ($Zip) {
    $zipPath = Join-Path $root "dist\osu-insight-win64.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    Write-Host "== zip ==" -ForegroundColor Cyan
    Compress-Archive -Path (Join-Path $dist "*") -DestinationPath $zipPath -CompressionLevel Optimal
    $hash = Get-FileHash $zipPath -Algorithm SHA256
    "$($hash.Hash.ToLower())  osu-insight-win64.zip" |
        Set-Content (Join-Path $root "dist\osu-insight-win64.zip.sha256") -Encoding ASCII
    Write-Host ("Zipped: {0}" -f $zipPath) -ForegroundColor Green
}
