import io,pathlib,sys,tempfile,unittest,urllib.error
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src'))
import cloud_sync,server
TOKEN='mc1.'+'a'*24+'.'+'B'*43
ORIGIN='https://c.example.com'
TENANT='f'*32

def office(**extra):return dict({'project':'p','session':'claude-s','agents':[{'id':'a','name':'Claude','status':'working','activity':'x'}]},**extra)

class MessagesTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        for p in (patch.object(server,'DB',pathlib.Path(tmp.name)/'x.sqlite3'),patch.object(cloud_sync,'_load',return_value=(ORIGIN,TOKEN))):p.start();self.addCleanup(p.stop)
        self.addCleanup(cloud_sync._TENANTS.clear);self.addCleanup(cloud_sync.RETRY.clear)
        cloud_sync._TENANTS[cloud_sync.hashlib.sha256((ORIGIN+chr(0)+TOKEN).encode()).digest()]=TENANT
        self.source=cloud_sync._source(ORIGIN,TENANT)
    def requests(self):return [r for p in server.snapshot()['projects'] for r in p['requests']]
    def cloud(self):
        server.ingest_cloud_page(self.source,0,[{'seq':1,'event_id':'e1','platform':'claude','office':office(conversation_title='Loja')}])
        p=next(p for p in server.snapshot()['projects'] if p['id'].startswith('mc-cloud-'));return {'project':p['id'],'session':p['conversations'][0]['id']}
    def test_local_message_is_delivered_once_and_answered(self):
        server.sync_office(office(),'claude');cloud_sync.send_message({'project':'p','session':'claude-s','message':'Revise'})
        self.assertIsNone(self.requests()[0]['delivered'])
        got=server.sync_office(office(),'claude')['messages'];self.assertEqual(got[0]['message'],'Revise');self.assertNotIn('new',got[0])
        self.assertIsNotNone(self.requests()[0]['delivered']);self.assertNotIn('messages',server.sync_office(office(),'claude'))
        server.reply_coordinator_request({'project':'p','session':'claude-s','request_id':got[0]['request_id'],'response':'Feito'});self.assertEqual(self.requests()[0]['response'],'Feito')
    def test_cloud_message_states_follow_the_cloud(self):
        where=self.cloud()
        with patch.object(cloud_sync,'_request',side_effect=lambda *a,body=None,**k:{'ok':True,'id':body['id']}) as sent:
            rid=cloud_sync.send_message({**where,'message':' Mude o titulo '})['request_id']
        body=sent.call_args.kwargs['body'];self.assertEqual(body['conversation'],where['session'][9:]);self.assertEqual(body['source'],self.source);self.assertEqual(body['text'],'Mude o titulo')
        self.assertIsNone(self.requests()[0]['delivered']);self.assertEqual(cloud_sync._wait_seconds(),10)
        def status(*a,**k):return {'messages':[{'id':rid,'delivered':True,'reply':self.reply},{'id':'0'*32,'delivered':True,'reply':'de outro'}]}
        with patch.object(cloud_sync,'_request',side_effect=status):
            self.reply=None;cloud_sync._refresh_messages(ORIGIN,TOKEN,self.source);self.assertIsNotNone(self.requests()[0]['delivered']);self.assertIsNone(self.requests()[0]['response'])
            self.reply='Pronto';cloud_sync._refresh_messages(ORIGIN,TOKEN,self.source)
        self.assertEqual([r['response'] for r in self.requests()],['Pronto']);self.assertEqual(cloud_sync._wait_seconds(),cloud_sync.INTERVAL)
        with patch.object(cloud_sync,'_request') as idle:cloud_sync._refresh_messages(ORIGIN,TOKEN,self.source);idle.assert_not_called()
    def test_failed_send_is_not_recorded_and_retry_keeps_the_id(self):
        where=self.cloud();ids=[]
        def fail(*a,body=None,**k):ids.append(body['id']);raise OSError('segredo')
        with patch.object(cloud_sync,'_request',side_effect=fail):
            for _ in range(2):
                with self.assertRaises(ValueError) as e:cloud_sync.send_message({**where,'message':'Oi'})
                self.assertNotIn('segredo',str(e.exception))
        self.assertEqual(ids[0],ids[1]);self.assertEqual(self.requests(),[])
        gone=urllib.error.HTTPError(ORIGIN,400,'x',{},io.BytesIO())
        with patch.object(cloud_sync,'_request',side_effect=gone),self.assertRaisesRegex(ValueError,'nao pertence'):cloud_sync.send_message({**where,'message':'Oi'})
        for bad in ('','  ','x'*2001,None):
            with self.assertRaises(ValueError):cloud_sync.send_message({**where,'message':bad})

if __name__=='__main__':unittest.main()
