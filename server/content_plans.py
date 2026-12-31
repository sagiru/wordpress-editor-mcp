"""One-use proposals for draft changes, reversible trash and image uploads."""
from dataclasses import dataclass
import difflib
import hashlib
import re
import tempfile
from pathlib import Path
import json
import os
import threading
import time
import uuid

if __package__:
    from .media_upload import prepare_image, UPLOADS
    from .page_plans import BACKUPS
    from .wp_client import WPError
else:
    from media_upload import prepare_image, UPLOADS
    from page_plans import BACKUPS
    from wp_client import WPError


FIELDS = 'id,type,author,status,modified_gmt,title,content,excerpt,slug,link,parent,template'
SUMMARY = 'id,type,author,status,modified_gmt,title,link'


def check_object(obj, kind, owner, status, item_id=None):
    if (not isinstance(obj, dict) or obj.get('type') != kind[:-1] or obj.get('status') != status
            or obj.get('author') != owner or type(obj.get('author')) is not int
            or type(obj.get('id')) is not int or obj['id'] < 1
            or (item_id is not None and obj['id'] != item_id)):
        raise WPError('ID, Typ, Eigentümer oder Status weicht ab. Nur eigene Inhalte erlaubt.')
    return obj


def fetch(wp, kind, item_id, owner, status):
    obj = wp._request('GET', f'{wp._kind(kind)}/{wp._id(item_id)}',
                      {'context': 'edit', '_fields': FIELDS})
    check_object(obj, kind, owner, status, item_id)
    if not all(isinstance(obj.get(k, {}).get('raw'), str) for k in ('title', 'content')):
        raise WPError('Rohinhalt für Sicherung oder Prüfung fehlt.')
    return obj


def list_page_drafts(wp, page, limit, page_id=None):
    params = wp._pagination(page, limit)
    owner = wp._id(wp.whoami()['id'])
    if page_id is not None:
        return [fetch(wp, 'pages', page_id, owner, 'draft')]
    params.update(context='edit', status='draft', author=owner, _fields=SUMMARY)
    return [check_object(row, 'pages', owner, 'draft') for row in wp._request('GET', 'pages', params)]


def checked_slug(obj):
    slug = obj.get('slug')
    if not isinstance(slug, str) or len(slug) > 200 or any(c.isspace() or ord(c) < 32 for c in slug):
        raise WPError('Gültige WordPress-Titelform fehlt. Keine sichere Zuordnung möglich.')
    return slug


def trash_key(site, obj):
    # Ignore rendered content, which can vary between otherwise identical reads.
    state = [site, obj['type'], obj['id'], obj['author'], obj['status'], obj.get('modified_gmt'),
             obj.get('parent'), checked_slug(obj), obj['title']['raw'], obj['content']['raw']]
    return hashlib.sha256(json.dumps(state, ensure_ascii=False).encode()).hexdigest()


def remember_slug(site, directory, kind, saved, original):
    """Keep the original backup intact. Bind its slug to the verified trash state."""
    receipt = directory / f"trash-{kind}-{saved['id']}.json"
    record = {'state': trash_key(site, saved), 'slug': checked_slug(original)}
    temp = tempfile.NamedTemporaryFile('w', dir=directory, encoding='utf8', delete=False)
    try:
        with temp:
            json.dump(record, temp)
        os.replace(temp.name, receipt)
    except OSError:
        Path(temp.name).unlink(missing_ok=True)
        raise


def restore_slug(site, directory, kind, obj):
    slug = checked_slug(obj)
    receipt = directory / f"trash-{kind}-{obj['id']}.json"
    try:
        record = json.loads(receipt.read_text(encoding='utf8'))
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        raise WPError('Lokale Slug-Zuordnung nicht lesbar. Sicherung prüfen.') from None
    else:
        if not isinstance(record, dict) or not isinstance(record.get('state'), str):
            raise WPError('Lokale Slug-Zuordnung ungültig. Sicherung prüfen.')
        if record['state'] == trash_key(site, obj):
            return checked_slug(record), 'Titelform aus der zum Papierkorbstand gehörenden Sicherung.'
    # Legacy or external trash: suggest only removal of the final WP suffix.
    # This can be lossy for truncated or deliberately suffixed slugs. Require review.
    proposed = re.sub(r'__trashed(?:-[0-9]+)?\Z', '', slug)
    return proposed, ('Keine passende lokale Zuordnung. Titelform aus dem Papierkorb abgeleitet. '
                      'Vor Freigabe mit dem Original vergleichen.')


@dataclass(frozen=True)
class Proposal:
    binding: tuple[str, str]
    action: str
    kind: str
    item_id: int | None
    status: str
    owner: int
    original: dict
    payload: dict
    created: float


class ContentPlans:
    def __init__(self, backups=BACKUPS, uploads=UPLOADS):
        self.backups = backups
        self.uploads = uploads
        self.pending = {}
        self.lock = threading.Lock()

    @staticmethod
    def authorize(wp, action, kind, status):
        if action == 'upload':
            allowed, rights = wp.allow_media, ['upload_files']
        else:
            wp._kind(kind)
            if action not in ('create', 'update', 'trash', 'restore'):
                raise WPError('Unbekannte Aktion.')
            if action in ('create', 'update') and (kind != 'pages' or status != 'draft'):
                raise WPError('Nur Seitenentwürfe erlaubt.')
            if action == 'restore' and status != 'trash':
                raise WPError('Nur aus dem Papierkorb wiederherstellen.')
            if action == 'trash' and status not in ('draft', 'publish'):
                raise WPError('Nur Entwurf oder ausdrücklich angegebene Veröffentlichung.')
            allowed = wp.allow_page_drafts if kind == 'pages' else wp._allow_drafts
            rights = ['edit_' + kind]
            if action in ('trash', 'restore'):
                allowed = allowed and wp.allow_trash
                rights.append('delete_' + kind)
            if status == 'publish' and allowed:
                rights += ['edit_published_' + kind, 'delete_published_' + kind]
                if kind == 'pages':
                    wp._check_page_write()
        if not allowed:
            raise WPError('Lokal deaktiviert. setup.py --configure-tools und bisherige Schreibrechte prüfen.')
        me = wp.whoami()
        caps = me.get('capabilities', {})
        if caps.get('manage_options') or 'administrator' in me.get('roles', []) or not all(caps.get(k) is True for k in rights):
            raise WPError('Berechtigung fehlt oder Administratorkonto nicht zulässig.')
        return wp._id(me.get('id'))

    def run(self, wp, action, kind, item_id=None, status='draft', title=None, content_html=None,
            filename=None, plan_id=None):
        if plan_id is not None:
            return self.apply(wp, action, kind, item_id, status, plan_id, title, content_html, filename)
        owner = self.authorize(wp, action, kind, status)
        old, payload = {}, {}
        slug_note = None
        if action == 'upload':
            _, payload = prepare_image(filename, self.uploads)
        else:
            if action != 'create':
                old = fetch(wp, kind, item_id, owner, status)
            if action == 'trash':
                checked_slug(old)
            if action == 'restore':
                payload['slug'], slug_note = restore_slug(wp.site, self.backups, kind, old)
            if action in ('update', 'create'):
                if title is not None or action == 'create':
                    payload['title'] = wp._text(title, 'Titel', 200, True)
                if content_html is not None or action == 'create':
                    payload['content'] = wp._text(content_html, 'Seiteninhalt', 100000, True)
                if not payload or all(old.get(k, {}).get('raw') == v for k, v in payload.items()):
                    raise WPError('Keine Änderung.')
            if action in ('create', 'restore'):
                payload['status'] = 'draft'
        before = {k: old[k]['raw'] for k in ('title', 'content') if old}
        if old:
            before['status'] = status
        if action == 'restore':
            before['slug'] = old['slug']
        after = {**before, **payload}
        if action == 'trash':
            after['status'] = 'trash'
        def lines(value):
            return json.dumps(value, ensure_ascii=False, indent=2).splitlines()
        diff = '\n'.join(difflib.unified_diff(lines(before), lines(after), 'Original', 'Vorschlag', lineterm=''))
        if len(diff) > 500000:
            raise WPError('Vorschlag zu groß.')
        token = uuid.uuid4().hex
        now = time.monotonic()
        with self.lock:
            self.pending = {k: v for k, v in self.pending.items() if now - v.created < 1800}
            if len(self.pending) >= 20:
                raise WPError('Zu viele offene Vorschläge.')
            self.pending[token] = Proposal(wp.binding, action, kind, item_id, status, owner, old, payload, now)
        return dict(site=wp.site, plan_id=token, action=action, kind=kind, item_id=item_id, author=owner,
                    title=old.get('title', {}).get('raw'), link=old.get('link'), diff=diff,
                    expires_in_seconds=1800, note='Nur Vorschlag. Vollständigen Diff zeigen und Freigabe abwarten.'
                    + (' ' + slug_note if slug_note else '')
                    + (' Bild wird öffentlich abrufbar.' if action == 'upload' else ''))

    def apply(self, wp, action, kind, item_id, status, token, title, content_html, filename):
        with self.lock:
            plan = self.pending.pop(token, None)
        if (not plan or plan.binding != wp.binding or time.monotonic() - plan.created >= 1800 or
                (action, kind, item_id, status) != (plan.action, plan.kind, plan.item_id, plan.status)):
            raise WPError('Plan fehlt, ist abgelaufen oder passt nicht zum Ziel.')
        for key, value in [('title', title), ('content', content_html), ('filename', filename)]:
            if value is not None and value != plan.payload.get(key):
                raise WPError('Parameter weichen vom Plan ab.')
        owner = self.authorize(wp, action, kind, status)
        if owner != plan.owner:
            raise WPError('Benutzerwechsel. Neuen Plan erstellen.')
        if action == 'upload':
            upload, details = prepare_image(plan.payload['filename'], self.uploads)
            if details != plan.payload:
                raise WPError('Datei geändert. Neuen Plan erstellen.')
            try:
                result = wp._request('POST', 'media', {'_fields': 'id,source_url,mime_type'}, upload=upload)
                wp._id(result.get('id'))
            except WPError as exc:
                raise WPError(f'{exc} Mediathek prüfen, nicht automatisch wiederholen.') from None
            if result.get('mime_type') != details['mime'] or not str(result.get('source_url')).startswith(wp.site + '/'):
                raise WPError('Uploadantwort unerwartet. Mediathek prüfen, nicht automatisch wiederholen.')
            return result
        route, backup = kind, None
        if plan.original:
            current = fetch(wp, kind, item_id, owner, status)
            if current != plan.original:
                raise WPError('Inhalt inzwischen geändert. Neuen Plan erstellen.')
            if action == 'restore' and restore_slug(wp.site, self.backups, kind, current)[0] != plan.payload['slug']:
                raise WPError('Titelform inzwischen geändert. Neuen Plan erstellen.')
            route = f'{kind}/{item_id}'
            path = self.backups / f'{kind}-{item_id}-{token}.json'
            try:
                self.backups.mkdir(parents=True, exist_ok=True, mode=0o700)
                with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf8') as f:
                    json.dump(current, f, ensure_ascii=False, indent=2)
            except OSError:
                raise WPError('Sicherung fehlgeschlagen. Keine Änderung.') from None
            backup = str(path)
        target = 'trash' if action == 'trash' else 'draft'
        try:
            if action == 'trash':
                result = wp._request('DELETE', route, {'force': 'false', '_fields': SUMMARY})
            else:
                result = wp._request('POST', route, {'context': 'edit', '_fields': SUMMARY}, plan.payload)
            check_object(result, kind, owner, target, item_id)
            saved = fetch(wp, kind, result['id'], owner, target)
        except WPError as exc:
            raise WPError(f'{exc} Zustand prüfen, nicht automatisch wiederholen. Sicherung: {backup}') from None
        exact = all(saved[k]['raw'] == plan.payload.get(k, plan.original.get(k, {}).get('raw'))
                    for k in ('title', 'content'))
        if action == 'trash':
            try:
                remember_slug(wp.site, self.backups, kind, saved, plan.original)
            except (OSError, WPError):
                raise WPError(f'Im Papierkorb, aber Slug-Zuordnung fehlgeschlagen. '
                              f'Nicht erneut verschieben. Sicherung: {backup}') from None
        result = dict(id=saved['id'], status=target, link=saved.get('link'), backup=backup)
        if action == 'restore':
            expected = plan.payload['slug']
            result.update(expected_slug=expected, slug=saved.get('slug'))
            exact = exact and saved.get('slug') == expected
        result.update(verified_exact=exact, note='Geprüft.' if exact else
                      'Abweichung nach dem Schreiben. Manuell prüfen, nicht automatisch wiederholen.')
        return result
