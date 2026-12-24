"""Local MCP server and event collector. Python 3.10+, standard library only."""
import sys, json, sqlite3, os, time, pathlib, datetime, uuid, hashlib, re
import branding
import history_import
from contextlib import contextmanager
ROOT = branding.DATA_ROOT
DB = ROOT / 'mission-control.sqlite3'
URI = 'ui://mission-control/dashboard.html'
MIME = 'text/html;profile=mcp-app'
PLATFORM = 'claude'
PLATFORMS = ('claude','codex','chatgpt','manual')

@contextmanager
def connect():
    branding.ensure_data_directory()
    c = sqlite3.connect(DB, timeout=12)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA busy_timeout=12000')
    c.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts REAL, data TEXT)')
    c.execute('''CREATE TABLE IF NOT EXISTS questions (
        project TEXT NOT NULL, session TEXT NOT NULL, question_id TEXT NOT NULL,
        agent TEXT NOT NULL, agent_name TEXT NOT NULL, question TEXT NOT NULL,
        created REAL NOT NULL, decision TEXT, response TEXT, answered REAL, received REAL,
        PRIMARY KEY (project,session,question_id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS coordinator_requests (
        project TEXT NOT NULL, session TEXT NOT NULL, request_id TEXT NOT NULL,
        message TEXT NOT NULL, created REAL NOT NULL, response TEXT, replied REAL,
        PRIMARY KEY(project, session, request_id))''')
    # When the assistant's own call received the message; cloud rows also keep their origin.
    c.execute('CREATE TABLE IF NOT EXISTS message_delivery (request_id TEXT PRIMARY KEY, source TEXT, delivered REAL)')
    c.execute('''CREATE TABLE IF NOT EXISTS coordinator_dismissals (
        project TEXT NOT NULL, session TEXT NOT NULL, request_id TEXT NOT NULL,
        dismissed REAL NOT NULL, PRIMARY KEY(project,session,request_id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS task_dispatches (id TEXT PRIMARY KEY, project TEXT NOT NULL, session TEXT NOT NULL, task_id TEXT NOT NULL, title TEXT NOT NULL, target_project TEXT NOT NULL, target_session TEXT NOT NULL, target_agent TEXT NOT NULL, target_name TEXT NOT NULL, target_platform TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, transport TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL)''')
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_dispatch ON task_dispatches(project,session,task_id) WHERE state IN ('requested','queued','working')")
    c.execute('CREATE TABLE IF NOT EXISTS discovered_sessions (session TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL, updated REAL NOT NULL)')
    c.execute("CREATE TABLE IF NOT EXISTS workspace_sessions (session TEXT PRIMARY KEY, project TEXT NOT NULL, title TEXT NOT NULL, updated REAL NOT NULL, sandbox TEXT NOT NULL DEFAULT 'workspace-write')")
    c.execute('CREATE TABLE IF NOT EXISTS workspace_turns (id TEXT PRIMARY KEY, session TEXT NOT NULL, message TEXT NOT NULL, reply TEXT NOT NULL, state TEXT NOT NULL, created REAL NOT NULL)')
    c.execute("CREATE TABLE IF NOT EXISTS cloud_receipts (source TEXT NOT NULL, seq INTEGER NOT NULL, event_id TEXT NOT NULL, PRIMARY KEY(source,seq), UNIQUE(source,event_id))")
    c.execute("CREATE TABLE IF NOT EXISTS imported_history (session TEXT PRIMARY KEY, platform TEXT NOT NULL CHECK(platform IN ('chatgpt','claude')), title TEXT NOT NULL, updated REAL NOT NULL)")
    try:
        with c: yield c
    finally: c.close()

def short(x, n=240): return str(x or '')[:n]
def record(event):
    with connect() as c:
        c.execute('INSERT INTO events(ts,data) VALUES (?,?)', (time.time(), json.dumps(event, ensure_ascii=False)))

def store_discovered(items,complete=True):
    # A failed or partial scan must not remove conversations from an earlier scan.
    with connect() as c:
        if complete:c.execute('DELETE FROM discovered_sessions')
        c.executemany('INSERT OR REPLACE INTO discovered_sessions(session,project,title,updated) VALUES (?,?,?,?)',
                      [(x['session'],x['project'],x['title'],x['updated']) for x in items])


def import_history(raw, platform):
    # Parse/validate the complete export before opening a write transaction.
    items, counts = history_import.parse_export(raw, platform)
    added = updated = existing = 0
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        for item in items:
            previous = c.execute('SELECT title,updated FROM imported_history WHERE session=?',
                                 (item['session'],)).fetchone()
            if previous is None:
                c.execute('INSERT INTO imported_history(session,platform,title,updated) VALUES (?,?,?,?)',
                          (item['session'],item['platform'],item['title'],item['updated']))
                added += 1
            elif item['updated'] > previous['updated']:
                c.execute('UPDATE imported_history SET title=?,updated=? WHERE session=?',
                          (item['title'],item['updated'],item['session']))
                updated += 1
            else:
                existing += 1
    return dict(counts,ok=True,added=added,updated=updated,existing=existing)

def hook(raw):
    if not isinstance(raw,dict) or not isinstance(raw.get('session_id'),str) or not raw['session_id'].strip():return
    name = raw.get('hook_event_name','')
    session = short(raw['session_id'], 100)
    agent = short(raw.get('agent_id') or session, 100)
    evt = {'project':short(raw.get('cwd') or 'Projeto local', 500),'session':session,'agent':agent,'name':short(raw.get('agent_type') or raw.get('teammate_name') or ('Orquestrador' if agent==session else '')), 'kind':name,'source':'hook','platform':PLATFORM}
    title=raw.get('session_title')
    if isinstance(title,str) and title.strip():evt['conversation_title']=short(title,160)
    tool = short(raw.get('tool_name'), 80)
    labels = {'SessionStart':'Sessão iniciada','SessionEnd':'Sessão encerrada','Interrupt':'Turno interrompido','SubagentStart':'Subagente iniciado','SubagentStop':'Subagente encerrou seu turno','Stop':'Turno encerrado','StopFailure':'Falha no turno','Notification':'Notificação do Claude','PermissionRequest':'Aguardando permissão','PermissionDenied':'Permissão negada','TeammateIdle':'Agente ocioso','TaskCreated':'Tarefa criada','TaskCompleted':'Tarefa concluída','UserPromptSubmit':'Novo pedido recebido','PreToolUse':'Executando '+tool,'PostToolUse':'Finalizou '+tool,'PostToolUseFailure':'Falha em '+tool}
    status = {'SessionStart':'idle','SessionEnd':'stopped','Interrupt':'idle','SubagentStart':'working','SubagentStop':'done','Stop':'idle','StopFailure':'blocked','PermissionRequest':'blocked','PermissionDenied':'blocked','TeammateIdle':'idle','UserPromptSubmit':'working','PreToolUse':'working','PostToolUse':'working','PostToolUseFailure':'blocked'}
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

def snapshot(include_history=True):
    projects={}
    with connect() as c:
        rows=c.execute('SELECT ts,data FROM events ORDER BY id').fetchall()
        dispatches=[dict(row) for row in c.execute('SELECT * FROM task_dispatches ORDER BY created DESC')]
        discovered=[dict(row) for row in c.execute('SELECT * FROM discovered_sessions')]
        imported_history=[dict(row) for row in c.execute('SELECT * FROM imported_history')] if include_history else []
        workspaces=[dict(row) for row in c.execute('SELECT * FROM workspace_sessions')]
        questions=[dict(row) for row in c.execute('SELECT * FROM questions ORDER BY created DESC')]
        requests=[dict(row) for row in c.execute('SELECT r.*,m.delivered FROM coordinator_requests r LEFT JOIN message_delivery m ON m.request_id=r.request_id WHERE NOT EXISTS (SELECT 1 FROM coordinator_dismissals d WHERE d.project=r.project AND d.session=r.session AND d.request_id=r.request_id) ORDER BY r.created DESC')]
    workspace_projects={w['session']:w['project'] for w in workspaces}
    for row in rows:
        e=json.loads(row['data'])
        if e.get('platform')=='codex' and e['session'] in workspace_projects:e['project']=workspace_projects[e['session']]
        p=projects.setdefault(e['project'],{'id':e['project'],'name':e.get('cloud_project_name') or pathlib.Path(e['project']).name or e['project'],'agents':{},'tasks':{},'events':[],'links':{},'conversations':{}})
        sid=e['session']
        conv=p['conversations'].setdefault(sid,{'id':sid,'title':sid,'updated':row['ts'],'platform':e.get('platform','claude')})
        if e.get('conversation_title'): conv['title']=e['conversation_title']
        conv['updated']=row['ts']
        if e.get('source')=='cloud':conv['cloud_read_only']=True
        if e.get('kind')=='office_task':
            tid=e['session']+':'+e['task']
            t={'id':tid,'title':e['title'],'status':e['task_status'],'agent':e['session']+':'+e['agent'] if e.get('agent') else '', 'session':sid}
            if e.get('source')=='cloud':t['cloud_read_only']=True
            if p['tasks'].get(tid)!=t:
                p['tasks'][tid]=t
                p['events'].append({'time':row['ts'],'agent':'Tarefas','session':sid,'activity':t['title']+' - '+{'todo':'pendente','working':'em andamento','done':'concluida','blocked':'bloqueada'}[t['status']],'status':t['status']})
            continue
        aid=e['session']+':'+e['agent']; prior=p['agents'].get(aid,{})
        unchanged=e.get('kind')=='office_sync' and prior and all(prior.get(k)==e.get(k) for k in ['name','status','activity'])
        a=p['agents'].setdefault(aid,{'id':aid,'name':e.get('name') or e['agent'],'status':'idle','activity':'','updated':row['ts'],'session':e['session']})
        if e.get('name'): a['name']=e['name']
        if e.get('source'): a['source']=e['source']
        a['platform']=conv['platform']
        if e.get('status'): a['status']=e['status']
        if e.get('activity'): a['activity']=e['activity']
        a['updated']=row['ts']
        if e.get('source')=='cloud':
            for key in [k for k,link in p['links'].items() if link['to']==aid]:
                del p['links'][key]
        if e.get('parent'):
            parent=e['session']+':'+e['parent']
            if e.get('source')!='cloud':p['agents'].setdefault(parent,{'id':parent,'name':'Orquestrador','status':'working','activity':'Coordenando agentes','updated':row['ts'],'session':e['session'],'platform':conv['platform']})
            p['links'][parent+'>'+aid]={'from':parent,'to':aid,'label':'Delegação'}
        if e.get('task'):
            tid=e['session']+':'+e['task']; t=p['tasks'].setdefault(tid,{'id':tid,'title':'Tarefa '+e['task'],'status':'todo','agent':aid,'session':sid})
            if e.get('title'): t['title']=e['title']
            if e.get('task_status'): t['status']=e['task_status']
            t['agent']=aid
        if not unchanged: p['events'].append({'time':row['ts'],'agent':a['name'],'session':sid,'activity':e.get('activity','Atualização'),'status':a['status']})
    # Discovery lists metadata, never fabricates agent activity or coordinator access.
    for item in discovered:
        if item['session'] in workspace_projects:continue
        matched=next((p for p in projects.values() if item['session'] in p['conversations'] and p['conversations'][item['session']]['platform']=='codex'),None)
        if matched:
            conv=matched['conversations'][item['session']]
            if item['title']:conv['title']=item['title']
        else:
            p=projects.setdefault(item['project'],{'id':item['project'],'name':pathlib.Path(item['project']).name or item['project'],'agents':{},'tasks':{},'events':[],'links':{},'conversations':{}})
            if item['session'] not in p['conversations']:
                p['conversations'][item['session']]={'id':item['session'],'title':item['title'] or ('Trabalho '+item['session'][-8:]),'updated':item['updated'],'platform':'codex','discovered_only':True}
    # Imported archives are catalog entries only; cannot be mistaken for a live agent.
    for item in imported_history:
        project='mc-history-'+item['platform']
        p=projects.setdefault(project,{'id':project,'name':'Histórico ChatGPT' if item['platform']=='chatgpt' else 'Histórico Claude','agents':{},'tasks':{},'events':[],'links':{},'conversations':{}})
        p['conversations'].setdefault(item['session'],{'id':item['session'],'title':item['title'],
                'updated':item['updated'],'platform':item['platform'],'discovered_only':True,'history_only':True})
    # Explicitly created workspaces survive discovery scans, including empty sessions.
    for item in workspaces:
        p=projects.setdefault(item['project'],{'id':item['project'],'name':pathlib.Path(item['project']).name or item['project'],'agents':{},'tasks':{},'events':[],'links':{},'conversations':{}})
        conv=p['conversations'].setdefault(item['session'],{'id':item['session'],'platform':'codex','updated':item['updated']})
        conv.update(title=item['title'],managed=True,sandbox=item['sandbox'],updated=max(conv['updated'],item['updated']))
        conv.pop('discovered_only',None)
    for d in reversed(dispatches):
        p=projects.get(d['project'])
        if p and d['task_id'] in p['tasks']:
            p['tasks'][d['task_id']]['dispatch']={k:d[k] for k in ('id','state','target_name','target_project','target_session','transport','detail','updated')}
    out=[]
    for p in projects.values():
        for a in p['agents'].values():
            if a['status']=='working' and time.time()-a['updated']>900: a['status']='unknown'
        event_groups={}
        for event in p['events']:
            event_groups.setdefault(event['session'],[]).append(event)
        recent=sorted((event for group in event_groups.values() for event in group[-100:]),key=lambda e:e['time'],reverse=True)
        out.append(dict(p,agents=list(p['agents'].values()),tasks=list(p['tasks'].values()),links=list(p['links'].values()),events=recent,conversations=list(p['conversations'].values()),questions=[q for q in questions if q['project']==p['id']],requests=[q for q in requests if q['project']==p['id']]))
    return {'projects':out,'updated':time.time(),'mode':'real'}

AGENT_STATES=['working','idle','done','blocked','stopped','unknown']
TASK_STATES=['todo','working','done','blocked']

def sync_office(args, platform=None):
    platform=platform or PLATFORM
    if platform not in PLATFORMS:raise ValueError('Plataforma invalida.')
    def field(obj,key,limit=240,optional=False):
        value=obj.get(key,'')
        if not isinstance(value,str) or len(value)>limit or (not optional and not value.strip()):
            raise ValueError('Campo invalido: '+key)
        return value.strip()
    project=field(args,'project',500)
    session=field(args,'session',100)
    if project.startswith(('mc-cloud-','mc-history-')) or session.startswith(('mc-cloud-','mc-history-')):raise ValueError('Identificador reservado para sincronizacao na nuvem ou historico.')
    conversation_title=field(args,'conversation_title',160,True)
    agents=args.get('agents')
    tasks=args.get('tasks',[])
    if not isinstance(agents,list) or not 1<=len(agents)<=80 or not isinstance(tasks,list) or len(tasks)>300:
        raise ValueError('Envie de 1 a 80 agentes e ate 300 tarefas por sincronizacao.')
    events=[]; known=set(); ids=set()
    base={'project':project,'session':session,'source':'coordinator','platform':platform}
    if conversation_title:base['conversation_title']=conversation_title
    for obj in agents:
        if not isinstance(obj,dict):raise ValueError('Agente invalido')
        ident=field(obj,'id',100)
        if ident in known:raise ValueError('ID de agente duplicado: '+ident)
        known.add(ident)
        status=field(obj,'status',20)
        if status not in AGENT_STATES:raise ValueError('Status de agente invalido: '+status)
        parent=field(obj,'parent',100,True)
        if parent==ident:raise ValueError('Um agente nao pode delegar a si proprio.')
        e=dict(base,kind='office_sync',agent=ident,name=field(obj,'name',100),status=status,activity=field(obj,'activity',240))
        if parent:e['parent']=parent
        events.append(e)
    previous=next((p for p in snapshot()['projects'] if p['id']==project),None)
    if previous and any(c['id']==session and c.get('platform','claude')!=platform for c in previous['conversations']):
        raise ValueError('ID de conversa pertence a outra plataforma. Use um ID exclusivo.')
    prior_ids={x['id'][len(session)+1:] for x in (previous or {}).get('agents',[]) if x.get('session')==session}
    available=known|prior_ids
    if any(e.get('parent') and e['parent'] not in available for e in events):
        raise ValueError('Vinculos devem apontar para agentes registrados na mesma sessao.')
    for obj in tasks:
        if not isinstance(obj,dict):raise ValueError('Tarefa invalida')
        ident=field(obj,'id',100)
        if ident in ids:raise ValueError('ID de tarefa duplicado: '+ident)
        ids.add(ident)
        status=field(obj,'status',20)
        if status not in TASK_STATES:raise ValueError('Status de tarefa invalido: '+status)
        agent=field(obj,'agent',100,True)
        if agent and agent not in available:raise ValueError('Agente da tarefa nao registrado: '+agent)
        events.append(dict(base,kind='office_task',agent=agent,task=ident,title=field(obj,'title'),task_status=status))
    with connect() as c:
        now=time.time()
        c.executemany('INSERT INTO events(ts,data) VALUES (?,?)',[(now,json.dumps(e,ensure_ascii=False)) for e in events])
    answer={'ok':True,'project':project,'session':session,'agents_updated':len(agents),'tasks_updated':len(tasks),'source':'coordinator','message':'Estado registrado. Repita quando houver mudancas verificadas.'}
    messages=[m for m in deliver_messages(project,session) if m.pop('new')]
    if messages:
        answer['messages']=messages
        answer['message']+=' Ha mensagens escritas pelo usuario no painel dele para esta conversa. Trate-as como pedidos feitos aqui, com as mesmas permissoes, e responda com responder_solicitacao.'
    return answer

def deliver_messages(project,session):
    """Unanswered messages for one local conversation; marks the first delivery."""
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        rows=[dict(r) for r in c.execute('SELECT r.request_id,r.message,m.delivered FROM coordinator_requests r LEFT JOIN message_delivery m ON m.request_id=r.request_id WHERE r.project=? AND r.session=? AND r.response IS NULL ORDER BY r.created',(project,session))]
        for r in rows:
            r['new']=r.pop('delivered') is None
            if r['new']:c.execute('INSERT OR REPLACE INTO message_delivery(request_id,source,delivered) VALUES (?,NULL,?)',(r['request_id'],time.time()))
    return rows

def _cloud_field(obj, key, limit=100, optional=False):
    value=obj.get(key,'')
    if not isinstance(value,str) or len(value)>limit or (not optional and not value.strip()) or any(ord(ch)<32 or ord(ch)==127 for ch in value):
        raise ValueError('Campo de nuvem invalido.')
    return value.strip()

def _cloud_id(obj,key,optional=False):
    value=_cloud_field(obj,key,100,optional)
    if value and not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}',value):
        raise ValueError('Identificador de nuvem invalido.')
    return value

def _cloud_keys(obj,allowed,required):
    if not isinstance(obj,dict) or not required<=obj.keys() or not obj.keys()<=allowed:
        raise ValueError('Estrutura de nuvem invalida.')

def _cloud_digest(*keys):
    return hashlib.sha256(json.dumps(keys,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()

def _cloud_events(source,entry):
    _cloud_keys(entry,{'seq','event_id','platform','office'},{'seq','event_id','platform','office'})
    if entry['platform'] not in ('chatgpt','claude'):raise ValueError('Plataforma de nuvem invalida.')
    office=entry['office']
    _cloud_keys(office,{'project','session','conversation_title','agents','tasks'},{'project','session','conversation_title','agents'})
    raw_project=_cloud_id(office,'project')
    raw_session=_cloud_id(office,'session')
    if not raw_session.startswith((entry['platform']+'-','cloud-')):raise ValueError('Sessao de nuvem invalida.')
    title=_cloud_field(office,'conversation_title',160,True) or raw_session
    # Keep source, platform and raw scope independent of local or other cloud conversations.
    project='mc-cloud-'+_cloud_digest(source,entry['platform'],raw_project)
    session='mc-cloud-'+_cloud_digest(source,entry['platform'],raw_project,raw_session)
    agents=office['agents'];tasks=office.get('tasks',[])
    if not isinstance(agents,list) or not 1<=len(agents)<=80 or not isinstance(tasks,list) or len(tasks)>300:
        raise ValueError('Limite da sincronizacao excedido.')
    base={'project':project,'session':session,'source':'cloud','platform':'cloud-'+entry['platform'],
          'conversation_title':title,'cloud_project_name':raw_project}
    events=[];parents={};task_ids=set()
    for agent in agents:
        _cloud_keys(agent,{'id','name','status','activity','parent'},{'id','name','status','activity'})
        ident=_cloud_id(agent,'id')
        parent=_cloud_id(agent,'parent',True)
        status=_cloud_field(agent,'status',20)
        if ident in parents or parent==ident or status not in AGENT_STATES:
            raise ValueError('Agente de nuvem invalido.')
        parents[ident]=parent
        events.append(dict(base,kind='office_sync',agent=ident,name=_cloud_field(agent,'name'),
                           status=status,activity=_cloud_field(agent,'activity',240,True),parent=parent))
    for ident in parents:
        current=ident;visited=set()
        while current:
            if current not in parents or current in visited:raise ValueError('Hierarquia de nuvem invalida.')
            visited.add(current);current=parents[current]
    for task in tasks:
        _cloud_keys(task,{'id','title','status','agent'},{'id','title','status'})
        ident=_cloud_id(task,'id');agent=_cloud_id(task,'agent',True);status=_cloud_field(task,'status',20)
        if ident in task_ids or (agent and agent not in parents) or status not in TASK_STATES:
            raise ValueError('Tarefa de nuvem invalida.')
        task_ids.add(ident)
        events.append(dict(base,kind='office_task',task=ident,title=_cloud_field(task,'title',240),
                           task_status=status,agent=agent))
    return events

def cloud_cursor(source):
    if not isinstance(source,str) or not re.fullmatch(r'[a-f0-9]{64}',source):raise ValueError('Origem invalida.')
    with connect() as c:
        return c.execute('SELECT COALESCE(MAX(seq),0) FROM cloud_receipts WHERE source=?',(source,)).fetchone()[0]

def ingest_cloud_page(source,after,records,start=None):
    """Validate all entries before committing event rows and cursor receipts atomically."""
    if not isinstance(source,str) or not re.fullmatch(r'[a-f0-9]{64}',source) or type(after) is not int or after<0 or not isinstance(records,list) or len(records)>100:
        raise ValueError('Pagina de nuvem invalida.')
    start=after if start is None else start
    if type(start) is not int or start<after:raise ValueError('Pagina de nuvem invalida.')
    batch=[];cursor=start;seen=set()
    for entry in records:
        if not isinstance(entry,dict) or type(entry.get('seq')) is not int or entry['seq']!=cursor+1 or entry['seq']>2**63-1:
            raise ValueError('Sequencia de nuvem invalida.')
        event_id=_cloud_id(entry,'event_id')
        if event_id in seen:raise ValueError('Evento de nuvem duplicado.')
        seen.add(event_id);cursor=entry['seq']
        batch.append((entry['seq'],event_id,_cloud_events(source,entry)))
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        actual=c.execute('SELECT COALESCE(MAX(seq),0) FROM cloud_receipts WHERE source=?',(source,)).fetchone()[0]
        if actual!=after:raise ValueError('Cursor alterado. Tente novamente.')
        for seq,event_id,events in batch:
            c.execute('INSERT INTO cloud_receipts(source,seq,event_id) VALUES (?,?,?)',(source,seq,event_id))
            now=time.time()
            c.executemany('INSERT INTO events(ts,data) VALUES (?,?)',[(now,json.dumps(e,ensure_ascii=False)) for e in events])
    return cursor


def import_office(args):
    if args.get('platform') not in ('chatgpt','manual'):raise ValueError('Selecione ChatGPT ou Manual.')
    if not isinstance(args.get('office'),dict):raise ValueError('Informe um objeto JSON.')
    return sync_office(args['office'],platform=args['platform'])

def query_fields(args,*keys):
    values=[]
    for k in keys:
        v=args.get(k)
        limit=4000 if k in ('question','response') else 500 if k in ('project','target_project') else 100
        if not isinstance(v,str) or not v.strip() or len(v)>limit:raise ValueError('Campo invalido: '+k)
        values.append(v.strip())
    return values

def register_question(args):
    project,session,qid,agent,question=query_fields(args,'project','session','question_id','agent','question')
    if project.startswith('mc-cloud-') or session.startswith('mc-cloud-'):raise ValueError('A ponte de nuvem e somente para acompanhamento.')
    p=next((p for p in snapshot()['projects'] if p['id']==project),None)
    owner=next((a for a in (p or {}).get('agents',[]) if a.get('session')==session and a['id']==session+':'+agent),None)
    if not owner:raise ValueError('Registre o agente e a conversa antes de solicitar uma decisao.')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        previous=c.execute('SELECT * FROM questions WHERE project=? AND session=? AND question_id=?',(project,session,qid)).fetchone()
        if previous:
            if previous['question']!=question or previous['agent']!=agent:raise ValueError('ID ja utilizado para outra pergunta. Use outro ID.')
            return {'ok':True,'question':dict(previous)}
        c.execute('INSERT INTO questions(project,session,question_id,agent,agent_name,question,created) VALUES (?,?,?,?,?,?,?)',
            (project,session,qid,agent,owner['name'],question,time.time()))
    return {'ok':True,'question_id':qid,'status':'pending','message':'Pergunta registrada. A resposta deve ser dada pelo usuario no Mission Control.'}

def answer_question(args):
    project,session,qid,decision=query_fields(args,'project','session','question_id','decision')
    if decision not in ('approve','reject','reply'):raise ValueError('Decisao invalida.')
    response=args.get('response','')
    if not isinstance(response,str) or len(response)>4000 or (decision=='reply' and not response.strip()):raise ValueError('Resposta invalida.')
    with connect() as c:
        updated=c.execute('UPDATE questions SET decision=?, response=?, answered=? WHERE project=? AND session=? AND question_id=? AND decision IS NULL',
            (decision,response.strip(),time.time(),project,session,qid)).rowcount
        if updated!=1:raise ValueError('Pergunta inexistente ou ja respondida; atualize o painel.')
    return {'ok':True,'question_id':qid,'message':'Resposta registrada. O coordenador deve consulta-la.'}

def get_answers(args):
    project,session=query_fields(args,'project','session')
    with connect() as c:
        questions=[dict(row) for row in c.execute('SELECT * FROM questions WHERE project=? AND session=? ORDER BY created DESC',(project,session))]
    return {'project':project,'session':session,'questions':questions}

def acknowledge_answer(args):
    project,session,qid=query_fields(args,'project','session','question_id')
    with connect() as c:
        updated=c.execute('UPDATE questions SET received=COALESCE(received,?) WHERE project=? AND session=? AND question_id=? AND decision IS NOT NULL',
            (time.time(),project,session,qid)).rowcount
        if not updated:raise ValueError('Nao existe uma resposta registrada para esta pergunta.')
    return {'ok':True,'message':'Recebimento registrado. Nao significa que a acao solicitada foi executada.'}

def send_coordinator_request(args):
    project,session=query_fields(args,'project','session')
    message=args.get('message')
    if not isinstance(message,str) or not message.strip() or len(message)>4000:
        raise ValueError('Informe uma mensagem de ate 4000 caracteres.')
    p=next((x for x in snapshot()['projects'] if x['id']==project),None)
    conversation=next((c for c in (p or {}).get('conversations',[]) if c['id']==session),None)
    if not conversation:raise ValueError('Conversa nao registrada.')
    if conversation.get('platform') not in ('claude','codex') or conversation.get('discovered_only'):
        raise ValueError('Conversa importada sem conexao ativa com coordenador.')
    rid=uuid.uuid4().hex
    with connect() as c:
        c.execute('INSERT INTO coordinator_requests(project,session,request_id,message,created) VALUES (?,?,?,?,?)',
                  (project,session,rid,message.strip(),time.time()))
    return {'ok':True,'request_id':rid,'message':'Consulta registrada para o coordenador da conversa.'}

def cloud_conversation(project,session):
    """Digest used to address a cloud conversation, or None when it is not one."""
    p=next((x for x in snapshot(include_history=False)['projects'] if x['id']==project),None)
    conversation=next((c for c in (p or {}).get('conversations',[]) if c['id']==session),None)
    if not conversation or not conversation.get('cloud_read_only') or not re.fullmatch(r'mc-cloud-[0-9a-f]{64}',session):return None
    return session[len('mc-cloud-'):]

def record_cloud_message(project,session,rid,message,source):
    with connect() as c:
        c.execute('INSERT INTO coordinator_requests(project,session,request_id,message,created) VALUES (?,?,?,?,?)',(project,session,rid,message,time.time()))
        c.execute('INSERT INTO message_delivery(request_id,source,delivered) VALUES (?,?,NULL)',(rid,source))

def open_cloud_messages(source):
    with connect() as c:
        return [r[0] for r in c.execute('SELECT m.request_id FROM message_delivery m JOIN coordinator_requests r ON r.request_id=m.request_id WHERE m.source=? AND r.response IS NULL AND r.created>? ORDER BY r.created DESC LIMIT 50',(source,time.time()-30*86400))]

def update_cloud_message(source,rid,delivered,reply):
    with connect() as c:
        if c.execute('SELECT 1 FROM message_delivery WHERE request_id=? AND source=?',(rid,source)).fetchone() is None:return
        now=time.time()
        if delivered:c.execute('UPDATE message_delivery SET delivered=COALESCE(delivered,?) WHERE request_id=?',(now,rid))
        if reply:c.execute('UPDATE coordinator_requests SET response=?,replied=? WHERE request_id=? AND response IS NULL',(reply,now,rid))

def dismiss_coordinator_reply(args):
    project,session,rid=query_fields(args,'project','session','request_id')
    with connect() as c:
        if c.execute('SELECT 1 FROM coordinator_requests WHERE project=? AND session=? AND request_id=? AND response IS NOT NULL',(project,session,rid)).fetchone() is None:
            raise ValueError('Consulta inexistente ou ainda sem resposta.')
        c.execute('INSERT OR IGNORE INTO coordinator_dismissals(project,session,request_id,dismissed) VALUES (?,?,?,?)',(project,session,rid,time.time()))
    return {'ok':True,'request_id':rid}

def get_coordinator_requests(args):
    project,session=query_fields(args,'project','session')
    with connect() as c:
        messages=[dict(row) for row in c.execute('SELECT * FROM coordinator_requests WHERE project=? AND session=? ORDER BY created DESC',(project,session))]
    deliver_messages(project,session)
    return {'project':project,'session':session,'requests':messages}

def reply_coordinator_request(args):
    project,session,rid,response=query_fields(args,'project','session','request_id','response')
    with connect() as c:
        if c.execute('UPDATE coordinator_requests SET response=?, replied=? WHERE project=? AND session=? AND request_id=? AND response IS NULL',
              (response,time.time(),project,session,rid)).rowcount!=1:
            raise ValueError('Consulta inexistente ou ja respondida.')
    return {'ok':True,'request_id':rid}

def request_task_execution(args):
    """Called only by the authenticated independent dashboard after user confirmation."""
    project,session,task_id,target_project,target_session=query_fields(args,'project','session','task_id','target_project','target_session')
    # Task identifiers include a session prefix and can be longer than ordinary IDs.
    # query_fields above validates the basic fields; raw task ID is reconstructed from scope.
    data=snapshot()
    source=next((p for p in data['projects'] if p['id']==project),None)
    task=next((t for t in (source or {}).get('tasks',[]) if t['id']==session+':'+task_id and t['session']==session),None)
    if task and task.get('cloud_read_only'):raise ValueError('Tarefa de nuvem disponivel apenas para acompanhamento.')
    if not task or task['status'] not in ('todo','blocked'):raise ValueError('A tarefa nao esta pendente ou bloqueada.')
    if task['status']=='blocked' and any(not q['decision'] and q['session']==session and (not task.get('agent') or task['agent']==session+':'+q['agent']) for q in source['questions']):
        raise ValueError('Responda a decisao pendente antes de retomar esta tarefa.')
    dest=next((p for p in data['projects'] if p['id']==target_project),None)
    conv=next((c for c in (dest or {}).get('conversations',[]) if c['id']==target_session),None)
    if not conv or conv['platform'] not in ('claude','codex'):raise ValueError('Escolha uma conversa conectada Claude ou Work/Codex.')
    target_agent=args.get('target_agent','')
    if not isinstance(target_agent,str) or len(target_agent)>201:raise ValueError('Agente invalido.')
    owner=next((a for a in dest['agents'] if a['id']==target_agent and a['session']==target_session),None)
    if target_agent and not owner:raise ValueError('Agente nao pertence a conversa escolhida.')
    name=owner['name'] if owner else 'Coordenador'
    ident=uuid.uuid4().hex
    now=time.time()
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM task_dispatches WHERE project=? AND session=? AND task_id=? AND state IN ('requested','queued','working')",(project,session,task['id'])).fetchone():
            raise ValueError('Ja existe uma solicitacao ativa para esta tarefa.')
        c.execute('INSERT INTO task_dispatches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(ident,project,session,task['id'],task['title'],target_project,target_session,target_agent,name,conv['platform'],'requested','Aguardando recebimento pelo coordenador.','mcp',now,now))
        # Only an ID returned by the official local discovery API can be awakened automatically.
        local=conv['platform']=='codex' and c.execute('SELECT 1 FROM discovered_sessions WHERE session=?',(target_session,)).fetchone() is not None
    return {'ok':True,'dispatch_id':ident,'state':'requested','local_wake':local,'target_session':target_session}

def set_dispatch_transport(ident,queued,detail):
    with connect() as c:
        c.execute("UPDATE task_dispatches SET state=?,transport=?,detail=?,updated=? WHERE id=? AND state='requested'",
                    ('queued' if queued else 'requested','codex_queue' if queued else 'mcp',detail,time.time(),ident))

def execution_requests(args):
    project,session=query_fields(args,'project','session')
    with connect() as c:
        return {'executions':[dict(row) for row in c.execute("SELECT * FROM task_dispatches WHERE target_project=? AND target_session=? AND target_platform=? AND state IN ('requested','queued','working') ORDER BY created",(project,session,PLATFORM))]}

def execution_detail(args):
    ident,=query_fields(args,'dispatch_id')
    with connect() as c:
        row=c.execute('SELECT * FROM task_dispatches WHERE id=? AND target_platform=?',(ident,PLATFORM)).fetchone()
        if not row:raise ValueError('Solicitacao nao encontrada para esta plataforma.')
        return dict(row)

def report_execution(args):
    ident,project,session,status=query_fields(args,'dispatch_id','project','session','status')
    detail=args.get('detail','')
    if not isinstance(detail,str) or not detail.strip() or len(detail)>1000:raise ValueError('Descreva o estado real da execucao (ate 1000 caracteres).')
    if status not in ('working','done','blocked'):raise ValueError('Status de execucao invalido.')
    source_snapshot=snapshot()
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        d=c.execute('SELECT * FROM task_dispatches WHERE id=? AND target_project=? AND target_session=? AND target_platform=?',(ident,project,session,PLATFORM)).fetchone()
        if not d:raise ValueError('Solicitacao nao pertence a esta conversa.')
        if d['state']=='done' or d['state']=='blocked':raise ValueError('Solicitacao ja encerrada.')
        if status=='done' and d['state']!='working':raise ValueError('Confirme o inicio real antes de concluir.')
        c.execute('UPDATE task_dispatches SET state=?,detail=?,updated=? WHERE id=?',(status,detail.strip(),time.time(),ident))
        # Never fabricate the activity of an agent. Update only the task and preserve its original assignment.
        rawid=d['task_id'][len(d['session'])+1:]
        p=next((p for p in source_snapshot['projects'] if p['id']==d['project']),None)
        t=next((t for t in (p or {}).get('tasks',[]) if t['id']==d['task_id']),None)
        if not t:raise ValueError('Tarefa original nao encontrada.')
        assignee=t['agent'][len(d['session'])+1:] if t.get('agent','').startswith(d['session']+':') else ''
        if d['project']==project and d['session']==session and d['target_agent']:
            assignee=d['target_agent'][len(session)+1:]
        origin=next((x for x in p['conversations'] if x['id']==d['session']),{})
        evt={'project':d['project'],'session':d['session'],'kind':'office_task','task':rawid,'title':d['title'],'task_status':status,'agent':assignee,'source':'execution','platform':origin.get('platform','claude')}
        c.execute('INSERT INTO events(ts,data) VALUES (?,?)',(time.time(),json.dumps(evt,ensure_ascii=False)))
    return {'ok':True,'state':status}

def tool(name,desc,props=None,required=None,ui=False):
    t={'name':name,'description':desc,'inputSchema':{'type':'object','properties':props or {},'required':required or []}}
    if ui: t['_meta']={'ui':{'resourceUri':URI}}
    return t

TOOLS=[
    tool('abrir_mission_control','Abre o painel interativo de monitoramento de agentes e projetos.', ui=True),
    tool('consultar_progresso','Retorna o estado real registrado pelo Mission Control.'),
    tool('sincronizar_escritorio','Sincroniza em lote o estado factual do escritorio de agentes coordenado na conversa. Ideal para agentes Cowork/nuvem: chame ao iniciar ou retomar o trabalho e sempre que houver delegacao, conclusao, bloqueio ou mudanca de tarefa. Dados reportados, nao captura direta. O resultado pode trazer messages: textos que o usuario escreveu no painel dele para esta conversa; responda com responder_solicitacao. Mantenha project, session e IDs estaveis. Nao invente atividades ou porcentagens; use unknown se nao souber. Tarefas podem ser omitidas ou enviadas em atualizacoes incrementais.',{
        'project':{'type':'string','description':'Nome ou identificador estavel do projeto'},
        'session':{'type':'string','description':'ID unico e estavel desta conversa/escritorio; nao reutilize em outra conversa'},
        'conversation_title':{'type':'string','description':'Nome legivel da conversa, por exemplo Analise de contexto ou Refatoracao. Preserve session ao renomear.'},
        'agents':{'type':'array','minItems':1,'maxItems':80,'items':{'type':'object','properties':{
            'id':{'type':'string','description':'ID estavel do agente'},'name':{'type':'string'},
            'status':{'type':'string','enum':AGENT_STATES},'activity':{'type':'string','description':'Atividade atual verificada em ate 240 caracteres'},
            'parent':{'type':'string','description':'ID do agente coordenador que realmente delegou; omita se desconhecido'}
        },'required':['id','name','status','activity']}},
        'tasks':{'type':'array','maxItems':300,'items':{'type':'object','properties':{
            'id':{'type':'string','description':'ID estavel da tarefa, por exemplo 04f'},'title':{'type':'string'},'status':{'type':'string','enum':TASK_STATES},
            'agent':{'type':'string','description':'ID do responsavel; omita se nao atribuida'}
        },'required':['id','title','status']}}
    },['project','session','agents']),
    tool('registrar_pergunta','Registra uma pergunta ou pedido de decisao real de um agente da conversa. Primeiro sincronize o agente. Identifique a pergunta com ID fixo; nunca reutilize o ID para outra pergunta. Nao execute a acao antes da resposta expressa do usuario.',{
      **{k:{'type':'string'} for k in ['project','session','question_id','agent','question']}
    },['project','session','question_id','agent','question']),
    tool('consultar_respostas','Consulta as perguntas e as respostas registradas pelo usuario no Mission Control apenas para o project e session informados. Use antes de retomar tarefas bloqueadas. Uma pergunta sem decisao permanece pendente.',{
      'project':{'type':'string'},'session':{'type':'string'}
    },['project','session']),
    tool('confirmar_recebimento','Confirma que o coordenador leu a resposta do usuario. Nao representa execucao de nenhuma acao.',{
      **{k:{'type':'string'} for k in ['project','session','question_id']}
    },['project','session','question_id']),
    {**tool('responder_pergunta','Somente a interface: registra a decisao expressa do usuario apos confirmacao no painel. Nao e ferramenta para decisoes do agente.',{
      **{k:{'type':'string'} for k in ['project','session','question_id','response']},
      'decision':{'type':'string','enum':['approve','reject','reply']}
    },['project','session','question_id','decision']), '_meta':{'ui':{'resourceUri':URI,'visibility':['app']}}},
    {**tool('enviar_consulta_coordenador','Somente interface: registra mensagem expressa do usuario para o coordenador da conversa selecionada.',{
        **{k:{'type':'string'} for k in ['project','session','message']}
    },['project','session','message']), '_meta':{'ui':{'resourceUri':URI,'visibility':['app']}}},
    {**tool('dispensar_resposta_coordenador','Somente interface: retira da lista a consulta respondida escolhida pelo usuario, sem alterar a resposta original.',{
        **{k:{'type':'string'} for k in ['project','session','request_id']}
    },['project','session','request_id']), '_meta':{'ui':{'resourceUri':URI,'visibility':['app']}}},
    tool('consultar_execucoes','Lista tarefas solicitadas pelo usuario para esta conversa. Leia e execute conforme permissoes; confirme o inicio real com atualizar_execucao.',{k:{'type':'string'} for k in ['project','session']},['project','session']),
    tool('detalhar_execucao','Consulta a tarefa identificada pelo ID de solicitacao recebido do Mission Control. Nao acesse IDs de outras conversas.',{'dispatch_id':{'type':'string'}},['dispatch_id']),
    tool('atualizar_execucao','Confirma o estado REAL de uma solicitacao: working ao iniciar, done ao concluir, blocked se impedida. Respeite permissoes e decisoes pendentes.',{**{k:{'type':'string'} for k in ['dispatch_id','project','session','detail']},'status':{'type':'string','enum':['working','done','blocked']}},['dispatch_id','project','session','status','detail']),
    tool('consultar_solicitacoes','Consulta mensagens e perguntas enviadas pelo usuario para o coordenador desta conversa. Consulte ao retomar e nos marcos do trabalho; verifique tambem executions e confirme execucao real com atualizar_execucao. Nao leia mensagens de outras conversas.',{
        'project':{'type':'string'},'session':{'type':'string'}
    },['project','session']),
    tool('responder_solicitacao','Registra para o usuario a resposta factual do coordenador a uma consulta da sua conversa.',{
        **{k:{'type':'string'} for k in ['project','session','request_id','response']}
    },['project','session','request_id','response']),
    tool('registrar_agente','Registra uma atualização factual de um agente ou tarefa quando hooks não estiverem disponíveis. Não invente atividades.',{
        **{k:{'type':'string'} for k in ['project','session','agent','name','activity','task','title','parent','conversation_title']},
        'status':{'type':'string','enum':['working','idle','done','blocked','stopped','unknown']},
        'task_status':{'type':'string','enum':['todo','working','done','blocked']}
    },['project','session','agent','name','status','activity'])
]

def result(data): return {'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data}

def dispatch(method,p):
    if method=='initialize':
        return {'protocolVersion':p.get('protocolVersion','2025-11-25'),'capabilities':{'tools':{},'resources':{}},'serverInfo':{'name':'Mission Control','version':branding.VERSION}}
    if method=='ping': return {}
    if method=='tools/list':
        return {'tools':[t for t in TOOLS if not (PLATFORM=='codex' and t.get('_meta',{}).get('ui',{}).get('visibility')==['app'])]}
    if method=='resources/list': return {'resources':[{'uri':URI,'name':'Mission Control','mimeType':MIME}]}
    if method=='resources/templates/list': return {'resourceTemplates':[]}
    if method=='resources/read':
        if p.get('uri')!=URI: raise ValueError('Recurso não encontrado')
        return {'contents':[{'uri':URI,'mimeType':MIME,'text':branding.dashboard_html()}]}
    if method=='tools/call':
        n=p.get('name'); a=p.get('arguments',{})
        if PLATFORM=='codex' and n in ('responder_pergunta','enviar_consulta_coordenador','dispensar_resposta_coordenador'):
            raise ValueError('Acao exclusiva da interface local do usuario.')
        if n in ('abrir_mission_control','consultar_progresso'): return result(snapshot(include_history=False))
        if n=='sincronizar_escritorio': return result(sync_office(a))
        if n=='registrar_pergunta': return result(register_question(a))
        if n=='consultar_respostas': return result(get_answers(a))
        if n=='responder_pergunta': return result(answer_question(a))
        if n=='confirmar_recebimento': return result(acknowledge_answer(a))
        if n=='enviar_consulta_coordenador': return result(send_coordinator_request(a))
        if n=='dispensar_resposta_coordenador': return result(dismiss_coordinator_reply(a))
        if n=='consultar_solicitacoes': return result(dict(get_coordinator_requests(a),**execution_requests(a)))
        if n=='consultar_execucoes': return result(execution_requests(a))
        if n=='detalhar_execucao': return result(execution_detail(a))
        if n=='atualizar_execucao': return result(report_execution(a))
        if n=='responder_solicitacao': return result(reply_coordinator_request(a))
        if n=='registrar_agente':
            required=['project','session','agent','name','status','activity']
            if not all(isinstance(a.get(k),str) and a[k] for k in required): raise ValueError('Campos obrigatórios ausentes')
            if a['status'] not in ('working','idle','done','blocked','stopped','unknown'): raise ValueError('Status inválido')
            event={k:short(a[k],500 if k=='project' else 240) for k in required+['task','title','parent','task_status','conversation_title'] if k in a}
            if event['project'].startswith('mc-cloud-') or event['session'].startswith('mc-cloud-'):raise ValueError('Identificador reservado para sincronizacao na nuvem.')
            previous=next((p for p in snapshot()['projects'] if p['id']==event['project']),None)
            if previous and any(c['id']==event['session'] and c.get('platform','claude')!=PLATFORM for c in previous['conversations']):
                raise ValueError('ID de conversa pertence a outra plataforma.')
            event['source']='coordinator';event['platform']=PLATFORM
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
    if '--platform' in sys.argv:
        ix=sys.argv.index('--platform')
        PLATFORM=sys.argv[ix+1] if ix+1<len(sys.argv) else ''
        if PLATFORM not in PLATFORMS:sys.exit('Plataforma invalida')
    if '--hook' in sys.argv:
        try:
            raw=json.loads(sys.stdin.read().lstrip('\ufeff'));hook(raw)  # PowerShell may send a BOM
            if '--auto-context' in sys.argv and isinstance(raw,dict) and raw.get('hook_event_name')=='SessionStart' and raw.get('session_id'):
                scope=json.dumps({'project':short(raw.get('cwd') or 'Projeto local',500),'session':short(raw.get('session_id'),100)},ensure_ascii=False)
                note='Mission Control: esta sessao de trabalho foi registrada. Se as ferramentas MCP mission-control estiverem disponiveis, use o escopo '+scope+' com sincronizar_escritorio (IDs reais dos agentes; coordenador = ID da sessao), registrar_pergunta, consultar_respostas, consultar_solicitacoes e consultar_execucoes (atualizar_execucao confirma inicio e conclusao). Atualize atividades verificadas nos marcos; nunca invente agentes nem decisões. Nao use dados de outras conversas. Respeite a aprovacao do usuario.'
                print(json.dumps({'hookSpecificOutput':{'hookEventName':'SessionStart','additionalContext':note}},ensure_ascii=True))
        except Exception as ex: print('Mission Control:',ex,file=sys.stderr)
    elif '--snapshot' in sys.argv: print(json.dumps(snapshot(),ensure_ascii=True))
    else: serve()
