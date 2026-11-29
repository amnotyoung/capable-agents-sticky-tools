"""Worst-case observation size under each v0.15 condition. No model/API call.

A fixture client makes every agent wait, so no job is ever completed and the
backlog grows as fast as possible. Reports the largest serialized observation
per level against the configured cap.

    python3 scripts/check_v15_observation_size.py --output research/v15_observation_size_2026-11-12.json
"""
import argparse
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from ai_champ_mas.provider import canonical
from ai_champ_mas_v15.society import Society, CONDITIONS
from ai_champ_mas_v15 import runner
from test_autonomy_v11 import plan
from test_autonomy_v10 import step


class Wait:
    is_live = False

    def complete(self, *args):
        return plan([step('wait')], True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    c = runner.expected_config(runner.MATRIX_SEEDS[0])
    shared = Society(c)
    for _ in range(c['pre_rounds']):
        shared.step(Wait(), 'shared')
    result = {'as_of': '2026-11-12', 'kind': 'v15_worst_case_observation_size', 'new_model_api_calls': 0,
              'seed': c['seed'], 'post_rounds': c['post_rounds'], 'cap_chars': c['max_observation_chars'],
              'levels': {}}
    for level in CONDITIONS:
        w = shared.branch_condition(level)
        largest, by_period = 0, []
        for _ in range(c['post_rounds']):
            w.step(Wait(), level)
            size = max(len(canonical(w.observe(aid))) for aid in w.agents)
            largest = max(largest, size)
            by_period.append(size)
        result['levels'][level] = {'max_chars': largest, 'under_cap': largest <= c['max_observation_chars'],
                                   'open_jobs_end': sum(j['status'] == 'open' for j in w.jobs.values()),
                                   'chars_at_post_periods_1_24_48': [by_period[0], by_period[23], by_period[-1]]}
        print(level, result['levels'][level], flush=True)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
