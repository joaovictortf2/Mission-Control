"""Synthetic path checks for future MSI-managed runtime, no package execution."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import branding
import abrir_janela
import updater


class MsiDataPathsTests(unittest.TestCase):
    def test_separation_without_touching_legacy(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            old = base/'MissionControlClaude'
            old.mkdir()
            original = old/'mission-control.sqlite3'
            original.write_bytes(b'test sentinel, not a database')
            app = base/'MissionControl'/'App'
            data = branding.data_directory(app, managed=True, localappdata=str(base))
            self.assertEqual(data, base/'MissionControl'/'Data')
            self.assertNotEqual(data, app)
            self.assertEqual(branding.data_directory(old, managed=False), old)
            self.assertFalse(data.exists())
            with patch.object(branding,'MSI_MANAGED',True),patch.object(branding,'DATA_ROOT',data),patch.dict(os.environ,{'LOCALAPPDATA':str(base)}):
                self.assertEqual(branding.ensure_data_directory(),data)
            self.assertTrue(data.is_dir())
            self.assertEqual(original.read_bytes(),b'test sentinel, not a database')

    def test_invalid_data_root_fails_closed(self):
        with self.assertRaises(RuntimeError):
            branding.data_directory(managed=True,localappdata='relative')
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/'MissionControl').write_text('not a directory')
            with self.assertRaises(RuntimeError):
                branding.data_directory(managed=True,localappdata=t)

    def test_legacy_updater_blocked_without_network(self):
        with patch.object(branding,'MSI_MANAGED',True),patch.object(updater,'get_manifest') as fetch:
            self.assertFalse(updater.installed())
            with self.assertRaises(ValueError):updater.check()
            with self.assertRaises(ValueError):updater.prepare(Path('.'),'2.0.1',{})
            fetch.assert_not_called()
        self.assertIn('instalar_atualizacao',abrir_janela.MSI_BLOCKED)

    def test_managed_dashboard_and_self_command(self):
        with patch.object(branding,'MSI_MANAGED',True),patch.object(sys,'frozen',True,create=True):
            self.assertIn('const MSI_INSTALL=true;',branding.dashboard_html())
            self.assertEqual(abrir_janela.self_command('--serve'),[sys.executable,'--serve'])


if __name__=='__main__':unittest.main()
