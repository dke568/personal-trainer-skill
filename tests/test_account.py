"""Only fictional examples. No network or personal data."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'coach-core'), str(ROOT/'science-based-coach/scripts')]
from common import decode, encode, read, write_one
from account import CONFIG, onboarding, import_diary, personal, apply_change, validate_options
import record

P='coach-data/me/'
DAY='2026-01-02'

def target(**patches):
    return {'visibility':'private','authorized':True,'push':True,'fork':False,
        'login':'example','repository_full_name':'example/training','branch':'main','head':'a'*40,
        'tree':'b'*40,'recorded_at':DAY,'data_paths':['coach-data/INDEX.md'],**patches}


def report():
    source={'kind':'user_report','note':'The athlete reported a single set.'}
    return {'id':'log-bench-1','kind':'workout_log','status':'confirmed','source':source,
        'summary':'Bench training.','reason':'Completed set.','next_step':'Check recovery.',
        'events':[{'schema_version':1,'id':'bench-1','date':DAY,'date_precision':'day',
            'type':'session','status':'completed','source':source,'recorded_at':DAY,
            'exercises':[{'exercise_id':'bench','load_basis':'barbell_total',
                          'sets':[{'kind':'working','reps':5,'load_kg':60,'rir':2}]}]}]}


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        env=patch.dict(os.environ,HOME=tmp.name,USERPROFILE=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.root=self.tmp/'training'
        self.root.mkdir()
        write_one(self.root,'coach-data/INDEX.md',b'Blank')

    def init(self,**opts):
        return record.install(self.root,target(),onboarding(target(),opts))


class Account(Sandbox):
    def test_blank(self):
        self.init()
        self.assertEqual(read(self.root,P+'events.jsonl'),b'')
        self.assertNotIn('training_mode',decode(read(self.root,P+'profile.json')))
        self.assertEqual(len(personal(self.root,True)),12)

    def test_refuse_second_install(self):
        self.init()
        with self.assertRaises(ValueError):
            self.init()

    def test_access(self):
        for bad in [dict(visibility='public'),dict(fork=True),dict(authorized=False),
                    dict(push=False),dict(login='other'),dict(data_paths=[]),dict(branch='../x')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                onboarding(target(**bad),{})

    def test_options(self):
        for bad in [dict(priority='strength'),dict(mode='hybrid'),dict(mode='strength',priority='strength'),
                    dict(units='lbs'),dict(days='Tuesday'),dict(minutes=False),dict(password='invalid')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_options(bad)

    def test_goals(self):
        self.init(mode='strength',language='en',units='lb')
        for priority,head in [('strength','a'),('hypertrophy','b')]:
            apply_change(self.root,target(head=head*40),preferences={'mode':'hybrid','priority':priority})
            data=personal(self.root,True)
            self.assertEqual(decode(data[P+'profile.json'])['training_mode']['priority'],priority)
        apply_change(self.root,target(head='c'*40),preferences={'mode':'hypertrophy'})
        opts=decode(read(self.root,CONFIG))['options']
        self.assertNotIn('priority',opts)
        self.assertEqual(opts['units'],'lb')
        self.assertEqual(apply_change(self.root,target(),preferences={'units':'lb'})['status'],'settings_unchanged')

    def test_report_and_retry(self):
        self.init()
        result=apply_change(self.root,target(),report())
        self.assertEqual(result['status'],'saved_locally')
        before=personal(self.root,True)
        self.assertEqual(len(before[P+'events.jsonl'].splitlines()),1)
        self.assertEqual(apply_change(self.root,target(),report())['status'],'already_recorded_in_snapshot')
        self.assertEqual(personal(self.root,True),before)
        with self.assertRaises(ValueError):
            apply_change(self.root,target(),{**report(),'reason':'conflicting'})

    def test_refuse_wrong_target(self):
        self.init()
        with self.assertRaises(ValueError):
            apply_change(self.root,target(repository_full_name='example/another'),report())

    def test_damaged_journal(self):
        self.init()
        write_one(self.root,P+'programme.md',b'Unexpected edit')
        with self.assertRaises(ValueError):
            apply_change(self.root,target(),report())

    def test_adopt_without_replacing(self):
        self.init(mode='strength')
        write_one(self.root,CONFIG,None)
        apply_change(self.root,target(),preferences={'units':'kg'})
        self.assertEqual(decode(personal(self.root,True)[CONFIG])['options']['mode'],'strength')

    def test_migration(self):
        self.init(mode='hybrid',priority='strength')
        apply_change(self.root,target(),report())
        old={n[len(P):]:v.decode() for n,v in personal(self.root,True).items() if n.startswith(P)}
        new=import_diary(target(repository_full_name='example/new'),old,{},'c'*40)
        self.assertEqual(new[P+'events.jsonl'].decode(),old['events.jsonl'])
        self.assertTrue(new[P+'changes.jsonl'].decode().startswith(old['changes.jsonl']))
        self.assertEqual(len(new[P+'changes.jsonl'].splitlines()),len(old['changes.jsonl'].splitlines())+1)
        self.assertEqual(decode(new[CONFIG])['options']['priority'],'strength')
        with self.assertRaises(ValueError):
            import_diary(target(login='other',repository_full_name='other/new'),old,{},'c'*40)
