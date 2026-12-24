"""Gera o executavel e o MSI em dist/msi (ignorado pelo Git). Somente Windows.

Pacote de teste, sem assinatura: nao publicar. Requer o .NET SDK com
  dotnet tool install --global wix --version 5.0.2
  wix extension add --global WixToolset.UI.wixext/5.0.2
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'dist' / 'msi'


def license_rtf(text):
    escaped = text.replace('\\', r'\\').replace('{', r'\{').replace('}', r'\}')
    body = ''.join(c if ord(c) < 128 else f'\\u{ord(c)}?' for c in escaped)
    return r'{\rtf1\ansi\deff0{\fonttbl{\f0 Segoe UI;}}\fs18 ' + body.replace('\n', '\\par\n') + '}'


def inventory(stage):
    return {p.relative_to(stage).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(stage.rglob('*')) if p.is_file()}


def build_stage():
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
                    '--distpath', str(OUT / 'stage'), '--workpath', str(OUT / 'work'),
                    str(HERE / 'MissionControl.spec')], check=True, cwd=HERE)
    stage = OUT / 'stage' / 'MissionControl'
    forbidden = [p for p in stage.rglob('*') if p.suffix.lower() in ('.bat', '.cmd', '.ps1', '.sqlite3', '.db')]
    if forbidden:
        raise RuntimeError(f'Arquivos nao permitidos no pacote: {forbidden}')
    return stage


def build_msi(stage, version):
    if not re.fullmatch(r'\d{1,3}\.\d{1,3}\.\d{1,5}', version):
        raise ValueError('Use uma versao X.Y.Z.')
    rtf = OUT / 'LICENSE.rtf'
    rtf.write_text(license_rtf((ROOT / 'LICENSE').read_text(encoding='utf-8')), encoding='ascii')
    package = OUT / f'MissionControl-{version}-teste.msi'
    (stage / '_internal' / 'app-version.txt').write_text(version, encoding='ascii')
    subprocess.run(['wix', 'build', str(HERE / 'MissionControl.wxs'), '-arch', 'x64', '-culture', 'pt-BR',
                    '-ext', 'WixToolset.UI.wixext', '-d', f'AppVersion={version}', '-d', f'Stage={stage}',
                    '-d', f'LicenseRtf={rtf}', '-pdbtype', 'none', '-o', str(package)], check=True)
    return package


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('versions', nargs='+', help='uma ou mais versoes X.Y.Z do mesmo conteudo')
    args = parser.parse_args()
    if sys.platform != 'win32':
        sys.exit('O MSI so pode ser gerado no Windows.')
    OUT.mkdir(parents=True, exist_ok=True)
    folder = build_stage()
    for number in args.versions:
        result = build_msi(folder, number)
        (OUT / f'inventario-{number}.json').write_text(json.dumps(inventory(folder), indent=1), encoding='utf-8')
        print(result.name, result.stat().st_size, hashlib.sha256(result.read_bytes()).hexdigest())
