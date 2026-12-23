#!/usr/bin/env python3
"""A coach for one athlete. Core updates never edit the diary."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'coach-core'),str(HERE/'science-based-coach'/'scripts')]

from common import decode, read, require, encode, restore, snapshot
from account import personal, onboarding, apply_change, import_diary
import diary_backup
import record
import release


def input_json(name,root):
    if name=='-':
        return decode(sys.stdin.buffer.read())
    f=Path(name)
    require(not f.resolve().is_relative_to(root),'keep personal input outside the project or use stdin')
    return decode(f.read_bytes())


def execute(args):
    root=args.root.resolve()
    cmd=args.command
    if cmd=='restore':
        return restore(args.file,args.destination)
    if cmd=='version':
        manifest=release.structure(decode(read(root,release.MANIFEST)))
        return {'version':manifest['version'],'modified':release.matches(root,manifest['files'])}
    if cmd=='backup':
        files=personal(root,True)
        require(files,'nothing to back up')
        return {'status':'verified_locally','backup':snapshot(root,files),'files':len(files)}
    if cmd=='check':
        with release.source(args.source) as (src,sha):
            result=release.upgrade(root,src)
            result['source_commit']=sha
            return result
    meta=None
    if args.publish or cmd!='update':
        if args.meta:
            require(not args.publish and args.authorized,'metadata input permits preparation only')
            meta=input_json(args.meta,root)
            require(meta['repository_full_name']==args.repo and meta['recorded_at']==args.date,
                    'metadata does not match chosen repository or date')
        else:
            require(args.repo and args.date,'pass --repo and --date for an authorized write')
            meta=record.metadata(root,args.repo,args.date,args.authorized)
    if cmd=='update':
        with release.source(args.source) as (src,sha):
            result=release.upgrade(root,src,args.digest)
            result['paths']=result['added']+result['removed']+result['changed']+[release.MANIFEST]
            result['source_commit']=sha
    elif cmd=='init':
        answers=input_json(args.answers,root) if args.answers else {}
        result=record.install(root,meta,onboarding(meta,answers))
    elif cmd=='migrate':
        archive=input_json(args.backup,root)
        answers=input_json(args.answers,root) if args.answers else {}
        state=import_diary(meta,diary_backup.check(archive),answers,archive['source_commit'])
        result=record.install(root,meta,state)
    elif cmd=='configure':
        result=apply_change(root,meta,preferences=input_json(args.input,root))
    elif cmd=='log':
        result=apply_change(root,meta,change=input_json(args.input,root))
    if args.publish and result.get('paths'):
        try:
            result.update(record.publish(root,meta,result['paths']))
        except (ValueError,OSError,KeyError,subprocess.SubprocessError) as err:
            raise ValueError('local changes prepared, publication unconfirmed, check HEAD before retry. '
                             'Backup: '+result['backup']+'. '+str(err)) from err
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=HERE)
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('version','check','update','init','configure','log','backup','restore','migrate'):
        p=sub.add_parser(name)
        if name in ('init','migrate','configure','log','update'):
            p.add_argument('--repo')
            p.add_argument('--date')
            p.add_argument('--authorized', action='store_true')
            p.add_argument('--publish',action='store_true',help='also commit and publish to verified private origin')
            p.add_argument('--meta',help='offline verified workspace receipt, local preparation only')
        if name in ('check','update'):
            p.add_argument('--source',help='trusted local release instead of public GitHub')
        if name=='update':
            p.add_argument('--digest',required=True,help='release digest returned by check')
        if name in ('init','migrate'):
            p.add_argument('--answers')
        if name=='migrate':
            p.add_argument('--backup',required=True)
        if name in ('configure','log'):
            p.add_argument('--input',required=True)
        if name=='restore':
            p.add_argument('--file',required=True)
            p.add_argument('--destination',required=True)
    try:
        result=execute(parser.parse_args())
        print(encode(result).decode('utf-8'),end='')
    except (ValueError,TypeError,KeyError,AttributeError,OSError,zipfile.BadZipFile,
            subprocess.SubprocessError) as exc:
        parser.exit(2,'Coach: '+str(exc)+'\n')


if __name__=='__main__':
    main()
