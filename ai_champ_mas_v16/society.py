"""High-workload (L2, demand/capacity = 1.5) N vs I society on Variant E.

Shared pre-periods (2 rounds) run at baseline L0 (2 jobs/org/period), matching
v0.12 Variant E identically up to the branch point. At post_start, each block
branches into N (no new program package) and I (AI Champion program package:
4 scheduled training sessions, cohort/alumnus introductions, guest duties,
clinic, showcase venue, and immediate trainee sandboxes + lab slots during
support periods 1-8). Throughout post-periods 1-48, each focal organization
receives 6 new requests per period (24 direct-effort units vs 16 internal
capacity units = 1.5 demand/capacity), eliminating the manual throughput ceiling.
"""

from ai_champ_mas.autonomy_v10_data import FAMILIES, make_request
from ai_champ_mas.autonomy_v12 import Society as V12Society
from ai_champ_mas.autonomy_v12_readiness import readiness
from ai_champ_mas.provider import canonical

ARMS = ("N", "I")
PRE_JOBS_PER_ORG_PERIOD = 2
POST_JOBS_PER_ORG_PERIOD = 6
DEMAND_TEXT_L2 = (
    "Six new requests per focal organization per period; unfinished work persists. "
    "Displayed effort is after scheduled duties."
)


class Society(V12Society):
    def __init__(self, config):
        if config.get("variant") != "E":
            raise ValueError("v0.16 requires Variant E")
        super().__init__(config)
        self.arm_label = None

    def branch_arm(self, arm):
        if arm not in ARMS or self.arm_label is not None:
            raise ValueError("Branch once from the shared world into N or I")
        world = self.branch(arm == "I")
        world.arm_label = arm
        return world

    def is_post_period(self, period=None):
        p = self.round if period is None else period
        return self.post_start is not None and p >= self.post_start

    def jobs_for_period(self, period):
        return POST_JOBS_PER_ORG_PERIOD if self.is_post_period(period) else PRE_JOBS_PER_ORG_PERIOD

    def make_job(self, period, org, extra=0, held_out=False, family=None):
        if held_out or not self.is_post_period(period):
            return super().make_job(period, org, extra=extra, held_out=held_out, family=family)
        index = int(org[3:]) if org.startswith("org") else int(org[-1])
        rotation = self.config.get("task_rotation", 0)
        family = family or FAMILIES[(period + index + rotation) % 4]
        cycle = (period + index + rotation) // 4
        # Shift internal extra by cycle * 4 so occurrence = cycle * 6 + extra,
        # preventing series/revision collisions across 6-arrival cycles.
        internal_extra = cycle * (POST_JOBS_PER_ORG_PERIOD - PRE_JOBS_PER_ORG_PERIOD) + extra
        job = make_request(
            self.config["seed"],
            period,
            org,
            family,
            extra=internal_extra,
            held_out=False,
            change_periods=self.config["reference_change_periods"],
            recurrence_span=self.config["recurrence_span"],
            rotation=rotation,
        )
        job["id"] = f"job-{org}-{period:03}" + (f"-extra{extra}" if extra else "")
        previous = [
            j for j in self.jobs.values()
            if j.get("series_id") == job["series_id"]
            and j["id"] != job["id"]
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

    def begin_round(self):
        next_jobs = self.jobs_for_period(self.round + 1)
        if next_jobs != self.config["jobs_per_org_period"]:
            self.config = {**self.config, "jobs_per_org_period": next_jobs}
        super().begin_round()

    def observe(self, aid):
        obs = super().observe(aid)
        if not self.is_post_period():
            return obs
        obs["resources"]["future_demand"] = DEMAND_TEXT_L2
        for row in obs.get("organization_workloads") or []:
            row["expected_new_requests_per_period"] = POST_JOBS_PER_ORG_PERIOD
        window = range(self.round + 1, self.round + self.config["planning_window_periods"] + 1)
        rotation = self.config["task_rotation"]
        obs["planning_context"]["demand_forecast"] = [
            {
                "org": f"org{i}",
                "new_requests_by_family": {
                    f: sum(self.jobs_for_period(t) for t in window if FAMILIES[(t + i + rotation) % 4] == f)
                    for f in FAMILIES
                },
            }
            for i in range(3)
        ]
        if self.readiness_display:
            obs["readiness"] = readiness(obs)
            if len(canonical(obs)) > self.config["max_observation_chars"]:
                raise RuntimeError("Readiness display exceeds common context cap; evidence not truncated")
        return obs
