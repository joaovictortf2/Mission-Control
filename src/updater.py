"""In-place updates from the public Mission Control repository (no shell execution)."""
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import branding

VERSION='1.10.2'
ROOT=pathlib.Path(__file__).resolve().parent
ORIGIN='https://raw.githubusercontent.com/joaovictortf2/Mission-Control/refs/heads/main/updates/'
RELEASES='https://github.com/joaovictortf2/Mission-Control/releases/tag/v'
MSI_MANIFEST='msi.json'
INVENTORY='mc-installed-files.json'
SETTINGS='update-settings.json'
RESULT='update-result.json'
MARKER='update-in-progress.json'
BACKUP='update-backup'
MAX_PACKAGE=32*1024*1024
MAX_UNPACKED=64*1024*1024
REQUIRED={'abrir_janela.py','server.py','discovery.py','updater.py','branding.py','dashboard.html','instalar.py','setup_interativo.py','Abrir-Mission-Control.bat','README.md','LICENSE',INVENTORY}


def version_key(value):
    if not isinstance(value,str) or not re.fullmatch(r'(?:0|[1-9]\d{0,4})\.(?:0|[1-9]\d{0,4})\.(?:0|[1-9]\d{0,4})',value):raise ValueError('Versão inválida.')
    return tuple(map(int,value.split('.')))


def valid_name(name):
    return isinstance(name,str) and (name in ('LICENSE',INVENTORY) or bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(?:py|html|bat|md|ico|png)',name))) and name.split('.')[0].upper() not in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}


def names(values):
    if not isinstance(values,list) or not 1<=len(values)<=100 or not all(valid_name(v) for v in values) or len({v.casefold() for v in values})!=len(values):raise ValueError('Lista de arquivos gerenciados inválida.')
    return set(values)


def validate_manifest(m):
    if not isinstance(m,dict) or m.get('schema')!=1:raise ValueError('Formato de atualização incompatível.')
    v=m.get('version');version_key(v)
    if m.get('package')!=f'Mission-Control-v{v}.zip' or not isinstance(m.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',m['sha256']):raise ValueError('Identidade do pacote inválida.')
    if type(m.get('size')) is not int or not 1<=m['size']<=MAX_PACKAGE or not REQUIRED<=names(m.get('files')):raise ValueError('Pacote incompleto ou grande demais.')
    return m


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Redirecionamento de atualização não permitido.')


def fetch(filename,limit):
    if filename not in ('latest.json',MSI_MANIFEST) and not re.fullmatch(r'Mission-Control-v\d{1,5}\.\d{1,5}\.\d{1,5}\.zip',filename):raise ValueError('Arquivo de atualização inválido.')
    url=ORIGIN+filename
    req=urllib.request.Request(url,headers={'User-Agent':f'MissionControl/{VERSION}','Cache-Control':'no-cache'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as response:
        if response.geturl()!=url:raise ValueError('Origem de atualização inválida.')
        contents=response.read(limit+1)
    if len(contents)>limit:raise ValueError('Download maior que o limite.')
    return contents


def get_manifest():
    try:return validate_manifest(json.loads(fetch('latest.json',32768)))
    except (OSError,urllib.error.URLError,ValueError) as e:raise ValueError('Não foi possível verificar a atualização no GitHub ou o pacote é incompatível.') from e


def read_json(path,default=None):
    try:return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return default


def atomic_write(path,contents):
    fd,tmp=tempfile.mkstemp(prefix='.mc-write-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(contents);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def write_json(path,value):atomic_write(path,json.dumps(value,ensure_ascii=False,sort_keys=True).encode('utf-8'))


def installed(root=ROOT):
    if branding.MSI_MANAGED:return False
    base=os.environ.get('LOCALAPPDATA')
    return bool(base and root.resolve()==(pathlib.Path(base)/'MissionControlClaude').resolve() and (root/INVENTORY).is_file() and not reparse(root))


def reparse(path):
    try:return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400))
    except FileNotFoundError:return False


def safe_child(root,path):
    if path.parent.resolve()!=root.resolve() or reparse(path) or path.resolve().parent!=root.resolve():raise ValueError('Caminho de atualização não permitido.')
    return path


def clean_directory(root,path):
    """Delete only a known, flat/contained updater directory, never a junction."""
    safe_child(root,path)
    if not path.name.startswith('.mc-update-') and path.name!=BACKUP:raise ValueError('Pasta de limpeza inválida.')
    if not path.exists():return
    if not path.is_dir():raise ValueError('Pasta de limpeza inválida.')
    if path.name==BACKUP:
        info=read_json(path/'backup.json')
        if not isinstance(info,dict) or {x.name for x in path.iterdir()}!=names(info.get('existing'))|{'backup.json'}:
            raise ValueError('O backup contém arquivos não reconhecidos; limpeza cancelada.')
    for child in path.rglob('*'):
        if reparse(child) or not child.resolve().is_relative_to(path.resolve()):raise ValueError('Ligação encontrada em pasta de atualização; limpeza cancelada.')
    shutil.rmtree(path)


def inventory(root):
    info=read_json(safe_child(root,root/INVENTORY));
    if not isinstance(info,dict):raise ValueError('Inventário de instalação ausente. Reinstale usando o BAT atual.')
    version_key(info.get('version'))
    items=names(info.get('files'))
    if INVENTORY not in items:raise ValueError('Inventário de instalação inválido.')
    return info,items


def package_files(data,m):
    validate_manifest(m)
    if len(data)!=m['size'] or hashlib.sha256(data).hexdigest()!=m['sha256']:raise ValueError('A integridade do pacote não confere.')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist();expected=names(m['files'])
        if len(infos)!=len(expected) or {i.filename for i in infos}!=expected:raise ValueError('Conteúdo inesperado no pacote.')
        if sum(i.file_size for i in infos)>MAX_UNPACKED or any(i.is_dir() or stat.S_ISLNK(i.external_attr>>16) for i in infos):raise ValueError('Arquivo compactado inseguro.')
        files={i.filename:z.read(i) for i in infos}
    record=json.loads(files[INVENTORY])
    if record.get('version')!=m['version'] or names(record.get('files'))!=expected:raise ValueError('Inventário do pacote não corresponde à versão.')
    return files


def status(root=ROOT):
    if branding.MSI_MANAGED:return {'current':branding.VERSION,'automatic':False,'installed':False,'managed':'msi','last_result':{}}
    settings=read_json(root/SETTINGS,{}) or {};result=read_json(root/RESULT,{}) or {}
    return {'current':VERSION,'automatic':settings.get('automatic') is True,'installed':installed(root),'last_result':result}


def check(root=ROOT):
    if branding.MSI_MANAGED:return check_msi()
    info=status(root);m=get_manifest()
    return dict(info,latest=m['version'],available=version_key(m['version'])>version_key(VERSION))


def check_msi():
    """Only tells that a newer MSI exists. Nothing is downloaded or executed here:
    the user gets it from the project's release page and Windows Installer replaces it."""
    try:
        manifest=json.loads(fetch(MSI_MANIFEST,4096))
        if not isinstance(manifest,dict) or manifest.get('schema')!=1:raise ValueError('Formato incompativel.')
        latest=manifest.get('version');version_key(latest)
    except urllib.error.HTTPError as e:
        if e.code!=404:raise ValueError('Não foi possível verificar a versão no GitHub.') from e
        latest=branding.VERSION  # No MSI release announced yet.
    except (OSError,ValueError) as e:raise ValueError('Não foi possível verificar a versão no GitHub.') from e
    available=version_key(latest)>version_key(branding.VERSION)
    return dict(status(),latest=latest,available=available,url=RELEASES+latest if available else '')


def configure(args,root=ROOT):
    if not installed(root) or type(args.get('automatic')) is not bool:raise ValueError('Configuração de atualização inválida.')
    write_json(safe_child(root,root/SETTINGS),{'automatic':args['automatic']})
    return status(root)


def prepare(root,expected,state):
    if not installed(root):raise ValueError('O atualizador funciona somente na instalação do Windows feita pelo BAT.')
    if (root/MARKER).exists():raise ValueError('Já existe uma atualização em andamento ou pendente de recuperação.')
    m=get_manifest()
    if m['version']!=expected or version_key(expected)<=version_key(VERSION):raise ValueError('A versão mudou ou já está instalada. Verifique novamente.')
    data=fetch(m['package'],m['size']);package_files(data,m)
    stage=pathlib.Path(tempfile.mkdtemp(prefix='.mc-update-',dir=root))
    try:
        safe_child(root,stage)
        (stage/'package.zip').write_bytes(data)
        shutil.copyfile(root/'updater.py',stage/'worker.py')
        write_json(stage/'plan.json',{'manifest':m,'state':state})
        write_json(root/MARKER,{'stage':stage.name,'version':expected})
        write_json(root/RESULT,{'state':'installing','version':expected})
        subprocess.Popen([sys.executable,str(stage/'worker.py'),'--apply'],cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return {'ok':True,'version':expected}
    except Exception:
        (root/MARKER).unlink(missing_ok=True);clean_directory(root,stage);raise


def backup_files(root,stage,files):
    info,old=inventory(root);new=set(files)
    # A new program filename must not overwrite an unrelated local file.
    for n in old|new:
        p=safe_child(root,root/n)
        if p.exists() and (not p.is_file() or n not in old):raise ValueError('Conflito com arquivo local não gerenciado: '+n)
    previous=root/BACKUP
    if previous.exists():
        safe_child(root,previous)
        if not (previous/'backup.json').is_file():raise ValueError('Pasta de backup não reconhecida; atualização cancelada.')
    folder=stage/'backup';folder.mkdir()
    existing=[]
    for n in sorted(old):
        p=root/n
        if p.is_file():shutil.copyfile(p,folder/n);existing.append(n)
    meta={'version':info['version'],'old':sorted(old),'new':sorted(new),'existing':existing}
    write_json(folder/'backup.json',meta)
    return folder,meta


def restore(root,folder,meta):
    old=names(meta['old']);new=names(meta['new']);existing=names(meta['existing'])
    if not existing<=old:raise ValueError('Backup inválido.')
    for n in existing:atomic_write(safe_child(root,root/n),(folder/n).read_bytes())
    for n in (old|new)-existing:
        p=safe_child(root,root/n)
        if p.is_file():p.unlink()


def replace_files(root,files,meta):
    for n in sorted(files):atomic_write(safe_child(root,root/n),files[n])
    for n in names(meta['old'])-set(files):
        p=safe_child(root,root/n)
        if p.is_file():p.unlink()


def apply_files(root,stage,files):
    folder,meta=backup_files(root,stage,files)
    try:
        replace_files(root,files,meta)
    except Exception:
        restore(root,folder,meta);raise
    return folder,meta


def wait_for_exit(pid):
    if sys.platform=='win32':
        import ctypes
        kernel=ctypes.windll.kernel32
        kernel.OpenProcess.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_uint32];kernel.OpenProcess.restype=ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32];kernel.WaitForSingleObject.restype=ctypes.c_uint32
        kernel.CloseHandle.argtypes=[ctypes.c_void_p]
        handle=kernel.OpenProcess(0x00100000,False,pid)
        if not handle:
            if kernel.GetLastError()==87:return
            raise OSError('Não foi possível esperar o processo anterior.')
        try:
            if kernel.WaitForSingleObject(handle,45000)!=0:raise TimeoutError('O Mission Control anterior ainda está aberto.')
        finally:kernel.CloseHandle(handle)
    else:
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            try:os.kill(pid,0)
            except ProcessLookupError:return
            time.sleep(.2)
        raise TimeoutError('Processo anterior ainda aberto.')


def start_server(root,state,version):
    write_json(root/'window-state.json',state)
    proc=subprocess.Popen([sys.executable,str(root/'abrir_janela.py'),'--serve-resume'],cwd=root,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    deadline=time.monotonic()+25
    try:
        while time.monotonic()<deadline and proc.poll() is None:
            try:
                req=urllib.request.Request(f"http://127.0.0.1:{state['port']}/health",headers={'Authorization':'Bearer '+state['token']})
                with urllib.request.urlopen(req,timeout=.7) as response:
                    value=json.load(response)
                if value.get('ok') and value.get('version')==version:return proc
            except (OSError,ValueError):pass
            time.sleep(.3)
        raise RuntimeError('O servidor atualizado não iniciou.')
    except Exception:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
        raise


def worker(stage):
    root=stage.parent;safe_child(root,stage)
    if not installed(root) or not stage.name.startswith('.mc-update-'):raise ValueError('Instalação inválida.')
    plan=read_json(stage/'plan.json');m=validate_manifest(plan['manifest']);state=plan['state'];folder=None;meta=None;committed=False;safe_cleanup=False;exited=False
    try:
        files=package_files((stage/'package.zip').read_bytes(),m)
        wait_for_exit(state['pid']);exited=True
        folder,meta=backup_files(root,stage,files)
        replace_files(root,files,meta)
        start_server(root,state,m['version'])
        committed=True
        # Keep only the last verified backup. Never delete anything outside it.
        previous=root/BACKUP
        if previous.exists():clean_directory(root,previous)
        os.replace(folder,previous)
        write_json(root/RESULT,{'state':'success','version':m['version']});safe_cleanup=True
    except Exception:
        if committed:
            write_json(root/RESULT,{'state':'success_cleanup_pending','version':m['version']})
        else:
            try:
                if folder is not None:restore(root,folder,meta)
                if exited:start_server(root,state,VERSION)
                write_json(root/RESULT,{'state':'rolled_back','version':VERSION});safe_cleanup=True
            except Exception:
                write_json(root/RESULT,{'state':'recovery_needed','version':VERSION,'stage':stage.name})
    finally:
        if safe_cleanup:
            try:
                clean_directory(root,stage);(root/MARKER).unlink(missing_ok=True)
            except (OSError,ValueError):
                write_json(root/RESULT,{'state':'success_cleanup_pending' if committed else 'recovery_needed','version':m['version'] if committed else VERSION})


if __name__=='__main__' and '--apply' in sys.argv:
    worker(pathlib.Path(__file__).resolve().parent)
