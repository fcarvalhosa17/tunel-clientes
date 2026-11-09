; Instalador .exe do tunel-clientes (Inno Setup 6). Gerar com installer\gerar_setup.ps1.
; Instala só para o usuário atual: sem administrador, registro em HKCU.

#define Versao "1.0.0"

[Setup]
AppId={{6B0E8C1E-3F5A-4C55-9D2B-7A1F0C9E4D21}
AppName=Tunel Clientes
AppVersion={#Versao}
AppPublisher=CAM
DefaultDirName={localappdata}\tunel-clientes
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=tunel-clientes-setup-{#Versao}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Tunel Clientes
CloseApplications=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "..\dist\tunel_host.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\extension\*"; DestDir: "{app}\extension"; Flags: ignoreversion recursesubdirs
Source: "..\clientes.example.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "instalar.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "desinstalar.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Run]
; Registra o host no Chrome/Brave, cria o clientes.json e pede a senha do cam (janela de console visível).
Filename: "powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""$env:TUNEL_SETUP='1'; & '{app}\instalar.ps1' -Exe '{app}\tunel_host.exe'"""; \
  StatusMsg: "Registrando no Chrome e no Brave e cadastrando a senha..."; Flags: waituntilterminated
Filename: "{app}\extension"; Description: "Abrir a pasta da extensão (para carregar no navegador)"; \
  Flags: postinstall shellexec skipifsilent nowait

[UninstallRun]
; Remove o registro e pergunta sobre credenciais e dados.
Filename: "powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\desinstalar.ps1"" -PeloSetup"; \
  RunOnceId: "DesinstalarTunel"; Flags: waituntilterminated

[UninstallDelete]
; manifesto gerado pelo instalar.ps1 (não é arquivo do pacote)
Type: files; Name: "{app}\com.cam.tunel_clientes.json"
Type: dirifempty; Name: "{app}"

[Code]
// Um host em execução trava o tunel_host.exe; encerra antes de copiar.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Codigo: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM tunel_host.exe', '', SW_HIDE, ewWaitUntilTerminated, Codigo);
  Result := '';
end;
