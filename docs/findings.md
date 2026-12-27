# Findings

Each finding says what was observed, how, and what is planned. Nothing is closed by deleting a test.

## F-01: Mutation baseline is 70% on the domain (2026-12-19), closed by F-05

`mutmut run` over `claims/domain.py`, `policy/domain.py` and `shared/money.py`, with the unit
and property suites: **178 of 253 mutants killed, 73 survived, 2 had no tests**. Measured with
fixed Hypothesis inputs, locally twice and in the nightly CI run; the first local run, with
random inputs, read 179 (see F-03).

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

## F-03: Random inputs made the mutation score wobble (2026-12-19)

The first local mutation run killed 179 mutants; the first nightly run on GitHub killed 178, with
no change to code or tests. The property tests drew random inputs, and one mutant is caught only
by some of them. A score that moves on its own can't gate anything.

**Fix.** A `mutation` Hypothesis profile: 100 examples, `derandomize=True`. Two local runs and the
nightly run all read 178 / 73. Depth comes from the separate deep property run (5 000 examples).

The same CI work turned up a cost problem: the nightly profile was set for the whole job, so every
one of the 253 mutants re-ran the property tests at 5 000 examples. The step had run for more than
10 minutes when it was cancelled; with the `mutation` profile the whole nightly job takes about
3.5 to 5.5 minutes, depending on the runner.

**Closed by F-05.** The example tests added there kill every mutant, and a run with random inputs
also reads 249 / 249, so no mutant depends on luck any more.

## F-04: The nightly summary reported 0 killed mutants (2026-12-19)

The first nightly summary read `Mutation score: 0 / 75`, while the mutmut log showed 178 killed.
`mutmut results` lists only mutants that were not killed unless given `--all true`, so the
summary counted none. Fixed in the workflow; the summary now reads
`Mutation score: 178 / 253 killed, 73 survived`.

A wrong metric teaches people to ignore the report. Check every new metric once
against its raw output before trusting it.

## F-05: Mutation score raised from 70% to 100% (2026-12-19)

The 75 survivors from F-01 fell into four groups, each with its own fix:

| Group | Survivors | Fix |
|---|---|---|
| A. Unpinned behaviour | ~45 | `tests/unit/test_rule_messages.py` asserts every rule's exact message; the transition table asserts `cannot <verb> a claim that is <state>`. |
| B. Real gaps | ~20 | Tests now check stored state as well as events (`payable`, `rejection_reason`, `adjuster`, the facts of a filed claim); `Money` from plain numbers, under a changed decimal context, in USD, and its comparison edges; cancellation on the first and last day. |
| C. Redundant code | 1 | `Policy` stored "cancelled" twice (`status`, `cancelled_on`). It now refuses to exist when they disagree, and `in_force_on` reads one fact. |
| D. Equivalent mutants | 2 | `Money.min` (`<=` vs `<` on a tie) and `Money.floor_at_zero` (`>=` vs `>` at zero) give equal values either way. Marked `# pragma: no mutate` with the reason beside them. |

**Result.** 249 of 249 killed, with fixed and with random inputs. The total fell from 253 because
the simplification and the two pragmas removed four mutants. Tests: 152 → 177.

**Gate.** The nightly job now fails if any mutant survives or has no tests.

**Lesson.** Before this, the suite had 152 passing tests over every rule. Mutation testing showed
that a third of the domain's small bugs would still have got through.

## F-06: Mutation testing widened to the application service and adapters (2026-12-19)

`source_paths` now also covers `claims/application.py`, `claims/adapters/` and `payout/`, and the
contract, integration and acceptance suites run against each mutant. First run: **539 of 581
killed (93%)**, in 19 seconds.

| Group | Survivors | Fix |
|---|---|---|
| No tests at all | 5 | `ClaimsService.withdraw` was never called. Integration test added, which also checks the claim was saved. |
| Real gaps | 9 | The bus could stop at the first internal event (`continue` → `break`) or store `None`; Payout's `payout_id`, `claim_id` and currency were never checked; no non-CAD claim was round-tripped through a repository. Tests added. |
| Messages and ids | 18 | Repository errors, `UnknownPolicy` and Payout errors now have their ids and text checked. An operator reading a log needs the id. |
| Equivalent | 10 | Letter case in SQL strings: SQLite ignores case in keywords and names. Those lines are marked `# pragma: no mutate`. |

**Result.** 547 of 547 killed. Tests: 177 → 189. The nightly gate now covers all of it.

## F-07: claims.claim_approved v2, rolled out as expand and contract (2026-12-19)

**Change.** v2 sends the amount as integer minor units (`amount_minor`) instead of a decimal
string, and adds `loss_type` and `adjuster`. Changing how the amount is written breaks v1 readers,
so it is a new major version with its own schema (`contracts/claim_approved.v2.json`).

**Rollout.** Claims publishes v1 and v2 of every approval (`PUBLISHED_VERSIONS = (1, 2)`). Payout
reads both and is idempotent per claim, so the pair makes one payout in either order.
`contracts/consumers.json` records that Payout reads `[1, 2]`.

**Tests.** Each version matches its schema; both versions of one approval describe the same
payment; the consumer accepts every valid message of each version; v1 and v2 reject each
other's messages; an unknown v3 is refused by name; Payout's registry entry matches its code.

**Proven to fail.** With `PUBLISHED_VERSIONS = (2,)` while Payout still reads v1, the suite fails
with `payout still reads claims.claim_approved v[1]`.

**Result.** 200 tests; mutation 589 of 589 killed, including the new v2 code.

**Done in F-10.** v1 retired in that order.

## F-08: A repository setting turned every run red (2026-12-26)

From the push of 332e8c4 (2026-12-19) on, every run on `main` failed: the push run and seven
nightly runs, each sending a "Run failed" mail. Tests, architecture rules and mutation testing
passed in every one. The only failing step was `actions/deploy-pages`, with
`Failed to create deployment (status: 404) ... Ensure GitHub Pages has been enabled`.

**Cause.** GitHub Pages is a repository setting, still off. The workflow treated "the report has
nowhere to go" as a failure of the build.

**Fix.** The report job first asks the API whether Pages is on. If it is off (404), the job
attaches the HTML report to the run as the `allure-report` artifact and raises a warning that says
how to turn Pages on; it deploys once Pages is on, with no further change. Any other API error
still fails the job, so a real deployment problem can't hide behind the warning.

**Lesson.** A red build should mean the product or the tests are broken. Seven red nights for a
setting teach people to ignore red.

## F-09: One broker outage could stop an approved claim from ever being paid (2026-12-26)

**Bug.** `ClaimsService` saved the claim, then published its events, as two steps. If publishing
failed in between, the claim was stored as approved but `claims.claim_approved` never reached
Payout. Retrying `assess` was refused (`cannot assess a claim that is approved`), so the claim
was stuck with nothing reporting it.

**Reproduced first.** A throwaway test against the old code made the broker fail once on publish:
stored status `approved`, payable `2500.00 CAD`, payouts `{}`, and the retry refused. All 200
existing tests passed throughout, because none of them made the broker fail.

**Fix: transactional outbox.**
- The repository stores a claim and its events in one transaction (an `outbox` table in SQLite,
  the same rule in memory). `events` is a required argument to `add` and `save`.
- `OutboxRelay` delivers pending events oldest first and marks each delivered only after
  publishing succeeded. On failure it stops (keeping order) and retries on the next run.
- The service runs the relay after each commit, so the normal path is still immediate, and a
  failed delivery no longer fails a command that has already committed.
- Delivery is at least once; Payout's idempotency per claim makes duplicates harmless.

**Tests.**
- Outbox contract on both adapters: events in order, nothing stored when a save is refused, every
  event type round-trips, the SQLite outbox survives a restart, and a test fails if a new event
  type can't be stored.
- Failure injection: broker outage, crash between publishing and marking, order on failure,
  restart with pending events.
- Hypothesis state machine with random commands, outages, crashes and restarts: at the end
  nothing is pending, each claim's events arrived in order, and each approved claim has exactly
  one payout. Passes at 5 000 examples.

**Proven to fail.** With the relay marking delivered before publishing, Hypothesis shrank the
failure to: broker down, claim filed, `ClaimFiled` lost.

**Result.** 227 tests; mutation 655 of 655 killed. Two equivalent mutants (the in-memory outbox's
id start and step) are marked; one redundant guard in event decoding was removed.

**Lesson.** A suite can test every rule and still miss what happens between two steps that look
like one. Inject the failure on purpose.

## F-10: claims.claim_approved v1 retired, consumer first (2026-12-26)

Two commits, in the order the registry tests enforce:

1. **Consumer.** Payout reads only v2 (`SUPPORTED_VERSIONS = {2}`) and `consumers.json` says `[2]`.
   v1 copies are *ignored*, not refused: Claims was still publishing v1, and a refusal raised in
   the consumer would have stalled the outbox relay (F-09) behind it. The v2 copy of the same
   approval makes the payout. An unknown future version is still refused by name.
2. **Producer.** `PUBLISHED_VERSIONS = (2,)`; the v1 translator and `claim_approved.v1.json` are
   removed.

**New rule.** `test_nothing_is_published_that_no_consumer_reads` completes the pattern: the old
test blocked retiring a version too early, this one blocks leaving a dead version behind. Proven
to fail by publishing v1 again: `claims.claim_approved v[1] is published but no consumer reads it`.

**Result.** 225 tests (v1-only and v1-versus-v2 tests removed, retired-copy and dead-version tests
added); mutation 623 of 623 killed.

**Kept on purpose.** Payout still ignores v1 copies. The outbox stores domain events and translates
them at delivery, so this project can no longer produce v1; with a real broker, old messages could
still be queued. Remove `RETIRED_VERSIONS` once no queue can hold a v1 message.

## F-11: Every rule is traced to the tests that prove it (2026-12-27)

**Gap.** The suite had 225 passing tests and a 100% mutation score, but no record of which
business rule each test proved. Mutation testing shows the tests notice changes to the code; it
can't show that a rule the business cares about has a test at all.

**Change.**
- `docs/rules.toml` lists 25 rules in the business's words, each with its context and the code
  that enforces it.
- Tests claim rules with `@pytest.mark.rule(...)`. Gherkin scenarios use tags like `@R-10`, which
  a `conftest.py` hook turns into the same mark. The rule-message table gives each row its own
  rule.
- `tools/traceability.py` collects the suite (without running it) and writes
  [`docs/traceability.md`](traceability.md). `tests/architecture/test_traceability.py` runs it
  with `--check`.
- The Allure report labels tests by context and rule (Behaviors tab).

**Proven to fail**, each on purpose:
- R-22's only mark removed: `R-22 has no test: A payout is for a positive amount and is sent once`.
- A mark changed to R-99: `unknown rule R-99 claimed by ...test_payout_cannot_be_sent_twice_or_be_zero`.
- A mark added without regenerating: `docs/traceability.md is out of date`.

**What the matrix shows.** No rule is untested. The thinnest are R-22 (one unit test) and R-03
(two unit tests). Filing rules (R-06) are proved only by unit tests, and delivery (R-23, R-24)
only above the unit level, which fits where those rules live.

**Trap found on the way.** mutmut copies only the folders in `also_copy` and does not create the
folder for a single file, so `docs/rules.toml` alone failed to copy. The whole `docs` folder is
copied instead.

**Second trap, seen in the live report.** Labelling each test with a context (`feature`) and a
rule (`story`) made Allure show Claims with 13 rules and Payout with 10, because it files every
story of a test under every feature of that test. Each rule is now its own top-level group.

**Result.** 226 tests; 25 of 25 rules traced; mutation 623 of 623 killed.

## F-12: Racing real processes on one SQLite file (2026-12-27)

**Question.** The version check and the outbox were proven on in-memory databases in one process.
Do they hold when separate processes, each with its own connection, share one SQLite file?

**What held.** Eight processes loaded the same claim and saved at once: one won, seven got
`ConcurrencyConflict`, and only the winner's event reached the outbox. The same happened with
eight processes filing one claim id. Four writers making 480 changes at once lost nothing.

**Defect 1: two relays.** Two relay processes draining one outbox delivered up to 200 duplicates
in a run, and 99 of those were a claim's `ClaimFiled` arriving *after* its `ReviewStarted`: a late
duplicate that would move a "latest state" consumer backwards. It was intermittent (0 in some
runs). A first measurement wrongly suggested the first copies were out of order; it judged each
relay's log separately. A single shared log showed the real problem.

*Fix:* a lease in the database (`outbox_lease`, taken with one conditional UPDATE). A relay takes
it before reading its batch, renews it before each event, stops if it is lost, and releases it in
`finally`. An expired lease can be taken, so a crashed relay doesn't block delivery for good.

**Defect 2: caused by the first fix.** Taking and releasing the lease on every idle poll meant two
write transactions per poll. Two tight-polling relays kept the write lock so busy that a writer
starting up waited past SQLite's 5 s default and failed with `database is locked`. In production
that is a claims command failing because the relays had nothing to do. *Fix:* an idle run only
reads (`pending(limit=1)`); the repository writes its lease row only if it is missing.

**Test defect found on the way.** That crashed writer never reached the starting barrier, so the
other processes waited forever and pytest hid the child's traceback: the suite hung. Workers now
always report (crash included), and the barrier has a 30 s timeout.

**Tests.**
- `tests/concurrency/` (new level, real spawned processes): racing reviewers, racing filings,
  concurrent writers, and two tight-polling relays with writers: each event exactly once, no
  stale `ClaimFiled`, nothing left pending. Stable over 8 consecutive runs.
- `tests/integration/test_relay_lease.py` forces the dangerous interleavings in one process:
  relay B runs inside relay A's publish; a relay loses its lease mid-run; the batch is read under
  the lease; an idle relay writes nothing; the default lease is exactly 30 s.
- `tests/contract/test_lease_contract.py`: one holder, renewal, expiry (strictly after), release
  only by the holder, shared across SQLite connections, on both adapters.

**Proven to fail.** Without the lease, the in-process test receives `[ClaimFiled, ReviewStarted,
ClaimFiled, ReviewStarted]`. Without the idle check, `an idle run takes no lease, so it writes
nothing` fails. The multi-process test caught the two-relay bug in only 1 of 3 runs, and missed the
idle-write defect in 4 of 4 runs on a quiet machine: it is a load check, and the deterministic tests
are the proof.

**Kept out of mutation runs.** `tests/concurrency` spawns processes and takes seconds; the
deterministic tests cover the same code. One survivor showed a real gap: nothing proved the batch
was read under the lease (now tested). Three were equivalent and are marked.

**Result.** 257 tests; mutation 663 of 663 killed; rule R-24 now includes "with several relays
running".

## F-13: Two rules held only at construction (2026-12-27)

**Starting point.** The traceability matrix (F-11) showed R-22 (a payout is positive and sent once)
proved by one unit test, and R-03 (a valid policy) by two.

**Probe before adding tests.** The checks run when a policy or payout is built were right, but
nothing kept them true afterwards:

| Way round the rule | Before |
|---|---|
| The caller edits the limits dict it passed in | the policy's fire limit became -5.00 CAD |
| `policy.limits[...] = ...`, `policy.deductible = -1`, an end date before the start | allowed |
| Reset a sent payout's status and call `send()` again | **sent twice** (R-22 broken) |
| `payout.amount = 0` | allowed |

The first needs no misuse at all: a tool reusing one dict as a template for several policies would
silently change all of them. The acceptance tests themselves edited a policy after building it,
bypassing validation.

**Fix.** `Policy` and `Payout` are frozen dataclasses. A policy keeps a read-only copy of its
limits. `cancel` and `send` are the only state changes. Any other change means building a new
object with `dataclasses.replace`, which is validated again; the acceptance step now does that.

**Tests** (12 of them failed on the old code, all for the reasons above):
- R-03: accepted edges (one-day policy, zero deductible, one-cent limit, a USD policy); refused
  edges with their exact message (a cent below zero, a bad limit after a good one, a second limit
  in another currency); the dict, each field and the limits mapping can't be changed; a replaced
  policy is validated again.
- R-22: one cent to a million accepted; zero and minus a cent refused; status, amount and ids
  can't be edited, and a sent payout stays sent; a message that breaks the schema with a zero or
  negative amount pays nothing.
- Property tests with an oracle: a policy or payout is built exactly when an independent
  statement of its rule holds, for random dates, amounts, currencies and limits; a payout asked to
  send up to 20 times sends once.

**Result.** R-03 is proved by 10 tests (was 2), R-22 by 9 (was 1). 293 tests; mutation 694 of
694 killed.

**Open questions for the business, not changed here.** The code accepts both of these, and a
claims handler should decide whether it should:
- a policy with **no limits** (it covers nothing);
- a deductible **at or above every limit** (no claim could ever be paid).
