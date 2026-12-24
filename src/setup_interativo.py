"""Assistente interativo do instalador portatil do Mission Control."""
import pathlib, sys, os, subprocess, importlib.util
import instalar
import branding

def select_config():
    candidates=instalar.desktop_candidates()
    existing=[x for x in candidates if x.is_file()]
    options=existing or candidates
    if len(options)==1:
        return options[0]
    if not options:
        print('Nao encontrei o Claude Desktop. Abra o aplicativo instalado uma vez e feche-o.')
        print('Se necessario, abra Configuracoes > Desenvolvedor > Editar configuracao.')
        return None
    print('Foram encontradas varias configuracoes possiveis:')
    for i,path in enumerate(options,1):
        print(f'  {i}. {path}')
    while True:
        value=input('Escolha o numero da configuracao correta (Enter cancela): ').strip()
        if not value:return None
        if value.isdigit() and 1<=int(value)<=len(options):
            return options[int(value)-1]
        print('Escolha invalida.')

def create_shortcut():
    if sys.platform!='win32':return
    try:
        env=os.environ.copy()
        root=pathlib.Path(__file__).resolve().parent
        pythonw=pathlib.Path(sys.executable).with_name('pythonw.exe')
        env['MC_LAUNCHER']=str(pythonw if pythonw.is_file() else pathlib.Path(sys.executable))
        env['MC_SCRIPT']=str(root/'abrir_janela.py')
        env['MC_ICON']=str(branding.ICO)
        script="$w=New-Object -ComObject WScript.Shell; foreach ($folder in @('Desktop','Programs')) { $d=$w.SpecialFolders.Item($folder); if (-not $d) { continue }; $p=Join-Path $d 'Mission Control.lnk'; $s=$w.CreateShortcut($p); $s.TargetPath=$env:MC_LAUNCHER; $s.Arguments='\"'+$env:MC_SCRIPT+'\"'; $s.WorkingDirectory=(Split-Path $env:MC_SCRIPT); $s.Description='Central de projetos e agentes Mission Control'; if(Test-Path -LiteralPath $env:MC_ICON){$s.IconLocation=$env:MC_ICON+',0'}; $s.Save(); Write-Output $p }"
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,check=True,capture_output=True,text=True)
        for path in result.stdout.splitlines():branding.set_shortcut_app_id(path.strip())
        print('Atalhos Mission Control criados na area de trabalho e no menu Iniciar.')
    except Exception:
        print('Nao foi possivel criar o atalho. Abra Abrir-Mission-Control.bat na pasta do programa.')

def configure_auto_open(enable):
    if sys.platform!='win32':return
    root=pathlib.Path(__file__).resolve().parent
    marker=root/'auto-open.flag'
    env=os.environ.copy()
    pythonw=pathlib.Path(sys.executable).with_name('pythonw.exe')
    env['MC_WATCH_PY']=str(pythonw if pythonw.is_file() else pathlib.Path(sys.executable))
    env['MC_WATCH_SCRIPT']=str(root/'abrir_janela.py')
    env['MC_WATCH_ENABLE']='1' if enable else '0'
    env['MC_ICON']=str(branding.ICO)
    script="$w=New-Object -ComObject WScript.Shell; $d=$w.SpecialFolders.Item('Startup'); if (-not $d) { throw 'Pasta Inicializar nao encontrada' }; $p=Join-Path $d 'Mission Control - Auto abrir.lnk'; if ($env:MC_WATCH_ENABLE -eq '1') { $s=$w.CreateShortcut($p); $s.TargetPath=$env:MC_WATCH_PY; $s.Arguments='\"'+$env:MC_WATCH_SCRIPT+'\" --watch-claude'; $s.WorkingDirectory=Split-Path $env:MC_WATCH_SCRIPT; $s.WindowStyle=7; $s.Description='Abre o Mission Control quando o Claude Desktop inicia'; if(Test-Path -LiteralPath $env:MC_ICON){$s.IconLocation=$env:MC_ICON+',0'}; $s.Save() } elseif (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p }"
    try:
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,check=True,capture_output=True)
        if enable:
            marker.touch()
            subprocess.Popen([env['MC_WATCH_PY'],env['MC_WATCH_SCRIPT'],'--watch-claude'],cwd=root,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            print('Abertura automatica ativada. A central abre quando o Claude Desktop iniciar.')
        else:
            marker.unlink(missing_ok=True)
            print('Abertura automatica desativada.')
    except (OSError,subprocess.SubprocessError):print('Nao foi possivel configurar a abertura automatica. Use o atalho da central.')

def configure_startup(enable):
    if sys.platform!='win32':return
    root=pathlib.Path(__file__).resolve().parent
    pythonw=pathlib.Path(sys.executable).with_name('pythonw.exe')
    env=dict(os.environ,MC_START_PY=str(pythonw if pythonw.is_file() else pathlib.Path(sys.executable)),MC_START_SCRIPT=str(root/'abrir_janela.py'),MC_START_ENABLE='1' if enable else '0')
    env['MC_ICON']=str(branding.ICO)
    script="$w=New-Object -ComObject WScript.Shell; $d=$w.SpecialFolders.Item('Startup'); if (-not $d) { throw 'Pasta Inicializar nao encontrada' }; $p=Join-Path $d 'Mission Control - Inicializar.lnk'; if ($env:MC_START_ENABLE -eq '1') { $s=$w.CreateShortcut($p); $s.TargetPath=$env:MC_START_PY; $s.Arguments='\"'+$env:MC_START_SCRIPT+'\"'; $s.WorkingDirectory=Split-Path $env:MC_START_SCRIPT; if(Test-Path -LiteralPath $env:MC_ICON){$s.IconLocation=$env:MC_ICON+',0'}; $s.Save() } elseif (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p }"
    try:
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,check=True,capture_output=True)
        print('Abertura com Windows '+('ativada.' if enable else 'desativada.'))
    except (OSError,subprocess.SubprocessError):print('Nao foi possivel ajustar a abertura com Windows.')

def refresh_shortcut_icons():
    """Refresh existing own shortcuts without changing startup preferences."""
    if sys.platform!='win32' or not branding.ICO.is_file():return
    env=dict(os.environ,MC_ICON=str(branding.ICO),MC_SCRIPT=str(pathlib.Path(__file__).resolve().parent/'abrir_janela.py'))
    script="[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); $w=New-Object -ComObject WScript.Shell; foreach ($entry in @(@('Desktop','Mission Control.lnk'),@('Programs','Mission Control.lnk'),@('Startup','Mission Control - Inicializar.lnk'),@('Startup','Mission Control - Auto abrir.lnk'))) { $d=$w.SpecialFolders.Item($entry[0]); if(-not $d){continue}; $p=Join-Path $d $entry[1]; if(Test-Path -LiteralPath $p){$s=$w.CreateShortcut($p); if($s.Arguments.StartsWith('\"'+$env:MC_SCRIPT+'\"',[StringComparison]::OrdinalIgnoreCase)){$s.IconLocation=$env:MC_ICON+',0'; $s.Save(); if($entry[0] -ne 'Startup'){Write-Output $p}}} }"
    try:
        result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],env=env,check=True,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for path in result.stdout.splitlines():branding.set_shortcut_app_id(path.strip())
    except (OSError,subprocess.SubprocessError):pass

def configure_native():
    if sys.platform!='win32':return
    if importlib.util.find_spec('webview'):
        if not branding.ICO.is_file():return
        try:
            import importlib.metadata as metadata
            if tuple(map(int,metadata.version('pywebview').split('.')[:2])) >= (6,2):return
        except (ValueError,metadata.PackageNotFoundError):pass
    prompt='Instalar/atualizar janela nativa com icone proprio na barra de tarefas' if branding.ICO.is_file() else 'Instalar componente opcional de janela nativa'
    if input(prompt+' (pywebview; requer internet)? [S/N]: ').strip().lower()!='s':
        print('A central abrira em janela de aplicativo do Edge/Chrome, sem depender do Claude ou ChatGPT.')
        return
    try:
        subprocess.run([sys.executable,'-m','pip','install','--upgrade','pywebview>=6.2,<7'],check=True,timeout=300)
        print('Componente de janela nativa instalado.')
    except (OSError,subprocess.SubprocessError):
        print('Componente nativo indisponivel. A central usara a janela de aplicativo do navegador.')

def main():
    print('\nMISSION CONTROL v1.10.2 | Central independente')
    print('Arquivos do programa: '+str(pathlib.Path(__file__).resolve().parent))
    print('A central funciona sem Claude ou Codex. Integracoes sao opcionais.')
    print('A base local e configuracoes anteriores sao preservadas.')
    print('Nuvem propria: para sincronizar, configure seu Supabase e sua hospedagem HTTPS.')
    print('Guia: https://github.com/joaovictortf2/Mission-Control/blob/cloud-sync-preview/docs/NUVEM-PROPRIA.md')
    print('Sem essa configuracao, o aplicativo permanece em modo local.')
    configure_native()
    if input('Criar atalhos Mission Control na area de trabalho e menu Iniciar? [S/n]: ').strip().lower() in ('','s','sim'):
        create_shortcut()
    refresh_shortcut_icons()
    startup=input('Abrir Mission Control ao iniciar o Windows? [S/N] (Enter mantem): ').strip().lower()
    if startup in ('s','n'):configure_startup(startup=='s')
    if input('Conectar Claude Desktop? [S/N]: ').strip().lower()=='s':
        if input('Confirma que fechou o Claude Desktop, Mission Control e as sessoes de agentes? [S/N]: ').strip().lower()=='s':
            try:
                config=select_config()
                if config and input('Registrar Mission Control em '+str(config)+'? [S/N]: ').strip().lower()=='s':
                    if instalar.desktop(str(config)):print('Claude registrado.')
                    else:print('Registro Claude mantido sem alteracoes.')
            except (OSError,ValueError,TypeError) as exc:print('Claude nao configurado:',exc)
        else:print('Integracao Claude pulada; feche o Claude antes de configurar.')
    if input('Conectar Codex local (CLI)? [S/N]: ').strip().lower()=='s':
        try:instalar.codex()
        except (OSError,ValueError,TypeError,subprocess.SubprocessError) as exc:print('Codex nao configurado:',exc)
    work=input('Identificar sessoes Work/Codex locais automaticamente (metadados e eventos, sem ler mensagens)? [S/N] (Enter mantem): ').strip().lower()
    if work in ('s','n'):
        try:instalar.configure_auto_hooks('codex',work=='s')
        except (OSError,ValueError,TypeError) as exc:print('Descoberta Work nao configurada:',exc)
    claude_auto=input('Monitorar automaticamente todos os projetos Claude Code locais? [S/N] (Enter mantem): ').strip().lower()
    if claude_auto in ('s','n'):
        try:instalar.configure_auto_hooks('claude',claude_auto=='s')
        except (OSError,ValueError,TypeError) as exc:print('Hooks Claude Code nao configurados:',exc)
    if input('Configurar hooks de um projeto Claude Code? [S/N]: ').strip().lower()=='s':
        directory=input('Pasta do projeto: ').strip().strip('"')
        if directory:
            try:instalar.project(directory)
            except (OSError,ValueError,TypeError) as exc:print('Hooks nao instalados:',exc)
    auto=input('Abrir tambem quando o Claude Desktop iniciar? [S/N] (Enter mantem): ').strip().lower()
    if auto in ('s','n'):configure_auto_open(auto=='s')
    print('\nINSTALACAO DA CENTRAL CONCLUIDA.')
    print('Use o atalho ou Abrir-Mission-Control.bat, mesmo sem nenhuma IA aberta.')
    print('Para Work local, autorize os hooks no aplicativo e reabra a sessao. Cowork nuvem ainda precisa do MCP autorizado e do relato do coordenador.')
    if input('Abrir Mission Control agora? [S/n]: ').strip().lower() in ('','s','sim'):
        subprocess.Popen([sys.executable,str(pathlib.Path(__file__).resolve().parent/'abrir_janela.py')],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return 0

if __name__=='__main__':
    sys.exit(main())
