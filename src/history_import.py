"""Import only conversation discovery metadata from user-selected data exports.

No network calls, archive extraction, transcript storage, or agent inference.
The user must first request and download the platform's own export.
"""
import datetime
import hashlib
import io
import json
import math
import re
import stat
import unicodedata
import zipfile

MAX_UPLOAD = 64 * 1024 * 1024
MAX_MEMBER = 64 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_MEMBERS = 10000
MAX_CONVERSATIONS = 20000
MAX_RATIO = 400
PLATFORMS = ('chatgpt', 'claude')
EXPORT_FILE = re.compile(r'conversations(?:[-_]?\d+)?\.json', re.I)
EXPORT_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')


def _unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('JSON com campos duplicados.')
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError('Numero invalido no JSON.')


def _load(raw):
    try:
        data = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError('JSON de exportacao invalido.') from None
    if not isinstance(data, list):
        raise ValueError('O arquivo deve conter uma lista de conversas exportadas.')
    return data


def _members(raw):
    if not raw.startswith(b'PK'):
        if not 1 <= len(raw) <= MAX_MEMBER:
            raise ValueError('Arquivo acima do limite.')
        yield _load(raw)
        return
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            files = archive.infolist()
            if len(files) > MAX_MEMBERS:
                raise ValueError('ZIP com arquivos demais.')
            selected = []
            seen = set()
            expanded = 0
            for info in files:
                path = info.filename.replace('\\', '/')
                if not EXPORT_FILE.fullmatch(path.rsplit('/', 1)[-1]):
                    continue
                # Ignore attachments and unrelated personal data; never extract paths.
                if (path.startswith('/') or any(part in ('', '.', '..') for part in path.split('/'))
                        or ':' in path or path.casefold() in seen or info.is_dir()
                        or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or not 1 <= info.file_size <= MAX_MEMBER
                        or info.file_size > max(1, info.compress_size) * MAX_RATIO):
                    raise ValueError('Entrada de conversas insegura ou acima do limite.')
                seen.add(path.casefold())
                expanded += info.file_size
                if expanded > MAX_EXPANDED:
                    raise ValueError('ZIP de conversas acima do limite descompactado.')
                selected.append(info)
            if not selected:
                raise ValueError('Nenhum conversations.json ou arquivo numerado encontrado no ZIP.')
            for info in selected:
                with archive.open(info) as stream:
                    member = stream.read(MAX_MEMBER + 1)
                if len(member) != info.file_size or len(member) > MAX_MEMBER:
                    raise ValueError('Entrada de conversas com tamanho invalido.')
                yield _load(member)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, OverflowError):
        raise ValueError('Arquivo ZIP invalido ou nao suportado.') from None


def _timestamp(value):
    # Do not mistake the date of import for historical agent activity.
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        try:
            return float(value) if math.isfinite(value) and 0 <= value <= 4102444800 else 0.0
        except OverflowError:
            return 0.0
    if isinstance(value, str) and len(value) <= 40:
        try:
            dt = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return _timestamp(dt.timestamp())
        except (ValueError, OverflowError, OSError):
            pass
    return 0.0


def _title(value):
    if not isinstance(value, str):
        return 'Conversa sem titulo'
    cleaned = ''.join(' ' if unicodedata.category(c).startswith('C') else c for c in value[:1000])
    return ' '.join(cleaned.split())[:160] or 'Conversa sem titulo'


def _metadata(item, platform):
    if not isinstance(item, dict):
        return None
    if platform == 'chatgpt':
        # Official conversation exports contain top-level mapping and id/title metadata.
        # Never inspect message nodes or graph contents.
        if not isinstance(item.get('mapping'), dict):
            return None
        ident = item.get('conversation_id') or item.get('id')
        title = item.get('title')
        date = item.get('update_time')
        created = item.get('create_time')
    else:
        # Recognize the Claude export convention conservatively; unknown formats fail closed.
        if not isinstance(item.get('chat_messages'), list):
            return None
        ident = item.get('uuid')
        title = item.get('name')
        date = item.get('updated_at')
        created = item.get('created_at')
    if not isinstance(ident, str) or not EXPORT_ID.fullmatch(ident):
        return None
    digest = hashlib.sha256((platform + '\0' + ident).encode('ascii')).hexdigest()
    return {'session': 'mc-history-' + digest, 'platform': platform, 'title': _title(title),
            'updated': _timestamp(date) or _timestamp(created)}


def parse_export(raw, platform):
    """Return deduplicated metadata; no transcript strings or original IDs escape."""
    if platform not in PLATFORMS:
        raise ValueError('Selecione ChatGPT ou Claude.')
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= MAX_UPLOAD:
        raise ValueError('Selecione um ZIP ou JSON de ate 64 MiB.')
    result = {}
    ignored = duplicate = total = 0
    for records in _members(raw):
        total += len(records)
        if total > MAX_CONVERSATIONS:
            raise ValueError('Acima de 20 mil conversas; importe os JSONs separadamente.')
        for item in records:
            row = _metadata(item, platform)
            if row is None:
                ignored += 1
                continue
            prior = result.get(row['session'])
            if prior is not None:
                duplicate += 1
                if prior['updated'] > row['updated']:
                    continue
            result[row['session']] = row
    if not result:
        raise ValueError('Nenhuma conversa reconhecida para a plataforma selecionada.')
    return list(result.values()), {'ignored': ignored, 'duplicates': duplicate}
