"""Write the 33 v0.15 configs and the freeze record. No model/API call. Refuses to overwrite.

    python3 scripts/freeze_v15.py
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import digest, save_json
from ai_champ_mas_v15.runner import expected_config, validate_config, MATRIX_SEEDS, SMOKE_SEED, BLOCKS, CONDITIONS

FREEZE = ROOT / 'research/v15_frozen_protocol_2026-11-12.json'
SCRIPTS = ['scripts/run_v15_matrix.py', 'scripts/run_v15_smoke_on_battery.py', 'scripts/analyze_v15.py',
           'scripts/analyze_v14.py', 'scripts/analyze_v13.py', 'scripts/simulate_v15_power.py',
           'scripts/simulate_v14_power.py', 'scripts/check_v15_feasibility.py',
           'scripts/check_v15_observation_size.py', 'scripts/run_v12_matrix.py']


def main():
    if FREEZE.exists():
        raise SystemExit('Freeze exists; never overwrite')
    configs = [validate_config(expected_config(s)) for s in MATRIX_SEEDS]
    smoke = validate_config(expected_config(SMOKE_SEED, smoke=True))
    for c in configs + [smoke]:
        path = ROOT / f"configs/autonomy_v15_seed{c['seed']}.json"
        if path.exists():
            raise SystemExit('Config exists: ' + str(path))
        save_json(path, c)
    files = [*ROOT.glob('ai_champ_mas/*.py'), *ROOT.glob('ai_champ_mas_v14/*.py'), *ROOT.glob('ai_champ_mas_v15/*.py'),
             *ROOT.glob('prompts/*.txt'), ROOT / 'research/education_course_2026-10-10.json']
    save_json(FREEZE, {
        'version': '0.15.0', 'status': 'frozen_before_first_live_request',
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'authorization': ('User approved the recommended v0.15 decisions on 2026-11-12 (evaluation- and '
                          'visibility-centred accountability with an optional notice; post-smoke rule) and then '
                          'chose two conditions (L2N, L2A) x 32 blocks after the power check. This freezes design, '
                          'code and analysis only; the smoke block and the matrix each need separate explicit approval.'),
        'design_draft': 'research/v15_accountability_design_draft_2026-11-12.md',
        'deviation_from_draft': 'Draft proposed a 2x2 (L0/L2 x accountability). Power at 16 blocks was 0.34 for a medium '
                                'effect, so the user chose L2N vs L2A at 32 blocks (0.68). The pressure effect stays with the '
                                'frozen, unrun v0.14.',
        'disclosure': ('Designed after the v0.13 smoke (delivered tools unused for 3 periods) and the v0.14 smoke '
                       '(backlog grew, throughput flat, unused effort 28% at L2); see research/v13_hold_note_2026-11-12.json '
                       'and research/v14_hold_note_2026-11-12.json.'),
        'post_smoke_rule': ('After the v0.15 smoke block only mechanical defects (errors, observation cap, cost '
                            'runaway, a rule not applied as written) may be fixed, each disclosed. Behavioural results '
                            'of the smoke block cannot change the design, conditions, metrics, tests or block count.'),
        'question': 'Under high workload pressure, does a law-grounded accountability structure change voluntary tool reuse?',
        'grounding': 'research/v15_accountability_grounding_2026-11-12.json',
        'feasibility': 'research/v15_feasibility_2026-11-12.json',
        'observation_size_check': 'research/v15_observation_size_2026-11-12.json',
        'power': {'script': 'scripts/simulate_v15_power.py', 'table': 'research/v15_power_simulation_2026-11-12.txt',
                  'blocks': BLOCKS, 'medium_effect_power': 0.68, 'large_effect_power': 1.0, 'null_rejection': 0.04},
        'conditions': {'L2N': 'v0.14 L2 unchanged (6 jobs per organization per period, demand/capacity 1.5)',
                       'L2A': 'L2N plus accountability (visibility, optional organization-level notice with missed '
                              'records, evaluations at post periods 24 and 48 with 2/6/1 grades, interview for the lowest)'},
        'source_hashes': {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)},
        'script_hashes': {p: digest((ROOT / p).read_text()) for p in SCRIPTS},
        'configurations': configs, 'smoke_configuration': smoke,
        'budget_usd': 300.0, 'parallel_blocks': 8,
        'maximum_attempts': configs[0]['max_calls'] * len(configs) + smoke['max_calls'],
        'retry_policy': 'v0.12 transport unchanged: at most two transport retries and one syntax retry per identical logical request; max four attempts.',
        'primary_metric': 'internal staff (0-12) with >=1 correct run_artifact having another contributor, post periods 1-48',
        'primary_test': 'block-paired L2A-L2N, exact sign-flip, two-sided 0.05 (the only confirmatory test)',
        'descriptive': 'Y24, reuse events, correct results, notices, missed notices, interviews, unused effort, on-time/late, open jobs',
        'analysis_code': 'scripts/analyze_v15.py',
        'inclusion': 'Blocks whose two conditions both completed 48 post periods. Others listed, never imputed or replaced.',
        'non_rejection': 'Reported as inconclusive, not as evidence of no effect.',
        'smoke': {'seed': SMOKE_SEED, 'post_rounds': smoke['post_rounds'],
                  'purpose': 'Confirm live agents see the accountability block and the notify_delay option, and measure '
                             'cost per society-period. Excluded from analysis. Evaluations (post 24) are verified by '
                             'fixture tests only.'},
        'stopping': ('Fixed 32 blocks x 48 post periods. A 429, budget or disk stop halts new blocks; unfinished '
                     'blocks stay incomplete. No outcome-dependent extension or replacement.'),
        'cost_estimate': ('3,136 society-periods; about USD 160-240 at USD 0.051-0.077 per society-period; cap USD 300 '
                          'in runs/v15-budget.sqlite; not an invoice'),
        'conditions_order': list(CONDITIONS),
    })
    print('frozen', FREEZE)


if __name__ == '__main__':
    main()
