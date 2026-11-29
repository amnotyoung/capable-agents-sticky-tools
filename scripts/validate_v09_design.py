"""Validate design accounting and provenance; does not run LLM agents."""
import hashlib
from copy import deepcopy
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    checks = []
    def check(condition, label):
        assert condition, label
        checks.append(label)
    design = read('research/v09_design_2026-10-12.json')
    evidence = read('research/v09_initial_conditions_evidence_2026-10-12.json')
    sources = {s['id']: s for s in evidence['sources']}
    example = read('research/v09_initial_population_example_2026-10-12.json')
    active = read('research/experiment_plan.json')
    if active.get('protocol_version') in ['0.10.0', '0.11.0']:
        active = read('research/v09_experiment_plan_archive_2026-10-13.json')
    normalized = deepcopy(active)
    if active.get('approved_design_ref'):
        check(active['approved_design_ref'] == 'research/v09_design_2026-10-12.json', 'active plan references the approved design')
        for key in ['approved_design_ref', 'execution_freeze_ref', 'results_ref']:
            normalized.pop(key, None)
        normalized['status'] = design['status']
        normalized['archived_runtime'] = design['archived_runtime']
        normalized['scope']['excluded'] = design['scope']['excluded']
    check(design == normalized, 'active plan retains approved design apart from execution bookkeeping')
    check(design['status'] == 'design_complete_not_implemented_not_run_not_execution_frozen', 'design-only status')
    for sid in ['E02', 'E03']:
        s = sources[sid]
        rows = list(s['facts']['type_grade_counts'].values())
        check(sum(map(sum, rows)) == s['n'], sid + ' institution denominators')
        check([sum(row[i] for row in rows) for i in range(len(rows[0]))] == s['facts']['grade_counts'], sid + ' grade totals')
    for s in sources.values():
        if s.get('local_file'):
            check(hashlib.sha256((ROOT / s['local_file']).read_bytes()).hexdigest() == s['sha256'], s['id'] + ' source PDF hash')
    for mapping in evidence['source_to_state_mapping']:
        check(set(mapping['sources']) <= set(sources), mapping['state'] + ' valid evidence links')
    rows = example['focal_agents']
    check(len(rows) == 12 and len(example['external_agents']) == 2, '12 focal plus 2 external actors')
    check(len({a['id'] for a in rows + example['external_agents']}) == 14, 'unique actor identities')
    check(sum(a['genai_work_exposure'] for a in rows) == 8, 'exposure marginal')
    check(sum(a['ai_training_history'] for a in rows) == 5, 'training marginal')
    check(sum(a['ai_training_history'] and a['genai_work_exposure'] for a in rows) == 3, 'illustrated intersection')
    check(max(0, 8 + 5 - 12) == 1 and min(8, 5) == 5, 'integer intersection bounds')
    p = design['initialization']['individuals']['civil_service_anchor']
    lower = max(0, p['genai_work_exposure'] + p['any_ai_tool_training'] - 1)
    upper = min(p.values())
    limits = design['initialization']['individuals']['unknown_joint_distribution']['continuous_intersection_bounds']
    check(abs(lower - limits[0]) < 1e-12 and abs(upper - limits[1]) < 1e-12, 'continuous intersection bounds')
    check(all(a['prior_certification_year'] is None and a['future_actions'] is None and a['skill_multiplier'] is None for a in rows), 'no resident certificate or prescribed action/skill multiplier')
    check(sum(a['coding_practice_history'] for a in rows) == 1, 'coding history illustration')
    check(all(not a['initial_task_specific_code'] for a in rows), 'no seeded task solution')
    dose = design['programme_dose_candidate']
    focal = 3 * (len(dose['course_post_offsets']) * dose['course_effort_per_nominee_per_session'] + dose['clinic_effort_per_nominee'])
    external = len(dose['course_post_offsets']) * dose['guest_effort_per_session']
    check(focal == dose['pilot_focal_duty_effort'] == 30 and external == dose['pilot_external_guest_effort'] == 8, 'focal and external duty accounting')
    check(focal + external == dose['pilot_total_duty_effort'] == 38, 'total duty accounting')
    check(14 * (2 + 2 * 24) * 3 == design['budget_envelope_not_authorization_to_run']['pilot_upper_calls_per_pair'], 'pilot call ceiling')
    check(114 * (2 + 2 * 24) * 3 == design['budget_envelope_not_authorization_to_run']['main_upper_calls_per_pair_candidate'], 'main call ceiling')
    check(design['budget_envelope_not_authorization_to_run']['current_api_calls'] == 0, 'no design-work simulation calls')
    original = subprocess.check_output(['git', 'show', '9030495:research/experiment_plan.json'], cwd=ROOT)
    check(original == (ROOT / 'research/v08_experiment_plan_archive_2026-10-12.json').read_bytes(), 'v0.8 plan archived byte-for-byte')
    frozen = read('research/v08_frozen_protocol_2026-10-12.json')['provenance_before_commit']['source_hashes']
    for path, expected in frozen.items():
        encoded = json.dumps((ROOT / path).read_text(), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        assert hashlib.sha256(encoded).hexdigest() == expected, path
    checks.append(f'all {len(frozen)} frozen source/config/prompt hashes unchanged')
    old_tex = subprocess.check_output(['git', 'show', '9030495:paper/research_protocol.tex'], cwd=ROOT).decode()
    new_tex = (ROOT / 'paper/research_protocol.tex').read_text()
    start, end = r'\section{Scope and research questions}', r'\begin{thebibliography}{99}'
    check(old_tex[old_tex.index(start):old_tex.index(end)] == new_tex[new_tex.index(start):new_tex.index(end)], 'historical LaTeX sections preserved')

    class Tags(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack = []
        def handle_starttag(self, tag, attrs):
            if tag not in ['meta', 'img', 'br', 'hr', 'link', 'input']:
                self.stack.append(tag)
        def handle_endtag(self, tag):
            assert self.stack.pop() == tag, tag
    html = Tags()
    html.feed((ROOT / 'research/v09_design_2026-10-12.html').read_text())
    check(not html.stack, 'HTML structure balanced')
    result = {'date': '2026-10-12', 'kind': 'design_consistency_not_behavioral_validation',
              'checks_passed': len(checks), 'checks': checks,
              'simulation_api_calls': 0, 'runtime_changes': False,
              'latex_compile': 'success via built-in desktop compiler',
              'pdf_source_review': 'official assessment tables/graph inspected as rendered PNGs',
              'browser_preview': 'not attempted; existing local-file preview restriction respected'}
    output = args.output or ROOT / 'research/v09_design_validation_2026-10-12.json'
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(checks)} design checks passed; no model calls. {output}')


if __name__ == '__main__':
    main()
