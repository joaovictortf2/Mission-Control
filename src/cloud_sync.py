"""Opt-in, read-only desktop consumer for an explicitly configured HTTPS relay."""
import base64
import ctypes
import hashlib
import json
import os
import pathlib
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import server

ROOT = pathlib.Path(__file__).resolve().parent
SETTINGS = ROOT / 'cloud-connection.json'
MAX_BYTES = 1024 * 1024
INTERVAL = 30
LOCK = threading.RLock()
POLL_LOCK = threading.Lock()
STATE = {'last_success': None, 'message': 'Sincronizacao desativada.'}
_MEMORY = None
TOKEN = re.compile(r'mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}\Z')
TENANT = re.compile(r'[0-9a-f]{32}\Z')
EVENT_ID = re.compile(r'[A-Za-z0-9_.:-]{1,100}\Z')


def normalize_origin(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or any(ch.isspace() or ord(ch) < 32 for ch in value):
        raise ValueError('Informe o endereco HTTPS do relay.')
    try:
        url = urllib.parse.urlsplit(value)
        port = url.port
        host = url.hostname
        if url.scheme != 'https' or not host or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment or port not in (None, 443):
            raise ValueError()
        # Explicit public-style DNS origin, not raw addresses, loopback, userinfo or paths.
        if not re.fullmatch(r'[A-Za-z0-9.-]+', host) or '..' in host or '.' not in host or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.lower().split('.')) or host.rsplit('.', 1)[-1].isdigit():
            raise ValueError()
        if host.endswith(('.localhost', '.local', '.internal')) or host == 'localhost':
            raise ValueError()
        return 'https://' + host.lower()
    except (ValueError, UnicodeError):
        raise ValueError('Use uma origem HTTPS valida, sem caminho, porta alternativa ou credenciais.') from None


def _dpapi(value, decrypt=False):
    """Protect using current Windows user DPAPI; no plaintext fallback."""
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.c_void_p)]
    buffer = ctypes.create_string_buffer(value)
    inp, out = Blob(len(value), ctypes.cast(buffer, ctypes.c_void_p)), Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    free = ctypes.WinDLL('kernel32', use_last_error=True).LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    if not fn(ctypes.byref(inp), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError('Nao foi possivel proteger a credencial.')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        free(out.pbData)


def _load():
    if os.name != 'nt':
        return _MEMORY
    try:
        obj = json.loads(SETTINGS.read_text(encoding='utf-8'))
        origin = normalize_origin(obj['origin'])
        token = _dpapi(base64.b64decode(obj['protected_token'], validate=True), decrypt=True).decode('ascii')
        if not TOKEN.fullmatch(token):
            return None
        return origin, token
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        return None


def _save(origin, token):
    global _MEMORY
    if os.name != 'nt':
        _MEMORY = (origin, token)
        return
    obj = {'origin':origin, 'protected_token':base64.b64encode(_dpapi(token.encode('ascii'))).decode('ascii')}
    temp = SETTINGS.with_name(SETTINGS.name + '.tmp')
    try:
        temp.write_text(json.dumps(obj), encoding='utf-8')
        os.replace(temp, SETTINGS)
    finally:
        temp.unlink(missing_ok=True)


def _source(origin, tenant):
    # Stable for token rotation, unique per origin and authenticated tenant.
    return hashlib.sha256(('mc-cloud-v1\0' + origin + '\0' + tenant).encode('ascii')).hexdigest()


def status(_=None):
    with LOCK:
        conn = _load()
        return {'enabled': bool(conn), 'origin': conn[0] if conn else '',
                'last_success': STATE['last_success'], 'message': STATE['message'],
                'busy': POLL_LOCK.locked(), 'persistent': os.name == 'nt'}


def configure(args):
    if not isinstance(args, dict) or set(args) != {'origin', 'reader_token'}:
        raise ValueError('Informe apenas a origem e o token de leitura.')
    origin = normalize_origin(args['origin'])
    token = args['reader_token']
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise ValueError('Token de leitura invalido.')
    # Validate ownership/scope and response before replacing any saved connection.
    try:
        validate_page(fetch_page(origin, token, 0, 1), 0)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError('O relay nao confirmou a credencial de leitura.') from None
    with LOCK:
        _save(origin, token)
        STATE.update(last_success=None, message='Conexao autorizada. Aguardando primeira sincronizacao.')
        return status()


def disconnect(_=None):
    global _MEMORY
    with LOCK:
        SETTINGS.unlink(missing_ok=True)
        _MEMORY = None
        STATE.update(last_success=None, message='Conexao removida deste dispositivo. Registros locais preservados.')
        return status()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, 'Redirect recusado', headers, fp)


def fetch_page(origin, token, after, limit=100):
    # Disable ambient proxy configuration to avoid unrequested credential forwarding.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    req = urllib.request.Request(origin + '/v1/events?after=' + str(after) + '&limit=' + str(limit),
                                 headers={'Authorization':'Bearer '+token, 'Accept':'application/json',
                                          'User-Agent':'MissionControl-CloudReader/1'})
    with opener.open(req, timeout=10) as resp:
        if resp.status != 200 or resp.headers.get_content_type() != 'application/json':
            raise ValueError('Resposta invalida.')
        size = resp.headers.get('Content-Length')
        if size is not None and int(size) > MAX_BYTES:
            raise ValueError('Resposta muito grande.')
        body = resp.read(MAX_BYTES+1)
        if len(body) > MAX_BYTES:
            raise ValueError('Resposta muito grande.')
    return json.loads(body.decode('utf-8'))


def validate_page(page, after):
    if not isinstance(page, dict) or set(page) != {'tenant_id', 'events', 'next_after'} or not isinstance(page['tenant_id'],str) or not TENANT.fullmatch(page['tenant_id']) or not isinstance(page['events'], list) or len(page['events']) > 100 or type(page['next_after']) is not int:
        raise ValueError('Resposta invalida.')
    cursor = after
    seen = set()
    for evt in page['events']:
        if not isinstance(evt, dict) or set(evt) != {'seq','event_id','platform','office'} or type(evt['seq']) is not int or evt['seq'] != cursor+1 or evt['seq'] > (2**63-1):
            raise ValueError('Sequencia invalida.')
        if not isinstance(evt['event_id'], str) or not EVENT_ID.fullmatch(evt['event_id']) or evt['event_id'] in seen or evt['platform'] not in ('chatgpt','claude') or not isinstance(evt['office'], dict):
            raise ValueError('Evento invalido.')
        seen.add(evt['event_id'])
        cursor = evt['seq']
    if page['next_after'] != cursor:
        raise ValueError('Cursor invalido.')
    return page['events']


def poll(_=None):
    if not POLL_LOCK.acquire(blocking=False):
        return status()
    try:
        with LOCK:
            conn = _load()
        if not conn:
            return status()
        origin, token = conn
        message = 'Sincronizacao concluida.'
        try:
            identity = fetch_page(origin, token, 0, 1)
            validate_page(identity, 0)
            tenant = identity['tenant_id']
            source = _source(origin, tenant)
            after = server.cloud_cursor(source)
            page = fetch_page(origin, token, after)
            records = validate_page(page, after)
            if page['tenant_id'] != tenant:
                raise ValueError('Origem alterada.')
            with LOCK:
                # A user may disconnect/replace the connection during the network request.
                if _load() != conn:
                    return status()
                server.ingest_cloud_page(source, after, records)
                STATE.update(last_success=time.time(), message=message)
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, server.sqlite3.Error):
            # Never surface transport exceptions, remote messages, request URL or token.
            with LOCK:
                if _load() == conn:
                    STATE['message'] = 'Nao foi possivel sincronizar. Verifique o relay, o token e a conexao.'
        return status()
    finally:
        POLL_LOCK.release()


def watch(stop_event):
    while not stop_event.is_set():
        poll()
        if stop_event.wait(INTERVAL):return
