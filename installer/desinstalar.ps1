# Remove o host nativo do tunel-clientes (registro e arquivos) e, se você quiser, as credenciais e os dados.
# Uso: powershell -ExecutionPolicy Bypass -File installer\desinstalar.ps1
# -PeloSetup: chamado pelo desinstalador do .exe, que apaga a pasta do programa sozinho.
param([switch]$PeloSetup)
$ErrorActionPreference = "Stop"

$NOME_HOST = "com.cam.tunel_clientes"
$pastaInstalacao = Join-Path $env:LOCALAPPDATA "tunel-clientes"
$pastaDados = Join-Path $env:APPDATA "tunel-clientes"

foreach ($chave in @(
    "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$NOME_HOST",
    "HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\$NOME_HOST")) {
    if (Test-Path $chave) { Remove-Item $chave -Force; Write-Host "Registro removido: $chave" }
}

Get-Process tunel_host -ErrorAction SilentlyContinue | Stop-Process -Force
if (-not $PeloSetup -and (Test-Path $pastaInstalacao)) {
    Remove-Item $pastaInstalacao -Recurse -Force
    Write-Host "Arquivos removidos: $pastaInstalacao"
}

# Credenciais: todas as genéricas cujo alvo contém "tunel-clientes:" (padrão e senhas próprias).
$alvos = cmdkey /list | ForEach-Object {
    if ($_ -match 'target=(.*tunel-clientes:.*)$') { $Matches[1].Trim() }
}
if ($alvos) {
    Write-Host "Credenciais encontradas:"; $alvos | ForEach-Object { Write-Host "  $_" }
    $resp = Read-Host "Apagar essas credenciais do Gerenciador de Credenciais? (s/N)"
    if ($resp -match '^[sS]') {
        foreach ($a in $alvos) { cmdkey /delete:"$a" | Out-Null }
        Write-Host "Credenciais apagadas."
    }
}

if (Test-Path $pastaDados) {
    $resp = Read-Host "Apagar também clientes.json, known_hosts e logs em $pastaDados? (s/N)"
    if ($resp -match '^[sS]') { Remove-Item $pastaDados -Recurse -Force; Write-Host "Dados apagados." }
}

Write-Host "Desinstalado. Remova a extensão em chrome://extensions e brave://extensions."
