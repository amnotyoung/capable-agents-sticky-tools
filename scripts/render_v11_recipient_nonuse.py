"""Render the bounded post-hoc recipient audit; no model calls."""
from pathlib import Path
from html import escape
import json
ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads((ROOT/p).read_text())
def main():
 a=read('research/v11_recipient_nonuse_2026-10-13.json');f=read('research/v11_recipient_nonuse_feasibility_2026-10-13.json');d=read('research/v11_recipient_nonuse_diagnosis_2026-10-13.json')
 esc=lambda x:escape(str(x),quote=True)
 out=['<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>v0.11 수신자 도구 비사용 분석</title><style>body{margin:0;background:#f5f7f8;color:#193541;font:16px/1.75 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif}main{max-width:1160px;margin:auto;padding:30px 24px}h1{font-size:29px}h2{font-size:23px;margin-top:35px}table{width:100%;border-collapse:collapse;background:white;margin:18px 0;font-size:14px}th,td{padding:9px;border-bottom:1px solid #dae3e7;text-align:left;vertical-align:top}th{background:#e0ecee}.note{padding:18px;background:#e8f1f2;border-left:4px solid #16797e}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}details{background:white;padding:15px;margin:15px 0}.scroll{overflow:auto}code{font-size:13px}a{color:#086a75}</style><main><h1>전달된 선배 도구를 왜 실행하지 않았나</h1><p class="note">'+esc(d['main_finding'])+'</p><p>2026-10-13 · 시드202의 수신자4명(도구2개), 수신 뒤14개 행위자–기간·42개 결정 관측 전체. 다른 두 시드에는 타인 실행 도구 수신자가 없었습니다. 새 LLM 호출0회이며 동결 모형·원실험 결과를 바꾸지 않았습니다.</p>']
 out.append('<h2>수신자별 분기점</h2><p>아래 기간은 사후기간입니다. 원본 로그의 세계기간2가 사후1기간입니다. 잔여 노력은 행동 이후에 남은 값이며, 처음부터 무상으로 추가 제공된 여유가 아닙니다.</p><div class="scroll"><table><tr><th>조건·수신자</th><th>첫 수신 / 남은 기간</th><th>실행환경</th><th>미사용 노력</th><th>도구 유형의 새 업무</th><th>실제 경로</th></tr>')
 for r in a['recipients']:
  name=r['arm']+'/'+r['actor'];facts=d['recipient_findings'][name]
  out.append(f'<tr><td>{esc(name)}</td><td>{r["first_receipt_post_period"]} / {r["remaining_periods_including_receipt"]}</td><td>{esc(facts["environment"])}</td><td>{r["summary"]["unused_effort"]}/{r["summary"]["initial_period_effort_total"]}</td><td>{len(r["new_matching_jobs_during_window"])}</td><td>{esc(facts["observed_path"])}</td></tr>')
 out.append('</table></div><p>모든 수신자의 수신 후 예정 교육·특강 의무 시간은0입니다. 실행 슬롯도 모든 결정에서3개 이상 남아 있었습니다. 실행 도구의 전체 코드가42/42관측에 보였고, 해당 관측의 맥락 잘림은0회였습니다.</p>')
 for section in d['categories']:
  out.append('<h2>'+esc(section['title'])+'</h2>')
  for p in section['paragraphs']:out.append('<p>'+esc(p)+'</p>')
  out.append('<p><strong>판정:</strong> '+esc(section['verdict'])+'</p>')
 out.append('<h2>코드 품질과 실행 규칙의 별도 검사</h2><p>각 수신자에게 실제 보였던 동일 업무 유형의 입력 전체를 사용했습니다. 사후 검사자는 원자료와 올바른 사전을 제공했습니다. 당시 미열람 자료도 포함되므로 실제 행동이나 즉시 실행 준비도를 뜻하지 않습니다. 수신자별17개 조합은 중복을 제외하면 도구–업무14개 조합입니다.</p><table><tr><th>수신자</th><th>정답 / 검사 업무</th><th>최초 관측 때 사전 보유</th><th>첫 수신 상태에서 준비 시도</th></tr>')
 for r in f['recipient_trials']:
  t=r['trial_totals'];g=r['prepare_at_first_receipt_guard']
  out.append(f'<tr><td>{r["arm"]}/{r["actor"]}</td><td>{t["correct_with_matching_reference"]}/{t["unique_visible_matching_jobs"]}</td><td>{t["reference_already_known_at_first_visibility"]}/{t["unique_visible_matching_jobs"]}</td><td>{esc("허용: 비용1" if g["accepted"] else g["error"])}</td></tr>')
 out.append('</table><p>참조 사전이 없었던1개 조합에서는 사전을 제외한 실행도 별도로 검사했습니다. 이는 입력 준비도와 프로그램의 계산 기능을 나누기 위한 진단입니다. 범위를 벗어난 다른 업무 유형이나 실제 행정 데이터의 일반 품질까지 보장하지 않습니다.</p>')
 w=f['feasibility_witness'];out.append(f'<p class="note">실제 응답1,796개를 정확히 재생해 I/org2-s1의 세계기간24 시작 상태를 복제했습니다. 이미 읽어둔 <code>{esc(w["job_id"])}</code>에 준비1 → 문맥 시험1 → 실행1을 적용하면 총3단위·3회 판단으로 정답을 내고1단위가 남습니다. 시험2/2통과, 실제 입력 계산도 정답입니다. 다만 이 업무는 기한이 지난 적체 건이며, 다른 행위자는 이 짧은 진단 동안 고정했습니다. 이는 규칙상 가능한 경로의 증거이지, 자율 에이전트의 새 선택·정시 처리 개선·정책 효과가 아닙니다.</p>')
 out.append('<h2>원본에서 찾을 수 있는 결정 경로</h2><p>아래 이유 문구는 에이전트가 출력한 짧은 공개 설명입니다. 행동 결과·정답 판정과 구분하며 내적 동기의 증거로 단정하지 않습니다. 콜 번호와 JSONL 행 번호는 원본 원장에서 확인할 수 있습니다.</p>')
 for r in a['recipients']:
  out.append(f'<details><summary>{r["arm"]}/{r["actor"]}: {len(r["decisions"])}개 결정</summary><p><code>{esc(r["ledger"])}</code></p><div class="scroll"><table><tr><th>세계기간 / 단계</th><th>콜 / 행 / 노력</th><th>행동과 실제 결과</th><th>공개 이유</th></tr>')
  for row in r['decisions']:
   actions='; '.join(x['operation']+' '+str(x['target']) for x in row['chosen_plan']['plan'])
   outcomes='; '.join(e['id']+': '+('허용' if e['accepted'] else e['reason']) for e in row['action_results'])
   out.append(f'<tr><td>{row["period"]} / {row["phase"]}</td><td>{row["call"]} / {row["ledger_line"]} / {row["resources"]["effort"]}</td><td>{esc(actions)}<br>{esc(outcomes)}</td><td>{esc(row["chosen_plan"]["brief_reason"])}</td></tr>')
  out.append('</table></div></details>')
 out.append('<h2>해석 범위와 후속 진단 우선순위</h2>')
 for p in d['limits']+d['design_implications']:out.append('<p>'+esc(p)+'</p>')
 out.append('<p>정본: <a href="v11_recipient_nonuse_2026-10-13.json">전체 수신자 원장</a> · <a href="v11_recipient_nonuse_feasibility_2026-10-13.json">복제·코드 실행 검사</a> · <a href="v11_recipient_nonuse_diagnosis_2026-10-13.json">판정·근거 기록</a></p></main></html>')
 (ROOT/'research/v11_recipient_nonuse_analysis_2026-10-13.html').write_text('\n'.join(out))
 print('research/v11_recipient_nonuse_analysis_2026-10-13.html')
if __name__=='__main__':main()
