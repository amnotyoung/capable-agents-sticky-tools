"""Write the 25 v0.13 configs and the freeze record. No model/API call. Refuses to overwrite.

    python3 scripts/freeze_v13.py
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_champ_mas.provider import digest, save_json
from ai_champ_mas_v13.runner import expected_config, validate_config, MATRIX_SEEDS, SMOKE_SEED, TOOL_FILE

FREEZE = ROOT / 'research/v13_frozen_protocol_2026-11-11.json'
SCRIPTS = ['scripts/run_v13_matrix.py', 'scripts/analyze_v13.py', 'scripts/select_v13_tool.py',
           'scripts/simulate_v13_power.py', 'scripts/run_v12_matrix.py']


def main():
    if FREEZE.exists():
        raise SystemExit('Freeze exists; never overwrite')
    configs = [validate_config(expected_config(s)) for s in MATRIX_SEEDS]
    smoke = validate_config(expected_config(SMOKE_SEED, smoke=True))
    for c in configs + [smoke]:
        path = ROOT / f"configs/autonomy_v13_seed{c['seed']}.json"
        if path.exists():
            raise SystemExit('Config exists: ' + str(path))
        save_json(path, c)
    files = [*ROOT.glob('ai_champ_mas/*.py'), *ROOT.glob('ai_champ_mas_v13/*.py'), *ROOT.glob('prompts/*.txt'),
             ROOT / 'research/education_course_2026-10-10.json', ROOT / TOOL_FILE]
    tool = json.loads((ROOT / TOOL_FILE).read_text())
    per_block = configs[0]['max_calls']
    save_json(FREEZE, {
        'version': '0.13.0', 'status': 'frozen_before_first_live_request',
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'authorization': ('User approved the recommended D1-D4 on 2026-11-11 and then the switch of the injected '
                          'tool family to document_register. This freezes design, code and analysis only; '
                          'the smoke block and the matrix each need separate explicit approval.'),
        'design_draft': 'research/v13_delivery_experiment_design_draft_2026-11-11.md',
        'deviations_from_draft': [
            {'item': 'tool family', 'draft': 'document_brief', 'frozen': 'document_register',
             'reason': 'No discovery mentor tool passes held-out document_brief cases (0/43). document_register '
                       'accounts for 66/93 discovery reuse events. Recipients need their organization\'s '
                       'reference dictionary, obtained under unchanged rules.',
             'record': 'research/v13_tool_selection_check_2026-11-11.json'},
            {'item': 'primary window', 'draft': '24 periods after the injection period',
             'frozen': 'post periods 4-28 (injection period through the end)',
             'reason': 'Same end point; no post-delivery reuse is dropped.'}],
        'question': ('Does a validated tool delivered directly by a mentor raise the chance that the designated '
                     'staff member reuses another author\'s tool within the window, compared with no delivery?'),
        'source_hashes': {str(p.relative_to(ROOT)): digest(p.read_text()) for p in sorted(files)},
        'script_hashes': {p: digest((ROOT / p).read_text()) for p in SCRIPTS},
        'injected_tool': {'file': TOOL_FILE, 'content_hash': tool['content_hash'], 'source': tool['source'],
                          'selection_rule': tool['selection_rule'], 'family': tool['family'],
                          'validation': {k: tool['validation'][k] for k in ('blocks', 'recipients', 'cases', 'passed')}},
        'configurations': configs, 'smoke_configuration': smoke,
        'conditions': {'C': 'no injection', 'M': 'mentor-0 message, no attachment',
                       'T': 'same message with the frozen tool attached'},
        'budget_usd': 250.0, 'parallel_blocks': 8,
        'maximum_attempts': per_block * len(configs) + smoke['max_calls'],
        'retry_policy': 'v0.12 transport unchanged: at most two transport retries and one syntax retry per identical logical request; max four attempts.',
        'primary_metric': 'designated recipients (0-3) with >=1 correct run_artifact having another contributor, post periods 4-28',
        'primary_test': 'block-paired T-C, exact sign-flip permutation, two-sided 0.05',
        'secondary_tests': 'T-M and M-C, same test, Holm over the two',
        'analysis_code': 'scripts/analyze_v13.py',
        'inclusion': 'Blocks whose three conditions all completed 28 post periods. Others listed, never imputed or replaced.',
        'non_rejection': 'Reported as inconclusive, not as evidence of no effect.',
        'smoke': {'seed': SMOKE_SEED, 'post_rounds': 6,
                  'purpose': 'Confirm live recipients observe the message and tool. Excluded from analysis; '
                             'cannot change sample size, metrics or tests.'},
        'stopping': ('Fixed 24 blocks x 28 post periods. A 429, budget or disk stop halts new blocks; unfinished '
                     'blocks stay incomplete. No outcome-dependent extension or replacement.'),
        'cost_estimate': 'about USD 140 (linear from v0.12 ledger), cap USD 250 in runs/v13-budget.sqlite; not an invoice',
        'power': 'scripts/simulate_v13_power.py: 24 blocks, power about 0.88 at 25% conversion, 0.44 at 15%',
    })
    print('frozen', FREEZE)


if __name__ == '__main__':
    main()
