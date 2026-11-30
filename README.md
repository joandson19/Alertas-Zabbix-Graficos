# Alertas do Zabbix com gráfico no Telegram e no WhatsApp

Scripts Python para tipos de mídia do Zabbix. A partir do `Item ID` informado no alerta, eles consultam o nome do item pela API, baixam o gráfico nativo da última hora (`chart3.php`, largura `800`, altura `250`) e enviam a imagem junto com o assunto e a mensagem.

| Script | Destino | Configuração no servidor |
| --- | --- | --- |
| `notifica-telegram.py` | Bot do Telegram, com legenda em MarkdownV2 | `/etc/zabbix/notifica-telegram.json` |
| `notifica-whatsapp.py` | Gateway HTTP de WhatsApp compatível com o formato abaixo | `/etc/zabbix/notifica-whatsapp.json` |

Os dois scripts estão preparados para Zabbix **6 e 7**: no 6, o token da API é enviado no campo JSON `auth`; no 7, no cabeçalho `Authorization: Bearer`. O envio no Telegram e no WhatsApp foi confirmado no Zabbix **6.0.49**. No Zabbix 7, o fluxo foi testado com respostas simuladas; faça o teste ponta a ponta na sua versão antes da migração.

> **Antes de publicar:** use somente os arquivos desta pasta. Não copie o diretório `alertscripts` inteiro: a versão legada do Telegram tinha credenciais no código e pode estar nas cópias de segurança. Não publique backups, logs, configurações reais, tokens, números, IDs de chats ou URLs privadas. Troque senhas e revogue tokens que já tenham sido expostos; remover um segredo do arquivo não o apaga do histórico do Git.

## Instalação

Execute os comandos **no Zabbix Server**, a partir desta pasta. O exemplo usa Linux, Python 3.10 ou superior, usuário de serviço `zabbix` e `AlertScriptsPath` em `/usr/lib/zabbix/alertscripts`. Ajuste os caminhos se a sua instalação for diferente. No Debian/Ubuntu, instale `python3-venv` se `python3 -m venv` não estiver disponível.

### 1. Instale as dependências e os scripts

```sh
sudo python3 -m venv /opt/zabbix-alertas-venv
sudo /opt/zabbix-alertas-venv/bin/python -m pip install -r requirements.txt
```

Os próximos comandos são para **instalação nova**. Se já houver scripts com os mesmos nomes em produção, faça backup e instale as cópias com outro nome para homologação antes de substituir os arquivos ativos.

```sh
ALERTSCRIPTS=/usr/lib/zabbix/alertscripts
sudo install -d -o root -g zabbix -m 0755 "$ALERTSCRIPTS"
sudo install -d -o zabbix -g zabbix -m 0750 "$ALERTSCRIPTS/log"
sudo install -o root -g zabbix -m 0750 notifica-telegram.py notifica-whatsapp.py "$ALERTSCRIPTS/"
sudo sed -i '1c\#!/opt/zabbix-alertas-venv/bin/python' \
  "$ALERTSCRIPTS/notifica-telegram.py" "$ALERTSCRIPTS/notifica-whatsapp.py"
sudo -u zabbix /opt/zabbix-alertas-venv/bin/python -c 'import httpx, loguru, telegram'
```

O `sed` aponta as cópias instaladas para o Python do ambiente virtual. Os scripts originais do pacote mantêm `#!/usr/bin/python3`. Cada canal tem seu próprio arquivo de log, com rotação a 10 MB. Se o seu `AlertScriptsPath` for diferente, ajuste também os caminhos de log definidos nos scripts.

### 2. Configure as credenciais do Zabbix

Use [`zabbix.example.json`](zabbix.example.json) como modelo. Crie apenas os arquivos dos canais que pretende usar e não sobrescreva uma configuração existente sem backup.

```sh
sudo install -o root -g zabbix -m 0640 zabbix.example.json /etc/zabbix/notifica-telegram.json
sudo install -o root -g zabbix -m 0640 zabbix.example.json /etc/zabbix/notifica-whatsapp.json
sudoedit /etc/zabbix/notifica-telegram.json
sudoedit /etc/zabbix/notifica-whatsapp.json
```

Substitua todos os valores de exemplo. Mantenha os valores reais somente no servidor.

```json
{
  "zabbix_url": "https://zabbix.example.org",
  "zabbix_api_token": "TOKEN_DA_API_DO_ZABBIX",
  "zabbix_web_user": "USUARIO_WEB_DE_LEITURA",
  "zabbix_web_password": "SENHA_DA_CONTA_WEB"
}
```

- `zabbix_url` é a URL base HTTPS do **frontend**, incluindo o subdiretório se houver, por exemplo `/zabbix`. Não inclua `api_jsonrpc.php` nem `index.php`.
- O token precisa permitir `item.get` e o usuário associado precisa ter leitura nos hosts desejados. No Zabbix 7, se houver proxy reverso, ele deve encaminhar `Authorization` à API.
- A conta web também precisa ter leitura desses hosts e conseguir fazer login em `index.php`. O token da API não substitui o cookie exigido por `chart3.php`. Ambientes com login exclusivamente por SSO ou com MFA para essa conta não são atendidos por esse fluxo automatizado. Não desative essas proteções para contornar o problema.

### 3. Configure os tipos de mídia e as ações

No Zabbix, crie um tipo de mídia **Script** para cada canal. Use o nome do arquivo instalado e cadastre os quatro parâmetros nesta ordem:

| Posição | Telegram | WhatsApp |
| --- | --- | --- |
| 1 | Token do bot (use uma macro secreta, não o valor no repositório) | URL completa do endpoint de envio do gateway |
| 2 | `{ALERT.SENDTO}` — ID do chat | `{ALERT.SENDTO}` — destinatários separados por vírgula |
| 3 | `{ALERT.SUBJECT}` | `{ALERT.SUBJECT}` |
| 4 | `{ALERT.MESSAGE}` | `{ALERT.MESSAGE}` |

Na mídia do usuário, preencha **Enviar para** com o chat ou com a lista de destinatários. Configure as ações de problema e recuperação para usar o tipo de mídia correspondente. O bot do Telegram precisa ter acesso ao chat de destino.

No Telegram, crie ou recupere o bot com `@BotFather`. Para um chat privado, inicie a conversa com o bot antes do teste; para um grupo ou canal, adicione o bot e conceda permissão para publicar conforme necessário. Não inclua o token nem o ID real do chat no repositório.

O WhatsApp exige um gateway separado; o script não se conecta diretamente à API oficial da Meta. O gateway deve aceitar `POST multipart/form-data` com os campos `recipients`, `message` e o arquivo `file`. Para manter a compatibilidade com o gateway anterior, o upload usa o nome `zabbix_graph.jpg` e declara `image/jpeg`, embora os bytes recebidos do Zabbix sejam PNG. Se o seu gateway validar o MIME contra o conteúdo, adapte o contrato de envio antes de usar. Uma resposta HTTP `2xx` indica que o gateway aceitou a solicitação, não que a mensagem chegou ao destinatário.

### Modelo de mensagem

Inclua `Item ID: {ITEM.ID1}` nos modelos de problema e recuperação. Use um item numérico com histórico para gerar o gráfico. A tag de cor é opcional: `#FF0000#` seleciona vermelho e não aparece no texto enviado. Sem uma tag válida, o gráfico usa verde (`00C800`).

```text
Host: {HOST.NAME}
Severidade: {EVENT.SEVERITY}
Último valor: {ITEM.VALUE1}
Item ID: {ITEM.ID1}
#FF0000#
```

## Homologação e diagnóstico

1. No teste do tipo de mídia, informe um chat ou número de teste e substitua `Item ID: {ITEM.ID1}` por um ID numérico real com dados recentes (por exemplo, `Item ID: 12345`, se esse for o ID correto).
2. Confira se chegou **uma imagem do gráfico da última hora** com o assunto e a mensagem. Teste uma cor personalizada e teste também os eventos reais de problema e recuperação.
3. Se falhar, confira o resultado do teste no Zabbix e os logs em `log/`: `zabbix_telegram.log` e `zabbix_whatsapp.log`. Verifique a permissão de leitura do item, a sessão web e a conexão com o destino. No Telegram, mantenha o texto dentro do limite de **1024 caracteres** da legenda da foto.

| Erro | O que verificar |
| --- | --- |
| `apiinfo.version: a resposta não é JSON` | Confirme que `zabbix_url` não é a URL de exemplo e que `api_jsonrpc.php` responde com JSON. Um proxy ou uma página de login pode devolver HTML mesmo com HTTP 200. |
| `item.get: chamada recusada` | Confira validade e permissões do token e, no Zabbix 7, o encaminhamento do cabeçalho `Authorization`. |
| `chart3.php não retornou PNG` | Confira o login web, o acesso ao host, a URL base e se existe um redirecionamento para login ou MFA. |
| O gateway aceitou, mas o WhatsApp não recebeu | Confira a sessão e os logs do gateway e valide o formato do destinatário com um número de teste. |

## Publicação no GitHub

Antes do primeiro commit, revise os arquivos que serão enviados. O `.gitignore` protege contra alguns arquivos locais, mas não remove segredos já rastreados pelo Git.

```sh
git init
git add README.md .gitignore requirements.txt zabbix.example.json notifica-telegram.py notifica-whatsapp.py
git diff --cached --name-only
```

Confirme que a lista não inclui configurações reais, backups ou logs. Confira também os termos de licença da integração original antes de definir uma licença para a publicação.

## Créditos

A integração foi adaptada de um [script da MarreraTech para Zabbix](https://github.com/MarreraTech/Zabbix/tree/main).
