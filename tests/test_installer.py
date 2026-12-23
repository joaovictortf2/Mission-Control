"""Regression tests for the portable installer (no changes to real user data)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

INSTALLER = Path(__file__).resolve().parents[1] / 'installers' / 'Instalar-Mission-Control-v1.10.0.bat'
MARKER = b'\n:MC_PAYLOAD\n'


@unittest.skipUnless(os.name == 'nt', 'requires Windows cmd.exe')
class InstallerTest(unittest.TestCase):
    def verify(self, contents):
        with tempfile.TemporaryDirectory(prefix='mc installer ') as temp:
            root = Path(temp)
            bat = root / 'installer test.bat'
            bat.write_bytes(contents)
            appdata = root / 'local'
            env = dict(os.environ, LOCALAPPDATA=str(appdata), PYTHONOPTIMIZE='1')
            result = subprocess.run(['cmd.exe', '/d', '/c', 'call', str(bat), '/verificar'],
                                    env=env, capture_output=True, text=True, timeout=30)
            self.assertFalse(appdata.exists(), 'verification must not install anything')
            return result

    def test_crlf(self):
        result = self.verify(INSTALLER.read_bytes())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_lf(self):
        result = self.verify(INSTALLER.read_bytes().replace(b'\r\n', b'\n'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_payload(self):
        raw = INSTALLER.read_bytes().replace(b'\r\n', b'\n')
        result = self.verify(raw.split(MARKER)[0])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Pacote integrado ausente', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_corrupted_payload(self):
        raw = INSTALLER.read_bytes().replace(b'\r\n', b'\n')
        header, encoded = raw.split(MARKER, 1)
        result = self.verify(header + MARKER + (b'A' if encoded[:1] != b'A' else b'B') + encoded[1:])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Pacote corrompido', result.stderr)


if __name__ == '__main__':
    unittest.main()
