"""Exercise isolated preview extraction, runtime and stable-install preservation."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('build_preview', ROOT/'installers/build_preview.py')
preview=importlib.util.module_from_spec(spec);spec.loader.exec_module(preview)


@unittest.skipUnless(os.name=='nt','requires Windows Command Prompt')
class PreviewInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mc preview ')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.zip=preview.build(self.root/'package')
        self.bat=self.zip.parent/preview.BAT
        self.appdata=self.root/'LocalAppData'
        self.stable=self.appdata/'MissionControlClaude'
        self.stable.mkdir(parents=True)
        (self.stable/'mission-control.sqlite3').write_bytes(b'stable database sentinel')
        (self.stable/'abrir_janela.py').write_bytes(b'stable launcher sentinel')
        self.dest=self.appdata/preview.FOLDER
        self.env=dict(os.environ,LOCALAPPDATA=str(self.appdata),PYTHONOPTIMIZE='1')

    def invoke(self,arg,bat=None):
        return subprocess.run(['cmd.exe','/d','/c','call',str(bat or self.bat),arg],
                              env=self.env,capture_output=True,text=True,timeout=30)

    def assert_stable(self):
        self.assertEqual((self.stable/'mission-control.sqlite3').read_bytes(),b'stable database sentinel')
        self.assertEqual((self.stable/'abrir_janela.py').read_bytes(),b'stable launcher sentinel')
        self.assertEqual(sorted(p.name for p in self.stable.iterdir()),['abrir_janela.py','mission-control.sqlite3'])

    def test_verify_lf_corruption_and_extract_without_overwrite(self):
        with zipfile.ZipFile(self.zip) as archive:
            self.assertEqual(set(archive.namelist()),{preview.BAT,'LEIA-ME-PREVIEW.md'})
            self.assertEqual(archive.read(preview.BAT),self.bat.read_bytes())
        result=self.invoke('/verificar')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertFalse(self.dest.exists())
        lf=self.root/'lf.bat';lf.write_bytes(self.bat.read_bytes().replace(b'\r\n',b'\n'))
        self.assertEqual(self.invoke('/verificar',lf).returncode,0)
        damaged=self.root/'damaged.bat'
        header,tail=self.bat.read_bytes().split(b'\r\n:MC_PAYLOAD\r\n',1)
        damaged.write_bytes(header+b'\r\n:MC_PAYLOAD\r\n'+(b'A' if tail[:1]!=b'A' else b'B')+tail[1:])
        self.assertNotEqual(self.invoke('/extrair',damaged).returncode,0)
        self.assertFalse(self.dest.exists())
        result=self.invoke('/extrair')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('PREVIEW = True',(self.dest/'branding.py').read_text(encoding='utf-8'))
        self.assertIn('const PREVIEW_INSTALL=true;',(self.dest/'dashboard.html').read_text(encoding='utf-8'))
        self.assertFalse((self.dest/'instalar.py').exists())
        self.assertFalse((self.dest/'setup_interativo.py').exists())
        self.assertFalse((self.dest/'cloud-connection.json').exists())
        self.assertFalse((self.dest/'mission-control.sqlite3').exists())
        (self.dest/'mission-control.sqlite3').write_bytes(b'preview sentinel')
        self.assertNotEqual(self.invoke('/extrair').returncode,0)
        self.assertEqual((self.dest/'mission-control.sqlite3').read_bytes(),b'preview sentinel')
        self.assert_stable()

    def test_isolated_runtime_blocks_stable_updates_and_local_execution(self):
        result=self.invoke('/extrair')
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        process=subprocess.Popen([sys.executable,str(self.dest/'abrir_janela.py'),'--serve'],
                                 cwd=self.dest,env=self.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            state_path=self.dest/'window-state.json'
            for _ in range(60):
                if state_path.exists():break
                if process.poll() is not None:self.fail('Preview server quit')
                time.sleep(.1)
            state=json.loads(state_path.read_text(encoding='utf-8'))
            base=f"http://127.0.0.1:{state['port']}"
            def call(name):
                req=urllib.request.Request(base+'/api',data=json.dumps({'name':name,'arguments':{}}).encode(),
                    headers={'Authorization':'Bearer '+state['token'],'Content-Type':'application/json'})
                try:
                    with urllib.request.urlopen(req,timeout=3) as response:return response.status,json.load(response)
                except urllib.error.HTTPError as response:return response.code,json.load(response)
            with urllib.request.urlopen(base+'/',timeout=3) as response:
                html=response.read().decode('utf-8');self.assertIn('const PREVIEW_INSTALL=true;',html)
            status,office=call('consultar_progresso')
            self.assertEqual(status,200)
            office=office['structuredContent']
            self.assertFalse(office['workspace_available'])
            self.assertEqual(office['projects'],[])
            self.assertEqual(call('cloud_status')[1]['structuredContent']['enabled'],False)
            for name in ('consultar_atualizacao','verificar_atualizacao','configurar_atualizacao',
                         'instalar_atualizacao','enviar_instrucao_workspace','solicitar_execucao_tarefa'):
                self.assertEqual(call(name)[0],400,name)
            self.assertTrue((self.dest/'mission-control.sqlite3').exists())
            self.assertFalse((self.dest/'work-discovery.flag').exists())
            self.assert_stable()
        finally:
            if process.poll() is None:process.terminate()
            process.wait(timeout=10)


if __name__=='__main__':unittest.main()
