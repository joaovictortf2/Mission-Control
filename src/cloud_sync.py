"""Opt-in, read-only desktop consumer for an explicitly configured HTTPS relay."""
import base64
import ctypes
import hashlib
import hmac
import json
import os
import pathlib
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

import server
import branding

ROOT = branding.DATA_ROOT
SETTINGS = ROOT / 'cloud-connection.json'
MAX_BYTES = 1024 * 1024
INTERVAL = 30
LOCK = threading.RLock()
POLL_LOCK = threading.Lock()
STATE = {'last_success': None, 'message': 'Sincronizacao desativada.', 'sync_state': 'pending'}
_MEMORY = None
_CLIENT = ''
_TENANTS = {}  # Identity already confirmed in this process, by origin and credential digest.
_LOGIN = None
LOGIN_SECONDS = 600
RETRY = {}  # Same text after a failed send keeps its ID, so it can never arrive twice.
MESSAGE_ID = re.compile(r'[0-9a-f]{32}\Z')
TOKEN = re.compile(r'mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}\Z')
TENANT = re.compile(r'[0-9a-f]{32}\Z')
EVENT_ID = re.compile(r'[A-Za-z0-9_.:-]{1,100}\Z')
CODE = re.compile(r'[A-Za-z0-9_-]{43}\Z')
CLIENT = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z')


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


def _client_id():
    if os.name != 'nt':
        return _CLIENT
    try:
        value = json.loads(SETTINGS.read_text(encoding='utf-8')).get('claude_client_id', '')
        return value if isinstance(value, str) and CLIENT.fullmatch(value) else ''
    except (OSError, ValueError, AttributeError):
        return ''


def _save(origin, token, client_id=''):
    global _MEMORY, _CLIENT
    if os.name != 'nt':
        _MEMORY, _CLIENT = (origin, token), client_id
        return
    branding.ensure_data_directory()
    obj = {'origin':origin, 'protected_token':base64.b64encode(_dpapi(token.encode('ascii'))).decode('ascii'),
           'claude_client_id':client_id}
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
        message = STATE['message']
        if conn and message == 'Sincronizacao desativada.':
            message = 'Conexao cadastrada. Aguardando primeira sincronizacao desta sessao.'
        return {'enabled': bool(conn), 'origin': conn[0] if conn else '',
                'last_success': STATE['last_success'], 'message': message,
                'busy': POLL_LOCK.locked(), 'persistent': os.name == 'nt',
                'sync_state': STATE['sync_state'] if conn else 'disconnected',
                'default_origin': branding.CLOUD_ORIGIN, 'claude_client_id': _client_id() if conn else '',
                'login_pending': bool(_LOGIN and _LOGIN['until'] > time.monotonic())}


def _connection_args(args):
    if not isinstance(args, dict) or set(args) != {'origin', 'reader_token'}:
        raise ValueError('Informe apenas a origem e o token de leitura.')
    origin = normalize_origin(args['origin'])
    token = args['reader_token']
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise ValueError('Token de leitura invalido.')
    return origin, token


def _probe(origin, token):
    """Read one bounded authenticated page without importing it or storing credentials."""
    try:
        page = fetch_page(origin, token, 0, 1)
        records = validate_page(page, 0)
        if len(records) > 1:
            raise ValueError('Resposta invalida.')
        for record in records:
            server._cloud_events(_source(origin, page['tenant_id']), record)
    except urllib.error.HTTPError as exc:
        # Only known status codes become fixed messages, never remote bodies/URLs.
        message = {
            401: 'Credencial de leitura recusada ou expirada.',
            403: 'Credencial sem permissao de leitura.',
            429: 'Limite de requisicoes atingido. Aguarde antes de tentar novamente.',
            503: 'API indisponivel ou ainda nao configurada.',
        }.get(exc.code, 'A API nao confirmou a conexao HTTPS.')
        raise ValueError(message) from None
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError('A API nao confirmou uma resposta de leitura valida. Verifique HTTPS, origem e credencial.') from None


def test_connection(args):
    """Explicit preflight: does not alter an existing connection or start polling."""
    try:
        origin, token = _connection_args(args)
        _probe(origin, token)
    except ValueError as exc:
        return {'ok': False, 'message': str(exc)}
    return {'ok': True, 'message': 'API HTTPS e credencial de leitura validadas. Nada foi salvo.'}


def configure(args):
    origin, token = _connection_args(args)
    # Revalidate at save, even if the user already ran a successful preflight.
    _probe(origin, token)
    with LOCK:
        _save(origin, token)
        STATE.update(last_success=None, sync_state='pending', message='Conexao autorizada. Aguardando primeira sincronizacao.')
        return status()


def disconnect(_=None):
    global _MEMORY, _CLIENT
    with LOCK:
        conn = _load()
        SETTINGS.unlink(missing_ok=True)
        _MEMORY, _CLIENT = None, ''
        STATE.update(last_success=None, sync_state='pending', message='Conexao removida deste dispositivo. Registros locais preservados.')
    if conn:
        # Best effort: the local credential is already gone, even if the cloud is unreachable.
        threading.Thread(target=_revoke, args=conn, daemon=True).start()
    return status()


def _revoke(origin, token):
    try:
        _request(origin, '/v1/session', method='DELETE', token=token)
    except (OSError, ValueError):
        pass


def begin_login(port):
    """Open the portal in the user's browser. Only this process keeps the verifier."""
    global _LOGIN
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Porta local invalida.')
    verifier, state = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with LOCK:
        _LOGIN = {'state': state, 'verifier': verifier, 'origin': normalize_origin(branding.CLOUD_ORIGIN),
                  'until': time.monotonic() + LOGIN_SECONDS}
        origin = _LOGIN['origin']
    query = urllib.parse.urlencode({'desktop': port, 'state': state, 'challenge': hashlib.sha256(verifier.encode('ascii')).hexdigest()})
    url = origin + '/oauth/consent/?' + query
    if not webbrowser.open(url):
        raise ValueError('Nao foi possivel abrir o navegador.')
    return status()


def finish_login(query):
    """Loopback return. One-time state ties it to the button clicked in this app."""
    global _LOGIN
    try:
        values = urllib.parse.parse_qs(query, strict_parsing=True, max_num_fields=2)
        if set(values) != {'code', 'state'} or any(len(v) != 1 or not CODE.fullmatch(v[0]) for v in values.values()):
            raise ValueError()
    except ValueError:
        raise ValueError('Retorno invalido. Volte ao Mission Control e clique em Entrar novamente.') from None
    with LOCK:
        login = _LOGIN
        if not login or login['until'] <= time.monotonic() or not hmac.compare_digest(login['state'], values['state'][0]):
            raise ValueError('Este pedido expirou ou nao foi iniciado aqui. Clique em Entrar novamente no Mission Control.')
        _LOGIN = None
    try:
        reply = _request(login['origin'], '/v1/pair/exchange', method='POST',
                         body={'code': values['code'][0], 'verifier': login['verifier']})
        token, client_id = reply['reader_token'], reply.get('claude_client_id', '')
        if not isinstance(token, str) or not TOKEN.fullmatch(token) or not isinstance(client_id, str) or (client_id and not CLIENT.fullmatch(client_id)):
            raise ValueError()
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        raise ValueError('A nuvem nao confirmou a conexao. Clique em Entrar novamente no Mission Control.') from None
    with LOCK:
        _save(login['origin'], token, client_id)
        STATE.update(last_success=None, sync_state='pending', message='Conta conectada. Aguardando primeira sincronizacao.')
    threading.Thread(target=poll, daemon=True).start()
    return status()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, 'Redirect recusado', headers, fp)


def _request(origin, path, method='GET', token=None, body=None):
    # Disable ambient proxy configuration to avoid unrequested credential forwarding.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    headers = {'Accept':'application/json', 'User-Agent':'MissionControl-CloudReader/1'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if body is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(origin + path, headers=headers, method=method,
                                 data=None if body is None else json.dumps(body).encode('utf-8'))
    with opener.open(req, timeout=10) as resp:
        if resp.status not in (200, 201) or resp.headers.get_content_type() != 'application/json':
            raise ValueError('Resposta invalida.')
        size = resp.headers.get('Content-Length')
        if size is not None and int(size) > MAX_BYTES:
            raise ValueError('Resposta muito grande.')
        raw = resp.read(MAX_BYTES+1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Resposta muito grande.')
    return json.loads(raw.decode('utf-8'))


def fetch_page(origin, token, after, limit=100):
    return _request(origin, '/v1/events?after=' + str(after) + '&limit=' + str(limit), token=token)


def page_start(page, after):
    """The cloud prunes old records and states the gap explicitly; silent gaps stay invalid."""
    start = page.get('starts_after', after)
    if type(start) is not int or start < after or ('starts_after' in page and (start == after or not page['events'])):
        raise ValueError('Sequencia invalida.')
    return start


def validate_page(page, after):
    if not isinstance(page, dict) or set(page) - {'starts_after'} != {'tenant_id', 'events', 'next_after'} or not isinstance(page['tenant_id'],str) or not TENANT.fullmatch(page['tenant_id']) or not isinstance(page['events'], list) or len(page['events']) > 100 or type(page['next_after']) is not int:
        raise ValueError('Resposta invalida.')
    cursor = page_start(page, after)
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
            key = hashlib.sha256((origin + '\0' + token).encode('ascii')).digest()
            tenant = _TENANTS.get(key)
            if tenant is None:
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
                server.ingest_cloud_page(source, after, records, page_start(page, after))
                _TENANTS.clear()
                _TENANTS[key] = tenant
                STATE.update(last_success=time.time(), sync_state='ok', message=message)
            _refresh_messages(origin, token, source)
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, server.sqlite3.Error):
            # Never surface transport exceptions, remote messages, request URL or token.
            with LOCK:
                if _load() == conn:
                    STATE.update(sync_state='error', message='Nao foi possivel sincronizar. Verifique a API, a credencial e a conexao.')
        return status()
    finally:
        POLL_LOCK.release()


def send_message(args):
    """User action in the local window. Cloud conversations go through the account; the rest stay on this computer."""
    project, session = server.query_fields(args, 'project', 'session')
    digest = server.cloud_conversation(project, session)
    if digest is None:
        return server.send_coordinator_request(args)
    text = args.get('message')
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 2000:
        raise ValueError('Escreva uma mensagem de ate 2000 caracteres.')
    text = text.strip()
    with LOCK:
        conn = _load()
    if not conn:
        raise ValueError('Entre na sua conta para enviar mensagens a esta conversa.')
    origin, token = conn
    tenant = _TENANTS.get(hashlib.sha256((origin + '\0' + token).encode('ascii')).digest())
    if tenant is None:
        raise ValueError('Aguarde a primeira sincronizacao e tente novamente.')
    source = _source(origin, tenant)
    key = (source, session, text)
    rid = RETRY.setdefault(key, uuid.uuid4().hex)
    try:
        reply = _request(origin, '/v1/messages', method='POST', token=token,
                         body={'id': rid, 'source': source, 'conversation': digest, 'text': text})
        if not isinstance(reply, dict) or reply.get('ok') is not True or reply.get('id') != rid:
            raise ValueError()
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 400:
            raise ValueError('Esta conversa nao pertence a conta conectada agora.') from None
        if exc.code == 507:
            raise ValueError('Ha muitas mensagens aguardando. Espere o Claude ler as anteriores.') from None
        raise ValueError('A nuvem nao confirmou o envio. Tente novamente.') from None
    except (OSError, ValueError, UnicodeError):
        raise ValueError('A nuvem nao confirmou o envio. Tente novamente.') from None
    server.record_cloud_message(project, session, rid, text, source)
    RETRY.pop(key, None)
    return {'ok': True, 'request_id': rid, 'message': 'Mensagem guardada. O Claude recebe quando voltar a trabalhar nesta conversa.'}


def _refresh_messages(origin, token, source):
    ids = server.open_cloud_messages(source)
    if not ids:
        return
    try:
        reply = _request(origin, '/v1/messages/status', method='POST', token=token, body={'ids': ids})
        for item in reply['messages']:
            text = item['reply']
            if not MESSAGE_ID.fullmatch(item['id']) or type(item['delivered']) is not bool or not (
                    text is None or isinstance(text, str) and 0 < len(text) <= 2000):
                raise ValueError()
            if item['id'] in ids:
                server.update_cloud_message(source, item['id'], item['delivered'], text)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError):
        pass  # Status stays as last confirmed; the next cycle tries again.


def _wait_seconds():
    """Check more often only while a recent message waits for the assistant."""
    try:
        with server.connect() as c:
            recent = c.execute('SELECT 1 FROM message_delivery m JOIN coordinator_requests r ON r.request_id=m.request_id '
                               'WHERE m.source IS NOT NULL AND r.response IS NULL AND r.created>? LIMIT 1', (time.time()-900,)).fetchone()
        return 10 if recent else INTERVAL
    except (OSError, server.sqlite3.Error):
        return INTERVAL


def watch(stop_event):
    while not stop_event.is_set():
        poll()
        if stop_event.wait(_wait_seconds()):return
