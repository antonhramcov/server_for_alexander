import unittest
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from unittest.mock import patch

import email_sender


class EmailDeliveryTests(unittest.TestCase):
    @patch.object(email_sender, 'SMTP_PASSWORD', 'test-password')
    @patch.object(email_sender, 'sender_email', 'ca@audit-advisor.com')
    @patch.object(email_sender.smtplib, 'SMTP')
    def test_sends_plain_and_html_message(self, smtp):
        message = MIMEMultipart()
        message['Subject'] = 'Новая заявка'
        message.attach(MIMEText('Текст письма', 'plain', 'utf-8'))
        result = email_sender._deliver_message('client@example.com', message)
        server = smtp.return_value.__enter__.return_value
        server.login.assert_called_once_with('ca@audit-advisor.com', 'test-password')
        outgoing = server.send_message.call_args.args[0]
        self.assertEqual(outgoing['To'], 'client@example.com')
        self.assertEqual(outgoing['Subject'], 'Новая заявка')
        self.assertEqual([part.get_content_type() for part in outgoing.get_payload()],
                         ['text/plain', 'text/html'])
        self.assertIn('Письмо было отправлено', result)

    @patch.object(email_sender, 'SMTP_PASSWORD', '')
    def test_missing_password(self):
        self.assertIn('SMTP_PASSWORD', email_sender._deliver_message('client@example.com', MIMEMultipart()))
