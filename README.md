# Alertas do Zabbix com gráficos no Telegram e WhatsApp

Integração em Python para enviar notificações de problemas e recuperações do Zabbix acompanhadas do gráfico nativo do item monitorado. Não requer Grafana, serviços de renderização externos ou alterações no frontend do Zabbix.

## Funcionalidades

- Gráfico da última hora, com dimensões de 800 × 250 pixels.
- Envio de assunto, mensagem e imagem pelo Telegram ou por um gateway HTTP de WhatsApp.
- Personalização da cor do gráfico pelo modelo de mensagem.
- Botão de histórico no Telegram e link de histórico no WhatsApp.
- Envio de texto quando o gráfico estiver indisponível (automático no Telegram e opcional no WhatsApp).
- Credenciais em arquivos JSON externos e logs separados com rotação automática.

## Compatibilidade e requisitos

| Componente | Requisito |
| --- | --- |
| Zabbix 6.x | Autenticação da API pelo campo JSON-RPC `auth`; envio real validado na série 6.0 |
| Zabbix 7.x | Autenticação Bearer; fluxo testado com respostas simuladas, requer homologação na versão instalada |
| Python | 3.11 ou superior recomendado; 3.10 pode utilizar versões anteriores compatíveis das dependências |
| Sistema | Linux com Zabbix Server e acesso ao frontend HTTPS |
| Telegram | Bot ativo com permissão para enviar ao destino |
| WhatsApp | Gateway HTTP compatível com o contrato descrito neste manual |

O frontend deve aceitar login convencional para a conta utilizada pela integração. Autenticação exclusivamente por SSO ou MFA não é suportada. Não desative proteções existentes para contornar essa limitação. O acesso HTTPS deve apresentar certificado confiável para o servidor.

## Como funciona

1. O Zabbix executa o script de mídia com quatro argumentos.
2. O script extrai o ID do item da mensagem e consulta seu nome pela API (`item.get`).
3. Uma sessão autenticada no frontend solicita o gráfico em `chart3.php`.
4. O script verifica se a resposta é uma imagem PNG, prepara o histórico e envia a notificação ao destino.

## Instalação

Execute no servidor Zabbix, não no agente ou proxy. Os exemplos utilizam Debian/Ubuntu, usuário `zabbix` e o caminho `/usr/lib/zabbix/alertscripts`. Confira `AlertScriptsPath` na configuração do seu Zabbix Server antes de prosseguir. Se utilizar outro caminho, ajuste os comandos e os caminhos de log dos scripts.

### 1. Baixar o projeto e instalar dependências

```bash
sudo apt update
sudo apt install -y git python3 python3-venv ca-certificates
git clone https://github.com/joandson19/Alertas-Zabbix-Graficos.git
cd Alertas-Zabbix-Graficos
sudo python3 -m venv /opt/zabbix-alertas-venv
sudo /opt/zabbix-alertas-venv/bin/python -m pip install -r requirements.txt
sudo /opt/zabbix-alertas-venv/bin/python -m pip check
```

As dependências são `httpx` (HTTP), `loguru` (logs) e `python-telegram-bot` (Telegram). O ambiente virtual evita alterações nas bibliotecas Python gerenciadas pelo sistema operacional.

### 2. Preparar o diretório de scripts

Os comandos seguintes destinam-se a instalações novas. Para uma instalação existente, consulte [Atualização](#atualização).

```bash
ALERTSCRIPTS=/usr/lib/zabbix/alertscripts
sudo install -d -o root -g zabbix -m 0755 "$ALERTSCRIPTS"
sudo install -d -o zabbix -g zabbix -m 0750 "$ALERTSCRIPTS/log"
```

Instale somente os canais desejados. Os dois podem funcionar simultaneamente.

**Telegram:**

```bash
sudo install -o root -g zabbix -m 0750 notifica-telegram.py "$ALERTSCRIPTS/"
sudo sed -i '1c\#!/opt/zabbix-alertas-venv/bin/python' "$ALERTSCRIPTS/notifica-telegram.py"
```

**WhatsApp:**

```bash
sudo install -o root -g zabbix -m 0750 notifica-whatsapp.py "$ALERTSCRIPTS/"
sudo sed -i '1c\#!/opt/zabbix-alertas-venv/bin/python' "$ALERTSCRIPTS/notifica-whatsapp.py"
```

O `sed` modifica apenas a primeira linha das cópias instaladas para utilizar o interpretador do ambiente virtual.

```bash
sudo -u zabbix /opt/zabbix-alertas-venv/bin/python -c 'import httpx, loguru, telegram'
```

## Configuração do acesso ao Zabbix

### 1. Usuário e token da API

Crie uma conta dedicada à integração, com acesso de leitura aos grupos de hosts que devem gerar gráficos. A função associada ao usuário precisa permitir acesso à API e ao método `item.get`.

Crie um token de API para essa conta na seção de tokens do perfil do usuário ou no menu administrativo de tokens (o caminho varia conforme a versão e as permissões). Defina uma validade adequada, habilite o token e guarde seu valor em local seguro. Consulte a [documentação de tokens](https://www.zabbix.com/documentation/current/en/manual/web_interface/frontend_sections/users/api_tokens).

O token autentica a consulta à API. O usuário e a senha autenticam separadamente a sessão do frontend, necessária para obter o gráfico. Ambos precisam ter acesso de leitura ao item. No Zabbix 7, o proxy reverso deve encaminhar o cabeçalho `Authorization` à API.

### 2. Arquivos JSON

Copie o modelo apenas para os canais utilizados. Não sobrescreva arquivos existentes sem backup.

**Telegram:**

```bash
sudo install -o root -g zabbix -m 0640 zabbix.example.json /etc/zabbix/notifica-telegram.json
sudoedit /etc/zabbix/notifica-telegram.json
```

**WhatsApp:**

```bash
sudo install -o root -g zabbix -m 0640 zabbix.example.json /etc/zabbix/notifica-whatsapp.json
sudoedit /etc/zabbix/notifica-whatsapp.json
```

Conteúdo do modelo:

```json
{
  "zabbix_url": "https://zabbix.example.org",
  "zabbix_api_token": "TOKEN_DA_API_DO_ZABBIX",
  "zabbix_web_user": "USUARIO_WEB_DE_LEITURA",
  "zabbix_web_password": "SENHA_DA_CONTA_WEB"
}
```

| Campo | Descrição |
| --- | --- |
| `zabbix_url` | URL HTTPS base do frontend, incluindo `/zabbix` se necessário; não inclua `index.php` ou `api_jsonrpc.php` |
| `zabbix_api_token` | Token válido da API |
| `zabbix_web_user` | Usuário que pode acessar os gráficos pelo frontend |
| `zabbix_web_password` | Senha dessa conta web |

Substitua todos os exemplos pelos valores reais somente no servidor. Os arquivos de ambos os canais são independentes.

## Configuração dos tipos de mídia

Abra **Administração → Tipos de mídia** no Zabbix 6.0 ou **Alertas → Tipos de mídia** no Zabbix 7. Crie um tipo de mídia com o tipo **Script**. Os nomes de menus podem variar conforme o idioma e a versão.

### Telegram

1. Crie um bot pelo `@BotFather` e guarde seu token.
2. Inicie uma conversa com o bot para uso privado, ou adicione-o ao grupo/canal e conceda as permissões necessárias para enviar mensagens.
3. Obtenha o ID do chat de destino (por exemplo, pela API oficial `getUpdates`, quando aplicável, após enviar uma mensagem ao bot). Não compartilhe o token nem utilize serviços desconhecidos para descobrir o ID.
4. Crie o tipo de mídia com os campos abaixo.

| Campo | Valor |
| --- | --- |
| Nome | Telegram com gráfico |
| Tipo | Script |
| Nome do script | `notifica-telegram.py` |
| Habilitado | Sim |

Adicione os parâmetros individualmente, na ordem indicada:

| Ordem | Parâmetro |
| --- | --- |
| 1 | Token do bot Telegram |
| 2 | `{ALERT.SENDTO}` |
| 3 | `{ALERT.SUBJECT}` |
| 4 | `{ALERT.MESSAGE}` |

Nas versões que suportam macros de usuário em parâmetros de mídia (a partir do Zabbix 6.4), utilize uma macro global do tipo texto secreto para o token, como `{$TELEGRAM.BOT.TOKEN}`. No Zabbix 6.0, informe o token no parâmetro do tipo de mídia com acesso administrativo restrito. Não publique exportações contendo credenciais.

### WhatsApp

Este script utiliza um **gateway HTTP externo**, que precisa estar instalado ou contratado separadamente. Não implementa um cliente WhatsApp nem se conecta diretamente à API oficial da Meta.

| Campo | Valor |
| --- | --- |
| Nome | WhatsApp com gráfico |
| Tipo | Script |
| Nome do script | `notifica-whatsapp.py` |
| Habilitado | Sim |

| Ordem | Parâmetro |
| --- | --- |
| 1 | URL completa do endpoint de envio do gateway |
| 2 | `{ALERT.SENDTO}` |
| 3 | `{ALERT.SUBJECT}` |
| 4 | `{ALERT.MESSAGE}` |

O endpoint deve aceitar `POST multipart/form-data`:

| Campo | Conteúdo |
| --- | --- |
| `recipients` | Destinatário ou lista separada por vírgulas, conforme o gateway |
| `message` | Assunto seguido da mensagem do alerta |
| `file` | Imagem do gráfico |

Exemplo ilustrativo de endpoint: `https://gateway.example.org/send` (substitua pelo endpoint real). O script não envia cabeçalho de autenticação adicional; gateways com outros requisitos precisam de adaptação.

**Compatibilidade do anexo:** o script envia bytes PNG com nome `zabbix_graph.jpg` e MIME `image/jpeg`, preservando o contrato implementado. Gateways que verificam o formato real do arquivo podem exigir adaptação. Uma resposta HTTP 2xx confirma aceitação da solicitação, não entrega ao destinatário.

## Associar a mídia ao usuário e às ações

1. Abra a configuração de usuários do Zabbix e selecione o usuário que receberá as notificações.
2. Na aba **Mídia**, adicione o tipo criado e preencha **Enviar para** com o ID do chat (Telegram) ou os destinatários aceitos pelo gateway (WhatsApp).
3. Confira o período de atividade, as severidades selecionadas e o estado habilitado da mídia.
4. Em **Ações de trigger**, configure as condições desejadas e uma operação de envio de mensagem para o usuário ou grupo autorizado. Selecione o tipo de mídia criado.
5. Configure também a operação de recuperação para enviar uma mensagem pelo mesmo canal.

No Zabbix 6.0, as ações ficam em **Configuração → Ações**; no Zabbix 7, em **Alertas → Ações de trigger**. O usuário destinatário deve possuir as permissões necessárias sobre os hosts monitorados.

## Modelos de mensagem

No tipo de mídia, abra **Modelos de mensagem** e adicione os modelos de problema e recuperação para a origem **Triggers**. Se a ação utilizar mensagem personalizada, configure o texto nela; esse texto substitui o modelo do tipo de mídia.

### Problema

**Assunto:**

```text
🔴 PROBLEMA — {EVENT.NAME}
```

**Mensagem:**

```text
Início: {EVENT.DATE} às {EVENT.TIME}
Host: {HOST.NAME}
Severidade: {EVENT.SEVERITY}
Último valor: {ITEM.VALUE1}
Item ID: {ITEM.ID1}
#FF0000#
```

### Recuperação

**Assunto:**

```text
🟢 RESOLVIDO — {EVENT.NAME}
```

**Mensagem:**

```text
Host: {HOST.NAME}
Início: {EVENT.DATE} às {EVENT.TIME}
Resolvido: {EVENT.RECOVERY.DATE} às {EVENT.RECOVERY.TIME}
Duração: {EVENT.DURATION}
Valor do item na recuperação: {ITEM.VALUE1}
Item ID: {ITEM.ID1}
#00C800#
```

A linha `Item ID: {ITEM.ID1}` é necessária para gerar o gráfico. Preserve literalmente o prefixo `Item ID:` mesmo que o restante da mensagem esteja traduzido. Se a trigger utilizar vários itens, mantenha o mesmo índice nas macros de ID e valor (por exemplo, `{ITEM.ID2}` e `{ITEM.VALUE2}`). Utilize itens numéricos com histórico disponível.

Na recuperação, `{ITEM.VALUE1}` representa o valor do primeiro item da expressão do problema no momento da recuperação. `{ITEM.LASTVALUE1}` representa o último valor disponível, que pode ser diferente. Uma recuperação manual ou por correlação não garante que a métrica tenha retornado ao normal.

### Personalização da cor

A tag opcional `#RRGGBB#` define a cor do gráfico e é removida da mensagem enviada.

| Tag | Cor |
| --- | --- |
| `#FF0000#` | Vermelho |
| `#00C800#` | Verde (padrão) |
| `#0000FF#` | Azul |
| `#FFA500#` | Laranja |

Use apenas uma tag de cor por mensagem. O gráfico mostra a última hora em relação ao momento de geração, não necessariamente todo o período do incidente.

### Histórico do item

O link é gerado automaticamente a partir de `zabbix_url` e do ID do item. No Telegram aparece como botão **Histórico do gráfico**; no WhatsApp aparece no texto com o mesmo rótulo. Não é necessário inserir uma URL no modelo.

Exemplo para o item `12345`:

```text
https://zabbix.example.org/history.php?itemids%5B0%5D=12345&action=showgraph
```

Um link idêntico em linha isolada é reaproveitado no WhatsApp ou removido da legenda no Telegram, evitando duplicidade. Outros links são preservados. O destinatário precisa ter acesso e permissão no frontend para consultar o histórico.

## Envio sem gráfico (fallback)

| Canal | Comportamento quando não é possível obter o gráfico |
| --- | --- |
| Telegram | Envia texto com a observação `Gráfico indisponível` automaticamente |
| WhatsApp | Por padrão retorna falha ao Zabbix; o envio em texto é opcional |

Para habilitar o fallback no WhatsApp, adicione ao JSON do canal a propriedade `"whatsapp_text_fallback": true`, separada das demais propriedades por vírgula. O gateway precisa aceitar o mesmo formulário multipart com `recipients` e `message`, sem `file`. Caso não aceite, mantenha a opção ausente ou `false`.

Quando existe um ID de item, o link de histórico é preservado mesmo sem imagem. O fallback cobre falhas na obtenção do gráfico, não falhas de envio ao destino. Se o envio falhar, o script retorna código diferente de zero ao Zabbix, que pode repetir a operação conforme as opções do tipo de mídia.

## Testes

### Pelo painel do Zabbix

Abra o tipo de mídia e selecione **Testar**. Informe um destino de homologação, um assunto de teste e a seguinte mensagem, substituindo `12345` pelo ID real de um item numérico com dados recentes:

```text
Host: Equipamento de teste
Item ID: 12345
#FF0000#
```

Confirme o recebimento da imagem, texto e link de histórico no destino. Repita sem a linha `Item ID:` para testar o fallback conforme o canal. Depois, valide uma abertura e recuperação controladas pela ação do Zabbix, pois o teste manual não reproduz o contexto de um evento real.

### Pelo terminal (Bash)

O teste direto ajuda a separar problemas do script de problemas na ação do Zabbix. Use o script do canal escolhido e um destino autorizado.

```bash
read -r -s -p 'Token do bot ou URL do gateway: ' credencial
printf '\n'
read -r -p 'Chat ID ou destinatários: ' destino
read -r -p 'ID real do item: ' item_id
mensagem=$(printf 'Host: Equipamento de teste\nItem ID: %s\n#FF0000#' "$item_id")
sudo -u zabbix /usr/lib/zabbix/alertscripts/notifica-telegram.py \
  "$credencial" "$destino" '[TESTE] Alerta' "$mensagem"
unset credencial destino item_id mensagem
```

Para WhatsApp, substitua `notifica-telegram.py` por `notifica-whatsapp.py`. O teste exige um terminal autorizado: argumentos de processos podem ser visíveis a outros usuários com permissões suficientes. Não cole credenciais reais em comandos gravados no histórico.

## Logs e solução de problemas

Os arquivos abaixo ficam no diretório `/usr/lib/zabbix/alertscripts/log/`, com rotação de 10 MB e retenção configurada para uma cópia anterior. O Telegram permite sobrescrever o caminho com a propriedade opcional `log_file` em seu JSON.

```bash
sudo tail -n 50 /usr/lib/zabbix/alertscripts/log/zabbix_telegram.log
sudo tail -n 50 /usr/lib/zabbix/alertscripts/log/zabbix_whatsapp.log
```

| Sintoma | Verificação |
| --- | --- |
| Script não encontrado ou permissão negada | Confira `AlertScriptsPath`, nome do arquivo, permissão de execução, interpretador e diretório de logs |
| Configuração incompleta | Confira o JSON, suas chaves e permissão de leitura pelo usuário `zabbix` |
| API não retorna JSON | Confira URL base, HTTPS, proxy e acesso a `api_jsonrpc.php` |
| `item.get` recusado | Confira token, função, permissões de leitura e encaminhamento de `Authorization` no Zabbix 7 |
| Login web sem sessão | Confira usuário, senha, política de autenticação e acesso ao frontend |
| `chart3.php` não retornou PNG | Confira sessão web, permissões do item e compatibilidade do frontend |
| Telegram recusa a notificação | Confira token, ID, permissões do bot e tamanho do texto |
| WhatsApp aceita, mas não entrega | Confira sessão, destinatários e logs do gateway |
| Timeout ou duplicidade | Confira conectividade, limites de execução e tentativas configuradas no Zabbix e no gateway |

O Telegram limita a legenda da foto a 1024 caracteres após interpretar a formatação e mensagens de texto a 4096 caracteres. O script não divide nem trunca mensagens extensas. A consulta do gráfico utiliza timeout HTTP de 8 segundos e o envio ao gateway WhatsApp utiliza 60 segundos; esses valores não representam um limite global de execução. Confira também os limites de execução e teste do seu Zabbix.

## Atualização

Para atualizar uma instalação existente:

1. Faça backup dos scripts ativos, arquivos JSON e modelos de mensagem em local protegido, fora do diretório de scripts.
2. Execute `git pull --ff-only` na cópia local do repositório, ou clone em um novo diretório.
3. Confira as mudanças e instale as dependências em ambiente de homologação; execute `pip check`.
4. Instale os novos scripts com nomes temporários, configure tipos de mídia de teste e valide ambos os fluxos antes de substituir os arquivos ativos.
5. Reinstale os scripts aprovados com as permissões e o interpretador indicados na instalação. Preserve os arquivos JSON existentes e ajuste apenas as propriedades necessárias.

A substituição dos scripts não exige reiniciar o Zabbix. Se necessário, restaure os scripts, dependências, configurações e modelos anteriores a partir do backup.

## Segurança

- Utilize contas com privilégios mínimos e tokens com validade controlada.
- Mantenha credenciais fora do Git, com acesso restrito aos arquivos de configuração.
- Utilize HTTPS confiável para o frontend e o gateway.
- Restrinja a visualização de mídias, logs e parâmetros de execução a usuários autorizados.
- Envie informações de monitoramento somente para destinos autorizados pela organização.

## Referências e créditos

- [Scripts de alerta personalizados — Zabbix 6.0](https://www.zabbix.com/documentation/6.0/en/manual/config/notifications/media/script)
- [Scripts de alerta personalizados — Zabbix 7.0](https://www.zabbix.com/documentation/7.0/en/manual/config/notifications/media/script)
- [Macros do Zabbix](https://www.zabbix.com/documentation/7.0/en/manual/appendix/macros/supported_by_location)
- [Telegram Bot API](https://core.telegram.org/bots/api)
- [python-telegram-bot](https://docs.python-telegram-bot.org/)

Projeto adaptado da integração de alertas da [MarreraTech](https://github.com/MarreraTech/Zabbix/tree/main).
