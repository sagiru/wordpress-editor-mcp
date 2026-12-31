import importlib.util
from pathlib import Path
import sys
import tomllib
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('plugin_installer', Path(__file__).resolve().parents[1] / 'install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class CodexConfigTests(unittest.TestCase):
    def test_linux_direct_checkout(self):
        with patch.object(installer.sys, 'platform', 'linux'):
            cfg = tomllib.loads(installer.codex_config())['mcp_servers']['wordpress-editor-mcp']
        self.assertEqual(cfg['command'], str(Path(sys.executable).absolute()))
        self.assertEqual(cfg['args'], [str(installer.ROOT / 'server' / 'server.py')])
        self.assertEqual(cfg['env_vars'], ['DBUS_SESSION_BUS_ADDRESS', 'XDG_RUNTIME_DIR'])
        self.assertNotIn('env', cfg)

    def test_macos_no_linux_session_vars(self):
        with patch.object(installer.sys, 'platform', 'darwin'):
            cfg = tomllib.loads(installer.codex_config())['mcp_servers']['wordpress-editor-mcp']
        self.assertNotIn('env_vars', cfg)
