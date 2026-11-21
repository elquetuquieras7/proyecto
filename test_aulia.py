import io
import json
import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import main


class AuliaTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {'AUDIT_DIR': self.enterContext(TemporaryDirectory()),
            'AULIA_SECRET': 'x'*32, 'AULIA_TEACHER_KEY':'docente'}, clear=True))
        self.model = self.enterContext(patch('main.ask', new=Mock(return_value='¿Qué evidencia identificas?')))
        self.session = ''
        status, login = self.call('login', {'hash':'a'*64,'name':'Ana Soto','center':'Liceo de Prueba'})
        self.assertEqual(status, '200 OK')
        self.session = login['session']

    def call(self, path, p):
        raw = json.dumps(p).encode()
        env = {'PATH_INFO':'/api/'+path,'REQUEST_METHOD':'POST','CONTENT_LENGTH':str(len(raw)),
               'wsgi.input':io.BytesIO(raw),'HTTP_AUTHORIZATION':'Bearer '+self.session}
        status = []
        data = b''.join(main.app(env, lambda s,h:status.append(s)))
        return status[0], json.loads(data)

    def test_policy_unlimited_chat_signature(self):
        flags = dict(socratic=True, critical=True, locked=True)
        self.assertEqual(self.call('policy',dict(rules=flags, teacher='no'))[0], '403 Forbidden')
        self.call('policy',dict(rules=flags,teacher='docente'))
        self.assertEqual(self.call('chat',{'message':'Hola','rules':{}})[0], '423 Locked')
        self.model.assert_not_called()
        flags['locked'] = False
        self.call('policy', dict(rules=flags,teacher='docente'))
        self.assertEqual(self.call('chat',{'message':'12.345.678-5'})[0], '400 Bad Request')
        _, reply = self.call('chat',{'message':'¿Cómo comparo dos textos?'})
        self.assertNotIn('remaining',reply)
        self.assertIn('MINIEDUQUITO',self.model.call_args.kwargs['system'])
        self.assertIn(main.aulia.CRITICAL,self.model.call_args.kwargs['system'])
        self.assertEqual(self.model.call_args.kwargs['model_id'], 'anthropic/claude-sonnet-4.5')
        self.assertTrue(self.call('verify', reply)[1]['valid'])
        reply['text'] += ' alterado'
        self.assertFalse(self.call('verify',reply)[1]['valid'])
        for _ in range(14):
            self.assertEqual(self.call('chat',{'message':'Un ejemplo'})[0],'200 OK')
        self.assertEqual(self.call('chat',{'message':'más'})[0],'200 OK')

    def test_provider_fallback(self):
        self.model.side_effect = TimeoutError
        _, reply = self.call('chat',{'message':'Quiero verificar un titular'})
        self.assertEqual(reply['meta']['origen'],'respaldo')
        self.assertTrue(self.call('verify',reply)[1]['valid'])
        self.session += '0'
        self.assertEqual(self.call('state',{})[0],'401 Unauthorized')

    def test_registration_without_class_key(self):
        with main.audit.database() as db:
            self.assertEqual(db.execute('SELECT name,rut_token FROM web_named_enrollments').fetchall(),
                             [('Ana Soto', self.session.split('.')[0])])
        self.assertEqual(self.call('login', {'name':' ', 'hash':'a'*64, 'center':'Liceo'})[0], '400 Bad Request')
        self.assertEqual(self.call('login', {'name':'Ana', 'hash':'a'*64, 'center':'  '})[0], '400 Bad Request')
        self.model.return_value = 'Soy Claude.'
        _, reply = self.call('chat', {'message':'¿Quién eres?'})
        self.assertIn('MINIEDUQUITO', reply['text'])
        self.assertNotIn('Claude', reply['text'])
        self.assertNotIn('Ana Soto',str(self.model.call_args))
        self.assertNotIn('Liceo de Prueba',str(self.model.call_args))
        with main.audit.database() as db:
            self.assertEqual(db.execute('SELECT center,name,question,reply FROM web_named_enrollments e JOIN web_consultations c ON e.id=c.enrollment').fetchone(),
                             ('Liceo de Prueba','Ana Soto','¿Quién eres?',reply['text']))

    def test_html_is_public_without_configuration(self):
        with patch.dict(os.environ,AULIA_SECRET=''):
            for url in ('/','/aulia'):
                result = main.app({'PATH_INFO':url,'REQUEST_METHOD':'GET'},lambda s,h:self.assertEqual(s,'200 OK'))
                self.assertIn(b'Establecimiento educativo',result[0])
                self.assertNotIn(b'id="phone"',result[0])
                self.assertNotIn(b'id="demos"',result[0])
            status, data = self.call('login',{})
            self.assertEqual(status,'503 Service Unavailable')
            self.assertIn('AULA-CONFIG',data['error'])

    def test_storage_unavailable(self):
        with patch('audit.database', side_effect=OSError('dato privado')):
            status, data = self.call('login',{'hash':'b'*64,'name':'Ana','center':'Liceo'})
        self.assertEqual(status,'503 Service Unavailable')
        self.assertIn('AULA-REGISTRO',data['error'])
        self.assertNotIn('dato privado',data['error'])