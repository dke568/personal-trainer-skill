"""Release checks use a synthetic journal and local Git repositories."""
from test_account import Sandbox, ROOT, record, target, report, apply_change, personal, P
from unittest.mock import patch
import subprocess
import shutil
import unittest
import zipfile
import common
from common import unpack, decode, encode, restore, read, write_one
import release


def copy_public(dest):
    for n in release.publish_files(ROOT):
        if read(ROOT,n) is not None:
            write_one(dest,n,read(ROOT,n))


def git(folder,*args):
    return subprocess.run(['git',*args],cwd=folder,check=True,capture_output=True,text=True).stdout.strip()


class Release(Sandbox):
    def setUp(self):
        super().setUp()
        copy_public(self.root)
        self.init(mode='strength')
        apply_change(self.root,target(),report())
        write_one(self.root,P+'REVIEW.md',b'Pending')
        self.data=personal(self.root,True)
        self.src=self.tmp/'release'
        self.src.mkdir()
        copy_public(self.src)
        self.current=decode(read(self.root,release.MANIFEST))
        major,minor,revision=release.version(self.current['version'])
        self.next=f'{major}.{minor}.{revision+1}'
        write_one(self.src,'COACH.md',b'Updated manual')
        self.rebuild()

    def rebuild(self,version=None):
        write_one(self.src,release.MANIFEST,release.build(self.src,version or self.next,self.current['files']))

    def test_patch_and_restore(self):
        self.assertEqual(release.upgrade(self.root,ROOT)['status'],'current')
        diff=release.upgrade(self.root,self.src)
        self.assertEqual(diff['status'],'available')
        self.assertEqual(diff['changed'],['COACH.md'])
        original=read(self.root,'COACH.md')
        out=release.upgrade(self.root,self.src,diff['digest'])
        self.assertEqual(read(self.root,'COACH.md'),b'Updated manual')
        self.assertEqual(personal(self.root,True),self.data)
        self.assertEqual(release.upgrade(self.root,ROOT)['status'],'older_release')
        dest=self.tmp/'restore'
        restore(out['backup'],dest)
        self.assertEqual(read(dest,'COACH.md'),original)
        self.assertEqual(personal(dest,True),self.data)
        with self.assertRaises(ValueError):
            restore(out['backup'],self.root)

    def test_edit_conflict(self):
        write_one(self.root,'README.md',b'Local work')
        r=release.upgrade(self.root,self.src)
        self.assertEqual(r['conflicts'],['README.md'])
        with self.assertRaises(ValueError):
            release.upgrade(self.root,self.src,r['digest'])
        self.assertEqual(read(self.root,'README.md'),b'Local work')

    def test_pin(self):
        old=release.upgrade(self.root,self.src)
        write_one(self.src,'AGENTS.md',b'Changed after check')
        self.rebuild()
        with self.assertRaises(ValueError):
            release.upgrade(self.root,self.src,old['digest'])
        self.assertEqual(read(self.root,'AGENTS.md'),read(ROOT,'AGENTS.md'))

    def test_bad_release(self):
        self.rebuild(self.current['version'])
        self.assertEqual(release.upgrade(self.root,self.src)['status'],'version_reused')
        write_one(self.src,'AGENTS.md',b'Unexpected bytes')
        with self.assertRaises(ValueError):
            release.upgrade(self.root,self.src)
        bad=decode(read(self.src,release.MANIFEST))
        bad['config_schema']=2
        with self.assertRaises(ValueError):
            release.structure(bad)

    def test_protected(self):
        for path in ['../a','.git/config','coach-config/personal.json','coach-data/INDEX.md',
                     P+'events.jsonl','science-based-coach/references/user-context.json',
                     'coach-core/../profile.json','.github/workflows/test.yml']:
            with self.subTest(path=path):
                self.assertFalse(release.managed(path))

    def test_rollback(self):
        diff=release.upgrade(self.root,self.src)
        def fail(root,n,b):
            if n==release.MANIFEST:
                raise IOError('simulated disk error')
            write_one(root,n,b)
        with patch.object(common,'write_one',side_effect=fail),self.assertRaises(IOError):
            release.upgrade(self.root,self.src,diff['digest'])
        self.assertEqual(release.upgrade(self.root,ROOT)['status'],'current')
        self.assertEqual(personal(self.root,True),self.data)

    def test_bad_archive(self):
        z=self.tmp/'bad.zip'
        with zipfile.ZipFile(z,'w') as archive:
            archive.writestr('inventory.json',encode({'format':1,'files':{'../escape':common.digest(b'x')}}))
            archive.writestr('files/../escape',b'x')
        with self.assertRaises(ValueError):
            restore(z,self.tmp/'dest')
        self.assertFalse((self.tmp/'escape').exists())

    def test_readonly_remote(self):
        git(self.src,'init','-b',release.CHANNEL)
        git(self.src,'add','.')
        git(self.src,'-c','user.name=Tester','-c','user.email=test@example.org','commit','-m','test')
        with patch.object(release,'SOURCE',self.src.as_uri()),release.source() as (src,sha):
            self.assertEqual(sha,git(self.src,'rev-parse','HEAD'))
            self.assertEqual(release.upgrade(self.root,src)['status'],'available')
            self.assertFalse((src/'coach-data').exists())
        self.assertEqual(personal(self.root,True),self.data)


class Publish(Sandbox):
    def test_local_remote_and_verified_receipt(self):
        remote=self.tmp/'remote.git'
        git(self.tmp,'init','--bare','-b','main',str(remote))
        git(self.root,'init','-b','main')
        git(self.root,'config','user.name','Test')
        git(self.root,'config','user.email','test@example.org')
        git(self.root,'add','.')
        git(self.root,'commit','-m','empty')
        git(self.root,'push',str(remote),'HEAD:refs/heads/main')
        git(self.root,'remote','add','origin','https://github.com/example/training.git')
        def api(path):
            if path=='user':
                return {'login':'example'}
            if path=='repos/example/training':
                return {'full_name':'example/training','private':True,'owner':{'login':'example'},
                        'default_branch':'main','permissions':{'push':True},'archived':False,'fork':False}
            if '/git/ref/heads/' in path:
                return {'object':{'sha':git(remote,'rev-parse','main')}}
            if '/git/trees/' in path:
                tree=path.split('/git/trees/')[1].split('?')[0]
                self.assertEqual(git(remote,'rev-parse','main^{tree}'),tree)
                rows=git(remote,'ls-tree','-r',tree).splitlines()
                return {'truncated':False,'tree':[dict(path=r.split()[3],sha=r.split()[2],type='blob') for r in rows]}
            raise AssertionError(path)
        def run(root,*args):
            if args[0]=='push':
                args=('push',str(remote),*args[2:])
            return git(root,*args)
        with patch.object(record,'api',side_effect=api),patch.object(record,'git',side_effect=run):
            meta=record.metadata(self.root,'example/training','2026-01-02',True)
            result=record.install(self.root,meta,record.onboarding(meta,{}))
            receipt=record.publish(self.root,meta,result['paths'])
            self.assertEqual(receipt['status'],'published_verified')
            self.assertEqual(receipt['commit'],git(remote,'rev-parse','HEAD'))
            self.assertIn(P+'events.jsonl',git(remote,'ls-tree','--name-only','-r','HEAD'))
            with self.assertRaises(ValueError):
                record.publish(self.root,meta,result['paths'])
