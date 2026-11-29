"""Write the 17 v0.14 configs and the freeze record. No model/API call. Refuses to overwrite.

    python3 scripts/freeze_v14.py
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import digest, save_json
from ai_champ_mas_v14.runner import expected_config, validate_config, MATRIX_SEEDS, SMOKE_SEED, BLOCKS
from ai_champ_mas_v14.society import LEVELS

FREEZE = ROOT / 'research/v14_frozen_protocol_2026-11-12.json'
SCRIPTS = ['scripts/run_v14_matrix.py', 'scripts/analyze_v14.py', 'scripts/analyze_v13.py',
           'scripts/simulate_v14_power.py', 'scripts/check_v14_feasibility.py',
           'scripts/check_v14_observation_size.py', 'scripts/run_v12_matrix.py']


def main():
    if FREEZE.exists():
        raise SystemExit('Freeze exists; never overwrite')
    configs = [validate_config(expected_config(s)) for s in MATRIX_SEEDS]
    smoke = validate_config(expected_config(SMOKE_SEED, smoke=True))
    for c in configs + [smoke]:
        path = ROOT / f"configs/autonomy_v14_seed{c['seed']}.json"
        if path.exists():
            raise SystemExit('Config exists: ' + str(path))
        save_json(path, c)
    files = [*ROOT.glob('ai_champ_mas/*.py'), *ROOT.glob('ai_champ_mas_v14/*.py'), *ROOT.glob('prompts/*.txt'),
             ROOT / 'research/education_course_2026-10-10.json']
    save_json(FREEZE, {
        'version': '0.14.0', 'status': 'frozen_before_first_live_request',
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'authorization': ('User approved the recommended v0.14 decisions on 2026-11-12 (pressure only, arm N only, '
                          'levels 0.5/1.125/1.5) and chose 16 blocks after the power check. This freezes design, '
                          'code and analysis only; the smoke block and the matrix each need separate explicit approval.'),
        'design_draft': 'research/v14_environment_design_draft_2026-11-12.md',
        'disclosure': ('Designed after the v0.13 smoke block (3 periods, T recipients did not use a delivered tool) '
                       'and after reviewing v0.5-v0.12 results; see research/v13_hold_note_2026-11-12.json.'),
        'question': 'At what workload pressure do staff agents start to create, receive and reuse tools voluntarily?',
        'calibration': 'research/v14_workload_calibration_2026-11-12.json',
        'feasibility': 'research/v14_feasibility_2026-11-12.json',
        'observation_size_check': 'research/v14_observation_size_2026-11-12.json',
        'power': {'script': 'scripts/simulate_v14_power.py', 'table': 'research/v14_power_simulation_2026-11-12.txt',
                  'blocks': BLOCKS, 'medium_effect_power': 0.85, 'small_effect_power': 0.44, 'null_rejection': 0.06},
        'source_hashes': {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)},
        'script_hashes': {p: digest((ROOT / p).read_text()) for p in SCRIPTS},
        'levels': {k: {'jobs_per_org_period': list(v), 'demand_to_capacity': sum(v) / 2 * 4 / 16}
                   for k, v in LEVELS.items()},
        'configurations': configs, 'smoke_configuration': smoke,
        'budget_usd': 250.0, 'parallel_blocks': 8,
        'maximum_attempts': configs[0]['max_calls'] * len(configs) + smoke['max_calls'],
        'retry_policy': 'v0.12 transport unchanged: at most two transport retries and one syntax retry per identical logical request; max four attempts.',
        'primary_metric': 'internal staff (0-12) with >=1 correct run_artifact having another contributor, post periods 1-48',
        'primary_test': "Page's L for L0 < L1 < L2 within blocks, exact permutation with midranks, one-sided 0.05",
        'secondary_tests': 'L1-L0 and L2-L0, exact sign-flip, two-sided, Holm over the two',
        'analysis_code': 'scripts/analyze_v14.py',
        'inclusion': 'Blocks whose three levels all completed 48 post periods. Others listed, never imputed or replaced.',
        'non_rejection': 'Reported as inconclusive, not as evidence of no trend.',
        'smoke': {'seed': SMOKE_SEED, 'post_rounds': smoke['post_rounds'],
                  'purpose': 'Confirm live agents see the level-specific demand and backlog, and measure cost per '
                             'society-period under pressure. Excluded from analysis; cannot change sample size, '
                             'metrics or tests.'},
        'stopping': ('Fixed 16 blocks x 48 post periods. A 429, budget or disk stop halts new blocks; unfinished '
                     'blocks stay incomplete. No outcome-dependent extension or replacement.'),
        'cost_estimate': 'about USD 115-175 (v0.13 smoke unit cost x up to 1.5 for pressure), cap USD 250 in runs/v14-budget.sqlite; not an invoice',
    })
    print('frozen', FREEZE)


if __name__ == '__main__':
    main()
