"""v0.12 cell A, arm N, with a post-branch workload level.

Levels (new jobs per focal organization per post period):
  L0  2           (v0.12 unchanged; demand/capacity 0.5)
  L1  4 and 5 alternating (mean 4.5; 1.125)
  L2  6           (1.5)
The shared pre-period always runs at L0. Nothing else changes: agents still
choose freely, may decline, and every answer is verified as before.
"""
from ai_champ_mas.autonomy_v12 import Society as V12Society

LEVELS = {'L0': (2, 2), 'L1': (4, 5), 'L2': (6, 6)}
BASE_DEMAND_TEXT = ('Two new requests per focal organization per period; unfinished work persists. '
                    'Displayed effort is after scheduled duties.')
DEMAND_TEXT = {
    'L0': BASE_DEMAND_TEXT,
    'L1': ('About 4.5 new requests per focal organization per period (4 and 5 alternating); unfinished work '
           'persists. Displayed effort is after scheduled duties.'),
    'L2': ('Six new requests per focal organization per period; unfinished work persists. '
           'Displayed effort is after scheduled duties.'),
}


def mean_rate(level):
    a, b = LEVELS[level]
    return (a + b) / 2


class Society(V12Society):
    def __init__(self, config):
        super().__init__(config)
        self.level = None

    def branch_level(self, level):
        if level not in LEVELS or self.level is not None:
            raise ValueError('Branch once from the shared world into L0, L1 or L2')
        world = self.branch(False)  # arm N: no programme components
        world.level = level
        return world

    def jobs_this_round(self):
        if self.level is None or self.post_start is None or self.round < self.post_start:
            return 2
        a, b = LEVELS[self.level]
        return a if (self.round - self.post_start) % 2 == 0 else b

    def begin_round(self):
        # begin_round increments self.round first, so look one round ahead.
        self.round += 1
        n = self.jobs_this_round()
        self.round -= 1
        if n != self.config['jobs_per_org_period']:
            self.config = {**self.config, 'jobs_per_org_period': n}
        super().begin_round()
        # L0 stays event-for-event identical to v0.12; arrivals are recoverable from service_request_arrived.

    def observe(self, aid):
        obs = super().observe(aid)
        if self.level in (None, 'L0'):
            return obs
        rate = mean_rate(self.level)
        resources = obs.get('resources')
        if isinstance(resources, dict) and 'future_demand' in resources:
            resources['future_demand'] = DEMAND_TEXT[self.level]
        for row in obs.get('organization_workloads', []) or []:
            if 'expected_new_requests_per_period' in row:
                row['expected_new_requests_per_period'] = rate
        return obs
