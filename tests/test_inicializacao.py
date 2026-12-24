import pathlib,sys,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'src'))
import inicializacao

class StartupTest(unittest.TestCase):
    def test_only_the_installed_app_can_change_startup(self):
        self.assertEqual(inicializacao.status(),{'available':False,'enabled':False})
        for args in (None,{},{'enabled':'sim'},{'enabled':1},{'enabled':True,'command':'x'}):
            with self.assertRaises(ValueError):inicializacao.change(args)
        with self.assertRaisesRegex(ValueError,'instalado'):inicializacao.change({'enabled':True})
    @unittest.skipUnless(sys.platform=='win32','Registro do Windows')
    def test_round_trip_in_a_separate_key(self):
        import winreg
        key=r'Software\MissionControlTeste'
        with patch.object(inicializacao,'RUN_KEY',key),patch.object(inicializacao,'available',return_value=True):
            try:
                self.assertTrue(inicializacao.change({'enabled':True})['enabled'])
                self.assertFalse(inicializacao.change({'enabled':False})['enabled'])
                self.assertFalse(inicializacao.change({'enabled':False})['enabled'])
            finally:winreg.DeleteKey(winreg.HKEY_CURRENT_USER,key)

if __name__=='__main__':unittest.main()
