"""An actual local server restart with the network download replaced by a fixture."""
import hashlib
import io
import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile

import updater


@unittest.skipUnless(os.name=='nt','Windows updater process integration')
class UpdaterIntegration(unittest.TestCase):
    def test_actual_process_restart_preserves_database(self):
        folder=pathlib.Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix='mc-updater-integration-',ignore_cleanup_errors=True) as temp:
            base=pathlib.Path(temp);root=base/'MissionControlClaude';root.mkdir()
            previous_version='1.10.0'
            package=folder/'updates'/f'Mission-Control-v{previous_version}.zip'
            with zipfile.ZipFile(package) as z:old={n:z.read(n) for n in z.namelist()}
            old['obsolete.py']=b'# old managed file\n'
            old[updater.INVENTORY]=json.dumps({'version':previous_version,'files':sorted(old)}).encode()
            for n,b in old.items():(root/n).write_bytes(b)
            next_version=updater.VERSION
            with zipfile.ZipFile(folder/'updates'/f'Mission-Control-v{next_version}.zip') as z:new={n:z.read(n) for n in z.namelist()}
            new[updater.INVENTORY]=json.dumps({'version':next_version,'files':sorted(new)}).encode()
            stream=io.BytesIO()
            with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as z:
                for n,b in new.items():z.writestr(n,b)
            payload=stream.getvalue();(base/'fixture.zip').write_bytes(payload)
            manifest={'schema':1,'version':next_version,'package':f'Mission-Control-v{next_version}.zip','sha256':hashlib.sha256(payload).hexdigest(),'size':len(payload),'files':sorted(new)}
            (base/'fixture.json').write_text(json.dumps(manifest),encoding='utf-8')
            with sqlite3.connect(root/'mission-control.sqlite3') as c:
                c.execute('CREATE TABLE sentinel (value TEXT)');c.execute("INSERT INTO sentinel VALUES ('preserve me')")
            c.close()
            (root/'personal.json').write_text('keep me',encoding='utf-8')
            env=dict(os.environ,LOCALAPPDATA=str(base),PYTHONPATH=str(root))
            code="import pathlib,json,abrir_janela,updater; base=pathlib.Path.cwd().parent; updater.get_manifest=lambda:json.loads((base/'fixture.json').read_text()); updater.fetch=lambda *a:(base/'fixture.zip').read_bytes(); abrir_janela.serve()"
            proc=subprocess.Popen([sys.executable,'-c',code],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            state=None
            try:
                deadline=time.monotonic()+20
                while time.monotonic()<deadline and proc.poll() is None:
                    try:state=json.loads((root/'window-state.json').read_text());break
                    except (OSError,ValueError):time.sleep(.1)
                self.assertIsNotNone(state,'server did not start')
                url=f"http://127.0.0.1:{state['port']}"
                headers={'Authorization':'Bearer '+state['token'],'Content-Type':'application/json'}
                def api(name,args):
                    data=json.dumps({'name':name,'arguments':args}).encode()
                    with urllib.request.urlopen(urllib.request.Request(url+'/api',data=data,headers=headers),timeout=20) as response:return json.load(response)['structuredContent']
                self.assertTrue(api('verificar_atualizacao',{})['available'])
                self.assertTrue(api('instalar_atualizacao',{'version':next_version})['ok'])
                deadline=time.monotonic()+45
                while time.monotonic()<deadline:
                    result=updater.read_json(root/updater.RESULT,{})
                    if result.get('state')=='success' and not (root/updater.MARKER).exists() and not list(root.glob('.mc-update-*')):break
                    if result.get('state') in ('rolled_back','recovery_needed'):self.fail(str(result))
                    time.sleep(.3)
                else:self.fail('worker did not confirm success')
                with urllib.request.urlopen(urllib.request.Request(url+'/health',headers=headers),timeout=5) as response:
                    self.assertEqual(json.load(response)['version'],next_version)
                self.assertFalse((root/'obsolete.py').exists());self.assertTrue((root/'mission-control.ico').exists());self.assertTrue((root/'mission-control-icon.png').exists())
                self.assertTrue((root/updater.BACKUP/'obsolete.py').exists())
                self.assertEqual((root/'personal.json').read_text(),'keep me')
                with sqlite3.connect(root/'mission-control.sqlite3') as c:self.assertEqual(c.execute('SELECT value FROM sentinel').fetchone()[0],'preserve me')
                c.close()
                self.assertFalse(list(root.glob('.mc-update-*')))
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
                # This PID comes exclusively from the test installation started above.
                if state:
                    latest=updater.read_json(root/'window-state.json',{}) or {}
                    if latest.get('token')==state['token'] and latest.get('pid')!=proc.pid and isinstance(latest.get('pid'),int):
                        try:os.kill(latest['pid'],signal.SIGTERM);updater.wait_for_exit(latest['pid'])
                        except OSError:pass


if __name__=='__main__':unittest.main()
