"use strict";
// Utilitarios compartilhados por popup e options. Toda comunicacao passa pelo service worker.

const api = (m) =>
  chrome.runtime
    .sendMessage(m)
    .catch(() => ({ erro: "erro_interno", mensagem: "Falha ao falar com a extensão. Recarregue-a em chrome://extensions." }));

const comando = (nome, campos = {}) => api({ tipo: "cmd", cmd: nome, ...campos });

function el(tag, attrs = {}, ...filhos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e) e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...filhos);
  return e;
}

// Preenche o container com a mensagem de erro (ou de sucesso, se "sucesso" vier preenchido).
function mostrar(container, r, sucesso) {
  container.replaceChildren();
  if (sucesso) {
    container.className = "msg ok";
    container.append(el("p", {}, sucesso));
    return;
  }
  container.className = "msg erro";
  container.append(el("p", {}, r.mensagem || "Erro desconhecido."));
  if (r.erro === "hostkey_mudou") {
    container.append(
      el("p", {}, "Fingerprint antigo: ", el("code", {}, r.fingerprint_antigo || "?")),
      el("p", {}, "Fingerprint novo: ", el("code", {}, r.fingerprint_novo || "?")),
      el("p", {}, "Se a mudança é esperada, use Configurações, Esquecer chave de host.")
    );
  }
}
