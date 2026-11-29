"""Arithmetic feasibility for the v0.14 workload levels. No model/API call, no simulation.

Per organization: 4 focal agents x effort 4 = 16 units per period.
Direct work per job: inspect 1 + submit 3 = 4 units.
Reusing a prepared tool per job: inspect 1 + run_artifact 1 = 2 units.
Setup for one adopter: request_sandbox 1 + prepare_artifact 1 (+ read_reference 2 if the
dictionary is missing), plus the organization's sandbox delay (0, 1 or 2 periods).

    python3 scripts/check_v14_feasibility.py --output research/v14_feasibility_2026-11-12.json
"""
import argparse
import json
from math import ceil
from pathlib import Path

AGENTS, EFFORT, DIRECT, TOOL = 4, 4, 4, 2
LEVELS = {'L0_reference': 2.0, 'L1_typical': 4.5, 'L2_high': 6.0}
SETUP = {'without_dictionary': 4, 'with_dictionary': 2}
DELAYS = {'org0': 0, 'org1': 1, 'org2': 2}
HORIZON = 48


def jobs_cleared(adopters):
    return adopters * EFFORT / TOOL + (AGENTS - adopters) * EFFORT / DIRECT


def level_row(jobs):
    row = {'jobs_per_period': jobs, 'demand_units_direct': jobs * DIRECT, 'capacity_units': AGENTS * EFFORT,
           'ratio': jobs * DIRECT / (AGENTS * EFFORT)}
    row['all_direct'] = {'jobs_cleared': jobs_cleared(0), 'unmet_jobs_per_period': max(0.0, jobs - jobs_cleared(0)),
                         'backlog_after_48': max(0.0, jobs - jobs_cleared(0)) * HORIZON,
                         'unmet_share': max(0.0, 1 - jobs_cleared(0) / jobs)}
    needed = next((k for k in range(AGENTS + 1) if jobs_cleared(k) >= jobs), None)
    row['adopters_needed_to_clear'] = needed
    row['by_adopters'] = {k: {'jobs_cleared': jobs_cleared(k), 'slack_units': (jobs_cleared(k) - jobs) * DIRECT if jobs_cleared(k) >= jobs else 0,
                              'unmet_share': max(0.0, 1 - jobs_cleared(k) / jobs)} for k in range(AGENTS + 1)}
    return row


def break_even():
    # One adopter handling one job per period that it would otherwise do directly saves TOOL units per job.
    out = {}
    for kind, cost in SETUP.items():
        for org, delay in DELAYS.items():
            jobs = ceil(cost / (DIRECT - TOOL))
            out[f'{kind}:{org}'] = {'setup_units': cost, 'sandbox_delay_periods': delay,
                                    'jobs_to_recover_setup': jobs}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = {'as_of': '2026-11-12', 'kind': 'v14_arithmetic_feasibility', 'new_model_api_calls': 0,
              'assumptions': {'agents_per_org': AGENTS, 'effort_per_agent': EFFORT, 'direct_units_per_job': DIRECT,
                              'tool_units_per_job': TOOL, 'horizon_post_periods': HORIZON,
                              'scope': 'Ignores learning, messaging, reference changes and decision caps; upper-bound arithmetic only.'},
              'levels': {name: level_row(jobs) for name, jobs in LEVELS.items()},
              'setup_break_even': break_even(),
              'calibration': 'research/v14_workload_calibration_2026-11-12.json'}
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    for name, row in result['levels'].items():
        print(name, 'ratio', row['ratio'], 'unmet if all direct', round(row['all_direct']['unmet_share'], 3),
              'backlog48', row['all_direct']['backlog_after_48'], 'adopters needed', row['adopters_needed_to_clear'])


if __name__ == '__main__':
    main()
