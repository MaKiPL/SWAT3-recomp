import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile

KEY_FORMAT = re.compile(rb'[A-Za-z0-9]{4}(?:-[A-Za-z0-9]{4}){4}')


def key_path(game_dir):
    override = os.environ.get('SWAT3_KEY_FILE')
    return Path(override) if override else Path(game_dir) / 'swat3.key'


def payload(keyfile):
    if keyfile.is_symlink() or not keyfile.is_file():
        raise OSError('swat3.key must be a regular file.')
    with open(
        keyfile, 'rb', opener=lambda path, flags: os.open(path, flags | getattr(os, 'O_NOFOLLOW', 0))
    ) as file:
        mode = os.fstat(file.fileno()).st_mode
        if not stat.S_ISREG(mode) or (os.name == 'posix' and stat.S_IMODE(mode) & 0o077):
            raise OSError('Use permissions 0600 for swat3.key.')
        value = file.read(64).strip()
    if not KEY_FORMAT.fullmatch(value):
        raise ValueError('Invalid swat3.key format.')
    return json.dumps(value.decode('ascii').split('-')).encode('ascii')


def segments(data):
    parts = json.loads(data)
    if not isinstance(parts, list) or not all(isinstance(part, str) for part in parts):
        raise ValueError('Invalid CD key format.')
    parts = tuple(part.strip().encode('ascii') for part in parts)
    if len(parts) != 5 or not all(re.fullmatch(rb'[A-Za-z0-9]{4}', part) for part in parts):
        raise ValueError('Invalid CD key format.')
    return parts


def save(keyfile, parts):
    temporary = None
    try:
        with NamedTemporaryFile(dir=keyfile.parent, prefix='.swat3-', suffix='.key', delete=False) as file:
            temporary = Path(file.name)
            file.write(b'-'.join(parts) + b'\n')
        temporary.replace(keyfile)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
