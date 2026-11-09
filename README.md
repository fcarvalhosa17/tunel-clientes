# tunel-clientes

Extensão para Chrome e Brave que abre, com um clique, um túnel SSH até o servidor de um cliente (alcançado pela VPN, faixa `10.255.x.x`). Com o cliente selecionado, **qualquer IP** digitado no navegador vai pelo túnel e sai da rede dele, já que os IPs internos variam de cliente para cliente. Só a faixa da VPN (`10.255.0.0/16`) e o `127.0.0.1` ficam de fora.

- Um cliente ativo por vez. Conectar outro fecha o túnel atual.
- Login padrão: usuário `cam` com senha, a mesma para todos os clientes.
- A senha fica **só** no Gerenciador de Credenciais do Windows. Ela nunca vai para o código, o repositório, o `clientes.json`, os logs ou o armazenamento da extensão.

Fase 1: Windows. O que é específico do Windows está em `host/plataforma_windows.py` e em `installer/`.

## Estrutura

```
extension/            extensão MV3 (popup, configurações, service worker)
host/                 native messaging host em Python (paramiko + keyring)
  build.ps1           gera dist\tunel_host.exe com PyInstaller
installer/            instalar.ps1, desinstalar.ps1, tunel-clientes.iss (Inno Setup) e gerar_setup.ps1
tools/csv_para_json.py
clientes.example.json
```

## ID fixo da extensão

`immkmdiinfjbimgjppoccbigplfjgkci`

Ele foi gerado a partir de um par de chaves RSA criado só para isso: a chave pública está no campo `"key"` do `extension/manifest.json` (por isso o ID é o mesmo em qualquer máquina, no Chrome e no Brave) e a chave privada fica fora do repositório e nunca deve ser commitada. O instalador usa esse ID no `allowed_origins` do manifesto do host. Se você trocar a `"key"`, troque também o `$ID_EXTENSAO` em `installer/instalar.ps1`.

## Instalação pelo setup .exe (recomendado)

1. Rode `tunel-clientes-setup-1.0.0.exe`. Ele não pede administrador e instala só para o seu usuário em `%LOCALAPPDATA%\tunel-clientes`.
2. No fim, abre uma janela de console que registra o host no Chrome e no Brave, cria o `clientes.json` e pede a senha SSH do `cam` (Enter vazio pula).
3. Carregue a extensão sem compactação a partir de `%LOCALAPPDATA%\tunel-clientes\extension` (o setup oferece abrir essa pasta), em `chrome://extensions` e `brave://extensions`, com o Modo do desenvolvedor ligado.

Para remover: **Configurações do Windows, Aplicativos, Tunel Clientes, Desinstalar**. O desinstalador pergunta se deve apagar as credenciais e os dados.

### Gerar o setup .exe

Pré-requisitos: Python 3.10 ou mais novo e Inno Setup 6 (`winget install --id JRSoftware.InnoSetup -e --scope user`).

```powershell
powershell -ExecutionPolicy Bypass -File host\build.ps1
powershell -ExecutionPolicy Bypass -File installer\gerar_setup.ps1
```

O resultado é `dist\tunel-clientes-setup-1.0.0.exe`. A versão fica em `installer\tunel-clientes.iss`.

## Instalação manual (sem o setup)

Pré-requisito: Python 3.10 ou mais novo no PATH (só para gerar o `.exe`).

1. Gere o executável do host:
   ```powershell
   powershell -ExecutionPolicy Bypass -File host\build.ps1
   ```
   O resultado é `dist\tunel_host.exe`.
2. Carregue a extensão sem empacotar:
   - Chrome: abra `chrome://extensions`, ligue o **Modo do desenvolvedor**, clique em **Carregar sem compactação** e escolha a pasta `extension`.
   - Brave: o mesmo em `brave://extensions`.
   - Confira se o ID mostrado é `immkmdiinfjbimgjppoccbigplfjgkci`.
3. Rode o instalador:
   ```powershell
   powershell -ExecutionPolicy Bypass -File installer\instalar.ps1
   ```
   Ele copia o `tunel_host.exe` para `%LOCALAPPDATA%\tunel-clientes\`, gera o manifesto do host, registra o host no Chrome e no Brave (HKCU) e cria `%APPDATA%\tunel-clientes\clientes.json` a partir do exemplo, se ainda não existir.
4. **Senha do `cam`:** no fim, o instalador pede a senha SSH do usuário `cam` (digitação oculta). Ela é entregue ao próprio host pelo canal de native messaging e gravada no Gerenciador de Credenciais como `tunel-clientes:padrao`. Enter vazio pula. Se já houver senha, ele pergunta se você quer substituir.
5. Recarregue a extensão. No popup, conecte um cliente e digite o IP do aparelho.

Para trocar ou apagar a senha depois, abra as **Configurações** da extensão (botão direito no ícone, depois **Opções**).

## Lista de clientes

O arquivo é `%APPDATA%\tunel-clientes\clientes.json`. Os campos que um cliente não define vêm de `defaults`:

```json
{
  "defaults": { "user": "cam", "port": 22, "auth": "senha", "identity_file": null,
                "socks_port": 1080, "idle_minutes": 30,
                "subnets": ["0.0.0.0/0"], "excluir": ["10.255.0.0/16"] },
  "clientes": [
    { "id": "ufabc", "nome": "UFABC", "host": "10.255.0.1", "tags": ["fone-rnp"] }
  ]
}
```

- `subnets`: o que vai pelo túnel. O padrão `0.0.0.0/0` manda qualquer IP, então em geral não precisa preencher por cliente. Se quiser limitar um cliente, liste as redes dele.
- `excluir`: o que nunca vai pelo túnel, mesmo dentro de `subnets`. O padrão é a faixa da VPN, `10.255.0.0/16`, para os servidores dos clientes continuarem acessíveis direto. O `127.0.0.0/8` fica sempre de fora.
- Enquanto um cliente está conectado, os IPs da sua própria rede local (por exemplo, o roteador de casa) também vão pelo túnel. Desconecte para voltar ao normal, ou acrescente sua rede em `excluir`.

O jeito mais fácil de manter a lista é pela própria extensão: **Gerenciar clientes** no popup (ou **Opções**) abre a seção **Clientes**, com **Adicionar cliente**, **Editar**, **Esquecer chave** e **Remover**. Campos deixados em branco herdam de `defaults`, e campos que o formulário não mostra (como `excluir` ou `socks_port` de um cliente) são preservados na edição. Se você trocar o id de um cliente com senha própria, cadastre a senha de novo, porque ela fica ligada ao id.

O host relê o arquivo a cada comando, então basta reabrir o popup depois de editar o arquivo à mão.

### Importar a planilha

Exporte a planilha como CSV (separado por vírgula, UTF-8) com estas colunas:

```
id,nome,host,port,user,auth,identity_file,subnets,tags
ufabc,UFABC,10.255.0.1,22,,,,,fone-rnp
```

`subnets` e `tags` aceitam vários valores separados por `;`. Colunas vazias herdam de `defaults` (com `subnets` vazia, o cliente usa qualquer IP). Depois rode:

```powershell
python tools\csv_para_json.py clientes.csv "$env:APPDATA\tunel-clientes\clientes.json"
```

O comando sobrescreve o arquivo de destino.

### Senha própria para um cliente

Coloque `"senha_propria": true` no cliente. A senha dele fica numa credencial separada, `tunel-clientes:<id>`, e é cadastrada na seção **Senha própria por cliente** das Configurações.

### Chave SSH em clientes específicos

```json
{ "id": "exemplo-chave", "nome": "Cliente com chave", "host": "10.255.0.2",
  "auth": "chave", "identity_file": "C:\\Users\\SEU_USUARIO\\.ssh\\id_ed25519" }
```

Com `identity_file` nulo, o host tenta o agente (somente Pageant no Windows) e as chaves padrão em `%USERPROFILE%\.ssh` (`id_ed25519`, `id_ecdsa`, `id_rsa`). Veja as limitações abaixo.

## Limitações

- ssh-agent: só o Pageant é suportado. O agente do OpenSSH do Windows (pipe) não é lido pelo paramiko.
- Chave privada com passphrase não é suportada (o cliente fica com erro de autenticação). Use chave sem passphrase ou Pageant.
- Login por senha usa só o método `password`. `keyboard-interactive` não é suportado.
- O PAC roteia só endereços digitados como IP literal (dentro de `subnets` e fora de `excluir`). Nomes (DNS) vão direto.
- O proxy SOCKS local (sem senha, só em 127.0.0.1) segue a mesma regra: aceita só destinos IPv4 dentro de `subnets` e fora de `excluir`, e recusa pedido por nome de domínio.
- Um cliente por vez: conectar outro fecha o túnel ativo.
- O túnel fecha sozinho após `idle_minutes` sem atividade da extensão (padrão 30) e o popup é avisado.
- Só Windows nesta fase.

## Desinstalar

```powershell
powershell -ExecutionPolicy Bypass -File installer\desinstalar.ps1
```

Ele remove o registro e os arquivos do host. Depois pergunta se deve apagar as credenciais `tunel-clientes:*` e os dados em `%APPDATA%\tunel-clientes`. O desinstalador acha esses alvos com `cmdkey /list` e apaga com `cmdkey /delete:<alvo>`, sem ler a senha.

## Solução de problemas

O log do host fica em `%APPDATA%\tunel-clientes\host.log` (sem senha e sem conteúdo de tráfego).

- **Autenticação falhou:** a senha cadastrada está errada ou o usuário não é `cam` nesse servidor. Salve a senha de novo nas Configurações. Se o cliente usa outro usuário, defina `user` nele.
- **Chave de host mudou:** o servidor apresentou uma chave diferente da gravada em `known_hosts`, e a mensagem mostra os dois fingerprints. Confirme com o cliente que o servidor foi reinstalado. Se foi, use **Esquecer chave de host** nas Configurações e conecte de novo. Se não foi, não conecte.
- **Porta 1080 ocupada:** outro programa usa a porta. Mude `socks_port` em `defaults` (ou no cliente) para uma porta livre, como 1081.
- **Outra extensão de proxy ativa:** o popup avisa quando outra extensão controla o proxy. Desative essa extensão enquanto usa o túnel.
- **"Specified native messaging host not found" ou "Access forbidden":** rode o instalador de novo e confira se o ID da extensão é o ID fixo acima.
- **Só IPs:** o proxy desvia endereços digitados como IP. Nomes (DNS) vão direto.
- **Um IP da VPN (`10.255.x.x`) não abre pelo túnel:** é proposital, ele vai direto pela VPN. Para mudar, edite `excluir`.
