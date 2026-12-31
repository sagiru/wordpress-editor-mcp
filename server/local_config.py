"""Local account configuration; secret is stored in the OS credential vault."""
import json
import os
import stat
import threading
import sys
from pathlib import Path

if __package__:
    from .origin import PROFILE, normalize_site, service_for
    from .wp_client import WordPress, WPError
else:
    from origin import PROFILE, normalize_site, service_for
    from wp_client import WordPress, WPError

CONFIG = PROFILE / 'config.json'


def _ensure_session_bus():
    """Recover the standard Linux user bus when a stdio host filters its environment."""
    if not sys.platform.startswith('linux') or os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        return
    uid = os.geteuid()
    runtime = Path(f'/run/user/{uid}')
    if os.environ.get('XDG_RUNTIME_DIR') not in (None, '', str(runtime)):
        return
    bus = runtime / 'bus'
    try:
        directory = runtime.lstat()
        if (directory.st_uid != uid or not stat.S_ISDIR(directory.st_mode)
                or directory.st_mode & 0o077):
            return
        endpoint = bus.lstat()
        if endpoint.st_uid == uid and stat.S_ISSOCK(endpoint.st_mode):
            os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={bus}'
    except OSError:
        return


def vault():
    import keyring
    if sys.platform == 'win32':
        from keyring.backends.Windows import WinVaultKeyring
        backend = WinVaultKeyring()
    elif sys.platform == 'darwin':
        from keyring.backends.macOS import Keyring
        backend = Keyring()
    else:
        try:
            _ensure_session_bus()
            from keyring.backends.SecretService import Keyring
            backend = Keyring()
            if backend.priority <= 0:
                raise RuntimeError('Secret Service unavailable')
        except Exception:
            raise WPError(
                'Linux Secret Service nicht erreichbar. GNOME Keyring bzw. einen '
                'kompatiblen Secret-Service-Dienst starten, den Schlüsselbund '
                'entsperren und Setup/Codex in derselben D-Bus-Benutzersitzung '
                'ohne sudo ausführen.'
            ) from None
    if not sys.platform.startswith('linux') and backend.priority <= 0:
        raise WPError('Kein unterstützter Betriebssystem-Schlüsselspeicher verfügbar.')
    keyring.set_keyring(backend)
    return keyring


_bound = None
_binding_lock = threading.Lock()


def load_client():
    with _binding_lock:
        return _load_bound_client()


def _load_bound_client():
    global _bound
    try:
        cfg = json.loads(CONFIG.read_text(encoding='utf-8'))
        username = cfg['username']
        site = normalize_site(cfg['site'])
        if _bound is not None and _bound != (site, username):
            raise WPError('Ziel oder Konto geändert. Server neu starten.')
        password = vault().get_password(service_for(site), username)
    except WPError:
        raise
    except Exception:
        raise WPError('Lokale Konfiguration/Schlüsselspeicher nicht verfügbar. setup.py ausführen.') from None
    if not password:
        raise WPError('Kein Anwendungspasswort im lokalen Schlüsselspeicher. setup.py ausführen.')
    _bound = (site, username)
    return WordPress(site, username, password, cfg.get('allow_drafts', False), cfg.get('allow_pages', False),
                     allow_page_drafts=cfg.get('allow_page_drafts', False),
                     allow_trash=cfg.get('allow_trash', False),
                     allow_media=cfg.get('allow_media', False))
