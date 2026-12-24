import http.client,json,pathlib,sys,tempfile,threading,time,unittest,urllib.parse
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src'))
import abrir_janela as window,cloud_sync,server
TOKEN='mc1.'+'a'*24+'.'+'B'*43
CLIENT='11111111-1111-4111-8111-111111111111'

class CloudLoginTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=pathlib.Path(self.tmp.name)
        for p in (patch.object(server,'DB',root/'test.sqlite3'),patch.object(cloud_sync,'SETTINGS',root/'cloud.json'),
                  patch.object(cloud_sync,'_MEMORY',None),patch.object(cloud_sync,'_CLIENT',''),patch.object(cloud_sync,'_LOGIN',None),
                  patch.object(cloud_sync,'poll')):
            p.start();self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup);self.addCleanup(cloud_sync._TENANTS.clear)
        self.http=window.ThreadingHTTPServer(('127.0.0.1',0),window.Handler);self.http.daemon_threads=True;self.http.token='t'*48
        self.http.last_access=self.http.last_dashboard=time.monotonic();self.http.update_lock=threading.Lock();self.http.updating=self.http.preparing=False
        threading.Thread(target=self.http.serve_forever,daemon=True).start();self.addCleanup(self.http.server_close);self.addCleanup(self.http.shutdown)
        self.port=self.http.server_port
    def send(self,method,path,body=None,headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
        c.request(method,path,None if body is None else json.dumps(body),headers or {});r=c.getresponse();data=r.read().decode();c.close();return r.status,data
    def begin(self):
        with patch.object(cloud_sync.webbrowser,'open',return_value=True) as opened:
            status,_=self.send('POST','/api',{'name':'cloud_login','arguments':{}},{'Authorization':'Bearer '+'t'*48,'Content-Type':'application/json'})
        self.assertEqual(status,200);url=urllib.parse.urlsplit(opened.call_args.args[0]);return url,urllib.parse.parse_qs(url.query)
    def test_login_round_trip_and_replay(self):
        url,q=self.begin()
        self.assertEqual((url.scheme,url.path,q['desktop']),('https','/oauth/consent/',[str(self.port)]))
        verifier=cloud_sync._LOGIN['verifier'];self.assertNotIn(verifier,url.query)
        self.assertEqual(q['challenge'][0],__import__('hashlib').sha256(verifier.encode()).hexdigest())
        path='/nuvem/retorno?code='+'C'*43+'&state='+q['state'][0]
        with patch.object(cloud_sync,'_request',return_value={'reader_token':TOKEN,'tenant_id':'f'*32,'token_id':'a'*24,'claude_client_id':CLIENT}) as req:
            status,page=self.send('GET',path)
            self.assertEqual(status,200);self.assertNotIn(TOKEN,page);self.assertIn('conectado',page)
            self.assertEqual(req.call_args.kwargs['body'],{'code':'C'*43,'verifier':verifier})
            self.assertEqual(self.send('GET',path)[0],400);self.assertEqual(req.call_count,1)
        state=cloud_sync.status();self.assertTrue(state['enabled']);self.assertEqual(state['claude_client_id'],CLIENT);self.assertNotIn(TOKEN,json.dumps(state))
    def test_forged_expired_and_unsolicited_returns(self):
        good='/nuvem/retorno?code='+'C'*43+'&state='
        with patch.object(cloud_sync,'_request') as req:
            self.assertEqual(self.send('GET',good+'S'*43)[0],400)
            _,q=self.begin();state=q['state'][0]
            for path in (good+'S'*43,good+state+'&state='+state,good+state+'&x=1','/nuvem/retorno?code=%3Cscript%3E&state='+state):
                status,page=self.send('GET',path);self.assertEqual(status,400);self.assertNotIn('<script',page)
            self.assertEqual(self.send('GET',good+state,headers={'Host':'evil.test'})[0],403)
            cloud_sync._LOGIN['until']=time.monotonic()-1;self.assertEqual(self.send('GET',good+state)[0],400)
            req.assert_not_called()
        self.assertFalse(cloud_sync.status()['enabled'])
    def test_login_requires_local_session(self):
        with patch.object(cloud_sync.webbrowser,'open') as opened:
            self.assertEqual(self.send('POST','/api',{'name':'cloud_login','arguments':{}},{'Content-Type':'application/json'})[0],403);opened.assert_not_called()
    def test_bad_exchange_changes_nothing(self):
        _,q=self.begin()
        with patch.object(cloud_sync,'_request',return_value={'reader_token':'x'}):self.assertEqual(self.send('GET','/nuvem/retorno?code='+'C'*43+'&state='+q['state'][0])[0],400)
        self.assertFalse(cloud_sync.status()['enabled'])

class CloudGapTest(unittest.TestCase):
    def event(self,seq):return {'seq':seq,'event_id':'e%d'%seq,'platform':'claude','office':{'project':'p','session':'claude-s','conversation_title':'','agents':[{'id':'a','name':'A','status':'working','activity':'x'}],'tasks':[]}}
    def test_explicit_gap_only(self):
        page={'tenant_id':'f'*32,'events':[self.event(4)],'next_after':4}
        for bad in (page,{**page,'starts_after':2},{**page,'starts_after':'3'},{**page,'starts_after':3,'events':[]}):
            with self.assertRaises(ValueError):cloud_sync.validate_page(bad,0)
        with self.assertRaises(ValueError):cloud_sync.validate_page({**page,'starts_after':3},5)
        self.assertEqual(len(cloud_sync.validate_page({**page,'starts_after':3},0)),1)
    def test_poll_skips_gap_and_asks_identity_once(self):
        with tempfile.TemporaryDirectory() as d,patch.object(server,'DB',pathlib.Path(d)/'x.sqlite3'),patch.object(cloud_sync,'_load',return_value=('https://c.example.com',TOKEN)):
            cloud_sync._TENANTS.clear();asked=[]
            def fetch(origin,token,after,limit=100):
                asked.append(after)
                if after<3:return {'tenant_id':'f'*32,'events':[self.event(4)],'next_after':4,'starts_after':3}
                return {'tenant_id':'f'*32,'events':[],'next_after':after}
            with patch.object(cloud_sync,'fetch_page',side_effect=fetch):
                self.assertEqual(cloud_sync.poll()['sync_state'],'ok');self.assertEqual(cloud_sync.poll()['sync_state'],'ok')
            self.assertEqual(asked,[0,0,4]);cloud_sync._TENANTS.clear()

if __name__=='__main__':unittest.main()
