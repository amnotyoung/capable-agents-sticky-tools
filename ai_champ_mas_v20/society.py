"""v2.0 base world and the N / I comparison (plan: research/v20_self_built_champion_design_draft_2026-11-26.md).

Base world, both arms (section 3):
  * External alumni carry their own organization's service queue at the same nominal load as one
    internal member and may process it. They hold no submission authority for other organizations.
  * Nominal workload L1 = 1.125. Each focal organization receives 4 requests in odd post-periods and
    5 in even post-periods; each alumnus organization receives 1 per period and 2 every eighth period.
    Pre-periods stay at L0 = 0.5.

Arm I only (section 4). "I" denotes the arm the plan calls I_v2:
  * C1 workshop budget: in the five course periods the 2 units deducted from each nominee become
    workshop_effort, spendable only on own-organization tool building, testing and study. It is spent
    before general effort for those actions and expires with the period. Total effort stays 4.
  * C2 hub-leader role text for nominees and a label on their contact entries.
  * C3 exchange events in post-periods 9, 17, 25, 33 and 41, open to all 14 agents.

Effort bookkeeping: a['effort'] is always the TOTAL remaining effort and a['workshop_effort'] is the
part of it that only workshop actions may use. Keeping the total in a['effort'] leaves every inherited
exhaustion check correct; apply() hides the earmarked part from actions that may not use it.
"""

from copy import deepcopy

from ai_champ_mas.autonomy_v10_data import FAMILIES, make_request
from ai_champ_mas.autonomy_v12 import Society as V12Society, failure_events
from ai_champ_mas.autonomy_v12_readiness import readiness
from ai_champ_mas.autonomy_v12_schema import plan_schema
from ai_champ_mas.provider import canonical
from ai_champ_mas.schema import validate
from ai_champ_mas.tasks import seeded

from . import texts

ARMS = ("N", "I")
PRE_JOBS_PER_ORG_PERIOD = 2
POST_JOBS_ODD, POST_JOBS_EVEN = 4, 5
SERIES_STRIDE = 5  # occurrence = cycle * 5 + extra keeps (series, revision) unique for 4 or 5 arrivals
EXTERNAL_DOUBLE_EVERY = 8
WORKSHOP_UNITS = 2
EXCHANGE_OFFSETS = (8, 16, 24, 32, 40)  # post-periods 9, 17, 25, 33, 41
EXCHANGE_FEE = 2
EXCHANGE_TOOL_CHARS = 200
EXCHANGE_TOPIC_CHARS = 600  # with four 200-character tool descriptions, 14 entries stay near 25,000 characters
# Own-queue routes that v0.10 removed for alumni and v2.0 restores.
MENTOR_OWN_QUEUE = ("submit", "submit_ai", "run_artifact", "run_workflow", "claim_job", "release_job")
# Optional history, oldest first, in the order the inherited observation trims it.
TRIM_ORDER = ("recent_outcomes", "messages", "own_artifact_usage", "course_materials", "known_artifacts",
              "knowledge_sources", "known_references", "recent_agenda_updates")
# Alumni still cannot use these; share_job stays removed so external cases never leave their organization.
MENTOR_UNAVAILABLE = (
    "allocate", "propose_service", "test_service", "review_service", "maintain_service", "withdraw_service",
    "stage_service_revision", "request_certification", "join_hackathon", "contribute_demo", "share_job",
)


def plan_schema_v20():
    """The Variant E plan schema plus the single new operation, identical in both arms."""
    schema = plan_schema(True)
    schema["properties"]["plan"]["items"]["properties"]["operation"]["enum"].append("join_exchange")
    return schema


PLAN = plan_schema_v20()


class Society(V12Society):
    def __init__(self, config):
        if config.get("variant") != "E":
            raise ValueError("v2.0 requires Variant E")
        super().__init__(config)
        self.arm_label = None
        self.exchange_log = []
        self.exchange_entries = []
        for a in self.agents.values():
            a["workshop_effort"] = 0
        for aid in self.alumni:
            a = self.agents[aid]
            a["working_priority"] = texts.MENTOR_PRIORITY
            for source in a["knowledge_sources"]:
                if source["kind"] == "background_history":
                    source["content"] = texts.MENTOR_HISTORY

    # ----- arms and periods -------------------------------------------------------------------

    def branch_arm(self, arm):
        if arm not in ARMS or self.arm_label is not None:
            raise ValueError("Branch once from the shared world into N or I")
        world = self.branch(arm == "I")
        world.arm_label = arm
        return world

    def is_post_period(self, period=None):
        p = self.round if period is None else period
        return self.post_start is not None and p >= self.post_start

    def post_period(self, period=None):
        """1-based post-period index, or None before the branch."""
        if self.post_start is None:
            return None
        return (self.round if period is None else period) - self.post_start + 1

    def program_active(self):
        return self.arm_label == "I" and self.is_post_period()

    # ----- workload ---------------------------------------------------------------------------

    def jobs_for_period(self, period, org):
        if org.startswith("org"):
            if not self.is_post_period(period):
                return PRE_JOBS_PER_ORG_PERIOD
            return POST_JOBS_ODD if self.post_period(period) % 2 else POST_JOBS_EVEN
        if not self.is_post_period(period):
            return 1 if period >= 0 and period % 2 == 0 else 0  # L0 = 0.5: one request per two pre-periods
        return 2 if self.post_period(period) % EXTERNAL_DOUBLE_EVERY == 0 else 1

    def make_job(self, period, org, extra=0, held_out=False, family=None):
        if held_out or not org.startswith("org") or not self.is_post_period(period):
            return super().make_job(period, org, extra=extra, held_out=held_out, family=family)
        index = int(org[3:])
        rotation = self.config.get("task_rotation", 0)
        family = family or FAMILIES[(period + index + rotation) % 4]
        cycle = (period + index + rotation) // 4
        job = make_request(
            self.config["seed"], period, org, family,
            extra=cycle * (SERIES_STRIDE - PRE_JOBS_PER_ORG_PERIOD) + extra, held_out=False,
            change_periods=self.config["reference_change_periods"],
            recurrence_span=self.config["recurrence_span"], rotation=rotation,
        )
        job["id"] = f"job-{org}-{period:03}" + (f"-extra{extra}" if extra else "")
        previous = [
            j for j in self.jobs.values()
            if j.get("series_id") == job["series_id"] and j["id"] != job["id"]
            and (j["created"], j.get("series_revision", 0)) < (period, job["series_revision"])
        ]
        if previous:
            prior = max(previous, key=lambda j: (j["created"], j.get("series_revision", 0)))
            job["payload"]["source_series"].update(
                previous_job_id=prior["id"],
                changed_files=[
                    name for name, value in job["payload"]["files"].items()
                    if prior["payload"]["files"].get(name) != value
                ],
            )
        return job

    def workshop_period(self):
        """True in the periods where the inherited course or clinic duty deducted 2 units from nominees."""
        if self.arm_label != "I" or self.post_start is None:
            return False
        clinic = self.feature("hackathon") and self.round - self.post_start == self.config["hackathon_round"]
        return self.session() is not None or clinic

    def begin_round(self):
        internal = self.jobs_for_period(self.round + 1, "org0")
        if internal != self.config["jobs_per_org_period"]:
            self.config = {**self.config, "jobs_per_org_period": internal}
        for a in self.agents.values():
            a["workshop_effort"] = 0  # unused workshop effort expires with the period
        self.exchange_entries = []
        super().begin_round()
        for org in sorted(self.organizations):
            if org.startswith("org"):
                continue
            for extra in range(self.jobs_for_period(self.round, org)):
                job = self.make_job(self.round, org, extra)
                self.jobs[job["id"]] = job
                self.emit("service_request_arrived", None, job_id=job["id"], org=org)
        if self.workshop_period():
            for aid in self.nominees:
                a = self.agents[aid]
                a["effort"] += WORKSHOP_UNITS
                a["workshop_effort"] = WORKSHOP_UNITS
                self.emit("workshop_effort_granted", aid, units=WORKSHOP_UNITS,
                          general_effort=a["effort"] - WORKSHOP_UNITS, total_effort=a["effort"])

    # ----- authority --------------------------------------------------------------------------

    def problem_directory(self):
        # External cases stay inside their organization: nobody there can answer an access request.
        return [row for row in super().problem_directory() if row["org"].startswith("org")]

    def operations_for(self, aid):
        if aid not in self.alumni:
            ops = super().operations_for(aid)
        else:
            # The inherited menu strips every job route from alumni. Build the ordinary member menu
            # for this actor, then remove what an alumnus still may not do.
            alumni = self.alumni
            self.alumni = [x for x in alumni if x != aid]
            try:
                ops = super().operations_for(aid)
            finally:
                self.alumni = alumni
            for name in MENTOR_UNAVAILABLE:
                ops.pop(name, None)
        if self.exchange_open() and aid not in [x["actor"] for x in self.exchange_entries]:
            ops["join_exchange"] = {"effort": EXCHANGE_FEE, "contract": texts.JOIN_EXCHANGE_CONTRACT}
        return ops

    def _job_preconditions(self, aid, target):
        if aid not in self.alumni:
            return super()._job_preconditions(aid, target)
        self.require(target in self.jobs and self.jobs[target]["org"] == self.agents[aid]["org"],
                     "external alumni may complete only their own organization's work")
        job = self.jobs[target]
        self.require(job["status"] == "open", "job already completed; use current queue")
        self.require(job.get("claim") in [None, aid], "job reserved by another colleague")
        self.require(target in self.agents[aid]["known_jobs"], "inspect job before output")
        return job

    # ----- C1 workshop budget -----------------------------------------------------------------

    def workshop_eligible(self, aid, st):
        """Whether this action may draw on the actor's workshop effort (plan section 4, C1)."""
        a = self.agents[aid]
        if a.get("workshop_effort", 0) <= 0:
            return False
        op, target, own = st["operation"], st["target"], a["org"]
        if op in ("write_artifact", "revise_artifact", "test_workflow", "prepare_artifact",
                  "study_material", "search", "retrieve", "wait"):
            return True
        if op == "inspect":
            return target in self.jobs and self.jobs[target]["org"] == own
        if op == "read_reference":
            return target in self.references and self.references[target]["org"] == own
        if op == "ask_ai":
            return target is None or (target in self.jobs and self.jobs[target]["org"] == own)
        if op == "test_artifact":
            scope = (st.get("content") or "").strip()
            return scope not in self.jobs or self.jobs[scope]["org"] == own
        if op in ("invest_work", "finish_work"):
            key = st.get("work_id") if op == "invest_work" else target
            if key in self.work_records:
                draft, subject = self.work_records[key]["operation"], self.work_records[key]["step"]["target"]
            elif op == "invest_work":
                draft, subject = st.get("draft_operation"), target
            else:
                return False
            if draft in ("write_artifact", "revise_artifact"):
                return True
            return draft == "read_reference" and subject in self.references and self.references[subject]["org"] == own
        return False

    def apply(self, aid, st, obs, local, client, arm):
        reserve = self.agents[aid].get("workshop_effort", 0)
        if reserve <= 0:
            return super().apply(aid, st, obs, local, client, arm)
        if not self.workshop_eligible(aid, st):
            # Other actions see only general effort. The inherited transaction snapshots state after
            # this adjustment, so the same amount is restored on success and on rollback alike.
            self.agents[aid]["effort"] -= reserve
            try:
                return super().apply(aid, st, obs, local, client, arm)
            finally:
                self.agents[aid]["effort"] += reserve
        before = self.agents[aid]["effort"]
        result = super().apply(aid, st, obs, local, client, arm)
        a = self.agents[aid]
        spent = before - a["effort"]
        used = max(0, min(reserve, spent))
        if used:
            a["workshop_effort"] = reserve - used
            self.emit("workshop_effort_spent", aid, operation=st["operation"], units=used,
                      general_units=spent - used, remaining=reserve - used)
        return result

    # ----- C3 exchange ------------------------------------------------------------------------

    def exchange_open(self):
        return self.program_active() and self.round - self.post_start in EXCHANGE_OFFSETS

    def next_exchange_period(self):
        if not self.program_active():
            return None
        return next((self.post_start + k for k in EXCHANGE_OFFSETS if self.post_start + k >= self.round), None)

    def exchange_view(self, aid):
        past = [r for r in self.exchange_log if r["period"] < self.round]
        last = None
        if past:
            record = past[-1]
            last = (deepcopy(record) if aid in record["participants"]
                    else {"period": record["period"], "held": True, "you_participated": False})
        return {
            "note": texts.EXCHANGE_NOTE,
            "participation_effort": EXCHANGE_FEE,
            "scheduled_periods": [self.post_start + k for k in EXCHANGE_OFFSETS],
            "next_period": self.next_exchange_period(),
            "open_this_period": self.exchange_open(),
            "you_joined_this_period": aid in [x["actor"] for x in self.exchange_entries],
            "last_event": last,
        }

    def exchange_tool_view(self, key):
        """Description-level listing of a tool. The tool itself is not transferred."""
        art = self.artifacts[key]
        last = art["tests"][-1] if art["tests"] else None
        return {"id": key, "owner": art["owner"], "org": art["org"], "kind": art["kind"], "created": art["created"],
                "description": art.get("description", "")[:EXCHANGE_TOOL_CHARS], "test_batches": len(art["tests"]),
                "last_test": {"passed": last["passed"], "total": last["total"]} if last else None}

    def apply_validated(self, aid, st, obs, local, client, arm):
        op, target, a = st["operation"], st["target"], self.agents[aid]
        if op == "join_exchange":
            self.require(op in obs["operations"], "operation unavailable in current observation")
            self.require(self.exchange_open(), "no exchange is held this period")
            self.require(aid not in [x["actor"] for x in self.exchange_entries], "already joined this exchange")
            topic = st["content"].strip()
            self.require(bool(topic), "offer one topic; listening-only attendance is not available")
            ids = list(dict.fromkeys(st["artifact_ids"]))
            self.require(all(k in a["known_artifacts"] and self.artifacts[k]["org"] == a["org"] for k in ids),
                         "attach only acquired tools created in your own organization")
            self.spend(aid, op, EXCHANGE_FEE)
            self.exchange_entries.append({"actor": aid, "topic": topic[:EXCHANGE_TOPIC_CHARS], "artifacts": ids})
            self.emit("exchange_joined", aid, topic=topic[:EXCHANGE_TOPIC_CHARS], artifact_ids=ids)
            return
        if aid in self.alumni and op in MENTOR_OWN_QUEUE:
            self.require(target in self.jobs and self.jobs[target]["org"] == a["org"],
                         "external alumni may act only on their own organization's queue")
        return super().apply_validated(aid, st, obs, local, client, arm)

    def end_round(self):
        super().end_round()
        if not self.exchange_open():
            return
        entries = list(self.exchange_entries)
        participants = [x["actor"] for x in entries]
        record = {
            "period": self.round,
            "post_period": self.post_period(),
            "participants": participants,
            "topics": [
                {"actor": x["actor"], "org": self.agents[x["actor"]]["org"], "topic": x["topic"],
                 "tools": [self.exchange_tool_view(k) for k in x["artifacts"]]}
                for x in entries
            ],
        }
        self.exchange_log.append(record)
        event = self.emit("exchange_held", None, post_period=record["post_period"], participants=participants,
                          topics=len(entries), tools_listed=sum(len(x["artifacts"]) for x in entries))
        for x in participants:
            for y in participants:
                if x != y:
                    self._pending("contact", x, contact=y, source=event["id"], context="exchange")

    # ----- observation ------------------------------------------------------------------------

    def prompt(self):
        return super().prompt() + "\n" + texts.PROMPT_ADDENDUM

    def readiness_view(self, obs, aid):
        view = readiness(obs)
        reserve = self.agents[aid].get("workshop_effort", 0)
        if reserve > 0:
            general = obs["resources"]["effort"] - reserve
            for row in view["operations"]:
                usable = obs["resources"]["effort"] if row["operation"] in texts.WORKSHOP_ACTIONS else general
                row["remaining_effort"] = usable
                if row["effort_cost"] is not None:
                    row["cost_affordable_now"] = usable >= row["effort_cost"]
        if aid in self.alumni:
            own = self.agents[aid]["org"]
            for row in view["jobs"]:
                row["submission_role_allowed"] = row["submission_role_allowed"] and self.jobs[row["id"]]["org"] == own
        return view

    def observe(self, aid):
        # Start from the v0.11 observation and repeat the two Variant E steps of v0.12 here, so that the
        # readiness display and the v2.0 additions are fitted together (see fit()).
        obs = super(V12Society, self).observe(aid)
        for key in ["projects", "project_invitations", "project_work_items", "support_issues", "services", "recent_reports"]:
            obs.pop(key, None)
        obs["autonomy_boundary"] = ("Choose work, methods and partners within four supplied families. Rules and "
                                    "correctness criteria are fixed. project_state is private task memory.")
        a = self.agents[aid]
        if aid in self.alumni:
            obs["mission"] = texts.MENTOR_MISSION
        if self.is_post_period():
            obs["resources"]["future_demand"] = texts.DEMAND_TEXT
            for row in obs.get("organization_workloads") or []:
                row["expected_new_requests_per_period"] = (POST_JOBS_ODD + POST_JOBS_EVEN) / 2
            window = range(self.round + 1, self.round + self.config["planning_window_periods"] + 1)
            rotation = self.config["task_rotation"]
            obs["planning_context"]["demand_forecast"] = [
                {"org": f"org{i}",
                 "new_requests_by_family": {
                     f: sum(self.jobs_for_period(t, f"org{i}") for t in window if FAMILIES[(t + i + rotation) % 4] == f)
                     for f in FAMILIES}}
                for i in range(3)
            ]
            if aid in self.alumni:
                index = int(a["org"][-1])
                obs["planning_context"]["own_organization_forecast"] = {
                    "org": a["org"],
                    "new_requests_by_family": {
                        f: sum(self.jobs_for_period(t, a["org"]) for t in window if FAMILIES[(t + index + rotation) % 4] == f)
                        for f in FAMILIES}}
        reserve = a.get("workshop_effort", 0)
        if self.workshop_period() and aid in self.nominees:
            obs["resources"].update(
                workshop_effort=reserve, general_effort=a["effort"] - reserve,
                workshop_actions=list(texts.WORKSHOP_ACTIONS), workshop_note=texts.WORKSHOP_NOTE)
        if self.program_active():
            if aid in self.nominees:
                obs["profile"]["designation"] = texts.HUB_LABEL
                obs["program_role"] = texts.HUB_ROLE_TEXT
            for contact in obs["contacts"]:
                if contact["id"] in self.nominees:
                    contact["designation"] = texts.HUB_LABEL
            obs["exchange"] = self.exchange_view(aid)
        self.fit(obs, aid)
        return obs

    def fit(self, obs, aid):
        """Add the readiness display and keep the observation under the common cap.

        v0.12 added the display after trimming and stopped the run when it no longer fitted, which
        ended one v0.16 block. Here optional history is trimmed with the display in place, in the
        inherited order and with the same omitted_for_context record. Inspected inputs, references in
        use and the v2.0 additions are never trimmed; if they alone exceed the cap the run still stops.
        """
        cap = self.config["max_observation_chars"]

        def render():
            if self.readiness_display:
                obs["readiness"] = self.readiness_view(obs, aid)
            return len(canonical(obs))

        size = render()
        for field in TRIM_ORDER:
            while size > cap and obs.get(field):
                obs[field].pop(0)
                obs["omitted_for_context"].append(field)
                size = render()
        if size > cap:
            raise RuntimeError("v2.0 observation exceeds the common context cap; evidence not truncated")

    # ----- decision loop ----------------------------------------------------------------------
    # apply_plan and step repeat the inherited v0.11 / v0.12 logic unchanged except for the plan
    # schema, because the inherited versions validate against schemas without join_exchange.

    def apply_plan(self, aid, plan, observation, client, arm):
        validate(plan, PLAN)
        self.agents[aid]["project_state"] = deepcopy(plan["project_state"])
        self.emit("plan", aid, proposal=plan, phase=self.phase)
        update = plan["improvement_update"]
        if update is not None and update != self.improvement_agendas[aid]:
            self.improvement_agendas[aid] = deepcopy(update)
            item = {"period": self.round, "phase": self.phase, "agenda": deepcopy(update)}
            self.agenda_history[aid].append(item)
            self.emit("improvement_agenda_updated", aid, **item, meaning="self_authored_plan_not_verified_improvement")
        local = {"created": [], "used_ai": False, "$ai_content": self.agents[aid]["ai_content"]}
        for source in plan["plan"]:
            st = deepcopy(source)
            for field in ["target", "project_id", "content", "work_id"]:
                if st[field] in local:
                    st[field] = local[st[field]]
            st["artifact_ids"] = [local.get(k, k) for k in st["artifact_ids"]]
            try:
                self.apply(aid, st, observation, local, client, arm)
                self.emit("action_result", aid, operation=st["operation"], accepted=True, target=st["target"], phase=self.phase)
            except (ValueError, KeyError, TypeError) as error:
                self.emit("action_result", aid, operation=st["operation"], accepted=False, target=st["target"],
                          reason=str(error)[:300], effort_charged=0, phase=self.phase)
        contribution = plan["scheduled_contribution"]
        if self.phase == 0 and aid == self.scheduled_lecturer:
            ids = [local.get(k, k) for k in contribution["artifact_ids"]]
            if (contribution["choice"] == "provide" and contribution["content"].strip()
                    and all(k in self.agents[aid]["known_artifacts"] for k in ids)):
                self.guests.append({"actor": aid, "content": contribution["content"], "artifacts": ids})
                self.emit("guest_lecture_offered", aid, mode="scheduled_external_duty")
            else:
                self.emit("guest_contribution_missing", aid, choice=contribution["choice"])
        self.agents[aid]["notes"].append({"period": self.round, "phase": self.phase, "text": plan["memory_note"]})

    def step(self, client, arm):
        self.begin_round()
        order = sorted(self.agents)
        seeded(self.config["seed"], "schedule", self.round).shuffle(order)
        self.decision_counts = {aid: 0 for aid in order}
        active = list(order)
        for phase in range(self.config["max_decisions_per_period"]):
            if not active:
                break
            self.phase = phase
            observations = {aid: self.observe(aid) for aid in active}
            for aid in active:
                self.record_opportunities(aid, observations[aid])
            requests = [
                (self.prompt(), observations[aid], PLAN,
                 {"arm": arm, "round": self.round, "actor": aid,
                  "kind": "decision" if phase == 0 else "feedback", "phase": phase})
                for aid in active
            ]
            values = (client.complete_many(requests) if hasattr(client, "complete_many")
                      else [client.complete(*r) for r in requests])
            again = []
            for aid, plan in zip(active, values):
                self.decision_counts[aid] += 1
                self.agents[aid]["extra_call_used"] = phase > 0
                before = len(self.events)
                self.apply_plan(aid, plan, observations[aid], client, arm)
                failures = failure_events(self.events[before:])
                funded = any(w["owner"] == aid and w["status"] == "open" and w["invested"] == w["required"]
                             for w in self.work_records.values())
                reason = ("wait" if any(x["operation"] == "wait" for x in plan["plan"]) else
                          "empty_plan" if self.feedback and not plan["plan"] else
                          "declined_followup" if not plan["request_followup"] and not (self.feedback and failures) else
                          "decision_cap" if phase + 1 == self.config["max_decisions_per_period"] else
                          "effort_exhausted" if self.agents[aid]["effort"] <= 0 and not funded else None)
                if reason is None:
                    again.append(aid)
                    if self.feedback and failures and not plan["request_followup"]:
                        self.emit("failure_feedback_enabled", aid, cause_event_ids=failures, phase=phase,
                                  remaining_effort=self.agents[aid]["effort"])
                else:
                    self.emit("decision_flow_stopped", aid, reason=reason, phase=phase,
                              remaining_effort=self.agents[aid]["effort"], decisions_used=self.decision_counts[aid])
            active = again
        self.end_round()
