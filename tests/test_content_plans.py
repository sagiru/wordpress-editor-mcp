import asyncio
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from content_plans import ContentPlans, list_page_drafts
from wp_client import WordPress, WPError

SITE = 'https://example.org'
API = SITE + '/wp-json/wp/v2/'
from media_upload import prepare_image, LIMIT


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plans = ContentPlans(self.root / 'backups', self.root)
        self.wp = WordPress('https://example.org', 'test', 'fake', True, True, allow_page_drafts=True, allow_trash=True, allow_media=True)
        self.me = {'id': 7, 'capabilities': dict.fromkeys((
            'edit_pages', 'edit_posts', 'edit_others_pages', 'edit_published_pages', 'delete_pages',
            'delete_published_pages', 'delete_posts', 'upload_files'), True)}
        self.obj = dict(id=14, type='page', status='draft', slug='', author=7, modified_gmt='initial',
                        title={'raw': 'Alt'}, content={'raw': 'Text'})
        self.calls = []
        self.enterContext(patch.object(self.wp, '_request', side_effect=self.request))

    def request(self, method, route, params=None, payload=None, **kw):
        if route == 'users/me':
            return deepcopy(self.me)
        self.calls.append((method, route, params, payload))
        if route == 'media':
            self.assertEqual(kw['upload'][2], 'image/png')
            return {'id': 17, 'mime_type': 'image/png', 'source_url': SITE + '/bild.png'}
        if method == 'GET' and route == 'pages':
            return [deepcopy(self.obj)]
        if method == 'DELETE':
            self.assertEqual(params['force'], 'false')
            self.obj['status'] = 'trash'
            self.obj['slug'] = self.obj['slug'][:189] + '__trashed-2'
        if method == 'POST':
            for key, value in payload.items():
                self.obj[key] = value if key in ('status', 'slug') else {'raw': value}
        return deepcopy(self.obj)

    def plan(self, action='update', kind='pages', **kwargs):
        return self.plans.run(self.wp, action, kind, None if action in ('create', 'upload') else 14, **kwargs)

    def writes(self):
        return [c for c in self.calls if c[0] != 'GET']

    def test_create_draft_only(self):
        plan = self.plan('create', title='Titel', content_html='Neu')
        self.assertFalse(self.writes())
        self.assertIn('Neu', plan['diff'])
        result = self.plan('create', plan_id=plan['plan_id'])
        self.assertEqual(result['status'], 'draft')
        self.assertTrue(result['verified_exact'])
        self.assertEqual(self.writes()[0][3], dict(title='Titel', content='Neu', status='draft'))

    def test_list_and_read(self):
        self.assertEqual(list_page_drafts(self.wp, 1, 10), [self.obj])
        self.assertEqual(self.calls[0][2]['author'], 7)
        self.assertEqual(self.calls[0][2]['status'], 'draft')
        self.assertEqual(list_page_drafts(self.wp, 1, 10, 14), [self.obj])
        self.obj['author'] = 8
        with self.assertRaises(WPError):
            list_page_drafts(self.wp, 1, 10)

    def test_backup_and_single_use(self):
        old = deepcopy(self.obj)
        token = self.plan(content_html='Neu')['plan_id']
        res = self.plan(plan_id=token)
        self.assertEqual(json.loads(Path(res['backup']).read_text()), old)
        self.assertEqual(self.writes()[0][3], {'content': 'Neu'})
        with self.assertRaises(WPError):
            self.plan(plan_id=token)

    def test_conflict_and_expiry(self):
        token = self.plan(title='Neu')['plan_id']
        self.obj['modified_gmt'] = 'later'
        with self.assertRaises(WPError):
            self.plan(plan_id=token)
        token = self.plan(title='Neu')['plan_id']
        with patch('content_plans.time.monotonic', return_value=10**14), self.assertRaises(WPError):
            self.plan(plan_id=token)
        self.assertFalse(self.writes())

    def test_local_switches(self):
        wp = WordPress('https://example.org', 'test', 'fake', True, True)
        with patch.object(wp, '_request') as req:
            for action in ('create', 'update', 'trash', 'restore', 'upload'):
                with self.assertRaises(WPError):
                    self.plans.run(wp, action, 'pages', status='trash' if action == 'restore' else 'draft')
            req.assert_not_called()

    def test_reject_unsafe_targets(self):
        for k, v in [('author', 9), ('type', 'post'), ('status', 'publish'), ('id', 333)]:
            with patch.dict(self.obj, {k: v}), self.assertRaises(WPError):
                self.plan(title='Neu')
        for action, kind in [('trash', '../users'), ('restore', 'media'), ('update', 'posts')]:
            with self.assertRaises(WPError):
                self.plan(action, kind)
        self.assertFalse(self.writes())

    def test_reauthorize(self):
        for field, value in [('manage_options', True), ('edit_pages', False)]:
            token = self.plan(title='Neu')['plan_id']
            with patch.dict(self.me['capabilities'], {field: value}), self.assertRaises(WPError):
                self.plan(plan_id=token)
        self.assertFalse(self.writes())

    def test_mismatch_and_backup_failure(self):
        for change in (dict(title='Anders'), dict(action='trash')):
            token = self.plan(title='Neu')['plan_id']
            with self.assertRaises(WPError):
                self.plan(plan_id=token, **change)
        token = self.plan(title='Neu')['plan_id']
        self.plans.backups.touch()
        with self.assertRaises(WPError):
            self.plan(plan_id=token)
        self.assertFalse(self.writes())

    def test_trash_restore_posts_and_pages(self):
        for kind in ('posts', 'pages'):
            self.obj['type'] = kind[:-1]
            for action, status, expected in [('trash', 'draft', 'trash'), ('restore', 'trash', 'draft')]:
                token = self.plan(action, kind, status=status)['plan_id']
                result = self.plan(action, kind, status=status, plan_id=token)
                self.assertEqual(result['status'], expected)
                self.assertTrue(Path(result['backup']).is_file())
            self.assertEqual(self.writes()[-1][3], {'status': 'draft', 'slug': ''})

    def test_restore_exact_slug_after_restart(self):
        for original in ('', 'verein-2', 'a' * 200, 'name__trashed'):
            with self.subTest(original=original):
                self.obj.update(slug=original, status='draft')
                trash = self.plan('trash')
                self.plan('trash', plan_id=trash['plan_id'])
                self.plans = ContentPlans(self.root / 'backups', self.root)
                restore = self.plan('restore', status='trash')
                self.assertIn('Sicherung', restore['note'])
                self.assertIn('"slug": "' + original + '"', restore['diff'])
                result = self.plan('restore', status='trash', plan_id=restore['plan_id'])
                self.assertTrue(result['verified_exact'])
                self.assertEqual(result['slug'], original)
                self.assertEqual(self.writes()[-1][3], {'status': 'draft', 'slug': original})
                self.assertEqual(json.loads(Path(result['backup']).read_text())['status'], 'trash')

    def test_legacy_slug_preview(self):
        for actual, expected in [('__trashed-2', ''), ('__trashed', ''), ('sommer__trashed-15', 'sommer'),
                                 ('winter__trashed', 'winter'), ('a__trashed-b', 'a__trashed-b'),
                                 ('verein-2', 'verein-2')]:
            self.obj.update(status='trash', slug=actual)
            plan = self.plan('restore', status='trash')
            self.assertIn('abgeleitet', plan['note'])
            self.assertEqual(self.plans.pending[plan['plan_id']].payload['slug'], expected)
        self.assertFalse(self.writes())

    def test_mismatch_reported_without_second_write(self):
        self.obj.update(status='trash', slug='__trashed-2')
        proposal = self.plan('restore', status='trash')
        def change_slug(*args, **kwargs):
            result = self.request(*args, **kwargs)
            if args[0] == 'POST':
                self.obj['slug'] = 'abweichend'
            return result
        self.wp._request.side_effect = change_slug
        result = self.plan('restore', status='trash', plan_id=proposal['plan_id'])
        self.assertFalse(result['verified_exact'])
        self.assertEqual((result['expected_slug'], result['slug']), ('', 'abweichend'))
        self.assertEqual(len(self.writes()), 1)

    def test_changed_trash_slug_blocks_restore(self):
        self.obj.update(status='trash', slug='test__trashed')
        token = self.plan('restore', status='trash')['plan_id']
        self.obj['slug'] = 'anders__trashed'
        with self.assertRaises(WPError):
            self.plan('restore', status='trash', plan_id=token)
        self.assertFalse(self.writes())

    def test_stale_record_does_not_override_another_trash_state(self):
        self.obj['slug'] = 'ursprung'
        self.plan('trash', plan_id=self.plan('trash')['plan_id'])
        self.obj.update(modified_gmt='later', slug='neu__trashed')
        plan = self.plan('restore', status='trash')
        self.assertIn('abgeleitet', plan['note'])
        self.assertEqual(self.plans.pending[plan['plan_id']].payload['slug'], 'neu')

    def test_bad_receipt_or_missing_slug_blocks_restore(self):
        self.obj.update(status='trash', slug='seite__trashed')
        token = self.plan('restore', status='trash')['plan_id']
        self.plans.backups.mkdir()
        (self.plans.backups / 'trash-pages-14.json').write_text('invalid')
        with self.assertRaises(WPError):
            self.plan('restore', status='trash', plan_id=token)
        del self.obj['slug']
        with self.assertRaises(WPError):
            self.plan('restore', status='trash')
        self.assertFalse(self.writes())

    def test_publish_requires_explicit_status_and_old_page_gate(self):
        self.obj['status'] = 'publish'
        with self.assertRaises(WPError):
            self.plan('trash')
        with patch.object(self.wp, '_allow_pages', False), self.assertRaises(WPError):
            self.plan('trash', status='publish')
        token = self.plan('trash', status='publish')['plan_id']
        self.assertFalse(self.writes())
        self.plan('trash', status='publish', plan_id=token)
        self.assertEqual(self.writes()[0][:2], ('DELETE', 'pages/14'))

    def test_image_preview_and_upload(self):
        Image.new('RGB', (12, 12)).save(self.root / 'bild.png')
        plan = self.plan('upload', 'media', filename='bild.png')
        self.assertFalse(self.writes())
        self.assertIn('sha256', plan['diff'])
        self.assertEqual(self.plan('upload', 'media', plan_id=plan['plan_id'])['id'], 17)

    def test_reject_image_changes_and_bad_files(self):
        path = self.root / 'bild.png'
        Image.new('RGB', (12, 12)).save(path)
        token = self.plan('upload', 'media', filename='bild.png')['plan_id']
        Image.new('RGB', (14, 14)).save(path)
        with self.assertRaises(WPError):
            self.plan('upload', 'media', plan_id=token)
        path.write_bytes(b'Not a PNG')
        for name in ('bild.png', 'file.svg', '../bild.png', 'a.php.jpg', 'a\r\n.png', '/tmp/bild.jpg'):
            with self.assertRaises(WPError):
                prepare_image(name, self.root)
        with path.open('wb') as f:
            f.truncate(LIMIT + 1)
        with self.assertRaises(WPError):
            prepare_image(path.name, self.root)
        self.assertFalse(self.writes())

    def test_upload_http(self):
        wp = WordPress('https://example.org', 'test','fake')
        wp._opener = MagicMock()
        wp._opener.open.return_value.__enter__.return_value.read.return_value = b'{}'
        wp._request('POST', 'media', upload=(b'image', 'logo.png', 'image/png'))
        request = wp._opener.open.call_args.args[0]
        self.assertEqual(request.full_url, API + 'media')
        self.assertEqual(request.get_header('Content-disposition'), 'attachment; filename="logo.png"')
        self.assertEqual(request.data, b'image')


class RegistrationTests(unittest.TestCase):
    def test_tools(self):
        from server import mcp
        tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
        for name in ('create_page_draft', 'update_page_draft', 'list_page_drafts',
                     'trash_content', 'restore_content', 'upload_media'):
            tool = tools['wp_' + name]
            self.assertEqual(tool.annotations.readOnlyHint, name == 'list_page_drafts')
            self.assertNotIn('force', tool.inputSchema['properties'])


class SafetyTests(unittest.TestCase):
    def test_disable_and_configure(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('setup_tools', Path(__file__).resolve().parents[1] / 'server/setup.py')
        setup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(setup)
        with tempfile.TemporaryDirectory() as tmp:
            setup.CONFIG = Path(tmp) / 'config.json'
            setup.CONFIG.write_text(json.dumps(dict(username='test', allow_pages=True, allow_drafts=True)))
            with patch.object(sys, 'argv', ['setup.py', '--configure-tools']), patch('builtins.input', side_effect=['j'] * 3):
                setup.main()
            cfg = json.loads(setup.CONFIG.read_text())
            self.assertTrue(all(cfg.values()))
            self.assertEqual(len(cfg), 6)
            with patch.object(sys, 'argv', ['setup.py', '--disable-writes']):
                setup.main()
            cfg = json.loads(setup.CONFIG.read_text())
            self.assertEqual(cfg.pop('username'), 'test')
            self.assertFalse(any(cfg.values()))

    def test_file_type_link_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            picture = root / 'photo.jpg'
            exif = Image.Exif()
            exif[270] = 'private metadata'
            Image.new('RGB', (12, 12)).save(picture, exif=exif)
            upload, _ = prepare_image(picture.name, root)
            with Image.open(io.BytesIO(upload[0])) as img:
                self.assertFalse(img.getexif())
            (root / 'fake.png').write_bytes(picture.read_bytes())
            with self.assertRaises(WPError):
                prepare_image('fake.png', root)
            (root / 'link.jpg').symlink_to(picture)
            with self.assertRaises(WPError):
                prepare_image('link.jpg', root)

    def test_no_forced_delete_or_retry(self):
        wp = WordPress('https://example.org', 'test', 'fake', True, allow_trash=True)
        me = dict(id=7, capabilities=dict(edit_posts=True, delete_posts=True))
        post = dict(id=2, author=7, status='draft', slug='', type='post', content={'raw': 'A'}, title={'raw': 'B'})
        with tempfile.TemporaryDirectory() as tmp, patch.object(wp, '_request', side_effect=[
                me, post, me, post, WPError('HTTP 501')]) as request:
            plans = ContentPlans(Path(tmp))
            token = plans.run(wp, 'trash', 'posts', 2)['plan_id']
            with self.assertRaises(WPError):
                plans.run(wp, 'trash', 'posts', 2, plan_id=token)
            self.assertEqual(request.call_count, 5)
            self.assertEqual(request.call_args.args[2]['force'], 'false')
            self.assertNotIn(token, plans.pending)

class MCPInvocationTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_prepare_and_apply(self):
        import server
        wp = WordPress('https://example.org', 'test', 'fake', allow_page_drafts=True)
        me = dict(id=7, capabilities=dict(edit_pages=True))
        item = dict(id=23, type='page', author=7, title={'raw':'Test'}, content={'raw':'Text'}, status='draft')
        with patch.object(server, 'load_client', return_value=wp), patch.object(
                wp, '_request', side_effect=[me, me, item, item]) as request:
            proposal = await server.mcp.call_tool('wp_create_page_draft', {'title':'Test', 'content_html':'Text'})
            self.assertEqual(request.call_count, 1)
            plan = json.loads(proposal[0].text)
            response = await server.mcp.call_tool('wp_create_page_draft', {'plan_id': plan['plan_id']})
            result = json.loads(response[0].text)
            self.assertTrue(result['verified_exact'])
            self.assertEqual(result['status'], 'draft')
            self.assertEqual(request.call_args_list[2].args[0:2], ('POST', 'pages'))

    async def test_mcp_restore_empty_slug(self):
        import server
        wp = WordPress('https://example.org', 'test', 'fake', allow_page_drafts=True, allow_trash=True)
        me = dict(id=7, capabilities=dict(edit_pages=True, delete_pages=True))
        trash = dict(id=23, type='page', author=7, title={'raw': 'Test'}, content={'raw': 'Text'},
                     status='trash', slug='__trashed-2')
        draft = dict(trash, status='draft', slug='')
        with tempfile.TemporaryDirectory() as tmp, patch.object(server, 'changes', ContentPlans(Path(tmp))), \
                patch.object(server, 'load_client', return_value=wp), patch.object(
                    wp, '_request', side_effect=[me, trash, me, trash, draft, draft]) as req:
            args = {'kind': 'pages', 'item_id': 23}
            proposal = await server.mcp.call_tool('wp_restore_content', args)
            plan = json.loads(proposal[0].text)
            self.assertIn('"slug": ""', plan['diff'])
            self.assertIn('__trashed-2', plan['diff'])
            self.assertEqual(req.call_count, 2)
            result = await server.mcp.call_tool('wp_restore_content', dict(args, plan_id=plan['plan_id']))
            saved = json.loads(result[0].text)
            self.assertEqual(req.call_args_list[4].args[3], {'status': 'draft', 'slug': ''})
            self.assertTrue(saved['verified_exact'])
            self.assertEqual(saved['slug'], '')
            self.assertEqual(saved['status'], 'draft')
