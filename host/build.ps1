# Gera dist\tunel_host.exe (PyInstaller --onefile --noconsole). Rodar manualmente, no Windows.
$ErrorActionPreference = "Stop"
$pastaHost = $PSScriptRoot
$raiz = Split-Path $pastaHost -Parent

python -m pip install -r "$pastaHost\requirements.txt" pyinstaller
if ($LASTEXITCODE -ne 0) { throw "pip falhou" }

# .spec e work dir vao para build\ (ignorado no git)
python -m PyInstaller --noconfirm --clean --onefile --noconsole --name tunel_host `
    --distpath "$raiz\dist" --workpath "$raiz\build" --specpath "$raiz\build" `
    --paths "$pastaHost" `
    --hidden-import keyring.backends.Windows `
    --hidden-import win32ctypes.core `
    --hidden-import win32ctypes.pywin32.pywintypes `
    --hidden-import win32ctypes.pywin32.win32cred `
    --collect-submodules keyring.backends `
    --copy-metadata keyring `
    "$pastaHost\tunel_host.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }

Write-Host "OK: $raiz\dist\tunel_host.exe"
