import os
import re
import tomllib
from pathlib import Path

from hypothesis import HealthCheck, settings

# "ci" for pull requests; "nightly" digs much deeper. Pick with HYPOTHESIS_PROFILE.
settings.register_profile("dev", max_examples=100)
# "mutation": the same 100 inputs on every run, so the nightly score only moves when code or tests do.
settings.register_profile("mutation", max_examples=100, derandomize=True)
settings.register_profile("ci", max_examples=300, derandomize=True, print_blob=True)
settings.register_profile(
    "nightly", max_examples=5000, stateful_step_count=100, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile(os.getenv("HYPOTHESIS_PROFILE", "dev"))


# --- Allure: group every test by the level it tests at, taken from its folder -------------
LAYERS = {
    "unit": "Unit: value objects, aggregates, rules",
    "property": "Property-based",
    "contract": "Contracts: repositories and published language",
    "integration": "Integration through the composition root",
    "concurrency": "Concurrency: real processes, one SQLite file",
    "acceptance": "Acceptance (BDD)",
    "architecture": "Architecture rules",
}

# --- Requirements traceability (docs/rules.toml, tools/traceability.py) ---------------------
RULES = {
    r["id"]: r
    for r in tomllib.loads((Path(__file__).resolve().parents[1] / "docs" / "rules.toml").read_text())["rule"]
}
RULE_TAG = re.compile(r"R-\d{2}")


def pytest_bdd_apply_tag(tag, function):
    """A Gherkin tag such as @R-12 becomes @pytest.mark.rule("R-12")."""
    import pytest

    if RULE_TAG.fullmatch(tag):
        pytest.mark.rule(tag)(function)
        return True
    return None


def rules_of(node) -> list[str]:
    return sorted({rid for m in node.iter_markers("rule") for rid in m.args})


try:
    import allure
except ImportError:  # allure-pytest is optional outside CI
    allure = None

if allure is not None:
    import pytest

    @pytest.fixture(autouse=True)
    def _allure_layer(request):
        parts = request.node.path.parts
        layer = next((LAYERS[p] for p in parts if p in LAYERS), None)
        if layer:
            allure.dynamic.parent_suite(layer)
            allure.dynamic.label("layer", layer)
        # The Behaviors tab: one group per rule. Only `feature` is set: with feature AND story,
        # Allure files every story under every feature of a test, so a test proving rules in
        # three contexts would list each rule under all three (finding F-11).
        for rid in rules_of(request.node):
            rule = RULES.get(rid)
            if rule:
                allure.dynamic.feature(f"{rid} · {rule['context']}: {rule['title']}")
