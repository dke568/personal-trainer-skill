#!/usr/bin/env python3
"""Compare set-count conventions for one muscle. Does not read or write a diary."""
import argparse
import json


def summarize(rows, days=7):
    """Rows are [direct sets, indirect sets] per session for the entire span."""
    if type(days) is not int or days < 1:
        raise ValueError('days must be a positive integer')
    if not isinstance(rows, list) or not rows:
        raise ValueError('provide at least one session, use [0, 0] for a confirmed zero')
    direct = indirect = sessions = 0
    peak = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError('each session must be [direct, indirect]')
        if any(type(n) is not int or n < 0 for n in row):
            raise ValueError('counts must be known, non-negative integers')
        d, i = row
        direct += d
        indirect += i
        sessions += int(d + i > 0)
        peak = max(peak, 2 * d + i)

    def weekly(value):
        return round(value * 7 / days, 4)

    return {
        'days': days,
        'sessions_with_work': sessions,
        'direct': direct,
        'indirect': indirect,
        'fractional': (2 * direct + indirect) / 2,
        'peak_fractional_session': peak / 2,
        'per_7_days': {
            'sessions_with_work': weekly(sessions),
            'direct_only': weekly(direct),
            'fractional': round((2 * direct + indirect) * 7 / (2 * days), 4),
            'all_as_direct': weekly(direct + indirect),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rows', required=True, help='JSON [[direct, indirect], ...] per session')
    parser.add_argument('--days', type=int, default=7, help='calendar span including rest days')
    args = parser.parse_args()
    try:
        stats = summarize(json.loads(args.rows), args.days)
        print(json.dumps(stats, indent=2, allow_nan=False))
    except (ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
