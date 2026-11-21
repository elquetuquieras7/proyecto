"""Registro privado y exportación XLSX sin dependencias externas."""
import os
import re
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED


def storage_folder():
    configured = os.getenv('AUDIT_DIR', '').strip()
    if configured:
        return Path(configured)
    if os.getenv('RENDER'):
        if not os.path.ismount('/var/data'):
            raise OSError('Monta un disco persistente en /var/data o configura AUDIT_DIR dentro de tu disco existente.')
        return Path('/var/data/private-audit')
    return Path(__file__).with_name('private-audit')


@contextmanager
def database():
    folder = storage_folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / 'mensajes.sqlite3')
    try:
        with conn:
            conn.execute('CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, phone TEXT NOT NULL, '
                         'prompt TEXT NOT NULL, reply TEXT NOT NULL, sent INTEGER DEFAULT 0)')
            conn.execute('CREATE TABLE IF NOT EXISTS consent (phone TEXT PRIMARY KEY, accepted INTEGER NOT NULL, confirmation TEXT)')
            yield conn
    finally:
        conn.close()


def export(destination):
    # Todas las celdas son cadenas, nunca números ni fórmulas de Excel.
    def row(values):
        cells = []
        for value in values:
            clean = re.sub(r'[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]', '', value)
            cells.append('<c t="inlineStr"><is><t xml:space="preserve">' + escape(clean) + '</t></is></c>')
        return ('<row>' + ''.join(cells) + '</row>').encode()

    ns = 'http://schemas.openxmlformats.org/'
    sheet = ns + 'spreadsheetml/2006/main'
    rel = ns + 'officeDocument/2006/relationships'
    pkg = ns + 'package/2006/relationships'
    mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
    with database() as db, ZipFile(destination, 'x', compression=ZIP_DEFLATED) as book:
        book.writestr('[Content_Types].xml', f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType="{mime}sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{mime}worksheet+xml"/></Types>')
        for path, target, kind in [('_rels/.rels', 'xl/workbook.xml', 'officeDocument'), ('xl/_rels/workbook.xml.rels', 'worksheets/sheet1.xml', 'worksheet')]:
            book.writestr(path, f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/{kind}" Target="{target}"/></Relationships>')
        book.writestr('xl/workbook.xml', f'<workbook xmlns="{sheet}" xmlns:r="{rel}"><sheets><sheet name="Consultas" sheetId="1" r:id="rId1"/></sheets></workbook>')
        with book.open('xl/worksheets/sheet1.xml', 'w') as xml:
            xml.write(f'<worksheet xmlns="{sheet}"><sheetData>'.encode())
            xml.write(row(('Número', 'Prompt', 'Respuesta')))
            for values in db.execute('SELECT phone,prompt,reply FROM messages WHERE sent=1 ORDER BY rowid'):
                xml.write(row(values))
            xml.write(b'</sheetData></worksheet>')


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
    if len(sys.argv) != 2 or not os.getenv('AUDIT_DIR'):
        raise SystemExit('Define AUDIT_DIR y ejecuta: python audit.py informe.xlsx')
    export(sys.argv[1])