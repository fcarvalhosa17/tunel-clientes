"""Tudo que e especifico de Windows fica aqui.
Para Linux/macOS: criar plataforma_linux.py / plataforma_macos.py com as mesmas
funcoes e escolher o modulo em config.py (ponytail: seletor so quando existir 2a plataforma).
"""
import os
import sys

PASTA_DADOS = "tunel-clientes"


def dados_dir():
    """%APPDATA%\\tunel-clientes (criada se nao existir)."""
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    pasta = os.path.join(base, PASTA_DADOS)
    os.makedirs(pasta, exist_ok=True)
    return pasta


def abrir_stdio():
    """(entrada, saida) binarios do native messaging.
    Com PyInstaller --noconsole sys.stdin/sys.stdout sao None; por isso pegamos os
    handles herdados do navegador direto pelo Win32."""
    try:
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        k32.GetStdHandle.restype = ctypes.c_void_p
        invalido = ctypes.c_void_p(-1).value
        h_in, h_out = k32.GetStdHandle(-10), k32.GetStdHandle(-11)
        if h_in in (None, 0, invalido) or h_out in (None, 0, invalido):
            raise OSError("handles padrao indisponiveis")
        fd_in = msvcrt.open_osfhandle(h_in, os.O_RDONLY | os.O_BINARY)
        fd_out = msvcrt.open_osfhandle(h_out, os.O_WRONLY | os.O_BINARY)
        return os.fdopen(fd_in, "rb"), os.fdopen(fd_out, "wb")
    except Exception:
        if sys.stdin is None or sys.stdout is None:
            raise
        return sys.stdin.buffer, sys.stdout.buffer


def preparar_keyring():
    """Fixa o backend Credential Manager (evita autodescoberta, que falha no .exe)."""
    import keyring
    from keyring.backends.Windows import WinVaultKeyring
    keyring.set_keyring(WinVaultKeyring())
