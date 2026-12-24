"""Instala, usa, repara, atualiza e remove o MSI de teste em uma maquina descartavel.

Mexe no perfil do usuario. So roda com MC_MAQUINA_DESCARTAVEL=1 e recusa um
perfil que ja tenha Mission Control. Usa apenas dados ficticios.
"""
import ctypes
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'dist' / 'msi'
LOCAL = Path(os.environ['LOCALAPPDATA'])
APP = LOCAL / 'MissionControl' / 'App'
DATA = LOCAL / 'MissionControl' / 'Data'
OLD = LOCAL / 'MissionControlClaude'
DB = 'mission-control.sqlite3'
UPGRADE_CODE = '{AF8AB65B-5B01-4F78-B05E-7141BBF0D4F6}'
SHOTS = OUT / 'telas'
user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
user32.FindWindowW.restype = ctypes.c_void_p
user32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
user32.FindWindowExW.restype = ctypes.c_void_p
user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.IsWindow.argtypes = [ctypes.c_void_p]
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]


def ok(condition, text):
    print(('OK    ' if condition else 'FALHA ') + text, flush=True)
    if not condition:
        raise SystemExit(1)


def msi(*args, expect=(0,)):
    log = OUT / 'msiexec.log'
    code = subprocess.run(['msiexec.exe', *map(str, args), '/qn', '/norestart', '/l*v', str(log)], timeout=300).returncode
    if code not in expect:
        print(log.read_text(encoding='utf-16', errors='replace')[-6000:])
    ok(code in expect, f'msiexec {args[0]} {Path(str(args[1])).name}: retorno {code}')


def registered():
    """Versoes instaladas para este usuario, segundo o proprio Windows Installer."""
    lib = ctypes.WinDLL('msi.dll')
    found, index = [], 0
    code = ctypes.create_unicode_buffer(39)
    while lib.MsiEnumRelatedProductsW(UPGRADE_CODE, 0, index, code) == 0:
        values = {}
        for name in ('VersionString', 'AssignmentType', 'InstalledProductName'):
            text, size = ctypes.create_unicode_buffer(200), ctypes.c_uint(200)
            lib.MsiGetProductInfoW(code, name, text, ctypes.byref(size))
            values[name] = text.value
        ok(values['AssignmentType'] == '0' and values['InstalledProductName'] == 'Mission Control', f'instalado so para o usuario {values}')
        found.append(values['VersionString'])
        index += 1
    return found


def shortcuts():
    script = "[Environment]::GetFolderPath('Desktop');[Environment]::GetFolderPath('Programs')"
    folders = subprocess.run(['powershell.exe', '-NoProfile', '-Command', script], capture_output=True, text=True, check=True).stdout.split('\n')
    return [Path(f.strip()) / 'Mission Control.lnk' for f in folders if f.strip()]


def shot(name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(SHOTS / f'{name}.png')
    except Exception as exc:
        print('sem captura de tela:', exc)


def window_text(window):
    parts, child = [], None
    while True:
        child = user32.FindWindowExW(window, child, 'Static', None)
        if not child:
            return ' '.join(' '.join(parts).split())
        text = ctypes.create_unicode_buffer(1000)
        user32.GetWindowTextW(child, text, 1000)
        parts.append(text.value)


def answer(title, command, name):
    for _ in range(120):
        window = user32.FindWindowW(None, title)
        if window:
            time.sleep(1)
            shot(name)
            print('      janela:', window_text(window), flush=True)
            # Caixa so com OK nao aceita IDOK por mensagem; fechar equivale a OK.
            user32.PostMessageW(window, *((0x0111, command, 0) if command else (0x0010, 0, 0)))
            for _ in range(20):
                if not user32.IsWindow(window):
                    return True
                time.sleep(.25)
            return False
        time.sleep(.5)
    shot(name + '-ausente')
    return False


def state():
    for _ in range(60):
        try:
            return json.loads((DATA / 'window-state.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            time.sleep(.5)
    shot('servico-ausente')
    print(subprocess.run(['tasklist.exe', '/V', '/FI', 'IMAGENAME eq MissionControl.exe'], capture_output=True, text=True, errors='replace').stdout)
    print([p.name for p in DATA.glob('*')] if DATA.exists() else 'sem pasta de dados')
    ok(False, 'servico local iniciou')


def request(info, path, token=True, body=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + info['token']
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", data=body, headers=headers), timeout=15) as r:
            return r.status, r.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        return exc.code, ''


def progress(info):
    status, body = request(info, '/api', body=json.dumps({'name': 'consultar_progresso', 'arguments': {}}).encode())
    ok(status == 200, 'painel consulta o servico')
    return [p['name'] for p in json.loads(body)['structuredContent']['projects']]


def stop():
    for name in ('MissionControl.exe', 'msedge.exe'):
        subprocess.run(['taskkill.exe', '/F', '/T', '/IM', name], capture_output=True)
    time.sleep(3)


def seed_legacy():
    OLD.mkdir()
    for name in ('server.py', 'branding.py', 'history_import.py'):
        shutil.copyfile(ROOT / 'src' / name, OLD / name)
    code = ("import server;server.sync_office({'project':'projeto-antigo','session':'s1','conversation_title':'Conversa ficticia',"
            "'agents':[{'id':'a','name':'Coordenador','status':'idle','activity':'Teste'}],'tasks':[]})")
    subprocess.run([sys.executable, '-c', code], cwd=OLD, check=True)
    # Sobra de uma queda de energia: porta que ninguem usa.
    (OLD / 'window-state.json').write_text(json.dumps({'port': 1025, 'token': 'x' * 64, 'pid': 1}))


def mcp(*calls):
    lines = [{'jsonrpc': '2.0', 'id': 0, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'teste', 'version': '1'}}}]
    lines += [{'jsonrpc': '2.0', 'id': i, 'method': 'tools/call', 'params': {'name': n, 'arguments': a}} for i, (n, a) in enumerate(calls, 1)]
    result = subprocess.run([str(APP / 'MissionControlMCP.exe')], input='\n'.join(json.dumps(x) for x in lines) + '\n',
                            capture_output=True, text=True, encoding='utf-8', timeout=60)
    return [json.loads(x) for x in result.stdout.splitlines()]


def main():
    if os.environ.get('MC_MAQUINA_DESCARTAVEL') != '1':
        raise SystemExit('Este teste so roda em maquina descartavel.')
    if OLD.exists() or (LOCAL / 'MissionControl').exists():
        raise SystemExit('Ja existe Mission Control neste perfil. Nada foi alterado.')
    first, second = (OUT / f'MissionControl-{v}-teste.msi' for v in sys.argv[1:3])

    print('\n== Instalacao')
    seed_legacy()
    original = (OLD / DB).read_bytes()
    msi('/i', first)
    ok((APP / 'MissionControl.exe').is_file() and (APP / 'MissionControlMCP.exe').is_file(), 'programas instalados')
    ok(not DATA.exists(), 'instalador nao cria nem toca em dados')
    ok(registered() == [sys.argv[1]], f'registrado uma vez no Windows {registered()}')
    links = shortcuts()
    ok(len(links) == 2 and all(x.is_file() for x in links), 'atalhos na area de trabalho e no menu Iniciar')
    installed = {p.relative_to(APP).as_posix() for p in APP.rglob('*') if p.is_file()}
    ok(installed == set(json.loads((OUT / 'inventario.json').read_text(encoding='utf-8'))), f'{len(installed)} arquivos, iguais ao inventario')

    print('\n== Primeira abertura e migracao')
    subprocess.Popen([str(APP / 'MissionControl.exe')], cwd=APP)
    ok(answer('Mission Control - migracao de dados', 6, '1-migracao'), 'pergunta antes de migrar')
    ok(answer('Mission Control', None, '2-migrado'), 'avisa que terminou')
    info = state()
    ok(request(info, '/health')[0] == 200, 'servico responde com token')
    ok(request(info, '/api', token=False, body=b'{}')[0] == 403, 'servico recusa acesso sem token')
    ok('const MSI_INSTALL=true;' in request(info, '/')[1], 'painel em modo MSI')
    ok('projeto-antigo' in progress(info), 'projeto antigo aparece no painel')
    ok((OLD / DB).read_bytes() == original, 'banco antigo intacto')
    ok((DATA / 'legacy-migration-backup.sqlite3').is_file(), 'backup criado')
    time.sleep(10)
    shot('3-painel')

    print('\n== Servidor MCP')
    replies = mcp(('sincronizar_escritorio', {'project': 'projeto-novo', 'session': 's2', 'conversation_title': 'Ação e coração',
                   'agents': [{'id': 'b', 'name': 'Revisão', 'status': 'working', 'activity': 'Teste do MCP'}]}))
    ok(len(replies) == 2 and all('result' in r for r in replies), 'inicia e registra um agente')
    ok('projeto-novo' in progress(info), 'registro do MCP aparece no painel')
    stop()

    print('\n== Reparo')
    (APP / 'MissionControlMCP.exe').unlink()
    msi('/fa', first)
    ok((APP / 'MissionControlMCP.exe').is_file(), 'arquivo apagado foi restaurado')

    print('\n== Atualizacao com o programa aberto')
    subprocess.Popen([str(APP / 'MissionControl.exe'), '--serve'], cwd=APP)
    time.sleep(8)
    msi('/i', second, expect=(0, 3010))
    stop()
    ok(registered() == [sys.argv[2]], f'uma unica versao registrada {registered()}')
    ok((APP / 'MissionControl.exe').is_file(), 'programa presente apos atualizar')
    subprocess.Popen([str(APP / 'MissionControl.exe'), '--serve'], cwd=APP)
    time.sleep(8)
    names = progress(state())
    ok({'projeto-antigo', 'projeto-novo'} <= set(names), 'dados preservados na atualizacao')
    stop()
    msi('/i', first, expect=(1603, 1638))
    ok(registered() == [sys.argv[2]], 'versao mais antiga e recusada')

    print('\n== Remocao')
    msi('/x', second)
    left = [str(p.relative_to(APP)) for p in APP.rglob('*')] if APP.exists() else []
    ok(not left, f'nenhum arquivo do programa sobrou {left[:5]}')
    ok(not registered() and not any(x.exists() for x in links), 'registro e atalhos removidos')
    with closing(sqlite3.connect(DATA / DB)) as db:
        ok(db.execute('PRAGMA integrity_check').fetchone() == ('ok',), 'dados do usuario continuam no computador')
    ok((OLD / DB).read_bytes() == original, 'instalacao antiga intacta')
    print('\nCiclo completo aprovado.')


if __name__ == '__main__':
    main()
