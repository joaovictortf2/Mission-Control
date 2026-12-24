"""Build a portable Windows installer from an explicit allowlist."""
import argparse
import base64
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLERS = ROOT / 'installers'
FILES = {name: ROOT / 'src' / name for name in (
    'dashboard.html', 'server.py', 'instalar.py', 'setup_interativo.py',
    'abrir_janela.py', 'Abrir-Mission-Control.bat', 'discovery.py', 'branding.py', 'updater.py', 'cloud_sync.py', 'history_import.py', 'integracoes.py', 'inicializacao.py',
)}
FILES.update({'README.md': ROOT / 'docs' / 'MANUAL.md', 'LICENSE': ROOT / 'LICENSE'})
ICONS=('mission-control-icon.png','mission-control.ico')
if all((ROOT/'src'/name).is_file() for name in ICONS):FILES.update({name:ROOT/'src'/name for name in ICONS})
INVENTORY='mc-installed-files.json'


def payload_for(version):
    content={}
    for name,path in sorted(FILES.items()):
        data=path.read_bytes()
        if path.suffix not in ('.png','.ico'):data=data.replace(b'\r\n',b'\n')
        if name.endswith('.bat'):data=data.replace(b'\n',b'\r\n')
        content[name]=data
    content[INVENTORY]=json.dumps({'version':version,'files':sorted([*content,INVENTORY])},sort_keys=True).encode('utf-8')
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in sorted(content.items()):
            info=zipfile.ZipInfo(name);info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,data)
    return archive.getvalue(),sorted(content)


def write_immutable(path,data):
    if path.exists() and path.read_bytes()!=data:raise FileExistsError(f'Refusing to overwrite a different release: {path}')
    path.write_bytes(data)


def build(version):
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or version == '1.8.0':
        raise ValueError('Use a new version X.Y.Z; do not overwrite the template.')
    template = INSTALLERS / 'Instalar-Mission-Control-v1.8.0.bat'
    header, marker, _ = template.read_bytes().replace(b'\r\n', b'\n').partition(b'\n:MC_PAYLOAD\n')
    if not marker:
        raise ValueError('Missing installer template marker')
    payload,filenames=payload_for(version)
    header = header.replace(b'v1.8.0', ('v' + version).encode('ascii'))
    allowlist=('{'+','.join(repr(name) for name in filenames)+'}').encode('ascii')
    header, allowed_count = re.subn(rb'set\(archive\.namelist\(\)\)==\{[^}]+\}', b'set(archive.namelist())=='+allowlist, header)
    if allowed_count != 1:
        raise ValueError('Invalid file allowlist in template')
    header, count = re.subn(rb"hexdigest\(\)==\x27[0-9a-f]{64}\x27", b"hexdigest()=='" + hashlib.sha256(payload).hexdigest().encode() + b"'", header)
    if count != 1:
        raise ValueError('Invalid checksum field in template')
    result = (header + marker + base64.encodebytes(payload)).replace(b'\n', b'\r\n')
    output = INSTALLERS / f'Instalar-Mission-Control-v{version}.bat'
    write_immutable(output,result)
    # The downloaded installer ZIP is distinct from the updater package.
    outer=io.BytesIO()
    with zipfile.ZipFile(outer,'w',compression=zipfile.ZIP_DEFLATED) as z:
        info=zipfile.ZipInfo(output.name);info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,result)
    write_immutable(INSTALLERS/f'Mission-Control-v{version}.zip',outer.getvalue())
    updates=ROOT/'updates';updates.mkdir(exist_ok=True)
    package=f'Mission-Control-v{version}.zip';write_immutable(updates/package,payload)
    manifest={'schema':1,'version':version,'package':package,'sha256':hashlib.sha256(payload).hexdigest(),'size':len(payload),'files':filenames}
    (updates/'latest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n',encoding='utf-8',newline='\n')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    print(build(parser.parse_args().version))
