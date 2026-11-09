"""Native messaging host: JSON com prefixo de 4 bytes little-endian em stdin/stdout.
Nao usa argv (o Chrome passa a origem da extensao como argumento; ignoramos).
Logs vao so para host.log; o stdout e exclusivo do protocolo.
"""
import json
import logging
import logging.handlers
import os
import struct
import sys
import threading

import config
import hostkeys
import plataforma_windows as plat
import tunel
from config import ErroHost

log = logging.getLogger("host")
MAX_ENTRADA = 1024 * 1024


def _iniciar_log():
    h = logging.handlers.RotatingFileHandler(
        os.path.join(plat.dados_dir(), "host.log"), maxBytes=512 * 1024, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    logging.getLogger("paramiko").setLevel(logging.WARNING)


class Gerente:
    """Um tunel por vez."""

    def __init__(self, emitir):
        self._emitir = emitir
        self._lock = threading.RLock()
        self._ativo = None

    def conectar(self, cid):
        cliente = config.obter_cliente(cid)
        senha = None
        if cliente["auth"] == "senha":
            senha = config.senha_do_cliente(cliente)
            if not senha:
                raise ErroHost("senha_nao_cadastrada", "Senha não cadastrada para este cliente. Cadastre a senha e tente de novo.")
        with self._lock:
            self.desconectar()
            self._ativo = tunel.abrir(cliente, senha, self._encerrado)
            t = self._ativo
        return {"id": t.id, "socks_port": t.socks_port, "subnets": t.subnets, "excluir": t.excluir}

    def desconectar(self):
        with self._lock:
            t, self._ativo = self._ativo, None
        if t:
            t.fechar()

    def _encerrado(self, t, motivo):
        with self._lock:
            if self._ativo is not t:
                return
            self._ativo = None
        self._emitir({"evento": "tunel_encerrado", "motivo": motivo, "id": t.id})

    def status(self):
        t = self._ativo
        return {"ativo": t.id if t else None, "socks_port": t.socks_port if t else None,
                "subnets": t.subnets if t else [], "excluir": t.excluir if t else []}

    def ping(self):
        t = self._ativo
        if t:
            t.ping()


# ---------------------------------------------------------------- comandos

def _id(req):
    v = req.get("id")
    return str(v) if v not in (None, "") else None


def _cmd_listar(g, req):
    defaults, clientes = config.carregar()
    return {
        "clientes": [{"id": c["id"], "nome": c["nome"], "host": c["host"], "tags": c["tags"], "subnets": c["subnets"],
                      "senha_propria": c["senha_propria"]} for c in clientes.values()],
        "defaults": {k: defaults[k] for k in ("user", "socks_port", "idle_minutes")},
    }


def _cmd_conectar(g, req):
    cid = _id(req)
    if cid is None:
        raise ErroHost("cliente_nao_encontrado", "Informe o id do cliente.")
    return g.conectar(cid)


def _cmd_desconectar(g, req):
    g.desconectar()
    return {}


def _cmd_ping(g, req):
    g.ping()
    return {}


def _cmd_salvar_senha(g, req):
    senha = req.get("senha")
    if not isinstance(senha, str) or not senha:
        raise ErroHost("erro_interno", "Campo 'senha' ausente ou vazio.")
    config.salvar_senha(_id(req), senha)
    return {}


def _cmd_tem_senha(g, req):
    return {"tem": config.tem_senha(_id(req))}


def _cmd_apagar_senha(g, req):
    config.apagar_senha(_id(req))
    return {}


def _cmd_esquecer_hostkey(g, req):
    cid = _id(req)
    if cid is None:
        raise ErroHost("cliente_nao_encontrado", "Informe o id do cliente.")
    c = config.obter_cliente(cid)
    hostkeys.esquecer(c["host"], c["port"])
    return {}


def _cmd_ler_cliente(g, req):
    cid = _id(req)
    if cid is None:
        raise ErroHost("cliente_nao_encontrado", "Informe o id do cliente.")
    return {"cliente": config.ler_cliente(cid)}


def _cmd_salvar_cliente(g, req):
    original = req.get("id_original")
    return {"id": config.salvar_cliente(req.get("cliente"), str(original) if original else None)}


def _cmd_remover_cliente(g, req):
    cid = _id(req)
    if cid is None:
        raise ErroHost("cliente_nao_encontrado", "Informe o id do cliente.")
    config.remover_cliente(cid)
    return {}


COMANDOS = {
    "ler_cliente": _cmd_ler_cliente,
    "salvar_cliente": _cmd_salvar_cliente,
    "remover_cliente": _cmd_remover_cliente,
    "listar": _cmd_listar,
    "conectar": _cmd_conectar,
    "desconectar": _cmd_desconectar,
    "status": lambda g, req: g.status(),
    "ping": _cmd_ping,
    "salvar_senha": _cmd_salvar_senha,
    "tem_senha": _cmd_tem_senha,
    "apagar_senha": _cmd_apagar_senha,
    "esquecer_hostkey": _cmd_esquecer_hostkey,
}


def responder(g, req):
    cmd = req.get("cmd") if isinstance(req, dict) else None
    try:
        fn = COMANDOS.get(cmd)
        if fn is None:
            raise ErroHost("erro_interno", f"Comando desconhecido: {cmd!r}.")
        log.info("cmd=%s id=%s", cmd, req.get("id"))  # nunca logar o req inteiro (tem senha)
        resp = {"cmd": cmd, "ok": True}
        resp.update(fn(g, req))
        return resp
    except ErroHost as e:
        log.warning("cmd=%s erro=%s", cmd, e.codigo)
        return {"cmd": cmd, "erro": e.codigo, "mensagem": e.mensagem, **e.extras}
    except Exception:
        log.exception("cmd=%s falha inesperada", cmd)
        return {"cmd": cmd, "erro": "erro_interno", "mensagem": "Erro interno do host. Veja host.log."}


# ---------------------------------------------------------------- protocolo

def _ler_msg(f):
    cab = f.read(4)
    if len(cab) < 4:
        return None
    n = struct.unpack("<I", cab)[0]
    if n > MAX_ENTRADA:
        log.error("mensagem de entrada grande demais (%s bytes); encerrando", n)
        return None
    corpo = f.read(n)
    return corpo if len(corpo) == n else None


def main():
    _iniciar_log()
    log.info("host iniciado")
    plat.preparar_keyring()
    entrada, saida = plat.abrir_stdio()
    # qualquer print/traceback esquecido nao pode corromper o canal binario
    sys.stdout = sys.stderr = open(os.devnull, "w")

    lock = threading.Lock()

    def enviar(obj):
        dados = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        with lock:
            saida.write(struct.pack("<I", len(dados)) + dados)
            saida.flush()

    def emitir(obj):  # chamado por threads: navegador pode ja ter ido embora
        try:
            enviar(obj)
        except Exception:
            log.warning("falha ao emitir evento")

    g = Gerente(emitir)
    try:
        while True:
            corpo = _ler_msg(entrada)
            if corpo is None:
                log.info("stdin fechado; encerrando")
                break
            try:
                req = json.loads(corpo.decode("utf-8"))
            except ValueError:
                enviar({"cmd": None, "erro": "erro_interno", "mensagem": "JSON de requisição inválido."})
                continue
            enviar(responder(g, req))
    except Exception:
        log.exception("loop principal falhou")
    finally:
        g.desconectar()
        log.info("host encerrado")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.getLogger("host").exception("falha fatal na inicialização")
        sys.exit(1)
