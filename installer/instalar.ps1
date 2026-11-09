# Instala o host nativo do tunel-clientes para Chrome e Brave (só usuário atual, HKCU).
# Uso: powershell -ExecutionPolicy Bypass -File installer\instalar.ps1 [-Exe caminho\tunel_host.exe]
param(
    [string]$Exe = (Join-Path (Split-Path $PSScriptRoot -Parent) "dist\tunel_host.exe")
)
$ErrorActionPreference = "Stop"
# pelo setup .exe a janela fecharia sem mostrar o erro
trap {
    Write-Host "ERRO: $_" -ForegroundColor Red
    if ($env:TUNEL_SETUP) { Read-Host "Pressione Enter para fechar" | Out-Null }
    exit 1
}

$NOME_HOST = "com.cam.tunel_clientes"
$ID_EXTENSAO = "immkmdiinfjbimgjppoccbigplfjgkci"
$raiz = Split-Path $PSScriptRoot -Parent
$pastaInstalacao = Join-Path $env:LOCALAPPDATA "tunel-clientes"
$pastaDados = Join-Path $env:APPDATA "tunel-clientes"
$exeDestino = Join-Path $pastaInstalacao "tunel_host.exe"
$manifesto = Join-Path $pastaInstalacao "$NOME_HOST.json"
$chavesRegistro = @(
    "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$NOME_HOST",
    "HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\$NOME_HOST"
)
$utf8SemBom = New-Object System.Text.UTF8Encoding $false

if (-not (Test-Path $Exe)) {
    throw "Não achei $Exe. Rode antes host\build.ps1 (ou passe -Exe com o caminho do tunel_host.exe)."
}

# 1. Executável (um host antigo em execução trava o arquivo)
New-Item -ItemType Directory -Force $pastaInstalacao | Out-Null
Get-Process tunel_host -ErrorAction SilentlyContinue | Stop-Process -Force
# rodando pelo setup .exe, o executável já está no destino
if ((Resolve-Path $Exe).Path -ne [System.IO.Path]::GetFullPath($exeDestino)) {
    Copy-Item $Exe $exeDestino -Force
    Write-Host "Executável copiado para $exeDestino"
}

# 2. Manifesto do host
$json = [ordered]@{
    name            = $NOME_HOST
    description     = "Tunel Clientes - host SSH/SOCKS5"
    path            = $exeDestino
    type            = "stdio"
    allowed_origins = @("chrome-extension://$ID_EXTENSAO/")
} | ConvertTo-Json
[System.IO.File]::WriteAllText($manifesto, $json, $utf8SemBom)
Write-Host "Manifesto gravado em $manifesto"

# 3. Registro para Chrome e Brave
foreach ($chave in $chavesRegistro) {
    New-Item -Path $chave -Force | Out-Null
    Set-Item -Path $chave -Value $manifesto
    Write-Host "Registrado: $chave"
}

# 4. clientes.json (não sobrescreve o existente)
New-Item -ItemType Directory -Force $pastaDados | Out-Null
$clientes = Join-Path $pastaDados "clientes.json"
if (Test-Path $clientes) {
    Write-Host "clientes.json já existe, mantido: $clientes"
} else {
    # repositório: exemplo na raiz; setup .exe: exemplo ao lado deste script
    $exemplo = @((Join-Path $PSScriptRoot "clientes.example.json"), (Join-Path $raiz "clientes.example.json")) |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    Copy-Item $exemplo $clientes
    Write-Host "clientes.json criado a partir do exemplo: $clientes"
}

# 5. Senha SSH padrão, gravada pelo próprio host no Gerenciador de Credenciais.
#    A senha vai só pelo stdin do host (protocolo native messaging), nunca por argumento, arquivo ou log.
function Ler-Exato([System.IO.Stream]$s, [int]$n) {
    $buf = New-Object byte[] $n
    $lidos = 0
    while ($lidos -lt $n) {
        $r = $s.Read($buf, $lidos, $n - $lidos)
        if ($r -le 0) { throw "O host encerrou sem responder. Veja $pastaDados\host.log" }
        $lidos += $r
    }
    return ,$buf
}

function Invoke-TunelHost([hashtable]$req) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo $exeDestino
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $corpo = $null
    try {
        $corpo = [System.Text.Encoding]::UTF8.GetBytes(($req | ConvertTo-Json -Compress))
        $entrada = $p.StandardInput.BaseStream
        $entrada.Write([BitConverter]::GetBytes([uint32]$corpo.Length), 0, 4)
        $entrada.Write($corpo, 0, $corpo.Length)
        $entrada.Flush()
        $saida = $p.StandardOutput.BaseStream
        $n = [BitConverter]::ToUInt32((Ler-Exato $saida 4), 0)
        return [System.Text.Encoding]::UTF8.GetString((Ler-Exato $saida $n)) | ConvertFrom-Json
    } finally {
        if ($corpo) { [Array]::Clear($corpo, 0, $corpo.Length) }
        $p.StandardInput.Close()  # stdin fechado = host encerra
        if (-not $p.WaitForExit(5000)) { $p.Kill() }
    }
}

$usuario = "cam"
try { $usuario = (Get-Content $clientes -Raw -Encoding UTF8 | ConvertFrom-Json).defaults.user } catch {}

$perguntar = $true
$tem = Invoke-TunelHost @{ cmd = "tem_senha" }
if ($tem.erro) {
    Write-Warning "Não consegui consultar a senha: $($tem.mensagem)"
} elseif ($tem.tem) {
    $resp = Read-Host "Já existe senha cadastrada para o usuário $usuario. Substituir? (s/N)"
    $perguntar = $resp -match '^[sS]'
}

if ($perguntar) {
    $segura = Read-Host "Senha SSH do usuário $usuario (Enter vazio pula)" -AsSecureString
    if ($segura.Length -eq 0) {
        Write-Host "Senha não cadastrada. Cadastre depois nas Configurações da extensão."
    } else {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($segura)
        try {
            # ponytail: string .NET é imutável e não dá para zerar; ela some quando o processo do instalador termina
            $r = Invoke-TunelHost @{ cmd = "salvar_senha"; senha = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
            $segura.Dispose()
        }
        if ($r.ok) { Write-Host "Senha cadastrada no Gerenciador de Credenciais (tunel-clientes:padrao, usuário $usuario)." }
        else { Write-Warning "Falha ao cadastrar a senha: $($r.mensagem)" }
    }
}

Write-Host ""
Write-Host "Pronto. ID da extensão esperado: $ID_EXTENSAO"
$pastaExtensao = Join-Path $pastaInstalacao "extension"
if (-not (Test-Path $pastaExtensao)) { $pastaExtensao = Join-Path $raiz "extension" }
Write-Host "Carregue (ou recarregue) a extensão sem compactação a partir de:"
Write-Host "  $pastaExtensao"
Write-Host "em chrome://extensions e brave://extensions, com o Modo do desenvolvedor ligado."
if ($env:TUNEL_SETUP) { Read-Host "Pressione Enter para fechar" | Out-Null }
