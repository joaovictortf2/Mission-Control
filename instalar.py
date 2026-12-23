"""Instala manualmente, com backup, sem apagar configurações existentes."""
import argparse, json, pathlib, os, sys, datetime, shutil, subprocess
BASE=pathlib.Path(__file__).resolve().parent
EVENTS=['SessionStart','SessionEnd','UserPromptSubmit','SubagentStart','SubagentStop','PreToolUse','PostToolUse','PostToolUseFailure','Stop','StopFailure','PermissionRequest','PermissionDenied','TeammateIdle','TaskCreated','TaskCompleted']
def read(path):
    if not path.exists(): return {}
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict): raise ValueError('Configuração não é um objeto JSON.')
    return data
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        backup=path.with_name(path.name+'.'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bak')
        shutil.copy2(path,backup); print('Backup:',backup)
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
def desktop(explicit=None):
    path=locate(explicit);config=read(path)
    entry={'command':sys.executable,'args':[str(BASE/'server.py')]}
    servers=config.setdefault('mcpServers',{})
    if 'mission-control' in servers and servers['mission-control']!=entry: raise ValueError('Já existe um MCP com este nome. Revise a configuração manualmente.')
    if servers.get('mission-control')==entry: print('Integração já configurada.');return
    servers['mission-control']=entry;write(path,config)
def codex():
    # Use the CLI instead of rewriting config.toml and losing user settings.
    executable=shutil.which('codex.exe') or shutil.which('codex.cmd') or shutil.which('codex')
    if not executable:raise ValueError('CLI Codex nao encontrado. Instale o CLI e tente novamente.')
    args=[str(BASE/'server.py'),'--platform','codex']
    listing=subprocess.run([executable,'mcp','list','--json'],capture_output=True,text=True,check=True,timeout=30)
    entries=json.loads(listing.stdout)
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
    p=argparse.ArgumentParser();p.add_argument('--desktop',action='store_true');p.add_argument('--codex',action='store_true');p.add_argument('--projeto');p.add_argument('--config');p.add_argument('--localizar',action='store_true');a=p.parse_args()
    if not a.desktop and not a.projeto and not a.localizar and not a.codex:p.print_help();sys.exit(1)
    try:
        if a.localizar:
            print('Configuracoes encontradas:')
            for candidate in desktop_candidates():print(candidate, '(arquivo existente)' if candidate.exists() else '(pasta existente)')
            print('Nenhum arquivo alterado.')
        if a.desktop:desktop(a.config)
        if a.codex:codex()
        if a.projeto:project(a.projeto)
        print('Finalize completamente e reabra o Claude Desktop; reabra as sessões do Claude Code.')
    except Exception as e:print('Erro:',e,file=sys.stderr);sys.exit(1)
