"""Every business rule in docs/rules.toml is proved by at least one test, every rule a test
claims exists, and docs/traceability.md matches the suite (finding F-11)."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.rule("R-25")


def test_every_rule_is_proved_and_the_matrix_is_current():
    result = subprocess.run(
        [sys.executable, "tools/traceability.py", "--check"], cwd=ROOT, capture_output=True, text=True
    )
    problems = [line for line in result.stderr.splitlines() if line.startswith("TRACEABILITY:")]
    assert result.returncode == 0 and not problems, "\n".join(problems) or result.stderr[-2000:]
