"""Windows Installer proof of concept containing ONLY an inert test document.

This is intentionally not a Mission Control release builder. No application
code, prior installer, credentials, or custom executable actions are included.
"""
from __future__ import annotations

import argparse
import ctypes as C
from pathlib import Path
import uuid

DOCUMENT = b'Mission Control MSI test fixture. No application code.\r\n'
FILE_KEY = 'FixtureDocument'


def guid():
    return '{' + str(uuid.uuid4()).upper() + '}'


class Database:
    def __init__(self, path, create=False):
        self.api = C.WinDLL('msi.dll')
        self.handle = C.c_uint()
        self.fn('MsiOpenDatabaseW', C.c_wchar_p, C.c_void_p, C.POINTER(C.c_uint))(
            str(path), C.c_void_p(3 if create else 0), C.byref(self.handle))

    def fn(self, name, *types):
        call = getattr(self.api, name)
        call.argtypes = types
        call.restype = C.c_uint

        def checked(*args):
            rc = call(*args)
            if rc:
                raise OSError(f'{name}: Windows Installer error {rc}')
        return checked

    def close(self, handle):
        self.fn('MsiCloseHandle', C.c_uint)(handle)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close(self.handle.value)

    def table(self, folder, name, columns, types, keys, rows):
        # IDT is the Windows Installer native table interchange format.
        lines = [columns, types, [name, *keys], *rows]
        path = folder / (name + '.idt')
        path.write_bytes(('\r\n'.join('\t'.join(map(str, row)) for row in lines) + '\r\n').encode('ascii'))
        self.fn('MsiDatabaseImportW', C.c_uint, C.c_wchar_p, C.c_wchar_p)(
            self.handle.value, str(folder), path.name)

    def summary(self):
        info = C.c_uint()
        self.fn('MsiGetSummaryInformationW', C.c_uint, C.c_wchar_p, C.c_uint, C.POINTER(C.c_uint))(
            self.handle.value, None, 12, C.byref(info))
        try:
            setprop = self.fn('MsiSummaryInfoSetPropertyW', C.c_uint, C.c_uint, C.c_uint,
                              C.c_int, C.c_void_p, C.c_wchar_p)
            for pid, value in {2:'Installation Database', 3:'Mission Control MSI fixture',
                               4:'Mission Control tests', 7:'Intel;1033', 9:guid()}.items():
                setprop(info.value, pid, 30, 0, None, value)
            # MSI 5.0, uncompressed external source, no elevation required.
            for pid, value in {14:500, 15:8, 19:2}.items():
                setprop(info.value, pid, 3, value, None, None)
            self.fn('MsiSummaryInfoPersist', C.c_uint)(info.value)
        finally:
            self.close(info.value)

    def commit(self):
        self.fn('MsiDatabaseCommit', C.c_uint)(self.handle.value)


def build(folder: Path):
    """Build a disposable MSI plus one text source. Refuse to overwrite files."""
    folder.mkdir(parents=True, exist_ok=False)
    folder = folder.resolve()
    source = folder / 'fixture.txt'
    source.write_bytes(DOCUMENT)
    package = folder / 'Mission-Control-MSI-Fixture.msi'
    product = guid()
    with Database(package, create=True) as db:
        def t(n, c, ty, k, rows):
            db.table(folder, n, c.split(), ty.split(), k.split(), rows)
        t('Property','Property Value','s72 l0','Property',[
            ('ProductCode',product),('ProductName','Mission Control MSI Fixture - TEST ONLY'),
            ('ProductVersion','0.0.1'),('Manufacturer','Mission Control tests'),('ProductLanguage',1033),
            ('UpgradeCode',guid()),('ARPNOMODIFY',1),('ARPNOREPAIR',1),('ARPSYSTEMCOMPONENT',1)])
        t('Directory','Directory Directory_Parent DefaultDir','s72 S72 l255','Directory',[
            ('TARGETDIR','','SourceDir')])
        t('Component','Component ComponentId Directory_ Attributes Condition KeyPath',
          's72 S38 s72 i2 S255 S72','Component',[
            ('TestComponent',guid(),'TARGETDIR',0,'',FILE_KEY)])
        t('Feature','Feature Feature_Parent Title Description Display Level Directory_ Attributes',
          's38 S38 L64 L255 I2 i2 S72 i2','Feature',[
            ('Fixture','','Fixture','Inert text file',1,1,'TARGETDIR',0)])
        t('FeatureComponents','Feature_ Component_','s38 s72','Feature_ Component_',[
            ('Fixture','TestComponent')])
        t('File','File Component_ FileName FileSize Version Language Attributes Sequence',
          's72 s72 l255 i4 S72 S20 I2 i2','File',[
            (FILE_KEY,'TestComponent','fixture.txt',len(DOCUMENT),'','',0,1)])
        t('Media','DiskId LastSequence DiskPrompt Cabinet VolumeLabel Source','i2 i2 L64 S255 S32 S72','DiskId',[
            (1,1,'','','','')])
        actions = [('CostInitialize',800),('FileCost',900),('CostFinalize',1000),
                   ('InstallValidate',1400),('InstallInitialize',1500),('ProcessComponents',1600),
                   ('UnpublishFeatures',1800),('RemoveFiles',3500),('InstallFiles',4000),
                   ('RegisterUser',6000),('RegisterProduct',6100),('PublishFeatures',6300),
                   ('PublishProduct',6400),('InstallFinalize',6600)]
        t('InstallExecuteSequence','Action Condition Sequence','s72 S255 I2','Action',
          [(a,'',s) for a,s in actions])
        db.summary()
        db.commit()
    return package, product


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='New directory for disposable fixture')
    args = parser.parse_args()
    package, product = build(args.directory)
    print(f'MSI: {package}\nProductCode: {product}')


if __name__ == '__main__':
    main()
