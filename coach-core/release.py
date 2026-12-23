"""Versioned core releases, offline application and read-only public fetch."""
import argparse
import contextlib
import re
import subprocess
import tempfile
from pathlib import Path
from common import decode, digest, encode, path, read, require, transact, write_one

MANIFEST = 'coach-core/release.json'
LEGACY = 'coach-core/legacy.json'
SOURCE = 'https://github.com/dke568/personal-trainer-skill.git'
CHANNEL = 'coach-starter'
ROOT = Path(__file__).resolve().parents[1]
SEEDS = {'coach-data/INDEX.md', 'coach-config/README.md', 'coach-config/example.json'}
FIXED = {'coach.py','AGENTS.md','README.md','COACH.md','COACH.en.md',
         '.gitattributes','.gitignore','ATTRIBUTION.md','CHANGELOG.md','README.en.md'}
CORE = {'common.py','account.py','release.py','setup.py','record.py',
        'legacy.json','guide.md','languages.json','protocol.md'}
REQUIRED = {'coach.py','coach-core/common.py','coach-core/release.py','AGENTS.md',
            'science-based-coach/SKILL.md','COACH.md','CHANGELOG.md'}


def version(value):
    require(isinstance(value, str) and
            re.fullmatch(r'(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}',value),
            'expected a numeric version like 1.0.1')
    return tuple(map(int,value.split('.')))


def managed(n):
    if n in FIXED or n in {'coach-core/' + f for f in CORE}:
        return True
    if n.endswith('/user-context.json') or '.private.' in n or '/.' in n:
        return False
    return bool(re.fullmatch(
        r'(?:science-based-coach/(?:SKILL\.md|agents/openai\.yaml|scripts/[a-z_]+\.py|'
        r'references/(?:[a-z0-9-]+/)*[A-Za-z0-9_-]+\.(?:md|json))|'
        r'tests/test_[a-z0-9_]+\.py)', n))


def structure(obj, legacy=False):
    require(obj['product']=='science-based-coach' and obj['format']==1 and
            obj['diary_schema']==1 and obj['config_schema']==1,
            'unsupported version, separate migration needed')
    version(obj['version'])
    names = obj['files']
    require(isinstance(names,dict) and 1 <= len(names) <= 400 and
            (legacy or REQUIRED <= names.keys()) and len({n.lower() for n in names})==len(names),
            'invalid release inventory')
    for n,h in names.items():
        require(managed(n) and isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h),
                'invalid release path or digest: '+n)
    return obj


def matches(root, expected):
    dirty = []
    for n,h in expected.items():
        b = read(root,n)
        if b is None or digest(b)!=h:
            dirty.append(n)
    return dirty


def publish_files(root):
    raw = read(root,MANIFEST)
    obj = structure(decode(raw))
    changes = matches(root,obj['files'])
    require(not changes, 'release files changed: '+', '.join(changes))
    return sorted(set(obj['files']) | SEEDS | {MANIFEST})


def build(root, number, names):
    version(number)
    obj = {'product':'science-based-coach','format':1,'version':number,
           'diary_schema':1,'config_schema':1,'files':{}}
    for n in sorted(names):
        require(managed(n), 'outside release list: '+n)
        data = read(root,n)
        require(data is not None, 'release file missing: '+n)
        obj['files'][n] = digest(data)
    structure(obj)
    return encode(obj)


def run_git(*args):
    p = subprocess.run(['git', *args],capture_output=True,timeout=100)
    require(p.returncode == 0, 'public release unavailable, use --source with a checked clean export')
    return p.stdout


@contextlib.contextmanager
def source(folder=None):
    if folder:
        src = Path(folder)
        require(not src.is_symlink() and src.is_dir(), 'bad source directory')
        yield src.resolve(), None
        return
    with tempfile.TemporaryDirectory() as tmp:
        remote = Path(tmp)/'public.git'
        run_git('clone','-q','--bare','--depth','1','--no-tags','--single-branch','--branch',
                CHANNEL, SOURCE, str(remote))
        sha = run_git('-C',str(remote),'rev-parse','HEAD').decode().strip()
        stage = Path(tmp)/'release'
        stage.mkdir()
        def copy(name):
            path(stage,name)
            data = run_git('-C',str(remote),'show',sha+':'+name)
            require(len(data)<4*1024**2, 'oversize core file')
            write_one(stage,name,data)
        copy(MANIFEST)
        for n in structure(decode(read(stage,MANIFEST)))['files']:
            copy(n)
        yield stage,sha


def inspect(root, src):
    new_raw = read(src,MANIFEST)
    require(new_raw, 'source is missing release.json')
    new = structure(decode(new_raw))
    bad = matches(src,new['files'])
    require(not bad, 'release checksum mismatch: '+', '.join(bad))
    old_raw = read(root,MANIFEST)
    if old_raw is None:
        old = structure(decode(read(ROOT,LEGACY)),legacy=True)
        require(not matches(root,old['files']), 'no supported existing release or starter')
    else:
        old = structure(decode(old_raw))
    oldset,newset = set(old['files']),set(new['files'])
    before = {n: read(root,n) for n in sorted(oldset|newset)}
    dirty = [n for n,b in before.items() if (n in oldset and
             (b is None or digest(b)!=old['files'][n])) or (n not in oldset and b is not None)]
    stamp = digest(new_raw)
    a,b = version(old['version']),version(new['version'])
    status = ('conflict' if dirty else 'older_release' if b<a else 'available' if b>a
              else 'current' if old_raw == new_raw else 'version_reused')
    report = {'status':status,'installed':old['version'],'offered':new['version'],
              'digest':stamp,'conflicts':dirty,'added':sorted(newset-oldset),
              'removed':sorted(oldset-newset),'changed':sorted(n for n in oldset & newset
              if old['files'][n] != new['files'][n])}
    before[MANIFEST]=old_raw
    changes = {}
    if status=='available':
        for name in report['added']+report['changed']:
            val = read(src,name)
            require(val is not None and digest(val)==new['files'][name], 'source changed')
            changes[name] = val
        for name in report['removed']:
            changes[name]=None
        changes[MANIFEST]=new_raw
    return report,before,changes


def upgrade(root, src, pin=None):
    report,before,changes = inspect(root,src)
    if pin is None:
        return report
    require(pin==report['digest'], 'release changed after preview, check again')
    require(report['status']=='available', 'update blocked: '+report['status'])
    from account import personal
    protected = personal(root, validate=True)
    require(not set(changes).intersection(protected), 'data path in update')
    previous = transact(root,before,changes,'before-update',extra=protected)
    return {**report,'status':'updated_locally','backup':previous,
            'protected_files_unchanged':len(protected)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Maintainer tool. Prepare a reviewed core update.')
    parser.add_argument('version')
    parser.add_argument('--add', action='append',default=[])
    parser.add_argument('--remove', action='append',default=[])
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    prior = structure(decode(read(ROOT,MANIFEST)))
    require(version(args.version)>version(prior['version']), 'use a newer version')
    names=(set(prior['files'])|set(args.add))-set(args.remove)
    data=build(ROOT,args.version,names)
    print(data.decode())
    if args.write:
        write_one(ROOT,MANIFEST,data)
