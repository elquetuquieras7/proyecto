"""Cliente del puente privado hacia la hoja de Google Drive."""
import json
import os
import re
from urllib.request import Request, urlopen


def enabled():
    return any(os.getenv(k) for k in ('SHEETS_SCRIPT_URL', 'SHEETS_SECRET'))


def call(action, **fields):
    url = os.getenv('SHEETS_SCRIPT_URL', '').strip()
    secret = os.getenv('SHEETS_SECRET', '')
    if not re.fullmatch(r'https://script\.google\.com/macros/s/[\w-]+/exec', url) or len(secret) < 32:
        raise OSError('Configura SHEETS_SCRIPT_URL (/exec) y SHEETS_SECRET (mínimo 32 caracteres).')
    req = Request(url, data=json.dumps(dict(action=action, secret=secret, **fields)).encode(),
                  headers={'Content-Type': 'application/json'})
    try:
        with urlopen(req, timeout=25) as response:
            result = json.load(response)
        if result['ok'] is True:
            return result['value']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise OSError('Revisa el despliegue de Apps Script, su acceso, el secreto y los permisos de Drive.')