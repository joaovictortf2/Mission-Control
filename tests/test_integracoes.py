"""Conexoes do aplicativo MSI, com configuracoes ficticias em pasta temporaria."""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import branding
import instalar
import integracoes as m

CLOSED = set


class IntegracoesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()
        app = self.root / "Conta d'Ávila" / 'App'
        app.mkdir(parents=True)
        self.exe = app / 'MissionControlMCP.exe'
        self.exe.touch()
        self.legacy = self.root / 'MissionControlClaude' / 'server.py'
        self.desktop = self.root / 'Claude' / 'claude_desktop_config.json'
        self.desktop.parent.mkdir()
        self.data = self.root / 'Data'
        self.data.mkdir()
        environment = {'LOCALAPPDATA': str(self.root), 'CLAUDE_CONFIG_DIR': str(self.root / 'cc'), 'CODEX_HOME': str(self.root / 'cx')}
        for item in (patch.object(sys, 'executable', str(app / 'MissionControl.exe')), patch.dict(os.environ, environment),
                     patch.object(branding, 'MSI_MANAGED', True), patch.object(branding, 'ensure_data_directory', return_value=self.data),
                     patch.object(instalar, 'desktop_candidates', return_value=[self.desktop]),
                     patch.object(m, 'codex_program', return_value=None)):
            item.start()
            self.addCleanup(item.stop)

    def save(self, path, value):
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def load(self, path):
        return json.loads(path.read_text(encoding='utf-8'))

    def state(self, target):
        return next(x['state'] for x in m.status()['items'] if x['target'] == target)

    def change(self, target, enable=True, **extra):
        return m.change({'target': target, 'confirmed': True, **extra}, enable, CLOSED)

    def test_desktop_connect_and_disconnect_preserve_everything_else(self):
        original = {'mcpServers': {'other': {'command': 'keep'}}, 'preferences': {'keep': True}}
        self.save(self.desktop, original)
        self.assertEqual(self.state('claude_desktop'), 'desconectado')
        self.change('claude_desktop', path=str(self.desktop))
        self.assertEqual(self.load(self.desktop)['mcpServers']['mission-control'], {'command': str(self.exe), 'args': []})
        self.assertEqual(self.state('claude_desktop'), 'conectado')
        self.change('claude_desktop', path=str(self.desktop))
        self.assertEqual(len(list(self.desktop.parent.glob('*.bak'))), 1)
        self.change('claude_desktop', False, path=str(self.desktop))
        self.assertEqual(self.load(self.desktop), original)

    def test_desktop_replaces_only_known_legacy_registration(self):
        self.save(self.desktop, {'mcpServers': {'mission-control': {'command': 'python', 'args': [str(self.legacy)], 'env': {'A': 'b'}}}})
        self.assertEqual(self.state('claude_desktop'), 'antigo')
        self.change('claude_desktop', path=str(self.desktop))
        self.assertEqual(self.load(self.desktop)['mcpServers']['mission-control'], {'command': str(self.exe), 'args': [], 'env': {'A': 'b'}})
        unknown = {'mcpServers': {'mission-control': {'command': 'node', 'args': ['other.js']}}}
        self.save(self.desktop, unknown)
        for enable in (True, False):
            with self.assertRaises(ValueError):
                self.change('claude_desktop', enable, path=str(self.desktop))
        self.assertEqual(self.load(self.desktop), unknown)

    def test_refusals_change_nothing(self):
        self.save(self.desktop, {})
        before = self.desktop.read_bytes()
        request = {'target': 'claude_desktop', 'path': str(self.desktop), 'confirmed': True}
        for args, processes in (({**request, 'confirmed': 'true'}, CLOSED), ({**request, 'path': str(self.root / 'x.json')}, CLOSED),
                                ({**request, 'target': 'other'}, CLOSED), (request, lambda: {10}), (request, lambda: None)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                m.change(args, True, processes)
        self.exe.unlink()
        with self.assertRaisesRegex(ValueError, 'Repare'):
            m.change(request, True, CLOSED)
        self.assertEqual(self.desktop.read_bytes(), before)
        self.assertFalse(list(self.desktop.parent.glob('*.bak')))
        with patch.object(branding, 'MSI_MANAGED', False):
            self.assertEqual(m.status(), {'available': False, 'items': []})
            with self.assertRaises(ValueError):
                m.change(request, True, CLOSED)

    def test_invalid_configuration_is_reported_and_kept(self):
        self.desktop.write_text('{ broken', encoding='utf-8')
        self.assertEqual(self.state('claude_desktop'), 'erro')
        with self.assertRaisesRegex(ValueError, 'Nada foi alterado'):
            self.change('claude_desktop', path=str(self.desktop))
        self.assertEqual(self.desktop.read_text(encoding='utf-8'), '{ broken')
        settings = self.root / 'cc' / 'settings.json'
        self.save(settings, {'hooks': {'Stop': 'unknown'}})
        with self.assertRaises(ValueError):
            self.change('claude_hooks')
        self.assertEqual(self.load(settings), {'hooks': {'Stop': 'unknown'}})

    def test_claude_hooks_replace_legacy_and_keep_others(self):
        path = self.root / 'cc' / 'settings.json'
        other = {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'other'}]}
        with patch.object(instalar, 'BASE', self.legacy.parent):
            self.save(path, {'model': 'keep', 'hooks': {'PreToolUse': [other]}})
            instalar.configure_auto_hooks('claude')
        self.assertEqual(self.state('claude_hooks'), 'antigo')
        self.change('claude_hooks')
        self.change('claude_hooks')
        config = self.load(path)
        self.assertNotIn('MissionControlClaude', json.dumps(config))
        self.assertEqual(config['hooks']['PreToolUse'][0], other)
        self.assertEqual({e: len(g) for e, g in config['hooks'].items() if e != 'PreToolUse'}, {e: 1 for e in instalar.EVENTS if e != 'PreToolUse'})
        self.assertEqual(self.state('claude_hooks'), 'conectado')
        self.change('claude_hooks', False)
        self.assertEqual(self.load(path), {'model': 'keep', 'hooks': {'PreToolUse': [other]}})

    def test_codex_hooks_and_discovery_flag(self):
        path = self.root / 'cx' / 'hooks.json'
        self.save(path, {})
        with patch.object(instalar, 'BASE', self.legacy.parent):
            self.legacy.parent.mkdir()
            instalar.configure_auto_hooks('codex')
        self.assertEqual(self.state('codex_hooks'), 'antigo')
        self.change('codex_hooks')
        handler = self.load(path)['hooks']['SessionStart'][0]['hooks'][0]
        self.assertTrue(handler['commandWindows'].startswith("& '"))
        self.assertIn("Conta d''Ávila", handler['commandWindows'])
        self.assertEqual(self.state('codex_hooks'), 'conectado')
        self.assertTrue((self.data / 'work-discovery.flag').is_file())
        self.change('codex_hooks', False)
        self.assertEqual(self.load(path), {})
        self.assertFalse((self.data / 'work-discovery.flag').exists())

    def test_codex_registration_and_restore_after_failure(self):
        config = self.root / 'cx' / 'config.toml'
        config.parent.mkdir()
        config.write_bytes(b'model = "keep"\n')
        current = {'command': 'python', 'args': [str(self.legacy), '--platform', 'codex']}
        entry, fail = [current], [False]

        def run(_, *args):
            if args[0] == 'list':
                return json.dumps([{'name': 'mission-control', 'transport': e} for e in entry]).encode()
            config.write_bytes(b'changed')
            if args[0] == 'remove':
                entry.clear()
            elif fail[0]:
                raise ValueError('failed')
            else:
                entry.append({'command': args[3], 'args': list(args[4:])})
            return b''
        with patch.object(m, 'codex_program', return_value='codex'), patch.object(m, 'codex_run', side_effect=run):
            self.assertEqual(self.state('codex'), 'antigo')
            fail[0] = True
            with self.assertRaises(ValueError):
                self.change('codex')
            self.assertEqual(config.read_bytes(), b'model = "keep"\n')
            entry[:], fail[0] = [current], False
            self.change('codex')
            self.assertEqual(entry, [{'command': str(self.exe), 'args': ['--platform', 'codex']}])
            self.change('codex', False)
            self.assertEqual(entry, [])
            entry[:] = [{'command': 'other', 'args': []}]
            with self.assertRaises(ValueError):
                self.change('codex')
        self.assertTrue(list(config.parent.glob('*.bak')))


if __name__ == '__main__':
    unittest.main()
