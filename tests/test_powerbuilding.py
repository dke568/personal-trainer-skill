"""Read-only hybrid calculations, chapter consistency and portable export."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'science-based-coach'
PB = SKILL / 'references' / 'disciplines' / 'powerbuilding'
sys.path[:0] = [str(ROOT / 'tools'), str(SKILL / 'scripts')]

import export_starter
import powerbuilding_load as pb
import training_modes


class Accounting(unittest.TestCase):
    def test_unknown_is_separate_and_accessories_do_not_inflate_tonnage(self):
        rows = [[1, 67.5, 3, 8, 'direct', 'work'],
                [2, 77.5, 4, 4, 'direct', 'unknown'],
                [2, None, 2, None, 'direct', 'work']]
        out = pb.summarize(rows, 'plan', 85)
        self.assertEqual(out['lift'], dict(sessions=2, sets=7, reps=40, volume_kg=2860,
                                           heavy_kg=85, reps_at_or_above=0))
        m = out['muscle']
        self.assertFalse(m['classification_complete'])
        self.assertEqual(m['unknown']['direct'], 4)
        self.assertEqual(m['work']['direct'], 5)
        self.assertEqual(m['fractional_if_unknown_is_work'], 9)

    def test_technical_reps_are_practice(self):
        rows = [[1, 85, 2, 1, 'direct', 'technique'], [1, 87.5, 2, 2, 'direct', 'technique'],
                [2, 72.5, 3, 6, 'direct', 'work'], [2, None, 2, None, 'direct', 'work']]
        out = pb.summarize(rows, 'performed', 85)
        self.assertEqual(out['kind'], 'performed')
        self.assertEqual(out['lift']['sessions'], 2)
        self.assertEqual(out['lift']['reps_at_or_above'], 6)
        self.assertEqual(out['muscle']['technique']['direct'], 4)
        self.assertTrue(out['muscle']['classification_complete'])
        self.assertEqual(out['muscle']['work']['sessions_with_work'], 1)
        self.assertEqual(out['muscle']['work']['fractional'], 5)

    def test_indirect_and_session_grouping(self):
        rows = [[1, 77.5, 4, 4, 'indirect', 'work'], [2, 67.5, 3, 8, 'indirect', 'work'],
                [2, None, 3, None, 'direct', 'work']]
        out = pb.summarize(rows, 'plan', days=14)
        self.assertIsNone(out['lift']['reps_at_or_above'])
        calc = out['muscle']['work']
        self.assertEqual(calc['fractional'], 6.5)
        self.assertEqual(calc['per_7_days']['fractional'], 3.25)
        self.assertEqual(calc['peak_fractional_session'], 4.5)
        rows[0][-1] = 'unknown'
        opts = pb.summarize(rows, 'plan', days=14)['muscle']
        self.assertEqual(opts['work']['fractional'], 4.5)
        self.assertEqual(opts['fractional_if_unknown_is_work'], 6.5)

    def test_ussr_pyramid_and_warmup_scope(self):
        rows = [[1, kg, 1, reps, 'direct', 'unknown'] for kg, reps in
                [(60, 8), (75, 6), (80, 5), (85, 4), (90, 3), (95, 2)]]
        for offset, lifts, total in [(0, 28, 2130), (1, 20, 1650)]:
            study = pb.summarize(rows[offset:], 'plan', 85)['lift']
            self.assertEqual((study['reps'], study['volume_kg']), (lifts, total))
            self.assertEqual(study['reps_at_or_above'], 9)

    def test_bench_weeks_as_printed(self):
        weeks = (PB / 'load.md').read_text(encoding='utf-8')
        records = [line.strip('|').split('|') for line in weeks.splitlines()
                   if re.match(r'^\| \d+ \|', line)]
        self.assertEqual(len(records), 8)
        for i, record in enumerate(records):
            week, first, second, fly, reps, heavy, tonnage = [s.strip() for s in record]
            self.assertEqual(i+1, int(week))
            rows = []
            for n, text in enumerate([first, second], 1):
                sets, r, kg = re.fullmatch(r'(\d+)×(\d+) по ([\d,]+)', text).groups()
                rows.append([n, float(kg.replace(',', '.')), int(sets), int(r), 'direct', 'unknown'])
            if int(fly):
                rows.append([2, None, int(fly), None, 'direct', 'work'])
            stats = pb.summarize(rows, 'plan', 85)['lift']
            self.assertEqual((stats['reps'], stats['reps_at_or_above'], stats['volume_kg']),
                             (int(reps), int(heavy), float(tonnage.replace(',', '.'))))

    def test_reject_ambiguous_malformed_or_nonfinite_inputs(self):
        row = [1, 80, 2, 3, 'direct', 'work']
        for pos, bad in [(0, False), (0, 0), (1, True), (1, None), (1, float('nan')),
                         (1, -3), (2, 2.5), (3, 0), (3, None), (4, 'primary'), (5, []),
                         (5, 'warmup')]:
            new = row.copy()
            new[pos] = bad
            with self.subTest(row=new), self.assertRaises(ValueError):
                pb.summarize([new], 'plan')
        for data in ([], [row[:-1]], [[1, None, 3, None, 'direct', 'work']],
                     [row, [2, None, 2, None, 'none', 'unknown']]):
            with self.assertRaises(ValueError):
                pb.summarize(data, 'performed')
        for args in [('both',), ('plan', 0), ('performed', float('inf')), ('plan', None, False)]:
            with self.assertRaises(ValueError):
                pb.summarize([row], *args)


class Integration(unittest.TestCase):
    def test_hybrid_prerequisites_and_portable_chapter(self):
        for priority in ['strength', 'hypertrophy']:
            g = training_modes.guidance('hybrid', priority)
            self.assertEqual(g['discipline']['status'], 'ready')
            self.assertEqual(g['primary_outcome'], training_modes.guidance(priority)['primary_outcome'])
            self.assertEqual(g['status'], 'guidance_only_not_selected_or_saved')
        with self.assertRaises(ValueError):
            training_modes.guidance('hybrid')
        data = export_starter.collect()
        for filename in ['README.md', 'schools.md', 'load.md', 'evidence.md']:
            text = data[(PB / filename).relative_to(ROOT).as_posix()]
            self.assertIn(text.splitlines()[0], data['COACH.md'])
            self.assertNotIn('{{', text)
        self.assertIn('27042999', data['COACH.md'])
        self.assertNotIn('powerbuilding_load.py', data['COACH.md'])

    def test_published_command_works_from_a_clean_export(self):
        example = (PB / 'load.md').read_text(encoding='utf-8')
        command = next(line for line in example.splitlines() if line.startswith('python '))
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'new'
            export_starter.export(directory)
            result = subprocess.run([sys.executable, '-B', *shlex.split(command)[1:]],
                                    check=True, capture_output=True, cwd=directory, encoding='utf-8')
            parsed = json.loads(result.stdout)
            self.assertEqual(parsed['lift']['volume_kg'], 2860)
            self.assertEqual(parsed['muscle']['fractional_if_unknown_is_work'], 9)
            self.assertEqual(list((directory / 'coach-data').iterdir()),
                             [directory / 'coach-data' / 'INDEX.md'])


if __name__ == '__main__':
    unittest.main()
