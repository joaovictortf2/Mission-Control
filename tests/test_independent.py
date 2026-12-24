"""Tests for independent setup, multi-platform storage, and Codex registration."""
import os, pathlib, tempfile, unittest, json, sys, subprocess
from unittest.mock import patch
import server, instalar, setup_interativo, abrir_janela

class IndependentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        self.old_db=server.DB
        self.addCleanup(setattr,server,'DB',self.old_db)
        server.DB=self.root/'private.sqlite3'
    def office(self, session):
        return {'project':'shared','session':session,'conversation_title':session,'agents':[{'id':'coord','name':'Coord','status':'working','activity':'Testando'}]}
    def test_platforms_and_legacy(self):
        server.record({'project':'shared','session':'legacy','agent':'coord','name':'Legacy','status':'idle'})
        with patch.object(server,'PLATFORM','codex'):
            server.sync_office(self.office('codex-1'))
            self.assertFalse(any(t['name']=='responder_pergunta' for t in server.dispatch('tools/list',{})['tools']))
            with self.assertRaises(ValueError):server.dispatch('tools/call',{'name':'responder_pergunta'})
            with self.assertRaises(ValueError):server.sync_office(self.office('legacy'))
        server.import_office({'platform':'chatgpt','office':self.office('chatgpt-2')})
        p=server.snapshot()['projects'][0]
        self.assertEqual({x['id']:x['platform'] for x in p['conversations']},{'legacy':'claude','codex-1':'codex','chatgpt-2':'chatgpt'})
        self.assertEqual({a['platform'] for a in p['agents']},{'claude','codex','chatgpt'})
        with self.assertRaises(ValueError):server.send_coordinator_request({'project':'shared','session':'chatgpt-2','message':'Test'})
        with self.assertRaises(ValueError):server.import_office({'platform':'chatgpt','office':self.office('codex-1')})
        self.assertEqual(server.send_coordinator_request({'project':'shared','session':'codex-1','message':'Test'})['ok'],True)
    def test_setup_without_ai(self):
        with patch.object(setup_interativo,'configure_native'),patch('builtins.input',side_effect=['n','','n','n','','','n','','n']),patch.object(instalar,'desktop') as claude,patch.object(instalar,'codex') as codex:
            self.assertEqual(setup_interativo.main(),0)
            claude.assert_not_called();codex.assert_not_called()
    def test_codex_registration(self):
        with patch.object(instalar.shutil,'which',return_value='codex.exe'),patch.object(instalar.subprocess,'run',side_effect=[subprocess.CompletedProcess([],0,stdout='[]'),subprocess.CompletedProcess([],0)]) as run,patch.dict(os.environ,{'CODEX_HOME':str(self.root)}):
            instalar.codex()
            args=run.call_args_list[-1].args[0]
            self.assertEqual(args[:5],['codex.exe','mcp','add','mission-control','--'])
            self.assertEqual(args[-2:],['--platform','codex'])
    def test_codex_registration_utf8_output_on_windows(self):
        # UTF-8 for U+201D contains byte 0x9d, undefined in CP1252.
        existing={'name':'outro-plugin','transport':{'command':'C:/Teste/\u201d.exe'}}
        raw=json.dumps([existing],ensure_ascii=False).encode('utf-8')
        self.assertIn(b'\x9d',raw)
        with patch.object(instalar.shutil,'which',return_value='codex.exe'),patch.object(instalar.subprocess,'run',side_effect=[subprocess.CompletedProcess([],0,stdout=raw,stderr=b'\x9d'),subprocess.CompletedProcess([],0)]) as run,patch.dict(os.environ,{'CODEX_HOME':str(self.root)}):
            instalar.codex()
            self.assertNotIn('text',run.call_args_list[0].kwargs)
            self.assertEqual(run.call_count,2)

    def test_codex_invalid_json_does_not_change_config(self):
        with patch.object(instalar.shutil,'which',return_value='codex.exe'),patch.object(instalar.subprocess,'run',return_value=subprocess.CompletedProcess([],0,stdout=b'not JSON')) as run:
            with self.assertRaisesRegex(ValueError,'JSON valida'):instalar.codex()
            self.assertEqual(run.call_count,1)

    def test_no_replace_existing_codex(self):
        with patch.object(instalar.shutil,'which',return_value='codex.exe'),patch.object(instalar.subprocess,'run',return_value=subprocess.CompletedProcess([],0,stdout=json.dumps([{'name':'mission-control','transport':{'command':'other'}}]))) as run:
            with self.assertRaises(ValueError):instalar.codex()
            self.assertEqual(run.call_count,1)
    def test_window_fallback(self):
        with patch('importlib.util.find_spec',return_value=None),patch.object(abrir_janela,'open_browser_app') as browser:
            abrir_janela.open_app('http://127.0.0.1:1234')
            browser.assert_called_once()

if __name__=='__main__':unittest.main()
