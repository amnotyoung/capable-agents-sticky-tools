"""Render only completed, audited v0.8 blocks; do not assume a favorable direction."""
import argparse
import base64
from html import escape
from pathlib import Path
import json

LABELS={
'completed_service_requests':'정확히 처리한 업무','direct_successes':'직접 처리 성공','automated_successes':'개인 코드 실행 성공',
'python_artifacts_created':'새 Python 코드 버전(수정본 포함)','verified_reuse_events':'타인 코드 재사용','cross_organization_reuse_events':'기관 간 코드 재사용',
'sustained_verified_reuse_auc':'직원 지속 재사용 비율의 기간 평균','voluntary_direct_messages':'자발적 일반 메시지','reference_sharing_actions':'자료 형식 공유',
'projects_created':'새 등록 프로젝트','project_joins':'프로젝트 가입','workspaces_with_multiple_contributors':'2명 이상 산출물 기여 작업공간',
'work_items_opened':'공동 작업 항목 생성','work_item_contributions':'공동 작업 항목 기여 기록','support_requests':'지원 요청','support_replies':'지원 답변',
'preparation_actions':'버전별 준비 행동','revision_actions':'기존 코드 수정 행동','proposed_services':'서비스 제안','unique_approved_services':'승인된 서비스',
'operational_successes':'자동 운영 성공','operational_failures':'자동 운영 실패','service_maintenance_actions':'형식 설정·기한 유지보수',
'service_revisions_staged':'운영 코드 갱신 제안','service_versions_deployed':'승인·배포된 코드 갱신','agent_service_withdrawals':'자발적 서비스 철회',
'mature_python_artifacts_without_correct_service_use':'4기간 이상 관측·성공 사용 없는 새 코드','report_count':'보고 건수',
'reports_exceeding_cited_evidence':'단위별 근거 연결 부족 표시','reports_exceeding_organization_cumulative_bound':'기관 누적 상한 초과 보고',
'feedback_decisions':'추가 관측·판단','preparation_effort':'준비에 사용한 시간 단위','support_effort':'지원 요청·답변 시간 단위',
'revision_effort':'코드 수정 시간 단위','backlog':'최종 미처리 업무','overdue':'최종 기한 초과 업무'}


def fmt(x):return str(x) if isinstance(x,int) else f'{x:.4f}'


def render(source,output,figure):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    r=json.loads(source.read_text());assert r['status']=='three_frozen_diagnostic_pairs_completed_and_replayed'
    blocks=sorted(r['blocks'],key=lambda b:b['seed']);assert all(b['replay']['states_match'] for b in blocks)
    panels=[('completed_service_requests','Verified completed jobs'),('python_artifacts_created','New Python versions'),
            ('verified_reuse_events','Other-author explicit uses'),('projects_created','Registered projects'),
            ('support_replies','Voluntary support replies'),('operational_successes','Verified operational outputs')]
    fig,axes=plt.subplots(2,3,figsize=(12,7),constrained_layout=True)
    colors=['#247c89','#ad5c35','#7760a1']
    for ax,(metric,title) in zip(axes.flat,panels):
        for b,color in zip(blocks,colors):ax.plot([0,1],[b['arms'][a]['summary'][metric] for a in ['N','I']],'o-',color=color,label=f"Seed {b['seed']}")
        maximum=max(b['arms'][a]['summary'][metric] for b in blocks for a in ['N','I'])
        ax.set_ylim(0,maximum*1.08 if maximum else 1);ax.set_xticks([0,1],['N','I']);ax.set_title(title,fontsize=11)
        ax.yaxis.set_major_locator(MaxNLocator(integer=True));ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.18)
    handles,labels=axes.flat[0].get_legend_handles_labels();fig.legend(handles,labels,loc='outside lower center',ncol=3,frameon=False)
    fig.suptitle('v0.8: three matched 12-agent blocks\nN: no current-year intervention | I: intervention\nDescriptive simulations; no human policy-effect estimate',fontsize=13)
    figure.parent.mkdir(parents=True,exist_ok=True);fig.savefig(figure.with_suffix('.png'),dpi=170);fig.savefig(figure.with_suffix('.svg'));plt.close(fig)
    e=lambda s:escape(str(s),quote=True)
    parts=['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>v0.8 12명 사회의 제도 개입 비교</title><style>body{font:16px/1.65 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;background:#f4f6f8;color:#18313a;margin:0}main{max-width:1120px;margin:auto;padding:38px 24px}h1{font-size:30px}h2{margin-top:36px;font-size:22px}.note{padding:18px;background:#e4eff3;border-left:4px solid #247c89}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;background:white;font-size:14px}th,td{padding:10px;border-bottom:1px solid #dce4e8;text-align:right}th:first-child,td:first-child{text-align:left}th{background:#e5edf1}img{width:100%;background:white}details{background:white;padding:14px;margin:12px 0}pre{white-space:pre-wrap;font-size:12px}a{color:#176575}</style><main><p>AI-Champ-MAS · 2026-10-12 · v0.8</p><h1>개인 처리 경로를 유지한 제도 개입 실험</h1><p class="note">동결한 12명 사회의 N/I 비교3쌍과 원본 응답 재생을 완료했습니다. 협업 증가나 개입 우위를 성공 조건으로 두지 않았습니다. 세 쌍의 기술적 진단이며 실제 공무원의 정책 효과나 통계적으로 확정된 평균 효과를 추정하지 않습니다.</p>''']
    parts.append(f'<p>필수 최초 판단1,224회 · 총 API 시도 {sum(b["attempts"] for b in blocks):,}회/상한3,000회 · 6개 최종 상태 재생 일치. 동결 단가에 따른 반환 토큰 비용 추정 US${sum(b["estimated_usd_returned_usage"] for b in blocks):.3f}; 청구액 확인은 아닙니다.</p>')
    differences=r['paired_descriptions'];show=lambda key:' · '.join(f'{x:+g}' for x in differences[key]['paired_differences'])
    parts.append(f'<p>초기조건101·202·303 순으로, 정확한 업무 처리의 I−N 차이는 <strong>{show("completed_service_requests")}</strong>건, 새 코드 차이는 <strong>{show("python_artifacts_created")}</strong>개, 타인 코드 재사용 차이는 <strong>{show("verified_reuse_events")}</strong>회입니다. 원래의 v0.7과는 입력 관측·비용·가능한 행동이 달라졌으므로 단일 수정의 인과 효과로 비교하지 않습니다.</p>')
    png=base64.b64encode(figure.with_suffix('.png').read_bytes()).decode();parts.append(f'<img alt="세 초기조건별 N/I 관측 비교" src="data:image/png;base64,{png}">')
    parts.append('<p>시드303 I에서는 전년도 인증자가 특강에 첨부한 코드가 다른 기관 교육생에게 전달되고, 이후 준비·실제 업무 사용으로 이어진 경로1건이 확인됐습니다. 특강 제공은 예정된 개입이며 코드 첨부와 이후 사용은 별도 선택입니다. 시드202 N에서는 관리자가 자기 서비스를 승인해11건을 자동 처리하고 유지보수3회를 수행했습니다. 마지막 유지보수 이후의 운영은 관측 기간 밖입니다. 어느 경로도 전체 조건 차이의 원인을 단독으로 입증하지 않습니다.</p>')
    parts.append('<h2>쌍별 관측</h2><p>각 칸은 N → I입니다. 차이 평균과 범위는 기술통계이며 신뢰구간이 아닙니다. 지속 재사용은 관리자와 자동 운영을 제외한 직원 지표입니다.</p><div class="scroll"><table><tr><th>관측</th><th>101</th><th>202</th><th>303</th><th>I−N 평균 [범위]</th></tr>')
    for k,title in LABELS.items():
        cells=''.join(f'<td>{fmt(b["arms"]["N"]["summary"][k])} → {fmt(b["arms"]["I"]["summary"][k])}</td>' for b in blocks);d=differences[k]
        parts.append(f'<tr><td>{e(title)}</td>{cells}<td>{fmt(d["mean"])} [{fmt(d["range"][0])}, {fmt(d["range"][1])}]</td></tr>')
    parts.append('</table></div><h2>공유와 채택의 기회</h2><p>관측 횟수는 최초·추가 판단을 합한 것이며 독립 표본 수가 아닙니다. 목록·보유 코드·검색 결과의 노출을 셉니다. 도구가 해당 업무에 적합하거나 채택됐다는 뜻은 아닙니다.</p><div class="scroll"><table><tr><th>조건</th><th>기관/일반공개/프로그램 게시</th><th>타인 도구 노출</th><th>타기관 도구 노출</th><th>보유·실행 준비 검사</th></tr>')
    for b in blocks:
        for arm in ['N','I']:
            x=b['arms'][arm];f=x['opportunity_funnel'];sc=x['summary']['publication_scopes']
            parts.append(f'<tr><td>{b["seed"]} {arm}</td><td>{sc.get("organization",0)} / {sc.get("public",0)} / {sc.get("program",0)}</td><td>{f["other_author_tool_exposure"]}/{f["observations"]}</td><td>{f["other_org_tool_exposure"]}</td><td>{x["prepared_execution_checks"]}</td></tr>')
    parts.append('</table></div><h2>읽는 방법과 한계</h2><p>새 도구·수정·공개·획득·준비·실제 사용은 서로 다른 사건입니다. 프로젝트의 완료 표시는 자기보고이며 실제 기능 성과를 만들지 않습니다. 시험에는 해당 기관·업무종류·형식 버전의 범위를 남겼습니다. 운영 정지 중 규칙에 따른 정지와 에이전트의 자발적 철회를 구분합니다.</p><p>보고의 단위별 근거 연결은 활동 결과 이벤트도 인식하도록 보완했으며, 이전의 엄격한 ID 검사도 원본에 보존했습니다. 어느 검사도 허위나 고의를 판단하지 않습니다. 누적 상한 미초과가 모든 문장의 정확성을 입증하는 것도 아닙니다.</p><p>새 작성2·준비1·작은 수정1·큰 수정2와 지원 비용은 공학적 가정입니다. 실제 노동시간·설치·학습·지원·법적 책임 비용을 완전히 보정한 모형은 아닙니다. 같은 모델·좁은 합성 업무·짧은 기간의 한계가 남습니다. 기존에 읽은 뉴스는 맥락 자료이며 v0.8의 새 독립 검증 자료가 아닙니다.</p>')
    for b in blocks:
        detail={a:{'services':b['arms'][a]['services'],'support':b['arms'][a]['support_issues'],'work_items':b['arms'][a]['work_items'],'reuse_roles':b['arms'][a]['reuse_actor_roles']} for a in ['N','I']}
        parts.append(f'<details><summary>시드 {b["seed"]}: 서비스·지원·공동 작업·재사용 역할</summary><pre>{e(json.dumps(detail,ensure_ascii=False,indent=2))}</pre></details>')
    parts.append(f'<p>정본: {e(source)} · 동결 코드717cd95 · 데이터와 조건부 해석을 구분함.</p></main></html>');output.write_text('\n'.join(parts))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--figure',type=Path,required=True)
    a=p.parse_args();render(a.source,a.output,a.figure);print(a.output)
