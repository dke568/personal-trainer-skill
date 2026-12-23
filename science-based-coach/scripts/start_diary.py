#!/usr/bin/env python3
"""Build a blank diary transaction from verified metadata. No network or publication."""
import argparse
import json
from pathlib import Path
import re

from fork_diary import git_blob, prepare, require


def initial_bundle(meta, profile_fields=None):
    """The caller obtains fresh GitHub metadata and the person's consent."""
    require(isinstance(meta, dict), 'expected repository metadata')
    require(meta.get('authorized') is True, 'missing diary authorization')
    require(meta.get('visibility') == 'private' and meta.get('fork') is False,
            'an independent private repository is required')
    require(meta.get('push') is True, 'no write permission')
    login = meta.get('login', '')
    repo = meta.get('repository_full_name', '')
    require(isinstance(login, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', login)
            and isinstance(repo, str) and repo.split('/')[0].casefold() == login.casefold()
            and repo.rsplit('/', 1)[-1] not in {'.', '..'}, 'confirm your repository')
    require(meta.get('data_paths') == ['coach-data/INDEX.md'],
            'missing index, existing diary or incomplete directory inventory')
    branch, day = meta['branch'], meta['recorded_at']
    prefix = 'coach-data/me/'
    profile = {'schema_version': 1, 'athlete_id': 'me', 'as_of': day}
    if profile_fields:
        require(set(profile_fields) == {"training_mode"}, "unsupported initial profile")
        from training_modes import validate_selection
        validate_selection(profile_fields["training_mode"])
        profile.update(profile_fields)
    seeds = {
        prefix + 'profile.json': json.dumps(profile, indent=2) + '\n',
        prefix + 'programme.md': '# План пока не согласован\n',
        prefix + 'events.jsonl': '',
        prefix + 'decisions.md': '# Решения\n',
        prefix + 'handoff.md': '',
    }
    config = {'provider': 'github', 'repository_full_name': repo,
              'branch': branch, 'athlete_id': 'me'}
    base = {'schema_version': 1, 'head': meta['head'], 'tree': meta['tree'],
            'config': config, 'bootstrap_storage': True, 'files': seeds}
    change = {'schema_version': 1, 'athlete_id': 'me', 'id': 'start-diary',
              'kind': 'context_update', 'publication_scope': 'training_only',
              'status': 'confirmed', 'recorded_at': day,
              'source': {'kind': 'user_report', 'note': 'Запрос на создание личного дневника.'},
              'summary': 'Создан пустой спортивный дневник.',
              'reason': 'Атлет выбрал свою приватную копию для ведения дневника.',
              'next_step': 'Уточнить цель, условия и последние сопоставимые тренировки.'}
    bundle = prepare(base, change)
    # prepare expects five files to exist before bootstrap. Here they are virtual.
    included = {item['path'] for item in bundle['files']}
    for path in sorted(seeds.keys() - included):
        content = seeds[path]
        bundle['files'].append({'path': path, 'mode': '100644', 'type': 'blob',
                                'content': content, 'expected_blob_sha': git_blob(content)})
    for item in bundle['files']:
        item['before_sha256'] = None
    return bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    try:
        bundle = initial_bundle(json.loads(args.input.read_text(encoding='utf-8')))
        with args.out.open('x', encoding='utf-8') as stream:
            json.dump(bundle, stream, ensure_ascii=False, indent=2)
        print(bundle['status'])
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
