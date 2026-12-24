from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import legacy_migration as m


class LegacyMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.old=self.base/'MissionControlClaude';self.old.mkdir()
        self.data=self.base/'MissionControl'/'Data'
        self.source=self.old/m.DB_NAME
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY, ts REAL, data TEXT)')
            db.execute("INSERT INTO events VALUES(1,1,'synthetic project')")
            db.execute('CREATE TABLE questions(project TEXT, session TEXT, question_id TEXT, response TEXT)')
            db.execute("INSERT INTO questions VALUES('p','s','q','synthetic answer')")
            db.commit()

    def test_preserve_original_and_independent_backup(self):
        original=self.source.read_bytes()
        (self.old/'cloud-connection.json').write_text('fake credential sentinel')
        (self.old/'auto-open.flag').write_text('test')
        (self.old/'old-executable.bat').write_text('inert test text')
        self.assertTrue(m.offer_needed(self.base,self.data))
        result=m.migrate(self.base,self.data,confirmed=True)
        self.assertEqual(result['tables'],{'events':1,'questions':1})
        self.assertEqual(self.source.read_bytes(),original)
        self.assertEqual({p.name for p in self.data.iterdir()},{m.DB_NAME,m.BACKUP_NAME})
        with closing(sqlite3.connect(self.data/m.DB_NAME)) as new:
            self.assertEqual(new.execute('SELECT data FROM events').fetchone()[0],'synthetic project')
            new.execute("UPDATE events SET data='changed in new copy'");new.commit()
        with closing(sqlite3.connect(self.data/m.BACKUP_NAME)) as backup:
            self.assertEqual(backup.execute('SELECT data FROM events').fetchone()[0],'synthetic project')
        self.assertEqual(self.source.read_bytes(),original)
        self.assertFalse(m.offer_needed(self.base,self.data))
        with self.assertRaises(FileExistsError):m.migrate(self.base,self.data,confirmed=True)

    def test_confirmation_no_changes(self):
        with self.assertRaises(ValueError):m.migrate(self.base,self.data)
        self.assertFalse(self.data.exists())
        with self.assertRaises(ValueError):m.start_empty(self.base,self.data)
        self.assertFalse(self.data.exists())

    def test_existing_target_never_overwritten(self):
        self.data.mkdir(parents=True)
        target=self.data/m.DB_NAME;target.write_bytes(b'destination sentinel')
        with self.assertRaises(FileExistsError):m.migrate(self.base,self.data,confirmed=True)
        self.assertEqual(target.read_bytes(),b'destination sentinel')
        self.assertFalse((self.data/m.BACKUP_NAME).exists())

    def test_legacy_running_marker_blocks(self):
        (self.old/'window-state.json').write_text('{}')
        with self.assertRaises(ValueError):m.migrate(self.base,self.data,confirmed=True)
        self.assertFalse(self.data.exists())

    def test_unknown_schema_rejected_without_target(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('CREATE TABLE unrelated(data TEXT)');db.commit()
        with self.assertRaises(ValueError):m.migrate(self.base,self.data,confirmed=True)
        self.assertFalse((self.data/m.DB_NAME).exists())
        self.assertFalse((self.data/m.BACKUP_NAME).exists())

    def test_corrupt_database_rejected(self):
        self.source.write_bytes(b'not a database')
        with self.assertRaises(sqlite3.Error):m.migrate(self.base,self.data,confirmed=True)
        self.assertFalse((self.data/m.DB_NAME).exists())

    def test_committed_wal_data_included(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute("INSERT INTO events VALUES(2,2,'committed WAL row')");db.commit()
            result=m.migrate(self.base,self.data,confirmed=True)
            self.assertEqual(result['tables']['events'],2)
            with closing(sqlite3.connect(self.data/m.DB_NAME)) as target:
                self.assertEqual(target.execute('SELECT data FROM events WHERE id=2').fetchone()[0],'committed WAL row')

    def test_destination_race_never_overwrites(self):
        real_publish=m.publish_exclusive
        def race(src,dst):
            if Path(dst).name==m.DB_NAME:Path(dst).write_bytes(b'concurrent destination')
            return real_publish(src,dst)
        with patch.object(m,'publish_exclusive',side_effect=race):
            with self.assertRaises(FileExistsError):m.migrate(self.base,self.data,confirmed=True)
        self.assertEqual((self.data/m.DB_NAME).read_bytes(),b'concurrent destination')
        self.assertTrue((self.data/m.BACKUP_NAME).is_file())

    def test_explicit_new_database_reservation(self):
        original=self.source.read_bytes()
        m.start_empty(self.base,self.data,confirmed=True)
        self.assertEqual((self.data/m.DB_NAME).stat().st_size,0)
        self.assertEqual(self.source.read_bytes(),original)
        self.assertFalse(m.offer_needed(self.base,self.data))
        with self.assertRaises(FileExistsError):m.start_empty(self.base,self.data,confirmed=True)

    def test_active_commands_do_not_replay_but_backup_preserves_state(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('CREATE TABLE task_dispatches(id TEXT,state TEXT,detail TEXT,updated REAL)')
            db.execute("INSERT INTO task_dispatches VALUES('dispatch','queued','old command',1)")
            db.execute('CREATE TABLE workspace_turns(id TEXT,state TEXT,reply TEXT)')
            db.execute("INSERT INTO workspace_turns VALUES('turn','running','partial reply')")
            db.commit()
        m.migrate(self.base,self.data,confirmed=True)
        with closing(sqlite3.connect(self.data/m.DB_NAME)) as target:
            self.assertEqual(target.execute('SELECT state FROM task_dispatches').fetchone()[0],'blocked')
            self.assertEqual(target.execute('SELECT state,reply FROM workspace_turns').fetchone(),('unknown','partial reply'))
        with closing(sqlite3.connect(self.data/m.BACKUP_NAME)) as backup:
            self.assertEqual(backup.execute('SELECT state FROM task_dispatches').fetchone()[0],'queued')
            self.assertEqual(backup.execute('SELECT state FROM workspace_turns').fetchone()[0],'running')


if __name__=='__main__':unittest.main()
