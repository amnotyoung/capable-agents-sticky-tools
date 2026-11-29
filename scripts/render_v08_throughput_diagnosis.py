"""Render the saved v0.8 trace diagnosis; no simulations or API calls."""
import base64
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    data = json.loads((ROOT / 'research/v08_throughput_diagnosis_2026-10-12.json').read_text())
    arms = {(r['seed'], r['arm']): r for r in data['arms']}
    fig, ax = plt.subplots(figsize=(9, 4.6), constrained_layout=True)
    ax.axvspan(0, 8, color='#e4edf2', alpha=.8)
    ax.axhline(0, color='#697783', linewidth=.8)
    for seed, color in [(101, '#a64332'), (202, '#925eac'), (303, '#187e80')]:
        cumulative = {a: [0] for a in ['N', 'I']}
        for a in cumulative:
            for period in range(2, 18):
                count = sum(b['correct'] for b in arms[seed, a]['period_budgets'] if b['round'] == period)
                cumulative[a].append(cumulative[a][-1] + count)
            assert cumulative[a][-1] == arms[seed, a]['all']['correct']
        difference = [i - n for i, n in zip(cumulative['I'], cumulative['N'])]
        ax.plot(range(17), difference, marker='o', markersize=3.5, color=color, label=f'Seed {seed}')
        ax.annotate(f'{difference[-1]:+d}', (16, difference[-1]), xytext=(7, 0), textcoords='offset points', color=color)
    ax.set(xlim=(0, 17), ylim=(-28, 16), xticks=range(0, 17, 2), xlabel='Post-intervention period',
           ylabel='Cumulative correct jobs: I minus N', title='The gaps continue changing after scheduled support ends')
    ax.text(4, 13.5, 'Scheduled support', ha='center', fontsize=10, color='#465765')
    ax.text(12, 13.5, 'After support', ha='center', fontsize=10, color='#465765')
    ax.spines[['top', 'right']].set_visible(False)
    ax.grid(axis='y', alpha=.15)
    ax.legend(loc='lower left', frameon=False, ncol=3)
    figure = ROOT / 'research/figures/v08-throughput-dynamics.png'
    fig.savefig(figure, dpi=170)
    fig.savefig(figure.with_suffix('.svg'))
    plt.close(fig)
    png = base64.b64encode(figure.read_bytes()).decode()
    parts = ['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>v0.8 업무 처리 감소 진단</title><style>body{margin:0;background:#f3f6f8;color:#203440;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}main{max-width:1060px;margin:auto;padding:36px 24px}h1{font-size:29px}h2{font-size:21px;margin-top:34px}table{width:100%;border-collapse:collapse;background:#fff;font-size:14px;margin:18px 0}td,th{padding:9px 12px;border-bottom:1px solid #dde5eb;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#e4edf2}.note{padding:18px;background:#e4edf2;border-left:4px solid #187e80}img{width:100%}li{margin:10px 0}code{font-size:13px;overflow-wrap:anywhere}a{color:#166b76}.scroll{overflow:auto}details{padding:12px;background:#fff;margin:12px 0}</style><main>
<p>AI-Champ-MAS · 2026-10-12 · 동결 v0.8 사후 진단</p><h1>101·202의 개입군 업무 처리량은 왜 줄었나</h1>
<p class="note">교육의 기회비용은 실제로 존재하지만, 관측된 감소는 시간 차감만으로 설명하기 어렵습니다. 101에서는 수작업 정확도 저하와 자동화 도구의 업무 범위 차이가, 202에서는 개인 코드 활용과 자동 운영 경로의 차이가 두드러집니다. 이하 분해는 기록의 산술적 설명이며 교육·행동·모형 각각의 인과 기여율을 추정한 결과가 아닙니다.</p>
<p>N은 올해 개입이 없는 조건, I는 올해 개입이 있는 조건입니다. 전년도 인증자는 양쪽에 있습니다. 같은 12명·업무·판정 기준에서 지원 8기간과 종료 후 8기간을 관측했습니다. 이번 진단은 저장된 호출·사건·최종 상태만 사용했고 추가 API 호출은 없습니다.</p>
<h2>1. 산출량 감소의 직접적인 구성</h2><div class="scroll"><table><tr><th>관측 (N → I)</th><th>101</th><th>202</th><th>303 (방향 비교)</th></tr>''']
    metrics = [
        ('정확히 완료한 업무', lambda r: r['all']['correct']),
        ('수작업 정답', lambda r: r['all']['methods']['submit']['correct']),
        ('수작업 제출 시도', lambda r: r['all']['methods']['submit']['attempts']),
        ('개인 코드 정답', lambda r: r['all']['methods']['run_artifact']['correct']),
        ('자동 운영 정답', lambda r: r['all']['methods']['deployed_service']['correct']),
        ('수작업 오답', lambda r: r['all']['methods']['submit']['attempts'] - r['all']['methods']['submit']['correct']),
        ('보고 행동', lambda r: r['all']['effort'].get('submit_report', 0)),
        ('거절된 행동', lambda r: sum(r['all']['rejections'].values())),
        ('최초+추가 판단', lambda r: r['observations']['count']),
    ]
    for label, get in metrics:
        parts.append('<tr><td>' + label + '</td>' + ''.join(f'<td>{get(arms[s,"N"])} → {get(arms[s,"I"])}</td>' for s in [101, 202, 303]) + '</tr>')
    parts.append('''</table></div><p><strong>101:</strong> −24건 = 수작업 −12 + 개인 코드 −12. 수작업 성공률은 53/69(76.8%)에서 41/71(57.7%)로 떨어졌습니다. 제출 횟수는 오히려 2회 늘었습니다. 오답 제출에 소모된 시간은 48→90단위로 42단위 증가했습니다. 이는 교육·특강·클리닉의 직접 비용 38단위보다 큰 수치지만, 두 비용을 서로 독립적인 인과 효과로 더할 수는 없습니다.</p>
<p><strong>202:</strong> −20건 = 수작업 +7 + 개인 코드 −16 + 자동 운영 −11. 수작업 성공률은 51/80(63.8%)와 58/90(64.4%)로 비슷합니다. 전반적인 수작업 정확도 저하가 이 실행의 설명은 아닙니다. 자동 운영 11건은 순수한 산술 구성분이며, 서비스를 없앴을 때 그 11건이 반드시 사라진다는 반사실은 아닙니다.</p>
<h2>2. 교육 시간과 실제 시간 사용</h2><p>명목 가용량은 4단위×12명×16기간=768단위입니다. I에서 교육 24, 선배 특강 업무 8, 클리닉 6, 합계 <strong>38단위(4.95%)</strong>를 고정 차감했습니다. 교육생 3명은 각각 10단위, 강사 3명은 합계 8단위를 부담합니다. 전체 평균보다 해당 직원에게 집중된 부담이 큽니다.</p>
<div class="scroll"><table><tr><th>관측 (N → I)</th><th>101</th><th>202</th><th>303</th></tr>''')
    for label, key in [('교육 등 고정 의무', 'duty'), ('의무·동료 시간 이전을 제외한 소비', 'discretionary_nontransfer_spending'), ('기간 종료 시 미사용 시간', 'ending_unused')]:
        parts.append('<tr><td>' + label + '</td>' + ''.join(f'<td>{arms[s,"N"]["budget_totals"][key]} → {arms[s,"I"]["budget_totals"][key]}</td>' for s in [101, 202, 303]) + '</tr>')
    parts.append('''</table></div><p>101은 자유롭게 쓰는 시간이 정확히 38단위 감소했지만, 202는 519→524로 5단위 더 소비하고도 완료량이 줄었습니다. 202는 미사용 시간을 줄여 의무 비용을 흡수한 부분이 있으므로 “일할 시간을 덜 썼기 때문”이라는 총량 설명이 맞지 않습니다. 시간 배분의 시점·대상·사용 방식은 별도로 남습니다.</p>
<p>시간 이전은 발신자에게 지금 차감되고 수신자에게 다음 기간 도착하므로 이중 합산하지 않았습니다. 101 양쪽에는 공통 사전 기간에서 넘어온 순 2단위가 있습니다. 미사용 시간은 일의 부족이나 여가와 같지 않습니다. 관측 시점·예약·개별 행동의 최소 비용 때문에 남을 수도 있습니다.</p>
<p><strong>불연속 비용의 영향:</strong> 교육일에는 통상 4→2단위가 남는데, 수작업 제출은 3단위를 한 번에 요구합니다. 분할 진행이나 일반 시간 이월이 없으므로 당일 그 경로가 막힙니다. 의무가 있었던 19개 직원-기간 중 101은 18개, 202는 19개가 시작 시 3단위 미만이었습니다. 이는 확인된 제약이며, 그만큼의 업무가 실제로 사라졌다는 추정치는 아닙니다. 준비된 코드의 조사+실행은 2단위라 같은 제약을 받지 않습니다.</p>
<h2>3. 초기 선택이 이후 경로를 갈랐다</h2>
<ul><li><strong>101의 업무 범위 차이:</strong> N에서는 org2-s2가 예산 정산 코드를 만들어 18건을 정확히 처리했습니다. I에는 예산 정산 코드가 없고 그 업무는 수작업으로 처리됐습니다. 전체 새 코드는 오히려 5→6개로 늘었지만 I의 코드는 문서·버전 조회에 집중됐습니다. 코드 개수와 반복 업무 처리 능력은 다른 지표입니다.</li>
<li><strong>202의 개인 자동화 경로:</strong> N의 org1-s2는 첫 개입 후 기간의 추가 판단 때 이미 동료가 처리한 업무에 재제출하는 대신 코드를 작성·준비했습니다(계획 e0000264, 생성 e0000266). 이후 버전 조회 16건을 처리했습니다. I에서는 같은 직원의 같은 업무가 아직 열려 있어 수작업으로 완료했고(e0000280), 이후에도 수작업을 이어갔습니다. 이 직원은 교육생·특강 담당자가 아니었습니다. I에도 버전 조회 코드 2개가 후기에 생겼지만 실제 완료 사용은 없었습니다.</li>
<li><strong>202의 자동 서비스:</strong> N의 관리자 org0-m은 두 번째 개입 후 기간에 코드를 만들고(e0000350), 테스트와 자체 승인을 거쳐 서비스로 운영해 11건을 처리했습니다. I의 같은 관리자는 마지막 기간에야 코드를 만들고 1건을 직접 실행했습니다(e0001943). 이 관리자는 교육 시간 차감 대상이 아닙니다. N의 서비스도 형식 변경 때 1회 실패하고 유지 기한 만료로 중단됐으므로 완벽한 경로는 아닙니다.</li></ul>
<p>관리자에게 기록된 완료량도 101은 31→12, 202는 33→16으로 줄었습니다. 감소가 교육생의 직접 업무시간에만 집중된 것이 아닙니다. 다만 동료 변화의 파급과 LLM 출력 변동을 지금의 기록만으로 분리할 수는 없습니다. 에이전트가 적은 사회에서는 한두 명의 초기 자동화 선택이 총량에 크게 반영됩니다.</p>''')
    parts.append(f'<img src="data:image/png;base64,{png}" alt="지원 종료 이후에도 변하는 시드별 누적 완료량 차이">')
    parts.append('''<p>지원 종료 시점의 I−N 차이는 101 −16건, 202 −9건이었고, 그 뒤 의무 차감이 없는 8기간에 각각 −8건·−11건이 추가됐습니다. 이는 지속되는 행동·업무 대기열·도구 보유 차이와 일치합니다. 초기 시간 손실이 이후에도 영향을 줄 수 있으므로, 종료 후 차이가 교육 시간과 무관하다는 뜻은 아닙니다. 동일한 38단위 비용을 낸 303은 최종 +12건으로 방향이 반대였습니다.</p>
<h2>4. 모형·측정·소프트웨어를 구분한 점검</h2>
<ul><li><strong>원자료/채점 오류:</strong> 저장된 업무 114개×3시드×2조건을 형식 사전으로 독립 해독해 정답을 다시 계산했고 전부 일치했습니다(서로 다른 업무는 342개). 제출 시 실제 관측에 들어 있던 원자료와 사전도 원본과 일치했습니다. 이는 합성 업무 채점 점검이며 인간 업무의 타당성 검증은 아닙니다.</li>
<li><strong>LLM 답안 오류:</strong> 101·202 I의 수작업 오답 30건·32건 모두, 제출을 결정한 관측에 해당 원자료와 맞는 사전이 있었습니다. 문맥 잘림으로 답안 자료가 사라진 경우는 없었습니다. 101은 버전 조회의 수작업 정답이 14/20→6/24로 악화한 부분이 특히 큽니다.</li>
<li><strong>완료 판정의 엄격함:</strong> 101 I 오답 30건 중 20건, 202 I 32건 중 19건은 답 항목 하나만 틀렸습니다. 한 항목 오류도 업무 전체를 미완료로 두고, 잘못된 항목의 정답이나 위치는 알려주지 않습니다. 정확한 완료라는 지표에는 일관되지만 부분 진척·수정 비용이 없는 모형이므로 작은 정확도 차이를 미완료 건수로 확대할 수 있습니다.</li>
<li><strong>동시 관측과 충돌:</strong> 같은 단계에서는 모든 에이전트가 고정된 대기열을 보고 행동해 중복 처리와 거절이 발생합니다. 거절된 행동에는 시간 비용을 돌려주지만 추가 판단은 최대 한 번뿐입니다. 구조적 비효율은 있으나 거절 횟수는 오히려 I에서 더 적습니다(101 91→74, 202 74→57). “개입군 충돌 증가”는 이번 차이의 설명이 아닙니다.</li>
<li><strong>교육 효과의 표현:</strong> 비용은 고정 차감하지만 편익은 같은 LLM이 교재·선배 메시지를 읽고 행동을 바꾸는 방식으로만 발생합니다. 실제 교육 전후 숙련 향상을 경험적으로 보정한 모형이 아닙니다. 자료 제공의 효과는 있을 수 있으나, 이 비대칭을 그대로 현실의 비용편익으로 읽을 수 없습니다.</li>
<li><strong>기타 부담:</strong> 보고 행동은 101 20→29, 202 14→19로 늘었습니다. 시간 사용 차이의 일부이지만 감소 전체를 설명하는 크기는 아닙니다. 문맥 삭제는 I의 343회 중 6회·337회 중 5회에 최근 사건·메시지 일부에서 발생했으며, 수작업 오답의 입력 누락은 확인되지 않았습니다. 문맥 내용에 따른 주의 분산은 별도 실험 없이는 판정할 수 없습니다.</li></ul>
<h2>5. 다음에 무엇을 분리해야 하나</h2>
<p>현재 자료로는 교육 시간·정보 제공·접촉·행동 변화·확률적 경로 차이의 기여율을 식별할 수 없습니다. 실제 정책이 생산성을 떨어뜨렸다는 결론도 지지하지 않습니다. 후속 진단은 에이전트에게 협업·도구 생성을 강요하지 않은 채 다음 순서로 할 수 있습니다.</p>
<ol><li><strong>시간 차감×개입 제공의 2×2:</strong> 기존 N/I에 “개입 없이 동일 일정의 일반 의무로 38단위 차감”과 “개입을 제공하되 업무시간을 보전”을 추가합니다. 보전 조건은 추가 자원이 든다는 점을 명시합니다. 이 비교로 시간 비용과 패키지 제공, 둘의 상호작용을 여러 반복에서 분리합니다. 단일 쌍으로 기여율을 확정하지 않습니다.</li>
<li><strong>시간 단위의 민감도:</strong> 수작업 총비용을 유지하면서 여러 기간에 나누어 수행할 수 있도록 한 별도 모형을 비교합니다. 과업 진척과 입력 버전 보존을 명시하고 개인 처리 경로를 유지합니다. 최소 3단위 문턱이 결과를 좌우하는지 확인할 목적입니다.</li>
<li><strong>초기 자동화 경로의 반복성:</strong> 같은 초기조건에서도 여러 LLM 실행을 확보해 자동화 시작 시점, 업무 범위, 지속 사용, 오답·수정 경로의 분포를 봅니다. 환경 시드를 맞추는 것만으로 LLM 선택까지 동일하게 고정되지는 않습니다.</li></ol>
<p>동결 v0.8 코드와 기존 결과는 이번 진단에서 변경하지 않았습니다. 후속 조건은 실행 제안이며 실행된 결과가 아닙니다.</p>
<h2>추적 가능한 세부 기록</h2>''')
    for seed in [101, 202, 303]:
        parts.append(f'<details><summary>시드 {seed}: 기관별 완료와 교육 대상별 완료</summary><table><tr><th>기관/역할</th><th>N</th><th>I</th><th>I−N</th></tr>')
        for org in ['org0', 'org1', 'org2']:
            n, i = [arms[seed, a]['organizations'][org]['correct'] for a in ['N', 'I']]
            parts.append(f'<tr><td>{org}</td><td>{n}</td><td>{i}</td><td>{i-n:+d}</td></tr>')
        for label, select in [('교육생', lambda a: a['nominee']), ('전년도 인증자', lambda a: a['alumnus']), ('기타 직원', lambda a: a['role'] == 'staff' and not a['nominee'] and not a['alumnus']), ('관리자', lambda a: a['role'] == 'manager')]:
            n, i = [sum(a['correct'] for a in arms[seed, arm]['actors'].values() if select(a)) for arm in ['N', 'I']]
            parts.append(f'<tr><td>{label}</td><td>{n}</td><td>{i}</td><td>{i-n:+d}</td></tr>')
        parts.append('</table></details>')
    parts.append('''<p><a href="v08_throughput_diagnosis_2026-10-12.json">정본 JSON</a>에는 직원·기간별 시간 회계, 모든 수작업 시도의 사건 ID·오답 항목·관측 입력 존재 여부, 코드별 생성 시점·실제 사용, 원본 상태 SHA-256을 저장했습니다. <code>python3 scripts/diagnose_v08_throughput.py</code> 및 <code>python3 scripts/render_v08_throughput_diagnosis.py</code>로 재생성할 수 있습니다. 원래 결과는 <a href="v08_results_2026-10-12.html">v0.8 결과 보고서</a>에서 확인할 수 있습니다.</p></main></html>''')
    output = ROOT / 'research/v08_throughput_diagnosis_2026-10-12.html'
    output.write_text('\n'.join(parts))
    print(output)
    print(figure)


if __name__ == '__main__':
    main()
