"""Explicit, non-destructive first-run SQLite migration for the future MSI app.

Only the existing stable MissionControlClaude database is eligible. Credentials,
runtime state, integrations, browser profiles and executable files are excluded.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import tempfile
import time

DB_NAME = 'mission-control.sqlite3'
BACKUP_NAME = 'legacy-migration-backup.sqlite3'
UPDATE_WINDOW = 600
TABLES = frozenset({'events','questions','coordinator_requests','coordinator_dismissals',
                    'task_dispatches','discovered_sessions','workspace_sessions','workspace_turns',
                    'cloud_receipts','imported_history'})


def plain_path(path):
    """Reject link/reparse components before touching any migration path."""
    for part in (path, *path.parents):
        if part.is_symlink() or (part.exists() and getattr(part.lstat(),'st_file_attributes',0) & 0x400):
            raise ValueError('A migracao nao aceita links ou pontos de reanalise.')
    return path


def locations(localappdata, data):
    base=Path(localappdata)
    if not base.is_absolute() or Path(data) != base/'MissionControl'/'Data':
        raise ValueError('Diretorio de migracao invalido.')
    old=plain_path(base/'MissionControlClaude')
    new=plain_path(Path(data))
    return old,new


def offer_needed(localappdata, data):
    old,new=locations(localappdata,data)
    source=plain_path(old/DB_NAME)
    target=plain_path(new/DB_NAME)
    return source.is_file() and not target.exists()


def validate_snapshot(db):
    db.execute('PRAGMA trusted_schema=OFF')
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('Banco legado nao passou na verificacao de integridade.')
    objects=db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE substr(name,1,7) <> 'sqlite_'").fetchall()
    tables={name for kind,name,_,_ in objects if kind=='table'}
    if 'events' not in tables or not tables <= TABLES:
        raise ValueError('Esquema do banco legado nao reconhecido.')
    if any(kind not in ('table','index') or (kind=='table' and name not in TABLES) or
           (kind=='index' and owner not in TABLES) or
           (kind=='table' and 'VIRTUAL TABLE' in (sql or '').upper())
           for kind,name,owner,sql in objects):
        raise ValueError('Banco legado possui objetos nao reconhecidos.')
    event_columns={row[1] for row in db.execute('PRAGMA table_info(events)')}
    if not {'id','ts','data'} <= event_columns:
        raise ValueError('Tabela de eventos invalida.')
    return {name:db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in sorted(tables)}


def legacy_service_running(state):
    """Tell a live legacy service from a marker left by a crash or power loss.

    The service keeps its loopback port open for its whole life, so only an
    actively refused connection proves that it ended. Anything unclear (bad
    marker, timeout, any listener on the port) counts as running.
    """
    if not state.exists():return False
    try:
        port=json.loads(state.read_text(encoding='utf-8'))['port']
    except (OSError,ValueError,KeyError,TypeError):return True
    if type(port) is not int or not 1024<=port<=65535:return True
    try:
        # Windows retries a refused loopback connection for about two seconds.
        with socket.create_connection(('127.0.0.1',port),timeout=10):return True
    except ConnectionRefusedError:return False
    except OSError:return True


def publish_exclusive(source,target):
    """No replacement; Windows rename fails if destination already exists."""
    if os.name=='nt':
        os.rename(source,target)
    else:
        os.link(source,target)


def migrate(localappdata, data, *, confirmed=False):
    if confirmed is not True:
        raise ValueError('A migracao exige confirmacao explicita.')
    old,new=locations(localappdata,data)
    source=plain_path(old/DB_NAME)
    target=plain_path(new/DB_NAME)
    backup=plain_path(new/BACKUP_NAME)
    if not source.is_file():raise ValueError('Banco da instalacao antiga nao encontrado.')
    if target.exists() or backup.exists():raise FileExistsError('Ja existem dados ou backup no destino. Nenhum dado sera sobrescrito.')
    # The legacy updater closes the port while it replaces program files (about
    # two minutes at most). An older marker is a leftover: that installation can
    # no longer open, so it must not keep the user's data out of reach.
    update=plain_path(old/'update-in-progress.json')
    if update.exists() and time.time()-update.stat().st_mtime<UPDATE_WINDOW:
        raise ValueError('A central anterior esta sendo atualizada. Aguarde 10 minutos e tente migrar novamente.')
    # The marker survives a crash; never remove it from the old installation.
    if legacy_service_running(plain_path(old/'window-state.json')):
        raise ValueError('Feche completamente a central anterior e aguarde o servico terminar antes de migrar. Se ela ja estiver fechada, reinicie o computador e tente novamente.')
    for suffix in ('-wal','-shm','-journal'):
        plain_path(old/(DB_NAME+suffix))
    new.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.migration-',dir=new) as directory:
        tmp=Path(directory)
        snapshot=tmp/'snapshot.sqlite3'
        staged=tmp/'target.sqlite3'
        # Both files are independent snapshots; the original remains in place.
        # SQLite backup includes any committed WAL records.
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=5)) as src:
            src.execute('PRAGMA query_only=ON')
            src.execute('PRAGMA trusted_schema=OFF')
            with closing(sqlite3.connect(snapshot)) as dst:
                deadline=time.monotonic()+120
                def progress(*_):
                    if time.monotonic()>deadline:raise TimeoutError('Tempo limite para copiar o banco excedido.')
                try:src.backup(dst,pages=128,sleep=.05,progress=progress)
                except sqlite3.OperationalError as exc:
                    # A write cut short leaves a journal that only a writable
                    # connection can undo; the original is never opened for writing.
                    journal=old/(DB_NAME+'-journal')
                    if journal.exists() and journal.stat().st_size:
                        raise ValueError('O banco anterior foi interrompido durante uma gravacao. Abra a central anterior uma vez para recupera-lo, feche-a e tente migrar novamente.') from exc
                    raise
                dst.execute('PRAGMA journal_mode=DELETE')
                counts=validate_snapshot(dst)
        shutil.copyfile(snapshot,staged)
        # Preserve history but don't replay commands or claim an old agent is
        # still active. The independent backup is the exact original snapshot.
        with closing(sqlite3.connect(staged)) as working:
            working.execute('PRAGMA trusted_schema=OFF')
            if 'task_dispatches' in counts:
                working.execute("UPDATE task_dispatches SET state='blocked', detail='Migrado; confirme uma nova execucao manualmente.', updated=? WHERE state IN ('requested','queued','working')",(time.time(),))
            if 'workspace_turns' in counts:
                working.execute("UPDATE workspace_turns SET state='unknown' WHERE state='running'")
            working.commit()
        with closing(sqlite3.connect(staged.as_uri()+'?mode=ro',uri=True)) as check:
            if validate_snapshot(check)!=counts:raise ValueError('Verificacao da copia de migracao falhou.')
        # Exclusive publication never overwrites an existing directory entry,
        # even if another launch created a database after our initial check.
        # Separate source files avoid making the backup and working DB aliases.
        plain_path(new);plain_path(backup);plain_path(target)
        publish_exclusive(snapshot,backup)
        try:
            publish_exclusive(staged,target)
        except OSError:
            # The independently validated backup stays available for recovery.
            raise
    return {'tables':counts,'backup':str(backup),'database':str(target),'legacy_preserved':True}


def start_empty(localappdata,data,*,confirmed=False):
    """Reserve a new DB only after explicit decision not to import existing data."""
    if confirmed is not True:raise ValueError('A criacao de banco vazio exige confirmacao.')
    _,new=locations(localappdata,data)
    new.mkdir(parents=True,exist_ok=True)
    target=plain_path(new/DB_NAME)
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)


def ask_first_launch(localappdata,data):
    """MSI runtime only, before the local service is started and opens SQLite."""
    if not offer_needed(localappdata,data):return True
    import tkinter as tk
    from tkinter import messagebox
    root=tk.Tk();root.withdraw()
    try:
        decision=messagebox.askyesnocancel('Mission Control - migracao de dados',
            'Encontramos uma instalacao anterior. Deseja copiar os projetos, conversas e historico, mantendo o original e um backup?\n\n'
            'Credenciais, hooks e preferencias de inicializacao nao serao copiados. Reconecte suas plataformas depois.\n\n'
            'Sim: migrar agora. Nao: iniciar sem dados antigos. Cancelar: decidir depois.',parent=root)
        if decision is None:return False
        try:
            if decision:
                migrate(localappdata,data,confirmed=True)
                messagebox.showinfo('Mission Control','Migracao concluida. Banco anterior e backup preservados.',parent=root)
            elif messagebox.askyesno('Iniciar sem dados antigos?',
                     'O banco anterior continuara intacto. A importacao automatica nao estara disponivel depois de criar um banco novo. Confirma?',parent=root):
                start_empty(localappdata,data,confirmed=True)
            else:return False
        except (OSError,ValueError,sqlite3.Error) as exc:
            messagebox.showerror('Migracao nao concluida',str(exc)+'\nNenhum banco existente foi sobrescrito.',parent=root)
            return False
        return True
    finally:
        root.destroy()
