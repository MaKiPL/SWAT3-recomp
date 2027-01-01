import json,re,stat
import os
from pathlib import Path

KEYFILE = Path(os.environ.get('SWAT3_KEY_FILE', Path.home() / '.config' / 'swat3-macos' / 'swat3.key'))

def payload():
    if KEYFILE.is_symlink() or stat.S_IMODE(KEYFILE.stat().st_mode) & 0o077:
        raise SystemExit('Use permissions 0600 for swat3.key.')
    value = KEYFILE.read_bytes().strip()
    if not re.fullmatch(rb'[A-Za-z0-9]{4}(?:-[A-Za-z0-9]{4}){4}', value):
        raise SystemExit('Invalid swat3.key format.')
    return json.dumps(value.decode('ascii').split('-')).encode('ascii')
