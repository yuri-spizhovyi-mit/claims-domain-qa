import os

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
    "acceptance": "Acceptance (BDD)",
    "architecture": "Architecture rules",
}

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
