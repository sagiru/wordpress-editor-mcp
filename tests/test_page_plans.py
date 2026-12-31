import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from wp_client import WordPress, WPError
from page_plans import PagePlans

PAGE = {'id': 42, 'status': 'publish', 'content': {'raw': '<!-- wp:paragraph --><p>Samstag 14 Uhr</p><!-- /wp:paragraph -->'}, 'modified_gmt': '2026-12-30T12:00:00'}

class PageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.plans = PagePlans(Path(self.tmp.name))
        self.wp = Mock(wraps=WordPress('https://example.org', 'test','secret', True, True))
        self.wp.get_page_source = Mock(return_value=PAGE)
        self.wp._check_page_write = Mock()
        self.wp.update_page_source = Mock(return_value={})

    def prepare(self):
        return self.plans.prepare(self.wp, 42, '14 Uhr', '15 Uhr')

    def test_prepare_no_remote_write(self):
        result = self.prepare()
        self.assertIn('15 Uhr', result['diff'])
        self.wp.update_page_source.assert_not_called()

    def test_ambiguous_rejected(self):
        self.wp.get_page_source.return_value = dict(PAGE, content={'raw':'14 Uhr 14 Uhr'})
        with self.assertRaises(WPError): self.prepare()

    def test_apply_backup_and_preserve_markup(self):
        result = self.prepare()
        updated = PAGE['content']['raw'].replace('14 Uhr','15 Uhr')
        self.wp.get_page_source.side_effect = [PAGE, dict(PAGE, content={'raw':updated})]
        res = self.plans.apply(self.wp, result['plan_id'])
        self.wp.update_page_source.assert_called_once_with(42, updated)
        self.assertTrue(res['verified_exact'])
        self.assertTrue(Path(res['backup']).is_file())
        with self.assertRaises(WPError): self.plans.apply(self.wp, result['plan_id'])

    def test_conflict(self):
        result = self.prepare()
        self.wp.get_page_source.return_value = dict(PAGE, modified_gmt='new')
        with self.assertRaises(WPError): self.plans.apply(self.wp, result['plan_id'])
        self.wp.update_page_source.assert_not_called()

    def test_disabled(self):
        result = self.prepare()
        self.wp._check_page_write.side_effect = WPError('disabled')
        with self.assertRaises(WPError): self.plans.apply(self.wp, result['plan_id'])
        self.wp.update_page_source.assert_not_called()

    def test_wordpress_editor_required(self):
        wp = WordPress('https://example.org', 'test','secret', True, True)
        with patch.object(wp, 'whoami', return_value={'capabilities': {'edit_pages':True}}):
            with self.assertRaises(WPError): wp._check_page_write()
        with patch.object(wp, 'whoami', return_value={'capabilities': {'edit_pages':True,'edit_others_pages':True,'edit_published_pages':True}}):
            wp._check_page_write()

    def test_payload_content_only(self):
        wp = WordPress('https://example.org', 'test','secret', True, True)
        with patch.object(wp, '_check_page_write'), patch.object(wp, '_request') as req:
            wp.update_page_source(42, 'Test')
            self.assertEqual(req.call_args.args[3], {'content':'Test'})

if __name__ == '__main__': unittest.main()
