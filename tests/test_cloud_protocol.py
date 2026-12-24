"""Loopback protocol test: MCP -> authenticated relay -> desktop ingestion."""
import copy
import importlib.util
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import cloud_sync
import server

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('mc_relay',ROOT/'cloud/relay.py')
relay=importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

def event(event_id='e1',status='working'):
    return {'event_id':event_id,'platform':'chatgpt','office':{'project':'pilot','session':'chatgpt-pilot','conversation_title':'Pilot',
        'agents':[{'id':'coord','name':'Coordenador','status':'idle','activity':'Supervisionando'},
                  {'id':'worker','name':'Executor','status':status,'activity':'Verificando','parent':'coord'}],
        'tasks':[{'id':'task-1','title':'Validar','status':'working','agent':'worker'}]}}

class CloudProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=pathlib.Path(self.temp.name)
        self.store=relay.Store(root/'relay')
        self.a=self.store.provision();self.b=self.store.provision()
        self.http=relay.RelayServer(self.store,0,auth_failure_limit=3)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.origin='http://127.0.0.1:'+str(self.http.server_port)
        self.addCleanup(self.stop_relay)
        self.db=patch.object(server,'DB',root/'desktop.sqlite3');self.db.start();self.addCleanup(self.db.stop)

    def stop_relay(self):
        self.http.shutdown();self.http.server_close();self.thread.join(timeout=3)

    def call(self,path,token=None,body=None,headers=None):
        h=dict(headers or {})
        if token:h['Authorization']='Bearer '+token
        if body is not None:h['Content-Type']='application/json'
        req=urllib.request.Request(self.origin+path,headers=h,data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req,timeout=3) as r:return r.status,json.load(r)
        except urllib.error.HTTPError as e:return e.code,json.load(e)

    def test_mcp_end_to_end_and_isolation(self):
        writer=self.a['writer_token'];reader=self.a['reader_token']
        code,body=self.call('/mcp',writer,{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25'}})
        self.assertEqual(code,200);self.assertEqual(body['result']['serverInfo']['name'],'mission-control-relay')
        code,body=self.call('/mcp',writer,{'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}})
        self.assertEqual(code,200);self.assertEqual([t['name'] for t in body['result']['tools']],['sync_office'])
        code,body=self.call('/mcp',writer,{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'sync_office','arguments':event()}})
        self.assertEqual(code,200);self.assertFalse(body['result']['isError'])
        self.assertEqual(self.call('/v1/events',writer)[0],403)
        self.assertEqual(self.call('/v1/events',reader,event('e2'))[0],403)
        code,p=self.call('/v1/events',self.b['reader_token'])
        self.assertEqual(code,200);self.assertEqual(p['events'],[])
        self.assertNotEqual(p['tenant_id'],self.a['tenant'])
        code,p=self.call('/v1/events',reader)
        self.assertEqual(code,200)
        source=cloud_sync._source('https://relay.example.com',p['tenant_id'])
        rows=cloud_sync.validate_page(p,0)
        self.assertEqual(server.ingest_cloud_page(source,0,rows),1)
        snap=server.snapshot();project=snap['projects'][0]
        self.assertEqual(project['name'],'pilot')
        self.assertTrue(project['conversations'][0]['cloud_read_only'])
        self.assertEqual(project['conversations'][0]['platform'],'cloud-chatgpt')
        self.assertEqual(len(project['agents']),2);self.assertEqual(len(project['links']),1)
        with self.assertRaises(ValueError):server.ingest_cloud_page(source,0,rows)
        self.assertEqual(server.cloud_cursor(source),1)
        self.assertEqual(self.call('/v1/events',writer,event())[1]['duplicate'],True)
        self.assertEqual(self.call('/v1/events',writer,event(status='done'))[0],409)
        replacement=self.store.issue(self.a['tenant'],'reader')['token']
        code,p2=self.call('/v1/events?after=1',replacement)
        self.assertEqual(code,200);self.assertEqual(p2['tenant_id'],p['tenant_id']);self.assertEqual(p2['events'],[])
        self.store.revoke(self.a['tenant'],'reader')
        self.assertEqual(self.call('/v1/events',replacement)[0],401)

    def test_bad_auth_rate_limit_and_validation(self):
        for _ in range(3):self.assertEqual(self.call('/v1/events')[0],401)
        self.assertEqual(self.call('/v1/events')[0],429)
        token=self.a['writer_token']
        bad=event();bad['office']['transcript']='private'
        self.assertEqual(self.call('/v1/events',token,bad)[0],400)
        cycle=event();cycle['office']['agents'][0]['parent']='worker'
        self.assertEqual(self.call('/v1/events',token,cycle)[0],400)
        self.assertEqual(self.call('/v1/events',token,event(),{'Origin':'https://evil.invalid'})[0],403)
        self.assertEqual(self.call('/v1/events',token,event(),{'Host':'evil.invalid'})[0],403)
        self.assertEqual(self.call('/v1/events',self.a['reader_token'])[1]['events'],[])

    def test_desktop_poll_uses_same_tenant_after_rotation_and_redacts(self):
        self.store.append(self.a['tenant'],event())
        origin='https://relay.example.com'
        token=self.a['reader_token']
        def fake_fetch(o,t,after,limit=100):
            self.assertEqual(o,origin)
            ident=self.store.authenticate('Bearer '+t)
            if not ident or ident[1]!='reader':raise ValueError('bad credential')
            return self.store.read(ident[0],after,limit)
        with patch.object(cloud_sync,'_load',return_value=(origin,token)),patch.object(cloud_sync,'fetch_page',side_effect=fake_fetch):
            result=cloud_sync.poll()
            self.assertIsNotNone(result['last_success']);self.assertNotIn(token,json.dumps(result))
        replacement=self.store.issue(self.a['tenant'],'reader')['token']
        self.store.append(self.a['tenant'],event('e2','done'))
        with patch.object(cloud_sync,'_load',return_value=(origin,replacement)),patch.object(cloud_sync,'fetch_page',side_effect=fake_fetch):
            result=cloud_sync.poll()
            self.assertNotIn(replacement,json.dumps(result))
        self.assertEqual(len(server.snapshot()['projects']),1)
        self.assertEqual(server.cloud_cursor(cloud_sync._source(origin,self.a['tenant'])),2)

    def test_invalid_page_rolls_back(self):
        self.store.append(self.a['tenant'],event())
        self.store.append(self.a['tenant'],event('e2'))
        p=self.store.read(self.a['tenant'],0,100)
        p['events'][1]['office']['agents'][0]['parent']='worker'
        source=cloud_sync._source('https://relay.example.com',p['tenant_id'])
        with self.assertRaises(ValueError):server.ingest_cloud_page(source,0,p['events'])
        self.assertEqual(server.cloud_cursor(source),0)
        self.assertEqual(server.snapshot()['projects'],[])

    def test_auth_storage_and_https_validation(self):
        with self.store.auth_db() as c:
            text=repr(c.execute('SELECT * FROM tokens').fetchall())
            self.assertNotIn(self.a['reader_token'],text);self.assertNotIn(self.a['writer_token'],text)
        for invalid in ('http://example.com','https://user:pass@example.com','https://127.0.0.1','https://example.com/path','https://example.com:8443'):
            with self.assertRaises(ValueError):cloud_sync.normalize_origin(invalid)
        self.assertEqual(cloud_sync.normalize_origin('https://EXAMPLE.COM/'),'https://example.com')

if __name__=='__main__':unittest.main()
