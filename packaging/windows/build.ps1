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
    Get-ChildItem dist\*.exe | ForEach-Object { "[build] installer=$($_.Name) bytes=$($_.Length)" }
} finally {
    Pop-Location
}
