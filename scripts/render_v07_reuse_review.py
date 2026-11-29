"""Render the recorded design audit without running agents or changing the model."""
from html import escape
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
a=json.loads((ROOT/'research/v07_reuse_cost_benefit_audit_2026-10-12.json').read_text())
r=json.loads((ROOT/'research/v07_reuse_cost_benefit_review_2026-10-12.json').read_text())
e=lambda x:escape(str(x),quote=True)
parts=['''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>v0.7 공동 개선·재사용 비용과 편익 점검</title><style>body{font:16px/1.65 -apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif;color:#18313a;background:#f4f6f7;margin:0}main{max-width:1000px;margin:auto;padding:36px 24px}h1{font-size:30px}h2{font-size:22px;margin-top:38px}h3{font-size:18px}table{border-collapse:collapse;background:white;width:100%;font-size:14px}th,td{padding:10px;border-bottom:1px solid #d8e1e5;text-align:right}th:first-child,td:first-child{text-align:left}th{background:#e4eef1}.scroll{overflow:auto}.lead{background:#e1eef2;padding:20px;border-left:4px solid #217380}.limit{color:#576970;font-size:14px}section{background:white;padding:16px 22px;margin:16px 0;border-radius:8px}code{font-size:13px}a{color:#176774}pre{white-space:pre-wrap;font-size:12px}details{padding:12px;background:white;margin:12px 0}</style><main><p>AI-Champ-MAS · 설계 점검 · 2026-10-12</p><h1>반복 업무의 공동 개선과 도구 재사용</h1>''']
parts+=[f'<p class="lead">{e(r["overall_judgment"])}</p>',f'<p>{e(r["scope"])}</p>']
parts.append('<h2>반복 사용 비용은 어떻게 계산되는가</h2><p>아래는 같은 정답률·자료 이해·호환성을 가정한 모형의 시간 단위입니다. 현실의 노동시간이나 정책 효과가 아닙니다. 열람1은 각 업무에서, 작성2·검색1·가져오기1은 처음에 발생합니다. 시험을 양쪽에 한 번씩 추가하면 각 경로에1이 더해집니다. 가져오기의 다음 기간 도착과 오류·지원 비용은 표에 넣지 않았습니다.</p><div class="scroll"><table><tr><th>반복 업무</th><th>직접 처리</th><th>새로 작성 후 사용</th><th>보이는 도구 가져와 사용</th><th>검색 후 가져와 사용</th></tr>')
for row in a['cost_frontier']['individual_routes']:
 parts.append('<tr>'+''.join(f'<td>{row[k]}</td>' for k in ['repeated_jobs','direct','build_then_run','retrieve_visible_then_run','search_retrieve_then_run'])+'</tr>')
parts.append('</table></div><p>예컨대 업무4건은 직접16, 새 코드 작성 후 사용10, 이미 보이는 도구를 가져와 사용9, 검색을 거치면10입니다. 재사용 이득은 존재하지만, 독자 작성 대비 초기 절감이 작고 검색·전달 지연이 이를 상쇄할 수 있습니다. 어느 경로도 항상 우월하도록 만들 필요는 없습니다.</p>')
parts.append('<h2>실제 실행에서 재사용 기회가 있었는가</h2><p>아래 노출 수는 최초·추가 판단의 관측을 합한 것입니다. 사람 수나 독립 표본 수가 아니며, 해당 도구가 그 업무에 적합했다는 뜻도 아닙니다. 강의·메시지의 방법 설명, service 항목에 노출된 비공개 도구 ID는 별도입니다.</p><div class="scroll"><table><tr><th>조건</th><th>기관 내부 공개</th><th>public/program 공개</th><th>타인 도구 목록·획득 코드 노출</th><th>타기관 도구 노출</th><th>검증된 타인 도구 사용</th></tr>')
for row in a['trace_audit']:
 x=row['observation_exposure'];sc=row['publication_scopes']
 parts.append(f'<tr><td>{row["seed"]} {row["arm"]}</td><td>{sc.get("organization",0)}</td><td>{sc.get("public",0)+sc.get("program",0)}</td><td>{x["with_other_author_tool_in_catalogue_or_acquired_list"]}/{x["decision_observations"]}</td><td>{x["with_other_org_tool_in_catalogue_or_acquired_list"]}</td><td>{row["verified_other_author_uses"]}</td></tr>')
parts.append('</table></div><p>특히202 I의 코드11개는 전부 private입니다. 공개하지 않은 행동도 연구 결과지만, 그 뒤의 재사용0을 이용자들이 공유 도구를 검토하고 거절한 것으로 해석할 수는 없습니다.</p>')
parts.append('<h2>점검 결과와 적용 범위</h2>')
for f in r['findings']:
 parts.append(f'<section><h3>{f["id"]}. {e(f["title"])}</h3><p><strong>{e(f["assessment"])}</strong></p><p>{e(f["basis"])}</p><p class="limit">{e(f["limit"])}</p><p class="limit">근거: '+', '.join(f'<code>{e(x)}</code>' for x in f['source'])+'</p></section>')
parts.append('<h2>협업을 강제하지 않는 보완 순서</h2><ol>'+''.join(f'<li>{e(x)}</li>' for x in r['recommended_order_without_forcing_collaboration'])+'</ol><p>이 문서는 보완 후보를 제시한 점검 결과입니다. 현재 동결한 모형의 가격·권한·행동 메뉴·프롬프트는 바뀌지 않았습니다. 협업을 늘렸는지는 점검의 통과 기준이 아닙니다.</p>')
parts.append('<h2>기능 검사 6개 묶음</h2><p>정해진 행동으로 기능과 비용을 확인했으며, LLM 에이전트가 그런 행동을 선택했다고 주장하지 않습니다.</p>')
for k,v in a['mechanism_probes'].items():parts.append(f'<details><summary>{e(k)}</summary><pre>{e(json.dumps(v,ensure_ascii=False,indent=2))}</pre></details>')
parts.append('<p class="limit">동결 코드7f841a1 · 검토 기준 커밋cda87a2 · 추가 모델 호출0 · 실행 증거와 가정·추정을 구분함.</p></main></html>')
path=ROOT/'research/v07_reuse_cost_benefit_review_2026-10-12.html';path.write_text('\n'.join(parts));print(path)
