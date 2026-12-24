"""Janela local do Mission Control. Somente loopback, com token de sessao."""
import html, sys, pathlib, json, os, time, secrets, subprocess, threading, urllib.request, webbrowser, hmac, csv, ctypes, hashlib, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import server
import discovery
import branding
import updater
import cloud_sync
import history_import
# The isolated preview is distributed without any code that changes Claude or Codex.
if not branding.PREVIEW:import integracoes, inicializacao
ROOT=pathlib.Path(__file__).resolve().parent
DATA_ROOT=branding.DATA_ROOT
STATE=DATA_ROOT/'window-state.json'
AUTO_OPEN=DATA_ROOT/'auto-open.flag'
BROWSER_PROFILE=DATA_ROOT/'browser-profile'
IDLE_TIMEOUT=900
WINDOW_VERSION=branding.VERSION
HISTORY_IMPORT_LOCK=threading.Lock()
def local_snapshot(_):
    if branding.PREVIEW:
        return dict(server.snapshot(),discovery={'enabled':False,'message':'Previa isolada: descoberta local desativada.'},workspace_history=[],workspace_available=False)
    return dict(server.snapshot(),discovery=dict(discovery.STATUS),workspace_history=discovery.workspace_history(),workspace_available=bool(discovery.executable()))

def dispatch_task(args):
    result=server.request_task_execution(args)
    ident=result['dispatch_id'];thread=result['target_session']
    if result['local_wake'] and re.fullmatch(r'(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|thr_[A-Za-z0-9_-]{1,90})',thread):
        exe=discovery.executable()
        if exe:
            # Fixed prompt and validated identifiers only: no shell interpolation of task title.
            message='Mission Control: execute a solicitacao '+ident+'. Use a ferramenta MCP detalhar_execucao com dispatch_id '+ident+' e atualizar_execucao para confirmar inicio e conclusao. Respeite as permissoes e aprovacoes pendentes.'
            try:
                response=subprocess.run([exe,'queue','--thread',thread,'--message',message,'--resume'],capture_output=True,text=True,timeout=15,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                queued=response.returncode==0
                detail='Comando colocado na fila do Codex; aguardando confirmacao de inicio.' if queued else 'Envio direto indisponivel; solicitacao mantida na fila MCP.'
                server.set_dispatch_transport(ident,queued,detail)
                result.update(state='queued' if queued else 'requested',message=detail)
            except (OSError,subprocess.SubprocessError):
                server.set_dispatch_transport(ident,False,'Envio direto nao confirmado; nao repita automaticamente. Consulte a fila MCP.')
                result['message']='Solicitacao registrada; envio direto nao confirmado.'
    return result

ALLOWED={
    'cloud_status':cloud_sync.status,
    'cloud_test':cloud_sync.test_connection,
    'cloud_configure':cloud_sync.configure,
    'cloud_poll':cloud_sync.poll,
    'cloud_disconnect':cloud_sync.disconnect,
    'consultar_atualizacao':lambda _:updater.status(),
    'verificar_atualizacao':lambda _:updater.check(),
    'configurar_atualizacao':updater.configure,
    'enviar_instrucao_workspace':discovery.submit_workspace,
    'solicitar_execucao_tarefa':dispatch_task,
    'consultar_progresso':local_snapshot,
    'importar_escritorio':server.import_office,
    'responder_pergunta':server.answer_question,
    'enviar_consulta_coordenador':server.send_coordinator_request,
    'dispensar_resposta_coordenador':server.dismiss_coordinator_reply,
}

if not branding.PREVIEW:
    ALLOWED.update({
        'inicio_status':inicializacao.status,'inicio_alterar':inicializacao.change,
        'integracoes_status':integracoes.status,
        'integracao_conectar':lambda args:integracoes.change(args,True,claude_processes),
        'integracao_desconectar':lambda args:integracoes.change(args,False,claude_processes),
    })

PREVIEW_BLOCKED={'consultar_atualizacao','verificar_atualizacao','configurar_atualizacao','instalar_atualizacao',
                 'enviar_instrucao_workspace','solicitar_execucao_tarefa'}
MSI_BLOCKED={'configurar_atualizacao','instalar_atualizacao'}

def self_command(*args):
    return [sys.executable, *args] if getattr(sys,'frozen',False) else [sys.executable,str(pathlib.Path(__file__).resolve()),*args]

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def respond(self,status,body,ctype='application/json; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)
    def json(self,status,data):
        return self.respond(status,json.dumps(data,ensure_ascii=False).encode('utf-8'))
    def same_host(self):
        return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def authenticated(self):
        expected='Bearer '+self.server.token
        origin=self.headers.get('Origin')
        return self.same_host() and (not origin or origin==f'http://127.0.0.1:{self.server.server_port}') and self.headers.get('Sec-Fetch-Site','')!='cross-site' and hmac.compare_digest(self.headers.get('Authorization',''),expected)
    def do_GET(self):
        if not self.same_host():return self.json(403,{'error':'Host invalido'})
        if self.path=='/':
            return self.respond(200,branding.dashboard_html().encode('utf-8'),'text/html; charset=utf-8')
        if self.path.startswith('/nuvem/retorno?'):
            return self.cloud_return()
        if self.path=='/favicon.ico' and branding.ICO.is_file():
            return self.respond(200,branding.ICO.read_bytes(),'image/x-icon')
        if self.path=='/health' and self.authenticated():
            self.server.last_access=time.monotonic()
            return self.json(200,{'ok':True,'version':WINDOW_VERSION,'dashboard_active':time.monotonic()-self.server.last_dashboard<120})
        return self.json(404,{'error':'Nao encontrado'})
    def cloud_return(self):
        # Navigation from the portal in the user's browser: no session token here, only the one-time state.
        self.server.last_access=time.monotonic()
        try:
            cloud_sync.finish_login(self.path.split('?',1)[1])
            status,title,text=200,'Computador conectado','Pode fechar esta aba e voltar ao Mission Control.'
        except ValueError as e:
            status,title,text=400,'Não foi possível conectar',str(e)
        page='<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Mission Control</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0c1423;color:#eef5fb;font:16px/1.6 "Segoe UI",sans-serif}main{max-width:440px;margin:20px;padding:32px;background:#142136;border:1px solid #2b3f56;border-radius:18px}h1{margin:0 0 8px;font-size:24px}p{margin:0;color:#a9bbd0}</style><main><h1>'+html.escape(title)+'</h1><p>'+html.escape(text)+'</p></main></html>'
        return self.respond(status,page.encode('utf-8'),'text/html; charset=utf-8')
    def do_POST(self):
        if not self.authenticated():return self.json(403,{'error':'Acesso negado'})
        if self.path in ('/history-import/chatgpt','/history-import/claude'):
            return self.do_history_import()
        if self.path!='/api':return self.json(404,{'error':'Nao encontrado'})
        self.server.last_access=time.monotonic()
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 1<=length<=65536 or not self.headers.get('Content-Type','').startswith('application/json'):raise ValueError('Requisicao invalida.')
            data=json.loads(self.rfile.read(length))
            name=data.get('name')
            args=data.get('arguments',{})
            if (name not in ALLOWED and name not in ('instalar_atualizacao','cloud_login')) or not isinstance(args,dict):raise ValueError('Acao nao permitida.')
            if branding.PREVIEW and name in PREVIEW_BLOCKED:raise ValueError('Recurso desativado na previa isolada.')
            if branding.MSI_MANAGED and name in MSI_BLOCKED:raise ValueError('Instalacao MSI: atualizador legado desativado.')
            self.server.last_dashboard=time.monotonic()
            if name=='cloud_login':
                return self.json(200,server.result(cloud_sync.begin_login(self.server.server_port)))
            if name=='instalar_atualizacao':
                with self.server.update_lock:
                    if self.server.updating or discovery.ACTIVE_WORKSPACES:raise ValueError('Aguarde o término das instruções em execução antes de atualizar.')
                    if args.get('automatic') is True:
                        if not updater.status()['automatic'] or any(a['status']=='working' for p in server.snapshot()['projects'] for a in p['agents']):raise ValueError('Atualização automática adiada: há agentes trabalhando ou a opção está desativada.')
                    self.server.preparing=True
                    try:
                        state={'port':self.server.server_port,'token':self.server.token,'pid':os.getpid()}
                        result=updater.prepare(ROOT,args.get('version'),state)
                        try:return self.json(200,server.result(result))
                        finally:self.server.updating=True
                    finally:self.server.preparing=False
            if name in ('enviar_instrucao_workspace','solicitar_execucao_tarefa'):
                with self.server.update_lock:
                    if self.server.updating or self.server.preparing:raise ValueError('Atualização em andamento.')
                    result=ALLOWED[name](args)
                return self.json(200,server.result(result))
            result=ALLOWED[name](args)
            return self.json(200,server.result(result))
        except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:
            return self.json(400,{'error':str(e)})
        except Exception:
            return self.json(500,{'error':'Falha local ao atualizar a central.'})

    def do_history_import(self):
        # Separate, opt-in local binary upload; do not broaden the ordinary JSON API limit.
        # The Origin/Host/token checks already ran in do_POST.
        try:
            length=int(self.headers.get('Content-Length','0'))
        except ValueError:
            return self.json(400,{'error':'Tamanho invalido.'})
        if not 1<=length<=history_import.MAX_UPLOAD:
            return self.json(413,{'error':'Selecione um ZIP ou JSON de ate 64 MiB.'})
        if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Type')!='application/octet-stream':
            return self.json(400,{'error':'Formato de envio invalido.'})
        if not HISTORY_IMPORT_LOCK.acquire(blocking=False):
            return self.json(409,{'error':'Ja existe uma importacao em andamento.'})
        try:
            self.connection.settimeout(45)
            raw=self.rfile.read(length)
            if len(raw)!=length:
                return self.json(400,{'error':'Arquivo incompleto.'})
            # Prevent installation of an update while the local database is receiving records.
            with self.server.update_lock:
                if self.server.updating or self.server.preparing:
                    return self.json(409,{'error':'Atualizacao em andamento.'})
                result=server.import_history(raw,self.path.rsplit('/',1)[-1])
            self.server.last_dashboard=self.server.last_access=time.monotonic()
            return self.json(200,result)
        except ValueError as e:
            return self.json(400,{'error':str(e)})
        except Exception:
            return self.json(500,{'error':'Falha local ao importar historico.'})
        finally:
            HISTORY_IMPORT_LOCK.release()

def load_state():
    try:
        state=json.loads(STATE.read_text(encoding='utf8'))
        port=int(state['port']);token=state['token']
        if not 1024<=port<=65535 or not isinstance(token,str) or len(token)<32:return None
        req=urllib.request.Request(f'http://127.0.0.1:{port}/health',headers={'Authorization':'Bearer '+token})
        with urllib.request.urlopen(req,timeout=.7) as r:
            health=json.load(r)
            if health.get('ok') and updater.version_key(health.get('version'))>=updater.version_key(WINDOW_VERSION):return dict(state,dashboard_active=bool(health.get('dashboard_active')))
    except Exception:pass
    return None

def serve(resume=False):
    if branding.MSI_MANAGED and resume:raise ValueError('A retomada do atualizador legado nao e permitida no MSI.')
    branding.ensure_data_directory()
    if branding.MSI_MANAGED:
        from legacy_migration import offer_needed
        if offer_needed(os.environ['LOCALAPPDATA'],DATA_ROOT):raise ValueError('Confirme a migracao antes de iniciar a central.')
    if not resume and load_state():return
    if not branding.PREVIEW and sys.platform=='win32' and updater.installed(ROOT) and branding.ICO.is_file():
        # Refresh only existing shortcuts targeting this installation, including after an update.
        from setup_interativo import refresh_shortcut_icons
        refresh_shortcut_icons()
    if not branding.PREVIEW:discovery.recover_workspaces()
    previous=json.loads(STATE.read_text(encoding='utf-8')) if resume else None
    if previous and (not isinstance(previous.get('token'),str) or len(previous['token'])<32 or not 1024<=int(previous['port'])<=65535):raise ValueError('Estado de retomada inválido.')
    http=ThreadingHTTPServer(('127.0.0.1',int(previous['port']) if previous else 0),Handler)
    http.daemon_threads=True
    http.token=previous['token'] if previous else secrets.token_urlsafe(48)
    http.update_lock=threading.Lock();http.updating=False;http.preparing=False
    http.last_access=time.monotonic()
    http.last_dashboard=-1e9
    state={'port':http.server_port,'token':http.token,'pid':os.getpid()}
    temp=DATA_ROOT/f'.window-state-{os.getpid()}.tmp'
    temp.write_text(json.dumps(state),encoding='utf8')
    os.replace(temp,STATE)
    stop_discovery=threading.Event()
    if not branding.PREVIEW:threading.Thread(target=discovery.watch,args=(stop_discovery,),daemon=True).start()
    threading.Thread(target=cloud_sync.watch,args=(stop_discovery,),daemon=True).start()
    try:
        http.timeout=2
        while not http.updating and (time.monotonic()-http.last_access<IDLE_TIMEOUT or discovery.ACTIVE_WORKSPACES or http.preparing):
            http.handle_request()
    finally:
        stop_discovery.set()
        http.server_close()
        try:
            if not http.updating and json.loads(STATE.read_text(encoding='utf8')).get('pid')==os.getpid():STATE.unlink()
        except (OSError,ValueError):pass

def open_app(url):
    # Native desktop window when the optional WebView2 wrapper is installed.
    import importlib.util
    if not branding.PREVIEW and sys.platform=='win32' and importlib.util.find_spec('webview'):
        subprocess.Popen(self_command('--native-window',url),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        return
    open_browser_app(url)

def native_window(url):
    try:
        branding.set_process_app_id()
        import webview
        window=webview.create_window('Mission Control',url,width=1380,height=900,min_size=(700,500))
        if branding.ICO.is_file() and hasattr(window.events,'before_show'):
            window.events.before_show += lambda: branding.configure_native_window(window)
        import inspect
        options={'icon':str(branding.ICO)} if branding.ICO.is_file() and 'icon' in inspect.signature(webview.start).parameters else {}
        webview.start(gui='edgechromium',**options)
    except Exception:
        open_browser_app(url)

def open_browser_app(url):
    folders=[os.environ.get('ProgramFiles(x86)',''),os.environ.get('ProgramFiles',''),os.environ.get('LOCALAPPDATA','')]
    candidates=[]
    for name in (r'Microsoft\Edge\Application\msedge.exe',r'Google\Chrome\Application\chrome.exe'):
        candidates.extend(pathlib.Path(base)/name for base in folders if base)
    for exe in candidates:
        if exe.is_file():
            try:
                subprocess.Popen([str(exe),'--user-data-dir='+str(BROWSER_PROFILE),'--no-first-run','--no-default-browser-check','--disable-background-mode','--app='+url,'--window-size=1380,900'],cwd=str(ROOT))
                return
            except OSError:pass
    if not webbrowser.open(url):raise RuntimeError('Nenhum navegador disponivel para abrir a central.')

def launch(automatic=False):
    branding.ensure_data_directory()
    if branding.MSI_MANAGED:
        from legacy_migration import ask_first_launch
        if not ask_first_launch(os.environ['LOCALAPPDATA'],DATA_ROOT):return
    state=load_state()
    if not branding.MSI_MANAGED and not state and (ROOT/updater.MARKER).exists():
        for _ in range(100):
            time.sleep(.5);state=load_state()
            if state:break
        if not state:raise RuntimeError('Atualização pendente. Aguarde ou consulte o backup conforme o manual.')
    if automatic and state and state.get('dashboard_active'):return
    if not state:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
        subprocess.Popen(self_command('--serve'),creationflags=flags,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for i in range(35):
            time.sleep(.15)
            state=load_state()
            if state:break
    if not state:raise RuntimeError('Nao foi possivel iniciar a central local.')
    open_app(f"http://127.0.0.1:{state['port']}/#token={state['token']}")

def claude_processes():
    """Return only Claude Desktop PIDs, not names or data of other processes."""
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    try:
        result=subprocess.run(['tasklist.exe','/FI','IMAGENAME eq Claude.exe','/NH','/FO','CSV'],capture_output=True,text=True,errors='replace',creationflags=flags,timeout=10,check=True)
        return {int(row[1]) for row in csv.reader(result.stdout.splitlines()) if len(row)>1 and row[0].casefold()=='claude.exe' and row[1].isdigit()}
    except (OSError,subprocess.SubprocessError):return None

def should_open(previous,current):
    return bool(current) and not bool(previous & current)

def watch_claude():
    if branding.PREVIEW or branding.MSI_MANAGED or sys.platform!='win32':return
    # One watcher per installation and Windows session; no administrator required.
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    kernel.CreateMutexW.restype=ctypes.c_void_p
    kernel.CloseHandle.argtypes=[ctypes.c_void_p]
    name='Local\\MissionControlWatch-'+hashlib.sha256(str(ROOT).casefold().encode()).hexdigest()[:20]
    handle=kernel.CreateMutexW(None,0,name)
    if not handle:return
    if ctypes.get_last_error()==183:kernel.CloseHandle(handle);return
    previous=set()
    try:
        while AUTO_OPEN.is_file():
            current=claude_processes()
            if current is not None:
                if should_open(previous,current):
                    try:subprocess.Popen([sys.executable,str(ROOT/'abrir_janela.py'),'--automatic'],cwd=ROOT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    except Exception:
                        time.sleep(5);continue
                previous=current
            time.sleep(3)
    finally:kernel.CloseHandle(handle)

if __name__=='__main__':
    if '--watch-claude' in sys.argv:watch_claude()
    elif '--serve-resume' in sys.argv:serve(resume=True)
    elif '--serve' in sys.argv:serve()
    elif '--native-window' in sys.argv:native_window(sys.argv[sys.argv.index('--native-window')+1])
    else:
        try:launch(automatic='--automatic' in sys.argv)
        except Exception as e:
            if branding.MSI_MANAGED:
                # A windowed executable has no console to show the reason.
                ctypes.windll.user32.MessageBoxW(None,str(e),'Mission Control',0x10)
            else:print('Mission Control:',e,file=sys.stderr)
            sys.exit(1)
