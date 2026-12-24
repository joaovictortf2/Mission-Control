"""Read-only discovery through the documented local Codex app-server API."""
import json, os, pathlib, queue, shutil, subprocess, threading, time, sqlite3, math, uuid
import server

FLAG=server.ROOT/'work-discovery.flag'
STATUS={'enabled':False,'message':'Descoberta automatica desativada'}
LOCK=threading.Lock()

def executable():
    return shutil.which('codex.exe') or shutil.which('codex.cmd') or shutil.which('codex')

def read_threads(command, timeout=12):
    """Only initialize/initialized/thread/list; never resume or read messages."""
    proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    messages=queue.Queue()
    def reader():
        try:
            for line in proc.stdout:
                try:messages.put(json.loads(line))
                except ValueError:pass
        finally:messages.put(None)
    worker=threading.Thread(target=reader,daemon=True);worker.start()
    deadline=time.monotonic()+timeout
    def send(method,params=None,ident=None):
        msg={'method':method,'params':params or {}}
        if ident is not None:msg['id']=ident
        proc.stdin.write(json.dumps(msg)+'\n');proc.stdin.flush()
    def receive(ident):
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('Tempo limite do Codex')
            try:msg=messages.get(timeout=remaining)
            except queue.Empty:raise TimeoutError('Tempo limite do Codex') from None
            if msg is None:raise RuntimeError('API local indisponivel')
            if isinstance(msg,dict) and msg.get('id')==ident and ('result' in msg or 'error' in msg):
                if 'error' in msg:raise RuntimeError('API local recusou a consulta de metadados')
                return msg['result']
    try:
        send('initialize',{'clientInfo':{'name':'mission_control','title':'Mission Control','version':server.branding.VERSION}},0)
        receive(0);send('initialized')
        items=[];cursor=None
        for ix in range(1,21):
            # Explicitly exclude chat transcripts, CLI batch jobs, subagents and archived threads.
            params={'limit':100,'sourceKinds':['appServer','vscode'],'archived':False,'useStateDbOnly':True,'sortKey':'updated_at'}
            if cursor:params['cursor']=cursor
            send('thread/list',params,ix)
            reply=receive(ix)
            rows=reply.get('data')
            if not isinstance(rows,list):raise RuntimeError('Resposta de metadados invalida')
            for row in rows:
                if not isinstance(row,dict) or row.get('ephemeral'):continue
                ident=row.get('id');cwd=row.get('cwd');name=row.get('name')
                if not isinstance(ident,str) or not ident or len(ident)>100:continue
                if not isinstance(cwd,str) or not cwd or len(cwd)>500:cwd='Work local'
                if not isinstance(name,str) or not name.strip():name=''
                updated=row.get('updatedAt')
                items.append({'session':ident,'project':cwd,'title':name[:160],'updated':float(updated) if isinstance(updated,(int,float)) and math.isfinite(updated) and 0<=updated<=time.time()+86400 else 0})
            next_cursor=reply.get('nextCursor')
            if not next_cursor:return items,True
            if next_cursor==cursor:raise RuntimeError('Paginacao invalida')
            cursor=next_cursor
        return items,False
    finally:
        try:proc.stdin.close()
        except OSError:pass
        try:proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:proc.wait(timeout=2)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        worker.join(timeout=.5)
        if not worker.is_alive():proc.stdout.close()

def refresh():
    if not FLAG.is_file():
        STATUS.update(enabled=False,message='Descoberta automatica desativada')
        return
    if not LOCK.acquire(blocking=False):return
    try:
        STATUS.update(enabled=True,message='Consultando sessoes de trabalho locais...')
        exe=executable()
        if not exe:raise RuntimeError('CLI Codex nao encontrado no PATH')
        try:items,complete=read_threads([exe,'app-server','proxy'],timeout=5)
        except (OSError,RuntimeError,TimeoutError):items,complete=read_threads([exe,'app-server'],timeout=12)
        if not FLAG.is_file():return
        server.store_discovered(items,complete)
        STATUS.update(enabled=True,message=f'{len(items)} sessoes locais identificadas'+('' if complete else ' (limite de consulta atingido)'),updated=time.time())
    except (OSError,RuntimeError,TimeoutError,ValueError,sqlite3.Error):
        STATUS.update(enabled=True,message='Descoberta local indisponivel; registros anteriores preservados')
    finally:LOCK.release()

def watch(stop):
    while not stop.is_set():
        refresh()
        if stop.wait(60):return


# User-initiated conversations are separate from passive discovery. No transcript
# is retrieved for the sidebar, and no cloud session is started implicitly.
ACTIVE_WORKSPACES=set()
WORKSPACE_LOCK=threading.Lock()


class WorkspaceClient:
    def __init__(self, exe, cwd):
        self.proc=subprocess.Popen([exe,'app-server'],cwd=cwd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.messages=queue.Queue();self.buffer=[];self.seq=0
        self.reader=threading.Thread(target=self.read,daemon=True);self.reader.start()
    def read(self):
        try:
            for line in self.proc.stdout:
                try:self.messages.put(json.loads(line))
                except ValueError:pass
        finally:self.messages.put(None)
    def send(self,msg):
        self.proc.stdin.write(json.dumps(msg)+'\n');self.proc.stdin.flush()
    def next(self,timeout):
        try:msg=self.messages.get(timeout=timeout)
        except queue.Empty:raise TimeoutError('Sem resposta do Codex local.') from None
        if msg is None:raise RuntimeError('Conexao com Codex encerrada.')
        return msg
    def call(self,method,params):
        self.seq+=1;ident=self.seq;self.send({'id':ident,'method':method,'params':params})
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            msg=self.next(max(.01,deadline-time.monotonic()))
            if not isinstance(msg,dict):continue
            if msg.get('id')==ident and ('result' in msg or 'error' in msg):
                if 'error' in msg:raise RuntimeError('Codex recusou '+method+'. Confirme login, versao e permissoes no aplicativo original.')
                return msg['result']
            if 'id' in msg and 'method' in msg:self.reject(msg)
            else:self.buffer.append(msg)
        raise TimeoutError('Sem resposta do Codex local.')
    def reject(self,msg):
        # No elevated execution or interactive authorization is silently granted.
        self.send({'id':msg['id'],'error':{'code':-32601,'message':'Aprovacao interativa indisponivel no Mission Control. Use o Codex original.'}})
    def initialize(self):
        self.call('initialize',{'clientInfo':{'name':'mission_control','title':'Mission Control','version':server.branding.VERSION}})
        self.send({'method':'initialized','params':{}})
    def close(self):
        try:self.proc.stdin.close()
        except OSError:pass
        try:self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
        self.reader.join(timeout=1)
        if not self.reader.is_alive():self.proc.stdout.close()


def workspace_event(project,session,status,activity):
    server.record({'project':project,'session':session,'agent':session,'name':'Codex','kind':'workspace_turn',
                   'platform':'codex','source':'app-server','status':status,'activity':activity})


def workspace_turn(client,project,session,ident,message,title):
    reply='';state='failed';started=False
    try:
        prompt=message+'\n\n[Mission Control] Se as ferramentas MCP mission-control estiverem disponiveis, registre o estado real via sincronizar_escritorio, com project='+json.dumps(project,ensure_ascii=False)+', session='+json.dumps(session)+', conversation_title='+json.dumps(title,ensure_ascii=False)+'. Use o ID da sessao para o agente principal. Atualize agentes e tarefas ao mudar de estado; registre perguntas e consulte respostas. Nao invente agentes nem tarefas. Use o mesmo ID de sessao.'
        result=client.call('turn/start',{'threadId':session,'input':[{'type':'text','text':prompt}]})
        turn=result['turn']['id'];started=True
        workspace_event(project,session,'working','Executando a instrução enviada')
        deadline=time.monotonic()+3600*8
        while time.monotonic()<deadline:
            msg=client.buffer.pop(0) if client.buffer else client.next(max(.1,deadline-time.monotonic()))
            if not isinstance(msg,dict):continue
            if 'id' in msg and 'method' in msg:client.reject(msg);continue
            method=msg.get('method');p=msg.get('params') or {}
            if p.get('threadId')!=session:continue
            if p.get('turnId') and p['turnId']!=turn:continue
            if method=='item/completed' and p.get('item',{}).get('type')=='agentMessage':
                text=p['item'].get('text','')
                if isinstance(text,str):reply=text[:30000]
            elif method=='item/started':
                labels={'commandExecution':'Executando comando','fileChange':'Alterando arquivos','mcpToolCall':'Usando ferramenta MCP','webSearch':'Pesquisando','agentMessage':'Preparando resposta','collabAgentToolCall':'Coordenando agentes'}
                activity=labels.get(p.get('item',{}).get('type'))
                if activity:workspace_event(project,session,'working',activity)
            elif method=='turn/completed' and p.get('turn',{}).get('id')==turn:
                state='completed' if p['turn'].get('status')=='completed' else 'failed'
                break
        if state=='failed' and not reply:reply='O Codex não confirmou a conclusão. Consulte a sessão original para detalhes.'
    except (OSError,RuntimeError,ValueError,KeyError,TypeError,TimeoutError):
        reply='A execução não foi confirmada. Verifique o Codex local, autenticação e permissões antes de tentar novamente.'
    finally:
        try:
            if started:workspace_event(project,session,'idle' if state=='completed' else 'unknown','Turno concluído' if state=='completed' else 'Conclusão não confirmada')
            with server.connect() as c:
                c.execute('UPDATE workspace_turns SET reply=?,state=? WHERE id=?',(reply,state,ident))
                c.execute('UPDATE workspace_sessions SET updated=? WHERE session=?',(time.time(),session))
        finally:
            try:client.close()
            finally:
                with WORKSPACE_LOCK:ACTIVE_WORKSPACES.discard(session)


def submit_workspace(args):
    """Only explicitly created sessions accept instructions here; existing external sessions stay monitored."""
    message=args.get('message');session=args.get('session','');title=args.get('title','');project=args.get('project','')
    if not isinstance(message,str) or not 1<=len(message.strip())<=12000:raise ValueError('Digite uma instrução de até 12.000 caracteres.')
    if not isinstance(session,str) or len(session)>100:raise ValueError('Sessão inválida.')
    exe=executable()
    if not exe:raise ValueError('Codex CLI não encontrado no PATH. Instale e autentique o Codex para criar conversas reais.')
    if session:
        with server.connect() as c:row=c.execute('SELECT * FROM workspace_sessions WHERE session=?',(session,)).fetchone()
        if not row:raise ValueError('Somente conversas criadas no Mission Control aceitam instruções diretas.')
        project,title=row['project'],row['title']
    else:
        if not isinstance(project,str) or not project.strip() or len(project)>500 or not isinstance(title,str) or len(title)>160:raise ValueError('Informe a pasta local do projeto e um título válido.')
        path=pathlib.Path(project).expanduser()
        if not path.is_absolute() or not path.is_dir():raise ValueError('Escolha uma pasta local existente (caminho absoluto).')
        project=str(path.resolve());title=title.strip() or message.strip().splitlines()[0][:100]
    if not pathlib.Path(project).is_dir():raise ValueError('A pasta do projeto não existe mais.')
    reservation=session or str(uuid.uuid4())
    with WORKSPACE_LOCK:
        if reservation in ACTIVE_WORKSPACES:raise ValueError('Esta conversa já está executando uma instrução.')
        ACTIVE_WORKSPACES.add(reservation)
    client=None
    try:
        client=WorkspaceClient(exe,project);client.initialize()
        params={'cwd':project,'sandbox':'workspace-write','approvalPolicy':'never','config':{'sandbox_workspace_write.network_access':False}}
        if session:params['threadId']=session
        result=client.call('thread/resume' if session else 'thread/start',params)
        actual=result['thread']['id']
        if not isinstance(actual,str) or not 1<=len(actual)<=100 or (session and actual!=session):raise RuntimeError('Identificador de sessão inválido.')
        # Never launch a turn if the negotiated permissions are not the requested ones.
        sandbox=result.get('sandbox');sandbox_type=sandbox.get('type') if isinstance(sandbox,dict) else sandbox
        if sandbox_type not in ('workspaceWrite','workspace-write','readOnly','read-only') or result.get('approvalPolicy')!='never':
            raise RuntimeError('O Codex não confirmou as permissões solicitadas.')
        if isinstance(sandbox,dict) and sandbox.get('networkAccess') is True:raise RuntimeError('Acesso de rede fora da política solicitada.')
        if result.get('cwd') and os.path.normcase(str(pathlib.Path(result['cwd']).resolve()))!=os.path.normcase(project):raise RuntimeError('Pasta de trabalho diferente da solicitada.')
        session=actual;ident=str(uuid.uuid4());effective='read-only' if sandbox_type in ('readOnly','read-only') else 'workspace-write'
        with WORKSPACE_LOCK:
            ACTIVE_WORKSPACES.discard(reservation);ACTIVE_WORKSPACES.add(session)
        with server.connect() as c:
            c.execute('INSERT OR IGNORE INTO workspace_sessions(session,project,title,updated,sandbox) VALUES (?,?,?,?,?)',(session,project,title,time.time(),effective))
            c.execute('UPDATE workspace_sessions SET sandbox=? WHERE session=?',(effective,session))
            c.execute('INSERT INTO workspace_turns VALUES (?,?,?,?,?,?)',(ident,session,message.strip(),'','running',time.time()))
        threading.Thread(target=workspace_turn,args=(client,project,session,ident,message.strip(),title),daemon=True).start()
        return {'ok':True,'project':project,'session':session}
    except (OSError,RuntimeError,ValueError,KeyError,TypeError,TimeoutError,sqlite3.Error) as e:
        if client:client.close()
        with WORKSPACE_LOCK:ACTIVE_WORKSPACES.discard(reservation);ACTIVE_WORKSPACES.discard(session)
        raise ValueError('Não foi possível abrir a conversa real no Codex local. Confira a versão, login e pasta.') from e


def workspace_history():
    with server.connect() as c:
        return [dict(r) for r in c.execute('SELECT * FROM workspace_turns ORDER BY created DESC LIMIT 300')]


def recover_workspaces():
    # A prior process ending is not evidence that the agent completed its turn.
    with server.connect() as c:
        rows=c.execute("SELECT DISTINCT s.session,s.project FROM workspace_sessions s JOIN workspace_turns t ON t.session=s.session WHERE t.state='running'").fetchall()
        c.execute("UPDATE workspace_turns SET state='unknown',reply='A central foi reiniciada; conclusão não confirmada.' WHERE state='running'")
    existing={(a['session'],p['id']) for p in server.snapshot()['projects'] for a in p['agents'] if a['status']=='working' and a['id']==a['session']+':'+a['session']}
    for row in rows:
        if (row['session'],row['project']) in existing:workspace_event(row['project'],row['session'],'unknown','Central reiniciada; conclusão não confirmada')
