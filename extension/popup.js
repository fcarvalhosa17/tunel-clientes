"use strict";

let clientes = [];
let estado = {};
let semSenha = false;
let ocupado = false;
const $ = (id) => document.getElementById(id);

function ordenados() {
  const q = $("busca").value.trim().toLowerCase();
  const rec = estado.recentes || [];
  const rank = (c) => (c.id === estado.ativo ? -1 : rec.includes(c.id) ? rec.indexOf(c.id) : 99);
  return clientes
    .filter((c) => !q || [c.nome, c.id, ...(c.tags || [])].join(" ").toLowerCase().includes(q))
    .sort((a, b) => rank(a) - rank(b) || String(a.nome).localeCompare(String(b.nome), "pt-BR"));
}

function renderLista() {
  const rec = estado.recentes || [];
  const itens = ordenados().map((c) => {
    const ativo = c.id === estado.ativo;
    return el(
      "li",
      { className: ativo ? "item ativo" : "item" },
      el(
        "div",
        { className: "info" },
        el(
          "span",
          { className: "nome" },
          c.nome,
          !ativo && rec.includes(c.id) ? el("span", { className: "tag-recente" }, "recente") : ""
        ),
        el("span", { className: "suave" }, [c.id, ...(c.tags || [])].join(" · "))
      ),
      el(
        "button",
        {
          className: ativo ? "" : "primario",
          disabled: ocupado,
          "aria-label": `${ativo ? "Desconectar de" : "Conectar a"} ${c.nome}`,
          onclick: () => (ativo ? desconectar() : conectar(c)),
        },
        ativo ? "Desconectar" : "Conectar"
      )
    );
  });
  $("lista").replaceChildren(...itens);
  if (!itens.length && clientes.length) $("lista").append(el("li", { className: "suave" }, "Nenhum cliente encontrado."));
}

function renderTopo() {
  const a = $("avisos");
  a.replaceChildren();
  if (estado.aviso) {
    const fechar = async () => {
      await api({ tipo: "limpar_aviso" });
      estado.aviso = null;
      renderTopo();
    };
    a.append(el("div", { className: "aviso", role: "alert" }, el("p", {}, estado.aviso), el("button", { onclick: fechar }, "Fechar")));
  }
  if (semSenha) {
    const abrir = (e) => {
      e.preventDefault();
      chrome.runtime.openOptionsPage();
    };
    a.append(
      el("div", { className: "aviso" }, el("p", {}, "Senha padrão não cadastrada. ", el("a", { href: "#", onclick: abrir }, "Abrir Configurações")))
    );
  }
  if (estado.controle === "controlled_by_other_extensions" || estado.controle === "not_controllable") {
    a.append(
      el(
        "div",
        { className: "aviso", role: "alert" },
        el("p", {}, "Outra extensão ou política controla o proxy do navegador. O túnel não será usado até ela ser desativada.")
      )
    );
  }
  const barra = $("ativo-barra");
  barra.replaceChildren();
  if (estado.ativo) {
    const c = clientes.find((x) => x.id === estado.ativo);
    barra.append(el("div", { className: "msg ok" }, el("p", {}, `Conectado: ${c ? c.nome : estado.ativo} (porta SOCKS ${estado.socks_port})`)));
  }
}

async function atualizar() {
  estado = await api({ tipo: "estado" });
  renderTopo();
  renderLista();
}

async function conectar(c) {
  ocupado = true;
  renderLista();
  mostrar($("msg"), {}, `Conectando a ${c.nome}...`);
  const r = await api({ tipo: "conectar", id: c.id });
  ocupado = false;
  if (r.ok) mostrar($("msg"), {}, `Conectado a ${c.nome}.`);
  else mostrar($("msg"), r);
  await atualizar();
}

async function desconectar() {
  ocupado = true;
  renderLista();
  const r = await api({ tipo: "desconectar" });
  ocupado = false;
  if (r.erro) mostrar($("msg"), r);
  else mostrar($("msg"), {}, "Desconectado.");
  await atualizar();
}

$("busca").addEventListener("input", renderLista);

$("form-ip").addEventListener("submit", (e) => {
  e.preventDefault();
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec($("ip").value.trim());
  const o = m && m.slice(1).map(Number);
  if (!o || o.some((x) => x > 255)) {
    mostrar($("msg"), { mensagem: "Informe um IPv4 válido, por exemplo 192.168.0.10." });
    return;
  }
  $("msg").replaceChildren();
  $("msg").className = "msg";
  chrome.tabs.create({ url: `${e.submitter.value}://${o.join(".")}` });
});

(async function iniciar() {
  const [lista, senha] = await Promise.all([comando("listar"), comando("tem_senha"), atualizar()]);
  if (lista.ok) clientes = lista.clientes || [];
  else mostrar($("msg"), lista);
  semSenha = senha.ok && senha.tem === false;
  renderTopo();
  renderLista();
})();

$("gerenciar").addEventListener("click", (e) => {
  e.preventDefault();
  chrome.runtime.openOptionsPage();
});
