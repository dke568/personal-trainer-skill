"""Anonymous examples for the bodybuilding handbook and release bundle."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'science-based-coach'
BB = SKILL / 'references' / 'disciplines' / 'bodybuilding'
sys.path[:0] = [str(ROOT / 'tools'), str(SKILL / 'scripts')]
import export_starter
import hypertrophy_load
import training_modes


class MuscleVolume(unittest.TestCase):
    def test_three_conventions(self):
        rows = [[2, 4], [2, 4]]
        data = hypertrophy_load.summarize(rows)
        self.assertEqual((data['direct'], data['indirect']), (4, 8))
        self.assertEqual(data['per_7_days'], {
            'direct_only': 4, 'fractional': 8, 'all_as_direct': 12, 'sessions_with_work': 2})
        self.assertEqual(data['peak_fractional_session'], 4)

    def test_rearrange_same_week(self):
        a = hypertrophy_load.summarize([[9, 0]])
        b = hypertrophy_load.summarize([[3, 0], [3, 0], [0, 0], [3, 0]])
        self.assertEqual(a['fractional'], b['fractional'])
        self.assertEqual(b['peak_fractional_session'], 3)
        self.assertEqual(b['sessions_with_work'], 3)

    def test_odd_set_and_same_day_sessions(self):
        a = hypertrophy_load.summarize([[0, 1], [1, 0]], 1)
        self.assertEqual(a['fractional'], 1.5)
        self.assertEqual(a['sessions_with_work'], 2)
        self.assertEqual(a['per_7_days']['fractional'], 10.5)

    def test_zane_calendar_not_observed_sessions(self):
        old = 'ABC-' * 21
        new = ('A-BC-' * 3 + 'A-B-C-') * 4
        for calendar, total, target, avg in [(old, 63, 21, 10.5), (new, 48, 16, 8)]:
            self.assertEqual(len(calendar), 84)
            self.assertEqual(len(calendar.replace('-', '')), total)
            for group in 'ABC':
                rows = [[6 if day == group else 0, 0] for day in calendar if day != '-']
                d = hypertrophy_load.summarize(rows, len(calendar))
                self.assertEqual(d['sessions_with_work'], target)
                self.assertEqual(d['per_7_days']['direct_only'], avg)

    def test_known_zero_and_unknown(self):
        self.assertEqual(hypertrophy_load.summarize([[0, 0]])['sessions_with_work'], 0)
        for rows in (None, {}, [], [[0]], [1, 2], [[-1, 0]], [[1, True]], [[1, None]],
                     [[1.0, 2]], [[1, '2']], [[1, 2, 3]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                hypertrophy_load.summarize(rows)
        for span in (0, -1, True, 1.5, '7'):
            with self.subTest(span=span), self.assertRaises(ValueError):
                hypertrophy_load.summarize([[1, 0]], span)

    def test_published_example(self):
        p = subprocess.run([sys.executable, '-B', str(SKILL / 'scripts' / 'hypertrophy_load.py'),
                            '--days', '21', '--rows', '[[6,0],[6,0],[6,0],[6,0]]'],
                           check=True, capture_output=True, encoding='utf-8')
        self.assertEqual(json.loads(p.stdout)['per_7_days']['direct_only'], 8)


class BodybuildingGuide(unittest.TestCase):
    def test_dev_routing_and_portable_text(self):
        guide = training_modes.guidance('hypertrophy')
        self.assertEqual(guide['discipline']['status'], 'ready')
        self.assertEqual(guide['status'], 'guidance_only_not_selected_or_saved')
        self.assertEqual(training_modes.guidance('hybrid', 'hypertrophy')['discipline']['status'],
                         'reserved')
        data = export_starter.collect()
        for filename in ('README.md', 'load.md', 'schools.md', 'evidence.md', 'season.md'):
            path = BB / filename
            self.assertIn(path.relative_to(ROOT).as_posix(), data)
            self.assertIn(path.read_text(encoding='utf-8').splitlines()[0], data['COACH.md'])
        self.assertNotIn('hypertrophy_load.py', data['COACH.md'])
        self.assertIn('science-based-coach/scripts/hypertrophy_load.py', data)
        self.assertIn('41343037', data['COACH.md'])
        self.assertNotIn('{{', data['COACH.md'])


if __name__ == '__main__':
    unittest.main()
