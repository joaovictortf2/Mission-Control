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
    def test_dismiss_reply(self):
        import sqlite3
        c=sqlite3.connect(server.DB)
        try:
            c.execute('CREATE TABLE coordinator_requests (project TEXT, session TEXT, request_id TEXT, message TEXT, created REAL, response TEXT, replied REAL, PRIMARY KEY(project,session,request_id))')
        finally:c.close()
        for session in ['a','b']:
            server.record({'project':'demo','session':session,'agent':'coord','name':'Coordenador','status':'idle'})
        a=server.send_coordinator_request({'project':'demo','session':'a','message':'Pergunta'})['request_id']
        b=server.send_coordinator_request({'project':'demo','session':'b','message':'Outra pergunta'})['request_id']
        args={'project':'demo','session':'a','request_id':a}
        with self.assertRaises(ValueError):server.dismiss_coordinator_reply(args)
        server.reply_coordinator_request(dict(args,response='Resposta preservada'))
        with self.assertRaises(ValueError):server.dismiss_coordinator_reply(dict(args,session='b'))
        self.assertTrue(server.dismiss_coordinator_reply(args)['ok'])
        self.assertTrue(server.dismiss_coordinator_reply(args)['ok'])
        self.assertEqual([r['request_id'] for r in server.snapshot()['projects'][0]['requests']],[b])
        self.assertEqual(server.get_coordinator_requests({'project':'demo','session':'a'})['requests'][0]['response'],'Resposta preservada')
    def test_auto_open_detection(self):
        import abrir_janela
        from unittest.mock import patch
        self.assertTrue(abrir_janela.should_open(set(),{12,13}))
        self.assertFalse(abrir_janela.should_open({12},{12,13}))
        self.assertTrue(abrir_janela.should_open({12,13},{14,15}))
        self.assertFalse(abrir_janela.should_open({12},set()))
        with patch.object(abrir_janela,'load_state',return_value={'dashboard_active':True}),patch.object(abrir_janela,'open_app') as open_app:
            abrir_janela.launch(automatic=True)
            open_app.assert_not_called()
if __name__=='__main__':unittest.main()
