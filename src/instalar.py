"""Instala manualmente, com backup, sem apagar configurações existentes."""
import argparse, json, pathlib, os, sys, datetime, shutil, subprocess, sqlite3, tempfile, shlex
from contextlib import closing
BASE=pathlib.Path(__file__).resolve().parent
EVENTS=['SessionStart','SessionEnd','UserPromptSubmit','SubagentStart','SubagentStop','PreToolUse','PostToolUse','PostToolUseFailure','Stop','StopFailure','PermissionRequest','PermissionDenied','TeammateIdle','TaskCreated','TaskCompleted']
def read(path):
    if not path.exists(): return {}
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict): raise ValueError('Configuração não é um objeto JSON.')
    return data
def backup(path):
    target=path.with_name(path.name+'.'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bak')
    shutil.copy2(path,target); print('Backup:',target)
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():backup(path)
    temp=path.with_name(path.name+'.mission-control.tmp')
    temp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    os.replace(temp,path);print('Configurado:',path)
def desktop_candidates():
    if sys.platform=='win32':
        local=pathlib.Path(os.environ['LOCALAPPDATA'])
        roots=[pathlib.Path(os.environ['APPDATA'])/'Claude', local/'Claude-3p']
        for pattern in ('Claude_*','AnthropicPBC.Claude_*'):
            roots.extend(x/'LocalCache'/'Roaming'/'Claude' for x in (local/'Packages').glob(pattern))
            roots.extend((local/'Claude-Data').glob(pattern))
        return [root/'claude_desktop_config.json' for root in roots if root.is_dir()]
    if sys.platform=='darwin':
        return [pathlib.Path.home()/'Library/Application Support/Claude'/'claude_desktop_config.json']
    return []
def locate(explicit=None):
    if explicit:
        path=pathlib.Path(explicit).expanduser().resolve()
        if path.name.lower()!='claude_desktop_config.json' or not path.parent.is_dir():
            raise ValueError('Informe o caminho completo do arquivo claude_desktop_config.json em uma pasta existente.')
        return path
    candidates=desktop_candidates()
    existing=[p for p in candidates if p.is_file()]
    if len(existing)==1:return existing[0]
    if not existing and len(candidates)==1:return candidates[0]
    if not candidates:raise ValueError('Nenhuma pasta de configuracao do Claude encontrada. Abra o Claude Desktop instalado, acesse Configuracoes > Desenvolvedor > Editar configuracao e depois tente novamente. Se estiver usando somente o navegador, a integracao local exige o aplicativo instalado.')
    print('Mais de uma pasta possivel:')
    for p in existing or candidates:print('  ',p)
    raise ValueError('Selecione a configuracao do aplicativo com --config "CAMINHO_COMPLETO". Nenhum arquivo foi alterado.')
def database_has_records(path):
    if not path.is_file():return False
    uri=path.resolve().as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True,timeout=5)) as db:
        names=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return any(db.execute('SELECT 1 FROM "'+name.replace('"','""')+'" LIMIT 1').fetchone() for name in names)

def migrate_database(old_script,new_script):
    old=old_script.parent/'mission-control.sqlite3'
    new=new_script.parent/'mission-control.sqlite3'
    if old.resolve()==new.resolve() or not old.is_file():return True
    if not database_has_records(old):return True
    print('Base anterior:',old)
    print('Base da central:',new)
    if database_has_records(new):
        print('As duas bases contem dados. Nao sera feita uma mesclagem automatica.')
        print('Se continuar, a central exibira a base nova; a anterior permanecera intacta no caminho acima.')
        return input('Manter a base nova e trocar somente o registro MCP? [S/N]: ').strip().lower()=='s'
    print('A base nova esta vazia. Uma copia da base anterior pode ser usada na central.')
    if input('Copiar a base anterior, mantendo o arquivo original? [S/N]: ').strip().lower()!='s':
        print('Migracao cancelada; nenhuma configuracao MCP foi alterada.')
        return False
    # Snapshot SQLite includes committed data even if the source has a WAL.
    new.parent.mkdir(parents=True,exist_ok=True)
    fd,temp_name=tempfile.mkstemp(prefix='.mc-migration-',suffix='.sqlite3',dir=new.parent)
    os.close(fd)
    temp=pathlib.Path(temp_name)
    try:
        with closing(sqlite3.connect(old.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as src, closing(sqlite3.connect(temp)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('A copia da base nao passou na verificacao.')
        if database_has_records(new) or any(pathlib.Path(str(new)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
            raise ValueError('A base nova recebeu dados ou esta aberta. Feche a central e tente novamente.')
        if new.is_file():
            backup=new.with_name(new.name+'.'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bak')
            shutil.copy2(new,backup);print('Backup da base vazia:',backup)
        os.replace(temp,new)
        print('Base anterior copiada. Original preservado:',old)
        return True
    finally:
        if temp.exists():temp.unlink()

def desktop(explicit=None):
    path=locate(explicit);config=read(path)
    script=(BASE/'server.py').resolve()
    entry={'command':sys.executable,'args':[str(script)]}
    servers=config.setdefault('mcpServers',{})
    if not isinstance(servers,dict):raise ValueError('mcpServers nao e um objeto JSON.')
    if 'mission-control' in servers:
        previous=servers['mission-control']
        if not isinstance(previous,dict):raise ValueError('Registro anterior invalido; nenhuma alteracao realizada.')
        args=previous.get('args')
        if not isinstance(args,list) or not args or not isinstance(args[0],str):
            raise ValueError('Registro anterior nao reconhecido. Revise manualmente; nenhuma alteracao realizada.')
        old_script=pathlib.Path(args[0]).expanduser()
        if not old_script.is_absolute() or old_script.name.lower()!='server.py' or args[1:] not in ([],['--platform','claude']):
            raise ValueError('Registro anterior nao reconhecido como Mission Control. Revise manualmente.')
        if previous.get('command')==entry['command'] and old_script.resolve()==script and not args[1:]:
            print('Integracao ja configurada.');return True
        print('Registro Mission Control ja existente:',old_script)
        print('Novo servidor:',script)
        print('Outros MCPs e campos adicionais serao preservados. O JSON recebera backup.')
        if input('Atualizar o registro Mission Control existente? [S/N]: ').strip().lower()!='s':
            print('Registro anterior mantido.');return False
        try:
            if not migrate_database(old_script,script):return False
        except sqlite3.Error as exc:raise ValueError('Falha ao copiar a base SQLite: '+str(exc)) from exc
        entry=dict(previous,**entry)
    servers['mission-control']=entry;write(path,config)
    return True

def codex():
    # Use the CLI instead of rewriting config.toml and losing user settings.
    executable=shutil.which('codex.exe') or shutil.which('codex.cmd') or shutil.which('codex')
    if not executable:raise ValueError('CLI Codex nao encontrado. Instale o CLI e tente novamente.')
    args=[str(BASE/'server.py'),'--platform','codex']
    # Codex emits UTF-8 JSON; Windows may use CP1252 for text-mode pipes.
    # Keep stdout/stderr as bytes and let json.loads decode the JSON encoding.
    listing=subprocess.run([executable,'mcp','list','--json'],capture_output=True,check=True,timeout=30)
    try:
        entries=json.loads(listing.stdout or b'')
    except (ValueError,TypeError) as exc:
        raise ValueError('O Codex nao retornou uma lista MCP JSON valida. Execute codex mcp list --json para diagnosticar.') from exc
    if not isinstance(entries,list):raise ValueError('Formato da lista MCP do Codex desconhecido.')
    existing=next((x for x in entries if x.get('name')=='mission-control'),None)
    if existing:
        transport=existing.get('transport',{})
        if transport.get('command')==sys.executable and transport.get('args')==args:
            print('Codex ja configurado.');return
        raise ValueError('Ja existe mission-control no Codex. Revise a entrada antes de substituir.')
    config=pathlib.Path(os.environ.get('CODEX_HOME',str(pathlib.Path.home()/'.codex')))/'config.toml'
    if config.is_file():
        backup=config.with_name(config.name+'.'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bak')
        shutil.copy2(config,backup);print('Backup:',backup)
    subprocess.run([executable,'mcp','add','mission-control','--',sys.executable,*args],check=True,timeout=30)
    print('Codex configurado. Reinicie as sessoes do Codex.')

CODEX_EVENTS=['SessionStart','SessionEnd','UserPromptSubmit','SubagentStart','SubagentStop','PreToolUse','PostToolUse','Stop','Interrupt','PermissionRequest']

def configure_auto_hooks(platform,enable=True):
    if platform not in ('codex','claude'):raise ValueError('Plataforma invalida')
    if platform=='codex':
        path=pathlib.Path(os.environ.get('CODEX_HOME',str(pathlib.Path.home()/'.codex')))/'hooks.json'
        events=CODEX_EVENTS
        args=[str(BASE/'server.py'),'--hook','--platform','codex','--auto-context']
        handler={'type':'command','command':shlex.join([pathlib.Path(sys.executable).as_posix(),pathlib.Path(args[0]).as_posix(),*args[1:]]),'timeout':3,'statusMessage':'Mission Control (monitoramento local)'}
        if sys.platform=='win32':
            quote=lambda x:"'"+str(x).replace("'","''")+"'"
            handler['commandWindows']='& '+ ' '.join(quote(x) for x in [sys.executable,*args])
    else:
        path=pathlib.Path(os.environ.get('CLAUDE_CONFIG_DIR',str(pathlib.Path.home()/'.claude')))/'settings.json'
        events=EVENTS
        args=[str(BASE/'server.py'),'--hook','--platform','claude','--auto-context']
        handler={'type':'command','command':sys.executable,'args':args,'timeout':5}
    config=read(path)
    hooks=config.setdefault('hooks',{})
    if not isinstance(hooks,dict):raise ValueError('hooks deve ser um objeto JSON.')
    changed=False
    # Remove only handlers installed by this feature for this exact installation.
    def owned(h):
        if not isinstance(h,dict):return False
        if platform=='codex':
            return h.get('statusMessage')=='Mission Control (monitoramento local)' and '--auto-context' in h.get('command','') and pathlib.Path(args[0]).as_posix() in h.get('command','')
        return h.get('args')==args
    for event in events:
        groups=hooks.get(event,[])
        if not isinstance(groups,list):raise ValueError('Grupo de hooks invalido: '+event)
        clean=[]
        for group in groups:
            if not isinstance(group,dict) or not isinstance(group.get('hooks'),list):raise ValueError('Hook invalido: '+event)
            remaining=[h for h in group['hooks'] if not owned(h)]
            if remaining!=group['hooks']:
                changed=True
                if remaining:clean.append(dict(group,hooks=remaining))
            else:clean.append(group)
        if enable:clean.append({'hooks':[handler]})
        if clean!=groups:hooks[event]=clean;changed=True
    if changed:write(path,config)
    if platform=='codex':
        flag=BASE/'work-discovery.flag'
        if enable:flag.touch()
        else:flag.unlink(missing_ok=True)
        print('Descoberta de metadados Work local '+('ativada.' if enable else 'desativada.'))
        if enable:print('Reabra o Codex/ChatGPT local; revise e autorize os hooks em /hooks ou nas configuracoes. Nenhuma confianca foi aprovada automaticamente.')
    else:print('Hooks Claude Code local '+('ativados.' if enable else 'desativados.'))

def project(directory):
    root=pathlib.Path(directory).expanduser().resolve()
    if not root.is_dir(): raise ValueError('Pasta de projeto não encontrada.')
    path=root/'.claude'/'settings.local.json';config=read(path);hooks=config.setdefault('hooks',{})
    exe=pathlib.Path(sys.executable).as_posix();script=(BASE/'server.py').as_posix()
    cmd='"'+exe+'" "'+script+'" --hook'
    entry={'hooks':[{'type':'command','command':cmd,'timeout':5}]}
    for e in EVENTS:
        group=hooks.setdefault(e,[])
        if entry not in group: group.append(entry)
    write(path,config)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--desktop',action='store_true');p.add_argument('--codex',action='store_true');p.add_argument('--work-auto',action='store_true');p.add_argument('--work-off',action='store_true');p.add_argument('--claude-auto',action='store_true');p.add_argument('--claude-off',action='store_true');p.add_argument('--projeto');p.add_argument('--config');p.add_argument('--localizar',action='store_true');a=p.parse_args()
    if not a.desktop and not a.projeto and not a.localizar and not a.codex and not (a.work_auto or a.work_off or a.claude_auto or a.claude_off):p.print_help();sys.exit(1)
    try:
        if a.localizar:
            print('Configuracoes encontradas:')
            for candidate in desktop_candidates():print(candidate, '(arquivo existente)' if candidate.exists() else '(pasta existente)')
            print('Nenhum arquivo alterado.')
        if a.desktop and not desktop(a.config):sys.exit(1)
        if a.codex:codex()
        if a.work_auto or a.work_off:configure_auto_hooks('codex',a.work_auto)
        if a.claude_auto or a.claude_off:configure_auto_hooks('claude',a.claude_auto)
        if a.projeto:project(a.projeto)
        print('Finalize completamente e reabra o Claude Desktop; reabra as sessões do Claude Code.')
    except Exception as e:print('Erro:',e,file=sys.stderr);sys.exit(1)
