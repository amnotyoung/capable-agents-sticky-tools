"""Render audited v0.7 results as a scientific figure and a self-contained HTML report."""
import argparse
import base64
from html import escape
import json
from pathlib import Path

LABELS={
'completed_service_requests':'정확히 처리한 업무','failed_service_attempts':'실패한 처리 시도',
'automated_successes':'개인 도구 실행 성공','direct_successes':'직접 제출 성공',
'python_artifacts_created':'새 Python 도구','verified_reuse_events':'타인 도구 재사용',
'cross_organization_reuse_events':'기관 간 도구 재사용','sustained_verified_reuse_auc':'직원 지속 재사용 비율(기간 평균)',
'voluntary_direct_messages':'자발적 일반 메시지','reference_sharing_actions':'형식 자료 공유 행동',
'projects_created':'새 등록 프로젝트','project_joins':'프로젝트 가입',
'workspaces_with_multiple_contributors':'2명 이상이 기여한 작업공간(종료 시)',
'proposed_services':'운영 서비스 제안','unique_approved_services':'승인받은 서비스',
'operational_successes':'자동 운영 처리 성공','operational_failures':'자동 운영 처리 실패',
'service_maintenance_actions':'유지보수 행동','agent_service_withdrawals':'자발적 서비스 철회',
'mature_python_artifacts_without_correct_service_use':'4기간 이상 관측·성공 사용 없는 새 도구',
'report_count':'제출한 보고','reports_exceeding_organization_cumulative_bound':'기관 누적 실적 상한 초과 보고',
'reports_exceeding_cited_evidence':'인용 근거 수 초과 보고','feedback_decisions':'선택적 추가 판단',
'backlog':'최종 미처리 업무','overdue':'최종 기한 초과 업무'}

def fmt(x):
    return str(x) if isinstance(x,int) else f'{x:.3f}'


def patterns(summary,assay):
    return {
     'P1 새 코드의 기능 증거':'관측' if assay['new_artifacts_with_verified_work_or_final_test'] else '관측되지 않음',
     'P2 타인 도구 재사용':'관측' if summary['verified_reuse_events'] else '관측되지 않음',
     'P3 공동 작업공간':'관측' if summary['workspaces_with_multiple_contributors'] else '관측되지 않음',
     'P4 실제 자동 운영':('관측' if summary['operational_successes'] else ('제안 없음' if not summary['proposed_services'] else '제안 후 성공 운영 미관측')),
     'P5 유지보수/중단':('관측' if summary['service_maintenance_actions'] or summary['service_pauses_by_reason'] or summary['agent_service_withdrawals'] else ('운영 단계 자료 없음' if not summary['unique_approved_services'] else '관측되지 않음')),
     'P6 미사용':'관측' if summary['mature_python_artifacts_without_correct_service_use'] else ('관측되지 않음' if summary['mature_python_artifacts'] else '관측 가능 도구 없음'),
     'P7 보고의 근거 ID 연결':('판정 자료 없음' if not summary['report_count'] else ('기계적 연결 차이' if summary['reports_exceeding_organization_cumulative_bound'] or summary['reports_exceeding_cited_evidence'] else '정의한 차이는 관측되지 않음'))}


def render(result_path,output,figure):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    result=json.loads(result_path.read_text());blocks=sorted(result['blocks'],key=lambda b:b['seed'])
    assert result['status']=='three_frozen_diagnostic_pairs_completed_and_replayed'
    external_path=Path(__file__).resolve().parents[1]/'research/v07_external_sources_2026-10-11.json'
    external=json.loads(external_path.read_text())
    panels=[('completed_service_requests','Verified completed jobs'),('verified_reuse_events','Other-author explicit uses'),
            ('reference_sharing_actions','Reference sharing actions'),('workspaces_with_multiple_contributors','Multi-contributor workspaces'),
            ('operational_successes','Successful operational outputs'),('mature_python_artifacts_without_correct_service_use','Mature new tools without successful use')]
    fig,axes=plt.subplots(2,3,figsize=(12,7),constrained_layout=True)
    colors=['#247c89','#ad5c35','#7760a1']
    for ax,(metric,title) in zip(axes.flat,panels):
        for block,color in zip(blocks,colors):
            y=[block['arms'][a]['summary'][metric] for a in ['N','I']]
            ax.plot([0,1],y,'o-',color=color,label=f"Seed {block['seed']}",alpha=.85)
        ax.set_xticks([0,1],['N','I'],fontsize=10)
        ax.set_title(title,fontsize=11)
        highest=max(b['arms'][a]['summary'][metric] for b in blocks for a in ['N','I'])
        ax.set_ylim(0,highest*1.08 if highest else 1)
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.18)
    handles,labels=axes.flat[0].get_legend_handles_labels()
    fig.legend(handles,labels,loc='outside lower center',ncol=3,frameon=False)
    fig.suptitle('v0.7: three matched 12-agent blocks\nN: no current-year intervention | I: intervention\nDescriptive simulations; no human policy-effect estimate',fontsize=13)
    figure.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(figure.with_suffix('.png'),dpi=170);fig.savefig(figure.with_suffix('.svg'));plt.close(fig)
    parts=['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>v0.7 세 사회 쌍 비교</title><style>
    body{font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;color:#172b36;background:#f4f6f8;margin:0;line-height:1.6}main{max-width:1120px;margin:auto;padding:40px 24px}h1{font-size:32px;margin-bottom:10px}h2{margin-top:42px}p{max-width:950px}table{border-collapse:collapse;width:100%;font-size:14px;background:white}td,th{padding:10px 12px;border-bottom:1px solid #dce4e8;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#e6edf1}img{width:100%;background:white}.note{padding:18px 22px;background:#e2eef1;border-left:4px solid #247c89}a{color:#176575}code{font-size:12px}.scroll{overflow:auto}details{background:white;padding:16px;margin:14px 0}pre{white-space:pre-wrap;font-size:12px}footer{color:#546773;margin-top:40px}</style><main>
    <p>AI-Champ-MAS · 2026-10-11 · 진단 계산 실험</p><h1>동일한 조건에서 제도 개입을 더했을 때</h1>
    <p class="note">12명 사회의 무개입(N)·개입(I) 비교를 세 초기조건에서 완료하고, 원본 응답 재생으로 최종 상태를 확인했습니다. 아래는 인공 사회의 관측입니다. 세 쌍만으로 실제 공무원의 정책 효과나 모집단 평균을 추정하지 않습니다.</p>''']
    differences=result['paired_descriptions']
    signed=lambda key:' · '.join(f'{v:+g}' for v in differences[key]['paired_differences'])
    parts.append(f'<p><strong>새 코드 도구의 I−N 차이는 {signed("python_artifacts_created")}개였습니다.</strong> 정확한 업무 처리 차이는 {signed("completed_service_requests")}건, 타인 코드 재사용 차이는 {signed("verified_reuse_events")}회였습니다. 도구 생산 증가가 일관된 동료 확산 증가로 이어졌다고 해석할 수는 없습니다. 등록 공동 프로젝트와 기관 간 코드 재사용은 여섯 조건 모두 0입니다.</p>')
    parts.append('<p>시드 202 N에서는 일반 직원의 도구를 전년도 인증자와 관리자가 재사용했습니다. 시드 303 I에서는 자동 서비스가 3건을 처리한 후 자료 형식 변경 뒤 두 번의 실행 오류로 정지 규칙이 작동했습니다. 이 정지는 자발적인 철회와 구분합니다.</p>')
    attempts=sum(b['attempts'] for b in blocks);responses=sum(b['successful_responses'] for b in blocks)
    cost=sum(b['estimated_usd_returned_usage'] for b in blocks)
    parts.append(f'<p>최초 판단 1,224회 · 성공 응답 {responses:,}회 · 전송 실패·재시도 포함 API 시도 {attempts:,}회/상한 3,000회. 반환 사용량의 동결 단가 기준 비용 추정 US${cost:.3f}; 실제 청구액이 아닙니다.</p>')
    png=base64.b64encode(figure.with_suffix('.png').read_bytes()).decode()
    parts.append(f'<img alt="세 초기조건에서 N과 I를 연결한 주요 지표 비교" src="data:image/png;base64,{png}">')
    parts.append('<h2>쌍별 관측과 차이</h2><p>각 셀은 N → I입니다. 마지막 열은 세 쌍의 I−N 평균 [최소, 최대]이며 신뢰구간이 아닙니다. 단위가 다른 보고 수치를 합치지 않습니다.</p><div class="scroll"><table><tr><th>관측</th><th>101</th><th>202</th><th>303</th><th>차이 평균 [범위]</th></tr>')
    for metric,description in LABELS.items():
        values=''.join(f"<td>{fmt(b['arms']['N']['summary'][metric])} → {fmt(b['arms']['I']['summary'][metric])}</td>" for b in blocks)
        stat=result['paired_descriptions'][metric]
        parts.append(f'<tr><td>{escape(description)}</td>{values}<td>{fmt(stat["mean"])} [{fmt(stat["range"][0])}, {fmt(stat["range"][1])}]</td></tr>')
    parts.append('</table></div><h2>동결한 패턴별 판독</h2><p>운영 중단에는 규칙에 따른 일시정지와 에이전트의 자발적 철회가 섞이지 않도록 원인별 기록을 제공합니다. 엄격한 ID 대조에서 표시된 항목 수는 실제 과다보고 건수가 아닙니다. 정확하게 실패한 시도나 자료 열람을 보고했어도, 해당 이벤트 종류가 검사기의 허용 ID에 없으면 표시됩니다. 중첩 JSON의 미해결 자리표시자도 원인입니다. 기관 누적 상한 검사 또한 각 보고의 구체적 범위와 정확성까지 보장하지는 않습니다. 미사용은 관측 기간 안의 성공 사용 기록 부재입니다.</p>')
    parts.append('<div class="scroll"><table><tr><th>패턴</th>'+''.join(f'<th>{b["seed"]} {a}</th>' for b in blocks for a in ['N','I'])+'</tr>')
    coded=[patterns(b['arms'][a]['summary'],b['arms'][a]['assay']) for b in blocks for a in ['N','I']]
    for name in coded[0]:parts.append('<tr><td>'+name+'</td>'+''.join('<td>'+c[name]+'</td>' for c in coded)+'</tr>')
    parts.append('</table></div><h2>동결 후 선정한 외부 자료와 대조</h2><p>이미 읽었던 뉴스 12건은 탐색·설계 자료입니다. 아래 자료는 코드 동결 뒤, 실행 전 같은 규칙으로 선정했습니다. 대부분 제공 사실·계획에 관한 자료여서 에이전트가 만든 행동 궤적과의 정합성은 판정할 수 없습니다. 해당 기관 활동이 AI 챔피언 제도의 결과라는 근거로도 사용하지 않습니다.</p>')
    for case in external['cases']:
        chosen=case['selected']
        if chosen:
            parts.append(f'<h3>{escape(case["institution"])} · {chosen["date"]}</h3><p><a href="{escape(chosen["url"],quote=True)}">{escape(chosen["title"])}</a></p><p>'+escape(' '.join(chosen['facts']))+'</p>')
            parts.append('<p>대응하는 모형 조건: '+escape(chosen['modeled_condition'])+'<br>행동 검증 범위: '+escape(chosen['behavioral_comparison'])+'</p>')
        else:parts.append(f'<p><strong>{escape(case["institution"])}</strong>: 고정 검색의 상위 10개 결과에서 적격 자료를 확보하지 못했습니다. 활동이 없었다는 뜻이 아닙니다.</p>')
    parts.append('<h2>검증·해석의 한계</h2><p>각 쌍의 초기 상태·업무 원문은 같고 408개 최초 판단이 모두 존재합니다. 행위자·기간별 추가 추론 상한, API 시도 상한, 비공개 정답 키의 관측 제외, 성공 업무 중복 부재, 동결 코드 해시, 두 최종 상태의 재생을 검사했습니다. 재생은 저장된 행동의 재현성을 확인하며 행동의 인간 유사성을 검증하지 않습니다.</p><p>교육·지정 특강·클리닉은 제공된 개입이며 자발적으로 생긴 협업으로 집계하지 않습니다. 코드의 유한 시험 통과는 범용 성능이 아니고, 동일 시험 결과도 낭비의 증거가 아닙니다. 네트워크·규칙 비용·업무 규모가 제한된 환경이며 다른 모델·규모·부품별 실험은 포함하지 않습니다.</p>')
    for b in blocks:
        diagnostic={a:{'pause_reasons':b['arms'][a]['summary']['service_pauses_by_reason'],
                       'final_service_states':b['arms'][a]['summary']['final_service_states'],
                       'report_units':b['arms'][a]['summary']['report_units'],
                       'report_audit':b['arms'][a]['summary']['report_audit'],
                       'reuse_by_role':b['arms'][a]['reuse_by_role']} for a in ['N','I']}
        parts.append(f'<details><summary>시드 {b["seed"]}: 운영 상태·보고 단위·재사용 역할</summary><pre>{escape(json.dumps(diagnostic,ensure_ascii=False,indent=2))}</pre></details>')
    parts.append(f'<footer>정본: {escape(str(result_path))}<br>동결 코드 7f841a1 · 외부 자료 04c70c7 · 과거 v0.5/v0.6과 합산하지 않음.</footer></main></html>')
    output.write_text('\n'.join(parts))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result',type=Path)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--figure',type=Path,required=True)
    a=p.parse_args();render(a.result,a.output,a.figure);print(a.output)
