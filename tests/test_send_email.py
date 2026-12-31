"""
Tests for the addresses in a notice email
"""

import importlib.util
import pathlib
import types
import unittest
from unittest import mock

APP = pathlib.Path(__file__).resolve().parent.parent


class SendEmailTestCase(unittest.TestCase):

    def send(self, body, **kwargs):
        """
        Send a notice email and return what the email service was given
        """

        email_push = mock.Mock()
        config = types.SimpleNamespace(
            name='noticeboard', verbose_name='Noticeboard',
        )
        stubs = {
            'emails': types.ModuleType('emails'),
            'emails.actions': types.SimpleNamespace(email_push=email_push),
            'noticeboard': types.ModuleType('noticeboard'),
            'noticeboard.apps': types.SimpleNamespace(Config=config),
        }
        spec = importlib.util.spec_from_file_location(
            'noticeboard_send_email', APP / 'utils/send_email.py',
        )
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict('sys.modules', stubs):
            spec.loader.exec_module(module)
        module.send_email('subject', body, **kwargs)
        return email_push.call_args.kwargs

    def test_images_and_files_get_the_full_address(self):
        for before, after in (
            ('<img src="/media/a.jpg">',
             '<img src="https://channeli.in/media/a.jpg">'),
            ("<img src='/media/a.jpg'>",
             "<img src='https://channeli.in/media/a.jpg'>"),
            ('<a href=/media/a.pdf target="_blank">',
             '<a href=https://channeli.in/media/a.pdf target="_blank">'),
        ):
            with self.subTest(before):
                self.assertIn(after, self.send(before)['body_text'])

    def test_other_addresses_are_left_alone(self):
        for body in (
            '<img src="https://example.com/media/a.jpg">',
            '<img src="//example.com/a.jpg">',
            '<a href="mailto:a@example.com">',
            '<p>10/12, and/or src</p>',
        ):
            with self.subTest(body):
                self.assertTrue(self.send(body)['body_text'].endswith(body))

    def test_the_button_opens_the_notice(self):
        self.assertEqual(
            self.send('', notice_id=8)['target_app_url'],
            'https://channeli.in/noticeboard/notice/8',
        )


if __name__ == '__main__':
    unittest.main()
