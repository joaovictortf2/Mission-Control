import hashlib
import io
import json
import os
import pathlib
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import updater


def make_package(version, extra=None):
    contents={n:('release '+version+' '+n).encode() for n in updater.REQUIRED if n!=updater.INVENTORY}
    contents.update(extra or {})
    contents[updater.INVENTORY]=json.dumps({'version':version,'files':sorted([*contents,updater.INVENTORY])}).encode()
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in contents.items():z.writestr(name,data)
    data=stream.getvalue()
    return contents,data,{'schema':1,'version':version,'package':f'Mission-Control-v{version}.zip','sha256':hashlib.sha256(data).hexdigest(),'size':len(data),'files':sorted(contents)}


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)/'MissionControlClaude';self.root.mkdir()
        p=patch.dict(os.environ,{'LOCALAPPDATA':self.temp.name});p.start();self.addCleanup(p.stop)
        self.old,_,_=make_package(updater.VERSION,{'obsolete.py':b'old only'})
        for n,data in self.old.items():(self.root/n).write_bytes(data)
        self.private={'mission-control.sqlite3':b'fake database','config.json':b'personal','personal.py':b'unmanaged python','work-discovery.flag':b'1'}
        for n,data in self.private.items():(self.root/n).write_bytes(data)
        self.new,self.data,self.manifest=make_package('1.10.1',{'new_module.py':b'new managed file'})
    def stage(self):
        stage=pathlib.Path(tempfile.mkdtemp(prefix='.mc-update-',dir=self.root))
        (stage/'package.zip').write_bytes(self.data)
        updater.write_json(stage/'plan.json',{'manifest':self.manifest,'state':{'pid':123,'port':12345,'token':'x'*48}})
        updater.write_json(self.root/updater.MARKER,{'stage':stage.name,'version':'1.10.1'})
        return stage
    def verify_private(self):
        for n,data in self.private.items():self.assertEqual((self.root/n).read_bytes(),data)
    def test_version_comparison(self):
        self.assertGreater(updater.version_key('1.10.0'),updater.version_key('1.9.9'))
        for v in ['v1.10.0','1.10','1.10.0-beta','01.2.3','1.2.3/../../']:
            with self.assertRaises(ValueError):updater.version_key(v)
    def test_validate_package(self):
        self.assertEqual(updater.package_files(self.data,self.manifest),self.new)
        with self.assertRaises(ValueError):updater.package_files(self.data+b'X',self.manifest)
    def test_invalid_manifest_paths(self):
        for n in ['../evil.py','dir/main.py','C:evil.py','NUL.py','server.py:stream','mission-control.sqlite3','config.json']:
            manifest=dict(self.manifest,files=self.manifest['files']+[n])
            with self.assertRaises(ValueError):updater.validate_manifest(manifest)
    def test_reject_symlink_archive(self):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            for n,b in self.new.items():
                if n=='new_module.py':
                    info=zipfile.ZipInfo(n);info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(info,b)
                else:z.writestr(n,b)
        data=stream.getvalue();m=dict(self.manifest,sha256=hashlib.sha256(data).hexdigest(),size=len(data))
        with self.assertRaises(ValueError):updater.package_files(data,m)
    def test_in_place_and_backup(self):
        folder,meta=updater.apply_files(self.root,self.stage(),self.new)
        self.assertFalse((self.root/'obsolete.py').exists())
        self.assertEqual((self.root/'new_module.py').read_bytes(),b'new managed file')
        self.assertEqual((folder/'obsolete.py').read_bytes(),b'old only')
        for n,b in self.new.items():self.assertEqual((self.root/n).read_bytes(),b)
        self.verify_private()
        updater.restore(self.root,folder,meta)
        for n,b in self.old.items():self.assertEqual((self.root/n).read_bytes(),b)
        self.assertFalse((self.root/'new_module.py').exists());self.verify_private()
    def test_user_file_collision(self):
        (self.root/'new_module.py').write_bytes(b'local user file')
        with self.assertRaises(ValueError):updater.apply_files(self.root,self.stage(),self.new)
        self.assertEqual((self.root/'new_module.py').read_bytes(),b'local user file');self.verify_private()
    def test_write_failure_rolls_back(self):
        original=updater.atomic_write;failed=False
        def fail_once(path,data):
            nonlocal failed
            if path.name=='server.py' and not failed:failed=True;raise OSError('simulated failure')
            original(path,data)
        with patch.object(updater,'atomic_write',side_effect=fail_once):
            with self.assertRaises(OSError):updater.apply_files(self.root,self.stage(),self.new)
        for n,b in self.old.items():self.assertEqual((self.root/n).read_bytes(),b)
        self.assertFalse((self.root/'new_module.py').exists());self.verify_private()
    def test_worker_success_cleans_and_keeps_one_backup(self):
        prior=self.root/updater.BACKUP;prior.mkdir();(prior/'backup.json').write_text('{"existing":["older.py"]}');(prior/'older.py').write_text('older')
        stage=self.stage()
        with patch.object(updater,'wait_for_exit'),patch.object(updater,'start_server') as start:
            updater.worker(stage)
        start.assert_called_once();self.assertFalse(stage.exists());self.assertFalse((self.root/updater.MARKER).exists())
        self.assertFalse((prior/'older.py').exists());self.assertEqual((prior/'obsolete.py').read_bytes(),b'old only')
        self.assertEqual(updater.read_json(self.root/updater.RESULT)['state'],'success');self.verify_private()
    def test_worker_startup_failure_restores_original(self):
        stage=self.stage()
        with patch.object(updater,'wait_for_exit'),patch.object(updater,'start_server',side_effect=[RuntimeError('boot failure'),object()]) as start:
            updater.worker(stage)
        self.assertEqual(start.call_count,2)
        self.assertEqual(updater.read_json(self.root/updater.RESULT)['state'],'rolled_back');self.assertFalse(stage.exists())
        for n,b in self.old.items():self.assertEqual((self.root/n).read_bytes(),b)
        self.assertFalse((self.root/'new_module.py').exists());self.verify_private()
    def test_source_checkout_cannot_be_updated(self):
        self.assertFalse(updater.installed(pathlib.Path(self.temp.name)))
        with self.assertRaises(ValueError):updater.prepare(pathlib.Path(self.temp.name),'1.10.1',{})
    def test_auto_default_and_persist(self):
        self.assertFalse(updater.status(self.root)['automatic'])
        self.assertTrue(updater.configure({'automatic':True},self.root)['automatic'])
        self.assertTrue(updater.status(self.root)['automatic'])


if __name__=='__main__':unittest.main()
