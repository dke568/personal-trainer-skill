"""Portable distribution, goal routing and examples independently of any diary."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'science-based-coach'
sys.path[:0] = [str(ROOT / 'tools'), str(SKILL / 'scripts'), str(ROOT / 'starter')]
import export_starter as release
import fork_diary
import powerlifting_load
import start_diary
import state_summary
import training_modes


class Directions(unittest.TestCase):
    def test_existing_modes_keep_identity_and_do_not_create_programs(self):
        for mode, priority, key, status in (
            ('strength', None, 'powerlifting', 'ready'),
            ('hypertrophy', None, 'bodybuilding', 'reserved'),
            ('hybrid', 'strength', 'powerbuilding', 'reserved'),
            ('hybrid', 'hypertrophy', 'powerbuilding', 'reserved')
        ):
            guide = training_modes.guidance(mode, priority)
            self.assertEqual(guide['id'], mode)
            self.assertEqual(guide['status'], 'guidance_only_not_selected_or_saved')
            section = guide['discipline']
            self.assertEqual((section['id'], section['status']), (key, status))
            self.assertTrue((SKILL / 'references' / section['guide']).is_file())

    def test_hybrid_priority_does_not_change_route(self):
        with self.assertRaises(ValueError):
            training_modes.guidance('hybrid')
        a, b = [training_modes.guidance('hybrid', p) for p in ('strength', 'hypertrophy')]
        self.assertEqual(a['discipline'], b['discipline'])
        self.assertNotEqual(a['primary_outcome'], b['primary_outcome'])


class Volume(unittest.TestCase):
    def test_near_identical_means_different_heavy_practice(self):
        base = [[50, 1, 5], [60, 1, 4], [70, 2, 3]]
        for end, n, pct, heavy in (([[80, 2, 3], [90, 3, 2]], 27, 71.5, 6),
                                   ([[80, 6, 3]], 33, 71.2, 0)):
            out = powerlifting_load.summarize(base + end, 'percent')
            self.assertEqual((out['lifts'], round(out['mean_pct'], 1)), (n, pct))
            self.assertEqual(out['reps_by_pct']['90-100'], heavy)
            self.assertIsNone(out['volume_kg'])

    def test_six_week_bench_example_final_three_weeks(self):
        a = [[50, 1, 3], [60, 1, 3], [70, 2, 3]]
        b = [[55, 1, 3], [65, 1, 3], [75, 2, 3]]
        d = [[50, 1, 3], [60, 1, 3], [70, 2, 2]]
        weeks = (
            a + [[80, 3, 2], [90, 2, 1], [80, 2, 2]] + b + [[85, 3, 2], [80, 2, 3]]
            + a + [[80, 5, 3]] + b[:2] + [[75, 5, 2]],
            a + [[80, 4, 2]] + d + [[80, 3, 1]] + a + [[75, 4, 2]],
            d + [[75, 2, 1], [50, 1, 3], [60, 2, 3], [70, 3, 1]])
        for rows, expected in zip(weeks, [(91, 72.4, 90), (53, 67.7, 80), (24, 61.7, 75)]):
            out = powerlifting_load.summarize(rows, 'percent')
            self.assertEqual((out['lifts'], round(out['mean_pct'], 1), out['peak_pct']), expected)

    def test_kg_no_invented_1rm(self):
        out = powerlifting_load.summarize([[80, 3, 3], [75, 2, 5]], 'kg')
        self.assertEqual((out['lifts'], out['volume_kg']), (19, 1470))
        self.assertIsNone(out['mean_pct'])
        self.assertIsNone(out['reps_by_pct'])

    def test_inclusive_boundaries_are_counted_once(self):
        rows = [[x, 1, 1] for x in (69.5, 70, 80, 90, 100, 102.5)]
        out = powerlifting_load.summarize(rows, 'kg', 100)
        self.assertEqual(list(out['reps_by_pct'].values()), [1, 1, 1, 2, 1])
        self.assertTrue(out['check_reference'])

    def test_invalid_load_or_set_count(self):
        for rows in ([], [[None, 1, 2]], [[True, 1, 2]], [[60, 2.5, 1]],
                     [[60, 1, -3]], [[60, 1, 0]], [[float('nan'), 1, 2]]):
            with self.assertRaises(ValueError):
                powerlifting_load.summarize(rows, 'kg')
        with self.assertRaises(ValueError):
            powerlifting_load.summarize([[80, 3, 3]], 'percent', 100)


class Starter(unittest.TestCase):
    def test_portable_and_closed_to_private_inputs(self):
        data = release.collect()
        self.assertEqual([p for p in data if p.startswith('coach-data/')], ['coach-data/INDEX.md'])
        self.assertTrue({'AGENTS.md', 'COACH.md', 'README.md', 'ATTRIBUTION.md'} <= data.keys())
        self.assertNotIn('danya', ''.join(data.values()).lower())
        self.assertNotIn('dke568', ''.join(data.values()).lower())
        self.assertFalse(any('user-context.json' in p or '.github/' in p for p in data))
        self.assertNotRegex(data['COACH.md'], r'\]\((?!https?://)')
        self.assertEqual(release.fingerprints(data),
                         json.loads((ROOT / 'starter/reviewed.json').read_text(encoding='utf-8')))

    def test_release_links_and_validation_in_an_empty_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'new'
            release.export(directory)
            with self.assertRaises(ValueError):
                release.export(directory)
            for path in directory.rglob('*.md'):
                for link in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
                    if not link.startswith(('https://', 'http://', '#')):
                        target = (path.parent / link.split('#')[0]).resolve()
                        self.assertIn(directory.resolve(), target.parents)
                        self.assertTrue(target.is_file(), (path, link))
            script = directory / 'science-based-coach/scripts/validate_pack.py'
            result = subprocess.run([sys.executable, '-B', str(script)], cwd=directory,
                                    check=True, capture_output=True, encoding='utf-8')
            self.assertEqual(json.loads(result.stdout)['training_modes'], 3)

    def test_changed_materials_refused_before_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sample'
            path.write_text('Read coach-data/someone/CURRENT.md.', encoding='utf-8')
            with self.assertRaises(ValueError):
                release.reviewed_text(path.parent, path.name)

    def metadata(self):
        return dict(login='sample', repository_full_name='sample/coach', branch='main',
                    visibility='private', fork=False, push=True, authorized=True,
                    data_paths=['coach-data/INDEX.md'], head='1' * 40, tree='2' * 40,
                    recorded_at='2026-01-15')

    def test_refuse_foreign_public_or_nonempty_athlete_data(self):
        for patch in (dict(authorized=False), dict(login='different'), dict(push=False),
                      dict(visibility='public'), dict(fork=True), dict(data_paths=[]),
                      dict(data_paths=['coach-data/INDEX.md', 'coach-data/me/profile.json'])):
            with self.assertRaises(ValueError):
                start_diary.initial_bundle(dict(self.metadata(), **patch))

    def test_clean_start_followed_by_preference_not_workout(self):
        bundle = start_diary.initial_bundle(self.metadata())
        self.assertEqual(bundle['status'], 'prepared_not_saved')
        files = {f['path']: f['content'] for f in bundle['files']}
        self.assertTrue(all(f['before_sha256'] is None for f in bundle['files']))
        prefix = 'coach-data/me/'
        self.assertTrue(all(name.startswith(prefix) for name in files))
        self.assertEqual(files[prefix + 'events.jsonl'], '')
        self.assertEqual(state_summary.verify({k[len(prefix):]: v for k,v in files.items()})['status'], 'verified')
        profile = json.loads(files[prefix + 'profile.json'])
        self.assertNotIn('training_mode', profile)
        profile['training_mode'] = dict(mode='strength', source='user_report',
                                        status='confirmed', selected_at='2026-01-16')
        snapshot = dict(schema_version=1, files=files, head='3' * 40, tree='4' * 40,
                        config=json.loads(files[prefix + 'storage.json']))
        change = dict(schema_version=1, id='my-goal', athlete_id='me',
                      publication_scope='training_only', kind='preference_update', status='confirmed',
                      recorded_at='2026-01-16', source=dict(kind='user_report', note='My goal'),
                      summary='Strength', reason='User preference', next_step='Plan week',
                      updates={'profile.json': dict(content=json.dumps(profile),
                               before_sha256=fork_diary.sha256(files[prefix + 'profile.json']))})
        second = fork_diary.prepare(snapshot, change)
        updates = {f['path']: f['content'] for f in second['files']}
        self.assertNotIn(prefix + 'events.jsonl', updates)
        self.assertEqual(json.loads(updates[prefix + 'summary.json'])['training_mode']['mode'], 'strength')
