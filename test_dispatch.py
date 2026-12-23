import pathlib, tempfile, unittest, subprocess
from unittest.mock import patch
import server, abrir_janela, discovery

class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        p=patch.object(server,'DB',pathlib.Path(self.temp.name)/'dispatch.sqlite3');p.start();self.addCleanup(p.stop)
        server.import_office({'platform':'chatgpt','office':{'project':'source','session':'chatgpt-1','agents':[{'id':'a','name':'Imported','activity':'Idle','status':'idle'}],'tasks':[{'id':'t','title':'Test the dashboard','status':'todo','agent':'a'}]}})
        server.sync_office({'project':'target','session':'claude-1','agents':[{'id':'worker','name':'Worker','status':'idle','activity':'Ready'}]})
        self.args={'project':'source','session':'chatgpt-1','task_id':'t','target_project':'target','target_session':'claude-1','target_agent':'claude-1:worker'}
    def task(self):
        return next(p for p in server.snapshot()['projects'] if p['id']=='source')['tasks'][0]
    def test_confirmation_real_state(self):
        d=server.request_task_execution(self.args)
        self.assertEqual(self.task()['status'],'todo')
        self.assertEqual(self.task()['dispatch']['state'],'requested')
        self.assertFalse(d['local_wake'])
        with self.assertRaises(ValueError):server.request_task_execution(self.args)
        req=server.execution_requests({'project':'target','session':'claude-1'})['executions'][0]
        self.assertEqual(req['target_agent'],'claude-1:worker')
        scope={'dispatch_id':d['dispatch_id'],'project':'target','session':'claude-1','detail':'Started'}
        with self.assertRaises(ValueError):server.report_execution(dict(scope,status='done'))
        with self.assertRaises(ValueError):server.report_execution(dict(scope,status='working',session='wrong'))
        server.report_execution(dict(scope,status='working'))
        self.assertEqual(self.task()['status'],'working')
        server.report_execution(dict(scope,status='done',detail='Verified'))
        self.assertEqual(self.task()['status'],'done')
        self.assertEqual(self.task()['dispatch']['state'],'done')
        self.assertEqual(server.execution_requests({'project':'target','session':'claude-1'})['executions'],[])
    def test_invalid_destination(self):
        with self.assertRaises(ValueError):server.request_task_execution(dict(self.args,target_project='source',target_session='chatgpt-1',target_agent=''))
        with self.assertRaises(ValueError):server.request_task_execution(dict(self.args,target_agent='other'))
    def test_blocked_pending_approval(self):
        server.sync_office({'project':'target','session':'claude-1','agents':[{'id':'worker','name':'Worker','status':'blocked','activity':'Approval'}],'tasks':[{'id':'b','title':'Blocked','status':'blocked','agent':'worker'}]})
        server.register_question({'project':'target','session':'claude-1','agent':'worker','question_id':'q','question':'Approve?'})
        with self.assertRaises(ValueError):server.request_task_execution(dict(self.args,project='target',session='claude-1',task_id='b'))
    def test_codex_queue_only_discovered_and_no_task_text(self):
        thread='12345678-1234-1234-1234-123456789abc'
        server.store_discovered([{'project':'local','session':thread,'title':'Work','updated':1}])
        with patch.object(discovery,'executable',return_value='codex.exe'),patch.object(abrir_janela.subprocess,'run',return_value=subprocess.CompletedProcess([],0)) as run:
            d=abrir_janela.dispatch_task(dict(self.args,target_project='local',target_session=thread,target_agent=''))
            self.assertEqual(d['state'],'queued')
            argv=run.call_args.args[0]
            self.assertIn(thread,argv);self.assertIn('--resume',argv)
            self.assertNotIn('Test the dashboard',' '.join(argv))
        self.assertEqual(self.task()['status'],'todo')
        with patch.object(server,'PLATFORM','codex'):
            req=server.execution_detail({'dispatch_id':d['dispatch_id']})
            self.assertEqual(req['title'],'Test the dashboard')
            server.report_execution({'dispatch_id':d['dispatch_id'],'project':'local','session':thread,'status':'working','detail':'started'})
        self.assertEqual(self.task()['status'],'working')
    def test_codex_queue_failure_keeps_request(self):
        thread='12345678-1234-1234-1234-123456789abc'
        server.store_discovered([{'project':'local','session':thread,'title':'Work','updated':1}])
        with patch.object(discovery,'executable',return_value='codex.exe'),patch.object(abrir_janela.subprocess,'run',side_effect=subprocess.TimeoutExpired('codex',15)):
            d=abrir_janela.dispatch_task(dict(self.args,target_project='local',target_session=thread,target_agent=''))
        self.assertEqual(d['state'],'requested');self.assertEqual(self.task()['status'],'todo')
if __name__=='__main__':unittest.main()
