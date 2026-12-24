"""Check that the desktop installer contains the cloud client, not the cloud service or secrets."""
import importlib.util
import json
import pathlib
import unittest
import zipfile
import io

ROOT=pathlib.Path(__file__).resolve().parents[1]

class CloudPackaging(unittest.TestCase):
    def test_preview_payload_is_desktop_only(self):
        spec=importlib.util.spec_from_file_location('build_installer',ROOT/'installers/build_installer.py')
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        raw,names=module.payload_for('2.0.0')
        with zipfile.ZipFile(io.BytesIO(raw)) as package:
            self.assertIn('cloud_sync.py',names)
            self.assertIn('history_import.py',names)
            self.assertEqual(package.read('cloud_sync.py'),(ROOT/'src/cloud_sync.py').read_bytes().replace(b'\r\n',b'\n'))
            self.assertEqual(set(names),set(package.namelist()))
            self.assertNotIn('relay.py',names)
            self.assertNotIn('cloud-connection.json',names)
            self.assertNotIn('mission-control.sqlite3',names)
            self.assertEqual(json.loads(package.read('mc-installed-files.json'))['version'],'2.0.0')

if __name__=='__main__':unittest.main()
