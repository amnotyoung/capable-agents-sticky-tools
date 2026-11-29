"""Prespecified contrasts on whole seed blocks; no outcome-based cell selection."""
from datetime import datetime,timezone
from html import escape
import json
from pathlib import Path
import random
from statistics import mean,stdev
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ai_champ_mas.provider import save_json

METRICS=['verified_ai_user_auc','nonparticipant_sustained_reuse_auc','completed_service_requests',
'ontime_correct','arrival_cohort_completed_fraction','verified_reuse_events','python_artifacts_created',
'workflow_artifacts_created','reviewed_ai_successes','workflow_successes','automated_successes',
'voluntary_direct_messages','backlog','focal_nontransfer_effort','external_nontransfer_effort',
'focal_remaining_effort','failure_feedback_additional_decisions','split_work_finished']
SEEDS=list(range(4101,4109))
rng=random.Random(124101)
RESAMPLES=[[rng.randrange(8) for _ in range(8)] for _ in range(2000)]

def quantile(xs,p):
    a=sorted(xs);i=(len(a)-1)*p;j=int(i)
    return a[j]+(a[min(j+1,len(a)-1)]-a[j])*(i-j)

def describe(values):
    boot=[mean(values[i] for i in row) for row in RESAMPLES]
    return {'by_seed':dict(zip(map(str,SEEDS),values)),'mean':mean(values),'sd_between_blocks':stdev(values),
            'min':min(values),'max':max(values),'bootstrap_95_percentile':[quantile(boot,.025),quantile(boot,.975)]}

def main():
    audit=json.loads((ROOT/'research/live_autonomy_v12_2026-10-14.json').read_text())
    blocks={(b['variant'],b['seed']):b for b in audit['blocks']}
    assert len(blocks)==40
    def y(v,s,a,h,m):return blocks[v,s]['arms'][a]['checkpoints'][str(h)][m]
    contrasts=[];cells=[]
    for h in [24,48]:
        for m in METRICS:
            for v in 'ABCDE':
                for a in ['N','I']:
                    cells.append({'horizon':h,'metric':m,'variant':v,'arm':a,**describe([y(v,s,a,h,m) for s in SEEDS])})
                contrasts.append({'horizon':h,'metric':m,'contrast':'package_I_minus_N','variant':v,
                    **describe([y(v,s,'I',h,m)-y(v,s,'N',h,m) for s in SEEDS])})
            specifications={'S_B_minus_A':{'B':1,'A':-1},'F_C_minus_B':{'C':1,'B':-1},
                            'R_D_minus_B':{'D':1,'B':-1},'FR_interaction':{'E':1,'C':-1,'D':-1,'B':1}}
            for name,weights in specifications.items():
                for a in ['N','I','I_minus_N']:
                    def value(s):
                        return sum(w*(y(v,s,'I',h,m)-y(v,s,'N',h,m) if a=='I_minus_N' else y(v,s,a,h,m)) for v,w in weights.items())
                    contrasts.append({'horizon':h,'metric':m,'contrast':name,'arm':a,**describe([value(s) for s in SEEDS])})
    windows=[]
    for v in 'ABCDE':
        for a in ['N','I']:
            for m in METRICS:
                windows.append({'variant':v,'arm':a,'metric':m,**describe([y(v,s,a,48,m)-y(v,s,a,24,m) for s in SEEDS])})
    cohorts=[]
    for (v,s),b in blocks.items():
        for a in ['N','I']:
            final=b['arms'][a]['checkpoints']['48']['receipt_cohort']
            mid=b['arms'][a]['checkpoints']['24']['receipt_cohort']
            early=[r for r in final['rows'] if r['post_receipt_period']<=24]
            late=[r for r in final['rows'] if r['post_receipt_period']>24]
            assert {(r['actor'],r['artifact_id']) for r in early}=={(r['actor'],r['artifact_id']) for r in mid['rows']}
            cohorts.append({'variant':v,'seed':s,'arm':a,'received_by24':len(early),
                'early_used_by24':sum(not r['right_censored'] for r in mid['rows']),
                'early_used_by48':sum(not r['right_censored'] for r in early),
                'new_recipients_versions_after24':len(late),'late_used_by48':sum(not r['right_censored'] for r in late),
                'final_receipt_summary':final})
    output={'status':'all_40_pairs_audited','as_of':datetime.now(timezone.utc).isoformat(),'cells':cells,
            'contrasts':contrasts,'same_trajectory_48_minus24':windows,'receipt_cohorts':cohorts,
            'uncertainty':'2000 descriptive seed-block bootstrap draws, seed124101. The same resampling index preserves all variants/arms/horizons together. Eight blocks are a small Monte Carlo sample; agents and 24/48 are not independent replicates. No human-policy inference.',
            'limitations':['Architecture contrasts include stochastic LLM variation and variant-specific prehistories.',
             'S is a module/channel removal bundle; F and R effects are conditional on S=1.',
             'Same caps do not equal matched realized compute. No post-outcome compute equalization.',
             'Conditional receipt rates depend on endogenous recipients/tools; no causal mediation interpretation.',
             'The course clinic does not reproduce real mandatory four-person team projects.'],
            'calls':audit['calls'],'estimated_usd_returned_usage':audit['estimated_usd_returned_usage']}
    save_json(ROOT/'research/v12_contrasts_2026-10-14.json',output)
    by={(r['variant'],r['arm'],r['horizon'],r['metric']):r for r in cells}
    rows=[]
    for v in 'ABCDE':
        for h in [24,48]:
            values=[v,str(h)]
            for metric in ['completed_service_requests','verified_ai_user_auc','nonparticipant_sustained_reuse_auc','verified_reuse_events','voluntary_direct_messages']:
                values.append(' / '.join(f"{by[v,a,h,metric]['mean']:.3f}" for a in ['N','I']))
            rows.append('<tr>'+''.join('<td>'+escape(x)+'</td>' for x in values)+'</tr>')
    contrast_rows=[]
    for r in contrasts:
        if r['horizon']!=48 or r['metric'] not in METRICS[:2]:continue
        lo,hi=r['bootstrap_95_percentile']
        contrast_rows.append('<tr>'+''.join('<td>'+escape(str(x))+'</td>' for x in [r['metric'],r['contrast'],r.get('variant',r.get('arm')),f"{r['mean']:.4f}",f'[{lo:.4f}, {hi:.4f}]'])+'</tr>')
    html='''<!doctype html><html lang="ko"><meta charset="utf-8"><title>v0.12 최소 모형 비교</title>
<style>body{font:16px/1.65 system-ui;margin:40px auto;max-width:1250px;padding:20px;color:#182b39;background:#f8fafc}table{border-collapse:collapse;width:100%;background:white;font-size:14px}th,td{padding:10px;border:1px solid #d6e0e9;text-align:right}th:first-child,td:first-child{text-align:left}h1,h2{color:#153b53}.note{background:#e5edf5;padding:18px;border-radius:8px}img{width:100%}</style>
<h1>v0.12 최소 모형 비교</h1><p>12명 내부 직원·2명 외부 선배, 신규8블록 × A–E × N/I, 40쌍·80개 사회.</p>
<p class="note">개인 처리·거절·대기와 자율적 도구 선택을 유지했다. A는 v0.11 행동 계약, B는 주변 모듈 축소, C는 B+실패 후 재판단, D는 B+준비 상태 표시, E는 두 변경의 결합이다. 지원8기간을 고정하고 같은48기간 궤적을24/48에서 읽는다. E는 사전 지정 후보이며 모든 조건을 공개한다.</p>
<h2>블록 평균: 각 칸 N / I</h2><table><tr><th>조건</th><th>기간</th><th>정확 완료</th><th>AI 사용 AUC</th><th>비참여자 지속 재사용 AUC</th><th>타인 도구 정확 재사용</th><th>자발 메시지</th></tr>'''+''.join(rows)+'''</table>
<h2>48기간 일차 지표의 사전 지정 대비</h2><table><tr><th>지표</th><th>대비</th><th>조건/군</th><th>평균 차이</th><th>블록 부트스트랩95% 구간</th></tr>'''+''.join(contrast_rows)+'''</table><p>구간은8개 합성 환경 블록의 기술적 불확실성이다. 사람의 정책 효과나 검정력을 확보한 유의성 검정으로 해석하지 않는다. 24/48은 같은 궤적이고 누적 완료 증가 자체가 효율 향상은 아니다.</p>
<h2>전달과 실행의 구분</h2><p>첫 수신–준비–정확 실행을 버전별로 추적하며 반복 수신은 시계를 초기화하지 않는다.24이전 수신자와 이후 신규 수신자를 나눈다. 종료까지 미사용은 우측 검열, 수신 자체가 없으면 조건부 전환율은NA다. 상세 수신 코호트와 모든 블록 값은 연결한 JSON에 보존했다.</p>
<p><a href="v12_contrasts_2026-10-14.json">전체 대비·수신 코호트</a> · <a href="live_autonomy_v12_2026-10-14.json">감사 결과·실행 원장 집계</a> · <a href="v12_frozen_protocol_2026-10-14.json">사전 동결</a></p>'''
    html+=f'<p>API 시도 {audit["calls"]:,}회, 반환 토큰 기준 비용 추정 USD{audit["estimated_usd_returned_usage"]:.3f}. 실제 청구서가 아니며 미상 사용량은 별도 원장을 확인해야 한다.</p></html>'
    (ROOT/'research/v12_results_2026-10-14.html').write_text(html)
    print(json.dumps({'calls':audit['calls'],'estimated_usd':audit['estimated_usd_returned_usage']}))
if __name__=='__main__':main()
