"""Instala manualmente, com backup, sem apagar configurações existentes."""
import argparse, json, pathlib, os, sys, datetime, shutil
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
def desktop():
    if sys.platform=='win32': root=pathlib.Path(os.environ['APPDATA'])/'Claude'
    elif sys.platform=='darwin': root=pathlib.Path.home()/'Library/Application Support/Claude'
    else: raise ValueError('Para Linux, edite manualmente a configuração do seu cliente MCP.')
    if not root.is_dir(): raise ValueError('Pasta Claude não encontrada. Inicie o Claude Desktop pelo menos uma vez.')
    path=root/'claude_desktop_config.json';config=read(path)
    entry={'command':sys.executable,'args':[str(BASE/'server.py')]}
    servers=config.setdefault('mcpServers',{})
    if 'mission-control' in servers and servers['mission-control']!=entry: raise ValueError('Já existe um MCP com este nome. Revise a configuração manualmente.')
    if servers.get('mission-control')==entry: print('Integração já configurada.');return
    servers['mission-control']=entry;write(path,config)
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
    p=argparse.ArgumentParser();p.add_argument('--desktop',action='store_true');p.add_argument('--projeto');a=p.parse_args()
    if not a.desktop and not a.projeto:p.print_help();sys.exit(1)
    try:
        if a.desktop:desktop()
        if a.projeto:project(a.projeto)
        print('Finalize completamente e reabra o Claude Desktop; reabra as sessões do Claude Code.')
    except Exception as e:print('Erro:',e,file=sys.stderr);sys.exit(1)
