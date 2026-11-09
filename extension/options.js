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

function renderHostkey() {
  const q = $("busca").value.trim().toLowerCase();
  const itens = clientes
    .filter((c) => !q || [c.nome, c.id, ...(c.tags || [])].join(" ").toLowerCase().includes(q))
    .map((c) =>
      el(
        "li",
        { className: "cliente linha" },
        el("span", { className: "nome" }, `${c.nome} (${c.id})`),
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
          "Esquecer chave de host"
        )
      )
    );
  $("lista-hostkey").replaceChildren(...itens);
}

$("busca").addEventListener("input", renderHostkey);

(async function iniciar() {
  atualizarPadrao();
  const r = await comando("listar");
  if (r.erro) return mostrar($("msg"), r);
  clientes = (r.clientes || []).slice().sort((a, b) => String(a.nome).localeCompare(String(b.nome), "pt-BR"));
  const proprias = clientes.filter((c) => c.senha_propria === true);
  $("lista-propria").replaceChildren(
    ...(proprias.length ? proprias.map(linhaPropria) : [el("li", { className: "suave" }, "Nenhum cliente com senha própria.")])
  );
  renderHostkey();
})();
