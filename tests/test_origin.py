import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import local_config
from origin import WPError, normalize_site, service_for
from wp_client import WordPress
from page_plans import PagePlans
from content_plans import ContentPlans, trash_key

SITE = 'https://example.org'
OTHER = 'https://example.net'


class OriginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.wp = WordPress(SITE, 'test', 'fake', allow_page_drafts=True)
        self.wp._opener = MagicMock()
        self.wp._opener.open.return_value.__enter__.return_value.read.return_value = b'{}'

    def test_normalize(self):
        self.assertEqual(normalize_site('HTTPS://WP.Example.ORG/'), 'https://wp.example.org')
        self.assertNotEqual(service_for(SITE), service_for(OTHER))

    def test_reject_ambiguous_origins(self):
        for url in (None, '', 'http://example.org', SITE + ':443', SITE + '/dir', SITE + '//',
                    SITE + '?q=1', SITE + '#', SITE + '@example.net', 'https://localhost',
                    'https://127.0.0.1', 'https://[::1]', 'https://0x7f.0x01',
                    SITE + '\\@example.net', 'https://ex%61mple.org', SITE + '\n',
                    'https://a..org', 'https://exämple.org', 'https://-a.org'):
            with self.subTest(url=url), self.assertRaises(WPError):
                normalize_site(url)

    def test_fixed_route(self):
        self.wp.list_content('pages', 'https://example.net/')
        req = self.wp._opener.open.call_args.args[0]
        self.assertEqual(req.full_url.split('?')[0], SITE + '/wp-json/wp/v2/pages')
        self.assertNotIn(OTHER, req.full_url)

    def test_route_and_method_allowlist(self):
        for method, route in [('POST', 'users/me'), ('GET', '//example.net'), ('GET', '../users'),
                              ('DELETE', 'pages/1'), ('POST', 'pages/1?force=true'), ('GET', 'plugins'),
                              ('DELETE', 'media/2'), ('POST', 'media')]:
            with self.assertRaises(WPError):
                self.wp._request(method, route, {'force': 'true'})
        self.wp._opener.open.assert_not_called()

    def test_config_binding_and_credentials(self):
        config = self.tmp / 'config.json'
        with patch.object(local_config, 'CONFIG', config), patch.object(local_config, '_bound', None), \
                patch.object(local_config, 'vault') as vault:
            vault.return_value.get_password.return_value = 'fake'
            config.write_text(json.dumps({'username': 'test', 'site': SITE}))
            client = local_config.load_client()
            self.assertFalse(any((client.allow_page_drafts, client.allow_trash, client.allow_media,
                                  client._allow_pages, client._allow_drafts)))
            for url, user in [(OTHER, 'test'), (SITE, 'different')]:
                config.write_text(json.dumps({'username': user, 'site': url}))
                with self.assertRaises(WPError):
                    local_config.load_client()
            vault.return_value.get_password.assert_called_once_with(service_for(SITE), 'test')

    def test_no_default_or_legacy_fallback(self):
        config = self.tmp / 'config.json'
        config.write_text('{"username":"test"}')
        with patch.object(local_config, 'CONFIG', config), patch.object(local_config, 'vault') as vault:
            with self.assertRaises(WPError):
                local_config.load_client()
            vault.assert_not_called()

    def test_plan_cannot_cross_site_or_account(self):
        page = {'content': {'raw': 'before'}}
        self.wp.get_page_source = MagicMock(return_value=page)
        self.wp.whoami = MagicMock(return_value={'id': 1, 'capabilities': {'edit_pages': True}})
        for site, user in [(OTHER, 'test'), (SITE, 'other')]:
            other = WordPress(site, user, 'fake', allow_page_drafts=True, allow_pages=True)
            other._request = MagicMock()
            pages = PagePlans(self.tmp)
            token = pages.prepare(self.wp, 1, 'before', 'after')['plan_id']
            with self.assertRaises(WPError):
                pages.apply(other, token)
            changes = ContentPlans(self.tmp)
            token = changes.run(self.wp, 'create', 'pages', title='Sample', content_html='Hi')['plan_id']
            with self.assertRaises(WPError):
                changes.run(other, 'create', 'pages', plan_id=token)
            other._request.assert_not_called()

    def test_receipt_is_site_specific(self):
        obj = dict(id=1, type='page', author=7, status='trash', slug='a', title={'raw':'x'}, content={'raw':'y'})
        self.assertNotEqual(trash_key(SITE, obj), trash_key(OTHER, obj))

    def test_tools_never_accept_an_origin(self):
        from server import mcp
        tools = asyncio.run(mcp.list_tools())
        self.assertEqual(len(tools), 16)
        for t in tools:
            self.assertFalse(set(t.inputSchema['properties']) & {'site', 'url', 'host', 'route', 'force', 'domain'})
