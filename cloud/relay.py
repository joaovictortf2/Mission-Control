"""Mission Control cloud relay preview. Metadata only; no password/login database.

Serve behind a trusted HTTPS reverse proxy; the Python server binds loopback only.
Use offline provision/revoke commands to manage scoped, high-entropy credentials.
"""
import argparse
import collections
import contextlib
import hashlib
import hmac
import json
import os
import pathlib
import re
import secrets
import sqlite3
import stat
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

MAX_BODY = 256 * 1024
MAX_RESPONSE = 1024 * 1024
MAX_EVENTS_PER_TENANT = 10000
MAX_TENANT_BYTES = 100 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9_.:-]{1,100}\Z")
TOKEN = re.compile(r"mc1\.([a-f0-9]{24})\.([A-Za-z0-9_-]{43})\Z")
TENANT = re.compile(r"[a-f0-9]{32}\Z")
AGENT_STATES = ("working", "idle", "done", "blocked", "stopped", "unknown")
TASK_STATES = ("todo", "working", "done", "blocked")
PROTOCOLS = ("2025-03-26", "2025-06-18", "2025-11-25")


class ApiError(Exception):
    def __init__(self, status, public_message):
        super().__init__(public_message)
        self.status = status
        self.public_message = public_message


def fail(message="Invalid metadata"):
    raise ApiError(400, message)


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid number")))
    except (ValueError, UnicodeError, RecursionError):
        fail("Invalid JSON")


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def keys(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        fail()


def ident(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        fail("Invalid stable identifier")
    return value


def label(value, limit, allow_empty=False):
    if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()):
        fail()
    if any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        fail()
    return value.strip()


def state(value, allowed):
    if value not in allowed or not isinstance(value, str):
        fail()
    return value


def validate_event(raw):
    keys(raw, ("event_id", "platform", "office"))
    event_id = ident(raw["event_id"])
    platform = state(raw["platform"], ("chatgpt", "claude"))
    office = raw["office"]
    keys(office, ("project", "session", "agents"), ("conversation_title", "tasks"))
    project, session = ident(office["project"]), ident(office["session"])
    if not session.startswith((platform + "-", "cloud-")):
        fail("Cloud session requires platform prefix")
    title = label(office.get("conversation_title", ""), 160, True)
    agents, tasks = office["agents"], office.get("tasks", [])
    if not isinstance(agents, list) or not 1 <= len(agents) <= 80 or not isinstance(tasks, list) or len(tasks) > 300:
        fail("Invalid snapshot size")
    normalized_agents, normalized_tasks, parents = [], [], {}
    task_ids = set()
    for a in agents:
        keys(a, ("id", "name", "status", "activity"), ("parent",))
        aid = ident(a["id"])
        if aid in parents:
            fail("Duplicate agent")
        parent = a.get("parent", "")
        if parent != "":
            parent = ident(parent)
        parents[aid] = parent
        record = {"id": aid, "name": label(a["name"], 100), "status": state(a["status"], AGENT_STATES),
                  "activity": label(a["activity"], 240)}
        if "parent" in a:
            record["parent"] = parent
        normalized_agents.append(record)
    for aid in parents:
        visited = set()
        node = aid
        while node:
            if node in visited or node not in parents:
                fail("Invalid agent hierarchy")
            visited.add(node)
            node = parents[node]
    for t in tasks:
        keys(t, ("id", "title", "status"), ("agent",))
        tid, owner = ident(t["id"]), t.get("agent", "")
        if tid in task_ids:
            fail("Duplicate task")
        if owner != "" and ident(owner) not in parents:
            fail("Unknown task owner")
        task_ids.add(tid)
        record = {"id": tid, "title": label(t["title"], 240), "status": state(t["status"], TASK_STATES)}
        if "agent" in t:
            record["agent"] = owner
        normalized_tasks.append(record)
    return {"event_id": event_id, "platform": platform,
            "office": {"project": project, "session": session, "conversation_title": title,
                       "agents": normalized_agents, "tasks": normalized_tasks}}


class Store:
    """Credentials and physically separate tenant event databases.

    Auth DB contains token IDs, keyed digests and scopes only, never bearer secrets.
    Tenant database path is derived only from a server-minted authenticated tenant ID.
    There is no tenant selector on any HTTP endpoint.
    """
    def __init__(self, path):
        self.root = pathlib.Path(path).resolve()
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        if os.name != "nt" and stat.S_IMODE(self.root.stat().st_mode) & 0o077:
            raise PermissionError("Relay data directory must be private (chmod 700)")
        keypath = self.root / "auth.key"
        try:
            fd = os.open(keypath, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as output:
                output.write(secrets.token_bytes(32))
                output.flush()
                os.fsync(output.fileno())
        if keypath.is_symlink() or (os.name != "nt" and stat.S_IMODE(keypath.stat().st_mode) & 0o077):
            raise PermissionError("Relay authentication key must be private")
        self.key = keypath.read_bytes()
        if len(self.key) != 32:
            raise ValueError("Invalid relay authentication key")
        with self.auth_db() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY, created INTEGER NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS tokens (
                id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES tenants(id),
                scope TEXT NOT NULL CHECK(scope IN ('reader','writer')),
                digest BLOB NOT NULL, created INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""")
            conn.execute("CREATE INDEX IF NOT EXISTS tokens_tenant_scope ON tokens(tenant,scope)")

    @contextlib.contextmanager
    def connection(self, path):
        if path.is_symlink():
            raise PermissionError("Database path must not be a symlink")
        conn = sqlite3.connect(path, timeout=5)
        conn.execute("PRAGMA foreign_keys=ON")
        if os.name != "nt":
            path.chmod(0o600)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def auth_db(self):
        return self.connection(self.root / "auth.sqlite3")

    def tenant_db(self, tenant):
        if not isinstance(tenant, str) or not TENANT.fullmatch(tenant):
            raise ValueError("Invalid tenant identity")
        path = self.root / ("tenant-" + tenant + ".sqlite3")
        return self.connection(path)

    def digest(self, token):
        return hmac.digest(self.key, token.encode("ascii"), "sha256")

    def new_token(self, conn, tenant, scope):
        if scope not in ("reader", "writer"):
            raise ValueError("Invalid token scope")
        token_id = secrets.token_hex(12)
        token = "mc1." + token_id + "." + secrets.token_urlsafe(32)
        conn.execute("INSERT INTO tokens(id,tenant,scope,digest,created) VALUES (?,?,?,?,?)",
                     (token_id, tenant, scope, self.digest(token), int(time.time())))
        return token

    def provision(self):
        tenant = secrets.token_hex(16)
        with self.tenant_db(tenant) as conn:
            conn.execute("""CREATE TABLE events (
                seq INTEGER PRIMARY KEY, event_id TEXT NOT NULL UNIQUE,
                body BLOB NOT NULL CHECK(length(body)<=262144))""")
        with self.auth_db() as conn:
            conn.execute("INSERT INTO tenants VALUES (?,?)", (tenant, int(time.time())))
            return {"tenant": tenant, "reader_token": self.new_token(conn, tenant, "reader"),
                    "writer_token": self.new_token(conn, tenant, "writer")}

    def issue(self, tenant, scope):
        with self.auth_db() as conn:
            if not conn.execute("SELECT 1 FROM tenants WHERE id=?", (tenant,)).fetchone():
                raise ValueError("Tenant not found")
            return {"tenant": tenant, "scope": scope, "token": self.new_token(conn, tenant, scope)}

    def revoke(self, tenant, scope):
        if scope not in ("reader", "writer", "all"):
            raise ValueError("Invalid token scope")
        with self.auth_db() as conn:
            if not conn.execute("SELECT 1 FROM tenants WHERE id=?", (tenant,)).fetchone():
                raise ValueError("Tenant not found")
            query = "UPDATE tokens SET revoked=1 WHERE tenant=? AND revoked=0"
            params = [tenant]
            if scope != "all":
                query += " AND scope=?"
                params.append(scope)
            return conn.execute(query, params).rowcount

    def authenticate(self, authorization):
        match = TOKEN.fullmatch(authorization[7:]) if authorization.startswith("Bearer ") else None
        token = authorization[7:] if match else ""
        row = None
        if match:
            with self.auth_db() as conn:
                row = conn.execute("SELECT tenant,scope,digest,revoked FROM tokens WHERE id=?",
                                   (match.group(1),)).fetchone()
        expected = row[2] if row else bytes(32)
        matches = hmac.compare_digest(self.digest(token), expected)
        if not row or not matches or row[3]:
            return None
        return row[0], row[1], match.group(1)

    def append(self, tenant, raw):
        event = validate_event(raw)
        body = encoded(event)
        if len(body) > MAX_BODY:
            raise ApiError(413, "Snapshot too large")
        with self.tenant_db(tenant) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT seq,body FROM events WHERE event_id=?", (event["event_id"],)).fetchone()
            if existing:
                if existing[1] != body:
                    raise ApiError(409, "Event identifier conflict")
                return {"ok": True, "seq": existing[0], "duplicate": True}
            count, total = conn.execute("SELECT count(*),coalesce(sum(length(body)),0) FROM events").fetchone()
            if count >= MAX_EVENTS_PER_TENANT or total + len(body) > MAX_TENANT_BYTES:
                raise ApiError(507, "Tenant storage limit reached")
            seq = conn.execute("INSERT INTO events(event_id,body) VALUES (?,?)",
                               (event["event_id"], body)).lastrowid
            return {"ok": True, "seq": seq, "duplicate": False}

    def read(self, tenant, after, limit):
        with self.tenant_db(tenant) as conn:
            highest = conn.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            if after > highest:
                raise ApiError(409, "Cursor does not belong to this stream")
            rows = conn.execute("SELECT seq,body FROM events WHERE seq>? ORDER BY seq LIMIT ?", (after, limit))
            events, next_after, used = [], after, 128
            for seq, body in rows:
                row = json.loads(body)
                row["seq"] = seq
                size = len(encoded(row)) + 1
                if used + size > MAX_RESPONSE:
                    break
                used += size
                events.append(row)
                next_after = seq
            return {"tenant_id": tenant, "events": events, "next_after": next_after}


class Limiter:
    """Fixed window with bounded memory. No untrusted IDs/forwarded headers as keys."""
    def __init__(self, window=60, capacity=2048):
        self.window = window
        self.capacity = capacity
        self.lock = threading.Lock()
        self.buckets = collections.OrderedDict()

    def consume(self, key, limit):
        now = time.monotonic()
        with self.lock:
            start, count = self.buckets.get(key, (now, 0))
            if now - start >= self.window:
                start, count = now, 0
            if count >= limit:
                return False
            if key not in self.buckets and len(self.buckets) >= self.capacity:
                # Fail closed instead of evicting live counters to bypass limits.
                expired = [k for k, v in self.buckets.items() if now - v[0] >= self.window]
                for k in expired:
                    self.buckets.pop(k, None)
                if len(self.buckets) >= self.capacity:
                    return False
            self.buckets[key] = start, count + 1
            return True


def object_schema(properties, required):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


ID_SCHEMA = {"type": "string", "pattern": "^[A-Za-z0-9_.:-]{1,100}$"}
AGENT_SCHEMA = object_schema({
    "id": ID_SCHEMA, "name": {"type": "string", "maxLength": 100},
    "status": {"type": "string", "enum": list(AGENT_STATES)},
    "activity": {"type": "string", "maxLength": 240},
    "parent": {"type": "string", "maxLength": 100},
}, ("id", "name", "status", "activity"))
TASK_SCHEMA = object_schema({
    "id": ID_SCHEMA, "title": {"type": "string", "maxLength": 240},
    "status": {"type": "string", "enum": list(TASK_STATES)},
    "agent": {"type": "string", "maxLength": 100},
}, ("id", "title", "status"))
OFFICE_SCHEMA = object_schema({
    "project": ID_SCHEMA, "session": ID_SCHEMA, "conversation_title": {"type": "string", "maxLength": 160},
    "agents": {"type": "array", "minItems": 1, "maxItems": 80, "items": AGENT_SCHEMA},
    "tasks": {"type": "array", "maxItems": 300, "items": TASK_SCHEMA},
}, ("project", "session", "agents"))
TOOL = {
    "name": "sync_office",
    "description": ("Send an authorized, complete snapshot of actual project and agent status to Mission Control. "
                    "Use stable session IDs (chatgpt-, claude-, or cloud- prefix) and a new stable event ID "
                    "per change; reuse the same event ID for retries. Report only concise status metadata. "
                    "Do not send messages, transcripts, credentials, private paths, or invented activities."),
    "inputSchema": object_schema({
        "event_id": ID_SCHEMA, "platform": {"type": "string", "enum": ["chatgpt", "claude"]},
        "office": OFFICE_SCHEMA,
    }, ("event_id", "platform", "office")),
    "annotations": {"title": "Synchronize Mission Control status", "readOnlyHint": False,
                    "destructiveHint": False, "idempotentHint": True, "openWorldHint": True},
}


def rpc_result(call_id, result):
    return {"jsonrpc": "2.0", "id": call_id, "result": result}


def rpc_error(call_id, code, message):
    return {"jsonrpc": "2.0", "id": call_id, "error": {"code": code, "message": message}}


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "MissionControlRelay"
    sys_version = ""

    def log_message(self, *_):
        # No access logs, URLs, body, Authorization, or error traceback.
        pass

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def send_json(self, status, obj=None, headers=None):
        payload = encoded(obj) if obj is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if payload:
            self.wfile.write(payload)
        self.close_connection = True

    def error_json(self, exc):
        headers = {"WWW-Authenticate": 'Bearer realm="mission-control"'} if exc.status == 401 else {}
        if exc.status == 429:
            headers["Retry-After"] = "60"
        self.send_json(exc.status, {"error": exc.public_message}, headers)

    def request_identity(self, scope):
        hosts = self.server.allowed_hosts
        host = self.headers.get("Host", "").lower()
        if self.headers.get_all("Host", []) != [self.headers.get("Host", "")] or host not in hosts:
            raise ApiError(403, "Invalid host")
        # All callers are server-to-server. Deny browser origins, do not trust forwarded headers.
        if self.headers.get("Origin") is not None:
            raise ApiError(403, "Browser origin not allowed")
        address = self.client_address[0]
        if not self.server.auth_limiter.consume(("attempt", address), self.server.attempt_limit):
            raise ApiError(429, "Rate limit exceeded")
        headers = self.headers.get_all("Authorization", [])
        identity = self.server.store.authenticate(headers[0]) if len(headers) == 1 else None
        if not identity:
            if not self.server.failure_limiter.consume(("failed", address), self.server.auth_failure_limit):
                raise ApiError(429, "Rate limit exceeded")
            raise ApiError(401, "Authentication required")
        tenant, token_scope, token_id = identity
        if token_scope != scope:
            raise ApiError(403, "Token scope is not permitted")
        if not self.server.token_limiter.consume(("token", token_id), self.server.token_limit):
            raise ApiError(429, "Rate limit exceeded")
        return tenant

    def body(self):
        if self.headers.get("Transfer-Encoding") is not None:
            fail("Transfer encoding not accepted")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            raise ApiError(411, "Content-Length required")
        size = int(lengths[0])
        if size > MAX_BODY:
            raise ApiError(413, "Payload too large")
        if size < 1:
            fail("Empty body")
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "JSON required")
        raw = self.rfile.read(size)
        if len(raw) != size:
            fail("Incomplete body")
        return strict_json(raw)

    def do_GET(self):
        try:
            request = urlsplit(self.path)
            if request.scheme or request.netloc or request.fragment:
                fail()
            if request.path == "/mcp":
                self.request_identity("writer")
                self.send_json(405, {"error": "SSE is not supported"}, {"Allow": "POST"})
                return
            if request.path != "/v1/events":
                raise ApiError(404, "Not found")
            tenant = self.request_identity("reader")
            params = parse_qs(request.query, keep_blank_values=True, max_num_fields=4)
            if set(params) - {"after", "limit"} or any(len(v) != 1 for v in params.values()):
                fail("Invalid cursor")
            cursor = params.get("after", ["0"])[0]
            limit = params.get("limit", ["100"])[0]
            if not re.fullmatch(r"[0-9]{1,16}", cursor) or not re.fullmatch(r"[0-9]{1,3}", limit) or not 1 <= int(limit) <= 100:
                fail("Invalid cursor")
            self.send_json(200, self.server.store.read(tenant, int(cursor), int(limit)))
        except ApiError as exc:
            self.error_json(exc)
        except (ValueError, UnicodeError):
            self.error_json(ApiError(400, "Invalid request"))
        except (sqlite3.Error, OSError, TimeoutError):
            self.error_json(ApiError(503, "Temporarily unavailable"))

    def do_POST(self):
        try:
            if self.path not in ("/v1/events", "/mcp"):
                raise ApiError(404, "Not found")
            tenant = self.request_identity("writer")
            raw = self.body()
            if self.path == "/mcp":
                self.handle_mcp(tenant, raw)
            else:
                self.send_json(200, self.server.store.append(tenant, raw))
        except ApiError as exc:
            self.error_json(exc)
        except (ValueError, UnicodeError):
            self.error_json(ApiError(400, "Invalid request"))
        except (sqlite3.Error, OSError, TimeoutError):
            self.error_json(ApiError(503, "Temporarily unavailable"))

    def handle_mcp(self, tenant, raw):
        if not isinstance(raw, dict) or raw.get("jsonrpc") != "2.0" or not isinstance(raw.get("method"), str):
            self.send_json(400, rpc_error(None, -32600, "Invalid request"))
            return
        ident_value = raw.get("id")
        if "id" in raw and (isinstance(ident_value, bool) or not isinstance(ident_value, (int, str))):
            self.send_json(400, rpc_error(None, -32600, "Invalid request ID"))
            return
        method, params = raw["method"], raw.get("params", {})
        if "id" not in raw:
            # Only protocol notifications are acknowledged; never execute a write via notification.
            if method.startswith("notifications/"):
                self.send_json(202)
            else:
                self.send_json(400, rpc_error(None, -32600, "Request ID required"))
            return
        if not isinstance(params, dict):
            self.send_json(200, rpc_error(ident_value, -32602, "Invalid params"))
            return
        version = self.headers.get("MCP-Protocol-Version")
        if method != "initialize" and version and version not in PROTOCOLS:
            self.send_json(400, rpc_error(ident_value, -32602, "Unsupported protocol version"))
            return
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in PROTOCOLS else PROTOCOLS[-1]
            result = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "mission-control-relay", "version": "0.1.0"}}
        elif method == "tools/list":
            result = {"tools": [TOOL]}
        elif method == "ping":
            result = {}
        elif method == "tools/call" and params.get("name") == "sync_office":
            try:
                saved = self.server.store.append(tenant, params.get("arguments"))
                result = {"content": [{"type": "text", "text": json.dumps(saved)}],
                          "structuredContent": saved, "isError": False}
            except ApiError as exc:
                result = {"content": [{"type": "text", "text": exc.public_message}], "isError": True}
        else:
            self.send_json(200, rpc_error(ident_value, -32601, "Method not found"))
            return
        self.send_json(200, rpc_result(ident_value, result))


class RelayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, store, port=8766, public_host=None, token_limit=120, attempt_limit=600, auth_failure_limit=30):
        self.store = store
        self.auth_limiter, self.failure_limiter, self.token_limiter = Limiter(), Limiter(), Limiter()
        self.auth_failure_limit, self.token_limit, self.attempt_limit = auth_failure_limit, token_limit, attempt_limit
        self.workers = threading.BoundedSemaphore(32)
        super().__init__(("127.0.0.1", port), RelayHandler)
        self.allowed_hosts = {f"localhost:{self.server_port}", f"127.0.0.1:{self.server_port}", "localhost", "127.0.0.1"}
        if public_host:
            if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?", public_host):
                self.server_close()
                raise ValueError("Invalid public proxy host")
            self.allowed_hosts.add(public_host.lower())

    def process_request(self, request, client_address):
        if not self.workers.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.workers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.workers.release()

    def handle_error(self, *_):
        # Suppress traceback logging from malformed or disconnected HTTP clients.
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, help="Private directory for relay credentials and tenant metadata")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("provision", help="Create tenant and print new scoped tokens once")
    issue = commands.add_parser("issue", help="Issue a new scoped token")
    issue.add_argument("--tenant", required=True)
    issue.add_argument("--scope", required=True, choices=("reader", "writer"))
    revoke = commands.add_parser("revoke", help="Revoke all tokens in selected tenant scope")
    revoke.add_argument("--tenant", required=True)
    revoke.add_argument("--scope", required=True, choices=("reader", "writer", "all"))
    serve = commands.add_parser("serve", help="Run loopback HTTP relay behind trusted HTTPS proxy")
    serve.add_argument("--port", type=int, default=8766)
    serve.add_argument("--public-host", help="Optional exact Host accepted from reverse proxy")
    args = parser.parse_args(argv)
    try:
        store = Store(args.data_dir)
        if args.action == "provision":
            print(json.dumps(store.provision()))
        elif args.action == "issue":
            print(json.dumps(store.issue(args.tenant, args.scope)))
        elif args.action == "revoke":
            print(json.dumps({"revoked": store.revoke(args.tenant, args.scope)}))
        else:
            with RelayServer(store, args.port, args.public_host) as relay:
                print("Relay listening on 127.0.0.1; TLS reverse proxy required for remote traffic.", file=sys.stderr)
                relay.serve_forever()
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, sqlite3.Error):
        print("Relay operation failed. Check private directory, configuration and permissions.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
