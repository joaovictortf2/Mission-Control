"""Read-only discovery through the documented local Codex app-server API."""
import json, os, pathlib, queue, shutil, subprocess, threading, time, sqlite3, math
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
        send('initialize',{'clientInfo':{'name':'mission_control','title':'Mission Control','version':'1.7.0'}},0)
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
