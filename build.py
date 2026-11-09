"""Gera o app e o pacote do sistema em que roda (rode em cada sistema). Uso: python build.py

Windows -> dist/tunel-clientes-<versao>-windows-setup.exe  (precisa do Inno Setup 6)
macOS   -> dist/tunel-clientes-<versao>-macos.dmg
Linux   -> dist/tunel-clientes-<versao>-linux-<arq>.tar.gz
"""
import os
import platform
import shutil
import subprocess
import sys

VERSAO = "2.0.0"
NOME = "Tunel Clientes"
RAIZ = os.path.dirname(os.path.abspath(__file__))
APP, DIST, BUILD = (os.path.join(RAIZ, p) for p in ("app", "dist", "build"))


def rodar(*cmd):
    print(">", " ".join(cmd))
    subprocess.run(cmd, check=True)


def pyinstaller():
    rodar(sys.executable, "-m", "pip", "install", "-r", os.path.join(RAIZ, "requirements.txt"), "pyinstaller", "pillow")
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", NOME,
        "--distpath", DIST, "--workpath", BUILD, "--specpath", BUILD, "--paths", APP,
        "--icon", os.path.join(APP, "icone.png"),  # pillow converte para .ico/.icns
        "--add-data", f"{os.path.join(APP, 'icone.png')}{os.pathsep}.",
        "--add-data", f"{os.path.join(APP, 'xterm')}{os.pathsep}xterm",  # terminal telnet, sem internet
        "--collect-submodules", "keyring.backends", "--copy-metadata", "keyring",
    ]
    if sys.platform == "darwin":
        args += ["--osx-bundle-identifier", "br.com.cam.tunelclientes"]
    rodar(*args, os.path.join(APP, "main.py"))


def enxugar():
    """Tira do pacote o que o app nao usa: simbolos de depuracao, QML e idiomas alem de pt-BR/en-US."""
    for pasta, dirs, arquivos in os.walk(DIST):
        if os.path.basename(pasta) == "PySide6" and "qml" in dirs:
            shutil.rmtree(os.path.join(pasta, "qml"))
            dirs.remove("qml")
        nome_pasta = os.path.basename(pasta)
        for a in arquivos:
            apagar = (
                ".debug." in a
                or (nome_pasta == "qtwebengine_locales" and a not in ("pt-BR.pak", "en-US.pak"))
                or (nome_pasta == "translations" and a.endswith(".qm") and "pt_BR" not in a)
            )
            if apagar:
                os.remove(os.path.join(pasta, a))


def pacote_windows():
    iscc = next((p for p in (
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
        os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe"),
    ) if os.path.isfile(p)), None)
    if not iscc:
        sys.exit("Inno Setup 6 não encontrado. Instale: winget install --id JRSoftware.InnoSetup -e --scope user")
    rodar(iscc, f"/DVersao={VERSAO}", os.path.join(RAIZ, "installer", "windows.iss"))


def pacote_macos():
    dmg = os.path.join(DIST, f"tunel-clientes-{VERSAO}-macos.dmg")
    rodar("hdiutil", "create", "-volname", NOME, "-srcfolder", os.path.join(DIST, f"{NOME}.app"),
          "-ov", "-format", "UDZO", dmg)


def pacote_linux():
    base = os.path.join(DIST, f"tunel-clientes-{VERSAO}-linux-{platform.machine()}")
    shutil.make_archive(base, "gztar", DIST, NOME)


if __name__ == "__main__":
    pyinstaller()
    enxugar()
    {"win32": pacote_windows, "darwin": pacote_macos}.get(sys.platform, pacote_linux)()
    print("Pronto. Veja a pasta dist/.")
