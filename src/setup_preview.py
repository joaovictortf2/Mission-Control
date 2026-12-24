"""Optional shortcuts/launch for the isolated preview; never registers integrations."""
import os
import pathlib
import subprocess
import sys

import branding

ROOT = pathlib.Path(__file__).resolve().parent
FOLDER = 'MissionControlPreview-2.0.0'


def validate_preview():
    base = os.environ.get('LOCALAPPDATA')
    if not branding.PREVIEW or not base or ROOT != pathlib.Path(base).resolve() / FOLDER:
        raise RuntimeError('Este configurador funciona somente na instalacao Preview 2.0 isolada.')


def create_shortcuts():
    validate_preview()
    python = pathlib.Path(sys.executable)
    pythonw = python.with_name('pythonw.exe')
    env = dict(os.environ, MC_PREVIEW_PY=str(pythonw if pythonw.is_file() else python),
               MC_PREVIEW_SCRIPT=str(ROOT / 'abrir_janela.py'), MC_PREVIEW_ICON=str(branding.ICO))
    # Distinct shortcut names; existing files are not overwritten.
    script = ("$w=New-Object -ComObject WScript.Shell; "
              "foreach($folder in @('Desktop','Programs')){ "
              "$d=$w.SpecialFolders.Item($folder); if(-not $d){continue}; "
              "$p=Join-Path $d 'Mission Control Preview 2.0.lnk'; "
              "if(Test-Path -LiteralPath $p){continue}; "
              "$s=$w.CreateShortcut($p); $s.TargetPath=$env:MC_PREVIEW_PY; "
              "$s.Arguments='\"'+$env:MC_PREVIEW_SCRIPT+'\"'; "
              "$s.WorkingDirectory=Split-Path $env:MC_PREVIEW_SCRIPT; "
              "if(Test-Path -LiteralPath $env:MC_PREVIEW_ICON){$s.IconLocation=$env:MC_PREVIEW_ICON+',0'}; "
              "$s.Description='Mission Control Preview - instalacao de teste isolada'; "
              "$s.Save(); Write-Output $p }")
    result = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                            env=env, check=True, capture_output=True, text=True, encoding='utf-8',
                            errors='replace', timeout=20, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    for path in result.stdout.splitlines():
        branding.set_shortcut_app_id(path.strip())
    print('Atalhos da previa criados quando ainda nao existiam.')


def main():
    validate_preview()
    print('Mission Control Preview 2.0 - instalacao isolada.')
    print('Sem hooks, integracao local automatica ou atualizacao da versao estavel.')
    print('Pasta: ' + str(ROOT))
    if input('Criar atalhos separados da previa? [S/n]: ').strip().lower() in ('','s','sim'):
        try:
            create_shortcuts()
        except (OSError, subprocess.SubprocessError):
            print('Use o arquivo Abrir-Mission-Control-Preview.bat na pasta da previa.')
    if input('Abrir a janela de teste agora? [S/n]: ').strip().lower() in ('','s','sim'):
        subprocess.Popen([sys.executable,str(ROOT/'abrir_janela.py')],cwd=ROOT,
                         creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
