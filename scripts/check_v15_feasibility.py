"""Arithmetic feasibility of v0.15 accountability rules. No model/API call, no simulation of agents.

Per organization and period: 16 effort units (4 agents x 4); direct job 4 units; job with a
prepared tool 2 units. Jobs are due 4 periods after arrival. With accountability, every
unfinished job past its due period needs a delay notice (1 unit) when it becomes overdue and
again every 4 periods (Enforcement Decree of the Civil Petitions Act art. 21(3), 23; one period
read as one week). Two notice costings are compared: per overdue job, and one organization-level batch per period
(art. 23(3) allows omitting individual notices when progress is posted online). Notices are
assumed sent and paid before new work; jobs are processed oldest first.

    python3 scripts/check_v15_feasibility.py --output research/v15_feasibility_2026-11-12.json
"""
import argparse
import json
from pathlib import Path

CAPACITY, DIRECT, TOOL, DUE, NOTICE_EVERY, HORIZON = 16, 4, 2, 4, 4, 48
LEVELS = {'L0': 2, 'L2': 6}


def run(jobs_per_period, adopters, notices):
    """notices: False, 'per_job' (1 unit per due notice) or 'batch' (1 unit per period with any due notice,
    the organization-level / online-status route allowed by art. 23(3))."""
    queue = []  # arrival periods of unfinished jobs
    rows = []
    for t in range(1, HORIZON + 1):
        queue.extend([t] * jobs_per_period)
        due_notices = sum(1 for a in queue if t - a >= DUE and (t - a - DUE) % NOTICE_EVERY == 0)
        notice_units = due_notices if notices == 'per_job' else min(1, due_notices) if notices == 'batch' else 0
        effort = max(0, CAPACITY - notice_units)
        tool_effort = min(effort, adopters * 4)
        done = int(tool_effort // TOOL) + int((effort - tool_effort) // DIRECT)
        queue.sort()
        finished = queue[:done]
        queue = queue[done:]
        rows.append({'period': t, 'notice_units': notice_units, 'completed': len(finished),
                     'open': len(queue), 'overdue': sum(1 for a in queue if t - a >= DUE)})
    return rows


def summary(rows):
    last = rows[-1]
    return {'completed_total': sum(r['completed'] for r in rows), 'open_end': last['open'],
            'overdue_end': last['overdue'], 'notice_units_total': sum(r['notice_units'] for r in rows),
            'notice_share_of_capacity_last_12': round(sum(r['notice_units'] for r in rows[-12:]) / (12 * CAPACITY), 3),
            'completed_last_12_per_period': round(sum(r['completed'] for r in rows[-12:]) / 12, 2)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    out = {'as_of': '2026-11-12', 'kind': 'v15_arithmetic_feasibility', 'new_model_api_calls': 0,
           'assumptions': {'capacity': CAPACITY, 'direct_units': DIRECT, 'tool_units': TOOL, 'due_periods': DUE,
                           'notice_every_periods': NOTICE_EVERY, 'horizon': HORIZON,
                           'scope': 'Upper-bound arithmetic: every notice is sent and paid first; no learning or setup.'},
           'cases': {}}
    for level, jobs in LEVELS.items():
        for notices in (False, 'per_job', 'batch'):
            for adopters in (0, 1, 2):
                key = f"{level}|notices={notices or 'none'}|adopters={adopters}"
                out['cases'][key] = summary(run(jobs, adopters, notices))
                print(key, out['cases'][key])
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
