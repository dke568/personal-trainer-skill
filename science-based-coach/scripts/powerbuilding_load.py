#!/usr/bin/env python3
"""Read-only counters for one lift, one muscle, one scope and one time span."""
import argparse
import json

import hypertrophy_load
import powerlifting_load


def summarize(rows, kind, heavy_kg=None, days=7):
    """Rows: [session, lift_kg, sets, reps, role, effort].

    Both kg and reps must be null for assistance. Session IDs group repeated
    rows for the same workout. Role and effort come from the caller.
    """
    if kind not in ('plan', 'performed'):
        raise ValueError('kind must be plan or performed')
    if not isinstance(rows, list) or not rows:
        raise ValueError('provide at least one set group')
    if type(days) is not int or days < 1:
        raise ValueError('days must be a positive integer')
    threshold = None if heavy_kg is None else powerlifting_load.positive(heavy_kg)
    lifts, lift_sessions = [], set()
    heavy = None if threshold is None else 0
    sessions = {}
    counts = {tag: {'direct': 0, 'indirect': 0} for tag in ('work', 'technique', 'unknown')}
    for row in rows:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError('expected [session, lift_kg, sets, reps, role, effort]')
        session, kg, sets, reps, role, effort = row
        if type(session) is not int or session < 1 or type(sets) is not int or sets < 1:
            raise ValueError('session and sets must be positive integers')
        if role not in ('direct', 'indirect', 'none') or effort not in tuple(counts):
            raise ValueError('choose direct/indirect/none and work/technique/unknown')
        if (kg is None) != (reps is None):
            raise ValueError('only accessory rows omit both kg and reps')
        if kg is None and role == 'none':
            raise ValueError('row relates to neither target')
        if kg is not None:
            load = powerlifting_load.positive(kg)
            if type(reps) is not int or reps < 1:
                raise ValueError('reps must be a positive integer')
            lifts.append([kg, sets, reps])
            lift_sessions.add(session)
            if threshold is not None and load >= threshold:
                heavy += sets * reps

        # Technical practice stays visible. Never infer effort from kg alone.
        pair = sessions.setdefault(session, [0, 0])
        if role != 'none':
            counts[effort][role] += sets
            if effort == 'work':
                pair[int(role == 'indirect')] += sets

    if not lifts:
        raise ValueError('include a target lift or use hypertrophy_load for muscles alone')
    movement = powerlifting_load.summarize(lifts, 'kg')
    work = hypertrophy_load.summarize(list(sessions.values()), days)
    unknown = counts['unknown']
    return {
        'kind': kind,
        'days': days,
        'lift': {
            'sessions': len(lift_sessions),
            'sets': sum(row[1] for row in lifts),
            'reps': movement['lifts'],
            'volume_kg': movement['volume_kg'],
            'heavy_kg': heavy_kg,
            'reps_at_or_above': heavy,
        },
        'muscle': {
            'work': work,
            'technique': counts['technique'],
            'unknown': unknown,
            'classification_complete': not any(unknown.values()),
            'fractional_if_unknown_is_work': (
                work['fractional'] + unknown['direct'] + unknown['indirect'] / 2
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kind', required=True, choices=('plan', 'performed'))
    parser.add_argument('--days', type=int, default=7)
    parser.add_argument('--heavy-kg', type=float, help='Optional inclusive threshold in kg')
    parser.add_argument('--rows', required=True,
                        help='JSON [[session, lift_kg, sets, reps, role, effort], ...]')
    args = parser.parse_args()
    try:
        stats = summarize(json.loads(args.rows), args.kind, args.heavy_kg, args.days)
        print(json.dumps(stats, indent=2, allow_nan=False))
    except (ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
