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
            "--add-data", "$radice\tidymycloud\base\fonts;tidymycloud\base\fonts",
            "--add-data", "$radice\tidymycloud\base\temi;tidymycloud\base\temi",
            "--add-data", "$radice\tidymycloud\programma.json;tidymycloud",
            "--add-data", "$radice\tidymycloud\lang;tidymycloud\lang",
            "--icon", "$build\tidymycloud.ico")
# finestra (senza console)
python -m PyInstaller @comuni --windowed --name TidyMyCloud "$build\TidyMyCloud.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (finestra) fallito" }
# terminale (console), nella stessa cartella: niente Qt, piccolo
python -m PyInstaller @comuni --console --onefile --exclude-module PyQt6 --name tidy-my-cloud `
    --distpath "$build\dist\TidyMyCloud" "$build\tidy_my_cloud_cli.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (terminale) fallito" }

# sessioni protette: cppcryptfs (cifra, stesso formato di gocryptfs) e l'installatore di Dokany (il driver),
# versioni fisse controllate con SHA256
$cpp = "$build\dist\TidyMyCloud\cppcryptfs"
New-Item -ItemType Directory -Force $cpp | Out-Null
$scarica = @(
    @("https://github.com/bailey27/cppcryptfs/releases/download/v1.4.5.2/cppcryptfs.exe", "cppcryptfs.exe",
      "e8721d8ad7f6c1c9c4b07442adf3a309e3e65516e1e9c579e1840817d4974b1f"),
    @("https://github.com/bailey27/cppcryptfs/releases/download/v1.4.5.2/cppcryptfsctl.exe", "cppcryptfsctl.exe",
      "587be2317a762ba8bc0f374cff97530d38bafa9db033ad7690a9dc521d2651f5"),
    @("https://github.com/dokan-dev/dokany/releases/download/v2.3.1.1000/Dokan_x64.msi", "Dokan_x64.msi",
      "69ff8cb37bfec3a75921c85ffd1c6370b50a9ec4ecef2cf3a009d488dcbf5465"),
    @("https://raw.githubusercontent.com/bailey27/cppcryptfs/v1.4.5.2/LICENSE.txt", "LICENSE-cppcryptfs.txt", ""),
    @("https://raw.githubusercontent.com/dokan-dev/dokany/v2.3.1.1000/license.lgpl.txt", "LICENSE-Dokany-LGPL.txt", ""),
    @("https://raw.githubusercontent.com/dokan-dev/dokany/v2.3.1.1000/license.mit.txt", "LICENSE-Dokany-MIT.txt", "")
)
foreach ($f in $scarica) {
    $dest = Join-Path $cpp $f[1]
    Invoke-WebRequest -Uri $f[0] -OutFile $dest -UseBasicParsing
    if ($f[2] -and (Get-FileHash $dest -Algorithm SHA256).Hash.ToLower() -ne $f[2]) { throw "SHA256 sbagliato: $($f[1])" }
}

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
