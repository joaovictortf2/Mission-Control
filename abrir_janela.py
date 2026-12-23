"""Janela local do Mission Control. Somente loopback, com token de sessao."""
import sys, pathlib, json, os, time, secrets, subprocess, threading, urllib.request, webbrowser, hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import server
ROOT=pathlib.Path(__file__).resolve().parent
STATE=ROOT/'window-state.json'
IDLE_TIMEOUT=900
ALLOWED={
    'consultar_progresso':lambda a:server.snapshot(),
    'responder_pergunta':server.answer_question,
    'enviar_consulta_coordenador':server.send_coordinator_request,
}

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
            return self.respond(200,(ROOT/'dashboard.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/health' and self.authenticated():
            self.server.last_access=time.monotonic()
            return self.json(200,{'ok':True})
        return self.json(404,{'error':'Nao encontrado'})
    def do_POST(self):
        if not self.authenticated():return self.json(403,{'error':'Acesso negado'})
        if self.path!='/api':return self.json(404,{'error':'Nao encontrado'})
        self.server.last_access=time.monotonic()
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 1<=length<=65536 or not self.headers.get('Content-Type','').startswith('application/json'):raise ValueError('Requisicao invalida.')
            data=json.loads(self.rfile.read(length))
            name=data.get('name')
            args=data.get('arguments',{})
            if name not in ALLOWED or not isinstance(args,dict):raise ValueError('Acao nao permitida.')
            result=ALLOWED[name](args)
            return self.json(200,server.result(result))
        except (ValueError,TypeError,KeyError,json.JSONDecodeError) as e:
            return self.json(400,{'error':str(e)})
        except Exception:
            return self.json(500,{'error':'Falha local ao atualizar a central.'})

def load_state():
    try:
        state=json.loads(STATE.read_text(encoding='utf8'))
        port=int(state['port']);token=state['token']
        if not 1024<=port<=65535 or not isinstance(token,str) or len(token)<32:return None
        req=urllib.request.Request(f'http://127.0.0.1:{port}/health',headers={'Authorization':'Bearer '+token})
        with urllib.request.urlopen(req,timeout=.7) as r:
            if json.load(r).get('ok'):return state
    except Exception:pass
    return None

def serve():
    http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    http.daemon_threads=True
    http.token=secrets.token_urlsafe(48)
    http.last_access=time.monotonic()
    state={'port':http.server_port,'token':http.token,'pid':os.getpid()}
    temp=ROOT/f'.window-state-{os.getpid()}.tmp'
    temp.write_text(json.dumps(state),encoding='utf8')
    os.replace(temp,STATE)
    try:
        http.timeout=2
        while time.monotonic()-http.last_access<IDLE_TIMEOUT:
            http.handle_request()
    finally:
        http.server_close()
        try:
            if json.loads(STATE.read_text(encoding='utf8')).get('pid')==os.getpid():STATE.unlink()
        except (OSError,ValueError):pass

def open_app(url):
    folders=[os.environ.get('ProgramFiles(x86)',''),os.environ.get('ProgramFiles',''),os.environ.get('LOCALAPPDATA','')]
    candidates=[]
    for name in (r'Microsoft\Edge\Application\msedge.exe',r'Google\Chrome\Application\chrome.exe'):
        candidates.extend(pathlib.Path(base)/name for base in folders if base)
    for exe in candidates:
        if exe.is_file():
            try:
                subprocess.Popen([str(exe),'--app='+url,'--window-size=1380,900'])
                return
            except OSError:pass
    if not webbrowser.open(url):raise RuntimeError('Nenhum navegador disponivel para abrir a central.')

def launch():
    state=load_state()
    if not state:
        flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
        subprocess.Popen([sys.executable,str(pathlib.Path(__file__).resolve()),'--serve'],creationflags=flags,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for i in range(35):
            time.sleep(.15)
            state=load_state()
            if state:break
    if not state:raise RuntimeError('Nao foi possivel iniciar a central local.')
    open_app(f"http://127.0.0.1:{state['port']}/#token={state['token']}")

if __name__=='__main__':
    if '--serve' in sys.argv:serve()
    else:
        try:launch()
        except Exception as e:print('Mission Control:',e,file=sys.stderr);sys.exit(1)
