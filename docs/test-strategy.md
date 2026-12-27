# Test strategy

The question this project answers: **when software is built with domain-driven design, what
should be tested, at which level, and how do you know the tests are any good?**

## The system

Three bounded contexts and a shared kernel:

| Context | Owns | Talks to others by |
|---|---|---|
| **Policy** | what the insurer promised: period, limits per peril, deductible, cancellation | being read through the claims ACL |
| **Claims** | the `Claim` aggregate: filed → under review → approved / rejected → paid, or withdrawn | publishing `claims.claim_approved` v2 (v1 retired) |
| **Payout** | `Payout` aggregate, scheduled from an approved claim | consuming that message, idempotently |
| Shared kernel | `Money` value object | imported by all, imports none |

The Claims context is hexagonal: `domain` ← `ports` ← `application` ← `adapters`.

## What each test level proves

| Level | Folder | Tool | Proves | Would catch |
|---|---|---|---|---|
| Value objects | `tests/unit/test_money.py` | pytest | equality by value, immutability, rounding, currency safety | float money, mixing CAD with USD |
| Aggregate behaviour | `tests/unit/test_claim_lifecycle.py` | pytest, builders | given state, when command, then **events** (or refusal) | wrong event, state change on a refused command |
| Full transition table | same file | parametrised | all 24 state × command pairs: allowed ones work, the rest are refused with no side effect | a forgotten guard |
| Domain service | `tests/unit/test_settlement.py` | boundary table | the deductible and limit edges, cent by cent | off-by-one-cent, `<` vs `<=` |
| Rules for all inputs | `tests/property/` | Hypothesis | payable ≤ claimed, ≤ limit, never negative, monotonic, rejected ⇔ zero | cases nobody thought to write |
| Lifecycle as a state machine | `tests/property/test_claim_state_machine.py` | Hypothesis stateful | random command sequences agree with a reference model; terminal states are final; one event per change | illegal paths through the lifecycle |
| Repository contract | `tests/contract/test_repository_contract.py` | one suite, two adapters | the in-memory fake behaves like SQLite: copies not aliases, versioning, lost-update detection | a fake that lies, so fast tests pass and production fails |
| Published language, versioned | `tests/contract/test_published_language.py` | JSON Schema + Hypothesis + a consumer registry | every published version fits its schema and carries the payment exactly; consumer accepts **every** schema-valid message; retired copies are skipped, unknown versions refused; no version is retired while a consumer reads it, and none is published that no consumer reads | a silent change that breaks Payout; retiring a version too early; leaving a dead one behind |
| Delivery (transactional outbox) | `tests/contract/test_outbox_contract.py`, `tests/integration/test_outbox_delivery.py`, `tests/property/test_outbox_machine.py` | one contract on both adapters, failure injection, Hypothesis stateful | claim and events committed together; delivery at least once and in order; random outages, crashes and restarts end with nothing lost and one payout per approval | an approval saved but never delivered, so never paid |
| Context integration | `tests/integration/` | composition root, both storages | Claims → bus → Payout → payment confirmation, end to end | wiring and ACL mapping errors |
| Ubiquitous language | `tests/acceptance/` | pytest-bdd | business rules in the claims team's own words | a rule the business states but the code doesn't keep |
| Concurrency | `tests/concurrency/`, `tests/integration/test_relay_lease.py`, `tests/contract/test_lease_contract.py` | spawned processes on a real SQLite file; forced interleavings in one process; lease contract on both adapters | version check holds across processes; one relay delivers at a time; batch read under the lease; idle relays only read | lost updates between processes; duplicate or stale events from two relays; commands failing with "database is locked" |
| Traceability | `docs/rules.toml`, `tools/traceability.py`, `tests/architecture/test_traceability.py` | rule marks on tests, collected into a generated matrix | every rule has a test; every claimed rule exists; the matrix matches the suite | a rule nobody tests, or a test nobody can explain |
| Architecture | `tests/architecture/` | import-linter + AST | contexts stay independent; layers point inward; domain does no I/O, reads no clock or randomness; events and value objects are frozen | the slow erosion that makes a DDD codebase stop being one |
| Test quality | nightly CI | mutmut | how many deliberate bugs in the domain the tests kill | tests that run the code but check nothing |

## Rules the suite follows

- **Assert on events, not fields.** An aggregate's output is what it records. Tests survive refactoring.
- **Reach states through the public API.** Builders call `file → start_review → assess`, never set `status`.
- **Each check is proven to fail.** Architecture rules were checked against injected violations; mutation testing does the same for domain tests.
- **No hidden inputs in the domain.** Dates and ids are passed in, so every rule is deterministic.
- **Profiles, not flakes.** Hypothesis runs 100 examples locally, 300 derandomised in CI, 5 000 nightly.
