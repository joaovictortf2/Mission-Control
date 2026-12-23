import json, pathlib, tempfile, unittest, sys, os
from unittest.mock import patch
import discovery, instalar, server

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        for module,key,value in [(server,'DB',self.root/'test.sqlite3'),(instalar,'BASE',self.root),(discovery,'FLAG',self.root/'work-discovery.flag')]:
            p=patch.object(module,key,value);p.start();self.addCleanup(p.stop)
    def test_readonly_paginated(self):
        fake=self.root/'fake.py'
        fake.write_text("""import json,sys
for line in sys.stdin:
 m=json.loads(line); method=m['method']
 if method=='initialize':result={}
 elif method=='initialized':continue
 elif method=='thread/list':
  p=m['params']
  assert p['sourceKinds']==['appServer','vscode'] and p['useStateDbOnly'] and not p['archived']
  result={'data':[{'id':'s2' if p.get('cursor') else 's1','cwd':'project','name':'Title','preview':'DO NOT STORE','updatedAt':10}], 'nextCursor':None if p.get('cursor') else 'next'}
 else:raise AssertionError(method)
 print(json.dumps({'id':m['id'],'result':result}),flush=True)
""",encoding='utf8')
        result,complete=discovery.read_threads([sys.executable,str(fake)])
        self.assertTrue(complete);self.assertEqual([x['session'] for x in result],['s1','s2'])
        self.assertNotIn('DO NOT STORE',str(result))
    def test_metadata_then_real_hook(self):
        server.store_discovered([{'session':'work-1','project':'project','title':'Named work','updated':10}])
        p=server.snapshot()['projects'][0];self.assertEqual(p['agents'],[])
        self.assertTrue(p['conversations'][0]['discovered_only'])
        with self.assertRaises(ValueError):server.send_coordinator_request({'project':'project','session':'work-1','message':'hello'})
        with patch.object(server,'PLATFORM','codex'):
            server.hook({'session_id':'work-1','cwd':'project','hook_event_name':'SessionStart','prompt':'SECRET','transcript_path':'PRIVATE'})
            server.hook({'session_id':'work-1','cwd':'project','hook_event_name':'SubagentStart','agent_id':'a','agent_type':'test'})
            server.hook({'session_id':'work-1','cwd':'project','hook_event_name':'SubagentStop','agent_id':'a'})
        p=server.snapshot()['projects'][0];self.assertEqual(p['conversations'][0]['title'],'Named work')
        self.assertFalse(p['conversations'][0].get('discovered_only',False));self.assertEqual(len(p['agents']),2)
        self.assertEqual(next(a['status'] for a in p['agents'] if a['id']=='work-1:a'),'done')
        self.assertNotIn('SECRET',str(p));self.assertNotIn('PRIVATE',str(p))
        server.store_discovered([])
        self.assertEqual(len(server.snapshot()['projects'][0]['conversations']),1)
    def test_partial_scan_preserves(self):
        server.store_discovered([{'session':'old','project':'p','title':'Old','updated':1}])
        server.store_discovered([{'session':'new','project':'p','title':'New','updated':2}],False)
        self.assertEqual(len(server.snapshot()['projects'][0]['conversations']),2)
    def test_config_hooks(self):
        with patch.dict(os.environ,{'CODEX_HOME':str(self.root/'codex'),'CLAUDE_CONFIG_DIR':str(self.root/'claude')}):
            config=self.root/'codex'/'hooks.json';config.parent.mkdir()
            orig={'hooks':{'SessionStart':[{'hooks':[{'type':'command','command':'other'}]}]}}
            config.write_text(json.dumps(orig))
            instalar.configure_auto_hooks('codex')
            instalar.configure_auto_hooks('codex')
            data=json.loads(config.read_text());self.assertEqual(len(data['hooks']['SessionStart']),2)
            self.assertTrue(discovery.FLAG.exists())
            instalar.configure_auto_hooks('codex',False)
            self.assertFalse(discovery.FLAG.exists())
            self.assertEqual(json.loads(config.read_text())['hooks']['SessionStart'],orig['hooks']['SessionStart'])
            instalar.configure_auto_hooks('claude')
            conf=json.loads((self.root/'claude'/'settings.json').read_text())
            self.assertIn('--auto-context',conf['hooks']['SessionStart'][0]['hooks'][0]['args'])
    def test_missing_session_not_recorded(self):
        server.hook({'hook_event_name':'SessionStart','prompt':'private'})
        self.assertEqual(server.snapshot()['projects'],[])
if __name__=='__main__':unittest.main()
