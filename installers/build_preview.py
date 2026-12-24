"""Build a self-contained, immutable Windows preview without touching stable updates."""
import base64
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'installers' / 'previews'
VERSION = '2.0.0'
FOLDER = 'MissionControlPreview-2.0.0'
BAT = 'Instalar-Mission-Control-Preview-2.0.0.bat'
ZIP = 'Mission-Control-Preview-2.0.0.zip'
FILES = ('abrir_janela.py','branding.py','cloud_sync.py','dashboard.html','discovery.py',
         'history_import.py','integracoes.py','instalar.py','server.py','setup_preview.py','updater.py','mission-control.ico',
         'mission-control-icon.png')

LAUNCHER = r"""@echo off
setlocal DisableDelayedExpansion
title Mission Control Preview 2.0
if not exist "%~dp0abrir_janela.py" (
  echo Previa nao encontrada. Execute o instalador da previa.
  pause
  exit /b 1
)
py -3 -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0abrir_janela.py"
  exit /b
)
python -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 ou superior nao encontrado.
  pause
  exit /b 1
)
python "%~dp0abrir_janela.py"
exit /b %ERRORLEVEL%
"""

HEADER = r"""@echo off
setlocal DisableDelayedExpansion
title Mission Control Preview 2.0 - Instalacao isolada
set "MC_SELF=%~f0"
set "MC_MODE=install"
if /I "%~1"=="/verificar" set "MC_MODE=verify"
if /I "%~1"=="/extrair" set "MC_MODE=extract"
set "MC_PY="
py -3 -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "MC_PY=py -3"
if defined MC_PY goto :ready
python -c "import sys;sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
if not errorlevel 1 set "MC_PY=python"
if defined MC_PY goto :ready
echo Python 3.10 ou superior nao encontrado.
if "%MC_MODE%"=="install" pause
exit /b 1
:ready
if not "%MC_MODE%"=="install" goto :run
echo MISSION CONTROL PREVIEW 2.0 - INSTALACAO ISOLADA
echo Pasta: "%LOCALAPPDATA%\MissionControlPreview-2.0.0"
echo Nao altera a instalacao estavel, atalhos existentes, hooks ou banco local.
echo Nao atualiza automaticamente nem instala dependencias.
echo Se ja instalou a previa, abra pelo atalho Preview 2.0.
choice /C SN /N /M "Extrair a previa? [S/N] "
if errorlevel 2 exit /b 0
:run
%MC_PY% -c "{PYTHON}"
set "MC_EXIT=%ERRORLEVEL%"
if "%MC_MODE%"=="install" pause
exit /b %MC_EXIT%

:MC_PAYLOAD
"""


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name);info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,data)
    return buffer.getvalue()


def replace_once(data, old, new):
    if data.count(old)!=1:
        raise ValueError('Preview marker missing or ambiguous')
    return data.replace(old,new)


def payload():
    contents={}
    for name in FILES:
        data=(ROOT/'src'/name).read_bytes()
        if not name.endswith(('.png','.ico')):data=data.replace(b'\r\n',b'\n')
        contents[name]=data
    contents['branding.py']=replace_once(contents['branding.py'],b'PREVIEW = False',b'PREVIEW = True')
    contents['dashboard.html']=replace_once(contents['dashboard.html'],b'const PREVIEW_INSTALL=false;',b'const PREVIEW_INSTALL=true;')
    contents['Abrir-Mission-Control-Preview.bat']=LAUNCHER.replace('\n','\r\n').encode('ascii')
    contents['README.md']=(ROOT/'docs'/'PREVIEW.md').read_bytes()
    contents['LICENSE']=(ROOT/'LICENSE').read_bytes()
    contents['mc-installed-files.json']=json.dumps({'version':VERSION,'channel':'isolated-preview',
        'files':sorted([*contents,'mc-installed-files.json'])},sort_keys=True).encode('utf-8')
    return make_zip(contents),sorted(contents)


def build(out=OUT):
    data,names=payload()
    # Flat allowlist and hash validated before any disk write; refuse existing destination.
    code=(
        "import os,sys,pathlib,base64,hashlib,zipfile,io,subprocess; "
        "raw=pathlib.Path(os.environ['MC_SELF']).read_bytes(); "
        "_,marker,encoded=raw.replace(b'\\r\\n',b'\\n').partition(b'\\n:MC_PAYLOAD\\n'); "
        "marker or sys.exit('Pacote integrado ausente. Baixe novamente.'); "
        "data=base64.b64decode(b''.join(encoded.split()),validate=True); "
        f"hashlib.sha256(data).hexdigest()=='{hashlib.sha256(data).hexdigest()}' or sys.exit('Pacote corrompido.'); "
        "archive=zipfile.ZipFile(io.BytesIO(data)); "
        f"(sorted(archive.namelist())=={names!r} and archive.testzip() is None) or sys.exit('Conteudo invalido.'); "
        "mode=os.environ['MC_MODE']; "
        "print('Pacote Preview verificado com sucesso.'); "
        "sys.exit(0) if mode=='verify' else None; "
        f"dest=pathlib.Path(os.environ['LOCALAPPDATA'])/'{FOLDER}'; "
        "not os.path.lexists(dest) or sys.exit('A previa ja existe. Abra o atalho Preview 2.0. Nenhum arquivo foi alterado.'); "
        "dest.mkdir(parents=True,exist_ok=False); "
        "[(dest/name).write_bytes(archive.read(name)) for name in archive.namelist()]; "
        "print('Previa extraida em '+str(dest)); "
        "sys.exit(0 if mode=='extract' else subprocess.call([sys.executable,str(dest/'setup_preview.py')],cwd=dest))")
    header=HEADER.replace('{PYTHON}',code).encode('ascii')
    bat=(header+base64.encodebytes(data)).replace(b'\n',b'\r\n')
    archive=make_zip({BAT:bat,'LEIA-ME-PREVIEW.md':(ROOT/'docs'/'PREVIEW.md').read_bytes()})
    out.mkdir(parents=True,exist_ok=True)
    for name,contents in ((BAT,bat),(ZIP,archive)):
        path=out/name
        if path.exists() and path.read_bytes()!=contents:
            raise FileExistsError(f'Preview artifact already exists: {path}')
        if not path.exists():path.write_bytes(contents)
    return out/ZIP


if __name__=='__main__':
    print(build())
