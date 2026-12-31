import os
from pathlib import Path
import stat
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
from local_config import _ensure_session_bus

ADDRESS = 'DBUS_SESSION_BUS_ADDRESS'


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux session bus')
class SessionBusTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch('os.geteuid', return_value=1234))
        self.lookup = self.enterContext(patch.object(Path, 'lstat'))

    def metadata(self, mode, uid=1234):
        return os.stat_result((mode, 0, 0, 1, uid, 0, 0, 0, 0, 0))

    def test_filtered_environment(self):
        self.lookup.side_effect = [self.metadata(stat.S_IFDIR | 0o700), self.metadata(stat.S_IFSOCK)]
        _ensure_session_bus()
        self.assertEqual(os.environ[ADDRESS], 'unix:path=/run/user/1234/bus')

    def test_preserve_session(self):
        os.environ[ADDRESS] = 'unix:abstract=custom'
        _ensure_session_bus()
        self.assertEqual(os.environ.pop(ADDRESS), 'unix:abstract=custom')
        os.environ['XDG_RUNTIME_DIR'] = '/custom'
        _ensure_session_bus()
        self.lookup.assert_not_called()

    def test_reject_unsafe_paths(self):
        private = self.metadata(stat.S_IFDIR | 0o700)
        for entries in ([FileNotFoundError()], [self.metadata(stat.S_IFDIR | 0o777)],
                        [private, self.metadata(stat.S_IFSOCK, 999)],
                        [private, self.metadata(stat.S_IFLNK)],
                        [private, self.metadata(stat.S_IFREG)]):
            self.lookup.side_effect = entries
            _ensure_session_bus()
            self.assertNotIn(ADDRESS, os.environ)
