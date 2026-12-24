import io
import json
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import abrir_janela
import history_import
import server


def gpt(ident='id-a', title='Title', date=1700000000):
    return {'id': ident, 'title': title, 'update_time': date,
            'mapping': {'node': {'message': {'content': {'parts': ['TEST_TRANSCRIPT_SECRET']}}}}}


def claude(ident='id-a'):
    return {'uuid': ident, 'name': 'Claude title', 'updated_at': '2024-01-01T00:00:00Z',
            'chat_messages': [{'text': 'TEST_CLAUDE_TRANSCRIPT'}]}


def dump(value):
    return json.dumps(value).encode('utf-8')


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for filename, contents in files:
            z.writestr(filename, contents)
    return out.getvalue()


class HistoryImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p = patch.object(server, 'DB', pathlib.Path(self.temp.name) / 'private.sqlite3')
        p.start()
        self.addCleanup(p.stop)

    def test_catalog_and_privacy(self):
        raw = archive([('conversations.json', dump([gpt('id-a', 'First')])),
                       ('conversations_001.json', dump([gpt('id-a', 'Newer', 1700000001), gpt('id-b')])),
                       ('user.json', b'{"email":"TEST_ACCOUNT_SECRET"}'),
                       ('files/private.txt', b'TEST_ATTACHMENT_SECRET')])
        first = server.import_history(raw, 'chatgpt')
        self.assertEqual((first['added'], first['duplicates']), (2, 1))
        project = server.snapshot()['projects'][0]
        self.assertEqual(project['name'], 'Histórico ChatGPT')
        self.assertEqual(project['agents'], [])
        self.assertEqual(project['tasks'], [])
        self.assertEqual(project['events'], [])
        # Historical titles are not shared with another model through the MCP snapshot tool.
        self.assertEqual(server.dispatch('tools/call',{'name':'consultar_progresso'})['structuredContent']['projects'],[])
        self.assertEqual({x['title'] for x in project['conversations']}, {'Newer', 'Title'})
        self.assertTrue(all(x['history_only'] and x['discovered_only'] for x in project['conversations']))
        again = server.import_history(raw, 'chatgpt')
        self.assertEqual((again['added'], again['existing']), (0, 2))
        content = server.DB.read_bytes()
        for text in (b'TEST_TRANSCRIPT_SECRET', b'TEST_ACCOUNT_SECRET', b'TEST_ATTACHMENT_SECRET', b'id-a', b'id-b'):
            self.assertNotIn(text, content)
        with self.assertRaises(ValueError):
            server.send_coordinator_request({'project': project['id'], 'session': project['conversations'][0]['id'], 'message': 'x'})

    def test_platform_separation_and_dates(self):
        server.import_history(dump([gpt()]), 'chatgpt')
        server.import_history(dump([claude()]), 'claude')
        projects = {p['id']: p for p in server.snapshot()['projects']}
        g = projects['mc-history-chatgpt']['conversations'][0]
        c = projects['mc-history-claude']['conversations'][0]
        self.assertNotEqual(g['id'], c['id'])
        self.assertEqual(c['updated'], 1704067200)
        self.assertEqual(server.import_history(dump([gpt(title='old',date=1)]),'chatgpt')['existing'], 1)
        self.assertEqual(server.import_history(dump([gpt(title='new',date=1700000001)]),'chatgpt')['updated'], 1)
        self.assertEqual(server.snapshot()['projects'][0]['conversations'][0]['id'],g['id'])

    def test_invalid_or_unknown_export_is_atomic(self):
        broken = archive([('conversations.json', dump([gpt()])), ('conversations-1.json', b'broken')])
        for value, platform in ((broken,'chatgpt'), (dump([claude()]),'chatgpt'), (dump([gpt()]),'claude'),
                                (b'{"mapping":{}}','chatgpt'), (b'[{"id":"a","id":"b"}]','chatgpt')):
            with self.assertRaises(ValueError):server.import_history(value,platform)
            self.assertEqual(server.snapshot()['projects'],[])

    def test_zip_safety_and_limits(self):
        raw = dump([gpt()])
        for name in ('../conversations.json','/conversations.json','C:/conversations.json'):
            with self.assertRaises(ValueError):history_import.parse_export(archive([(name,raw)]),'chatgpt')
        with patch.object(history_import,'MAX_EXPANDED',len(raw)):
            with self.assertRaises(ValueError):history_import.parse_export(archive([('conversations.json',raw),('conversations1.json',raw)]),'chatgpt')
        with patch.object(history_import,'MAX_UPLOAD',1):
            with self.assertRaises(ValueError):history_import.parse_export(raw,'chatgpt')
        with patch.object(history_import,'MAX_CONVERSATIONS',1):
            with self.assertRaises(ValueError):history_import.parse_export(dump([gpt(),gpt('id-b')]),'chatgpt')
        with self.assertRaises(ValueError):history_import.parse_export(archive([('chat.html',raw)]),'chatgpt')

    def test_import_titles_are_bounded_and_not_agent_activity(self):
        result,counts=history_import.parse_export(dump([gpt(title='X\u0000\u202e'+('A'*300)),{'unsupported':1}]),'chatgpt')
        self.assertEqual(counts['ignored'],1)
        self.assertEqual(len(result[0]['title']),160)
        self.assertNotIn('\u202e',result[0]['title'])
        self.assertNotIn('\u0000',result[0]['title'])
        self.assertEqual(set(result[0]),{'session','platform','title','updated'})

    def test_http_auth_origin_and_route(self):
        http=ThreadingHTTPServer(('127.0.0.1',0),abrir_janela.Handler)
        http.token='synthetic-local-token';http.update_lock=threading.Lock();http.updating=http.preparing=False
        thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        def cleanup():
            http.shutdown();http.server_close();thread.join(timeout=3)
        self.addCleanup(cleanup)
        origin='http://127.0.0.1:'+str(http.server_port)
        def call(path='/history-import/chatgpt',token=http.token,headers=None,raw=dump([gpt()])):
            h={'Content-Type':'application/octet-stream'}
            if token:h['Authorization']='Bearer '+token
            h.update(headers or {})
            r=urllib.request.Request(origin+path,data=raw,headers=h)
            try:
                with urllib.request.urlopen(r,timeout=5) as response:return response.status,json.load(response)
            except urllib.error.HTTPError as e:return e.code,json.load(e)
        self.assertEqual(call(token=None)[0],403)
        self.assertEqual(call(token='wrong')[0],403)
        self.assertEqual(call(headers={'Origin':'https://example.invalid'})[0],403)
        self.assertEqual(call(headers={'Host':'example.invalid'})[0],403)
        self.assertEqual(call(headers={'Content-Type':'application/json'})[0],400)
        self.assertEqual(call(path='/history-import/other')[0],404)
        self.assertEqual(server.snapshot()['projects'],[])
        status,body=call()
        self.assertEqual(status,200)
        self.assertEqual(body['added'],1)
        self.assertNotIn('TEST_TRANSCRIPT_SECRET',json.dumps(body))
        self.assertEqual(call()[1]['existing'],1)
        http.updating=True
        self.assertEqual(call(raw=dump([gpt('new')]))[0],409)


if __name__=='__main__':unittest.main()
