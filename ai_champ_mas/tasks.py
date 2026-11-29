"""Synthetic task fixtures, not real citizen records or legal policy."""

import hashlib
import random


def seeded(seed, *parts):
    key = ":".join(map(str, (seed, *parts))).encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest(), "big"))


def make_task(seed, round_no, owner):
    rng = seeded(seed, round_no, owner)
    task_id = f"task-{round_no:03}-{owner}"
    if round_no % 2 == 0:
        rules = ("가상의 민원 분류 규칙: emergency=true이면 다른 내용보다 우선하여 urgent. "
                 "그 외 text에 '도로'가 있으면 roads, '허가'가 있으면 permits, "
                 "둘 다 있으면 roads 우선, 나머지는 general. 모든 id를 분류하라.")
        choices = ["도로 파손", "영업 허가 문의", "일반 안내", "도로 점용 허가"]
        records = [{"id": f"c{i}", "text": rng.choice(choices),
                    "emergency": rng.random() < .25} for i in range(6)]
        truth = {r["id"]: ("urgent" if r["emergency"] else "roads" if "도로" in r["text"]
                           else "permits" if "허가" in r["text"] else "general") for r in records}
        kind = "case_triage"
    else:
        rules = ("가상의 업무 집계: status=confirmed인 행만 포함해 팀별 minutes 합계를 구하라. "
                 "취소(cancelled) 행은 제외. id는 A, B, C이며 합계 0도 출력. 정수 문자열로 응답.")
        records = [{"id": f"r{i}", "team": rng.choice(["A", "B", "C"]),
                    "minutes": rng.randint(1, 40),
                    "status": rng.choice(["confirmed", "confirmed", "cancelled"])}
                   for i in range(9)]
        truth = {team: str(sum(r["minutes"] for r in records
                             if r["team"] == team and r["status"] == "confirmed"))
                 for team in ["A", "B", "C"]}
        kind = "table_summary"
    return {"id": task_id, "owner": owner, "created_round": round_no,
            "deadline": round_no + 2, "status": "open", "kind": kind,
            "rules": rules, "records": records, "truth": truth}


def public_task(task):
    return {k: v for k, v in task.items() if k != "truth"}


def correct(task, answers):
    if len({a["id"] for a in answers}) != len(answers):
        return False
    return {a["id"]: a["value"] for a in answers} == task["truth"]
