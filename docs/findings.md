# Findings

Each finding says what was observed, how, and what is planned. Nothing is closed by deleting a test.

## F-01: Mutation baseline is 71% on the domain (2026-12-19)

`mutmut run` over `claims/domain.py`, `policy/domain.py` and `shared/money.py`, with the unit
and property suites: **179 of 253 mutants killed, 72 survived, 2 had no tests**.

Where the survivors are:

| Area | Survivors | Kind |
|---|---|---|
| `Money.__post_init__` | 17 | currency-code checks: lower case, length, letters. Parametrised tests check only some branches. The `isinstance(Decimal)` coercion can be inverted and nothing notices. |
| `Policy.__post_init__`, `Policy.cancel` | 16 | error text, and each validation branch is only partly isolated |
| `Claim.file`, `start_review`, `mark_paid`, `withdraw` | 24 | mostly error-message text (`"cannot start review a claim that is …"` → `"XX…XX"`) |
| `Claim.assess` | 6 | **real gap:** `rejection_reason = None` survives. Unit tests assert the `ClaimRejected` event, not the stored reason. Only the acceptance tests (outside the mutation run) catch it. |

**Decision.** Messages are written for claims handlers, so they are part of the behaviour: pin
them with `match=`. Add one check of the stored rejection reason to the unit suite.
**Target:** ≥ 90% before v0.2.

## F-02: Boundary rules proven to fail (2026-12-19)

Two violations were injected into `claims/domain.py` (`from claims_qa.policy.domain import Peril`
and `import json`). `tests/architecture` failed with two contracts broken: *Bounded contexts are
independent* and *Domain models do no I/O*. Reverted; 4 of 4 contracts kept.
