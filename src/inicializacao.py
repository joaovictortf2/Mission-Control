"""Opt-in: open Mission Control when this Windows user signs in. MSI installation only."""
import os
import sys

import branding

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
NAME = 'MissionControl'


def _command():
    return '"' + sys.executable + '" --automatic'


def available():
    return os.name == 'nt' and branding.MSI_MANAGED and not branding.PREVIEW


def status(_=None):
    if not available():
        return {'available': False, 'enabled': False}
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, kind = winreg.QueryValueEx(key, NAME)
    except FileNotFoundError:
        value, kind = None, None
    # A value pointing elsewhere is not reported as ours.
    return {'available': True, 'enabled': kind == winreg.REG_SZ and value == _command()}


def change(args):
    if not isinstance(args, dict) or set(args) != {'enabled'} or type(args['enabled']) is not bool:
        raise ValueError('Informe se deseja abrir junto com o Windows.')
    if not available():
        raise ValueError('Disponivel somente no aplicativo instalado.')
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if args['enabled']:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
    return status()
