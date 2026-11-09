# Gera dist\tunel-clientes-setup-<versão>.exe com o Inno Setup 6. Rode antes o host\build.ps1.
# Inno Setup: winget install --id JRSoftware.InnoSetup -e --scope user
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
if (-not (Test-Path "$raiz\dist\tunel_host.exe")) { throw "Falta dist\tunel_host.exe. Rode host\build.ps1 antes." }

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 não encontrado. Instale com: winget install --id JRSoftware.InnoSetup -e --scope user" }

& $iscc "$PSScriptRoot\tunel-clientes.iss"
if ($LASTEXITCODE -ne 0) { throw "ISCC falhou" }
Get-ChildItem "$raiz\dist\tunel-clientes-setup-*.exe" | Select-Object Name, Length
