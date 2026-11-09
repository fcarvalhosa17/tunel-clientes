"""clientes.json, defaults, e credenciais (keyring). Nenhuma senha e logada ou devolvida aqui."""
import json
import os

import keyring
import keyring.errors

import plataforma_windows as plat

SERVICE_PADRAO = "tunel-clientes:padrao"
USER_FALLBACK = "cam"

DEFAULTS_PADRAO = {
    "user": USER_FALLBACK, "port": 22, "auth": "senha",
    "identity_file": None, "socks_port": 1080, "idle_minutes": 30,
    # com o cliente selecionado, qualquer IP vai pelo tunel, menos a faixa da VPN
    "subnets": ["0.0.0.0/0"], "excluir": ["10.255.0.0/16"],
}


class ErroHost(Exception):
    def __init__(self, codigo, mensagem, **extras):
        super().__init__(mensagem)
        self.codigo, self.mensagem, self.extras = codigo, mensagem, extras


def _invalido(msg):
    return ErroHost("clientes_json_invalido", f"clientes.json inválido: {msg}")


def caminho_clientes():
    return os.path.join(plat.dados_dir(), "clientes.json")


def _normalizar_numeros(d, ctx):
    for k in ("port", "socks_port", "idle_minutes"):
        try:
            d[k] = int(d[k])
        except (TypeError, ValueError):
            raise _invalido(f"{ctx}: campo '{k}' deve ser número.")
    for k in ("port", "socks_port"):
        if not 1 <= d[k] <= 65535:
            raise _invalido(f"{ctx}: '{k}' fora de 1-65535.")
    if d["auth"] not in ("senha", "chave"):
        raise _invalido(f"{ctx}: 'auth' deve ser 'senha' ou 'chave'.")


def carregar():
    """-> (defaults efetivos, {id: cliente efetivo}). Relê o arquivo a cada chamada."""
    caminho = caminho_clientes()
    try:
        with open(caminho, encoding="utf-8-sig") as f:
            bruto = json.load(f)
    except FileNotFoundError:
        raise ErroHost("clientes_json_invalido", f"Arquivo clientes.json não encontrado em {caminho}.")
    except (OSError, ValueError) as e:
        raise _invalido(str(e))
    if not isinstance(bruto, dict) or not isinstance(bruto.get("clientes"), list):
        raise _invalido("esperado objeto com a lista 'clientes'.")
    if not isinstance(bruto.get("defaults", {}), dict):
        raise _invalido("'defaults' deve ser objeto.")
    defaults = {**DEFAULTS_PADRAO, **bruto.get("defaults", {})}
    _normalizar_numeros(defaults, "defaults")
    clientes = {}
    for c in bruto["clientes"]:
        if not isinstance(c, dict) or not c.get("id") or not c.get("host"):
            raise _invalido("todo cliente precisa de 'id' e 'host'.")
        cid = str(c["id"])
        if cid in clientes:
            raise _invalido(f"id duplicado: {cid}.")
        ef = {**defaults, **c}
        ef["id"] = cid
        ef["nome"] = c.get("nome") or cid
        for k in ("subnets", "excluir"):
            if not isinstance(ef[k], list):
                raise _invalido(f"cliente {cid}: '{k}' deve ser lista.")
            ef[k] = [str(x) for x in ef[k]]
        ef["tags"] = list(c.get("tags") or [])
        ef["senha_propria"] = bool(c.get("senha_propria", False))
        _normalizar_numeros(ef, f"cliente {cid}")
        clientes[cid] = ef
    return defaults, clientes


def obter_cliente(cid):
    cliente = carregar()[1].get(cid)
    if cliente is None:
        raise ErroHost("cliente_nao_encontrado", f"Cliente '{cid}' não existe no clientes.json.")
    return cliente


# --- credenciais: UM unico par (service, username) para ler/gravar/checar/apagar ---

def _par(cliente):
    service = f"tunel-clientes:{cliente['id']}" if cliente["senha_propria"] else SERVICE_PADRAO
    return service, cliente["user"]


def par_credencial(cid=None):
    if cid is None:
        try:
            user = carregar()[0]["user"]
        except ErroHost:
            user = USER_FALLBACK
        return SERVICE_PADRAO, user
    return _par(obter_cliente(cid))


def senha_do_cliente(cliente):
    service, user = _par(cliente)
    return keyring.get_password(service, user)


def salvar_senha(cid, senha):
    service, user = par_credencial(cid)
    keyring.set_password(service, user, senha)


def tem_senha(cid):
    service, user = par_credencial(cid)
    return keyring.get_password(service, user) is not None


def apagar_senha(cid):
    service, user = par_credencial(cid)
    try:
        keyring.delete_password(service, user)
    except keyring.errors.PasswordDeleteError:
        pass  # ja nao existia: idempotente
