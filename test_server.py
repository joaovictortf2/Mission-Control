import unittest, tempfile, pathlib, importlib.util, json, subprocess, sys
import server
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        server.DB=pathlib.Path(self.temp.name)/'test.sqlite3'
    def tearDown(self): self.temp.cleanup()
    def test_hooks(self):
        base={'session_id':'s','cwd':'Projeto-Teste'}
        server.hook(dict(base,hook_event_name='SessionStart'))
        server.hook(dict(base,hook_event_name='SubagentStart',agent_id='a',agent_type='Frontend'))
        server.hook(dict(base,hook_event_name='PreToolUse',agent_id='a',agent_type='Frontend',tool_name='Edit',tool_input={'secret':'do-not-store'}))
        server.hook(dict(base,hook_event_name='TaskCreated',agent_id='a',task_id='1',task_subject='Painel'))
        server.hook(dict(base,hook_event_name='TaskCompleted',agent_id='a',task_id='1',task_subject='Painel'))
        server.hook(dict(base,hook_event_name='SubagentStop',agent_id='a',agent_type='Frontend'))
        p=server.snapshot()['projects'][0]
        self.assertEqual(len(p['agents']),2)
        self.assertEqual(p['tasks'][0]['status'],'done')
        self.assertEqual(p['links'][0]['to'],'s:a')
        self.assertEqual(next(a for a in p['agents'] if a['id']=='s:a')['status'],'done')
        with server.connect() as c:self.assertNotIn('do-not-store',str(c.execute('select data from events').fetchall()[2]['data']))
    def test_mcp(self):
        self.assertEqual(server.dispatch('tools/list',{})['tools'][0]['_meta']['ui']['resourceUri'],server.URI)
        self.assertIn('Mission Control',server.dispatch('resources/read',{'uri':server.URI})['contents'][0]['text'])
        self.assertEqual(server.dispatch('tools/call',{'name':'consultar_progresso'})['structuredContent']['projects'],[])
    def test_operacao_manual(self):
        server.dispatch('tools/call',{'name':'registrar_agente','arguments':{'project':'Manual','session':'r','agent':'a','name':'Analista','status':'working','activity':'Analisando'}})
        self.assertEqual(server.snapshot()['projects'][0]['agents'][0]['name'],'Analista')
if __name__=='__main__':unittest.main()
