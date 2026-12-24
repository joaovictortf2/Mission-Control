"""Static and native database tests, never launches application code or MSI service."""
import ctypes
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MSI = ROOT / 'installers' / 'msi'
SPEC = importlib.util.spec_from_file_location('msi_fixture', MSI / 'fixture.py')
fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixture)


class MsiDesignTests(unittest.TestCase):
    def test_per_user_no_executable_actions(self):
        tree = ET.parse(MSI / 'MissionControl.wxs')
        ns = {'w': 'http://wixtoolset.org/schemas/v4/wxs'}
        package = tree.find('w:Package', ns)
        self.assertEqual(package.attrib['Scope'], 'perUser')
        self.assertEqual(package.find('w:MajorUpgrade', ns).attrib['Schedule'], 'afterInstallInitialize')
        for tag in ('CustomAction','Binary','RemoveFile','RemoveFolder','ServiceInstall','ServiceControl'):
            self.assertEqual(tree.findall(f'.//w:{tag}', ns), [])
        # Somente a pasta gerada por build_msi.py; os dados nunca sao declarados.
        self.assertEqual(tree.findall('.//w:File', ns), [])
        self.assertEqual([f.attrib['Include'] for f in tree.findall('.//w:Files', ns)], [r'$(var.Stage)\**'])
        self.assertNotIn('Data', {d.attrib['Name'] for d in tree.findall('.//w:Directory', ns)})
        self.assertEqual(len(tree.findall('.//w:Shortcut', ns)), 2)
        self.assertTrue(all(v.attrib['Root']=='HKCU' for v in tree.findall('.//w:RegistryValue', ns)))

    @unittest.skipUnless(sys.platform == 'win32', 'Requires native Windows Installer database API')
    def test_fixture_database_and_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, _ = fixture.build(root / 'build')
            verify = ctypes.WinDLL('msi.dll').MsiVerifyPackageW
            verify.argtypes = [ctypes.c_wchar_p]
            verify.restype = ctypes.c_uint
            self.assertEqual(verify(str(package)), 0)
            self.assertEqual((package.parent/'fixture.txt').read_bytes(), fixture.DOCUMENT)
            export = root/'export'
            export.mkdir()
            with fixture.Database(package) as db:
                fn = db.fn('MsiDatabaseExportW', ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p)
                for table in ('File','Property','InstallExecuteSequence','Directory','Component'):
                    fn(db.handle.value, table, str(export), table+'.idt')
                for table in ('CustomAction','Binary','ServiceInstall','Registry'):
                    with self.assertRaises(OSError):
                        fn(db.handle.value, table, str(export), table+'.idt')
            files = (export/'File.idt').read_text(encoding='ascii').splitlines()[3:]
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0].split('\t')[2], 'fixture.txt')
            self.assertIn('TEST ONLY', (export/'Property.idt').read_text(encoding='ascii'))
            with self.assertRaises(FileExistsError):
                fixture.build(package.parent)


if __name__ == '__main__':
    unittest.main()
