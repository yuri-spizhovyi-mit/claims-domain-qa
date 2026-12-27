# claims-domain-qa

[![ci](https://github.com/yuri-spizhovyi-mit/claims-domain-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/yuri-spizhovyi-mit/claims-domain-qa/actions/workflows/ci.yml)
[![Allure report](https://img.shields.io/badge/Allure-live_report-orange)](https://yuri-spizhovyi-mit.github.io/claims-domain-qa/)

**How to test a domain-driven design.** A small insurance-claims system with three bounded
contexts, and a test suite that checks the business rules, the boundaries between contexts,
the contracts between them, and how good its own tests are.

The domain is small on purpose. The tests are the point.

## Why it matters

A DDD codebase keeps its value only while its model stays honest. Rules have to live in the
aggregates, contexts have to stay apart, and messages between contexts can't change without
anyone noticing. Ordinary UI and API tests see none of that. This suite tests at the level where
each kind of failure happens.

## The domain

```
 ┌──────────────┐   ACL (read)   ┌──────────────────────────────┐   claims.claim_approved v2   ┌──────────────┐
 │   Policy     │ ─────────────► │            Claims            │ ─────────────────────────► │    Payout    │
 │ limits,      │  "water" →     │ Claim aggregate:             │   JSON Schema contract     │ idempotent   │
 │ deductible,  │  WATER_DAMAGE  │ filed → review → approved →  │                            │ per claim    │
 │ cancellation │                │ paid  (or rejected/withdrawn)│ ◄── payment confirmation ─ │              │
 └──────────────┘                └──────────────────────────────┘                            └──────────────┘
                        shared kernel: Money (value object)
```

Settlement rule: **payable = min(claimed, limit) − deductible**. A claim with nothing payable is
rejected with a reason.

## What the tests cover

| Technique | Where | What it shows |
|---|---|---|
| Given / When / Then on domain events | `tests/unit` | aggregates tested by what they record, not their fields |
| Full state × command transition table | `tests/unit/test_claim_lifecycle.py` | all 24 pairs; refused commands change nothing |
| Boundary tables | `tests/unit/test_settlement.py` | deductible and limit edges, to the cent |
| Property-based testing | `tests/property` | settlement invariants for any input (Hypothesis) |
| Stateful property testing | `tests/property/test_claim_state_machine.py` | random command sequences checked against a reference model |
| Repository contract tests | `tests/contract` | one suite runs on the in-memory fake and on SQLite, including lost-update detection |
| Consumer-driven contracts, versioned | `tests/contract/test_published_language.py` | the published message fits its schema and carries the approved payment exactly; the consumer accepts every valid message; a consumer registry blocks retiring a version someone reads, and publishing one nobody reads (v1 was retired this way) |
| Transactional outbox, failure injection | `tests/contract/test_outbox_contract.py`, `tests/integration/test_outbox_delivery.py`, `tests/property/test_outbox_machine.py` | a claim and its events are stored together or not at all; broker outages, crashes and restarts delay an approval but never lose it or pay it twice |
| BDD in the ubiquitous language | `tests/acceptance` | rules in the claims team's words (pytest-bdd) |
| Architecture tests | `tests/architecture` | context independence, inward-pointing layers, no I/O or clock in the domain (import-linter + AST) |
| Concurrency, real processes | `tests/concurrency`, `tests/integration/test_relay_lease.py`, `tests/contract/test_lease_contract.py` | eight processes racing for one claim on a SQLite file: one wins, the rest get a conflict; two relays never deliver an event twice or out of order; idle relays never starve commands of the write lock |
| Requirements traceability | `docs/rules.toml`, [`docs/traceability.md`](docs/traceability.md) | 25 business and design rules, each linked to the tests that prove it; a test fails if a rule has no test, a test names an unknown rule, or the matrix is stale |
| Mutation testing | nightly CI | how many injected bugs the tests kill, in the domain, application service and adapters (mutmut) |

The full strategy is in [docs/test-strategy.md](docs/test-strategy.md). An 18-lesson course on testing this domain, with an interactive claim simulator, is in [docs/course/index.html](docs/course/index.html) (built by `tools/build_course.py`).

## Results

- **293 tests, all passing** in about 8 s, 7 of them racing real processes on one SQLite file.
- **25 of 25 rules traced to tests**, at up to five levels each ([matrix](docs/traceability.md), [F-11](docs/findings.md)).
- **4 of 4 architecture contracts kept.** Each was proven to fail on an injected violation ([F-02](docs/findings.md)).
- **Mutation score 100%** over the domain, application service and adapters: 694 of 694 mutants killed. The domain alone started at 70%. The nightly job fails if one survives ([F-01, F-05, F-06, F-07, F-09, F-10, F-12, F-13](docs/findings.md)).

## Live test report

Every push to `main` and every nightly run publishes an **[Allure report](https://yuri-spizhovyi-mit.github.io/claims-domain-qa/)**.
Tests are grouped by the level they test at (unit, property, contracts, integration, acceptance,
architecture), failures are sorted into categories (architecture rule, contract, property
falsified, domain rule), and trend graphs carry over from one report to the next.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[test]"

pytest                                 # everything
pytest tests/property                  # property-based only
HYPOTHESIS_PROFILE=nightly pytest tests/property   # 5 000 examples per property
lint-imports                           # architecture contracts
mutmut run && mutmut results           # mutation testing
pytest --alluredir=allure-results && allure serve allure-results   # Allure report (needs the Allure CLI)
```

## Layout

```
src/claims_qa/
  shared/money.py          shared kernel
  policy/domain.py         Policy context
  claims/domain.py         Claim aggregate, events, settlement rule
  claims/ports.py          repository, coverage, publisher interfaces
  claims/application.py    use cases
  claims/adapters/         repositories (memory, SQLite), policy ACL, messaging
  payout/                  Payout context, message consumer
  contracts/               published-language JSON Schemas
  bootstrap.py             composition root
tests/  unit · property · contract · integration · acceptance · architecture
```

## How this differs from my other QA repos

The others test a system from outside: UI, API, events, MCP tools, LLM agents, smart contracts.
This one tests **the design itself**: the domain model, the boundaries between contexts, and
the quality of the tests.
