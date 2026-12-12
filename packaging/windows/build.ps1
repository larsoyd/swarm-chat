# builds the frozen swarm.exe with pyinstaller, then the inno setup installer
param([string]$Version = "0.0.0")
$ErrorActionPreference = "Stop"
Push-Location (Resolve-Path "$PSScriptRoot\..\..")
try {
    New-Item -ItemType Directory -Force build | Out-Null
    Copy-Item swarm build\swarm.py
    python -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller packaging\windows\swarm.spec
    if ($LASTEXITCODE) { throw "[build] pyinstaller failed rc=$LASTEXITCODE" }
    $iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
    & $iscc /Qp "/DAppVersion=$Version" packaging\windows\swarm-chat.iss
    if ($LASTEXITCODE) { throw "[build] iscc failed rc=$LASTEXITCODE" }
    Copy-Item SKILL.md, README.md dist\swarm\
    python -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', 'dist/swarm')" "dist/swarm-chat-$Version-windows"
    if ($LASTEXITCODE) { throw "[build] portable skill archive rc=$LASTEXITCODE" }
    Get-ChildItem dist\*.exe, dist\*.zip | ForEach-Object { "[build] file=$($_.Name) bytes=$($_.Length)" }
} finally {
    Pop-Location
}
