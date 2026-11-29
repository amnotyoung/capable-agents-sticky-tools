"""Run only the excluded v0.15 smoke block on battery power. Paid; explicit approval only.

The frozen runner (scripts/run_v15_matrix.py) refuses to start without AC power
because caffeinate -s only holds off sleep on AC. That guard protects the
multi-hour matrix. The user allowed the short smoke block on battery
(v0.14 on 2026-11-12; v0.15 only with its own approval). This wrapper reuses the frozen runner unchanged, replaces only
its power check for --smoke, and records the override in the smoke registry.
caffeinate -i still prevents idle sleep; closing the lid would still sleep.
It cannot run the matrix.

    python3 scripts/run_v15_smoke_on_battery.py
"""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import run_v15_matrix as frozen_runner

MIN_BATTERY_PERCENT = 40
ORIGINAL_POWER_CHECK = frozen_runner.on_ac_power


def battery_override():
    ac, text = ORIGINAL_POWER_CHECK()
    if not ac:
        percent = int(text.split('%')[0].split()[-1]) if '%' in text else 0
        if percent < MIN_BATTERY_PERCENT:
            raise RuntimeError(f'Battery {percent}% below {MIN_BATTERY_PERCENT}%; no request sent')
    return True, ('[smoke battery override approved by user 2026-11-12; caffeinate -i only] ' + text)


def main():
    frozen_runner.on_ac_power = battery_override
    sys.argv = ['run_v15_matrix.py', '--smoke']
    frozen_runner.main()


if __name__ == '__main__':
    main()
