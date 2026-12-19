#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
umask 077

if [ ! -e .env ]; then
    database_password=$(openssl rand -hex 32)
    {
        printf 'SICKLE_BIND=%s\n' "${SICKLE_BIND:-127.0.0.1}"
        printf 'SICKLE_PORT=%s\n' "${SICKLE_PORT:-8088}"
        printf 'POSTGRES_PASSWORD=%s\n' "$database_password"
    } > .env
fi

install -d -m 0700 .secrets/session
if [ ! -s .secrets/session/owner ]; then
    if [ ! -s .credentials ]; then
        printf 'sickle:%s\n' "$(openssl rand -hex 18)" > .credentials
    fi
    python3 - <<'PY'
import hashlib
import os
import re
import secrets
import tempfile
from pathlib import Path

username, password = Path('.credentials').read_text(encoding='utf-8').rstrip('\r\n').split(':', 1)
if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', username) or not 1 <= len(password) <= 256:
    raise SystemExit('Invalid .credentials file')

salt = secrets.token_bytes(16)
digest = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**16, r=8, p=2, maxmem=128*1024**2, dklen=32)
directory = Path('.secrets/session')
with tempfile.NamedTemporaryFile(mode='w', encoding='ascii', dir=directory, delete=False) as record:
    record.write(f'{username}:{salt.hex()}:{digest.hex()}\n')
    os.fchmod(record.fileno(), 0o444)
os.replace(record.name, directory / 'owner')
PY
fi
