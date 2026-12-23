"""Private GitHub verification and optional one-commit publication."""
import re
import subprocess
from common import decode, read, require, transact
from account import CONFIG, onboarding, personal, private, verify_data
from fork_diary import git_blob


def output(cmd, cwd=None, timeout=100):
    proc=subprocess.run(cmd,cwd=cwd,timeout=timeout,capture_output=True)
    require(proc.returncode==0, 'command failed: '+cmd[0]+' '+cmd[1]+'. Check login, network and local status.')
    return proc.stdout.decode('utf-8').strip()


def api(url):
    return decode(output(['gh','api','--hostname','github.com',url]))


def git(root,*args):
    return output(['git','-c','credential.https://github.com.helper=',
                   '-c','credential.https://github.com.helper=!gh auth git-credential',*args],cwd=root)


def owner(repo):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+',repo)
            and repo.rsplit('/',1)[1] not in {'.','..'},'invalid repository')
    who=api('user')['login']
    item=api('repos/'+repo)
    require(item['full_name']==repo and item['owner']['login']==who and item['private'] is True
            and not item['fork'] and item['permissions']['push'] and not item['archived'],
            'choose your independent private writable GitHub repository')
    return who,item


def latest(repo,branch):
    require(re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9._/-]*',branch) and '..' not in branch,
            'invalid branch')
    return api('repos/'+repo+'/git/ref/heads/'+branch)['object']['sha']


def metadata(root,repo,recorded_at,authorized):
    require(authorized,'explicit authorization required')
    who,info=owner(repo)
    branch=info['default_branch']
    require(git(root,'rev-parse','--show-prefix')=='' and git(root,'branch','--show-current')==branch,
            'use the default branch at repository root')
    for args in [('get-url','--all','origin'),('get-url','--push','--all','origin')]:
        url=git(root,'remote',*args).removesuffix('.git')
        require(url in ('https://github.com/'+repo,'git@github.com:'+repo),
                'expected exactly one matching GitHub origin')
    head=latest(repo,branch)
    require(head==git(root,'rev-parse','HEAD') and not git(root,'status','--porcelain'),
            'sync or preserve existing edits first')
    return {'visibility':'private','push':True,'authorized':True,'login':who,'fork':False,
            'tree':git(root,'rev-parse','HEAD^{tree}'),'head':head,'branch':branch,
            'repository_full_name':repo,'recorded_at':recorded_at,
            'data_paths':git(root,'ls-files','coach-data/').splitlines()}


def install(root,meta,initial):
    private(meta)
    require(not personal(root) and meta['data_paths']==['coach-data/INDEX.md']
            and read(root,'coach-data/INDEX.md') is not None, 'use a blank independent copy')
    verify_data(initial)
    cfg=decode(initial[CONFIG])
    require(cfg['repository']==meta['repository_full_name'] and cfg['branch']==meta['branch'],
            'wrong installation target')
    receipt=transact(root,dict.fromkeys(initial),initial,'before-init')
    return {'status':'saved_locally','head':meta['head'],'backup':receipt,'paths':sorted(initial)}


def publish(root,meta,paths):
    repo=private(meta)
    branch=meta['branch']
    expected=meta['head']
    require(paths and len(set(paths))==len(paths) and not git(root,'diff','--cached','--name-only'),
            'unrelated staged work, stop')
    owner(repo)
    require(latest(repo,branch)==expected==git(root,'rev-parse','HEAD'),'stale remote or local head')
    expected_blobs={n:git_blob(data.decode()) if (data:=read(root,n)) is not None else None
                    for n in paths}
    git(root,'add','-f','-A','--',*paths)
    staged=git(root,'diff','--cached','--name-only','--no-renames').splitlines()
    require(staged and set(staged)<=set(paths), 'unexpected staged work')
    for name,value in expected_blobs.items():
        if value is not None:
            require(git(root,'rev-parse',':'+name)==value,'index changed')
    git(root,'commit','-m','Update coach files in personal workspace')
    sha=git(root,'rev-parse','HEAD')
    require(git(root,'rev-parse','HEAD^')==expected and
            set(git(root,'diff','--no-renames','--name-only',expected,sha).splitlines())==set(staged),
            'unexpected commit, not published')
    owner(repo)
    require(latest(repo,branch)==expected,'concurrent change, preserve local commit')
    require(git(root,'remote','get-url','--push','--all','origin').removesuffix('.git') in ('https://github.com/'+repo,'git@github.com:'+repo), 'origin changed')
    git(root,'push','origin',sha+':refs/heads/'+branch)
    tree=api('repos/'+repo+'/git/trees/'+git(root,'rev-parse',sha+'^{tree}')+'?recursive=1')
    blobs={x['path']:x['sha'] for x in tree['tree'] if x['type']=='blob'}
    require(not tree['truncated'] and latest(repo,branch)==sha and
            all(blobs.get(n)==v for n,v in expected_blobs.items()), 'remote verification incomplete')
    return {'status':'published_verified','commit':sha,'paths':sorted(staged)}
