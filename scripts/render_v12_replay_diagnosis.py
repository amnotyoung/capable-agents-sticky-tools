"""Render the offline replay diagnosis without changing experimental outcomes."""
from html import escape
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import save_json


def main():
    r=json.loads((ROOT/'research/v12_replay_diagnosis_2026-10-18.json').read_text())
    v=json.loads((ROOT/'research/v12_replay_diagnosis_validation_2026-10-18.json').read_text())
    assert r['status']=='offline_diagnosis_complete' and v['status']=='verified'
    names={'A-seed4102':'예산 대조 도구 시험: 0/2 → 2/2 통과',
           'C-seed4102':'업무용 코드 실행: 시간 초과 → 정확한 완료',
           'B-seed4103':'문서대장 도구 시험: 1/2 → 2/2 통과',
           'E-seed4102':'버전 조회 도구 시험: 0/2 → 2/2 통과'}
    details=[];rows=[];case_rows=[]
    for c in r['cases']:
        a=c['affected_arm'];d=c['old_event_comparisons'][a];e=d['live_event'];m=c['fresh_runtime_diagnostic']['first_request_mismatch']
        test_ids=c['recorded_timeouts'][a]
        case={'pair':c['label'],'arm':a,'first_tool_event':e['id'],'world_round':e['round'],'post_period':e['round']-1,
              'first_mismatched_request_world_round':m['recorded_metadata']['round'],
              'first_mismatched_request_post_period':m['recorded_metadata']['round']-1,
              'first_mismatched_request_actor':m['recorded_metadata']['actor'],'phase':m['recorded_metadata']['phase'],
              'first_difference':names[c['label']],'changed_observation_paths':[x['path'] for x in m['observation_differences']],
              'exact_prior_event_prefix':d['exact_event_prefix'],'metadata_system_schema_unchanged':all(m['matches'][k] for k in ['metadata','system','schema'])}
        case_rows.append(case)
        values=[c['label'].replace('-seed','–'),a,str(case['post_period']),names[c['label']],str(case['first_mismatched_request_post_period']),case['first_mismatched_request_actor']]
        rows.append('<tr>'+''.join('<td>'+escape(x)+'</td>' for x in values)+'</tr>')
        changes=m['observation_differences'][:12]
        detail='<details><summary>'+escape(c['label']+' / '+a+' — 차이 근거')+'</summary>'
        detail+='<p>첫 차이 이전 '+str(d['exact_event_prefix'])+'개 사건은 일치. 최초 사건 <code>'+e['id']+'</code>, 원래 중단 요청의 성공 응답 순번 '+str(c['old_failure_request_ordinal'])+', API 시도 번호 '+str(c['old_failure_request_attempt'])+'.</p>'
        detail+='<pre>'+escape(json.dumps(changes,ensure_ascii=False,indent=2))+'</pre></details>'
        details.append(detail)
    durations=[x['diagnostic_seconds'] for x in v['sandbox_probes']]
    interpretation={'status':'cause_confirmed_with_offline_controls','new_model_api_calls':0,
        'root_cause':'The replay harness reuses model responses but re-executes Python tools. Live 5-second wall-clock execution_timeout outcomes became successful tool outcomes in replay, changing subsequent observations; strict request equality then correctly halted replay.',
        'cases':case_rows,'evidence':{'historical_and_current_first_mismatch_agree':4,'identical_historical_checkpoint24_states':8,
            'stored_responses_integrity_checked':sum(x['successful_responses_checked'] for x in v['record_integrity']),
            'recorded_timeout_returns_in_diagnostic_control':11,'matching_suffix_requests':6917,'matching_original_final_state_hashes':8,
            'isolated_unchanged_timeout_probes':11,'independently_correct_probes':11,
            'probe_seconds_range':[min(durations),max(durations)],'original_data_and_model_unchanged':True},
        'classification':{'record_order_or_wrong_response_selection':'Not supported: metadata, system, schema and logical identities match at all four first mismatches; retaining original tool failures restores all suffix requests.',
            'state_restoration':'Not supported as the cause: all eight historical checkpoint24 states are identical, and all eight diagnostic control final states match original manifests.',
            'tool_execution':'Confirmed: historic timeouts versus successful replay executions are the first event differences in all four pairs.',
            'exact_host_cause':'Undetermined: no live per-invocation startup/CPU/wall-time/filesystem telemetry. CPU contention, cloud hydration, and scheduling are plausible contributors, not demonstrated individual causes.'},
        'interpretation_limits':['Fresh successful code probes do not overwrite historical failures. They do not establish the counterfactual agent behavior that would have followed successful live executions.',
            'The 8-state match is a separately labelled diagnostic control using recorded timeout returns. Original failed replay manifests remain failed and are not relabelled as validated results.',
            'The diagnostic exposes host execution noise inside agent-visible feedback; it cannot establish that public-sector AI users would experience the same failures or effects.'],
        'next_technical_steps_not_implemented':['For every sandbox invocation, durably record input/code hashes, returned result/error, timing and environment before the outcome changes world state.',
            'An exact event replay should verify tool-input identity and reuse the recorded tool return, alongside existing model-response replay.',
            'Run fresh-code correctness/capability checks as separate assays with their own labels.',
            'Keep the frozen model and old outcomes unchanged; any production replay repair needs a separately reviewed, versioned validation path.'],
        'source_locations':{'strict_model_request_comparison':'ai_champ_mas/provider.py:132-155','fresh_Python_execution':'ai_champ_mas/autonomy.py:192-193',
             'five_second_wall_clock_deadline':'ai_champ_mas/sandbox.py:43-55','contextual_test_loop':'ai_champ_mas/autonomy_v11.py:190-214'},
        'budget_ledger_snapshot':v['budget_snapshot']}
    context=json.loads((ROOT/'research/v12_replay_user_operating_context_2026-10-18.json').read_text())
    interpretation['user_operating_context']=context
    save_json(ROOT/'research/v12_replay_diagnosis_interpretation_2026-10-18.json',interpretation)
    probes=[]
    for x in v['sandbox_probes']:
        vals=[x['pair'].replace('-seed','–'),x['arm'],x['live_event_id'],str(x.get('test_index') if x.get('test_index') is not None else '업무 실행'),f"{x['diagnostic_seconds']:.3f}",'정확' if x['independent_grading']['correct'] else '불일치']
        probes.append('<tr>'+''.join('<td>'+escape(z)+'</td>' for z in vals)+'</tr>')
    html='''<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>v0.12 재생 불일치 4쌍 원인 분석</title>
<style>body{font:16px/1.7 system-ui,-apple-system,sans-serif;color:#172d3c;background:#f5f8fb;max-width:1180px;margin:32px auto;padding:24px}h1{font-size:30px}h2{font-size:21px;margin-top:34px}table{width:100%;border-collapse:collapse;background:white;font-size:14px}th,td{border:1px solid #d5e0e8;padding:10px;text-align:left;vertical-align:top}th{background:#e4edf4}pre{overflow:auto;background:#edf2f7;padding:15px;font-size:13px}code{font-size:13px;word-break:break-all}.box{border-left:5px solid #286685;background:white;padding:18px;margin:20px 0}.metrics{display:flex;gap:14px;flex-wrap:wrap}.metric{flex:1;min-width:160px;background:white;padding:14px;border:1px solid #d9e4ec}.metric strong{display:block;font-size:26px;color:#174b66}details{background:white;padding:14px;margin:12px 0}summary{cursor:pointer;font-weight:650}a{color:#16597c}.subtle{color:#526879}.flow{padding:10px 16px;margin:8px 0;background:#eaf1f7}</style></head><body>
<h1>v0.12 재생 불일치 4쌍 원인 분석</h1><p class="subtle">2026년 10월18일 · 추가 모델 API 호출0회 · 모형 규칙·기존 응답·원본 결과 보존</p>
<div class="box"><strong>공통 원인은 Python 도구 실행 결과의 비결정성이다.</strong><br>실제 실행에서 5초 벽시계 제한으로 실패한 코드가 재생에서는 성공했다. 다음 관측의 시험 성적이나 업무 상태가 달라져, 저장된 요청과의 엄격한 일치 검사가 중단됐다. 메타데이터·시스템 문구·응답 스키마는 네 사례 모두 같았다.</div>
<div class="metrics"><div class="metric"><strong>4 / 4</strong>같은 최초 불일치 재현</div><div class="metric"><strong>8 / 8</strong>진단 대조의 최종 상태 해시 일치</div><div class="metric"><strong>11 / 11</strong>동일 입력 독립 코드 검사에서 정확</div><div class="metric"><strong>0</strong>새 모델 API 호출</div></div>
<h2>어떤 경로로 어긋났나</h2><div class="flow">실제 실행: 코드 시간 초과 → 실패 결과가 관측에 반영 → 그 입력에 대한 LLM 응답 저장</div><div class="flow">기존 재생: LLM 응답은 재사용 + Python 도구는 새로 실행 → 코드 성공 → 관측 변화 → 요청 불일치 검사가 중단</div>
<p>재생 검사가 다른 입력에 옛 답변을 억지로 적용하지 않고 멈춘 것은 올바른 동작이다. 재생 설계가 외부 실행 결과까지 보존하지 않았다는 것이 문제의 핵심이다.</p>
<h2>네 사례의 최초 차이</h2><table><tr><th>쌍</th><th>군</th><th>원인 사건의 사후기간</th><th>원래 실행 → 기존 재생</th><th>입력 불일치 사후기간</th><th>다음 관측을 받은 행위자</th></tr>'''+''.join(rows)+'''</table><p class="subtle">사후기간은1부터 세었다. 원본 로그의 world round는 사전2기간을 포함하므로 사후기간보다1 크다.</p>
<p>C–4102에서는 다른 기관 직원의 <code>public_problem_directory</code>에 표시되는 업무가 <code>open</code>에서 <code>completed</code>로 바뀌었다. E–4102에서는 수신자의 시험 결과가 다음 기간 도구 작성자인 선배의 시험 이력과 준비 상태 표에도 반영됐다. 한 도구 결과의 차이가 다음 관측으로 전달되는 경로까지 확인했다.</p>
<h2>원인 확인 방법</h2><ol><li>원본 사건과 당시 실패한 재생 사건을 비교해 최초 차이를 특정했다.</li><li>네 쌍의 원본·재생 설정과 소스 해시, 응답 순서·요청 해시·출력 JSON을 검사했다. 원본 성공 응답14,337개가 검사에 통과했다.</li><li>당시 재생과 원본의24기간 체크포인트8개가 전체 상태 기준으로 같음을 확인했다.</li><li>그 복제 상태에서 새 도구 실행을 사용하는 재생은 동일한 네 요청에서 다시 실패했다.</li><li>별도 진단 대조에서는 원본에 기록된 시간 초과 반환11개만 다시 공급했다. 이후 저장 응답6,917개가 모두 동일 입력 검사를 통과했고 최종 상태8개가 원본 manifest의 해시와 일치했다.</li><li>11개 동일 코드·입력을 원래의5초 제한으로 독립 검사했다. 모두 정확했으며, 이번 검사에서 걸린 시간은 '''+f'{min(durations):.3f}–{max(durations):.3f}초'+'''였다.</li></ol>
<div class="box"><strong>진단 대조를 원래 실험 결과로 대체하지 않았다.</strong><br>시간 초과를 성공으로 바꾸거나 새 LLM 답변을 만들지 않았다. 실패 기록과 원래 재생 검증 상태는 그대로다. 이 대조는 원인을 좁히는 검사이며 생산용 재생기를 수정·승인한 것이 아니다.</div>
<h2>어디까지 확인했나</h2><p><strong>확인:</strong> 5초 벽시계 제한에서 나온 <code>execution_timeout</code> 반환의 차이가 네 불일치를 설명한다. 기록 순서·잘못된 답변 선택·상태 복원이 이번 네 건의 원인이라는 근거는 없다.</p><p><strong>미확인:</strong> 실제 실행 당시 개별 코드가 왜5초를 넘었는지는 단정할 수 없다. 원본에는 호출별 시작·CPU 시간·파일 접근 지연·호스트 스케줄 정보가 없다. CPU 경합, iCloud 파일 읽기, OS 스케줄링은 가능한 요인이지만 특정 원인으로 확정하지 않았다. 빠른 독립 검사만으로 당시 실패가 없었어야 한다거나, 실제 공공조직의 행동이 달라졌을 것이라고 주장할 수 없다.</p>
<p><strong>사용자 제공 운영 상황:</strong> 실행 중 자리 이동을 위해 노트북 덮개를 닫았다는 진술이 추가됐다. 실행 중단·연결 변화의 가능한 요인이지만 각 시간 초과의 정확한 시각과 대응하지 않으므로 네 불일치의 상위 원인을 모두 덮개 닫기로 확정하지 않았다.</p><h2>기술 보완 방향 — 이번에는 구현하지 않음</h2><p>모든 도구 호출의 코드·입력 해시와 반환 결과/오류를 먼저 기록하고, 정확 재생에서는 입력 일치를 확인한 뒤 해당 반환을 재사용하는 방식이 필요하다. 코드를 새로 실행하는 정확성·성능 검사는 별도 검사로 남겨야 한다. 제한시간이나 모형 규칙을 사후에 바꾸어 과거 실패를 없애는 방식으로 해석해서는 안 된다.</p>
<h2>세부 근거</h2>'''+''.join(details)+'''<details><summary>11개 동일 입력의 독립 코드 검사</summary><table><tr><th>쌍</th><th>군</th><th>원본 사건</th><th>시험 번호</th><th>이번 검사 시간(초)</th><th>독립 정답 검사</th></tr>'''+''.join(probes)+'''</table></details>
<p>핵심 코드: <code>ai_champ_mas/provider.py:132–155</code>의 요청 일치 검사, <code>ai_champ_mas/sandbox.py:43–55</code>의5초 벽시계 제한, <code>ai_champ_mas/autonomy_v11.py:190–214</code>의 도구 시험 재실행.</p>
<p><a href="v12_replay_diagnosis_2026-10-18.json">전체 진단 정본</a> · <a href="v12_replay_diagnosis_validation_2026-10-18.json">독립 검증·입력별 결과</a> · <a href="v12_replay_diagnosis_interpretation_2026-10-18.json">판단 범위와 보완 방향</a></p>
<p class="subtle">원본 파일과 동결 소스의 해시 보존을 확인했다. 검사 전후 비용 원장은57,639시도·보수적 추정USD103.605085로 동일하다. 이 숫자는 과거 실행의 원장이며 이번 분석 비용이나 실제 청구서가 아니다.</p></body></html>'''
    (ROOT/'research/v12_replay_diagnosis_2026-10-18.html').write_text(html)
    print('Rendered diagnosis and interpretation')

if __name__=='__main__':main()
