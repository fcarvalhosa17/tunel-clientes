"""CSV -> clientes.json.  Uso: python tools/csv_para_json.py entrada.csv saida.json

Colunas (separadas por ','): id,nome,host,port,user,auth,identity_file,subnets,tags
subnets e tags: varios valores separados por ';'. Colunas vazias sao omitidas.
"""
import csv
import json
import sys

DEFAULTS = {"user": "cam", "port": 22, "auth": "senha", "identity_file": None,
            "socks_port": 1080, "idle_minutes": 30,
            "subnets": ["0.0.0.0/0"], "excluir": ["10.255.0.0/16"]}


def lista(v):
    return [x.strip() for x in v.split(";") if x.strip()]


def main(entrada, saida):
    with open(entrada, encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        clientes = []
        for n, linha in enumerate(leitor, start=2):
            l = {(k or "").strip(): (v or "").strip() for k, v in linha.items()}
            if not l.get("id") or not l.get("host"):
                sys.exit(f"Linha {n}: 'id' e 'host' são obrigatórios.")
            c = {}
            for k in ("id", "nome", "host", "user", "auth", "identity_file"):
                if l.get(k):
                    c[k] = l[k]
            if l.get("port"):
                try:
                    c["port"] = int(l["port"])
                except ValueError:
                    sys.exit(f"Linha {n}: 'port' deve ser número.")
            for k in ("subnets", "tags"):
                if l.get(k):
                    c[k] = lista(l[k])
            clientes.append(c)
    with open(saida, "w", encoding="utf-8") as f:
        json.dump({"defaults": DEFAULTS, "clientes": clientes}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"{len(clientes)} cliente(s) gravado(s) em {saida}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Uso: python tools/csv_para_json.py entrada.csv saida.json")
    main(sys.argv[1], sys.argv[2])
