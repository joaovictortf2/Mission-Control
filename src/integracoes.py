"""Conecta Claude e Codex ao aplicativo instalado pelo MSI, por escolha do usuario.

Cada conexao e pedida na interface e confirmada. Antes de alterar um arquivo de
outro programa e criado um backup; outros MCPs, hooks e campos sao preservados.
So e removido ou substituido o que o proprio Mission Control registrou.
"""
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import threading

import branding
import instalar

NAME = 'mission-control'
LOCK = threading.Lock()
STATUS_MESSAGE = 'Mission Control (monitoramento local)'
TARGETS = ('claude_desktop', 'codex', 'claude_hooks', 'codex_hooks')
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def program():
    return pathlib.Path(sys.executable).with_name('MissionControlMCP.exe')


def same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def legacy_script(value):
    """The stable BAT installation is the only older registration recognized."""
    base = os.environ.get('LOCALAPPDATA', '')
    return isinstance(value, str) and bool(base) and same_path(value, pathlib.Path(base) / 'MissionControlClaude' / 'server.py')


def read(path):
    try:
        return instalar.read(path)
    except ValueError as exc:
        raise ValueError(f'{path.name} não pode ser lido como configuração válida. Nada foi alterado.') from exc


def classify(entry):
    """Estado de um registro MCP: desconectado, conectado, antigo ou outro."""
    if entry is None:
        return 'desconectado'
    if not isinstance(entry, dict):
        return 'outro'
    args = entry.get('args') or []
    if isinstance(entry.get('command'), str) and same_path(entry['command'], program()):
        return 'conectado'
    if isinstance(args, list) and args and legacy_script(args[0]):
        return 'antigo'
    return 'outro'


# Claude Desktop ------------------------------------------------------------

def desktop_files():
    candidates = instalar.desktop_candidates()
    return [p for p in candidates if p.is_file()] or candidates


def desktop_entry(config):
    servers = config.get('mcpServers', {})
    if not isinstance(servers, dict):
        raise ValueError('mcpServers não é um objeto JSON. Nada foi alterado.')
    return servers.get(NAME)


def desktop_set(path, enable):
    config = read(path)
    entry = desktop_entry(config)
    state = classify(entry)
    if enable:
        if state == 'conectado':
            return
        if state == 'outro':
            raise ValueError('Já existe outro registro chamado mission-control no Claude. Revise-o manualmente; nada foi alterado.')
        # Keep user fields such as env when replacing the older registration.
        config.setdefault('mcpServers', {})[NAME] = dict(entry or {}, command=str(program()), args=[])
    else:
        if state != 'conectado':
            raise ValueError('O registro atual não foi criado por este aplicativo. Nada foi alterado.')
        del config['mcpServers'][NAME]
    instalar.write(path, config)


# Codex ---------------------------------------------------------------------

def codex_program():
    return shutil.which('codex.exe') or shutil.which('codex.cmd') or shutil.which('codex')


def codex_run(executable, *args):
    try:
        return subprocess.run([executable, 'mcp', *args], capture_output=True, check=True, timeout=30, creationflags=FLAGS).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('O Codex não respondeu ao comando de configuração.') from exc


def codex_entry(executable):
    try:
        entries = json.loads(codex_run(executable, 'list', '--json') or b'')
        found = next((x for x in entries if x.get('name') == NAME), None)
        return None if found is None else found.get('transport', {})
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError('O Codex não retornou uma lista de MCPs válida. Nada foi alterado.') from exc


def codex_home():
    return pathlib.Path(os.environ.get('CODEX_HOME', str(pathlib.Path.home() / '.codex')))


def codex_set(enable):
    executable = codex_program()
    if not executable:
        raise ValueError('Codex CLI não encontrado neste computador.')
    state = classify(codex_entry(executable))
    if enable and state == 'conectado':
        return
    if state == 'outro' or (not enable and state != 'conectado'):
        raise ValueError('O registro mission-control do Codex não foi criado por este aplicativo. Nada foi alterado.')
    config = codex_home() / 'config.toml'
    original = config.read_bytes() if config.is_file() else None
    if original is not None:
        instalar.backup(config)
    try:
        if state != 'desconectado':
            codex_run(executable, 'remove', NAME)
        if enable:
            codex_run(executable, 'add', NAME, '--', str(program()), '--platform', 'codex')
        if classify(codex_entry(executable)) != ('conectado' if enable else 'desconectado'):
            raise ValueError('O Codex não confirmou a alteração.')
    except ValueError:
        if original is not None:
            config.write_bytes(original)
        raise


# Monitoramento (hooks) -----------------------------------------------------

def hook_settings(platform):
    args = ['--hook', '--platform', platform, '--auto-context']
    if platform == 'claude':
        path = pathlib.Path(os.environ.get('CLAUDE_CONFIG_DIR', str(pathlib.Path.home() / '.claude'))) / 'settings.json'
        return path, instalar.EVENTS, {'type': 'command', 'command': str(program()), 'args': args, 'timeout': 5}
    quoted = ' '.join("'" + x.replace("'", "''") + "'" for x in (str(program()), *args))
    return codex_home() / 'hooks.json', instalar.CODEX_EVENTS, {
        'type': 'command', 'command': shlex.join([program().as_posix(), *args]), 'commandWindows': '& ' + quoted,
        'timeout': 3, 'statusMessage': STATUS_MESSAGE}


def hook_owner(handler, platform):
    if not isinstance(handler, dict):
        return None
    current = hook_settings(platform)[2]
    if platform == 'claude':
        args = handler.get('args')
        if args == current['args'] and same_path(handler.get('command', ''), current['command']):
            return 'conectado'
        return 'antigo' if isinstance(args, list) and args[1:] == current['args'] and legacy_script(args[0]) else None
    if handler.get('statusMessage') != STATUS_MESSAGE:
        return None
    if handler.get('command') == current['command']:
        return 'conectado'
    try:
        parts = shlex.split(handler.get('command', ''))
    except (ValueError, AttributeError, TypeError):
        return None
    return 'antigo' if len(parts) > 1 and legacy_script(parts[1]) else None


def hook_groups(config):
    hooks = config.get('hooks', {})
    valid = isinstance(hooks, dict) and all(
        isinstance(groups, list) and all(isinstance(g, dict) and isinstance(g.get('hooks'), list) for g in groups)
        for groups in hooks.values())
    if not valid:
        raise ValueError('Os hooks existentes têm um formato desconhecido. Nada foi alterado.')
    return hooks


def hooks_state(platform):
    owners = {hook_owner(h, platform) for groups in hook_groups(read(hook_settings(platform)[0])).values() for g in groups for h in g['hooks']}
    return 'conectado' if 'conectado' in owners else 'antigo' if 'antigo' in owners else 'desconectado'


def hooks_set(platform, enable):
    path, events, handler = hook_settings(platform)
    config = read(path)
    hooks = hook_groups(config)
    updated = {}
    for event, groups in hooks.items():
        kept = []
        for group in groups:
            remaining = [h for h in group['hooks'] if not hook_owner(h, platform)]
            if remaining or not group['hooks']:
                kept.append(dict(group, hooks=remaining))
        if kept or not groups:
            updated[event] = kept
    if enable:
        for event in events:
            updated.setdefault(event, []).append({'hooks': [handler]})
    if updated != hooks:
        if updated:
            config['hooks'] = updated
        else:
            config.pop('hooks', None)
        instalar.write(path, config)
    if platform == 'codex':
        flag = branding.ensure_data_directory() / 'work-discovery.flag'
        if enable:
            flag.touch()
        else:
            flag.unlink(missing_ok=True)


# API local -----------------------------------------------------------------

def item(target, detail, probe, available=True):
    result = {'target': target, 'detail': str(detail), 'state': 'indisponivel', 'message': ''}
    if available:
        try:
            result['state'] = probe()
        except (OSError, ValueError) as exc:
            result.update(state='erro', message=str(exc))
    return result


def status(_=None):
    if not branding.MSI_MANAGED:
        return {'available': False, 'items': []}
    items = [dict(item('claude_desktop', p, lambda p=p: classify(desktop_entry(read(p)))), path=str(p)) for p in desktop_files()]
    if not items:
        items = [item('claude_desktop', '', None, False)]
    codex = codex_program()
    items.append(item('codex', codex_home() / 'config.toml', lambda: classify(codex_entry(codex)), bool(codex)))
    items.append(item('claude_hooks', hook_settings('claude')[0], lambda: hooks_state('claude')))
    items.append(item('codex_hooks', hook_settings('codex')[0], lambda: hooks_state('codex'), bool(codex) or codex_home().is_dir()))
    return {'available': True, 'items': items}


def change(args, enable, claude_processes):
    if not branding.MSI_MANAGED:
        raise ValueError('Disponível somente no aplicativo instalado pelo MSI.')
    target = args.get('target')
    if target not in TARGETS or args.get('confirmed') is not True:
        raise ValueError('Escolha a conexão e confirme a alteração.')
    if enable and not program().is_file():
        raise ValueError('MissionControlMCP.exe não foi encontrado. Repare a instalação.')
    with LOCK:
        try:
            if target == 'claude_desktop':
                # Only files found by this program; never a path chosen by the caller.
                path = next((p for p in desktop_files() if str(p) == args.get('path')), None)
                if path is None:
                    raise ValueError('Configuração do Claude Desktop não encontrada.')
                if claude_processes() != set():
                    raise ValueError('Feche o Claude por completo, inclusive perto do relógio e no terminal, e tente novamente. Aberto, ele pode desfazer a alteração.')
                desktop_set(path, enable)
            elif target == 'codex':
                codex_set(enable)
            else:
                hooks_set(target.split('_')[0], enable)
        except OSError as exc:
            raise ValueError('Não foi possível gravar a configuração. Verifique se o arquivo está em uso.') from exc
    return status()
