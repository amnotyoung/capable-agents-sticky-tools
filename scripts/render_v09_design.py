"""Render the evidence-grounded design only; never call the agent provider."""
from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / 'research'
TYPES = {
    'central': '중앙행정기관', 'metropolitan': '광역지자체', 'basic_local': '기초지자체',
    'public_enterprise_quasi_government': '공기업·준정부기관',
    'local_public_enterprise': '지방공기업', 'other_public_institution': '기타공공기관',
    'education_office': '시도교육청'
}


def read(name):
    return json.loads((R / name).read_text())


def main():
    d = read('v09_design_2026-10-12.json')
    e = read('v09_initial_conditions_evidence_2026-10-12.json')
    evidence = {s['id']: s for s in e['sources']}
    esc = lambda x: escape(str(x), quote=True)
    p = ['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI-Champ-MAS v0.9 설계안</title>
<style>body{margin:0;background:#f4f6f8;color:#233641;font:16px/1.75 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}main{max-width:1100px;margin:auto;padding:40px 24px}h1{font-size:30px}h2{font-size:23px;margin-top:38px}h3{font-size:18px}a{color:#126a75}table{border-collapse:collapse;width:100%;font-size:14px;background:white;margin:14px 0}th,td{padding:10px;border-bottom:1px solid #dde6eb;text-align:left;vertical-align:top}th{background:#e6edf2}.note{border-left:4px solid #157d84;padding:16px;background:#e5f0f1}.muted{color:#52616b}.scroll{overflow:auto}li{margin:7px 0}details{background:white;padding:13px;margin:12px 0}code{font-size:13px;overflow-wrap:anywhere}@media print{body{background:white}main{padding:0}details{display:block}a{color:inherit}}</style><main>
<p>AI-Champ-MAS · 2026-10-12 · 설계안 0.9</p><h1>기관 기반과 개인 경험의 차이에서 출발하는 자율적 AI 확산</h1>
<p class="note"><strong>설계 완료 · 구현/실행 전.</strong> v0.8의 결과를 바꾸지 않고 초기조건과 모형의 표현을 새로 설계했습니다. 공개자료가 뒷받침하는 상태와 아직 식별되지 않은 가정을 구분합니다. 한국 공무원의 행동을 보정 완료한 모형은 아닙니다.</p>''']
    p.append(f'<p>{esc(d["objective"])}</p>')
    p.append('''<h2>1. 무엇을 연구하나</h2><p>AI를 접해 본 직원이 있으면서도 직접 개발·검증·공유·운영은 고르게 정착하지 않은 사회에서, 새 프로그램이 어떤 차이를 만드는지 봅니다. t=0은 표적 업무단위의 프로그램 진입 시점입니다. 모든 과거 데이터·AI 정책이 없었던 한국을 복원하지 않습니다.</p>
<p>기본 기관 층화는 2024 평가, 개인 사용·교육 경험은 2025 설문을 참조합니다. 서로 다른 시점의 앵커를 결합한 <strong>합성 초기조건</strong>입니다. 2025년9월 국가 프로그램 도입 전의 정확한 상태라는 표현은 사용하지 않습니다. 엄격한 도입 전 분석에는 2025 설문 비율을 빼고 넓은 범위를 적용합니다.</p>
<p>v0.8의 ‘전년도 인증자’는 인증 명칭 속성이었고 능력 보너스가 없었습니다. 모든 행위자가 같은 강한 LLM을 사용하므로, 인증자 수를 줄이거나 초보자라고 쓰는 것만으로 숙련 차이가 구현되지는 않습니다.</p>
<h2>2. 확보한 근거와 사용할 수 있는 범위</h2><div class="scroll"><table><tr><th>자료</th><th>관측 단위·기간</th><th>설계에 사용하는 내용</th><th>한계</th></tr>''')
    for s in e['sources']:
        link = f'<a href="{esc(s["url"])}">{esc(s["id"] + " · " + s["title"])}</a>' if s.get('url') else esc(s['id'] + ' · ' + s['title'])
        p.append(f'<tr><td>{link}</td><td>{esc(s["unit"])}<br>{esc(s.get("observation_period", s.get("published", "모집 계획")))}</td><td>{esc(s["use"])}</td><td>{esc(s.get("limits","E03과 동일 데이터"))}</td></tr>')
    p.append('''</table></div><p>공식 평가2종과 SPRi 보고서3종의 PDF를 확보했습니다. KIPA2023은 공식 서지·초록·조사기간만 확인했고 원문은 미확보여서 수치 설정에서 제외했습니다. 국회·노조 설문의 원문항·미시자료·표본 가중치도 미확보입니다. 원문 PDF는 로컬 조사 폴더에 두고 근거표에 URL·페이지·해시를 기록했습니다.</p>
<h2>3. 기관을 모두 같은 환경으로 시작시키지 않는다</h2>
<p>2024 평가는 <strong>2023-10-01~2024-08-31의 실적</strong>을 대상으로 했습니다. 아래는 평가점수를 행동 성공확률로 바꾸기 위한 표가 아니라, 기관 유형별 준비도 층화를 위한 실제 빈도입니다.</p>
<div class="scroll"><table><tr><th>기관 유형</th><th>우수</th><th>보통</th><th>미흡</th><th>합계</th></tr>''')
    for key, values in evidence['E02']['facts']['type_grade_counts'].items():
        p.append('<tr><td>' + TYPES[key] + '</td>' + ''.join(f'<td>{v}</td>' for v in values) + f'<td>{sum(values)}</td></tr>')
    p.append('''</table></div><p>2025 평가는 매우우수34·우수304·보통134·미흡64·매우미흡148개입니다. 3등급→5등급, 10개→11개 지표로 바뀌었으므로 서로 다른 해의 점수 차이를 학습효과로 사용하지 않습니다. 이 분포는 별도의 초기환경 민감도 조건으로 둡니다.</p>
<p>기관 상태는 <strong>자료 카탈로그, 환경 준비, 지원 응답, 관리자 의사결정, 기존 시스템</strong>을 분리해 표현합니다. 기관장 추진 의지와 형식적인 추진 기반은 같은 변수가 아닙니다. 다음 값은 문헌에서 추정된 시간이 아니라 구현 후보입니다.</p>
<table><tr><th>준비도</th><th>초기 자료 카탈로그</th><th>새 실행환경 준비 지연</th><th>기존 문서 지원 응답 지연</th></tr>''')
    for r in d['initialization']['institutions']['operational_profiles']:
        p.append(f'<tr><td>{esc(r["readiness"])}</td><td>{esc(r["known_format_catalogue"])}</td><td>{r["sandbox_start_delay_periods"]}기간</td><td>{r["generic_support_response_delay_periods"]}기간</td></tr>')
    p.append('''</table><p>이 수치 대응은 미식별 가정입니다. 모두 같은 자원을 주는 조건, 위 순서형 조건, 유형 안에서 자원 배치를 섞는 조건을 비교합니다. 기본 AI 상담·수작업·독학은 모든 조건에서 가능하며, 준비도 ‘미흡’이 행동 금지를 뜻하지 않습니다. 문서 요청 응답과 동료의 자발적인 도움을 구분합니다.</p>
<h2>4. 개인 경험·교육·개발·인증을 분리한다</h2>
<p>공무원 설문의 사용 경험68.9%와 교육 무경험59.4%를 별도 주변분포로 둡니다. 12명 예시는 사용 경험8명, 교육 경험5명입니다. 두 집단의 중첩은 알 수 없으므로 1명·3명·5명을 비교합니다. 기본3명은 작업 가정입니다.</p>
<table><tr><th>12명 초기 예시</th><th>AI 사용 경험 있음</th><th>경험 없음</th><th>합계</th></tr><tr><td>교육 경험 있음</td><td>3</td><td>2</td><td>5</td></tr><tr><td>교육 경험 없음</td><td>5</td><td>2</td><td>7</td></tr><tr><td>합계</td><td>8</td><td>4</td><td>12</td></tr></table>
<p>독립 배치도 관측 사실이 아닙니다. 연속 비율의 가능한 중첩은 9.5~40.6%이며, 주변분포만으로 교육 경험자가 모두 AI 사용자라고 정할 수 없습니다. 교육 이력은 챔피언 수료가 아닙니다.</p>
<p>개발 연습 경험자는 파일럿의 후보값1명, 민감도0/1/2명으로 둡니다. 이는 공개자료에서 측정한 개인 개발자 비율이 아닙니다. 과거 기관의 내부개발 비율13.2%를 직원 비율로 바꾸지 않습니다. 중앙·광역·기초지자체 이외의 공공기관과 시도교육청에는 이 설문 비율을 외삽하지 않고, 별도 경험·교육률0.3/0.5/0.7 범위를 분석합니다. 이 범위도 신뢰구간이 아닙니다.</p>
<p>모든 에이전트는 같은 LLM과 공통 행동 API를 사용합니다. 이력·접근 자료는 다를 수 있지만, 초보자의 개발·협업·AI 사용을 금지하거나 교육 후 성공률을 올리는 규칙은 없습니다. 과거 경험 기록에 현재 업무의 정답이나 성공 프로그램은 넣지 않습니다.</p>
<h2>5. 선배는 외부 연결로 두고 비용을 센다</h2>
<p>주 시나리오는 내부 인증자가 아직 없는 표적 업무단위입니다. 외부 선배2명은 N/I에 동일하게 존재합니다. I는 공식 교육에서 만나는 기회를 제공하고 N도 일반 탐색·연락 경로로 접촉할 수 있습니다. 내용 작성·코드 첨부·도움 요청·응답·후속 활용은 선택입니다.</p>
<p><strong>파일럿은 내부12명+외부2명=총14행위자</strong>입니다. 외부 선배의 시간과 LLM 호출을 숨기지 않습니다. 본실험 후보는 7개 기관 유형×2개 업무단위×8명=내부112명+외부2명입니다. 이는 국가 인구 축소가 아니며 전국2% 목표와도 별개입니다.</p>
<h2>6. 무개입과 프로그램 도입의 비교</h2><table><tr><th>공통</th><th>N</th><th>I</th></tr>
<tr><td>임무·초기조건·업무·자료·일반 AI/개발/공유 경로·모델·검증</td><td>표적 프로그램 없음. 개인 처리·독학·개발·자발적 교류 가능.</td><td>교육·연습·동기/선배 접촉·클리닉·환경 지원·프로그램 저장소 제공.</td></tr></table>
<p>후보 선발은 분기 전에 확정해 양군에 같은 사람을 둡니다. 주 비교는 고정 선발·배정 교육 일정의 효과이며, 제공 후 참석까지 선택하는 조건은 별도입니다. 개발자·교육자·유지보수자 역할, 프로젝트, 팀, 공유와 채택은 지정하지 않습니다. 소속 관리자는 실제로 승인·지원하거나 거절하며 공동 검토자 역할은 만들지 않습니다.</p>
<p>파일럿 후보 일정은 지원8기간 중0·2·4·6에 교육,7에 클리닉입니다. 내부 의무30단위+외부 강의8단위=38단위. 이는 실제160시간 과정을 보정한 값이 아닙니다. 지원 종료 후16기간을 더 관측해 지속·중단·수리를 봅니다. 배운 내용과 산출물은 삭제하지 않습니다.</p>
<h2>7. v0.8에서 드러난 구조를 수정한다</h2>''')
    for r in d['world_and_measurement_repairs']:
        p.append(f'<h3>{esc(r["id"])} · {esc(r["problem"])}</h3><p>{esc(r["design"])}</p>')
        remaining = [v for k, v in r.items() if k not in ['id', 'problem', 'design']]
        p.append('<p class="muted">' + ' '.join(esc(x) for x in remaining) + '</p>')
    p.append('''<p>기본 시간은 행위자당4단위, 신규 업무는4명당2건을 유지합니다. 8명 업무단위는4건입니다. 기관 수요 목록만 제공하며 개인에게 업무를 강제 배정하지 않습니다. 협업을 만들기 위해 부하를 늘리지 않습니다. 현실 업무량으로 보정된 수치는 아닙니다.</p><h2>8. 초기 능력 표현을 먼저 진단한다</h2>
<p>능력 진단은 실제 사회의 복제본에서 별도 과제로 수행하고, 정답·기억·시험 피드백을 실제 사회로 되돌리지 않습니다. 사실 추출, AI 답안 검토, 코드 작성, 유지보수를 별개로 평가합니다. 경험이 적은 프로필도 모두 즉시 능숙한 코드를 만드는 경우, 프로필이 인간의 초보 능력을 재현했다고 주장하지 않습니다. 경험·자료 접근 조건의 비교로 주장을 제한하고 그 실패도 보고합니다.</p>
<p>초기 진단 과제·시드와 본 실험의 과제·시드는 분리합니다. 인간 수행자료가 없으므로 진단을 통과해도 인간 역량 보정이 완료된 것은 아닙니다. 개입군 우위를 얻기 위해 어려움·LLM 성능·프롬프트를 조절하지 않습니다.</p>
<h2>9. 시간과 제도 제공을 분리하는 보조 실험</h2><table><tr><th>조건</th><th>프로그램 제공</th><th>동일 일정의 시간 차감</th></tr>''')
    for x in d['experiment_matrix']['diagnostic_2x2']:
        p.append(f'<tr><td>{esc(x["label"])}</td><td>{"있음" if x["programme"] else "없음"}</td><td>{"있음" if x["scheduled_time_deduction"] else "없음"}</td></tr>')
    p.append('''</table><p>시간 보전은 추가 자원이 들어가는 조건입니다. 이 비교는 교육 시간과 프로그램 묶음의 작동을 구분하는 진단이며 정책제언 조건이 아닙니다. 모든 민감도를 한 번에 실행하지 않고 단계적으로 동결합니다.</p>
<h2>10. 성과와 자율성을 어떻게 관찰하나</h2>
<p>주 지표 후보는 검증된 AI 워크플로 이용자 비율과 비참여 동료의 지속 재사용입니다. 정확한 완료량, 시간당 산출, 검토·재작업, 부분 정확도, 도구 사장·중단·수리, 의존도와 역할 변화도 함께 봅니다. 순수 Python 자동화와 세계 내 AI 도구 사용을 구분합니다.</p>
<p>공유→발견→획득→준비→시험→사용→지속의 각 단계와 원인을 기록합니다. 등록·수강·인증 신청·보고를 실제 채택으로 세지 않습니다. 협업0, 미사용, 중단과 개인 처리 유지도 유효한 결과입니다.</p>
<p>환경 시드101·202·303의 쌍 비교와 각 시드 내 LLM 반복3회가 후보입니다. 독립 단위는 사회 실행이며 직원·행동·기간을 표본 수로 부풀리지 않습니다. 기대 효과에 맞춰 좋은 시드나 결과만 고르지 않습니다.</p>
<h2>11. 구현 전 확인할 사항과 실행 순서</h2><ol>''')
    p += [f'<li>{esc(x)}</li>' for x in d['implementation_sequence']]
    p.append('''</ol><p>인지 최초1+추가최대1, AI 도구최대1을 분리하면 파일럿 N/I 한 쌍의 최대 호출은 14×(2+2×24)×3=<strong>2,100회</strong>입니다. 본실험 후보 한 쌍은114×50×3=17,100회입니다. 별도 능력 진단·재시도·추가 조건은 포함되지 않아 실행 동결 때 더해야 합니다. 이번 설계 작업의 시뮬레이션 API 호출은0회입니다.</p>
<p>이제 필요한 작업은 설계의 구현과 초기 상태의 작동 검사입니다. 실행 전 호출 예산과 주 지표를 확정해야 하며, 설계안에 적힌 후보 규모가 이미 승인·실행된 실험을 뜻하지 않습니다.</p>
<h2>12. 추적 파일</h2><ul>
<li><a href="v09_design_2026-10-12.json">설계 정본</a></li>
<li><a href="v09_initial_conditions_evidence_2026-10-12.json">출처·단위·기간·한계·다운로드 해시</a></li>
<li><a href="v09_initial_population_example_2026-10-12.json">12+2명 초기 상태 예시</a></li>
<li><a href="v08_experiment_plan_archive_2026-10-12.json">수정 전 v0.8 설계 원문</a></li>
</ul><p>실행 가능한 최신 모형은 여전히 v0.8입니다. v0.9의 실험 결과는 아직 없습니다.</p></main></html>''')
    output = R / 'v09_design_2026-10-12.html'
    output.write_text('\n'.join(p))
    print(output)


if __name__ == '__main__':
    main()
