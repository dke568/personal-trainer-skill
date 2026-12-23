#!/usr/bin/env python3
"""Create a new independent private workspace from a clean release. Requires Git and gh."""
import argparse
from pathlib import Path
import re
import sys
import subprocess
import tempfile

sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'coach-core'),str(ROOT/'science-based-coach/scripts')]
from common import decode, read, require, transact
from account import onboarding, personal
import record
import release


def create(name,dest,answers):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,88}',name) and not name.endswith('.git'),
            'specify a repository name only')
    require(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir()
            and not dest.resolve().is_relative_to(ROOT),'choose a new path outside this project')
    require(not personal(ROOT), 'start from a clean release')
    names=release.publish_files(ROOT)
    seeds=decode(read(ROOT,'coach-core/legacy.json'))
    require(seeds['format']==1,'missing release metadata')
    require(not answers or isinstance(answers,dict),'invalid settings')
    from account import validate_options
    validate_options(answers)
    user=record.api('user')
    login=user['login']
    repo=login+'/'+name
    # GitHub will fail rather than reusing an existing project.
    record.output(['gh','api','--hostname','github.com','--method','POST','user/repos',
                   '-f','name='+name,'-F','private=true','-F','auto_init=true'])
    print('Private repository created: '+repo,flush=True)
    _,info=record.owner(repo)
    record.git(dest.parent,'clone','--single-branch','https://github.com/'+repo+'.git',str(dest))
    tracked=record.git(dest,'ls-files').splitlines()
    require(tracked==['README.md'],'unexpected initial tree')
    record.git(dest,'config','--local','user.name',login)
    record.git(dest,'config','--local','user.email',str(user['id'])+'+'+login+'@users.noreply.github.com')
    from datetime import date
    day=date.today().isoformat()
    meta=record.metadata(dest,repo,day,True)
    content={k:read(ROOT,k) for k in names}
    require(all(v is not None for v in content.values()),'missing starter files')
    private_files=onboarding({**meta,'data_paths':['coach-data/INDEX.md']},answers)
    content.update(private_files)
    before={n:read(dest,n) for n in content}
    receipt=transact(dest,before,content,'before-setup')
    print('Local copy ready. Recovery file: '+receipt,flush=True)
    release.publish_files(dest)
    return record.publish(dest,meta,sorted(content))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name',required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--answers',type=Path)
    parser.add_argument('--create-private',required=True,action='store_true')
    a=parser.parse_args()
    try:
        if a.answers:
            require(not a.answers.resolve().is_relative_to(ROOT),'keep your answers outside the project')
        result=create(a.name,a.out.resolve(),decode(a.answers.read_bytes()) if a.answers else {})
        print('Verified private copy at commit '+result['commit'])
    except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as err:
        parser.exit(2,'Setup stopped. Check local and remote state before retrying. '+str(err)+'\n')


if __name__=='__main__':
    main()
