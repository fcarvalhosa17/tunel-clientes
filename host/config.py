"""clientes.json, defaults, e credenciais (keyring). Nenhuma senha e logada ou devolvida aqui."""
import ipaddress
import json
import os
import re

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


def _ler_bruto(faltando_ok=False):
    caminho = caminho_clientes()
    try:
        with open(caminho, encoding="utf-8-sig") as f:
            bruto = json.load(f)
    except FileNotFoundError:
        if faltando_ok:
            return {"defaults": {}, "clientes": []}
        raise ErroHost("clientes_json_invalido", f"Arquivo clientes.json não encontrado em {caminho}.")
    except (OSError, ValueError) as e:
        raise _invalido(str(e))
    if not isinstance(bruto, dict) or not isinstance(bruto.get("clientes"), list):
        raise _invalido("esperado objeto com a lista 'clientes'.")
    return bruto


def carregar():
    """-> (defaults efetivos, {id: cliente efetivo}). Relê o arquivo a cada chamada."""
    bruto = _ler_bruto()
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


# --- edicao de clientes pela extensao ---

ID_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# campos que o formulario controla; os demais (excluir, socks_port...) sao preservados na edicao
GERENCIADOS = ("id", "nome", "host", "port", "user", "auth", "identity_file", "subnets", "tags", "senha_propria")


def _cliente_valido(d):
    def erro(m):
        return ErroHost("cliente_invalido", m)

    if not isinstance(d, dict):
        raise erro("Dados do cliente inválidos.")
    txt = lambda k: str(d.get(k) or "").strip()
    c = {"id": txt("id")}
    if not ID_OK.match(c["id"]):
        raise erro("Id inválido: use letras, números, ponto, hífen ou sublinhado (até 64, sem espaço).")
    if txt("nome"):
        c["nome"] = txt("nome")
    c["host"] = txt("host")
    if not c["host"] or any(ch.isspace() for ch in c["host"]):
        raise erro("Informe o endereço do servidor (IP ou nome), sem espaços.")
    if txt("port"):
        try:
            c["port"] = int(txt("port"))
        except ValueError:
            raise erro("Porta deve ser número.")
        if not 1 <= c["port"] <= 65535:
            raise erro("Porta fora de 1-65535.")
    for k in ("user", "identity_file"):
        if txt(k):
            c[k] = txt(k)
    if txt("auth"):
        if txt("auth") not in ("senha", "chave"):
            raise erro("Autenticação deve ser 'senha' ou 'chave'.")
        c["auth"] = txt("auth")
    redes = []
    for s in d.get("subnets") or []:
        try:
            redes.append(str(ipaddress.IPv4Network(str(s).strip(), strict=False)))
        except ValueError:
            raise erro(f"Rede inválida: {s}. Use o formato 192.168.0.0/24.")
    if redes:  # vazio = herda defaults (qualquer IP)
        c["subnets"] = redes
    tags = [str(t).strip() for t in d.get("tags") or [] if str(t).strip()]
    if tags:
        c["tags"] = tags
    if d.get("senha_propria") is True:
        c["senha_propria"] = True
    return c


def _gravar(bruto):
    """Grava atomico: arquivo temporario na mesma pasta + replace."""
    caminho = caminho_clientes()
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(bruto, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, caminho)


def _indice(lista, cid):
    return next((i for i, c in enumerate(lista) if isinstance(c, dict) and str(c.get("id")) == cid), None)


def ler_cliente(cid):
    """Cliente como esta no arquivo (sem herdar defaults), para o formulario."""
    lista = _ler_bruto()["clientes"]
    i = _indice(lista, cid)
    if i is None:
        raise ErroHost("cliente_nao_encontrado", f"Cliente '{cid}' não existe no clientes.json.")
    return lista[i]


def salvar_cliente(dados, id_original=None):
    """Cria (sem id_original) ou edita. Devolve o id salvo."""
    bruto = _ler_bruto(faltando_ok=True)
    lista = bruto["clientes"]
    novo = _cliente_valido(dados)
    i = None
    if id_original:
        i = _indice(lista, id_original)
        if i is None:
            raise ErroHost("cliente_nao_encontrado", f"Cliente '{id_original}' não existe mais no clientes.json.")
    j = _indice(lista, novo["id"])
    if j is not None and j != i:
        raise ErroHost("cliente_invalido", f"Já existe um cliente com o id '{novo['id']}'.")
    if i is None:
        lista.append(novo)
    else:
        extras = {k: v for k, v in lista[i].items() if k not in GERENCIADOS}
        lista[i] = {**novo, **extras}
    _gravar(bruto)
    return novo["id"]


def remover_cliente(cid):
    bruto = _ler_bruto()
    i = _indice(bruto["clientes"], cid)
    if i is None:
        raise ErroHost("cliente_nao_encontrado", f"Cliente '{cid}' não existe no clientes.json.")
    del bruto["clientes"][i]
    _gravar(bruto)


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
