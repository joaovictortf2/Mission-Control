import pathlib, tempfile, unittest, sqlite3, json, sys
from unittest.mock import patch
import instalar

class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=pathlib.Path(self.temp.name).resolve()
        self.old=root/'old';self.old.mkdir()
        self.new=root/'new';self.new.mkdir()
        self.config=root/'claude_desktop_config.json'
        self.original={'mcpServers':{'mission-control':{'command':'old-python','args':[str(self.old/'server.py')],'env':{'EXAMPLE':'keep'}},'other':{'command':'keep'}},'preferences':{'keep':True}}
        self.config.write_text(json.dumps(self.original),encoding='utf8')
        base=patch.object(instalar,'BASE',self.new);base.start();self.addCleanup(base.stop)
    def db(self,directory,value):
        path=directory/'mission-control.sqlite3'
        db=sqlite3.connect(path)
        db.execute('CREATE TABLE events (data TEXT)')
        if value:db.execute('INSERT INTO events VALUES (?)',(value,))
        db.commit();db.close();return path
    def value(self,path):
        db=sqlite3.connect(path)
        try:return db.execute('SELECT data FROM events').fetchone()
        finally:db.close()
    def configuration(self):return json.loads(self.config.read_text(encoding='utf8'))
    def test_refusal_no_changes(self):
        with patch('builtins.input',return_value='n'):
            self.assertFalse(instalar.desktop(str(self.config)))
        self.assertEqual(self.configuration(),self.original)
        self.assertFalse(list(self.config.parent.glob('*.bak')))
    def test_copy_and_preserve(self):
        old=self.db(self.old,'existing history');new=self.db(self.new,None)
        with patch('builtins.input',side_effect=['s','s']):
            self.assertTrue(instalar.desktop(str(self.config)))
        actual=self.configuration()
        self.assertEqual(pathlib.Path(actual['mcpServers']['mission-control']['args'][0]),self.new/'server.py')
        self.assertEqual(actual['mcpServers']['mission-control']['env'],{'EXAMPLE':'keep'})
        self.assertEqual(actual['mcpServers']['other'],self.original['mcpServers']['other'])
        self.assertEqual(actual['preferences'],self.original['preferences'])
        self.assertEqual(self.value(old),('existing history',))
        self.assertEqual(self.value(new),('existing history',))
        self.assertEqual(len(list(self.config.parent.glob('*.bak'))),1)
        self.assertEqual(len(list(self.new.glob('*.bak'))),1)
    def test_conflict_cancel(self):
        old=self.db(self.old,'old');new=self.db(self.new,'new')
        with patch('builtins.input',side_effect=['s','n']):
            self.assertFalse(instalar.desktop(str(self.config)))
        self.assertEqual(self.value(old),('old',));self.assertEqual(self.value(new),('new',))
        self.assertEqual(self.configuration(),self.original)
    def test_conflict_keep_new(self):
        old=self.db(self.old,'old');new=self.db(self.new,'new')
        with patch('builtins.input',side_effect=['s','s']):
            self.assertTrue(instalar.desktop(str(self.config)))
        self.assertEqual(self.value(old),('old',));self.assertEqual(self.value(new),('new',))
    def test_same_path_different_python(self):
        self.original['mcpServers']['mission-control']['args']=[str(self.new/'server.py')]
        self.config.write_text(json.dumps(self.original),encoding='utf8')
        db=self.db(self.new,'data')
        with patch('builtins.input',return_value='s') as ask:
            self.assertTrue(instalar.desktop(str(self.config)))
            self.assertEqual(ask.call_count,1)
        self.assertEqual(self.value(db),('data',))
    def test_idempotent(self):
        self.original['mcpServers']['mission-control'].update(command=sys.executable,args=[str(self.new/'server.py')])
        self.config.write_text(json.dumps(self.original),encoding='utf8')
        with patch('builtins.input') as ask:
            self.assertTrue(instalar.desktop(str(self.config)))
            ask.assert_not_called()
        self.assertEqual(self.configuration(),self.original)
    def test_unknown_entry(self):
        self.original['mcpServers']['mission-control']['args']=['unknown.js']
        self.config.write_text(json.dumps(self.original),encoding='utf8')
        with self.assertRaises(ValueError):instalar.desktop(str(self.config))
        self.assertEqual(self.configuration(),self.original)
if __name__=='__main__':unittest.main()
