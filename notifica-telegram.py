#!/usr/bin/python3
import asyncio
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from loguru import logger
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown


CONFIG = Path('/etc/zabbix/notifica-telegram.json')
LOG_FILE = '/usr/lib/zabbix/alertscripts/log/zabbix_telegram.log'
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


class AlertError(Exception):
    pass


def rpc(client, base_url, method, params, *, token=None, legacy=False):
    payload = {'jsonrpc': '2.0', 'method': method, 'params': params, 'id': 1}
    headers = {}
    if token:
        if legacy:
            payload['auth'] = token
        else:
            headers['Authorization'] = f'Bearer {token}'
    response = client.post(f'{base_url}/api_jsonrpc.php', json=payload, headers=headers)
    if not response.is_success:
        raise AlertError(f'API {method}: HTTP {response.status_code}.')
    try:
        data = response.json()
    except ValueError:
        raise AlertError(f'API {method}: a resposta não é JSON.') from None
    if not isinstance(data, dict) or 'error' in data or 'result' not in data:
        raise AlertError(f'API {method}: chamada recusada; verifique o token, a função e o proxy.')
    return data['result']


def get_chart(client, base_url, config, item_id, color):
    version = rpc(client, base_url, 'apiinfo.version', [])
    use_legacy_auth = str(version).split('.')[0] == '6'
    items = rpc(
        client, base_url, 'item.get', {'itemids': [item_id], 'output': ['name']},
        token=config['zabbix_api_token'], legacy=use_legacy_auth,
    )
    if not items:
        raise AlertError(f'Item ID {item_id} não encontrado ou sem permissão de leitura.')
    item_name = items[0]['name']

    # O token da API não autentica o frontend. O mesmo cliente mantém o cookie web.
    login = client.post(f'{base_url}/index.php', data={
        'name': config['zabbix_web_user'],
        'password': config['zabbix_web_password'],
        'enter': 'Sign in',
    })
    if 'index_mfa.php' in urlsplit(login.headers.get('location', '')).path:
        raise AlertError('O login web exige MFA; a sessão não pode ser automatizada por este script.')
    if not login.is_redirect or 'zbx_session' not in client.cookies:
        raise AlertError(f'Login web sem sessão autenticada (HTTP {login.status_code}).')

    chart = client.get(f'{base_url}/chart3.php', params={
        'name': item_name,
        'from': 'now-1h',
        'to': 'now',
        'items[0][itemid]': item_id,
        'items[0][drawtype]': '5',
        'items[0][color]': color,
        'items[0][sortorder]': '0',
        'width': '800',
        'height': '250',
    })
    content_type = chart.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if not chart.is_success or content_type != 'image/png' or not chart.content.startswith(PNG_SIGNATURE):
        raise AlertError(f'chart3.php não retornou PNG (HTTP {chart.status_code}); verifique a sessão e as permissões web.')
    return item_name, chart.content


def parse_message(message):
    item = re.search(r'Item ID:\s*([0-9]+)', message)
    color_tag = re.search(r'#([0-9A-Fa-f]{6})#', message)
    color = color_tag.group(1).upper() if color_tag else '00C800'
    if color_tag:
        message = message.replace(color_tag.group(0), '')
    return item.group(1) if item else None, color, message


def history_button(message, base_url, item_id):
    endpoint = f'{base_url}/history.php'
    expected = {'itemids[0]': [item_id], 'action': ['showgraph']}
    lines = message.splitlines(keepends=True)
    kept = []
    found = False
    for line in lines:
        text = line.strip()
        if text.startswith(f'{endpoint}?') and not re.search(r'\s|#', text):
            if parse_qs(text.partition('?')[2], keep_blank_values=True) == expected:
                found = True
                continue
        kept.append(line)
    url = f'{endpoint}?{urlencode(expected, doseq=True)}'
    caption = ''.join(kept).rstrip() if found else message
    return caption, InlineKeyboardMarkup([[InlineKeyboardButton('Histórico do gráfico', url=url)]])


async def send_alert(config, base_url, token, chat_id, subject, message):
    item_id, color, message = parse_message(message)
    keyboard = None
    image = None
    if item_id:
        message, keyboard = history_button(message, base_url, item_id)
        try:
            with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                _, image = get_chart(client, base_url, config, item_id, color)
        except (AlertError, httpx.RequestError, KeyError, TypeError, IndexError) as exc:
            logger.warning('Gráfico indisponível para o Item ID {} ({}).', item_id,
                           str(exc) if isinstance(exc, AlertError) else type(exc).__name__)
    else:
        logger.warning('Gráfico indisponível: Item ID não encontrado na mensagem.')

    if image is None:
        message = f'{message.rstrip()}\n\nGráfico indisponível.'.lstrip()
    caption = escape_markdown(f'{subject}\n\n{message}', version=2)
    async with Bot(token=token) as bot:
        if image is None:
            await bot.send_message(chat_id=chat_id, text=caption,
                                   parse_mode=ParseMode.MARKDOWN_V2, reply_markup=keyboard)
            logger.info('Alerta sem gráfico enviado ao Telegram.')
            return
        sent = await bot.send_photo(chat_id=chat_id, photo=image, caption=caption,
                                    parse_mode=ParseMode.MARKDOWN_V2, reply_markup=keyboard)
    if sent.reply_markup and sent.reply_markup.inline_keyboard:
        logger.info('Gráfico do Item ID {} enviado ao Telegram; botão confirmado pela API.', item_id)
    else:
        logger.warning('Gráfico do Item ID {} enviado ao Telegram; API retornou sem botão.', item_id)


def main(argv):
    try:
        if len(argv) != 5:
            raise AlertError('Esperados quatro argumentos: token do bot, chat ID, assunto e mensagem.')
        try:
            config = json.loads(CONFIG.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raise AlertError(f'Não foi possível ler a configuração em {CONFIG}.') from None
        required = ('zabbix_url', 'zabbix_api_token', 'zabbix_web_user', 'zabbix_web_password')
        if not isinstance(config, dict) or not all(isinstance(config.get(key), str) and config[key] for key in required):
            raise AlertError(f'Preencha as chaves {", ".join(required)} em {CONFIG}.')
        base_url = config['zabbix_url'].rstrip('/')
        url = urlsplit(base_url)
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise AlertError('zabbix_url deve ser a URL HTTPS base do frontend, sem credenciais ou parâmetros.')
        logger.add(config.get('log_file', LOG_FILE), rotation='10 MB', retention=1, diagnose=False)
        asyncio.run(send_alert(config, base_url, *argv[1:]))
        return 0
    except AlertError as exc:
        logger.error('{}', exc)
    except Exception as exc:
        # Exceções de terceiros podem incluir a URL com o token do Telegram.
        logger.error('Falha ao processar o alerta ({}).', type(exc).__name__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
