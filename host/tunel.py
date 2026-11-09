"""Tunel SSH (paramiko.Transport) + SOCKS5 local em 127.0.0.1. Nunca loga senha nem conteudo de trafego."""
import ipaddress
import logging
import os
import socket
import struct
import threading
import time

import paramiko

import hostkeys
from config import ErroHost

log = logging.getLogger("tunel")
TIMEOUT = 15
KEEPALIVE = 30


# ---------------------------------------------------------------- conexao SSH

def _escutar(porta):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)  # Windows: nao deixa outro processo "roubar" a porta
    if excl:
        s.setsockopt(socket.SOL_SOCKET, excl, 1)
    try:
        s.bind(("127.0.0.1", porta))
        s.listen(64)
    except OSError:
        s.close()
        raise ErroHost("porta_ocupada",
                       f"A porta SOCKS {porta} já está em uso por outro programa. "
                       "Feche o programa ou altere 'socks_port' no clientes.json.")
    return s


def _carregar_chave(caminho):
    for nome in ("Ed25519Key", "ECDSAKey", "RSAKey"):
        cls = getattr(paramiko, nome, None)
        if cls is None:
            continue
        try:
            return cls.from_private_key_file(caminho)
        except paramiko.PasswordRequiredException:
            raise ErroHost("autenticacao_falhou",
                           f"A chave {caminho} é protegida por senha (não suportado). Use chave sem passphrase ou ssh-agent.")
        except paramiko.SSHException:
            continue  # tipo errado, tenta o proximo
        except OSError as e:
            raise ErroHost("autenticacao_falhou", f"Não foi possível ler a chave {caminho}: {e.strerror}")
    raise ErroHost("autenticacao_falhou", f"Formato de chave não reconhecido: {caminho}")


def _chaves(c):
    """-> (lista de chaves a tentar, agente a fechar depois)."""
    if c.get("identity_file"):
        return [_carregar_chave(os.path.expandvars(os.path.expanduser(c["identity_file"])))], None
    chaves, agente = [], None
    try:
        agente = paramiko.Agent()
        chaves += agente.get_keys()
    except Exception:
        log.info("ssh-agent indisponível")
    for nome in ("id_ed25519", "id_ecdsa", "id_rsa"):
        p = os.path.join(os.path.expanduser("~"), ".ssh", nome)
        if os.path.isfile(p):
            try:
                chaves.append(_carregar_chave(p))
            except ErroHost as e:
                log.info("chave padrão ignorada (%s): %s", nome, e.mensagem)
    return chaves, agente


def _autenticar(transport, c, senha):
    user = c["user"]
    if c["auth"] == "senha":
        transport.auth_password(user, senha)  # so password; keyboard-interactive nao suportado
        return
    chaves, agente = _chaves(c)
    try:
        for chave in chaves:
            try:
                transport.auth_publickey(user, chave)
                return
            except paramiko.AuthenticationException:
                continue
    finally:
        if agente is not None:
            agente.close()
    raise ErroHost("autenticacao_falhou", "Nenhuma chave SSH foi aceita pelo servidor (ou nenhuma foi encontrada).")


def _conectar_ssh(c, senha):
    host, port = c["host"], c["port"]
    t0 = time.monotonic()
    try:
        sock = socket.create_connection((host, port), timeout=TIMEOUT)
    except socket.timeout:
        raise ErroHost("timeout", f"Tempo esgotado ({TIMEOUT}s) ao conectar em {host}:{port}.")
    except OSError as e:
        raise ErroHost("host_inacessivel", f"Não foi possível alcançar {host}:{port} ({e.strerror or e}).")

    transport = paramiko.Transport(sock, default_window_size=2 ** 21)
    expirou = threading.Event()

    def estourou():
        expirou.set()
        transport.close()

    # prazo total de 15 s cobrindo handshake + autenticacao (auth_password nao tem timeout proprio)
    timer = threading.Timer(max(1.0, TIMEOUT - (time.monotonic() - t0)), estourou)
    timer.daemon = True
    timer.start()
    try:
        transport.start_client(timeout=TIMEOUT)
        hostkeys.verificar_ou_gravar(host, port, transport.get_remote_server_key())
        _autenticar(transport, c, senha)
        if not transport.is_authenticated():
            raise paramiko.AuthenticationException("não autenticado")
    except ErroHost:
        transport.close()
        raise
    except Exception as e:
        transport.close()
        if expirou.is_set():
            raise ErroHost("timeout", f"Tempo esgotado ({TIMEOUT}s) ao negociar com {host}:{port}.")
        if isinstance(e, paramiko.AuthenticationException):
            raise ErroHost("autenticacao_falhou", f"Autenticação recusada por {host} para o usuário '{c['user']}'.")
        if isinstance(e, (paramiko.SSHException, EOFError, OSError)):
            raise ErroHost("host_inacessivel", f"Falha na negociação SSH com {host}:{port}: {e}")
        raise
    finally:
        timer.cancel()
    if expirou.is_set():  # timer disparou colado no sucesso
        transport.close()
        raise ErroHost("timeout", f"Tempo esgotado ({TIMEOUT}s) ao negociar com {host}:{port}.")
    transport.set_keepalive(KEEPALIVE)
    return transport


def abrir(cliente, senha, ao_encerrar):
    """Abre SSH + SOCKS. ao_encerrar(tunel, motivo) so e chamado em queda/ociosidade."""
    srv = _escutar(cliente["socks_port"])
    try:
        transport = _conectar_ssh(cliente, senha)
    except BaseException:
        srv.close()
        raise
    return Tunel(cliente, transport, srv, ao_encerrar)


# ---------------------------------------------------------------- SOCKS5

def _ler(sock, n):
    buf = b""
    while len(buf) < n:
        d = sock.recv(n - len(buf))
        if not d:
            raise ConnectionError("conexão encerrada")
        buf += d
    return buf


def _resp(codigo):
    return b"\x05" + bytes([codigo]) + b"\x00\x01\x00\x00\x00\x00\x00\x00"


def _codigo_socks(e):
    if isinstance(e, paramiko.ChannelException):
        # 1 proibido, 2 connect failed, 3 tipo desconhecido, 4 falta de recurso
        return {1: 0x02, 2: 0x05, 3: 0x03, 4: 0x01}.get(e.code, 0x01)
    return 0x04  # timeout/SSHException: host inalcancavel


class Tunel:
    def __init__(self, cliente, transport, srv, ao_encerrar):
        self.id = cliente["id"]
        self.socks_port = cliente["socks_port"]
        self.subnets = cliente["subnets"]
        self.excluir = cliente["excluir"]
        # SOCKS so libera IPv4 dentro de subnets e fora de excluir; loopback nunca
        self._redes = self._redes_de(self.subnets)
        self._fora = self._redes_de(self.excluir) + [ipaddress.IPv4Network("127.0.0.0/8")]
        self._idle = cliente["idle_minutes"] * 60
        self._transport, self._srv, self._ao_encerrar = transport, srv, ao_encerrar
        self._ult_ping = time.monotonic()
        self._fechado = threading.Event()
        self._lock = threading.Lock()
        self._conexoes = set()
        threading.Thread(target=self._aceitar, daemon=True).start()
        threading.Thread(target=self._vigiar, daemon=True).start()
        log.info("túnel ativo id=%s socks=%s", self.id, self.socks_port)

    def _redes_de(self, lista):
        redes = []
        for s in lista:
            try:
                redes.append(ipaddress.IPv4Network(s, strict=False))
            except ValueError:
                log.warning("rede inválida ignorada id=%s rede=%s", self.id, s)
        return redes

    def _permitido(self, ip):
        ip = ipaddress.IPv4Address(ip)
        return any(ip in r for r in self._redes) and not any(ip in r for r in self._fora)

    def ping(self):
        self._ult_ping = time.monotonic()

    def fechar(self, motivo=None):
        """Idempotente. Com motivo (queda/ociosidade) avisa o gerente; fechar manual nao avisa."""
        with self._lock:
            if self._fechado.is_set():
                return False
            self._fechado.set()
            conexoes = list(self._conexoes)
        for obj in (self._srv, self._transport, *conexoes):
            try:
                obj.close()
            except Exception:
                pass
        log.info("túnel encerrado id=%s motivo=%s", self.id, motivo or "manual")
        if motivo:
            self._ao_encerrar(self, motivo)
        return True

    def _vigiar(self):
        while not self._fechado.wait(2):
            if not self._transport.is_active():
                self.fechar("queda")
            elif self._idle > 0 and time.monotonic() - self._ult_ping > self._idle:
                self.fechar("ociosidade")

    def _reg(self, *objs):
        with self._lock:
            if self._fechado.is_set():
                return False
            self._conexoes.update(objs)
            return True

    def _unreg(self, *objs):
        with self._lock:
            self._conexoes.difference_update(objs)

    def _aceitar(self):
        self._srv.settimeout(1)
        while not self._fechado.is_set():
            try:
                cs, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._atender, args=(cs,), daemon=True).start()

    def _atender(self, cs):
        canal = None
        try:
            if not self._reg(cs):
                return
            cs.settimeout(TIMEOUT)
            ver, nmet = _ler(cs, 2)
            metodos = _ler(cs, nmet)
            if ver != 5 or 0 not in metodos:
                cs.sendall(b"\x05\xff")
                return
            cs.sendall(b"\x05\x00")
            ver, cmd, _, atyp = _ler(cs, 4)
            if atyp == 1:
                host = socket.inet_ntoa(_ler(cs, 4))
            elif atyp == 3:
                # ponytail: dominio recusado (nao da para checar a subnet de um nome resolvido no servidor)
                _ler(cs, _ler(cs, 1)[0] + 2)
                cs.sendall(_resp(0x02))
                return
            else:  # IPv6 (4) e demais: nao suportado
                if atyp == 4:
                    _ler(cs, 18)
                cs.sendall(_resp(0x08))
                return
            porta = struct.unpack(">H", _ler(cs, 2))[0]
            if cmd != 1:
                cs.sendall(_resp(0x07))
                return
            if not self._permitido(host):
                log.info("SOCKS recusado fora das redes do cliente destino=%s:%s", host, porta)
                cs.sendall(_resp(0x02))  # 0x02 = proibido pelas regras
                return
            try:
                canal = self._transport.open_channel("direct-tcpip", (host, porta), ("127.0.0.1", 0), timeout=TIMEOUT)
            except Exception as e:
                log.info("SOCKS falhou destino=%s:%s erro=%s", host, porta, type(e).__name__)
                cs.sendall(_resp(_codigo_socks(e)))
                return
            self._reg(canal)
            cs.sendall(_resp(0x00))
            cs.settimeout(None)
            self._retransmitir(cs, canal)
        except Exception:
            try:
                cs.sendall(_resp(0x01))
            except Exception:
                pass
        finally:
            self._unreg(cs, *([canal] if canal else []))
            for obj in (cs, canal):
                try:
                    obj and obj.close()
                except Exception:
                    pass

    @staticmethod
    def _retransmitir(cs, canal):
        def cliente_para_canal():
            try:
                while True:
                    d = cs.recv(32768)
                    if not d:
                        break
                    canal.sendall(d)
            except Exception:
                pass
            try:
                canal.shutdown_write()
            except Exception:
                pass

        t = threading.Thread(target=cliente_para_canal, daemon=True)
        t.start()
        try:
            while True:
                d = canal.recv(32768)
                if not d:
                    break
                cs.sendall(d)
        except Exception:
            pass
        try:
            cs.shutdown(socket.SHUT_WR)
        except Exception:
            pass
        t.join()
