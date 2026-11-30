#!/usr/bin/python3
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from loguru import logger


CONFIG = Path('/etc/zabbix/notifica-whatsapp.json')
LOG_FILE = '/usr/lib/zabbix/alertscripts/log/zabbix_whatsapp.log'
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


class AlertError(Exception):
    pass


def load_config():
    try:
        config = json.loads(CONFIG.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise AlertError(f'Não foi possível ler {CONFIG}.') from None
    keys = ('zabbix_url', 'zabbix_api_token', 'zabbix_web_user', 'zabbix_web_password')
    if not isinstance(config, dict) or not all(isinstance(config.get(k), str) and config[k].strip() for k in keys):
        raise AlertError(f'Configuração incompleta em {CONFIG}.')
    if not isinstance(config.get('whatsapp_text_fallback', False), bool):
        raise AlertError('whatsapp_text_fallback deve ser true ou false.')
    url = urlsplit(config['zabbix_url'])
    if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise AlertError('Configure a URL HTTPS base do frontend, sem credenciais nem parâmetros.')
    return config


def rpc(client, url, method, params, token=None, legacy=False):
    body = {'jsonrpc': '2.0', 'method': method, 'params': params, 'id': 1}
    headers = {}
    if token:
        if legacy:
            body['auth'] = token
        else:
            headers['Authorization'] = f'Bearer {token}'
    response = client.post(f'{url}/api_jsonrpc.php', json=body, headers=headers)
    if not response.is_success:
        raise AlertError(f'API {method}: HTTP {response.status_code}.')
    try:
        result = response.json()
    except ValueError:
        raise AlertError(f'API {method}: resposta não é JSON.') from None
    if not isinstance(result, dict) or 'error' in result or 'result' not in result:
        raise AlertError(f'API {method}: chamada recusada; verifique o token e as permissões.')
    return result['result']


def get_graph(client, config, item_id, color):
    url = config['zabbix_url'].rstrip('/')
    version = rpc(client, url, 'apiinfo.version', [])
    items = rpc(client, url, 'item.get', {'itemids': [item_id], 'output': ['name']},
                token=config['zabbix_api_token'], legacy=str(version).split('.')[0] == '6')
    if not items:
        raise AlertError(f'Item ID {item_id} não encontrado ou sem permissão de leitura.')
    login = client.post(f'{url}/index.php', data={
        'name': config['zabbix_web_user'], 'password': config['zabbix_web_password'], 'enter': 'Sign in',
    })
    if 'index_mfa.php' in urlsplit(login.headers.get('location', '')).path:
        raise AlertError('O frontend exige MFA para a conta web configurada.')
    if not login.is_redirect or 'zbx_session' not in client.cookies:
        raise AlertError(f'Login web sem sessão autenticada (HTTP {login.status_code}).')
    graph = client.get(f'{url}/chart3.php', params={
        'name': items[0]['name'], 'from': 'now-1h', 'to': 'now', 'width': '800', 'height': '250',
        'items[0][itemid]': item_id, 'items[0][drawtype]': '5',
        'items[0][color]': color, 'items[0][sortorder]': '0',
    })
    content_type = graph.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if not graph.is_success or content_type != 'image/png' or not graph.content.startswith(PNG_SIGNATURE):
        raise AlertError(f'chart3.php não retornou PNG (HTTP {graph.status_code}); verifique sessão e permissões web.')
    return graph.content


def parse_message(message):
    match = re.search(r'Item ID:\s*([0-9]+)', message)
    item_id = match.group(1) if match else None
    tag = re.search(r'#([0-9a-fA-F]{6})#', message)
    if tag:
        return item_id, tag.group(1).upper(), message.replace(tag.group(0), '')
    return item_id, '00C800', message


def label_history_link(message, base_url, item_id):
    endpoint = f'{base_url}/history.php'
    expected = {'itemids[0]': [item_id], 'action': ['showgraph']}
    url = f'{endpoint}?{urlencode(expected, doseq=True)}'
    lines = []
    found = False
    for line in message.splitlines(keepends=True):
        text = line.strip()
        if text.startswith(f'{endpoint}?') and not re.search(r'\s|#', text):
            if parse_qs(text.partition('?')[2], keep_blank_values=True) == expected:
                if not found:
                    lines.extend(('Histórico do gráfico:\n', line))
                    found = True
                continue
        lines.append(line)
    if found:
        return ''.join(lines)
    return f'{message.rstrip()}\n\nHistórico do gráfico:\n{url}'


def send_to_whatsapp(client, gateway, recipients, message, image):
    # Preserva o contrato multipart que o gateway existente recebe.
    if not message.strip():
        raise AlertError('O gateway do WhatsApp exige uma mensagem, mesmo com anexo.')
    fields = {'recipients': recipients, 'message': message}
    if image is None:
        response = client.post(gateway, files={key: (None, value) for key, value in fields.items()})
    else:
        response = client.post(gateway, data=fields,
                               files={'file': ('zabbix_graph.jpg', image, 'image/jpeg')})
    if not response.is_success:
        raise AlertError(f'Gateway do WhatsApp retornou HTTP {response.status_code}.')


def main(argv):
    try:
        if len(argv) != 5:
            raise AlertError('Esperados: URL da API de envio, destinatários, assunto e mensagem.')
        gateway, recipients, subject, message = argv[1:]
        config = load_config()
        logger.add(LOG_FILE, rotation='10 MB', retention=1, diagnose=False)
        item_id, color, message = parse_message(message)
        try:
            if not item_id:
                raise AlertError('Item ID não encontrado na mensagem.')
            with httpx.Client(timeout=8, follow_redirects=False) as client:
                image = get_graph(client, config, item_id, color)
        except (AlertError, httpx.RequestError, KeyError, TypeError, IndexError) as exc:
            if not config.get('whatsapp_text_fallback', False):
                raise
            logger.warning('Gráfico indisponível ({}).',
                           str(exc) if isinstance(exc, AlertError) else type(exc).__name__)
            image = None
            message = f'{message.rstrip()}\n\nGráfico indisponível.'.lstrip()
        if item_id:
            message = label_history_link(message, config['zabbix_url'].rstrip('/'), item_id)
        with httpx.Client(timeout=60, follow_redirects=False) as client:
            send_to_whatsapp(client, gateway, recipients, f'{subject}\n\n{message}', image)
        if image is None:
            logger.info('Alerta sem gráfico aceito pelo gateway do WhatsApp.')
        else:
            logger.info('Gráfico do Item ID {} enviado ao gateway do WhatsApp.', item_id)
        return 0
    except AlertError as exc:
        logger.error('{}', exc)
    except Exception as exc:
        logger.error('Falha ao processar o alerta ({}).', type(exc).__name__)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
