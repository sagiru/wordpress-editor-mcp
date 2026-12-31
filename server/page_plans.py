"""Preview exact replacements, local backup and optimistic conflict check.

No server-side transaction or enforced human approval. The client must ask the
user before apply. Prepared plans are process-local and expire after 30 minutes.
"""
from dataclasses import dataclass
from pathlib import Path
import difflib
import json
import os
import time
import uuid

if __package__:
    from .wp_client import WPError
else:
    from wp_client import WPError

BACKUPS = Path.home() / '.wordpress-editor-mcp' / 'backups'

@dataclass(frozen=True)
class Plan:
    binding: tuple[str, str]
    page_id: int
    original: dict
    updated: str
    diff: str
    created: float

class PagePlans:
    def __init__(self, backup_dir=BACKUPS):
        self.plans = {}
        self.backup_dir = backup_dir

    def _prune(self):
        now = time.monotonic()
        self.plans = {k:v for k,v in self.plans.items() if now - v.created < 1800}

    def prepare(self, wp, page_id, old, new):
        self._prune()
        wp._text(old, 'Alter Text', 100000, True)
        wp._text(new, 'Neuer Text', 100000)
        if old == new:
            raise WPError('Keine Änderung.')
        page = wp.get_page_source(page_id)
        raw = page['content']['raw']
        if raw.count(old) != 1:
            raise WPError('Alter Text muss im Rohinhalt exakt einmal vorkommen. Ausschnitt präzisieren.')
        updated = raw.replace(old, new, 1)
        wp._text(updated, 'Seiteninhalt', 500000)
        diff = '\n'.join(difflib.unified_diff(raw.splitlines(), updated.splitlines(),
                                              fromfile='Original', tofile='Vorschlag', lineterm=''))
        if not diff: # e.g. change of trailing newline
            diff = 'Änderung der Zeilenenden; siehe alter und neuer Ausschnitt.'
        if len(diff) > 100000:
            raise WPError('Diff zu groß. Änderung in kleinere Abschnitte zerlegen.')
        if len(self.plans) >= 20:
            raise WPError('Zu viele offene Änderungsvorschläge. Bitte erst abschließen oder 30 Minuten ablaufen lassen.')
        token = uuid.uuid4().hex
        self.plans[token] = Plan(wp.binding, page_id, page, updated, diff, time.monotonic())
        return {'site': wp.site, 'plan_id': token, 'page_id': page_id, 'title': page.get('title'), 'link': page.get('link'),
                'diff': diff, 'old': old, 'new': new, 'expires_in_seconds': 1800,
                'note': 'Nur Vorschlag, noch keine WordPress-Änderung. Vor Übernahme ausdrücklich freigeben lassen.'}

    def apply(self, wp, plan_id):
        self._prune()
        plan = self.plans.pop(plan_id, None)
        if plan is None or wp.binding != plan.binding:
            raise WPError('Änderungsvorschlag fehlt oder ist abgelaufen. Neu vorbereiten.')
        wp._check_page_write()
        current = wp.get_page_source(plan.page_id)
        if (current['content']['raw'] != plan.original['content']['raw'] or
                current.get('modified_gmt') != plan.original.get('modified_gmt') or
                current.get('title') != plan.original.get('title')):
            raise WPError('Seite wurde inzwischen geändert. Neuer Vorschlag erforderlich.')
        # Save original before writing. Do not retry an uncertain write automatically.
        self.backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.backup_dir / f'page-{plan.page_id}-{plan_id}.json'
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf8') as f:
            json.dump(current, f, ensure_ascii=False, indent=2)
        try:
            result = wp.update_page_source(plan.page_id, plan.updated)
            verified = wp.get_page_source(plan.page_id)
        except WPError as exc:
            raise WPError(f'Übernahme/Prüfung fehlgeschlagen: {exc} Seite erst neu lesen, nicht blind erneut schreiben. Lokales Original: {path.name}') from None
        exact = verified['content']['raw'] == plan.updated
        return {'page_id': plan.page_id, 'link': verified.get('link'), 'status': verified.get('status'),
                'verified_exact': exact, 'backup': str(path),
                'note': 'Änderung auf veröffentlichter Seite geprüft.' if exact else 'WordPress-Inhalt weicht vom Vorschlag ab. Seite manuell prüfen; keine automatische Wiederholung.'}
