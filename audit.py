"""Registro privado y exportación XLSX sin dependencias externas."""
import os
import io
import json
import re
import sqlite3
import sys
import textwrap
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED


SCHEMA = ('CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, phone TEXT NOT NULL, '
          'prompt TEXT NOT NULL, reply TEXT NOT NULL, sent INTEGER DEFAULT 0)',
          'CREATE TABLE IF NOT EXISTS consent (phone TEXT PRIMARY KEY, accepted INTEGER NOT NULL, confirmation TEXT)',
          'CREATE TABLE IF NOT EXISTS students (phone TEXT PRIMARY KEY, name TEXT, notice_id TEXT, confirmation TEXT)',
          'CREATE TABLE IF NOT EXISTS student_courses (phone TEXT PRIMARY KEY, course TEXT, notice_id TEXT, confirmation TEXT)',
          'CREATE TABLE IF NOT EXISTS wa_dispatch (id TEXT PRIMARY KEY, owner TEXT NOT NULL)')


def external():
    return turso_enabled() or any(os.getenv(key) for key in ('D1_ACCOUNT_ID', 'D1_DATABASE_ID', 'D1_API_TOKEN'))


def turso_enabled():
    return bool(os.getenv('TURSO_DATABASE_URL') or os.getenv('TURSO_AUTH_TOKEN'))


class Turso:
    def __init__(self):
        url = os.getenv('TURSO_DATABASE_URL', '').strip().removesuffix('/')
        match = re.fullmatch(r'(?:libsql|https)://([a-z0-9-]+(?:\.[a-z0-9-]+)*\.turso\.io)', url)
        self.token = os.getenv('TURSO_AUTH_TOKEN', '').strip()
        if not match or not self.token:
            raise OSError('Revisa TURSO_DATABASE_URL y TURSO_AUTH_TOKEN en Render.')
        self.url = 'https://' + match[1] + '/v2/pipeline'

    def execute(self, sql, params=()):
        args = [{'type': 'integer' if isinstance(p, int) else 'text', 'value': str(p)} for p in params]
        body = {'requests': [{'type': 'execute', 'stmt': {'sql': sql, 'args': args}}, {'type': 'close'}]}
        req = Request(self.url, data=json.dumps(body).encode(), headers={
            'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with urlopen(req, timeout=12) as response:
                result = json.load(response)['results'][0]
            if result['type'] != 'ok':
                raise ValueError
            def decode(cell):
                if cell['type'] == 'integer':
                    return int(cell['value'])
                return cell.get('value')
            return Rows([decode(cell) for cell in row] for row in result['response']['result']['rows'])
        except (OSError, KeyError, ValueError, IndexError, TypeError):
            raise OSError('No se pudo consultar Turso. Revisa la base, el token de escritura y las cuotas.') from None


class D1:
    def __init__(self):
        account, database, self.token = (os.getenv(key, '').strip() for key in ('D1_ACCOUNT_ID', 'D1_DATABASE_ID', 'D1_API_TOKEN'))
        if not (re.fullmatch('[a-fA-F0-9]{32}', account) and re.fullmatch(r'[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}', database) and self.token):
            raise OSError('Revisa D1_ACCOUNT_ID, D1_DATABASE_ID y D1_API_TOKEN en Render.')
        self.url = f'https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/raw'

    def execute(self, sql, params=()):
        request = Request(self.url, data=json.dumps({'sql': sql, 'params': list(map(str, params))}).encode(), headers={
            'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=12) as response:
                result = json.load(response)
            if not result['success'] or not result['result'][0]['success']:
                raise ValueError
            if not sql.startswith('SELECT'):
                return Rows()
            return Rows(result['result'][0]['results']['rows'])
        except (OSError, KeyError, IndexError, ValueError, TypeError):
            raise OSError('Consulta D1 fallida. Revisa el token, permisos, cuotas y conexión.') from None


class Rows(list):
    def fetchone(self):
        return self[0] if self else None


def initialize():
    with database() as db:
        if external():
            for sql in SCHEMA:
                db.execute(sql)


def storage_folder():
    configured = os.getenv('AUDIT_DIR', '').strip()
    if configured:
        return Path(configured)
    if os.getenv('RENDER'):
        if not os.path.ismount('/var/data'):
            raise OSError('Para Render Free configura TURSO_DATABASE_URL y TURSO_AUTH_TOKEN.')
        return Path('/var/data/private-audit')
    return Path(__file__).with_name('private-audit')


@contextmanager
def database():
    if external():
        yield Turso() if turso_enabled() else D1()
        return
    folder = storage_folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / 'mensajes.sqlite3')
    try:
        with conn:
            for sql in SCHEMA:
                conn.execute(sql)
            yield conn
    finally:
        conn.close()


def export(destination):
    # Todas las celdas son cadenas, nunca números ni fórmulas de Excel.
    def row(values):
        cells = []
        for col, value in enumerate(values):
            clean = re.sub(r'[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', value)
            cells.append(f'<c t="inlineStr" s="{int(col >= 3)}"><is><t xml:space="preserve">' + escape(clean) + '</t></is></c>')
        lines = max(sum(max(1, len(textwrap.wrap(line, width=80))) for line in text.split('\n')) for text in values[3:])
        height = min(409, max(30, lines * 16 + 4))
        return (f'<row ht="{height}" customHeight="1">' + ''.join(cells) + '</row>').encode()

    ns = 'http://schemas.openxmlformats.org/'
    sheet = ns + 'spreadsheetml/2006/main'
    rel = ns + 'officeDocument/2006/relationships'
    pkg = ns + 'package/2006/relationships'
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
    with database() as db, ZipFile(destination, 'x', compression=ZIP_DEFLATED) as book:
        book.writestr('[Content_Types].xml', f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{mime}worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="{mime}styles+xml"/></Types>')
        book.writestr('_rels/.rels', f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        book.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
        book.writestr('xl/styles.xml', f'''<styleSheet xmlns="{sheet}">
<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>
<cellXfs count="2"><xf xfId="0" applyAlignment="1"><alignment vertical="top"/></xf>
<xf xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>''')
        book.writestr('xl/workbook.xml', f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="Consultas" sheetId="1" r:id="rId1"/></sheets></workbook>')
        with book.open('xl/worksheets/sheet1.xml', 'w') as xml:
            xml.write(f'<worksheet xmlns="{sheet}"><sheetFormatPr defaultRowHeight="30"/><cols><col min="1" max="1" width="24" customWidth="1"/><col min="2" max="2" width="30" customWidth="1"/><col min="3" max="3" width="20" customWidth="1"/><col min="4" max="5" width="90" customWidth="1"/></cols><sheetData>'.encode())
            xml.write(row(('Teléfono', 'Nombre', 'Curso', 'Pregunta', 'Respuesta')))
            last = 0
            while True:
                rows = list(db.execute("SELECT m.rowid,m.phone,COALESCE(s.name,''),COALESCE(c.course,''),m.prompt,m.reply FROM messages m LEFT JOIN students s ON m.phone=s.phone LEFT JOIN student_courses c ON m.phone=c.phone WHERE m.sent=1 AND m.rowid>? ORDER BY m.rowid LIMIT 50", (last,)))
                for last, *values in rows:
                    xml.write(row(values))
                if len(rows) < 50:
                    break
            xml.write(b'</sheetData></worksheet>')


def report_bytes():
    if external():
        with io.BytesIO() as stream:
            export(stream)
            return stream.getvalue()
    return refresh_report().read_bytes()


def refresh_report():
    folder = storage_folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / 'informe-oficial.xlsx'
    if target.exists() and not (folder / 'mensajes.sqlite3').is_file():
        raise OSError('Falta la base del registro; no se reemplazará el informe existente')
    with NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as temp:
        pending = Path(temp.name)
    try:
        with pending.open('wb') as stream:
            export(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)
    return target


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Ejecuta: python audit.py informe.xlsx con el entorno del registro configurado')
    export(sys.argv[1])