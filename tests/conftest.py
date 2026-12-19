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
