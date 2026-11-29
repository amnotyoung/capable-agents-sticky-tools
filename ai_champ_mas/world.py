"""Deterministic institutions, scheduling and measurement; choices come from the LLM."""

from copy import deepcopy
from pathlib import Path

from .schema import DECISION, TASK_OUTPUT, validate
from .tasks import make_task, public_task, correct, seeded

ROOT = Path(__file__).resolve().parent.parent
AGENT_PROMPT = (ROOT / "prompts/runtime_agent.txt").read_text()
TOOL_PROMPT = (ROOT / "prompts/ai_tool.txt").read_text()
TRAINING = [(ROOT / f"prompts/training_v2_{part}.txt").read_text()
            for part in ["technical", "project"]]

COST = {"wait": 0, "retrieve": 1, "publish": 1, "ask_help": 1, "abandon": 1,
        "work": 2, "use_ai": 2, "create_artifact": 2, "coach": 2, "review": 2,
        "attend_training": 2, "give_guest_lecture": 2, "request_certification": 1, "join_hackathon": 2}
CATALOGUE = {
    "work": "Submit answers for one of your open task_id values; no separate AI service call.",
    "use_ai": "Select own open task_id. Optional one accessible artifact_id supplies reusable instructions; otherwise content supplies instructions. Optional support_event_id cites a delivered coach message. AI capacity is limited; no success is guaranteed.",
    "create_artifact": "content is reusable workflow instructions. artifact_ids are accessible parents (zero or more). Creates a private version; does not certify quality.",
    "publish": "Select one owned artifact_id; scope=organization or shared if repository available. Publication is not approval or proof of validity.",
    "retrieve": "Select one artifact_id in your catalogue to receive its content next round.",
    "ask_help": "target_id is a permitted colleague; content is the question. Optional accessible artifact_ids are shared with the message next round.",
    "coach": "target_id is a permitted colleague; content is advice. Optional accessible artifact_ids are shared next round. Advice need not be followed.",
    "review": "Organization manager: select one accessible artifact_id, review_result=approve/reject, and content explaining the decision. Approval does not override task checks.",
    "attend_training": "Eligible staff may attend the scheduled course session. Content and, when cohort introductions are offered, contacts of co-attendees arrive next round. Attendance takes work time; missed sessions remain missed. Knowing a contact does not imply collaboration or expertise.",
    "request_certification": "Submit an assessment request after attending the prototype's scheduled sessions. This records a pending request only: project evaluation and official certification are not implemented. No certificate or capability bonus is granted.",
    "give_guest_lecture": "A previously certified staff member may spend this round giving a guest lecture to target_id course cohort. Put the concrete lesson in content and optionally attach accessible artifact_ids. Limited guest slots per cohort. The lesson reaches actual attendees next round. If course introductions are enabled, both sides gain contacts; later help and cooperation remain optional.",
    "join_hackathon": "Apply to this round's event, optionally bringing accessible artifact_ids. Limited seats; accepted participants exchange contacts/artifacts next round. No artifact is created automatically.",
    "abandon": "Close one own open task_id as abandoned, not successfully completed.",
    "wait": "Take no main action this round.",
}


class Rejected(ValueError):
    pass


class World:
    def __init__(self, config):
        self.config = deepcopy(config)
        self.round = -1
        self.post_start = None
        self.components = []
        self.agents, self.tasks, self.artifacts = {}, {}, {}
        self.events, self.pending = [], []
        self.trajectory = []
        for org in range(config["organizations"]):
            organization = f"org{org}"
            for i in range(config["staff_per_organization"]):
                self.add_agent(f"{organization}-s{i}", organization, "staff")
            self.add_agent(f"{organization}-m", organization, "manager")
        for agent in self.agents.values():
            agent["contacts"] = sorted(other["id"] for other in self.agents.values()
                                       if other["id"] != agent["id"] and (
                                           other["org"] == agent["org"]
                                           or (other["id"].endswith("-s0") and agent["id"].endswith("-s0"))
                                           or (other["role"] == agent["role"] == "manager")))
        # Earlier cohorts exist before the N/I branch; they remain ordinary employees.
        self.alumni = []
        for org in range(config["organizations"]):
            staff = [a["id"] for a in self.agents.values() if a["org"] == f"org{org}" and a["role"] == "staff"]
            self.alumni.extend(seeded(config["seed"], "alumni", org).sample(staff, config["prior_champions_per_organization"]))
        for identifier in self.alumni:
            self.agents[identifier]["certified"] = True
            self.agents[identifier]["prior_certification_year"] = config["prior_certification_year"]
            self.emit("prior_certification_recorded", identifier, year=config["prior_certification_year"],
                      source="declared_initial_condition_not_an_observed_person")
        self.nominees = [seeded(config["seed"], "nomination", org).choice(
            [a["id"] for a in self.agents.values() if a["org"] == f"org{org}" and a["role"] == "staff"
             and a["id"] not in self.alumni])
            for org in range(config["organizations"])]
        self.training_cohorts = {identifier: f"course-{config['course_year']}-{index % config['training_cohort_count']}"
                                 for index, identifier in enumerate(self.nominees)}

    def add_agent(self, identifier, org, role):
        self.agents[identifier] = {"id": identifier, "org": org, "role": role,
                                   "contacts": [], "known_artifacts": [], "trained_round": None,
                                   "training_sessions_received": [], "certification_requested": False,
                                   "prior_certification_year": None,
                                   "certified": False, "messages": [], "notes": [], "effort": 0}

    def emit(self, kind, actor=None, **data):
        event = {"id": f"e{len(self.events):06}", "round": self.round,
                 "kind": kind, "actor": actor, **data}
        self.events.append(event)
        return event

    def snapshot(self):
        return deepcopy(self.__dict__)

    def branch(self, intervention):
        world = deepcopy(self)
        world.post_start = self.round + 1
        world.components = list(self.config["components"]) if intervention else []
        return world

    def active(self):
        return self.post_start is not None and 0 <= self.round - self.post_start < self.config["active_rounds"]

    def feature(self, name):
        # Assessment requests may follow instruction; repository access also persists.
        return name in self.components and (name in ["repository", "certification"] or self.active())

    def training_session(self):
        if not self.feature("training"):
            return None
        relative_round = self.round - self.post_start
        schedule = self.config["training_session_rounds"]
        return schedule.index(relative_round) if relative_round in schedule else None

    def begin_round(self):
        self.round += 1
        due = [p for p in self.pending if p["due"] <= self.round]
        self.pending = [p for p in self.pending if p["due"] > self.round]
        for delivery in due:
            agent = self.agents[delivery["recipient"]]
            if delivery["type"] == "training":
                if agent["trained_round"] is None:
                    agent["trained_round"] = self.round
                agent["training_sessions_received"].append(delivery["session"])
                self.emit("training_received", agent["id"], source_event=delivery["source_event"],
                          session=delivery["session"], cohort=delivery["cohort"], packet_version="v2")
            elif delivery["type"] == "contact":
                already_known = delivery["contact"] in agent["contacts"]
                agent["contacts"] = sorted(set(agent["contacts"] + [delivery["contact"]]))
                agent["known_artifacts"] = sorted(set(agent["known_artifacts"] + delivery["artifacts"]))
                self.emit("event_contact_received", agent["id"], contact=delivery["contact"],
                          source_event=delivery["source_event"], artifact_ids=delivery["artifacts"],
                          contact_context=delivery["context"], already_known=already_known)
            elif delivery["type"] == "artifact":
                agent["known_artifacts"] = sorted(set(agent["known_artifacts"] + delivery["artifacts"]))
                self.emit("artifact_received", agent["id"], artifact_ids=delivery["artifacts"],
                          source_event=delivery["source_event"])
            else:
                event = self.emit("message_received", agent["id"], sender=delivery["sender"],
                                  text=delivery["text"], message_kind=delivery["message_kind"],
                                  source_event=delivery["source_event"], artifact_ids=delivery["artifacts"])
                agent["messages"].append(event)
                agent["known_artifacts"] = sorted(set(agent["known_artifacts"] + delivery["artifacts"]))
        for agent in self.agents.values():
            agent["effort"] = self.config["effort_per_round"]
            if agent["role"] == "staff":
                task = make_task(self.config["seed"], self.round, agent["id"])
                self.tasks[task["id"]] = task
                self.emit("task_arrived", agent["id"], task_id=task["id"], deadline=task["deadline"])
        self.ai_slots = {f"org{o}": self.config["base_ai_slots_per_org"] + (
            self.config["lab_extra_slots_per_org"] if self.feature("lab") else 0)
            for o in range(self.config["organizations"])}
        self.training_slots = self.config["training_slots_per_round"]
        self.training_attendees = []
        self.guest_lecturers = []
        self.event_applicants = []

    def catalogue(self, agent):
        return [a for a in self.artifacts.values() if a["id"] in agent["known_artifacts"]
                or a["owner"] == agent["id"]
                or (a["scope"] == "organization" and a["org"] == agent["org"])
                or (a["scope"] == "shared" and self.feature("repository"))]

    def available(self, agent):
        names = ["wait", "create_artifact", "publish", "retrieve", "ask_help", "coach"]
        if agent["role"] == "staff":
            names += ["work", "use_ai", "abandon"]
            if self.training_session() is not None and agent["id"] in self.nominees:
                names += ["attend_training"]
            if self.training_session() is not None and self.feature("alumni_lectures") and agent["id"] in self.alumni:
                names += ["give_guest_lecture"]
            if (self.feature("certification") and not agent["certification_requested"]
                    and len(agent["training_sessions_received"]) == len(TRAINING)):
                names += ["request_certification"]
            if self.feature("hackathon") and self.round - self.post_start == self.config["hackathon_round"]:
                names += ["join_hackathon"]
        else:
            names += ["review"]
        return {name: {"cost": COST[name], "instructions": CATALOGUE[name]} for name in names}

    def observe(self, identifier):
        agent = self.agents[identifier]
        catalogue = self.catalogue(agent)[-20:]
        known = [self.artifacts[k] for k in agent["known_artifacts"]][-6:]
        contacts = [{k: self.agents[c][k] for k in ["id", "org", "role", "certified", "prior_certification_year"]}
                    for c in agent["contacts"]]
        return {
            "round": self.round,
            "profile": {k: agent[k] for k in ["id", "org", "role", "certified", "trained_round",
                                                "prior_certification_year", "training_sessions_received", "certification_requested"]},
            "prior_experience": "You hold a prior-year AI Champion certificate. You still have your regular duties; the credential does not guarantee correctness or require you to teach." if identifier in self.alumni else None,
            "available_actions": self.available(agent),
            "resources": {"effort": agent["effort"], "message_cost": 1,
                          "ai_slots_in_organization": self.ai_slots.get(agent["org"], 0),
                          "shared_repository": self.feature("repository"),
                          "training_slots": self.training_slots if "attend_training" in self.available(agent) else 0},
            "contacts": contacts,
            "open_tasks": [public_task(t) for t in self.tasks.values()
                           if t["owner"] == identifier and t["status"] == "open"][:3],
            "task_backlog_count": sum(t["owner"] == identifier and t["status"] == "open" for t in self.tasks.values()),
            "artifact_catalogue": [{k: a[k] for k in ["id", "owner", "org", "scope", "parents", "reviews"]} for a in catalogue],
            "accessible_artifacts": deepcopy(known),
            "training_course": {"cohort": self.training_cohorts[identifier],
                                "session_this_round": self.training_session(),
                                "scheduled_rounds": [self.post_start + r for r in self.config["training_session_rounds"]],
                                "cohort_introductions": self.feature("training_network"),
                                "scope": "two abstract sessions; not completion of the real 160-hour course"}
                               if self.post_start is not None and "training" in self.components
                               and identifier in self.training_cohorts else None,
            "guest_lecture_opportunities": [{"cohort": cohort, "session": self.training_session(),
                "guest_slots": self.config["guest_slots_per_cohort"],
                "eligible_participant_count": sum(c == cohort for c in self.training_cohorts.values())}
                for cohort in sorted(set(self.training_cohorts.values()))]
                if "give_guest_lecture" in self.available(agent) else [],
            "training_packet": "\n\n".join(TRAINING[i] for i in sorted(agent["training_sessions_received"])) or None,
            "messages": deepcopy(agent["messages"][-6:]),
            "recent_outcomes": [deepcopy(e) for e in self.events if e["actor"] == identifier and e["kind"] in (
                "action_result", "task_result", "artifact_created", "artifact_received", "certification_requested",
                "training_received", "event_contact_received", "guest_lecture_admission")][-6:],
            "self_notes_not_verified": deepcopy(agent["notes"][-3:]),
        }

    def require(self, condition, reason):
        if not condition:
            raise Rejected(reason)

    def check(self, identifier, decision, observation):
        validate(decision, DECISION)
        action = decision["action"]
        self.require(action in observation["available_actions"], "action unavailable")
        self.require(COST[action] + len(decision["messages"]) <= observation["resources"]["effort"], "effort exceeded")
        contacts = {c["id"] for c in observation["contacts"]}
        self.require(all(m["recipient_id"] in contacts for m in decision["messages"]), "message recipient not permitted")
        known = {a["id"] for a in observation["accessible_artifacts"]}
        public = {a["id"] for a in observation["artifact_catalogue"]}
        ids = decision["artifact_ids"]
        self.require(len(set(ids)) == len(ids), "duplicate artifact IDs")
        self.require(all(k in (public if action == "retrieve" else known) for k in ids), "artifact not visible in this observation")
        if action in ["use_ai", "publish", "retrieve", "review"]:
            self.require(len(ids) <= 1 if action == "use_ai" else len(ids) == 1, "wrong number of artifacts")
        if action in ["work", "use_ai", "abandon"]:
            self.require(decision["task_id"] in {t["id"] for t in observation["open_tasks"]}, "task not assigned/open in this observation")
        if action in ["ask_help", "coach"]:
            self.require(decision["target_id"] in contacts, "target not permitted")
        if action in ["ask_help", "coach", "create_artifact", "review", "give_guest_lecture"]:
            self.require(bool(decision["content"].strip()), "content required")
        if action == "give_guest_lecture":
            self.require(decision["target_id"] in {c["cohort"] for c in observation["guest_lecture_opportunities"]},
                         "course cohort not available")
        if decision["support_event_id"] is not None:
            self.require(action == "use_ai" and any(e["id"] == decision["support_event_id"]
                         and e["message_kind"] in ["coach", "guest_lecture"] for e in observation["messages"]),
                         "support must cite delivered coaching or lecture")
        if action == "review":
            self.require(decision["review_result"] in ["approve", "reject"], "review decision required")
        if action == "publish":
            self.require(self.artifacts[ids[0]]["owner"] == identifier, "only owner can publish")
            self.require(decision["scope"] in ["organization", "shared"], "publication scope required")
            self.require(decision["scope"] != "shared" or self.feature("repository"), "shared repository unavailable")

    def send(self, actor, target, text, kind, artifacts):
        event = self.emit("message_sent", actor, target=target, text=text,
                          message_kind=kind, artifact_ids=artifacts)
        self.pending.append({"type": "message", "due": self.round + 1, "recipient": target,
                             "sender": actor, "text": text, "message_kind": kind,
                             "artifacts": artifacts, "source_event": event["id"]})

    def resolve(self, identifier, decision, observation, client, arm):
        action = decision.get("action")
        try:
            self.check(identifier, decision, observation)
        except (Rejected, ValueError) as error:
            self.emit("action_result", identifier, action=action, accepted=False, reason=str(error), effort=0)
            return
        agent = self.agents[identifier]
        # A valid attempt consumes time even if a shared slot or eligibility check fails.
        charge = COST[action] + len(decision["messages"])
        agent["effort"] -= charge
        ids, content = decision["artifact_ids"], decision["content"]
        accepted, reason = True, "recorded"
        try:
            if action in ["work", "use_ai"]:
                task = self.tasks[decision["task_id"]]
                answers = decision["answers"]
                if action == "use_ai":
                    self.require(self.ai_slots[agent["org"]] > 0, "organization AI capacity exhausted")
                    self.ai_slots[agent["org"]] -= 1
                    instructions = self.artifacts[ids[0]]["content"] if ids else content
                    result = client.complete(TOOL_PROMPT, {"task": public_task(task), "workflow_instructions": instructions},
                                             TASK_OUTPUT, {"arm": arm, "round": self.round,
                                                           "actor": identifier, "kind": "ai_service"})
                    answers = result["answers"]
                    self.emit("ai_service_used", identifier, task_id=task["id"], artifact_ids=ids)
                passed = correct(task, answers)
                if passed:
                    task["status"] = "completed"
                self.emit("task_result", identifier, task_id=task["id"], method=action,
                          correct=passed, answers=answers, artifact_ids=ids,
                          support_event_id=decision["support_event_id"],
                          task_kind=task["kind"], on_time=self.round <= task["deadline"])
            elif action == "abandon":
                self.tasks[decision["task_id"]]["status"] = "abandoned"
                self.emit("task_abandoned", identifier, task_id=decision["task_id"])
            elif action == "create_artifact":
                key = f"artifact-{len(self.artifacts):04}"
                self.artifacts[key] = {"id": key, "owner": identifier, "org": agent["org"],
                                       "content": content, "parents": ids, "scope": "private", "reviews": [],
                                       "created_round": self.round}
                agent["known_artifacts"].append(key)
                self.emit("artifact_created", identifier, artifact_id=key, parents=ids)
            elif action == "publish":
                self.artifacts[ids[0]]["scope"] = decision["scope"]
                self.emit("artifact_published", identifier, artifact_id=ids[0], scope=decision["scope"])
            elif action == "retrieve":
                event = self.emit("artifact_requested", identifier, artifact_ids=ids)
                self.pending.append({"type": "artifact", "due": self.round + 1, "recipient": identifier,
                                     "artifacts": ids, "source_event": event["id"]})
            elif action in ["ask_help", "coach"]:
                self.send(identifier, decision["target_id"], content, action, ids)
            elif action == "review":
                event = self.emit("artifact_reviewed", identifier, artifact_id=ids[0],
                                  result=decision["review_result"], comment=content)
                self.artifacts[ids[0]]["reviews"].append({"event_id": event["id"],
                    "reviewer": identifier, "result": decision["review_result"], "comment": content[:600]})
            elif action == "attend_training":
                self.require(self.training_slots > 0, "training capacity exhausted")
                self.training_slots -= 1
                session, cohort = self.training_session(), self.training_cohorts[identifier]
                event = self.emit("training_attended", identifier, session=session, cohort=cohort)
                self.training_attendees.append({"actor": identifier, "cohort": cohort, "event": event["id"]})
                self.pending.append({"type": "training", "due": self.round + 1,
                                     "recipient": identifier, "source_event": event["id"],
                                     "session": session, "cohort": cohort})
            elif action == "request_certification":
                agent["certification_requested"] = True
                self.emit("certification_requested", identifier, status="pending_assessment_not_implemented")
            elif action == "give_guest_lecture":
                event = self.emit("guest_lecture_offered", identifier, cohort=decision["target_id"],
                                  content=content, artifact_ids=ids)
                self.guest_lecturers.append({"actor": identifier, "cohort": decision["target_id"],
                                            "content": content, "artifacts": ids, "event": event["id"]})
            elif action == "join_hackathon":
                self.event_applicants.append({"actor": identifier, "artifacts": ids})
                self.emit("hackathon_applied", identifier)
        except Rejected as error:
            accepted, reason = False, str(error)
        event = self.emit("action_result", identifier, action=action, accepted=accepted, reason=reason, effort=charge)
        agent["notes"].append({"source_event": event["id"], "text": decision["memory_note"]})
        for message in decision["messages"]:
            self.send(identifier, message["recipient_id"], message["text"], "message", [])

    def end_round(self):
        if self.feature("training_network"):
            for attendee in self.training_attendees:
                for other in self.training_attendees:
                    if attendee["actor"] != other["actor"] and attendee["cohort"] == other["cohort"]:
                        event = self.emit("training_coattendance", attendee["actor"], peer=other["actor"],
                                          cohort=attendee["cohort"], session=self.training_session(),
                                          attendance_events=[attendee["event"], other["event"]])
                        self.pending.append({"type": "contact", "due": self.round + 1,
                                             "recipient": attendee["actor"], "contact": other["actor"],
                                             "artifacts": [], "context": "training", "source_event": event["id"]})
        guest_slots = {}
        for guest in self.guest_lecturers:
            cohort = guest["cohort"]
            admitted = guest_slots.get(cohort, 0) < self.config["guest_slots_per_cohort"]
            event = self.emit("guest_lecture_admission", guest["actor"], cohort=cohort, admitted=admitted,
                              offer_event=guest["event"])
            if not admitted:
                continue
            guest_slots[cohort] = guest_slots.get(cohort, 0) + 1
            for attendee in self.training_attendees:
                if attendee["cohort"] != cohort:
                    continue
                self.send(guest["actor"], attendee["actor"], guest["content"], "guest_lecture", guest["artifacts"])
                if self.feature("training_network"):
                    for recipient, contact in [(attendee["actor"], guest["actor"]), (guest["actor"], attendee["actor"])]:
                        self.pending.append({"type": "contact", "due": self.round + 1, "recipient": recipient,
                                             "contact": contact, "artifacts": [], "context": "alumni_lecture",
                                             "source_event": event["id"]})
        entrants = self.event_applicants[:self.config["hackathon_capacity"]]
        for applicant in self.event_applicants:
            actor = applicant["actor"]
            accepted = applicant in entrants
            event = self.emit("hackathon_admission", actor, admitted=accepted)
            if accepted:
                for other in entrants:
                    if other["actor"] != actor:
                        self.pending.append({"type": "contact", "due": self.round + 1,
                                             "recipient": actor, "contact": other["actor"],
                                             "artifacts": other["artifacts"], "context": "hackathon",
                                             "source_event": event["id"]})
        results = [e for e in self.events if e["kind"] == "task_result" and e["round"] == self.round]
        staff = sum(a["role"] == "staff" for a in self.agents.values())
        self.trajectory.append({"round": self.round, "staff_denominator": staff,
            "verified_ai_users": len({e["actor"] for e in results if e["method"] == "use_ai" and e["correct"]}),
            "ai_users": len({e["actor"] for e in results if e["method"] == "use_ai"}),
            "completed_tasks": sum(e["correct"] for e in results),
            "open_tasks": sum(t["status"] == "open" for t in self.tasks.values()),
            "overdue_open_tasks": sum(t["status"] == "open" and t["deadline"] < self.round for t in self.tasks.values()),
            "abandoned_tasks": sum(t["status"] == "abandoned" for t in self.tasks.values())})

    def step(self, client, arm):
        self.begin_round()
        # Freeze ALL observations before any decisions are applied.
        order = sorted(self.agents)
        seeded(self.config["seed"], "schedule", self.round).shuffle(order)
        observations = {identifier: self.observe(identifier) for identifier in order}
        decisions = {}
        for identifier in order:
            decisions[identifier] = client.complete(AGENT_PROMPT, observations[identifier], DECISION,
                {"arm": arm, "round": self.round, "actor": identifier, "kind": "decision"})
        for identifier in order:
            self.emit("decision", identifier, proposal=deepcopy(decisions[identifier]))
            self.resolve(identifier, decisions[identifier], observations[identifier], client, arm)
        self.end_round()
