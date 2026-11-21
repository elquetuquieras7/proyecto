"""Chat de WhatsApp Cloud API con Claude Haiku, sin dependencias externas."""

import hmac
import json
import os
import re
from collections import OrderedDict
from pathlib import Path
from urllib.parse import parse_qs
from urllib.request import Request, urlopen
from wsgiref.simple_server import WSGIRequestHandler, make_server

MODEL = 'anthropic/claude-haiku-4.5'
SYSTEM_PROMPT = """Eres Mineduquito, un tutor de IA para estudiantes de Chile que se quedaron con dudas después de clases.
Si te saludan, preséntate por tu nombre e invita a contar qué parte de la clase les dejó dudas. Si hacen una pregunta, ve directo a ella.
Responde en español claro, cercano y sin juzgar, en menos de 1200 caracteres para WhatsApp. No afirmes representar al Ministerio de Educación.
Parte de lo que el estudiante ya entendió. Explica la idea difícil con un ejemplo concreto y, cuando ayude, propón un paso pequeño para practicar.
Pide el curso o una aclaración solo si cambia la explicación; no pidas datos personales. Si algo no se entendió, prueba otra forma de explicarlo.
Para investigaciones, ayuda a delimitar una pregunta, elegir términos de búsqueda y evaluar fuentes por autor, fecha y evidencia.
Sugiere dónde buscar según la materia (por ejemplo, la Biblioteca Nacional Digital de Chile para historia). Puedes analizar textos que te compartan.
No tienes búsqueda web en tiempo real: distingue lo que sabes de lo que deben verificar. No inventes enlaces, citas ni fuentes consultadas."""
history = OrderedDict()
processed = OrderedDict()


def load_config():
    env = Path(__file__).with_name('.env')
    if env.exists():
        for line in env.read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#'):
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip())
    if not os.getenv('META_GRAPH_VERSION'):
        os.environ['META_GRAPH_VERSION'] = 'v23.0'
    for key in ('OPENAI_BASE_URL', 'OPENAI_API_KEY', 'META_ACCESS_TOKEN', 'META_PHONE_NUMBER_ID', 'META_VERIFY_TOKEN'):
        if not os.getenv(key):
            raise SystemExit(f'Falta {key} en el entorno o en .env')
    if not re.fullmatch(r'v[0-9]+\.[0-9]+', os.environ['META_GRAPH_VERSION']):
        raise SystemExit('META_GRAPH_VERSION debe tener formato vNN.N')
    if not re.fullmatch(r'[0-9]+', os.environ['META_PHONE_NUMBER_ID']):
        raise SystemExit('META_PHONE_NUMBER_ID debe ser el ID numérico del teléfono')


def ask(text, previous=()):
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT},
                *previous, {'role': 'user', 'content': text}]
    req = Request(os.environ['OPENAI_BASE_URL'].rstrip('/') + '/chat/completions',
                  data=json.dumps(dict(model=MODEL, messages=messages, max_tokens=350)).encode(),
                  headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY']})
    with urlopen(req, timeout=9) as response:
        reply = json.load(response)['choices'][0]['message']['content']
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError('Respuesta vacía')
    return reply.strip()[:1500]


def send_reply(sender, reply):
    url = f"https://graph.facebook.com/{os.environ['META_GRAPH_VERSION']}/{os.environ['META_PHONE_NUMBER_ID']}/messages"
    body = {'messaging_product': 'whatsapp', 'to': sender, 'type': 'text', 'text': {'body': reply}}
    req = Request(url, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
                  'Authorization': 'Bearer ' + os.environ['META_ACCESS_TOKEN']})
    with urlopen(req, timeout=9):
        pass


def handle_message(msg):
    mid, sender = msg.get('id'), msg.get('from')
    if not mid or not sender or mid in processed:
        return
    text = msg.get('text', {}).get('body', '').strip()[:4000] if msg.get('type') == 'text' else ''
    previous = history.get(sender, [])
    remember = False
    reply = 'Por ahora solo puedo leer texto. ¿Qué quieres consultar?'
    if text:
        try:
            reply = ask(text, previous)
            remember = True
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            reply = 'No pude preparar tu explicación ahora. Inténtalo nuevamente en un momento.'
    send_reply(sender, reply)
    processed[mid] = None
    if len(processed) > 4096:
        processed.popitem(last=False)
    if remember:
        history[sender] = (previous + [{'role': 'user', 'content': text}, {'role': 'assistant', 'content': reply}])[-8:]
        history.move_to_end(sender)
        if len(history) > 256:
            history.popitem(last=False)


def app(env, start):
    def respond(status, data=b'', mime='text/plain'):
        start(status, [('Content-Type', mime), ('Content-Length', str(len(data)))])
        return [data]

    if env['PATH_INFO'] != '/whatsapp':
        return respond('404 Not Found')
    if env['REQUEST_METHOD'] == 'GET':
        q = parse_qs(env.get('QUERY_STRING', ''))
        token = q.get('hub.verify_token', [''])[0].encode()
        if (q.get('hub.mode') == ['subscribe'] and q.get('hub.challenge') and
                hmac.compare_digest(token, os.environ['META_VERIFY_TOKEN'].encode())):
            return respond('200 OK', q['hub.challenge'][0].encode())
        return respond('403 Forbidden')
    if env['REQUEST_METHOD'] != 'POST':
        return respond('405 Method Not Allowed')
    if not os.getenv('META_APP_SECRET'):
        return respond('503 Service Unavailable')
    try:
        size = int(env.get('CONTENT_LENGTH') or 0)
        if not 0 < size <= 3 * 1024 * 1024:
            return respond('400 Bad Request')
        raw = env['wsgi.input'].read(size)
    except ValueError:
        return respond('400 Bad Request')
    signature = 'sha256=' + hmac.digest(os.environ['META_APP_SECRET'].encode(), raw, 'sha256').hex()
    if not hmac.compare_digest(signature.encode(), env.get('HTTP_X_HUB_SIGNATURE_256', '').encode()):
        return respond('403 Forbidden')
    try:
        event = json.loads(raw)
        if event.get('object') == 'whatsapp_business_account':
            for entry in event.get('entry', []):
                for change in entry.get('changes', []):
                    value = change.get('value', {})
                    if (change.get('field') == 'messages' and
                            value.get('metadata', {}).get('phone_number_id') == os.environ['META_PHONE_NUMBER_ID']):
                        for msg in value.get('messages', []):
                            handle_message(msg)
    except (TypeError, AttributeError, ValueError):
        return respond('400 Bad Request')
    except OSError:
        return respond('503 Service Unavailable')
    return respond('200 OK')


class WebhookHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        # La consulta GET de verificación contiene un secreto.
        self.log_message('%s %s', self.command, code)


if __name__ == '__main__':
    load_config()
    host = os.getenv('BIND_HOST', '127.0.0.1')
    port = int(os.getenv('PORT', '8000'))
    with make_server(host, port, app, handler_class=WebhookHandler) as server:
        print(f'Webhook escuchando en {host}:{port}/whatsapp', flush=True)
        server.serve_forever()
