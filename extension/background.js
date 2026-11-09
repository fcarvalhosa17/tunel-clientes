"use strict";
// Service worker: unico que fala com o host nativo. Nunca registrar mensagens em log (carregam senha).

const HOST = "com.cam.tunel_clientes";
const ALARME = "tunel-vivo";
const VAZIO = { ativo: null, socks_port: null, subnets: [], excluir: [] };
const NAO_INSTALADO = "Host não instalado: rode installer\\instalar.ps1";

const idOpc = (m) => (m.id ? { id: String(m.id) } : {});
// Comandos aceitos do popup/options; campos montados explicitamente (nada repassado as cegas).
const CMDS = {
  listar: () => ({}),
  tem_senha: idOpc,
  salvar_senha: (m) => ({ senha: String(m.senha ?? ""), ...idOpc(m) }),
  apagar_senha: idOpc,
  esquecer_hostkey: (m) => ({ id: String(m.id ?? "") }),
  ler_cliente: (m) => ({ id: String(m.id ?? "") }),
  // o host valida cada campo do cliente
  salvar_cliente: (m) => ({ cliente: m.cliente, ...(m.id_original ? { id_original: String(m.id_original) } : {}) }),
  remover_cliente: (m) => ({ id: String(m.id ?? "") }),
};

let estado = { ...VAZIO };
let redes = []; // subnets ativas em {rede, mask} (uint32)
let fora = []; // excluir + loopback: sempre DIRECT
let aviso = null; // motivo do ultimo encerramento/erro, mostrado no popup
let aplicado = false; // proxy/badge ja aplicados nesta vida do worker
let port = null;
let busy = 0; // operacoes que exigem a porta aberta
let ultimoPing = 0;
let emCurso = null;
const pendentes = []; // {cmd, resolve, timer}

// ---------- subnets ----------
function cidr(c) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?:\/(\d{1,2}))?$/.exec(String(c).trim());
  if (!m) return null;
  const o = m.slice(1, 5).map(Number);
  const n = m[5] === undefined ? 32 : Number(m[5]);
  if (o.some((x) => x > 255) || n > 32) return null;
  const mask = n === 0 ? 0 : (0xffffffff << (32 - n)) >>> 0; // JS: << 32 nao zera
  const ip = ((o[0] << 24) | (o[1] << 16) | (o[2] << 8) | o[3]) >>> 0;
  return { rede: (ip & mask) >>> 0, mask };
}
const quad = (x) => [x >>> 24, (x >>> 16) & 255, (x >>> 8) & 255, x & 255].join(".");

function ipEmRedes(host) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return false;
  const o = m.slice(1).map(Number);
  if (o.some((x) => x > 255)) return false;
  const ip = ((o[0] << 24) | (o[1] << 16) | (o[2] << 8) | o[3]) >>> 0;
  const em = (r) => ((ip & r.mask) >>> 0) === r.rede;
  return redes.some(em) && !fora.some(em);
}

function definirEstado(e) {
  estado = { ativo: e.ativo, socks_port: e.socks_port, subnets: e.subnets || [], excluir: e.excluir || [] };
  redes = estado.subnets.map(cidr).filter(Boolean);
  fora = [...estado.excluir, "127.0.0.0/8"].map(cidr).filter(Boolean);
}

// ---------- persistencia (sem senha) ----------
const salvar = () => chrome.storage.session.set({ estado, aviso });

async function carregar() {
  const s = await chrome.storage.session.get(["estado", "aviso"]);
  if (s.estado) {
    definirEstado(s.estado);
    aviso = s.aviso ?? null;
  } else {
    // sessao nova do navegador: sem tunel possivel, nao deixar proxy velho
    await limparProxy();
    badge("");
  }
}

// ---------- proxy / badge ----------
function pac() {
  const par = (r) => [quad(r.rede), quad(r.mask)];
  const lista = redes.map(par);
  const excl = fora.map(par);
  const p = Number(estado.socks_port);
  return (
    "function FindProxyForURL(url, host) {" +
    " if (/^\\d+\\.\\d+\\.\\d+\\.\\d+$/.test(host)) {" +
    ` var X = ${JSON.stringify(excl)};` +
    " for (var j = 0; j < X.length; j++) { if (isInNet(host, X[j][0], X[j][1])) return \"DIRECT\"; }" +
    ` var N = ${JSON.stringify(lista)};` +
    " for (var i = 0; i < N.length; i++) {" +
    ` if (isInNet(host, N[i][0], N[i][1])) return "SOCKS5 127.0.0.1:${p}; SOCKS 127.0.0.1:${p}";` +
    " } }" +
    ' return "DIRECT"; }'
  );
}

const limparProxy = () => chrome.proxy.settings.clear({ scope: "regular" }).catch(() => {});

function badge(texto) {
  chrome.action.setBadgeText({ text: texto });
  chrome.action.setBadgeBackgroundColor({ color: "#1d4ed8" });
}

async function aplicar() {
  await chrome.proxy.settings.set({
    value: { mode: "pac_script", pacScript: { data: pac(), mandatory: false } },
    scope: "regular",
  });
  badge(String(estado.ativo).slice(0, 4));
  chrome.alarms.create(ALARME, { periodInMinutes: 1 });
  aplicado = true;
}

async function nivelControle() {
  try {
    return (await chrome.proxy.settings.get({ incognito: false })).levelOfControl;
  } catch {
    return null;
  }
}

async function encerrar(texto) {
  definirEstado(VAZIO);
  aviso = texto || null;
  aplicado = false;
  badge("");
  chrome.alarms.clear(ALARME);
  await Promise.all([limparProxy(), salvar()]);
  fecharSeOcioso();
}

// ---------- porta nativa ----------
function erroHost(le) {
  const nao = /not found/i.test(le);
  return {
    erro: nao ? "host_nao_instalado" : "host_desconectado",
    mensagem: nao ? NAO_INSTALADO : `Conexão com o host encerrada${le ? `: ${le}` : "."}`,
  };
}

function abrirPorta() {
  if (port) return port;
  const p = chrome.runtime.connectNative(HOST);
  port = p;
  p.onMessage.addListener(aoReceber);
  p.onDisconnect.addListener(() => {
    const le = chrome.runtime.lastError?.message || "";
    if (port !== p) return;
    port = null;
    const e = erroHost(le);
    pendentes.splice(0).forEach((x) => {
      clearTimeout(x.timer);
      x.resolve(e);
    });
    if (estado.ativo) encerrar(e.mensagem);
  });
  return p;
}

function fecharSeOcioso() {
  if (port && !estado.ativo && busy === 0 && pendentes.length === 0) {
    const p = port;
    port = null;
    p.disconnect();
  }
}

async function comPorta(fn) {
  busy++;
  try {
    return await fn();
  } finally {
    busy--;
    fecharSeOcioso();
  }
}

function aoReceber(msg) {
  if (msg && msg.evento === "tunel_encerrado") {
    if (msg.id && estado.ativo && msg.id !== estado.ativo) return;
    const m = {
      ociosidade: "Túnel encerrado por ociosidade.",
      queda: "Túnel encerrado: a conexão com o cliente caiu.",
    };
    encerrar(m[msg.motivo] || `Túnel encerrado${msg.motivo ? `: ${msg.motivo}` : "."}`);
    return;
  }
  let i = pendentes.findIndex((p) => p.cmd === msg?.cmd);
  if (i < 0 && msg?.erro && pendentes.length) i = 0; // erro sem cmd refletido
  if (i < 0) return;
  const [p] = pendentes.splice(i, 1);
  clearTimeout(p.timer);
  p.resolve(msg);
}

// Nunca rejeita: resolve com o objeto de erro do host ou da extensao.
function enviar(msg, ms = 30000) {
  return new Promise((resolve) => {
    let p;
    try {
      p = abrirPorta();
    } catch (e) {
      return resolve(erroHost(String(e?.message || "")));
    }
    const item = { cmd: msg.cmd, resolve };
    const sair = (r) => {
      const i = pendentes.indexOf(item);
      if (i >= 0) pendentes.splice(i, 1);
      clearTimeout(item.timer);
      resolve(r);
    };
    item.timer = setTimeout(
      () => sair({ erro: "timeout", mensagem: "O host não respondeu a tempo.", cmd: msg.cmd }),
      ms
    );
    pendentes.push(item);
    try {
      p.postMessage(msg);
    } catch (e) {
      sair(erroHost(String(e?.message || "")));
    }
  });
}

// ---------- operacoes ----------
async function lembrar(id) {
  const { recentes = [] } = await chrome.storage.local.get("recentes");
  await chrome.storage.local.set({ recentes: [id, ...recentes.filter((x) => x !== id)].slice(0, 5) });
}

async function desconectarInterno() {
  const r = await enviar({ cmd: "desconectar" }, 15000);
  await encerrar(null); // falha segura: limpa proxy mesmo se o host nao respondeu
  return r;
}

const desconectar = () => comPorta(desconectarInterno);

function conectar(id) {
  return comPorta(async () => {
    if (estado.ativo) await desconectarInterno();
    const r = await enviar({ cmd: "conectar", id: String(id) }, 90000);
    if (!r.ok) return r;
    const porta = Number(r.socks_port);
    if (!Number.isInteger(porta) || porta < 1 || porta > 65535) {
      await enviar({ cmd: "desconectar" }, 15000);
      return { erro: "erro_interno", mensagem: "Resposta inválida do host (porta SOCKS).", cmd: "conectar" };
    }
    definirEstado({ ativo: r.id ?? String(id), socks_port: porta, subnets: r.subnets, excluir: r.excluir });
    aviso = null;
    await salvar();
    await aplicar();
    await lembrar(estado.ativo);
    return { ok: true, cmd: "conectar", id: estado.ativo };
  });
}

// Reidrata apos o worker dormir: confirma com o host; se nao confirma, limpa o proxy.
function reidratar() {
  emCurso ??= (async () => {
    const alvo = estado.ativo;
    if (!alvo) return;
    const r = await comPorta(() => enviar({ cmd: "status" }, 15000));
    if (estado.ativo !== alvo) return;
    if (r.ok && r.ativo === alvo) {
      definirEstado({
        ativo: alvo,
        socks_port: r.socks_port ?? estado.socks_port,
        subnets: r.subnets ?? estado.subnets,
        excluir: r.excluir ?? estado.excluir,
      });
      if (!aplicado) await aplicar();
    } else {
      await encerrar(r.ok ? "O túnel não está mais ativo no host." : r.mensagem);
    }
  })().finally(() => {
    emCurso = null;
  });
  return emCurso;
}

async function estadoAtual() {
  const [{ recentes = [] }, controle] = await Promise.all([
    chrome.storage.local.get("recentes"),
    nivelControle(),
  ]);
  return { ...estado, aviso, recentes, controle };
}

async function tratar(m) {
  await pronto;
  switch (m?.tipo) {
    case "estado":
      return estadoAtual();
    case "conectar":
      return conectar(m.id);
    case "desconectar":
      return desconectar();
    case "limpar_aviso":
      aviso = null;
      await salvar();
      return { ok: true };
    case "cmd": {
      const campos = CMDS[m.cmd];
      if (!campos) return { erro: "erro_interno", mensagem: "Comando inválido." };
      return comPorta(() => enviar({ cmd: m.cmd, ...campos(m) }));
    }
  }
  return { erro: "erro_interno", mensagem: "Mensagem desconhecida." };
}

// ---------- listeners (registrados no topo, de forma sincrona) ----------
chrome.runtime.onMessage.addListener((m, sender, responder) => {
  if (sender.id !== chrome.runtime.id) return;
  tratar(m).then(responder);
  return true;
});

chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === ALARME) pronto.then(reidratar);
});

// Ociosidade: trafego (concluido) para IP das subnets ativas avisa o host, no maximo 1x/min.
chrome.webRequest.onCompleted.addListener(
  (d) => {
    if (!estado.ativo || Date.now() - ultimoPing < 60000) return;
    let h;
    try {
      h = new URL(d.url).hostname;
    } catch {
      return;
    }
    if (!ipEmRedes(h)) return;
    ultimoPing = Date.now();
    enviar({ cmd: "ping" }, 10000);
  },
  { urls: ["<all_urls>"] }
);

const pronto = carregar().then(reidratar).catch(() => {});
