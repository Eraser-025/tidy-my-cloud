# Costruisce Tidy My Cloud per Windows: eseguibili (PyInstaller) e installatore (Inno Setup).
# Uso (dalla cartella del repository):  powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
# Richiede: Python 3.11+ con PyQt6 e PyInstaller; Inno Setup 6 (iscc) per l'installatore.
$ErrorActionPreference = "Stop"
$radice = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $radice
$versione = (Get-Content VERSION -Raw).Trim()
$build = Join-Path $radice "build\windows"
Remove-Item -Recurse -Force $build -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $build | Out-Null

$env:QT_QPA_PLATFORM = "offscreen"
python packaging\windows\icona.py 3-glitch "$build\tidymycloud.ico"
Remove-Item Env:QT_QPA_PLATFORM
# PyInstaller vuole un'estensione .py per lo script d'ingresso
Copy-Item tidy-my-cloud-gui "$build\TidyMyCloud.py"
Copy-Item tidy-my-cloud "$build\tidy_my_cloud_cli.py"

$comuni = @("--noconfirm", "--clean", "--distpath", "$build\dist", "--workpath", "$build\work", "--specpath", $build,
            "--paths", "$radice", "--add-data", "$radice\VERSION;.",
            "--add-data", "$radice\tidymycloud\icone;tidymycloud\icone",
            "--add-data", "$radice\tidymycloud\fonts;tidymycloud\fonts",
            "--icon", "$build\tidymycloud.ico")
# finestra (senza console)
python -m PyInstaller @comuni --windowed --name TidyMyCloud "$build\TidyMyCloud.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (finestra) fallito" }
# terminale (console), nella stessa cartella: niente Qt, piccolo
python -m PyInstaller @comuni --console --onefile --exclude-module PyQt6 --name tidy-my-cloud `
    --distpath "$build\dist\TidyMyCloud" "$build\tidy_my_cloud_cli.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (terminale) fallito" }

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) {
    $iscc = @("$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe",
              "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
              "$env:LOCALAPPDATA\Programs\Inno Setup 7\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($iscc -and (Test-Path $iscc)) {
    & $iscc "/DVersione=$versione" "/DSorgente=$build\dist\TidyMyCloud" "/DIcona=$build\tidymycloud.ico" `
        "/O$build" "packaging\windows\installatore.iss"
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup fallito" }
    Write-Host "Installatore: $build\TidyMyCloud-Setup-$versione.exe"
} else {
    Write-Host "Inno Setup non trovato: creati solo gli eseguibili in $build\dist\TidyMyCloud"
}
