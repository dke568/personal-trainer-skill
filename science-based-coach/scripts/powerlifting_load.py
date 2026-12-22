#!/usr/bin/env python3
"""One variant, one reference and a preselected scope. Read-only, no diary access."""
import argparse
from decimal import Decimal
import json
import math


def positive(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("load and reference must be finite positive numbers")
    return Decimal(str(value))


def summarize(rows, unit, reference_kg=None):
    """Rows are [load, sets, reps]. Percentages always refer to the same basis."""
    if unit not in ('kg', 'percent') or not isinstance(rows, list) or not rows:
        raise ValueError("choose kg or percent and provide a non-empty list")
    if unit == 'percent' and reference_kg is not None:
        raise ValueError("reference_kg is only for loads given in kg")
    base = None if reference_kg is None else positive(reference_kg)
    count = 0
    total = Decimal(0)
    zones = {'<70': 0, '70-<80': 0, '80-<90': 0, '90-100': 0, '>100': 0}
    peak = Decimal(0)
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 3:
            raise ValueError("each entry needs load, sets, reps")
        load, sets, reps = row
        if not all(type(v) is int and v > 0 for v in (sets, reps)):
            raise ValueError("sets and reps must be positive integers")
        weight = positive(load)
        n = sets * reps
        count += n
        total += weight * n
        if unit == 'kg' and base is None:
            continue
        pct = weight if unit == 'percent' else weight * 100 / base
        peak = max(peak, pct)
        zone = ('<70' if pct < 70 else '70-<80' if pct < 80 else
                '80-<90' if pct < 90 else '90-100' if pct <= 100 else '>100')
        zones[zone] += n
    pct_total = total if unit == 'percent' else (total * 100 / base if base else None)
    return {
        'lifts': count,
        'volume_kg': float(total) if unit == 'kg' else None,
        'mean_kg': float(total / count) if unit == 'kg' else None,
        'mean_pct': float(pct_total / count) if pct_total is not None else None,
        'peak_pct': float(peak) if pct_total is not None else None,
        'reps_by_pct': zones if pct_total is not None else None,
        'check_reference': bool(zones['>100']),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unit', choices=['kg', 'percent'], required=True)
    parser.add_argument('--reference-kg', type=float)
    parser.add_argument('--rows', required=True, help='JSON [[load, sets, reps], ...]')
    args = parser.parse_args()
    try:
        result = summarize(json.loads(args.rows), args.unit, args.reference_kg)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
