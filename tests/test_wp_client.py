import sys
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.request import Request
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from wp_client import WordPress, WPError, NoRedirect

ME = {'id': 7, 'capabilities': {'edit_posts': True}, 'roles': ['contributor']}
DRAFT = {'id': 12, 'author': 7, 'status': 'draft'}

class ClientTests(unittest.TestCase):
    def setUp(self):
        self.wp = WordPress('https://example.org', 'test', 'not-a-real-secret', True)

    def test_create_always_draft(self):
        with patch.object(self.wp, '_request', side_effect=[ME, DRAFT]) as req:
            self.wp.create_draft('Titel', '<p>Text</p>')
            self.assertEqual(req.call_args.args[0:2], ('POST', 'posts'))
            self.assertEqual(req.call_args.args[3]['status'], 'draft')
            self.assertEqual(set(req.call_args.args[3]), {'title', 'content', 'status'})

    def test_writes_disabled(self):
        wp = WordPress('https://example.org', 'test', 'x', False)
        with patch.object(wp, '_request') as req:
            with self.assertRaises(WPError): wp.create_draft('Titel', 'Text')
            req.assert_not_called()

    def test_admin_rejected(self):
        with patch.object(self.wp, '_request', return_value={'capabilities': {'edit_posts': True, 'manage_options': True}}) as req:
            with self.assertRaises(WPError): self.wp.create_draft('Titel', 'Text')
            self.assertEqual(req.call_count, 1)

    def test_published_rejected(self):
        with patch.object(self.wp, '_request', side_effect=[ME, ME, dict(DRAFT, status='publish')]) as req:
            with self.assertRaises(WPError): self.wp.update_draft(12, title='Neu')
            self.assertTrue(all(c.args[0] == 'GET' for c in req.call_args_list))

    def test_other_author_rejected(self):
        with patch.object(self.wp, '_request', side_effect=[ME, ME, dict(DRAFT, author=8)]) as req:
            with self.assertRaises(WPError): self.wp.update_draft(12, title='Neu')
            self.assertTrue(all(c.args[0] == 'GET' for c in req.call_args_list))

    def test_update_payload_no_status(self):
        with patch.object(self.wp, '_request', side_effect=[ME, ME, DRAFT, DRAFT]) as req:
            self.wp.update_draft(12, content_html='Neu')
            self.assertEqual(req.call_args.args[3], {'content': 'Neu'})

    def test_invalid_route_and_id(self):
        with patch.object(self.wp, '_request') as req:
            for kind, i in [('users', 1), ('posts', '../users'), ('pages', True)]:
                with self.assertRaises(WPError): self.wp.get_content(kind, i)
            req.assert_not_called()

    def test_only_published_list(self):
        with patch.object(self.wp, '_request', return_value=[]) as req:
            self.wp.list_content('pages', 'Training')
            self.assertEqual(req.call_args.args[2]['status'], 'publish')

    def test_drafts_only_own_author(self):
        with patch.object(self.wp, '_request', side_effect=[ME, []]) as req:
            self.wp.list_my_drafts()
            self.assertEqual(req.call_args.args[2]['author'], 7)
            self.assertEqual(req.call_args.args[2]['status'], 'draft')

    def test_redirect_denied(self):
        self.assertIsNone(NoRedirect().redirect_request(Request('https://example.org/wp-json/wp/v2/'), None, 302, 'redirect', {}, 'https://elsewhere.test'))

if __name__ == '__main__': unittest.main()
