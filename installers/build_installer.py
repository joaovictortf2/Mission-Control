"""Build a portable Windows installer from an explicit allowlist."""
import argparse
import base64
import hashlib
import io
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLERS = ROOT / 'installers'
FILES = {name: ROOT / 'src' / name for name in (
    'dashboard.html', 'server.py', 'instalar.py', 'setup_interativo.py',
    'abrir_janela.py', 'Abrir-Mission-Control.bat', 'discovery.py',
)}
FILES.update({'README.md': ROOT / 'docs' / 'MANUAL.md', 'LICENSE': ROOT / 'LICENSE'})


def build(version):
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or version == '1.8.0':
        raise ValueError('Use a new version X.Y.Z; do not overwrite the template.')
    template = INSTALLERS / 'Instalar-Mission-Control-v1.8.0.bat'
    header, marker, _ = template.read_bytes().replace(b'\r\n', b'\n').partition(b'\n:MC_PAYLOAD\n')
    if not marker:
        raise ValueError('Missing installer template marker')
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for name, path in sorted(FILES.items()):
            data = path.read_bytes().replace(b'\r\n', b'\n')
            if name.endswith('.bat'):
                data = data.replace(b'\n', b'\r\n')
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    payload = archive.getvalue()
    header = header.replace(b'v1.8.0', ('v' + version).encode('ascii'))
    header, count = re.subn(rb"hexdigest\(\)==\x27[0-9a-f]{64}\x27", b"hexdigest()=='" + hashlib.sha256(payload).hexdigest().encode() + b"'", header)
    if count != 1:
        raise ValueError('Invalid checksum field in template')
    result = (header + marker + base64.encodebytes(payload)).replace(b'\n', b'\r\n')
    output = INSTALLERS / f'Instalar-Mission-Control-v{version}.bat'
    if output.exists() and output.read_bytes() != result:
        raise FileExistsError(f'Refusing to overwrite a different installer: {output}')
    output.write_bytes(result)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    print(build(parser.parse_args().version))
