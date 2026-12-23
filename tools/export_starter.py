#!/usr/bin/env python3
"""Export only reviewed, portable training materials. Never clones or publishes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = 'science-based-coach/'
REF = SKILL + 'references/'
PL = REF + 'disciplines/powerlifting/'
BB = REF + 'disciplines/bodybuilding/'
PB = REF + 'disciplines/powerbuilding/'
FILES = {
    'README.md': 'starter/README.md', 'AGENTS.md': 'starter/AGENTS.md',
    'coach-data/INDEX.md': 'starter/INDEX.md',
    REF + 'fork-storage.md': 'starter/storage.md',
    SKILL + 'scripts/start_diary.py': 'starter/start_diary.py',
}
SHARED = [
    '.gitattributes', '.gitignore', 'ATTRIBUTION.md', SKILL + 'SKILL.md', SKILL + 'agents/openai.yaml',
    *(SKILL + 'scripts/' + name + '.py' for name in (
        'coach_tools', 'diary_backup', 'fork_diary', 'hypertrophy_load', 'powerlifting_load', 'powerbuilding_load',
        'state_summary', 'training_modes', 'validate_pack')),
    *(REF + name + '.md' for name in (
        'backup-recovery', 'coaching-framework', 'comparability', 'competition-curl', 'curl-evidence',
        'decision-matrix', 'evidence-dossiers', 'exercise-selection', 'health-boundaries', 'logging',
        'measurement', 'nutrition', 'progression-recovery', 'scientific-method', 'sleep-recovery',
        'supplements', 'training-modes', 'training')),
    *(REF + name + '.json' for name in (
        'critical-appraisals', 'curl-search', 'decision-cards', 'education-sources', 'evidence-coverage',
        'quantitative-evidence', 'search-log', 'sources', 'topics', 'training-modes')),
    *(REF + 'disciplines/' + section + 'README.md' for section in (
        '', 'powerlifting/', 'bodybuilding/', 'powerbuilding/')),
    PL + 'schools.md', PL + 'evidence.md', PL + 'load.md',
    BB + 'schools.md', BB + 'evidence.md', BB + 'load.md', BB + 'season.md',
    PB + 'schools.md', PB + 'evidence.md', PB + 'load.md',
]
FILES.update({name: name for name in SHARED})


def reviewed_text(root, name):
    path = root / name
    if path.resolve() != root.resolve() / name or not path.is_file():
        raise ValueError('missing or indirect input: ' + name)
    text = path.read_text(encoding='utf-8')
    if name == '.gitignore':
        text = text.replace('science-based-coach/references/user-context.json', '**/user-context.*')
    if re.search(r'dke568|danya|\bдан(?:я|и|ю|е|ей)\b|user-context\.json|'
                 r'coach-data/(?!me\b|INDEX\.md|[\x27\x22`])\w+|file_[a-z0-9]{16,}|'
                 r'github_pat_|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN .*PRIVATE KEY', text, re.I):
        raise ValueError('review blocked content in ' + name)
    return text


def compact(prompt, files):
    sections = [prompt.rstrip()]
    articles = ('README.md', 'schools.md', 'load.md', 'evidence.md')
    paths = [PL + n for n in articles] + [BB + n for n in (*articles, 'season.md')]
    for path in paths + [PB + n for n in articles]:
        name = path.rsplit('/', 1)[1]
        text = files[path]
        text = re.sub(r'^\[К?[^\n]*?\]\([^\n]*?\) · .*$', '', text, flags=re.M)
        text = re.sub(r'\[([^\]]+)\]\((?!https?://)[^)]+\)', r'\1', text)
        if name == 'load.md':
            text = text.split('## Проверить свой расчёт')[0]
        if name == 'evidence.md':
            text = text.split('## Как обновлять раздел')[0]
        sections.append(text.rstrip())
    return '\n\n'.join(sections) + '\n'


def collect(root=ROOT):
    data = {dest: reviewed_text(root, src) for dest, src in FILES.items()}
    data['.gitignore'] += '\n# Local diary is private by default.\n/coach-data/*/\n'
    data['COACH.md'] = compact(reviewed_text(root, 'starter/prompt.md'), data)
    return data


def fingerprints(data):
    return {name: hashlib.sha256(text.encode('utf-8')).hexdigest()
            for name, text in sorted(data.items())}


def export(dest, root=ROOT):
    data = collect(root)
    expected = json.loads((root / 'starter/reviewed.json').read_text(encoding='utf-8'))
    if fingerprints(data) != expected:
        raise ValueError('unreviewed changes: compare output with starter/reviewed.json')
    if dest.exists() or dest.is_symlink() or root.resolve() in dest.resolve().parents:
        raise ValueError('choose a new destination outside the source tree')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'starter'
        for name, text in data.items():
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode('utf-8'))
        stage.rename(dest)
    return len(data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out', type=Path, help='new directory outside this checkout')
    mode.add_argument('--fingerprints', action='store_true', help='print proposed hashes for review')
    args = parser.parse_args()
    if args.fingerprints:
        print(json.dumps(fingerprints(collect()), indent=2))
    else:
        print('exported', export(args.out), 'files')
