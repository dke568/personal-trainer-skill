"""Local I/O shared by the client and the release checker. Python 3.10+."""
import contextlib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import uuid
import zipfile


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True,
                       allow_nan=False) + '\n').encode()


def pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, 'duplicate JSON key')
        result[key] = value
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=pairs)


def path(root, name):
    """Reject escaping paths, aliases and symlink components, including dangling links."""
    require(isinstance(name, str) and name and '\\' not in name and ':' not in name
            and not name.startswith('/') and len(name) < 280, 'invalid path')
    p = Path(root)
    require(not p.is_symlink() and p.is_dir(), 'use a real directory')
    for part in name.split('/'):
        require(re.fullmatch(r'[A-Za-z0-9._-]+', part) and not part.endswith('.')
                and part.lower() != '.git' and not PurePosixPath(part).is_absolute()
                and part.split('.')[0].lower() not in
                {'con','prn','aux','nul',*(f'com{i}' for i in range(10)),
                 *(f'lpt{i}' for i in range(10))}, 'unsafe path component')
        p /= part
        require(not p.is_symlink() and not getattr(p, 'is_junction', lambda: False)(),
                'linked path refused')
    require(p.resolve().is_relative_to(Path(root).resolve()), 'outside project')
    return p


def read(root, name):
    f = path(root, name)
    if not f.exists():
        return None
    require(f.is_file() and f.stat().st_size <= 64 * 1024**2, 'invalid file: ' + name)
    return f.read_bytes()


def write_one(root, name, data):
    f = path(root, name)
    if data is None:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=f.parent, prefix='.coach-tmp-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, f)
    finally:
        Path(temp).unlink(missing_ok=True)


@contextlib.contextmanager
def locked(root):
    lock = path(root, '.coach-write.lock')
    with lock.open('x') as stream:
        stream.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def vault(root):
    # Outside the repository by default. Keep backups private even in a public checkout.
    folder = Path.home() / '.science-coach' / digest(str(Path(root).resolve()).encode())[:16]
    require(not folder.resolve().is_relative_to(Path(root).resolve()), 'vault must be outside project')
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == 'posix':
        folder.chmod(0o700)
    return folder


def snapshot(root, contents, purpose='manual'):
    meta = {'format': 1, 'purpose': purpose, 'files': {
        n: digest(v) if v is not None else None for n, v in contents.items()}}
    for name in contents:
        path(root, name)
    out = vault(root) / (purpose + '-' + uuid.uuid4().hex + '.zip')
    with out.open('xb') as f:
        if os.name == 'posix':
            out.chmod(0o600)
        with zipfile.ZipFile(f, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('inventory.json', encode(meta))
            for n, b in contents.items():
                if b is not None:
                    z.writestr('files/' + n, b)
    require(unpack(out) == contents, 'backup verification failed')
    return str(out)


def unpack(file):
    with zipfile.ZipFile(file) as z:
        infos = z.infolist()
        require(len(infos) <= 500 and sum(i.file_size for i in infos) <= 128*1024**2,
                'unexpected backup size')
        meta = decode(z.read('inventory.json'))
        require(meta['format'] == 1 and isinstance(meta['files'], dict), 'unknown backup')
        files = meta['files']
        expected = {'inventory.json'} | {'files/' + n for n,h in files.items() if h is not None}
        require(len(expected) == len(infos) and set(z.namelist()) == expected and
                len({n.lower() for n in files}) == len(files), 'invalid backup inventory')
        data = {n: z.read('files/' + n) if h is not None else None for n,h in files.items()}
        for n,b in data.items():
            require(b is None or digest(b) == files[n], 'backup checksum mismatch')
        return data


def restore(file, dest):
    dest = Path(dest)
    require(not dest.exists() and not dest.is_symlink(), 'restore to a new directory only')
    data = unpack(file)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'restored'
        stage.mkdir(mode=0o700)
        for n,b in data.items():
            path(stage, n)
            if b is not None:
                write_one(stage, n, b)
                require(read(stage, n) == b, 'failed to restore')
        require(not dest.exists(), 'destination already exists')
        stage.rename(dest)
    return {'status': 'restored_separately', 'path': str(dest)}


def transact(root, before, changes, purpose, extra=None):
    """Compare, back up, replace, verify. Roll back this invocation on handled errors."""
    require(changes and changes.keys() <= before.keys(), 'missing baseline')
    with locked(root):
        def compare(baseline):
            for n,b in baseline.items():
                require(read(root,n) == b, 'concurrent change: ' + n)
        baseline = {**(extra or {}), **before}
        compare(baseline)
        backup = snapshot(root, baseline, purpose)
        done = []
        try:
            for n,b in changes.items():
                compare({n: before[n]})
                write_one(root, n, b)
                done.append(n)
            compare({**baseline, **changes})
        except BaseException:
            for n in reversed(done):
                if read(root,n) == changes[n]:
                    write_one(root,n,before[n])
            raise
        return backup
