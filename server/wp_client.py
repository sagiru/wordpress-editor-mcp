"""Fixed-origin WordPress REST client. No generic request tool is exposed."""
from __future__ import annotations

if __package__:
    from .origin import WPError, normalize_site
else:
    from origin import WPError, normalize_site

import base64
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, ProxyHandler


MAX_RESPONSE = 5 * 1024 * 1024
ROUTES = {
    'GET': re.compile(r'users/me|(?:posts|pages)(?:/[1-9][0-9]*)?'),
    'POST': re.compile(r'media|(?:posts|pages)(?:/[1-9][0-9]*)?'),
    'DELETE': re.compile(r'(?:posts|pages)/[1-9][0-9]*'),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class WordPress:
    def __init__(self, site: str, username: str, password: str, allow_drafts: bool = False, allow_pages: bool = False,
                 *, allow_page_drafts=False, allow_trash=False, allow_media=False):
        if not username or ':' in username or not password:
            raise WPError('Ungültige Zugangsdaten. setup.py ausführen.')
        self.site = normalize_site(site)
        self.binding = (self.site, username)
        self._auth = 'Basic ' + base64.b64encode(f'{username}:{password}'.encode()).decode('ascii')
        self._allow_drafts = allow_drafts is True
        self._allow_pages = allow_pages is True
        self.allow_page_drafts = allow_page_drafts is True
        self.allow_trash = allow_trash is True
        self.allow_media = allow_media is True
        # No redirects or environment proxy forwarding of credentials. TLS uses system/default trust.
        self._opener = build_opener(ProxyHandler({}), NoRedirect())

    def _request(self, method, route, params=None, payload=None, *, upload=None):
        if method not in ROUTES or not ROUTES[method].fullmatch(route):
            raise WPError('REST-Route oder Methode nicht erlaubt.')
        if method == 'DELETE' and ((params or {}).get('force') != 'false' or payload is not None
                                   or set(params) - {'force', '_fields'}):
            raise WPError('Endgültiges Löschen ist gesperrt.')
        if (route == 'media') != (upload is not None):
            raise WPError('Ungültiger Medientransport.')
        url = self.site + '/wp-json/wp/v2/' + route
        if params:
            url += '?' + urlencode(params)
        headers = {'Authorization': self._auth, 'Accept': 'application/json',
                   'User-Agent': 'WordPress-Editor-MCP/0.4.0'}
        data = None
        if upload is not None:
            if (method, route, payload) != ('POST', 'media', None):
                raise WPError('Ungültiges Uploadziel.')
            data, filename, mime = upload
            headers['Content-Type'] = mime
            headers['Content-Disposition'] = f'attachment; filename="{filename}"'
        elif payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json; charset=utf-8'
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=20) as res:
                raw = res.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise WPError('REST-Antwort zu groß. Suche eingrenzen.')
                return json.loads(raw)
        except HTTPError as exc:
            # Never include headers, arbitrary server HTML, or credentials in tool errors.
            with exc:
                code = exc.code
            hints = {401: 'Anwendungspasswort und Benutzer prüfen.',
                     403: 'Benutzerrechte, Sicherheitsplugin oder Hosting prüfen.',
                     404: 'REST-Route oder Objekt nicht gefunden.',
                     429: 'Anfragelimit erreicht; später erneut versuchen.'}
            hint = ('Weiterleitung blockiert. Kanonische HTTPS-Domain prüfen.' if 300 <= code < 400
                    else hints.get(code, 'REST-Anfrage fehlgeschlagen.'))
            raise WPError(f'HTTP {code}: {hint}') from None
        except (URLError, TimeoutError, OSError):
            raise WPError('Netzwerk-/TLS-Fehler. Bei Schreibzugriff zuerst Zielzustand prüfen, nicht blind wiederholen.') from None
        except (ValueError, UnicodeError):
            raise WPError('WordPress lieferte keine gültige JSON-Antwort.') from None

    @staticmethod
    def _kind(kind):
        if kind not in ('posts', 'pages'):
            raise WPError('Nur posts oder pages erlaubt.')
        return kind

    @staticmethod
    def _id(value):
        if type(value) is not int or value < 1:
            raise WPError('Positive numerische WordPress-ID erforderlich.')
        return value

    @staticmethod
    def _pagination(page, limit):
        if type(page) is not int or not 1 <= page <= 10000:
            raise WPError('page muss zwischen 1 und 10000 liegen.')
        if type(limit) is not int or not 1 <= limit <= 30:
            raise WPError('limit muss zwischen 1 und 30 liegen.')
        return {'page': page, 'per_page': limit}

    @staticmethod
    def _text(value, label, maxlen, required=False):
        if not isinstance(value, str) or len(value) > maxlen or (required and not value.strip()):
            raise WPError(f'{label}: ungültiger oder zu langer Text (max. {maxlen} Zeichen).')
        return value

    def whoami(self):
        return self._request('GET', 'users/me', {'context': 'edit', '_fields': 'id,name,slug,roles,capabilities'})

    def status(self):
        me = self.whoami()
        caps = me.get('capabilities', {})
        return {'site': self.site, 'user_id': me.get('id'), 'name': me.get('name'),
                'roles': me.get('roles', []), 'draft_writes_enabled': self._allow_drafts,
                'can_edit_posts': bool(caps.get('edit_posts')),
                'can_publish_posts': bool(caps.get('publish_posts')),
                'can_manage_options': bool(caps.get('manage_options')),
                'page_draft_writes_enabled': self.allow_page_drafts,
                'trash_enabled': self.allow_trash, 'media_enabled': self.allow_media,
                'can_upload_files': bool(caps.get('upload_files')),
                'can_delete_pages': bool(caps.get('delete_pages')),
                'can_delete_posts': bool(caps.get('delete_posts')),
                'page_writes_enabled': self._allow_pages,
                'can_edit_pages': bool(caps.get('edit_pages')),
                'can_edit_others_pages': bool(caps.get('edit_others_pages')),
                'can_edit_published_pages': bool(caps.get('edit_published_pages'))}

    def list_content(self, kind, search='', page=1, limit=10):
        params = self._pagination(page, limit)
        params.update(status='publish', context='view',
                      _fields='id,title,link,slug,date,modified,status,excerpt')
        if search:
            params['search'] = self._text(search, 'Suche', 200)
        return self._request('GET', self._kind(kind), params)

    def get_content(self, kind, item_id):
        result = self._request('GET', f'{self._kind(kind)}/{self._id(item_id)}',
                               {'context': 'view', '_fields': 'id,title,content,excerpt,link,modified,status'})
        if result.get('status') != 'publish':
            raise WPError('Nur veröffentlichte Inhalte über dieses Werkzeug lesbar.')
        return result

    def list_my_drafts(self, page=1, limit=10):
        params = self._pagination(page, limit)
        params.update(context='edit', status='draft', author=self._id(self.whoami()['id']),
                      _fields='id,title,status,author,modified,link')
        return self._request('GET', 'posts', params)

    def _own_draft(self, post_id):
        owner = self._id(self.whoami()['id'])
        result = self._request('GET', f'posts/{self._id(post_id)}',
                               {'context': 'edit', '_fields': 'id,title,content,excerpt,author,status,modified,link'})
        if result.get('status') != 'draft' or result.get('author') != owner:
            raise WPError('Nur eigene Beitragsentwürfe erlaubt.')
        return result

    def get_my_draft(self, post_id):
        return self._own_draft(post_id)

    def _check_write(self):
        if not self._allow_drafts:
            raise WPError('Schreibzugriff lokal deaktiviert. setup.py erneut ausführen.')
        me = self.whoami()
        caps = me.get('capabilities', {})
        if not caps.get('edit_posts') or caps.get('manage_options'):
            raise WPError('Schreiben erfordert Mitarbeiter- oder Redakteursrechte, keine Administratorrechte.')

    def create_draft(self, title, content_html):
        self._check_write()
        payload = {'title': self._text(title, 'Titel', 200, True),
                   'content': self._text(content_html, 'Inhalt', 100000, True), 'status': 'draft'}
        return self._request('POST', 'posts', {'_fields': 'id,title,status,author,modified,link'}, payload)

    def update_draft(self, post_id, title=None, content_html=None):
        self._check_write()
        self._own_draft(post_id)
        payload = {}
        if title is not None:
            payload['title'] = self._text(title, 'Titel', 200, True)
        if content_html is not None:
            payload['content'] = self._text(content_html, 'Inhalt', 100000, True)
        if not payload:
            raise WPError('Mindestens Titel oder Inhalt angeben.')
        # Never change status, author, dates or arbitrary metadata.
        # Server-side contributor rights independently prohibit editing published posts.
        return self._request('POST', f'posts/{self._id(post_id)}',
                             {'_fields': 'id,title,status,author,modified,link'}, payload)


    def _check_page_write(self):
        if not self._allow_pages:
            raise WPError('Seitenbearbeitung lokal deaktiviert. setup.py erneut ausführen.')
        caps = self.whoami().get('capabilities', {})
        if caps.get('manage_options') or not all(caps.get(k) for k in ('edit_pages', 'edit_others_pages', 'edit_published_pages')):
            raise WPError('Seitenbearbeitung erfordert Redakteursrechte, keine Administratorrechte.')

    def get_page_source(self, page_id):
        result = self._request('GET', f'pages/{self._id(page_id)}',
                               {'context': 'edit', '_fields': 'id,title,content,slug,status,modified_gmt,link,template'})
        if result.get('status') != 'publish' or not isinstance(result.get('content', {}).get('raw'), str):
            raise WPError('Nur veröffentlichte Seiten mit zugänglichem Rohinhalt werden unterstützt.')
        return result

    def update_page_source(self, page_id, content):
        # Called only by reviewed plan workflow, never exposed as a direct MCP tool.
        self._check_page_write()
        return self._request('POST', f'pages/{self._id(page_id)}',
                             {'context': 'edit', '_fields': 'id,title,content,modified_gmt,status,link'},
                             {'content': self._text(content, 'Seiteninhalt', 500000)})
