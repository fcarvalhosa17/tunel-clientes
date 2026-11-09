"use strict";
// A senha so existe no campo de texto: vai ao host via service worker e o campo e limpo. Nunca em storage/log.

const $ = (id) => document.getElementById(id);
let clientes = [];

const texto = (r) => (r.erro ? "Senha cadastrada: indisponível" : `Senha cadastrada: ${r.tem ? "sim" : "não"}`);

async function atualizarPadrao() {
  $("ind-padrao").textContent = texto(await comando("tem_senha"));
}

async function salvarSenha(campo, extra, aposSalvar) {
  const senha = campo.value;
  if (!senha) return mostrar($("msg"), { mensagem: "Digite a senha antes de salvar." });
  const r = await comando("salvar_senha", { senha, ...extra });
  campo.value = "";
  if (r.erro) mostrar($("msg"), r);
  else mostrar($("msg"), {}, "Senha salva.");
  aposSalvar();
}

async function apagarSenha(extra, aposApagar) {
  const r = await comando("apagar_senha", extra);
  if (r.erro) mostrar($("msg"), r);
  else mostrar($("msg"), {}, "Senha apagada.");
  aposApagar();
}

$("salvar").addEventListener("click", () => salvarSenha($("senha"), {}, atualizarPadrao));
$("apagar").addEventListener("click", () => apagarSenha({}, atualizarPadrao));

function linhaPropria(c) {
  const campo = el("input", { type: "password", autocomplete: "new-password", "aria-label": `Senha própria de ${c.nome}` });
  const ind = el("span", { className: "suave", "aria-live": "polite" });
  const atualizar = async () => {
    ind.textContent = texto(await comando("tem_senha", { id: c.id }));
  };
  atualizar();
  return el(
    "li",
    { className: "cliente" },
    el(
      "div",
      { className: "linha" },
      el("span", { className: "nome" }, `${c.nome} (${c.id})`),
      campo,
      el("button", { className: "primario", onclick: () => salvarSenha(campo, { id: c.id }, atualizar) }, "Salvar"),
      el("button", { onclick: () => apagarSenha({ id: c.id }, atualizar) }, "Apagar")
    ),
    ind
  );
}

// ---------- clientes: lista, adicionar, editar, remover ----------
let editando = null; // id original do cliente em edicao (null = novo)

function renderClientes() {
  const q = $("busca").value.trim().toLowerCase();
  const itens = clientes
    .filter((c) => !q || [c.nome, c.id, c.host, ...(c.tags || [])].join(" ").toLowerCase().includes(q))
    .map((c) =>
      el(
        "li",
        { className: "cliente linha" },
        el("span", { className: "nome" }, `${c.nome} (${c.id})`),
        el("span", { className: "host suave" }, c.host || ""),
        el("button", { "aria-label": `Editar ${c.nome}`, onclick: () => abrirForm(c.id) }, "Editar"),
        el(
          "button",
          {
            "aria-label": `Esquecer chave de host de ${c.nome}`,
            onclick: async () => {
              const r = await comando("esquecer_hostkey", { id: c.id });
              if (r.erro) mostrar($("msg"), r);
              else mostrar($("msg"), {}, `Chave de host de ${c.nome} esquecida.`);
            },
          },
          "Esquecer chave"
        ),
        el(
          "button",
          {
            "aria-label": `Remover ${c.nome}`,
            onclick: async () => {
              if (!confirm(`Remover o cliente ${c.nome} (${c.id})?`)) return;
              const r = await comando("remover_cliente", { id: c.id });
              if (r.erro) return mostrar($("msg"), r);
              mostrar($("msg"), {}, `Cliente ${c.nome} removido.`);
              carregarClientes();
            },
          },
          "Remover"
        )
      )
    );
  $("lista-clientes").replaceChildren(
    ...(itens.length ? itens : [el("li", { className: "suave" }, q ? "Nenhum cliente encontrado." : "Nenhum cliente cadastrado.")])
  );
}

const lista = (s, sep) => s.split(sep).map((x) => x.trim()).filter(Boolean);

async function abrirForm(id) {
  const f = $("form");
  f.reset();
  $("msg-form").replaceChildren();
  $("msg-form").className = "msg";
  editando = id || null;
  $("dlg-titulo").textContent = id ? "Editar cliente" : "Novo cliente";
  if (id) {
    const r = await comando("ler_cliente", { id });
    if (r.erro) return mostrar($("msg"), r);
    const c = r.cliente || {};
    for (const k of ["id", "nome", "host", "port", "user", "auth", "identity_file"]) f.elements[k].value = c[k] ?? "";
    f.elements.subnets.value = (c.subnets || []).join("\n");
    f.elements.tags.value = (c.tags || []).join(", ");
    f.elements.senha_propria.checked = c.senha_propria === true;
  }
  $("dlg").showModal();
}

$("novo").addEventListener("click", () => abrirForm(null));
$("cancelar").addEventListener("click", () => $("dlg").close());

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  if (!f.reportValidity()) return;
  const v = (k) => f.elements[k].value.trim();
  const cliente = {
    id: v("id"),
    nome: v("nome"),
    host: v("host"),
    port: v("port"),
    user: v("user"),
    auth: v("auth"),
    identity_file: v("identity_file"),
    subnets: lista(f.elements.subnets.value, /[\n;,]/),
    tags: lista(f.elements.tags.value, /[,;]/),
    senha_propria: f.elements.senha_propria.checked,
  };
  const r = await comando("salvar_cliente", { cliente, id_original: editando });
  if (r.erro) return mostrar($("msg-form"), r);
  $("dlg").close();
  mostrar($("msg"), {}, `Cliente ${cliente.nome || cliente.id} salvo.`);
  carregarClientes();
});

$("busca").addEventListener("input", renderClientes);

async function carregarClientes() {
  const r = await comando("listar");
  if (r.erro) return mostrar($("msg"), r);
  clientes = (r.clientes || []).slice().sort((a, b) => String(a.nome).localeCompare(String(b.nome), "pt-BR"));
  const proprias = clientes.filter((c) => c.senha_propria === true);
  $("lista-propria").replaceChildren(
    ...(proprias.length ? proprias.map(linhaPropria) : [el("li", { className: "suave" }, "Nenhum cliente com senha própria.")])
  );
  renderClientes();
}

atualizarPadrao();
carregarClientes();
