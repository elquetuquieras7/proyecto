    import base64
import hashlib
import hmac
import io
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

import main


class WebhookTest(unittest.TestCase):
    def setUp(self):
        self.url = 'https://example.test/whatsapp'
        self.enterContext(patch.dict(main.os.environ, PUBLIC_WEBHOOK_URL=self.url,
                                     TWILIO_AUTH_TOKEN='secret', TWILIO_ACCOUNT_SID='account'))
        main.history.clear()

    def post(self, text='hola', signed=True, sender='whatsapp:+123'):
        params = {'From': sender, 'Body': text, 'AccountSid': 'account'}
        data = urlencode(params).encode()
        signature = hmac.new(b'secret', (self.url + 'AccountSidaccountBody' + text + 'From' + sender).encode(), hashlib.sha1)
        env = {'PATH_INFO': '/whatsapp', 'REQUEST_METHOD': 'POST', 'CONTENT_LENGTH': str(len(data)),
               'wsgi.input': io.BytesIO(data), 'HTTP_X_TWILIO_SIGNATURE': base64.b64encode(signature.digest()).decode() if signed else ''}
        status = []
        body = b''.join(main.app(env, lambda code, headers: status.append(code)))
        return status[0], body

    @patch('main.ask', return_value='¡Hola! <&>')
    def test_conversation(self, ask):
        status, body = self.post()
        self.assertEqual(status, '200 OK')
        self.assertEqual(ET.fromstring(body).findtext('Message'), '¡Hola! <&>')
        self.post('otra')
        self.assertEqual(ask.call_args.args[1][0]['content'], 'hola')
        self.post(sender='whatsapp:+456')
        self.assertEqual(ask.call_args.args[1], [])

    @patch('main.ask')
    def test_invalid_or_empty(self, ask):
        self.assertEqual(self.post(signed=False)[0], '403 Forbidden')
        self.assertIn(b'texto', self.post('')[1])
        ask.assert_not_called()

    @patch('main.ask', side_effect=TimeoutError)
    def test_timeout(self, ask):
        self.assertIn(b'No pude', self.post()[1])