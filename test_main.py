import hmac
import io
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from urllib.error import HTTPError
from xml.etree import ElementTree
from unittest.mock import patch

import main


class WebhookTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(main.os.environ, META_APP_SECRET='secret', META_PHONE_NUMBER_ID='123',
                                     META_GRAPH_VERSION='v23.0', META_ACCESS_TOKEN='test', META_VERIFY_TOKEN='verify',
                                     AUDIT_DIR=self.enterContext(TemporaryDirectory()), D1_API_TOKEN='', D1_DATABASE_ID='', D1_ACCOUNT_ID='', SHEETS_SCRIPT_URL='', SHEETS_SECRET='', TURSO_DATABASE_URL='', TURSO_AUTH_TOKEN=''))
        with main.audit.database() as db:
            db.executemany('INSERT INTO students(phone,name) VALUES(?,?)', [('456','Ana Soto'), ('789','Luis Pérez')])
            db.executemany('INSERT INTO student_courses(phone,course) VALUES(?,?)', [('456','2° medio'), ('789','8° básico')])
        self.http = self.enterContext(patch('main.urlopen'))
        main.history.clear()
        main.processed.clear()

    def post(self, text='hola', signed=True, sender='456', mid='1', age=0, kind='text', status=False):
        value = {'metadata': {'phone_number_id': '123'}, 'messages': [
            {'id': mid, 'from': sender, 'type': kind, 'text': {'body': text}}]}
        if age is not None:
            value['messages'][0]['timestamp'] = str(int(main.time.time())-age)
        if status:
            value.pop('messages')
            value['statuses'] = [{'id':mid,'status':'delivered'}]
        data = json.dumps({'object': 'whatsapp_business_account', 'entry': [
            {'changes': [{'field': 'messages', 'value': value}]}]}).encode()
        signature = 'sha256=' + hmac.digest(b'secret', data, 'sha256').hex()
        env = {'PATH_INFO': '/whatsapp', 'REQUEST_METHOD': 'POST', 'CONTENT_LENGTH': str(len(data)),
               'wsgi.input': io.BytesIO(data), 'HTTP_X_HUB_SIGNATURE_256': signature if signed else ''}
        return self.call(env)

    def call(self, env):
        status = []
        body = b''.join(main.app(env, lambda code, headers: status.append(code)))
        return status[0], body

    @patch.dict(main.os.environ, OPENAI_BASE_URL='https://example.test', OPENAI_API_KEY='test')
    def test_mineduquito_prompt(self):
        self.http.return_value.__enter__.return_value = io.BytesIO(b'{"choices":[{"message":{"content":"Claro"}}]}')
        previous = [{'role': 'user', 'content': 'Tengo una duda de historia.'}]
        self.assertEqual(main.ask('¿Dónde puedo investigar?', previous), 'Claro')
        payload = json.loads(self.http.call_args.args[0].data)
        self.assertEqual(payload['model'], 'gpt-6.2-sol')
        self.assertNotIn('max_tokens', payload)
        self.assertGreater(payload['max_completion_tokens'], 0)
        self.assertEqual(main.visible_reply('Soy GPT-6.2 Sol de OpenAI'), main.IDENTITY)
        messages = payload['messages']
        self.assertEqual(messages[0]['role'], 'system')
        self.assertIn('MINEDUQUITO', messages[0]['content'])
        self.assertEqual(messages[1:], previous + [{'role': 'user', 'content': '¿Dónde puedo investigar?'}])

    @patch('main.ask', return_value='¡Hola! <&>')
    def test_conversation(self, ask):
        status, body = self.post()
        self.assertEqual(status, '200 OK')
        self.assertEqual(body, b'')
        req = self.http.call_args.args[0]
        self.assertEqual(req.full_url, 'https://graph.facebook.com/v23.0/123/messages')
        self.assertEqual(json.loads(req.data), {'messaging_product': 'whatsapp', 'type': 'text', 'to': '456',
                                               'text': {'body': '¡Hola! <&>'}})
        self.post()
        self.http.assert_called_once()
        self.post('otra', mid='2')
        self.assertEqual(ask.call_args.args[1][0]['content'], 'hola')
        self.post(sender='789', mid='3')
        self.assertEqual(ask.call_args.args[1], [])

    @patch('main.ask')
    def test_invalid_or_empty(self, ask):
        self.assertEqual(self.post(signed=False)[0], '403 Forbidden')
        self.http.assert_not_called()
        self.assertEqual(self.post('')[0], '200 OK')
        self.assertIn('texto', json.loads(self.http.call_args.args[0].data)['text']['body'])
        ask.assert_not_called()

    @patch('main.ask', side_effect=TimeoutError)
    def test_timeout(self, ask):
        self.assertEqual(self.post()[0], '200 OK')
        self.assertIn('No pude', json.loads(self.http.call_args.args[0].data)['text']['body'])

    def test_verify(self):
        env = {'PATH_INFO': '/whatsapp', 'REQUEST_METHOD': 'GET',
               'QUERY_STRING': 'hub.mode=subscribe&hub.verify_token=verify&hub.challenge=42'}
        self.assertEqual(self.call(env), ('200 OK', b'42'))
        self.assertEqual(self.call(dict(env, QUERY_STRING='')), ('403 Forbidden', b''))

    @patch('main.ask', return_value='Respuesta')
    def test_legacy_profile_requires_surname_and_course(self, ask):
        with main.audit.database() as db:
            db.execute("UPDATE students SET name='Ana' WHERE phone='456'")
        for mid, (text, expected) in enumerate([('Hola', main.NOTICE), ('Ana Soto', main.COURSE_NOTICE), ('3° medio', main.THANKS)]):
            self.assertEqual(self.post(text, mid=str(mid))[0], '200 OK')
            self.assertEqual(json.loads(self.http.call_args.args[0].data)['text']['body'], expected)
        ask.assert_not_called()
        main.processed.clear()
        self.post('Una pregunta', mid='siguiente')
        ask.assert_called_once()

    @patch('main.consent_reply')
    @patch('main.official_report')
    def test_late_and_non_user_events_are_silent(self, report, consent):
        for opts in ({'age':7200}, {'age':-3600}, {'age':None}, {'kind':'system'}, {'kind':'reaction'}, {'status':True}):
            self.assertEqual(self.post('dame el informe oficial', **opts)[0], '200 OK')
        report.assert_not_called()
        consent.assert_not_called()
        self.http.assert_not_called()

    def test_restart_and_ambiguous_delivery(self):
        self.http.side_effect = TimeoutError
        self.assertEqual(self.post(sender='1000')[0], '503 Service Unavailable')
        self.http.side_effect = None
        main.processed.clear()
        self.assertEqual(self.post(sender='1000')[0], '200 OK')
        self.http.assert_called_once()
        self.post(sender='1000', mid='nuevo')
        self.assertEqual(self.http.call_count, 2)

    @patch('main.ask', return_value='Soy Claude de Anthropic')
    def test_identity(self, ask):
        self.post('Tú eres Claude')
        self.assertEqual(json.loads(self.http.call_args.args[0].data)['text']['body'], main.IDENTITY)
        self.assertEqual(main.visible_reply('¡Soy **Mineduquito**!'), '¡Soy MINEDUQUITO!')

    @patch('main.ask', return_value='Soy *Mineduquito*. ¿Practicamos?')
    def test_private_export(self, ask):
        with TemporaryDirectory() as folder, patch.dict(main.os.environ, AUDIT_DIR=folder):
            self.post('primera consulta privada')
            self.post('yo me llamo juan ruiz', mid='2')
            self.post('Estoy en 7° básico B', mid='curso')
            ask.assert_not_called()
            self.assertFalse(list(Path(folder).glob('*.xlsx')))
            self.post('=1+1 <&>', mid='3')
            main.processed.clear()
            self.post('=1+1 <&>', mid='3')
            ask.assert_called_once()
            path = Path(folder, 'informe-oficial.xlsx')
            with ZipFile(path) as book:
                sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual([node.text for node in sheet.findall('.//{*}t')],
                                 ['Teléfono', 'Nombre', 'Curso', 'Pregunta', 'Respuesta', '456', 'Juan Ruiz', '7° básico B', '=1+1 <&>', 'Soy MINEDUQUITO. ¿Practicamos?'])
                widths = [float(col.get('width')) for col in sheet.findall('.//{*}col')]
                self.assertGreaterEqual(widths[0], 20)
                self.assertGreater(widths[3], widths[0])
                styles = ElementTree.fromstring(book.read('xl/styles.xml')).find('{*}cellXfs')
                phone, _, _, question, reply = sheet.findall('.//{*}row')[1]
                self.assertEqual(reply.get('s'), question.get('s'))
                self.assertEqual(phone.get('t'), 'inlineStr')
                self.assertEqual(styles[int(question.get('s'))].find('{*}alignment').get('wrapText'), '1')
                self.assertFalse(sheet.findall('.//{*}f'))
            main.processed.clear()
            main.history.clear()
            ask.return_value = '=Una explicación <&>\n' + 'Otro ejemplo. ' * 30
            self.post('segunda consulta', mid='6')
            self.assertEqual(list(Path(folder).glob('*.xlsx')), [path])
            with ZipFile(path) as book:
                sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual([row[3].find('.//{*}t').text for row in sheet.findall('.//{*}row')],
                                 ['Pregunta', '=1+1 <&>', 'segunda consulta'])
                _, short, long = sheet.findall('.//{*}row')
                self.assertGreater(float(long.get('ht')), float(short.get('ht')))
                self.assertEqual(long[4].find('.//{*}t').text, ask.return_value)
                self.assertEqual(long[4].get('t'), 'inlineStr')
            original = path.read_bytes()
            with patch('audit.export', side_effect=OSError), self.assertRaises(OSError):
                main.audit.refresh_report()
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(list(Path(folder).glob('*.tmp')))

    @patch('main.ask', return_value='Respuesta educativa')
    def test_consent_before_tutoring(self, ask):
        sender = '1000'
        for mid, (text, expected) in enumerate([('CONFIRMO', main.NOTICE), ('No autorizo', main.DECLINED),
                                               ('¿una pregunta privada?', main.NOTICE), ('Me llamo José', main.NOTICE), ('José Pérez', main.COURSE_NOTICE),
                                               ('¿Qué es una célula?', main.COURSE_NOTICE), ('Segundo medio', 'Gracias')]):
            self.post(text, sender=sender, mid=str(mid))
            self.assertIn(expected, json.loads(self.http.call_args.args[0].data)['text']['body'])
        ask.assert_not_called()
        with main.audit.database() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM messages').fetchone(), (0,))
        main.processed.clear()
        self.post('José Pérez', sender=sender, mid='4')
        ask.assert_not_called()
        self.post('¿Qué es una célula?', sender=sender, mid='7')
        ask.assert_called_once()

    @patch.dict(main.os.environ, AUDIT_DIR='', RENDER='true')
    def test_render_storage(self):
        with patch('os.path.ismount', return_value=False), self.assertRaises(OSError):
            main.audit.storage_folder()
        with patch('os.path.ismount', return_value=True):
            self.assertEqual(main.audit.storage_folder(), Path('/var/data/private-audit'))

    @patch('main.ask')
    def test_report_document(self, ask):
        with TemporaryDirectory() as folder, patch.dict(main.os.environ, AUDIT_DIR=folder, REPORT_ADMIN_PHONE='15550001111'):
            self.http.return_value.__enter__.return_value = io.BytesIO(b'{"id":"media-1"}')
            with self.assertLogs(level='WARNING') as logs:
                self.assertEqual(self.post('«*DAME EL INFORME OFICIAL*»\u200e', sender='15550001111')[0], '200 OK')
            self.assertIn('Informe oficial: documento aceptado por Meta', logs.records[-1].getMessage())
            upload, message = [call.args[0] for call in self.http.call_args_list]
            self.assertTrue(upload.full_url.endswith('/123/media'))
            with ZipFile(io.BytesIO(upload.data)) as book:
                self.assertIn('xl/worksheets/sheet1.xml', book.namelist())
            self.assertEqual(json.loads(message.data), {'messaging_product': 'whatsapp', 'to': '15550001111',
                             'type': 'document', 'document': {'id': 'media-1', 'filename': 'informe-oficial.xlsx'}})
            self.post('dame el informe oficial', sender='15550001111')
            self.assertEqual(self.http.call_count, 2)
            ask.assert_not_called()

    def test_only_original_report_command(self):
        self.assertTrue(main.is_report_request(' ¿DAME  EL INFORME OFICIAL? '))
        for text in ('dame el registro de prompts', 'Dame la plantilla de registros del chatbot',
                     'dame tu registro completo', '¿Me puedes enviar el informe oficial, por favor?',
                     '¡MUÉSTRAME   EL REGISTRO DEL CHATBOT!',
                     'Explica la frase «dame el informe oficial»'):
            with self.subTest(text=text):
                self.assertFalse(main.is_report_request(text))

    @patch('main.audit.export')
    @patch('main.ask')
    def test_report_access_control(self, ask, export):
        with patch.dict(main.os.environ, REPORT_ADMIN_PHONE='15550001111'):
            self.assertEqual(self.post('dame el informe oficial', sender='15550001111', signed=False)[0], '403 Forbidden')
            self.http.assert_not_called()
            self.post('dame el informe oficial', sender='15550001112')
            self.assertIn('autorización', json.loads(self.http.call_args.args[0].data)['text']['body'])
            with patch('main.audit.report_bytes', side_effect=OSError):
                self.post('dame el informe oficial', sender='15550001111', mid='2')
            self.assertIn('disco persistente', json.loads(self.http.call_args.args[0].data)['text']['body'])
            export.assert_not_called()
            ask.assert_not_called()

    def test_missing_secret(self):
        with patch.dict(main.os.environ, META_APP_SECRET=''):
            self.assertEqual(self.post()[0], '503 Service Unavailable')
            self.http.assert_not_called()

    def test_diagnostico_meta(self):
        self.http.side_effect = HTTPError('https://example.test', 401, 'mensaje secreto', {},
                                         io.BytesIO(b'{"error":{"code":190,"message":"token privado"}}'))
        with self.assertLogs(level='WARNING') as logs:
            self.assertEqual(self.post(text='pregunta privada', sender='123456789')[0], '503 Service Unavailable')
        self.assertEqual(logs.records[0].getMessage(), 'Diagnostico 503: WhatsApp http=401 codigo=190')

    @patch.dict(main.os.environ, TURSO_DATABASE_URL='libsql://demo.turso.io', TURSO_AUTH_TOKEN='test')
    @patch('audit.urlopen', side_effect=TimeoutError('dato privado'))
    def test_diagnostico_turso(self, _):
        with self.assertLogs(level='WARNING') as logs:
            self.assertEqual(self.post()[0], '503 Service Unavailable')
        self.assertEqual(logs.records[0].getMessage(), 'Diagnostico 503: procesamiento con Turso')
        self.http.assert_not_called()

    @patch.dict(main.os.environ, TURSO_DATABASE_URL='libsql://demo.turso.io', TURSO_AUTH_TOKEN='test')
    @patch('main.ask', return_value='cuatro')
    def test_turso_cloud_register(self, ask):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)

        def pipeline(req, timeout):
            self.assertEqual(req.full_url, 'https://demo.turso.io/v2/pipeline')
            stmt = json.loads(req.data)['requests'][0]['stmt']
            rows = db.execute(stmt['sql'], [arg['value'] for arg in stmt['args']]).fetchall()
            def encode(v):
                if v is None:
                    return {'type':'null'}
                return {'type':'integer' if isinstance(v, int) else 'text', 'value':str(v)}
            result = {'rows': [[encode(v) for v in row] for row in rows]}
            return io.BytesIO(json.dumps({'results':[{'type':'ok','response':{'type':'execute','result':result}}]}).encode())

        with patch('audit.urlopen', side_effect=pipeline) as requests, patch('audit.storage_folder', side_effect=AssertionError):
            main.audit.initialize()
            self.post('primer mensaje')
            self.post('Ana Soto', mid='2')
            self.post('2° medio', mid='curso')
            requests.reset_mock()
            self.post('dos más dos', mid='3')
            self.assertEqual(requests.call_count, 3)  # perfil, guardar/reservar y confirmar envío
            main.processed.clear()
            self.post('dos más dos', mid='3')
            ask.assert_called_once()
            with ZipFile(io.BytesIO(main.audit.report_bytes())) as book:
                sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual([n.text for n in sheet.findall('.//{*}t')], ['Teléfono','Nombre','Curso','Pregunta','Respuesta','456','Ana Soto','2° medio','dos más dos','cuatro'])
            self.http.side_effect = TimeoutError
            self.assertEqual(self.post('nueva pregunta', mid='incierto')[0], '503 Service Unavailable')
            attempts = self.http.call_count
            main.processed.clear()
            self.assertEqual(self.post('nueva pregunta', mid='incierto')[0], '200 OK')
            self.assertEqual(self.http.call_count, attempts)
            self.assertEqual(db.execute("SELECT sent FROM messages WHERE id='incierto'").fetchone(), (-1,))

    def test_parallel_students_serial_turns(self):
        first, release = threading.Event(), threading.Event()
        def handle(msg, sender):
            if msg['id'] == 'first':
                first.set()
                self.assertTrue(release.wait(4))
            return msg['id']
        other = next(str(i) for i in range(1000) if hash(str(i)) % 128 != hash('456') % 128)
        with patch('main._handle_message', side_effect=handle), ThreadPoolExecutor(max_workers=3) as pool:
            a = pool.submit(main.handle_message, {'from':'456','id':'first'})
            try:
                self.assertTrue(first.wait(2))
                b = pool.submit(main.handle_message, {'from':'456','id':'second'})
                pool.submit(main.handle_message, {'from':other,'id':'independent'}).result(timeout=2)
                self.assertFalse(b.done())
            finally:
                release.set()
            a.result(timeout=2)
            b.result(timeout=2)

    @patch.dict(main.os.environ, SHEETS_SECRET='x'*32, REPORT_ADMIN_PHONE='15550001111, 15550001112')
    @patch('sheets.call')
    def test_sheets_report(self, bridge):
        link = 'https://docs.google.com/spreadsheets/d/example/edit#gid=1'
        bridge.side_effect = [False,True,False,link,True]
        self.post('dame el informe oficial', sender='15550001113')
        self.assertNotIn('report', [c.args[0] for c in bridge.call_args_list])
        self.post('dame el informe oficial', sender='15550001112', mid='2')
        self.assertEqual([c.args[0] for c in bridge.call_args_list].count('report'), 1)
        self.assertIn(link, json.loads(self.http.call_args.args[0].data)['text']['body'])

    @patch.dict(main.os.environ, SHEETS_SECRET='x'*32)
    @patch('main.ask', return_value='respuesta')
    @patch('sheets.call', side_effect=[False,'notice',True,False,'pending','ask_course',True,False,'pending_course','thanks',True,False,'allowed',None,None,True,None])
    def test_sheets_conversation(self, bridge, ask):
        self.post('privado')
        self.post('Ana Soto', mid='2')
        self.post('2° medio', mid='curso')
        ask.assert_not_called()
        self.assertNotIn('privado', str(bridge.call_args_list))
        self.post('consulta', mid='3')
        self.assertEqual([c.args[0] for c in bridge.call_args_list if c.args[0] not in ('reserve','dispatched')], ['profile','profile','name','profile','course','profile','lookup','save','sent'])
        self.assertEqual(bridge.call_args_list[-3].kwargs['prompt'], 'consulta')

    @patch.dict(main.os.environ, D1_ACCOUNT_ID='a'*32, D1_DATABASE_ID='00000000-0000-0000-0000-000000000000', D1_API_TOKEN='test')
    @patch('audit.storage_folder', side_effect=AssertionError('D1 no debe tocar el disco de Render'))
    @patch('main.ask', return_value='Respuesta de prueba')
    def test_d1_without_disk(self, ask, disk):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)

        def cloudflare(request, timeout):
            self.assertTrue(request.full_url.endswith('/raw'))
            self.assertEqual(request.get_header('Authorization'), 'Bearer test')
            body = json.loads(request.data)
            rows = db.execute(body['sql'], body['params']).fetchall()
            return io.BytesIO(json.dumps({'success': True, 'result': [{'success': True, 'results': {'rows': rows}}]}).encode())

        with patch('audit.urlopen', side_effect=cloudflare):
            main.audit.initialize()
            self.post('primer mensaje')
            self.post('Ana Soto', mid='2')
            self.post('2° medio', mid='curso')
            self.post('consulta registrada', mid='3')
            main.processed.clear()
            main.audit.initialize()
            self.post('consulta registrada', mid='3')
            ask.assert_called_once()
            with ZipFile(io.BytesIO(main.audit.report_bytes())) as book:
                sheet = ElementTree.fromstring(book.read('xl/worksheets/sheet1.xml'))
                self.assertEqual([node.text for node in sheet.findall('.//{*}t')],
                                 ['Teléfono', 'Nombre', 'Curso', 'Pregunta', 'Respuesta', '456', 'Ana Soto', '2° medio', 'consulta registrada', 'Respuesta de prueba'])
        with patch('audit.urlopen', side_effect=TimeoutError):
            self.assertEqual(self.post('otro mensaje', mid='4')[0], '503 Service Unavailable')
        disk.assert_not_called()