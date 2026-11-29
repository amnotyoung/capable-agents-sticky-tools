"""Render completed audited v0.11 pairs; no API calls."""
import argparse
import base64
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABELS = {
    'completed_service_requests': '정확히 완료한 업무',
    'direct_successes': '직접 처리 정답',
    'reviewed_ai_successes': 'AI 초안 검토·제출 정답',
    'workflow_successes': 'AI 워크플로 정답',
    'automated_successes': '개인 Python 정답',
    'operational_successes': '배포 서비스 자동 정답',
    'verified_ai_user_auc': '검증된 AI 이용자 비율의 기간 평균',
    'nonparticipant_sustained_reuse_auc': '비참여 직원 지속 재사용 비율의 기간 평균',
    'python_artifacts_created': '새 Python 버전',
    'workflow_artifacts_created': '새 AI 워크플로 버전',
    'verified_reuse_events': '검증된 타인 산출물 사용',
    'internal_cross_organization_reuse_events': '내부 직원의 기관 간 재사용',
    'external_author_reuse_events': '외부 선배 산출물 재사용',
    'voluntary_direct_messages': '자발적 일반 메시지',
    'projects_created': '등록 프로젝트',
    'project_joins': '프로젝트 가입',
    'support_requests': '산출물 지원 요청',
    'support_replies': '산출물 지원 답변',
    'split_work_investments': '분할 작업 투자',
    'split_work_finished': '분할 작업 실행 완료(정답과 별개)',
    'split_work_obsolete': '완료 충돌·입력 변경으로 무효화된 초안',
    'self_study_actions': '일반 자료 자율 학습',
    'explicit_ai_service_calls': '세계 내 AI 도구 호출',
    'backlog': '최종 미처리 업무',
    'overdue': '최종 기한 초과',
    'focal_nontransfer_effort': '내부 직원 소비 시간(이전 제외)',
    'external_nontransfer_effort': '외부 선배 소비 시간',
    'focal_remaining_effort': '내부 직원 기간 말 미사용 시간'}


def main():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = json.loads(args.result.read_text())
    assert result['status'] == 'three_v11_pairs_completed_audited_and_replayed'
    blocks = sorted(result['blocks'], key=lambda b: b['seed'])
    metrics = [('completed_service_requests', 'Verified completed jobs'),
               ('verified_ai_user_auc', 'Verified AI use coverage'),
               ('nonparticipant_sustained_reuse_auc', 'Nonparticipant sustained reuse'),
               ('python_artifacts_created', 'New Python versions'),
               ('workflow_artifacts_created', 'New AI workflow versions'),
               ('verified_reuse_events', 'Other-author verified uses')]
    fig, axes = plt.subplots(2, 3, figsize=(12, 7), constrained_layout=True)
    for ax, (key, title) in zip(axes.flat, metrics):
        for b, color in zip(blocks, ['#a64e38', '#7963ad', '#187e80']):
            ax.plot([0, 1], [b['arms'][a]['summary'][key] for a in ['N', 'I']], 'o-', color=color, label=str(b['seed']))
        maximum = max(b['arms'][a]['summary'][key] for b in blocks for a in ['N', 'I'])
        ax.set_ylim(0, 1 if 'auc' in key else maximum*1.12 if maximum else 1)
        ax.set_xticks([0, 1], ['N', 'I'])
        ax.set_title(title, fontsize=10)
        if 'auc' not in key:
            ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.spines[['top', 'right']].set_visible(False)
        ax.grid(axis='y', alpha=.15)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='outside lower center', ncol=3, frameon=False)
    fig.suptitle('v0.11: 12 internal employees + 2 external alumni\nThree paired synthetic contexts; no human policy-effect estimate', fontsize=13)
    figure = ROOT/'research/figures/autonomy-v11-paired'
    fig.savefig(figure.with_suffix('.png'), dpi=170)
    fig.savefig(figure.with_suffix('.svg'))
    svg = figure.with_suffix('.svg')
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
    plt.close(fig)
    png = base64.b64encode(figure.with_suffix('.png').read_bytes()).decode()
    esc = lambda x: escape(str(x), quote=True)
    fmt = lambda x: f'{x:.4f}' if isinstance(x, float) else str(x)
    parts = ['<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>v0.11 파일럿 결과</title><style>body{margin:0;background:#f4f6f8;color:#203741;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}main{max-width:1120px;margin:auto;padding:36px 24px}h1{font-size:29px}h2{font-size:22px;margin-top:34px}table{width:100%;border-collapse:collapse;background:white;font-size:14px}td,th{padding:9px;border-bottom:1px solid #dde5e8;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#e2edf1}img{width:100%}.note{padding:17px;background:#e5f0f1;border-left:4px solid #187e80}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}details{padding:12px;background:white;margin:12px 0}a{color:#126b78}.scroll{overflow:auto}</style><main><h1>v0.11 내부12명·외부2명 비교</h1><p class="note">공통 사전2기간, 조건별 사후24기간(지원8+이후16)의 세 쌍을 완료·감사·재생했습니다. 경험·자료·자원이 다른 LLM 사회의 관측이며 인간 초보자의 숙련이나 실제 정책 효과를 보정한 결과는 아닙니다.</p>']
    parts.append(f'<p>사회 실행 API 시도 {sum(b["calls"] for b in blocks):,}회 · 6개 최종 상태 재생 일치 · 사회 실행 반환 토큰 비용 추정 US${sum(b["estimated_usd_returned_usage"] for b in blocks):.3f}. 별도 진단 비용과 실제 청구액은 구분합니다.</p>')
    parts.append(f'<img src="data:image/png;base64,{png}" alt="세 초기조건별 N/I 비교"><h2>조건별 관측</h2><p>각 칸은 N → I입니다. N에도 일반 AI·독학·개발·일반 공유·외부 연락 경로가 있습니다.</p><div class="scroll"><table><tr><th>지표</th><th>101</th><th>202</th><th>303</th></tr>')
    for key, label in LABELS.items():
        cells = ''.join(f'<td>{fmt(b["arms"]["N"]["summary"][key])} → {fmt(b["arms"]["I"]["summary"][key])}</td>' for b in blocks)
        parts.append(f'<tr><td>{label}</td>{cells}</tr>')
    parts.append('</table></div><p>AI 이용자 비율은 직전4기간에 정확한 워크플로 실행 또는 관측된 AI 초안 검토·제출을 한 내부 직원의 비율입니다. 단순 인지 호출과 순수 Python 실행은 제외합니다. 지속 재사용은 비참여 직원이 직전4기간의 서로 다른2기간에서 다른 작성자의 산출물로2건 이상 정확히 처리한 경우입니다. 관리자·외부 선배·자동 운영은 이 직원 분모에 포함하지 않습니다.</p><h2>시드101의 사전·사후 분리 진단</h2><p>문서와 평가용 새 입력을 제공하며 진단 응답은 사회 기억에 넣지 않습니다. 사후 N/I는 같은 입력을 사용합니다. 사전과 사후 입력은 다르며 문항 난이도 동등화나 인간 수행 비교가 아닙니다.</p>')
    if result.get('probes'):
        parts.append('<table><tr><th>영역</th><th>사전</th><th>사후 N</th><th>사후 I</th></tr>')
        for domain in ['facts', 'review', 'development', 'maintenance']:
            cells = ''.join(f'<td>{result["probes"][x]["summary"]["by_domain"][domain]["passed_all"]}/12</td>' for x in ['initial', 'N', 'I'])
            parts.append(f'<tr><td>{domain}</td>{cells}</tr>')
        parts.append('</table>')
    parts.append('<p>분리 진단의 실제 통과 수는 위 표에 표시했습니다. 경험 이력만으로 인간 초보자의 숙련 분포를 재현했다고 주장하지 않습니다. 이 결과를 보고 설정이나 프롬프트를 조정하지 않았습니다.</p><h2>시간과 확산 경로</h2><p>I의 예정 의무는 내부30단위·외부8단위입니다. 분할 작업은 같은 작업·입력 버전에 투자한 시간을 보존하며 실행 때 이중 차감하지 않습니다. 다른 사람이 먼저 완료한 작업에 쓴 시간은 손실로 기록합니다. 일반 미사용 시간은 이월되지 않습니다. 외부 선배 산출물 사용과 내부 기관 간 확산을 구분합니다. 연락처·수강·공유만으로 채택과 성과를 만들지 않습니다.</p>')
    for b in blocks:
        detail = {a: {'stages': b['arms'][a]['summary']['stage_successes'], 'reuse_events': b['arms'][a]['reuse_events'], 'services': b['arms'][a]['services'], 'accepted_operations': b['arms'][a]['accepted_operations'], 'rejections': b['arms'][a]['rejected_operations']} for a in ['N', 'I']}
        parts.append(f'<details><summary>시드 {b["seed"]} 상세 경로</summary><pre>{esc(json.dumps(detail,ensure_ascii=False,indent=2))}</pre></details>')
    parts.append('<h2>재사용 기회와 선택적 기억 검색</h2><p>각 셀은 N → I입니다. 기회 수는 내부 직원의 첫 결정 관측 시점(12명×24기간=288)을 분모로 합니다. 실제 관측과 검색 가능성은 다르며, 과거 시험 근거는 현재 업무의 적합성 보장이 아닙니다. 미사용의 이유를 이 표만으로 추론하지 않습니다.</p><table><tr><th>지표</th><th>101</th><th>202</th><th>303</th></tr>')
    fields = {'discoverable_other_executable': '검색 가능한 타인 실행 산출물 존재', 'visible_other_executable': '관측에 타인 실행 산출물 표시', 'acquired_other_executable': '타인 실행 산출물 획득', 'prepared_other_executable': '타인 실행 산출물 준비', 'recorded_test_support_with_inputs': '관련 과거 시험·현재 입력 준비 근거'}
    for field, label in fields.items():
        cells = ''.join('<td>'+str(b['arms']['N']['summary']['reuse_opportunities']['actor_periods_with_any'][field])+' → '+str(b['arms']['I']['summary']['reuse_opportunities']['actor_periods_with_any'][field])+'</td>' for b in blocks)
        parts.append('<tr><td>'+label+'</td>'+cells+'</tr>')
    for field, label in [('actions','기억 검색 행동'), ('with_hits','결과가 있는 기억 검색')]:
        cells = ''.join('<td>'+str(b['arms']['N']['summary']['memory_retrieval'][field])+' → '+str(b['arms']['I']['summary']['memory_retrieval'][field])+'</td>' for b in blocks)
        parts.append('<tr><td>'+label+'</td>'+cells+'</tr>')
    parts.append('</table><p>반복 계열은 일부 기록이 변경되는4개 요청으로 구성하며 매번 전체 원자료를 제공합니다. 이전 자료·산출물을 활용하지 않고도 처리할 수 있습니다. 검색은 자신의 이미 획득한 기록에만 접근하며 행동 비용1을 지불합니다. 강제 협업·복사·채택이나 성공 보너스는 없습니다.</p>')
    parts.append('<h2>재판단·개선 의제·선배 접근</h2><p>인지결정은 기간별 최대4회, 각 행동 최대1개이며 노력 예산은4입니다. 새 계획·상태 문구는 실제 개선 성과가 아닙니다. 선배는 메타데이터를 보고 요청하며 소속 직원의 승인을 받은 원문만 열람합니다. 미응답·거절·개인 처리를 허용합니다.</p>')
    for b in blocks:
        details = {a: {k: b['arms'][a]['summary'][k] for k in ['decision_flow','improvement_planning','case_access']} for a in ['N','I']}
        parts.append(f'<details><summary>시드 {b["seed"]} v0.11 행동 기록</summary><pre>{esc(json.dumps(details,ensure_ascii=False,indent=2))}</pre></details>')
    paths=json.loads((ROOT/'research/v11_dynamics_analysis_2026-10-13.json').read_text())
    parts.append('<h2>실행 도구의 생성·전달·사용</h2><p>생성 기간은 사후1부터 셉니다. 비공개 범위의 도구도 개별 메시지로 전달할 수 있으므로, 공개 범위와 수신자를 따로 검사했습니다. 수신·준비·실제 사용은 서로 다른 단계입니다.</p><table><tr><th>조건</th><th>작성자</th><th>생성 기간</th><th>다른 수신자</th><th>준비한 타인</th><th>정확한 실제 사용</th></tr>')
    for b in paths['blocks']:
        for a in b['executable_diffusion']:
            receivers=[x for x in a['known_by'] if x!=a['owner']]
            preparers=[x for x in a['prepared_by'] if x!=a['owner']]
            parts.append(f'<tr><td>{b["seed"]} {b["arm"]}</td><td>{esc(a["owner"])}</td><td>{a["created_post_period"]}</td><td>{esc(", ".join(receivers) or "없음")}</td><td>{esc(", ".join(preparers) or "없음")}</td><td>{len(a["correct_use_event_ids"])}</td></tr>')
    parts.append('</table><p>같은 문맥 시험을 반복할 수 있으므로 반복 통과 횟수를 새로운 독립 검증 사례 수로 해석하지 않습니다. 관측 종료 직전에 생성·전달된 도구는 이후 사용을 볼 기간이 짧습니다. 접근 요청 관측은 최근8건으로 제한되므로, 미응답을 곧바로 의식적 거절로 해석하지 않습니다.</p>')
    parts.append('<h2>해석의 한계</h2><p>개발 경험자 비율·구체적 자원 지연·행동 비용은 가정입니다. 세 표적 업무단위는 전국 인구의 축소가 아니며 외부2명도 자원에 포함해야 합니다. 큰 규모·초기조건 민감도 전체·2×2 시간 비교는 이번 실행에 포함하지 않았습니다. v0.10과는 행동당 재판단·지속 계획·선배 접근·인지 호출 상한이 함께 변했습니다. 동일 계산량 비교가 아닙니다. 버전 간 차이는 단일 개선의 인과 효과가 아니며, 요인별 비교는 이번 기본설정3쌍에서 실행하지 않았습니다.</p>')
    parts.append(f'<p>정본: {esc(args.result)} · <a href="v11_frozen_protocol_2026-10-13.json">실행 동결</a> · <a href="v09_initial_conditions_evidence_2026-10-12.json">초기조건 근거</a></p></main></html>')
    args.output.write_text('\n'.join(parts))
    print(args.output)


if __name__ == '__main__':
    main()
