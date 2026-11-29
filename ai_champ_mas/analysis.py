"""Descriptive, event-grounded measures. No human-policy causal claims."""

from collections import Counter


def summarize(world):
    start = world.post_start if world.post_start is not None else 0
    events = [e for e in world.events if e["round"] >= start]
    results = [e for e in events if e["kind"] == "task_result"]
    ai = [e for e in results if e["method"] == "use_ai"]
    verified = [e for e in ai if e["correct"]]
    actions = [e for e in events if e["kind"] == "action_result"]
    staff = sum(a["role"] == "staff" for a in world.agents.values())
    event_index = {e["id"]: e for e in world.events}
    education_contacts = [e for e in world.events if e["kind"] == "event_contact_received"
                          and e["contact_context"] in ["training", "alumni_lecture"]]
    education_exchanges = []
    for message in events:
        if message["kind"] != "message_sent":
            continue
        exposure = next((e for e in education_contacts if e["actor"] == message["actor"]
                         and e["contact"] == message["target"] and e["id"] < message["id"]), None)
        if not exposure:
            continue
        receipt = next((e for e in events if e["kind"] == "message_received"
                        and e["source_event"] == message["id"]), None)
        uses = [e["id"] for e in verified if receipt and e["actor"] == message["target"]
                and e["id"] > receipt["id"] and set(e["artifact_ids"]) & set(message["artifact_ids"])]
        education_exchanges.append({"sender": message["actor"], "recipient": message["target"],
            "training_contact_event": exposure["id"], "was_new_contact": not exposure["already_known"],
            "message_event": message["id"], "message_received_event": receipt["id"] if receipt else None,
            "artifact_ids": message["artifact_ids"], "subsequent_verified_reuse_events": uses})
    coached = []
    for use in verified:
        support = event_index.get(use["support_event_id"])
        if not support:
            continue
        student, mentor = use["actor"], support["sender"]
        coaching = event_index[support["source_event"]]
        requests = [e for e in world.events if e["kind"] == "message_received"
                    and e["message_kind"] == "ask_help" and e["sender"] == student
                    and e["actor"] == mentor and e["id"] < coaching["id"]]
        independent = next((e for e in verified if e["actor"] == student
                            and e["round"] > use["round"] and e["support_event_id"] is None), None)
        onward = next((e for e in events if independent and e["kind"] == "message_sent"
                       and e["message_kind"] == "coach" and e["actor"] == student
                       and e["target"] != mentor and e["round"] > independent["round"]), None)
        coached.append({"student": student, "mentor": mentor,
            "same_organization": world.agents[student]["org"] == world.agents[mentor]["org"],
            "mentor_had_training": any(e["kind"] == "training_received" and e["actor"] == mentor
                                       and e["id"] < coaching["id"] for e in world.events),
            "assistance_kind": support["message_kind"],
            "mentor_was_certified": any(e["kind"] in ["certificate_earned", "prior_certification_recorded"] and e["actor"] == mentor
                                        and e["id"] < coaching["id"] for e in world.events),
            "request_event": requests[-1]["source_event"] if requests else None,
            "request_received_event": requests[-1]["id"] if requests else None,
            "coaching_received_event": support["id"], "assisted_verified_use_event": use["id"],
            "later_use_without_cited_coaching_event": independent["id"] if independent else None,
            "onward_coaching_event": onward["id"] if onward else None})
    alumni_paths = []
    for receipt in events:
        if receipt["kind"] != "message_received" or receipt["message_kind"] != "guest_lecture":
            continue
        alumni_paths.append({"lecturer": receipt["sender"], "participant": receipt["actor"],
            "lecturer_certification_year": world.agents[receipt["sender"]]["prior_certification_year"],
            "course_year": world.config["course_year"], "lecture_received_event": receipt["id"],
            "verified_use_citing_lecture": [e["id"] for e in verified if e["support_event_id"] == receipt["id"]],
            "followup_messages_to_lecturer": [e["id"] for e in events if e["kind"] == "message_sent"
                and e["actor"] == receipt["actor"] and e["target"] == receipt["sender"] and e["id"] > receipt["id"]],
            "later_coaching_inside_organization": [e["id"] for e in events if e["kind"] == "message_sent"
                and e["message_kind"] == "coach" and e["actor"] == receipt["actor"] and e["id"] > receipt["id"]
                and world.agents[e["target"]]["org"] == world.agents[receipt["actor"]]["org"]]})
    requests = Counter(e["target"] for e in events if e["kind"] == "message_sent" and e["message_kind"] == "ask_help")
    rounds_by_actor = {}
    for e in verified:
        rounds_by_actor.setdefault(e["actor"], set()).add(e["round"])
    reused = [(e, world.artifacts[k]) for e in verified for k in e["artifact_ids"]
              if world.artifacts[k]["owner"] != e["actor"]]
    cross_org = [e for e, a in reused if a["org"] != world.agents[e["actor"]]["org"]]
    depths = {}
    for key, artifact in world.artifacts.items():
        depths[key] = 1 + max((depths[p] for p in artifact["parents"]), default=0)
    trajectory = [row for row in world.trajectory if row["round"] >= start]
    return {
        "interpretation": "Engineering/descriptive measures; not a preregistered primary outcome or evidence about real officials.",
        "measurement_window": "post_branch" if world.post_start is not None else "all",
        "staff_denominator": staff,
        "ai_service_calls": len(ai),
        "verified_ai_tasks": len(verified),
        "ai_task_failures": len(ai) - len(verified),
        "unique_verified_ai_users": len(rounds_by_actor),
        "users_verified_in_at_least_two_rounds": sum(len(r) >= 2 for r in rounds_by_actor.values()),
        "completed_tasks": sum(e["correct"] for e in results),
        "direct_completed_tasks": sum(e["correct"] and e["method"] == "work" for e in results),
        "action_attempts": len(actions),
        "rejected_actions": sum(not e["accepted"] for e in actions),
        "effort_units": sum(e["effort"] for e in actions),
        "training_attendances": sum(e["kind"] == "training_attended" for e in events),
        "training_new_contact_pairs": len({tuple(sorted([e["actor"], e["contact"]])) for e in education_contacts
                                          if e["round"] >= start and not e["already_known"]}),
        "education_exchange_paths": education_exchanges,
        "initial_certified_staff": len(world.alumni),
        "guest_lectures_offered": sum(e["kind"] == "guest_lecture_offered" for e in events),
        "guest_lectures_admitted": sum(e["kind"] == "guest_lecture_admission" and e["admitted"] for e in events),
        "alumni_lecture_paths": alumni_paths,
        "certification_requests": sum(e["kind"] == "certification_requested" for e in events),
        "certifications": None,
        "certification_note": "Official project assessment and certificate awards are not implemented; pending requests are not certificates.",
        "hackathon_admissions": sum(e["kind"] == "hackathon_admission" and e["admitted"] for e in events),
        "artifacts_created": sum(e["kind"] == "artifact_created" for e in events),
        "max_artifact_lineage_depth_end": max(depths.values(), default=0),
        "verified_reuses_of_others_artifacts": len(reused),
        "verified_cross_organization_reuses": len(cross_org),
        "first_cross_organization_reuse_round": min((e["round"] for e in cross_org), default=None),
        "largest_help_recipient_share": max(requests.values()) / sum(requests.values()) if requests else None,
        "help_requests_by_recipient": dict(requests),
        "peer_paths": coached,
        "peer_path_caveat": "Explicit event citations establish exposure sequences, not causality. No cited coaching does not prove absence of other assistance. Event attendance alone is not joint production.",
        "trajectory": trajectory,
        "final_backlog": trajectory[-1]["open_tasks"] if trajectory else None,
        "final_abandoned_tasks": trajectory[-1]["abandoned_tasks"] if trajectory else None,
    }


def compare(summaries):
    keys = ["verified_ai_tasks", "unique_verified_ai_users", "completed_tasks", "final_backlog",
            "effort_units", "verified_reuses_of_others_artifacts", "verified_cross_organization_reuses"]
    return {"label": "single matched-pair descriptive I-minus-N; no inference or policy recommendation",
            "differences": {key: summaries["I"][key] - summaries["N"][key] for key in keys}}
