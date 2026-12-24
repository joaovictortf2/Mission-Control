"""Confere o conteudo do pacote MSI com as origens oficiais. Nao executa o aplicativo."""
import hashlib, subprocess, sys, sysconfig
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader
root=Path(sys.argv[1]);stage=root/'dist/msi/stage/MissionControl'
src={p.stem for p in (root/'src').glob('*.py')}
for exe in ('MissionControl.exe','MissionControlMCP.exe'):
    a=CArchiveReader(str(stage/exe));pyz=a.open_embedded_archive('PYZ.pyz' if 'PYZ.pyz' in a.toc else 'PYZ-00.pyz')
    std=set(sys.stdlib_module_names)
    other=sorted(n for n in pyz.toc if n.split('.')[0] not in std and n.split('.')[0] not in src)
    print(exe,'modulos',len(pyz.toc),'| do projeto',sorted(n for n in pyz.toc if n in src),'| fora do Python e do projeto',other)
    print('   scripts',[n for n,v in a.toc.items() if v[4]=='s'])
    for n in pyz.toc:
        if n in src:
            code=pyz.extract(n);want=compile((root/'src'/(n+'.py')).read_bytes(),code.co_filename,'exec',dont_inherit=True)
            print('   ',n,'igual ao codigo' if code.co_code==want.co_code and code.co_names==want.co_names else 'DIFERENTE')
base=Path(sys.base_prefix);known={}
for p in base.rglob('*'):
    if p.is_file():known.setdefault(hashlib.sha256(p.read_bytes()).hexdigest(),p)
unknown=[p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() not in known]
print('arquivos',sum(p.is_file() for p in stage.rglob('*')),'| nao vieram identicos do Python oficial:',unknown)
