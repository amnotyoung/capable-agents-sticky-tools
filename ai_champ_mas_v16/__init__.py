"""v0.16 high-workload (L2=1.5) N vs I comparison on minimal-model Variant E."""

from .society import Society, ARMS, POST_JOBS_PER_ORG_PERIOD
from .runner import MATRIX_SEEDS, POST_ROUNDS, expected_config, validate_config, execute, run_live, replay

__all__ = [
    "Society",
    "ARMS",
    "POST_JOBS_PER_ORG_PERIOD",
    "MATRIX_SEEDS",
    "POST_ROUNDS",
    "expected_config",
    "validate_config",
    "execute",
    "run_live",
    "replay",
]
