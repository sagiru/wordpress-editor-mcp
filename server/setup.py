import getpass
import os
import tempfile
from pathlib import Path
import json
import sys

if __package__:
    from .origin import normalize_site, service_for, PROFILE
    from .local_config import CONFIG, vault, load_client
    from .wp_client import WordPress, WPError
else:
    from origin import normalize_site, service_for, PROFILE
    from local_config import CONFIG, vault, load_client
    from wp_client import WordPress, WPError


def new_options():
    return {
        'allow_page_drafts': input('Eigene Seitenentwürfe schreiben erlauben? [j/N]: ').strip().lower() == 'j',
        'allow_trash': input('Papierkorb und Wiederherstellung für eigene Inhalte erlauben? [j/N]: ').strip().lower() == 'j',
        'allow_media': input('Öffentlich abrufbare Bilder hochladen erlauben? [j/N]: ').strip().lower() == 'j',
    }


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = tempfile.NamedTemporaryFile('w', dir=CONFIG.parent, encoding='utf8', delete=False)
    try:
        with temp:
            json.dump(cfg, temp, indent=2)
        os.replace(temp.name, CONFIG)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def main():
    if '--disable-writes' in sys.argv:
        cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
        cfg['allow_drafts'] = False
        cfg['allow_pages'] = False
        cfg.update(allow_page_drafts=False, allow_media=False, allow_trash=False)
        save_config(cfg)
        print('Schreibzugriff deaktiviert.')
        return
    if '--configure-tools' in sys.argv:
        cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
        cfg.update(new_options())
        save_config(cfg)
        return
    if '--check-keyring' in sys.argv:
        backend = vault().get_keyring()
        print(f'Schlüsselspeicher verfügbar: {type(backend).__module__}.{type(backend).__name__}')
        print('Backend-Erreichbarkeit geprüft; Passwortzugriff noch nicht getestet.')
        return
    if '--check' in sys.argv:
        print(json.dumps(load_client().status(), ensure_ascii=False, indent=2))
        return
    if CONFIG.exists():
        site = normalize_site(json.loads(CONFIG.read_text(encoding='utf8'))['site'])
        print('Fest eingerichtetes Ziel:', site)
    else:
        site = normalize_site(input('WordPress-URL (https://domain.example): ').strip())
    if input(f'Anwendungspasswort an {site} senden? [j/N]: ').strip().lower() != 'j':
        raise WPError('Abgebrochen.')
    username = input('WordPress-Benutzername (Redakteur oder Mitarbeiter): ').strip()
    password = getpass.getpass('WordPress-Anwendungspasswort (nicht das Login-Passwort): ').replace(' ', '')
    allow = input('Eigene Beitragsentwürfe schreiben erlauben? [j/N]: ').strip().lower() == 'j'
    pages = input('Änderungen an veröffentlichten Seiten erlauben? [j/N]: ').strip().lower() == 'j'
    options = new_options()
    client = WordPress(site, username, password, allow, pages, **options)
    print(json.dumps(client.status(), ensure_ascii=False, indent=2))
    if allow:
        client._check_write()
    if pages:
        client._check_page_write()
    store = vault()
    store.set_password(service_for(site), username, password)
    save_config({'site': site, 'username': username, 'allow_drafts': allow, 'allow_pages': pages, **options})
    (PROFILE / 'uploads').mkdir(mode=0o700, exist_ok=True)
    print('Konfiguration gespeichert. Das Passwort liegt im Betriebssystem-Schlüsselspeicher.')

if __name__ == '__main__':
    try:
        main()
    except WPError as exc:
        sys.exit(str(exc))
    except Exception:
        sys.exit('Einrichtung fehlgeschlagen. Lokalen Schlüsselspeicher und Dateirechte prüfen.')
