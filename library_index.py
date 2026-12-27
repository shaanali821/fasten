"""Optional local mirror of public documents, stored by canonical URL.

The operator populates the mirror with public resources only.
Authenticated reads never consult or populate it.
"""
import hashlib
import os
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit


def file_for(root, url):
    return Path(root) / hashlib.sha256(unquote(url).encode('utf8')).hexdigest()


def read_mirror(url):
    folder = os.environ.get("FASTEN_LIBRARY")
    if not folder or urlsplit(url).scheme != 'https':
        return
    path = file_for(folder, url)
    try:
        stat = path.stat()
        if stat.st_size > 16_000_000 or time.time() - stat.st_mtime > 86400:
            return
        raw = path.read_bytes()
    except OSError:
        return
    if raw.startswith(b'prize_year,'):
        return 'text/csv',raw
    if raw.startswith(b'%PDF'):
        return 'application/pdf', raw
    if raw.lstrip().startswith(b'<'):
        return 'text/html', raw
    if raw.lstrip().startswith((b'{', b'[')):
        return 'application/json', raw
