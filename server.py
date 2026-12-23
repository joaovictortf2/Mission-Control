"""Local MCP server and event collector. Python 3.10+, standard library only."""
import sys, json, sqlite3, os, time, pathlib, datetime
from contextlib import contextmanager
ROOT = pathlib.Path(__file__).resolve().parent
DB = ROOT / 'mission-control.sqlite3'
URI = 'ui://mission-control/dashboard.html'
MIME = 'text/html;profile=mcp-app'

@contextmanager
def connect():
    c = sqlite3.connect(DB, timeout=12)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA busy_timeout=12000')
    c.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, data TEXT)')
    try:
        with c: yield c
    finally: c.close()

def short(x, n=240): return str(x or '')[:n]
def record(event):
    with connect() as c:
        c.execute('INSERT INTO events(ts,data) VALUES (?,?)', (time.time(), json.dumps(event, ensure_ascii=False)))

def hook(raw):
    name = raw.get('hook_event_name','')
    session = short(raw.get('session_id') or 'unknown', 100)
    agent = short(raw.get('agent_id') or session, 100)
    evt = {'project':short(raw.get('cwd') or 'Projeto local', 500),'session':session,'agent':agent,'name':short(raw.get('agent_type') or raw.get('teammate_name') or ('Orquestrador' if agent==session else '')), 'kind':name}
    tool = short(raw.get('tool_name'), 80)
    labels = {'SessionStart':'Sessão iniciada','SessionEnd':'Sessão encerrada','SubagentStart':'Subagente iniciado','SubagentStop':'Subagente encerrou seu turno','Stop':'Turno encerrado','StopFailure':'Falha no turno','Notification':'Notificação do Claude','PermissionRequest':'Aguardando permissão','PermissionDenied':'Permissão negada','TeammateIdle':'Agente ocioso','TaskCreated':'Tarefa criada','TaskCompleted':'Tarefa concluída','UserPromptSubmit':'Novo pedido recebido','PreToolUse':'Executando '+tool,'PostToolUse':'Finalizou '+tool,'PostToolUseFailure':'Falha em '+tool}
    status = {'SessionStart':'idle','SessionEnd':'stopped','SubagentStart':'working','SubagentStop':'done','Stop':'idle','StopFailure':'blocked','PermissionRequest':'blocked','PermissionDenied':'blocked','TeammateIdle':'idle','UserPromptSubmit':'working','PreToolUse':'working','PostToolUse':'working','PostToolUseFailure':'blocked'}
    if name not in labels: return
    evt.update(activity=labels[name],status=status.get(name,''))
    if name=='SubagentStart': evt['parent']=session
    if name in ('TaskCreated','TaskCompleted'):
        evt.update(task=short(raw.get('task_id'),100), title=short(raw.get('task_subject') or 'Tarefa'), task_status='done' if name=='TaskCompleted' else 'todo')
    if name=='PostToolUse' and tool=='TaskUpdate':
        inp=raw.get('tool_input') or {}
        if isinstance(inp,dict) and inp.get('taskId') and inp.get('status') in ('pending','in_progress','completed'):
            evt.update(task=short(inp['taskId'],100),task_status={'pending':'todo','in_progress':'working','completed':'done'}[inp['status']])
    # Never persist prompt, tool arguments, raw outputs, credentials or transcript.
    record(evt)

def snapshot():
    projects={}
    with connect() as c:
        rows=c.execute('SELECT ts,data FROM events ORDER BY id').fetchall()
    for row in rows:
        e=json.loads(row['data']); p=projects.setdefault(e['project'],{'id':e['project'],'name':pathlib.Path(e['project']).name or e['project'],'agents':{},'tasks':{},'events':[],'links':{}})
        aid=e['session']+':'+e['agent']; a=p['agents'].setdefault(aid,{'id':aid,'name':e.get('name') or e['agent'],'status':'idle','activity':'','updated':row['ts'],'session':e['session']})
        if e.get('name'): a['name']=e['name']
        if e.get('status'): a['status']=e['status']
        if e.get('activity'): a['activity']=e['activity']
        a['updated']=row['ts']
        if e.get('parent'):
            parent=e['session']+':'+e['parent']; p['agents'].setdefault(parent,{'id':parent,'name':'Orquestrador','status':'working','activity':'Coordenando agentes','updated':row['ts'],'session':e['session']})
            p['links'][parent+'>'+aid]={'from':parent,'to':aid,'label':'Delegação'}
        if e.get('task'):
            tid=e['session']+':'+e['task']; t=p['tasks'].setdefault(tid,{'id':tid,'title':'Tarefa '+e['task'],'status':'todo','agent':aid})
            if e.get('title'): t['title']=e['title']
            if e.get('task_status'): t['status']=e['task_status']
            t['agent']=aid
        p['events'].append({'time':row['ts'],'agent':a['name'],'activity':e.get('activity','Atualização'),'status':a['status']})
    out=[]
    for p in projects.values():
        for a in p['agents'].values():
            if a['status']=='working' and time.time()-a['updated']>900: a['status']='unknown'
        out.append(dict(p,agents=list(p['agents'].values()),tasks=list(p['tasks'].values()),links=list(p['links'].values()),events=p['events'][-100:][::-1]))
    return {'projects':out,'updated':time.time(),'mode':'real'}

def tool(name,desc,props=None,required=None,ui=False):
    t={'name':name,'description':desc,'inputSchema':{'type':'object','properties':props or {},'required':required or []}}
    if ui: t['_meta']={'ui':{'resourceUri':URI}}
    return t

TOOLS=[
    tool('abrir_mission_control','Abre o painel interativo de monitoramento de agentes e projetos.', ui=True),
    tool('consultar_progresso','Retorna o estado real registrado pelo Mission Control.'),
    tool('registrar_agente','Registra uma atualização factual de um agente ou tarefa quando hooks não estiverem disponíveis. Não invente atividades.',{
        **{k:{'type':'string'} for k in ['project','session','agent','name','activity','task','title','parent']},
        'status':{'type':'string','enum':['working','idle','done','blocked','stopped','unknown']},
        'task_status':{'type':'string','enum':['todo','working','done','blocked']}
    },['project','session','agent','name','status','activity'])
]

def result(data): return {'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data}

def dispatch(method,p):
    if method=='initialize':
        return {'protocolVersion':p.get('protocolVersion','2025-11-25'),'capabilities':{'tools':{},'resources':{}},'serverInfo':{'name':'Mission Control','version':'1.0.0'}}
    if method=='ping': return {}
    if method=='tools/list': return {'tools':TOOLS}
    if method=='resources/list': return {'resources':[{'uri':URI,'name':'Mission Control','mimeType':MIME}]}
    if method=='resources/templates/list': return {'resourceTemplates':[]}
    if method=='resources/read':
        if p.get('uri')!=URI: raise ValueError('Recurso não encontrado')
        return {'contents':[{'uri':URI,'mimeType':MIME,'text':(ROOT/'dashboard.html').read_text(encoding='utf-8')}]}
    if method=='tools/call':
        n=p.get('name'); a=p.get('arguments',{})
        if n in ('abrir_mission_control','consultar_progresso'): return result(snapshot())
        if n=='registrar_agente':
            required=['project','session','agent','name','status','activity']
            if not all(isinstance(a.get(k),str) and a[k] for k in required): raise ValueError('Campos obrigatórios ausentes')
            if a['status'] not in ('working','idle','done','blocked','stopped','unknown'): raise ValueError('Status inválido')
            event={k:short(a[k],500 if k=='project' else 240) for k in required+['task','title','parent','task_status'] if k in a}
            record(event); return result({'ok':True})
        raise ValueError('Ferramenta desconhecida')
    raise ValueError('Método desconhecido: '+method)

def serve():
    for line in sys.stdin:
        req=None
        try:
            req=json.loads(line)
            if 'id' not in req: continue
            reply={'jsonrpc':'2.0','id':req['id'],'result':dispatch(req['method'],req.get('params',{}))}
        except Exception as ex:
            if not isinstance(req,dict) or 'id' not in req: continue
            reply={'jsonrpc':'2.0','id':req['id'],'error':{'code':-32603,'message':str(ex)}}
        sys.stdout.write(json.dumps(reply,ensure_ascii=True)+'\n');sys.stdout.flush()

if __name__=='__main__':
    sys.stdin.reconfigure(encoding='utf-8')
    sys.stdout.reconfigure(encoding='utf-8')
    if '--hook' in sys.argv:
        try: hook(json.load(sys.stdin))
        except Exception as ex: print('Mission Control:',ex,file=sys.stderr)
    elif '--snapshot' in sys.argv: print(json.dumps(snapshot(),ensure_ascii=True))
    else: serve()
