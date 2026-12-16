"""Attempted-mark calculation and structural validation, independent of printed totals.

Rows carry group (choice group), option (alternative inside a group) and marks.
attempts[group] = number of options a student must answer in that group.
"""
from collections import OrderedDict


def options(rows):
    groups = OrderedDict()
    for r in rows:
        g = groups.setdefault(r.get('group') or ('Q' + str(r.get('q'))), OrderedDict())
        g.setdefault(r.get('option') or ('Q' + str(r.get('q'))), []).append(r)
    return groups


def audit(s):
    """Return dict(total, issues[list of dict(level, text)], groups[...])."""
    rows = s.get('rows', [])
    att = s.get('attempts', {})
    p = s.get('pattern', {})
    expected_q = p.get('question_marks', {}) or {}
    issues, out, total = [], [], 0
    for r in rows:
        if not isinstance(r.get('marks'), int) or r['marks'] < 1:
            issues.append(dict(level='error', text=f"{r.get('label')}: marks must be a positive whole number."))
    for g, opts in options(rows).items():
        sums = {o: sum(x['marks'] for x in xs if isinstance(x.get('marks'), int)) for o, xs in opts.items()}
        n = att.get(g, 1)
        if not isinstance(n, int) or n < 1 or n > len(sums):
            issues.append(dict(level='error', text=f'{g}: students must attempt between 1 and {len(sums)} option(s).'))
            n = max(1, min(len(sums), n if isinstance(n, int) else 1))
        vals = list(sums.values())
        if n < len(vals) and len(set(vals)) > 1:
            issues.append(dict(level='error', text=f'{g}: alternatives carry different marks ({", ".join(f"{k}={v}" for k, v in sums.items())}).'))
        got = sum(sorted(vals, reverse=True)[:n])
        total += got
        for o, xs in opts.items():
            exp = expected_q.get(o)
            parts = [x['marks'] for x in xs]
            if exp and sum(parts) != exp:
                issues.append(dict(level='error', text=f'{o}: {" + ".join(map(str, parts))} = {sum(parts)}, expected {exp}.'))
        out.append(dict(group=g, attempt=n, options=sums, counted=got))
    mm = p.get('max_marks') or s.get('paper', {}).get('max_marks')
    if mm and total != int(mm):
        issues.append(dict(level='error', text=f'Attempted marks {total} differ from maximum marks {mm}.'))
    return dict(total=total, max=mm, issues=issues, groups=out)


def attempted(s):
    return audit(s)['total']
