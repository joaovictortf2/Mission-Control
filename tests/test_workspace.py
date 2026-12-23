import pathlib
import tempfile
import unittest
from unittest.mock import patch

import abrir_janela
import discovery
import server


class FakeClient:
    def __init__(self, exe, cwd):
        self.cwd=cwd;self.buffer=[];self.calls=[];self.closed=False
    def initialize(self):pass
    def call(self, method, params):
        self.calls.append((method,params))
        if method in ('thread/start','thread/resume'):
            return {'thread':{'id':'actual-session'},'sandbox':{'type':'workspaceWrite','networkAccess':False},'approvalPolicy':'never','cwd':self.cwd}
        self.buffer=[{'method':'item/started','params':{'threadId':'actual-session','turnId':'turn-one','item':{'type':'commandExecution'}}},
                     {'method':'item/completed','params':{'threadId':'actual-session','turnId':'turn-one','item':{'type':'agentMessage','text':'Resposta real simulada'}}},
                     {'method':'turn/completed','params':{'threadId':'actual-session','turn':{'id':'turn-one','status':'completed'}}}]
        return {'turn':{'id':'turn-one'}}
    def reject(self,msg):raise AssertionError('Unexpected request')
    def close(self):self.closed=True


class ImmediateThread:
    def __init__(self,target,args,daemon):self.target=target;self.args=args
    def start(self):self.target(*self.args)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name).resolve()
        p=patch.object(server,'DB',self.root/'test.sqlite3');p.start();self.addCleanup(p.stop)
        discovery.ACTIVE_WORKSPACES.clear();self.addCleanup(discovery.ACTIVE_WORKSPACES.clear)
    def submit(self,**kwargs):
        with patch.object(discovery,'executable',return_value='codex.exe'),patch.object(discovery,'WorkspaceClient',FakeClient),patch.object(discovery.threading,'Thread',ImmediateThread):
            return discovery.submit_workspace(kwargs)
    def test_new_and_resume_real_identifier(self):
        result=self.submit(project=str(self.root),title='Projeto novo',message='Trabalho de teste')
        self.assertEqual(result['session'],'actual-session')
        p=server.snapshot()['projects'][0];self.assertEqual(p['conversations'][0]['title'],'Projeto novo')
        self.assertTrue(p['conversations'][0]['managed']);self.assertEqual(len(p['agents']),1)
        self.assertEqual(p['agents'][0]['status'],'idle');self.assertEqual(p['tasks'],[])
        self.assertEqual(discovery.workspace_history()[0]['state'],'completed')
        self.assertNotIn('Trabalho de teste',str(server.snapshot()))
        self.assertIn('Trabalho de teste',str(abrir_janela.local_snapshot({})['workspace_history']))
        self.submit(session='actual-session',message='Continue')
        self.assertEqual(len(discovery.workspace_history()),2)
    def test_no_phantom_without_cli(self):
        with patch.object(discovery,'executable',return_value=None):
            with self.assertRaises(ValueError):discovery.submit_workspace({'project':str(self.root),'message':'Teste'})
        self.assertEqual(server.snapshot()['projects'],[])
    def test_external_session_not_resumed(self):
        server.store_discovered([{'session':'external','project':str(self.root),'title':'Original','updated':1}])
        with patch.object(discovery,'executable',return_value='codex.exe'):
            with self.assertRaises(ValueError):discovery.submit_workspace({'session':'external','message':'Teste'})
        self.assertFalse(discovery.workspace_history())
    def test_refuse_unsafe_permissions(self):
        class Unsafe(FakeClient):
            def call(self,method,params):
                assert method=='thread/start'
                return {'thread':{'id':'unsafe'},'sandbox':{'type':'dangerFullAccess'},'approvalPolicy':'never'}
        with patch.object(discovery,'executable',return_value='codex.exe'),patch.object(discovery,'WorkspaceClient',Unsafe):
            with self.assertRaises(ValueError):discovery.submit_workspace({'project':str(self.root),'message':'Teste'})
        self.assertEqual(server.snapshot()['projects'],[]);self.assertFalse(discovery.ACTIVE_WORKSPACES)
    def test_accept_restricted_read_only(self):
        class ReadOnly(FakeClient):
            def call(self,method,params):
                result=super().call(method,params)
                if method=='thread/start':result['sandbox']={'type':'readOnly'}
                return result
        with patch.object(discovery,'executable',return_value='codex.exe'),patch.object(discovery,'WorkspaceClient',ReadOnly),patch.object(discovery.threading,'Thread',ImmediateThread):
            discovery.submit_workspace({'project':str(self.root),'message':'Consultar'})
        self.assertEqual(server.snapshot()['projects'][0]['conversations'][0]['sandbox'],'read-only')
    def test_recovery_preserves_unknown_not_done(self):
        self.submit(project=str(self.root),message='Teste')
        with server.connect() as c:c.execute("UPDATE workspace_turns SET state='running'")
        discovery.workspace_event(str(self.root),'actual-session','working','Executando')
        discovery.recover_workspaces()
        self.assertEqual(discovery.workspace_history()[0]['state'],'unknown')
        self.assertEqual(server.snapshot()['projects'][0]['agents'][0]['status'],'unknown')


if __name__=='__main__':unittest.main()
