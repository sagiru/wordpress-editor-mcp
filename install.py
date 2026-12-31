"""Install the plugin into the documented personal local marketplace; no cloud registration."""
import json
from pathlib import Path
import shutil
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
PLUGIN = HOME / '.codex' / 'plugins' / 'wordpress-editor-mcp'
MARKET = HOME / '.agents' / 'plugins' / 'marketplace.json'
NAME = 'wordpress-editor-mcp'


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    temp.replace(path)


def codex_config():
    """Return a direct-checkout STDIO configuration without installing a copy."""
    python = str(Path(sys.executable).absolute())
    server = str(ROOT / 'server' / 'server.py')
    config = ('[mcp_servers.wordpress-editor-mcp]\n'
              'command = ' + json.dumps(python, ensure_ascii=False) +
              '\nargs = [' + json.dumps(server, ensure_ascii=False) + ']\n')
    if sys.platform.startswith('linux'):
        config += 'env_vars = ["DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"]\n'
    return config


def main():
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 oder neuer benötigt.')
    if '--codex-config' in sys.argv:
        print(codex_config(), end='')
        return
    upgrade = "--upgrade" in sys.argv
    if MARKET.exists():
        market = json.loads(MARKET.read_text(encoding='utf-8-sig'))
        if not isinstance(market.get('plugins'), list) or not market.get('name'):
            raise SystemExit('Bestehender Marketplace hat unbekanntes Format; keine Änderungen.')
        if any(p.get('name') == NAME for p in market['plugins']) and not upgrade:
            raise SystemExit('Plugin bereits registriert. Für ein Upgrade install.py --upgrade verwenden.')
    else:
        market = {'name': 'private-local-plugins', 'interface': {'displayName': 'Private lokale Plugins'}, 'plugins': []}
    if PLUGIN.exists():
        if not upgrade:
            raise SystemExit(f'Zielordner existiert bereits: {PLUGIN}. Für ein Upgrade --upgrade verwenden.')
        manifest = json.loads((PLUGIN / 'plugin.json').read_text(encoding='utf-8'))
        if manifest.get('name') != NAME:
            raise SystemExit('Unbekannter Zielordner; keine Änderungen.')
        backup = PLUGIN.with_name(NAME + '.backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        PLUGIN.rename(backup)
        print('Altes Plugin gesichert:', backup)
    PLUGIN.mkdir(parents=True)
    shutil.copytree(ROOT / 'server', PLUGIN / 'server', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    write_json(PLUGIN / 'plugin.json', {
        '$schema': 'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json',
        'name': NAME, 'version': '0.4.0', 'description': 'Redaktionelle Pflege einer WordPress-Website (lokal, Entwürfe und Seitenbearbeitung).',
        'extensions': {'com.openai': {'requires_local_executor': True}}
    })
    # The interpreter remains in the extracted project's venv, even when the plugin is cached.
    python = str(Path(sys.executable).absolute())
    write_json(PLUGIN / 'mcp.json', {'mcpServers': {NAME: {
        'type': 'stdio', 'command': python, 'args': ['${PLUGIN_ROOT}/server/server.py']
    }}})
    market['plugins'] = [p for p in market['plugins'] if p.get('name') != NAME]
    market['plugins'].append({'name': NAME, 'source': {'source': 'local', 'path': './.codex/plugins/' + NAME},
                              'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'}, 'category': 'Productivity'})
    if MARKET.exists():
        backup = MARKET.with_name('marketplace.before-wordpress-editor-mcp.json')
        if not backup.exists():
            shutil.copy2(MARKET, backup)
    write_json(MARKET, market)
    # A fallback for users whose app exposes MCP via Codex config instead of a marketplace.
    fallback = ('[mcp_servers.wordpress-editor-mcp]\ncommand = ' + json.dumps(python, ensure_ascii=False) +
                '\nargs = [' + json.dumps(str(PLUGIN / 'server' / 'server.py'), ensure_ascii=False) + ']\n')
    print('Plugin registriert:', PLUGIN)
    print('Marketplace:', MARKET)
    print('\nAlternative für ~/.codex/config.toml (nur wenn nicht über Plugin installiert):\n' + fallback)
    print('ChatGPT Desktop vollständig neu starten. Projektordner mit .venv nicht verschieben/löschen.')

if __name__ == '__main__':
    main()
