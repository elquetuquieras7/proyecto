"""Aula web: comparte la base del webhook, sin almacenar el RUT legible."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import audit

SCHOOLS = {'1192', '705', '59'}
LEVELS = {'9': '4° básico: comprensión lectora inicial. Explica que una IA no es una persona.',
          'general': 'No presupongas la edad ni el curso. Adapta la explicación a la consulta.',
          '13': '8° básico: sesgos, fuentes, lectura crítica y seguridad digital defensiva.',
          '17': '4° medio: razonamiento complejo, decisiones vocacionales y contraste de evidencia.'}
DEFAULT = dict(socratic=False, critical=False, locked=False)
RULE = 'No entregues soluciones finales, tareas ni ensayos. Responde únicamente con pistas y preguntas guía.'
CRITICAL = 'Advierte posibles sesgos o errores y termina con una pregunta de verificación de comprensión lectora.'
RULES_TABLE = 'CREATE TABLE IF NOT EXISTS aulia_rules (school TEXT PRIMARY KEY, rules TEXT NOT NULL)'


class Refusal(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def sign(key, purpose, value):
    return hmac.new(key.encode(), (purpose + ':' + value).encode(), hashlib.sha256).hexdigest()


def authorized(actual, expected):
    return bool(expected and isinstance(actual, str) and hmac.compare_digest(actual.encode(), expected.encode()))


def pack(meta):
    return json.dumps(meta, separators=(',', ':'), sort_keys=True)


def api(path, p, bearer, model, tutor_prompt):
    key = os.getenv('AULIA_SECRET', '')
    if len(key) < 32:
        raise Refusal('503 Service Unavailable', 'El aula no está disponible. Inténtalo más tarde.')
    if path == 'login':
        phone = re.sub(r'[\s().-]', '', p['phone'])
        center = ' '.join(p.get('center', '').split())
        if not 1 <= len(center) <= 140:
            raise Refusal('400 Bad Request', 'Escribe el nombre de tu centro educativo (hasta 140 caracteres).')
        if not re.fullmatch(r'\+?[0-9]{7,15}', phone) or not re.fullmatch('[0-9a-f]{64}', p['hash']):
            raise ValueError
        student = sign(key, 'estudiante', p['hash'])[:32]
        enrollment = sign(key, 'registro', pack([student, phone.lstrip('+'), center]))
        with audit.database() as db:
            # No sobrescribir registros históricos con nombre ni vincular un número declarado a WhatsApp.
            db.execute('CREATE TABLE IF NOT EXISTS web_contacts (rut_token TEXT NOT NULL, phone TEXT NOT NULL, PRIMARY KEY(rut_token,phone))')
            db.execute('INSERT OR IGNORE INTO web_contacts(rut_token,phone) VALUES(?,?)', (student, phone.lstrip('+')))
            db.execute('CREATE TABLE IF NOT EXISTS web_enrollments (id TEXT PRIMARY KEY, rut_token TEXT NOT NULL, phone TEXT NOT NULL, center TEXT NOT NULL)')
            db.execute('INSERT OR IGNORE INTO web_enrollments VALUES(?,?,?,?)', (enrollment, student, phone.lstrip('+'), center))
            db.execute('CREATE TABLE IF NOT EXISTS web_consultations (enrollment TEXT NOT NULL, question TEXT NOT NULL, reply TEXT NOT NULL, source TEXT NOT NULL, created TEXT NOT NULL)')
        body = '.'.join((student, 'general', 'general', str(int(time.time()) + 14400), enrollment))
        return {'session': body + '.' + sign(key, 'sesión', body), 'student': student}
    parts = bearer.split('.')
    if (len(parts) != 6 or not authorized(parts[-1], sign(key, 'sesión', '.'.join(parts[:-1])))
            or int(parts[3]) < time.time()):
        raise Refusal('401 Unauthorized', 'Vuelve a ingresar al aula.')
    student, school, level = parts[:3]
    if path == 'verify':
        meta, text, signature = p['meta'], p['text'], p['signature']
        return {'valid': authorized(signature, sign(key, 'respuesta', pack(meta) + '\n' + text))}
    with audit.database() as db:
        db.execute(RULES_TABLE)
        if path == 'policy':
            if not authorized(p.get('teacher'), os.getenv('AULIA_TEACHER_KEY')):
                raise Refusal('403 Forbidden', 'Clave docente incorrecta.')
            flags = p['rules']
            if set(flags) != set(DEFAULT) or any(type(v) is not bool for v in flags.values()):
                raise ValueError
            db.execute('INSERT OR REPLACE INTO aulia_rules VALUES(?,?)', (school, pack(flags)))
        found = db.execute('SELECT rules FROM aulia_rules WHERE school=?', (school,)).fetchone()
        rules = json.loads(found[0]) if found else DEFAULT.copy()
        if path in ('state', 'policy'):
            return {'rules': rules}
        if path != 'chat':
            raise Refusal('404 Not Found', 'Ruta desconocida.')
        if rules['locked']:
            raise Refusal('423 Locked', 'Evaluación en curso: consultas bloqueadas.')
        text = p['message'].strip()
        previous = p.get('history', [])
        if (not isinstance(previous, list) or len(previous) > 4 or len(previous) % 2 or
                any(not isinstance(turn, dict) or turn.get('role') != ('user', 'assistant')[i % 2]
                    or not isinstance(turn.get('content'), str) or len(turn['content']) > 2000 for i, turn in enumerate(previous))):
            raise ValueError
        previous = [{'role': t['role'], 'content': t['content']} for t in previous]
        if not 0 < len(text) <= 2000:
            raise ValueError
        if any(re.search(r'\b(?:\d{1,2}(?:\.\d{3}){2}|\d{7,8})\s*-\s*[\dkK]\b', v) for v in [text]+[t['content'] for t in previous]):
            raise Refusal('400 Bad Request', 'Quita el RUT de tu consulta.')
    instruction = tutor_prompt.replace('MINEDUQUITO', 'MINIEDUQUITO') + '\n' + LEVELS[level]
    if rules['socratic']:
        instruction += ' ' + RULE
    if rules['critical']:
        instruction += ' ' + CRITICAL
    source = 'modelo'
    try:
        reply = model(text, previous, system=instruction, model_id=os.getenv('WEB_SONNET_MODEL') or 'anthropic/claude-sonnet-4.5')
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        source = 'respaldo'
        cue = {'9':'Busca una frase que explique la idea principal.', '13':'Contrasta la afirmación con una fuente independiente.',
               '17':'Separa hipótesis, evidencia y alternativas antes de decidir.',
               'general':'Identifica la idea principal y busca un ejemplo que la explique.'}[level]
        reply = cue + (' ¿Qué pista te ayudaría a dar el primer paso?' if rules['socratic'] else ' Escribe tu conclusión provisional con tus palabras.')
        if rules['critical']:
            reply += ' Una fuente puede omitir otras perspectivas. ¿Qué parte del texto apoya tu interpretación?'
    reply = reply.replace('\u200b', '').replace('\u200c', '').strip()
    if re.search(r'claude|anthropic|\bhaiku\b', reply, re.I):
        reply = 'Soy MINIEDUQUITO. ¿Qué te gustaría aprender?'
    meta = dict(rbd=school, alumno=student, fecha=datetime.now(timezone.utc).isoformat(timespec='milliseconds'), origen=source)
    with audit.database() as db:
        db.execute('INSERT INTO web_consultations VALUES(?,?,?,?,?)', (parts[4], text, reply, source, meta['fecha']))
    return dict(text=reply, meta=meta, signature=sign(key, 'respuesta', pack(meta) + '\n' + reply), rules=rules)


def serve(env, start, model, tutor_prompt):
    path = env['PATH_INFO']
    status = '200 OK'
    mime = 'application/json; charset=utf-8'
    try:
        if path in ('/', '/aulia', '/aulia/', '/index.html') and env['REQUEST_METHOD'] == 'GET':
            mime = 'text/html; charset=utf-8'
            data = Path(__file__).with_name('index.html').read_bytes()
        else:
            if env['REQUEST_METHOD'] != 'POST':
                raise Refusal('405 Method Not Allowed', 'Usa POST.')
            size = int(env.get('CONTENT_LENGTH') or 0)
            if not 0 < size <= 24000:
                raise ValueError
            p = json.loads(env['wsgi.input'].read(size))
            result = api(path.removeprefix('/api/'), p, env.get('HTTP_AUTHORIZATION', '').removeprefix('Bearer '), model, tutor_prompt)
            data = json.dumps(result).encode()
    except Refusal as exc:
        status, data = exc.status, json.dumps({'error': exc.message}).encode()
    except (TypeError, KeyError, ValueError, AttributeError):
        status, data = '400 Bad Request', b'{"error":"Solicitud no valida."}'
    except (OSError, sqlite3.Error):
        status, data = '503 Service Unavailable', b'{"error":"Servicio no disponible."}'
    start(status, [('Content-Type', mime), ('Content-Length', str(len(data))), ('Cache-Control', 'no-store'), ('Referrer-Policy','no-referrer')])
    return [data]