import hmac
import io
import json
import unittest
from unittest.mock import patch

import main


class WebhookTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(main.os.environ, META_APP_SECRET='secret', META_PHONE_NUMBER_ID='123',
                                     META_GRAPH_VERSION='v23.0', META_ACCESS_TOKEN='test', META_VERIFY_TOKEN='verify'))
        self.http = self.enterContext(patch('main.urlopen'))
        main.history.clear()
        main.processed.clear()

    def post(self, text='hola', signed=True, sender='456', mid='1'):
        value = {'metadata': {'phone_number_id': '123'}, 'messages': [
            {'id': mid, 'from': sender, 'type': 'text', 'text': {'body': text}}]}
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
        messages = json.loads(self.http.call_args.args[0].data)['messages']
        self.assertEqual(messages[0]['role'], 'system')
        self.assertIn('Mineduquito', messages[0]['content'])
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

    def test_missing_secret(self):
        with patch.dict(main.os.environ, META_APP_SECRET=''):
            self.assertEqual(self.post()[0], '503 Service Unavailable')
            self.http.assert_not_called()