"""Builds docs/course/index.html: lessons on testing this domain. Run: python tools/build_course.py"""

from html import escape as e
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

L = []  # lessons: dict(id, title, point, why, steps, code=[(file, snippet)], run, exercise)


def lesson(**kw):
    L.append(kw)


lesson(
    id="setup", title="Set up the project and its repository",
    point="Every lesson runs real tests, so first get the code, a virtual environment and a GitHub repository.",
    why="A test you cannot run is an opinion. Setting up once, the same way CI does, means every result in the later lessons is one you saw yourself.",
    steps=[
        "Create an empty repository named <b>claims-domain-qa</b> on GitHub. Leave README, .gitignore and licence unticked: the project already has them, and a non-empty repository makes the first push fail.",
        "Connect your local copy to it: <code>git remote add origin</code> tells git where “origin” lives.",
        "Push the first commit: <code>git push -u origin main</code>. The <code>-u</code> makes <code>main</code> track <code>origin/main</code>, so later you just type <code>git push</code>.",
        "Make a virtual environment so the tools of this project never mix with another’s.",
        "Install the project in editable mode with its test extras. Editable (<code>-e</code>) means a change in <code>src/</code> is picked up without reinstalling.",
        "Run everything once. You should see <b>293 passed</b>. That is your baseline: from now on, every red test is something you changed.",
    ],
    code=[("terminal", """git remote add origin https://github.com/<you>/claims-domain-qa.git
git push -u origin main

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\\Scripts\\activate
pip install -e ".[test]"
pytest -q                        # 293 passed""")],
    run="pytest -q",
    exercise="Open <code>pyproject.toml</code> and find the <code>[project.optional-dependencies]</code> table. Name the tool behind each line, and the lesson you expect to use it in.",
)

lesson(
    id="domain", title="Learn the domain before you test it",
    point="Tests in DDD are written in the business’s words. Learn the three contexts and the one rule that matters most.",
    why="The most expensive bug is a test that checks the wrong rule perfectly. In DDD the model is built from the language of domain experts, the <i>ubiquitous language</i>, so the tests must use it too. If a claims handler cannot read a test name, the test is probably about the code, not the business.",
    steps=[
        "<b>Policy</b> context: what the insurer promised. Period, a limit per peril (fire, water, theft, storm), one deductible, cancellation.",
        "<b>Claims</b> context: the <code>Claim</code> aggregate. It moves <i>filed → under review → approved → paid</i>, or ends <i>rejected</i> or <i>withdrawn</i>.",
        "<b>Payout</b> context: pays approved claims. It knows claims only from a message, never from their code.",
        "The <b>settlement rule</b>: payable = min(claimed, limit) − deductible. If nothing is payable, the claim is rejected with a reason.",
        "Notice the translation: Policy says <i>water</i>, Claims says <i>water damage</i>. Two words for one thing is normal between contexts. An <b>anti-corruption layer</b> (ACL) maps them in one place.",
        "Try the simulator at the top of this page: file a claim, review it, assess it, and watch which events it records.",
    ],
    code=[("src/claims_qa/claims/domain.py", """def settle(claimed: Money, terms: CoverageTerms) -> tuple[Money, str | None]:
    if not terms.in_force:
        return Money.zero(claimed.currency), "policy not in force on the incident date"
    if terms.limit is None:
        return Money.zero(claimed.currency), "loss type not covered by the policy"
    payable = (claimed.min(terms.limit) - terms.deductible).floor_at_zero()
    if payable.is_zero:
        return payable, "loss does not exceed the deductible"
    return payable, None""")],
    run="python -c \"import claims_qa.claims.domain as d; print(list(d.ClaimStatus))\"",
    exercise="Using only the rule, work out the payable amount for a 12 000 CAD water claim on a policy with a 10 000 limit and a 500 deductible. Then check it in the simulator.",
)

lesson(
    id="value-objects", title="Value objects: test equality, immutability and their own rules",
    point="A value object is defined by its value. Test that two equal values are equal, that nothing can change one, and that it refuses invalid values.",
    why="<code>Money</code> is used in every rule of every context. A bug here (float rounding, adding CAD to USD) spreads everywhere and is hard to trace. Value objects are also the cheapest thing to test: no setup, no state.",
    steps=[
        "<b>Equality by value:</b> <code>Money.of(\"10.00\") == Money.of(10)</code>, but they are two objects.",
        "<b>Immutability:</b> assigning to <code>amount</code> must raise. The dataclass is <code>frozen=True</code>.",
        "<b>Self-validation:</b> a value object can’t exist in an invalid state. Bad currency codes and NaN are refused at construction.",
        "<b>Domain arithmetic:</b> rounding is <i>half-even</i> (banker’s rounding) to the cent, and mixing currencies raises <code>CurrencyMismatch</code>.",
        "Use <code>@pytest.mark.parametrize</code> for the invalid inputs: one test, many cases, each reported on its own.",
    ],
    code=[("tests/unit/test_money.py", """def test_never_mixes_currencies():
    with pytest.raises(CurrencyMismatch):
        Money.of(1, "CAD") + Money.of(1, "USD")

@pytest.mark.parametrize("code", ["cad", "CA", "CADX", "C4D", ""])
def test_rejects_bad_currency_codes(code):
    with pytest.raises(ValueError):
        Money.of(1, code)

def test_rounds_to_cents_half_even():
    assert Money.of("0.125").amount == Decimal("0.12")
    assert Money.of("0.135").amount == Decimal("0.14")""")],
    run="pytest tests/unit/test_money.py -v",
    exercise="Add a parametrised case proving <code>Money.of(\"1\", \"USD\") != Money.of(\"1\", \"CAD\")</code>. Should it be <i>not equal</i> or should it raise? Decide, write the test, and justify it in the test name.",
)

lesson(
    id="aggregates", title="Aggregates: Given, When, Then on domain events",
    point="Test an aggregate by what it records, its domain events, not by its private fields.",
    why="An aggregate guards its business rules. Its observable output is the events it records: <code>ClaimFiled</code>, <code>ClaimApproved</code>, and so on. Tests that assert on events survive refactoring of the internals, and read like the business: “given an approved claim, when payment is confirmed, then ClaimPaid”.",
    steps=[
        "<b>Given</b>: build a claim in the state you need with a <b>test data builder</b>. The builder only calls public methods (<code>file → start_review → assess</code>). It never sets <code>status</code> directly, so every claim a test sees is one the real code could produce.",
        "The builder calls <code>pull_events()</code> once the set-up is done, so the history doesn’t leak into the assertion.",
        "<b>When</b>: send one command.",
        "<b>Then</b>: assert the exact list of events, or that the command was refused <i>and nothing changed</i>.",
        "Name only what matters to the test: <code>a_claim().claiming(5000).in_state(UNDER_REVIEW)</code>. Everything else has a valid default.",
        "<b>Test the rule for the object’s whole life, not only its constructor.</b> Policy and Payout checked their rules when built, and every test passed. A probe then showed a policy whose limits changed when the caller edited the dict it had passed in, and a sent payout that could have its status reset and be <i>sent again</i>. Both are now frozen, with <code>cancel</code> and <code>send</code> as the only ways to change status (finding F-13). Tests try each way round: editing the dict, reassigning each field, sending a hundred times.",
    ],
    code=[("tests/builders.py", """def build(self) -> Claim:
    \"\"\"Reach the target state through the public API, never by setting fields.\"\"\"
    claim = Claim.file(self.claim_id, self.policy_id, self.loss_type,
                       self.incident_date, self.reported_date, self.claimed)
    if self.target is not ClaimStatus.FILED:
        claim.start_review("adj-1")
        ...
    claim.pull_events()  # history is set-up, not what the test asserts
    return claim"""),
          ("tests/unit/test_claim_lifecycle.py", """def test_approval_pays_claimed_minus_deductible(self):
    claim = a_claim().claiming(5000).in_state(S.UNDER_REVIEW).build()      # Given
    claim.assess(terms(limit=cad(10000), deductible=cad(500)))             # When
    assert claim.pull_events() == [ClaimApproved("C-1", "POL-1", cad(4500))]  # Then""")],
    run="pytest tests/unit/test_claim_lifecycle.py -v",
    exercise="Write <code>test_withdrawn_claim_records_no_payable</code>: given a claim under review, when it is withdrawn, then exactly <code>[ClaimWithdrawn(\"C-1\")]</code> is recorded and <code>payable</code> is still <code>None</code>.",
)

lesson(
    id="transitions", title="The transition table: every state, every command",
    point="List the allowed moves once. Test that each one works, and that every other pair is refused with no side effect.",
    why="Hand-written lifecycle tests cover the paths someone thought of. A table covers all of them: 6 states × 4 commands = 24 cases from a dozen lines. A refused command must not change state or record an event. That half of the rule is the one most suites forget.",
    steps=[
        "Write the commands as a dict of small lambdas.",
        "Write <code>ALLOWED</code> as a set of (state, command) pairs. This set <i>is</i> the specification, and a claims handler can review it.",
        "Parametrise over every state and every command.",
        "Allowed: exactly one event. Not allowed: <code>InvalidTransition</code>, the same status as before, and no events.",
    ],
    code=[("tests/unit/test_claim_lifecycle.py", """ALLOWED = {
    (S.FILED, "start_review"), (S.FILED, "withdraw"),
    (S.UNDER_REVIEW, "assess"), (S.UNDER_REVIEW, "withdraw"),
    (S.APPROVED, "mark_paid"),
}

@pytest.mark.parametrize("state", list(S))
@pytest.mark.parametrize("command", list(COMMANDS))
def test_transition_table(state, command):
    claim = a_claim().in_state(state).build()
    if (state, command) in ALLOWED:
        COMMANDS[command](claim)
        assert len(claim.pull_events()) == 1
    else:
        with pytest.raises(InvalidTransition):
            COMMANDS[command](claim)
        assert claim.status is state, "a refused command must not change state"
        assert claim.pull_events() == []""")],
    run="pytest tests/unit/test_claim_lifecycle.py -k transition_table -v",
    exercise="The business adds a rule: a rejected claim can be <b>reopened</b> back to under review. Add <code>reopen</code> to <code>COMMANDS</code> and <code>ALLOWED</code> <i>first</i>, watch the tests fail, then implement <code>Claim.reopen()</code> until they pass.",
)

lesson(
    id="boundaries", title="Boundary values for a domain service",
    point="Business rules break at their edges. Test each edge, one cent on each side.",
    why="<code>settle</code> has two edges: the deductible and the limit. The classic bugs are <code>&lt;</code> instead of <code>&lt;=</code> and an off-by-one-cent. A table of examples at 499.99, 500.00, 500.01, 9 999.99, 10 000.00 and 10 000.01 catches both, and reads like a page from the claims manual.",
    steps=[
        "For each edge, pick just below, exactly on, and just above.",
        "Write the expected payable <i>and</i> the expected reason. A wrong reason is a bug, even when the amount is right.",
        "Add the special cases separately: zero deductible, an uncovered loss type, a policy not in force.",
        "Check which rule wins when two apply. Here, “not in force” comes before “not covered”.",
    ],
    code=[("tests/unit/test_settlement.py", """@pytest.mark.parametrize("claimed, expected_payable, expected_reason", [
    ("499.99",   "0.00",    "loss does not exceed the deductible"),
    ("500.00",   "0.00",    "loss does not exceed the deductible"),
    ("500.01",   "0.01",    None),
    ("10000.00", "9500.00", None),
    ("10000.01", "9500.00", None),   # capped at the limit
])
def test_boundaries(claimed, expected_payable, expected_reason):
    payable, reason = settle(cad(claimed), terms(limit=LIMIT, deductible=DED))
    assert payable == cad(expected_payable)
    assert reason == expected_reason""")],
    run="pytest tests/unit/test_settlement.py -v",
    exercise="Use the simulator to find the smallest claim that is approved when the deductible is 750. Add that row and the row one cent below it to the table.",
)

lesson(
    id="properties", title="Property-based testing: rules for every input",
    point="Instead of picking examples, state what must always be true and let Hypothesis search for a counter-example.",
    why="Examples test what you thought of. Properties test what you didn’t. Hypothesis generates hundreds of inputs, and when one fails it <i>shrinks</i> it to the smallest failing case, so the report is a minimal example rather than a random one.",
    steps=[
        "Write <b>strategies</b> that generate valid domain values: <code>positive_money</code>, <code>coverage_terms()</code>. Build values from cents, so they are always valid <code>Money</code>.",
        "State properties in business words: <i>never pays more than claimed or the limit</i>, <i>never negative</i>, <i>rejected exactly when nothing is payable</i>.",
        "<b>Metamorphic</b> properties compare two runs: claiming more never pays less, and a bigger deductible never pays more.",
        "Prefer <i>building</i> the case you want over filtering random ones with <code>assume()</code>. This project hit Hypothesis’s <code>filter_too_much</code> health check and fixed it by constructing <i>deductible &lt; limit ≤ claimed</i> directly.",
        "Use profiles: 100 examples locally, 300 derandomised in CI (the same inputs every run, so no flaky builds), 5 000 nightly.",
    ],
    code=[("tests/property/test_settlement_properties.py", """@given(positive_money, coverage_terms())
def test_never_pays_more_than_claimed_or_the_limit(claimed, terms):
    payable, _ = settle(claimed, terms)
    assert payable <= claimed
    if terms.limit is not None:
        assert payable <= terms.limit

@given(positive_money, positive_money, coverage_terms())
def test_claiming_more_never_pays_less(a, b, terms):
    lo, hi = (a, b) if a <= b else (b, a)
    assert settle(lo, terms)[0] <= settle(hi, terms)[0]""")],
    run="HYPOTHESIS_PROFILE=nightly pytest tests/property/test_settlement_properties.py",
    exercise="Break the rule on purpose: in <code>settle</code>, drop <code>.floor_at_zero()</code>. Run the properties and read the shrunk counter-example Hypothesis prints. Restore the line.",
)

lesson(
    id="stateful", title="Stateful testing: random journeys through the lifecycle",
    point="Let Hypothesis drive a claim with random command sequences and check it against a tiny reference model after every step.",
    why="Some bugs need a sequence: review, withdraw, then pay. A <code>RuleBasedStateMachine</code> explores those sequences, and <b>invariants</b> are checked after every step, not just at the end.",
    steps=[
        "Each <code>@rule</code> is one command. A <code>@precondition</code> stops commands before a claim exists.",
        "A small <b>reference model</b>, a dict of state → next state, says what each command should do. It is far simpler than the real aggregate, which is the point.",
        "<b>Invariants</b>: the status matches the model; terminal states never change; exactly one event per state change; the approved amount never exceeds the claim.",
        "When it fails, Hypothesis prints the shortest sequence of steps that reproduces the bug, ready to paste into a regular test.",
    ],
    code=[("tests/property/test_claim_state_machine.py", """MODEL = {
    "start_review": {S.FILED: S.UNDER_REVIEW},
    "withdraw": {S.FILED: S.WITHDRAWN, S.UNDER_REVIEW: S.WITHDRAWN},
    "mark_paid": {S.APPROVED: S.PAID},
}

@invariant()
def terminal_states_are_final(self):
    for i, s in enumerate(self.history):
        if s in TERMINAL:
            assert all(t is s for t in self.history[i:]), self.history

@invariant()
def one_event_per_state_change(self):
    changes = sum(1 for a, b in zip(self.history, self.history[1:]) if a is not b)
    if self.history:
        assert len(self.events) == changes + 1  # +1 for ClaimFiled""")],
    run="pytest tests/property/test_claim_state_machine.py -v",
    exercise="Introduce a bug: let <code>withdraw()</code> also be allowed from APPROVED. Which invariant fails first, and what is the shortest sequence Hypothesis finds?",
)

lesson(
    id="repositories", title="Repository contract tests: make the fake trustworthy",
    point="Run one test suite against every repository adapter. If the in-memory fake passes the same contract as SQLite, fast tests that use the fake can be trusted.",
    why="Fakes make unit and acceptance tests fast. But a fake that behaves differently from real storage is a lie: tests pass and production fails. The classic case is a fake that returns the stored object itself, so changes “persist” without <code>save()</code>.",
    steps=[
        "A parametrised fixture yields each adapter: <code>params=[\"memory\", \"sqlite\"]</code>. Every test runs twice.",
        "Round-trip every lifecycle state and compare with dataclass equality, which checks every field.",
        "Check that <code>get()</code> returns a <b>copy</b>: change the loaded claim without saving, then load again.",
        "Check <b>optimistic concurrency</b>: Alice and Bob load version 1, Alice saves, and Bob’s save must raise <code>ConcurrencyConflict</code>. That is the lost-update problem.",
        "Check money keeps exact cents through serialisation.",
    ],
    code=[("tests/contract/test_repository_contract.py", """@pytest.fixture(params=["memory", "sqlite"])
def repo(request):
    if request.param == "memory":
        yield InMemoryClaimRepository()
    else:
        conn = sqlite3.connect(":memory:")
        yield SqliteClaimRepository(conn)
        conn.close()

def test_lost_update_is_detected(repo):
    repo.add(a_claim().build())
    alice, bob = repo.get("C-1"), repo.get("C-1")
    alice.start_review("alice"); repo.save(alice)
    bob.withdraw()
    with pytest.raises(ConcurrencyConflict):
        repo.save(bob)""")],
    run="pytest tests/contract/test_repository_contract.py -v",
    exercise="Break the fake: delete the version check from <code>InMemoryClaimRepository.save</code>. Which contract test now fails for the memory adapter while SQLite still passes, and what production bug would the fake have hidden?",
)

lesson(
    id="contracts", title="Contracts between contexts: the published language",
    point="Contexts talk through versioned messages, each with a JSON Schema. The producer proves it sends only valid messages, the consumer proves it accepts every valid one, and a registry decides when a version may come and go.",
    why="Claims and Payout are deployed and changed separately. If Claims changes how the amount is written, Payout breaks in production. A <b>consumer-driven contract</b> makes both teams test against the same agreement and fail in CI instead. This project went through a full breaking change: v1 sent the amount as a decimal string, v2 as integer cents plus <code>loss_type</code> and <code>adjuster</code>. Both were published side by side, then v1 was retired in two commits (findings F-07, F-10).",
    steps=[
        "Only events other contexts need are published. <code>ClaimFiled</code> and <code>ClaimPaid</code> stay inside Claims, and a test proves it.",
        "<b>Producer side</b>: generate approvals with Hypothesis, translate them into every published version, validate each against its schema, and check the message carries the approved payment exactly.",
        "<b>Consumer side</b>: generate every message the schema allows and feed it to <code>PayoutService</code>. The generator is validated too, so it can’t drift outside the contract.",
        "<b>Breaking shapes are refused</b>: string cents, zero, an unknown loss type, a missing adjuster, and the old v1 amount shape.",
        "<b>Expand</b>: publish old and new side by side. Payout is idempotent per claim, so both copies of one approval make one payout.",
        "<b>Contract, consumer first</b>: Payout moved to v2 and changed its line in <code>contracts/consumers.json</code> to <code>[2]</code>. It <i>ignores</i> v1 copies rather than refusing them; refusing would stall the outbox relay while Claims still sends v1. An unknown future version is still refused.",
        "<b>Then the producer</b>: Claims removed v1 from <code>PUBLISHED_VERSIONS</code>, with its code and schema. Two registry tests guard the order: one fails if a version someone reads is dropped (<i>payout still reads … v[1]</i>), the other if a version nobody reads is still published (<i>v[1] is published but no consumer reads it</i>).",
    ],
    code=[("src/claims_qa/contracts/consumers.json", """{
  "consumers": {
    "payout": {"claims.claim_approved": [2]}
  }
}"""),
          ("tests/contract/test_published_language.py", """def test_every_version_a_consumer_reads_is_still_published():
    for consumer, reads in CONSUMERS.items():
        for message_type, versions in reads.items():
            missing = set(versions) - set(messaging.PUBLISHED_VERSIONS)
            assert not missing, f"{consumer} still reads {message_type} v{sorted(missing)}"

def test_nothing_is_published_that_no_consumer_reads():
    read = {v for reads in CONSUMERS.values() for v in reads.get("claims.claim_approved", [])}
    unread = set(messaging.PUBLISHED_VERSIONS) - read
    assert not unread, f"claims.claim_approved v{sorted(unread)} is published but no consumer reads it\"""")],
    run="pytest tests/contract/test_published_language.py -v",
    exercise="Read the two commits that retired v1 (<code>git log --oneline -- src/claims_qa/contracts</code>). Then plan v3, which adds an optional <code>currency_rate</code>: is it a new major version under this schema (<code>additionalProperties: false</code>)? List the commits, in order, with the registry change in each, and say which test would fail if you skipped a step.",
)

lesson(
    id="outbox", title="Delivery under failure: the transactional outbox",
    point="Saving a claim and publishing its events are two steps. Test what happens when the second one fails, and make the design survive it.",
    why="This project used to save the claim, then publish. One broker outage at the wrong moment left a claim stored as approved, 2 500 CAD payable, that Payout never heard of; retrying was refused because the claim was already approved. Nobody would be told, and the policyholder would never be paid. Every test passed, because no test made the broker fail (finding F-09).",
    steps=[
        "<b>Reproduce first.</b> A characterization test made the broker fail once on publish and showed the stuck claim on the old code. Only then change the design.",
        "<b>Store events with the claim.</b> The repository writes the claim and its events into an <code>outbox</code> table in one transaction. <code>events</code> is a required argument, because forgetting it is the bug.",
        "<b>Deliver from the outbox.</b> <code>OutboxRelay</code> publishes the oldest pending event, then marks it delivered. On any failure it stops, so order is kept, and tries again next run.",
        "<b>Accept duplicates, not losses.</b> A crash after publishing but before marking means the event is sent again. That is <i>at least once</i> delivery; Payout is idempotent, so one payout still results.",
        "<b>Test the storage contract on both adapters</b>: events in order, nothing stored when a save is refused, every event type round-trips, and the SQLite outbox survives a restart.",
        "<b>Inject each failure on purpose</b>: broker down, crash before marking, order on failure, restart with pending events.",
        "<b>Then let Hypothesis combine them.</b> A state machine runs random commands with random outages, crashes and restarts. At the end, with the broker healthy, nothing is pending, each claim’s events arrived in order, and each approved claim has exactly one payout.",
        "<b>Prove the property bites.</b> Swapping two lines in the relay (mark delivered, <i>then</i> publish) made Hypothesis fail with the shortest story: broker down, claim filed, <code>ClaimFiled</code> gone for good.",
    ],
    code=[("src/claims_qa/claims/application.py", """def run_once(self) -> int:
    delivered = 0
    for record_id, event in self._outbox.pending():
        try:
            self._publisher.publish([event])
            self._outbox.mark_delivered(record_id)   # only after publishing worked
        except Exception as exc:  # the command already committed; never fail it here
            self.last_error = exc
            return delivered                          # stop: keep the order
        delivered += 1
    self.last_error = None
    return delivered"""),
          ("tests/property/test_outbox_machine.py", """def teardown(self):
    self.broker.up = True
    while self.relay.run_once():
        pass
    assert self.outbox.pending() == [], "everything committed is delivered in the end"
    ...
    approved = {cid for cid, ev in self.expected.items() if "ClaimApproved" in ev}
    assert set(self.payouts.payouts) == approved, "one payout per approved claim, no more\"""")],
    run="pytest tests/contract/test_outbox_contract.py tests/integration/test_outbox_delivery.py tests/property/test_outbox_machine.py -v",
    exercise="Swap the two lines inside the <code>try</code> in <code>OutboxRelay.run_once</code> and run the state machine. Read the shrunk failing sequence and explain, in claims terms, what a policyholder would experience. Restore the lines. Then change <code>return delivered</code> to <code>continue</code>: which guarantee breaks now, and which test catches it?",
)

lesson(
    id="concurrency", title="Concurrency: real processes, one database",
    point="Logic proven in one process can still fail when several processes share a database. Race real processes against a real file, then turn each race you find into a deterministic test.",
    why="The version check and the outbox were proven on an in-memory database in one process. In production, several workers and at least two relays share one database. Racing them found two defects that no single-process test could: two relays sent up to 200 duplicates per run, 99 of them a claim\u2019s <code>ClaimFiled</code> arriving after its <code>ReviewStarted</code>; and the first fix made idle relays hold SQLite\u2019s write lock so often that commands failed with <i>database is locked</i> (finding F-12).",
    steps=[
        "<b>Explore before asserting.</b> A throwaway script raced 8 processes on one SQLite file and printed what happened. The version check held: one winner, seven conflicts, only the winner\u2019s event stored.",
        "<b>Measure the right thing.</b> A first measurement suggested events went out of order; it checked each relay\u2019s log separately, which can\u2019t show order. One shared log showed the real problem: late duplicates, an old event arriving after a newer one.",
        "<b>Fix with a lease.</b> A relay takes a short, renewable lease in the database before delivering, reads its batch while holding it, renews it before every event, and stops if it is lost. A crashed holder\u2019s lease expires.",
        "<b>Make a race deterministic.</b> Random races found the bug about one run in three. So the proof is an in-process test that runs relay B <i>inside</i> relay A\u2019s publish call. It fails every time without the lease.",
        "<b>Expect your fix to have a cost.</b> Taking the lease on every idle poll meant two writes per poll. Tight-polling relays starved a writer, which failed after SQLite\u2019s 5-second wait. An idle relay now only reads.",
        "<b>Never let a test hang.</b> The crashed writer never reached the starting barrier, so the others waited forever and pytest hid the traceback. Workers now always report, and the barrier has a timeout.",
        "<b>Keep the slow tests out of mutation runs.</b> Process tests take seconds; mutmut runs the deterministic tests, which cover the same code. All 663 mutants are killed.",
    ],
    code=[("tests/integration/test_relay_lease.py", """def test_a_second_relay_delivers_nothing_while_the_first_is_publishing(outbox):
    broker = Broker()
    b = OutboxRelay(outbox, broker, owner="B")
    b_delivered = []

    def b_runs_once_mid_publish():
        if not b_delivered:
            b_delivered.append(None)
            b_delivered[0] = b.run_once()

    broker.during_publish = b_runs_once_mid_publish
    a = OutboxRelay(outbox, broker, owner="A")

    assert a.run_once() == 2
    assert broker.received == [FILED, REVIEW], "no duplicate, no stale ClaimFiled after the review"
    assert b_delivered == [0], "B found the lease taken and backed off\""""),
          ("tests/concurrency/test_sqlite_processes.py", """@pytest.mark.rule("R-17", "R-23")
def test_of_racing_reviewers_exactly_one_wins(db):
    repo = SqliteClaimRepository(sqlite3.connect(db))
    claim = workers.new_claim("C-1")
    repo.add(claim, claim.pull_events())

    assert Counter(race(workers.review, db, RACERS)) == {"won": 1, "conflict": RACERS - 1}
    assert pending_types(db) == ["ClaimFiled", "ReviewStarted"], "only the winner's event is stored\"""")],
    run="pytest tests/concurrency tests/integration/test_relay_lease.py tests/contract/test_lease_contract.py -v",
    exercise="In <code>OutboxRelay.run_once</code>, move the line that reads the batch (<code>self._outbox.pending()</code> in the <code>for</code>) so it happens <i>before</i> the first <code>acquire_lease</code>. Which test fails, and what would a consumer see in production? Restore it. Then explain why <code>test_two_relay_processes_deliver_each_event_once_and_in_order</code> alone is not enough proof of the lease.",
)

lesson(
    id="integration", title="Integration through the composition root",
    point="Wire all three contexts with the real bootstrap and run whole business flows, on both storage adapters.",
    why="Each piece can pass alone and still be wired wrong: the ACL maps the wrong peril, or the bus never reaches Payout. A few end-to-end flows through <code>bootstrap.build()</code> catch wiring errors. Keep them few, because the rules are already tested lower down.",
    steps=[
        "<code>bootstrap.py</code> is the only module that sees every context. Tests build the app through it, exactly as production would.",
        "Happy path: file → review → assess → payout scheduled → payout sent → payment confirmed. Check the event order.",
        "Rejected claim: no payout appears.",
        "Unknown policy: the error is reported, never guessed.",
        "Duplicate payment confirmation: no new events are published.",
    ],
    code=[("tests/integration/test_end_to_end_flow.py", """def test_approved_claim_flows_to_a_payout_and_back(app):
    app.claims.file_claim("C-1", "POL-1", LossType.WATER_DAMAGE,
                          date(2026, 6, 1), date(2026, 6, 2), cad(3000))
    app.claims.start_review("C-1", "adj-1")
    app.claims.assess("C-1")
    payout = app.payouts.payouts["C-1"]
    assert payout.amount == cad(2500)
    app.claims.confirm_payment("C-1", payout.send())
    assert [type(e).__name__ for e in app.bus.events] == [
        "ClaimFiled", "ReviewStarted", "ClaimApproved", "ClaimPaid"]""")],
    run="pytest tests/integration -v",
    exercise="Add a flow where the policy is cancelled before the incident date. Which context should own that check, and does your test prove it?",
)

lesson(
    id="bdd", title="BDD in the ubiquitous language",
    point="Write the rules a claims handler would recognise as Gherkin scenarios, and run them against the real application.",
    why="Gherkin is useful when people outside engineering read the scenarios. Here they double as living documentation of the settlement rules. A Scenario Outline turns the rejection reasons into one readable table.",
    steps=[
        "A <b>Background</b> sets up the policy once for every scenario.",
        "Steps use the domain’s words: <i>files a claim</i>, <i>an adjuster assesses it</i>, <i>approved for</i>. Not <i>clicks</i> or <i>posts</i>.",
        "Step functions are thin: they call <code>ClaimsService</code> and assert. No business logic in step code.",
        "These run on SQLite through <code>bootstrap.build(\"sqlite\")</code>, so they also exercise the real adapter.",
    ],
    code=[("tests/acceptance/features/claim_settlement.feature", """Scenario Outline: Claims that are not paid say why
  When the holder files a "<loss>" claim for <amount> CAD on <date>
  And an adjuster assesses it
  Then the claim is rejected because "<reason>"
  And no payout is scheduled

  Examples:
    | loss         | amount  | date       | reason                                   |
    | theft        | 3000.00 | 2026-06-01 | loss type not covered by the policy      |
    | water_damage | 500.00  | 2026-06-01 | loss does not exceed the deductible      |
    | water_damage | 3000.00 | 2027-01-01 | policy not in force on the incident date |""")],
    run="pytest tests/acceptance -v",
    exercise="Write a scenario for a storm claim on a policy that covers storm up to 5 000 with a 1 000 deductible and a 7 000 loss. Add only the Background line you need.",
)

lesson(
    id="architecture", title="Architecture tests: keep the boundaries honest",
    point="The DDD boundaries are rules, so test them. A pull request that couples two contexts, or does I/O in the domain, fails.",
    why="DDD codebases rarely collapse in one go. They erode one convenient import at a time. import-linter turns the context map into contracts; small AST checks cover what it can’t express, such as reading the clock.",
    steps=[
        "<b>Independence</b>: Policy, Claims and Payout don’t import each other. The one allowed exception is the ACL, listed by name.",
        "<b>Layers</b>: in Claims, adapters → application → ports → domain. Imports only point inward.",
        "<b>No I/O in domains</b>: no <code>sqlite3</code>, <code>json</code>, <code>os</code> or <code>logging</code> in any domain module.",
        "<b>No hidden inputs</b>: an AST scan forbids <code>date.today()</code>, <code>datetime.now()</code>, <code>random</code> and <code>uuid</code> in domain code. Time and ids are passed in, so rules stay deterministic.",
        "<b>Prove each rule fails.</b> This project injected <code>from claims_qa.policy.domain import Peril</code> and <code>import json</code> into the claims domain: two contracts broke, then the change was reverted (finding F-02).",
    ],
    code=[("pyproject.toml", """[[tool.importlinter.contracts]]
name = "Bounded contexts are independent (only adapters and bootstrap may cross)"
type = "independence"
modules = ["claims_qa.policy", "claims_qa.payout", "claims_qa.claims"]
ignored_imports = ["claims_qa.claims.adapters.policy_acl -> claims_qa.policy.domain"]

[[tool.importlinter.contracts]]
name = "Claims is layered: adapters > application > ports > domain"
type = "layers"
layers = ["claims_qa.claims.adapters", "claims_qa.claims.application",
          "claims_qa.claims.ports", "claims_qa.claims.domain"]""")],
    run="lint-imports && pytest tests/architecture -v",
    exercise="Add <code>from datetime import date</code> and <code>today = date.today()</code> to <code>Claim.file</code> as a default report date. Which test fails, and how would you design it instead?",
)

lesson(
    id="traceability", title="Requirements traceability: every rule has a test",
    point="Write the rules down once, in the business's words, and make each test say which rule it proves. Then a tool can tell you which rules nobody tests.",
    why="Mutation testing tells you the tests catch changes to the code. It can't tell you a rule was never written as code or as a test. A claims handler, an auditor or a new tester asks a different question: <i>which test proves that a cancelled policy pays nothing?</i> The traceability matrix answers it, and a test makes sure the answer stays true (finding F-11).",
    steps=[
        "<b>Catalogue the rules</b> in <code>docs/rules.toml</code>: an id that is never reused, the context, the rule in plain words, and the code that enforces it. Twenty-five rules, from exact money to delivery under failure.",
        "<b>Mark each test</b> with the rules it proves: <code>@pytest.mark.rule(\"R-12\")</code>. A module-wide rule goes in <code>pytestmark</code>; a parametrized table can give each row its own rule with <code>pytest.param(..., marks=...)</code>.",
        "<b>Tag Gherkin scenarios</b> with <code>@R-12</code>. A small hook in <code>conftest.py</code> turns the tag into the same mark, so the claims team’s scenarios count too.",
        "<b>Generate the matrix.</b> <code>tools/traceability.py</code> collects the suite without running it (under a second) and writes <code>docs/traceability.md</code>: rules down the side, test levels across, then every test under its rule.",
        "<b>Check it in CI.</b> One test runs the tool with <code>--check</code>. It fails if a rule has no test, a mark names a rule that doesn’t exist, or the matrix file is out of date. All three were proven by breaking them on purpose.",
        "<b>Read it like a reviewer.</b> Look for rules proved at one level only, and rules with one test. Here, R-22 (a payout is positive and sent once) rests on a single unit test, and R-03 (a valid policy) on two.",
        "<b>See it in the report.</b> The same marks label each test in Allure, so the Behaviors tab has one group per rule. (Labelling context <i>and</i> rule went wrong: Allure filed every rule of a multi-context test under every context.)",
    ],
    code=[("docs/rules.toml", """[[rule]]
id = "R-10"
context = "Claims"
title = "A loss outside the policy period, or on or after cancellation, is rejected"
enforced_by = "claims/domain.py: settle\""""),
          ("tests/acceptance/features/claim_settlement.feature", """  @R-04 @R-10
  Scenario: A loss after cancellation is not covered
    Given the policy was cancelled on 2026-05-01
    When the holder files a "water_damage" claim for 3000.00 CAD on 2026-05-01
    And an adjuster assesses it
    Then the claim is rejected because "policy not in force on the incident date\"""")],
    run="python tools/traceability.py --check && pytest tests/architecture/test_traceability.py -v",
    exercise="Add rule R-26 to <code>docs/rules.toml</code>: “a withdrawn claim is never paid”. Run the check and read the failure. Then decide which existing tests already prove it, mark them, and regenerate the matrix. If none does, write one at the level you think fits, and explain the choice.",
)

lesson(
    id="mutation", title="Mutation testing: test the tests",
    point="mutmut plants small bugs in the domain code. A mutant your tests don’t catch is a place where a real bug could hide.",
    why="Coverage says a line ran; it doesn’t say anything checked the result. Mutation testing does. This project started at <b>178 of 253</b> mutants killed (70%), with 152 passing tests and full coverage of the rules. Sorting the 75 survivors into four groups and fixing each group took the domain to <b>249 of 249</b> (100%) (finding F-05).",
    steps=[
        "Start mutation testing on the domain (<code>source_paths</code>), where the rules live. Once it reaches 100% there, widen it to the application service and adapters, and add the suites that test them (contract, integration, acceptance). Here the whole run still takes under 20 seconds locally (finding F-06).",
        "List survivors with <code>mutmut results</code> and read each with <code>mutmut show &lt;name&gt;</code>. Then sort them into groups, because each group has a different fix.",
        "<b>A. Unpinned behaviour (about 45 here).</b> Error messages blanked or changed. They are written for claims handlers, so they are behaviour. One table test now asserts every rule’s exact message, and the transition table asserts <code>cannot &lt;verb&gt; a claim that is &lt;state&gt;</code>.",
        "<b>B. Real gaps (about 20).</b> Tests checked the event but not the stored state: <code>self.payable = None</code> and <code>self.rejection_reason = None</code> survived. <code>Money</code> was never built from a plain number, never rounded under a changed decimal context, and never added in USD. Cancellation on the first and last day of the period was never tried.",
        "<b>C. Redundant code (1).</b> <code>status is CANCELLED and cancelled_on is not None</code> → <code>or</code> survived, because the two facts always agree. The fix was in the design: <code>Policy</code> now refuses to exist when they disagree, and the check uses one fact.",
        "<b>D. Equivalent mutants (2).</b> <code>floor_at_zero</code> with <code>&gt; 0</code> returns an equal zero; <code>min</code> with <code>&lt;</code> returns an equal value on a tie. No test can tell them apart, so they are marked <code># pragma: no mutate</code> with a comment saying why. Mark only after you have tried to kill it.",
        "Fix the inputs of property tests during a mutation run (<code>derandomize=True</code>). With random inputs, one mutant was killed on some runs and not others (finding F-03).",
        "At 100%, make it a gate: the nightly job now fails if any mutant survives.",
    ],
    code=[("terminal", """mutmut run
mutmut results                    # survivors only
mutmut show "claims_qa.claims.domain.xǁClaimǁassess__mutmut_29"
#  -        self.payable = payable
#  +        self.payable = None"""),
          ("tests/unit/test_claim_lifecycle.py", """def test_approval_pays_claimed_minus_deductible(self):
    claim = a_claim().claiming(5000).in_state(S.UNDER_REVIEW).build()
    claim.assess(terms(limit=cad(10000), deductible=cad(500)))
    assert claim.pull_events() == [ClaimApproved("C-1", "POL-1", cad(4500))]
    assert claim.payable == cad(4500)  # the event and the stored state must agree""")],
    run="mutmut run && mutmut results",
    exercise="Delete the line <code>assert claim.payable == cad(4500)</code>, re-run mutmut, and confirm which mutant comes back. Then restore it. Next, remove the <code># pragma: no mutate</code> from <code>floor_at_zero</code> and try to write a test that kills that mutant. Explain why you can’t.",
)

lesson(
    id="ci", title="Put it in CI: fast on every push, deep every night",
    point="Run architecture rules and the full suite on each pull request, and the slow checks every night.",
    why="Tests only protect what they run on. Split by cost: the 293 tests take about 2 seconds, so they gate every pull request. Deep property runs and mutation testing take minutes, so they run nightly and publish a score.",
    steps=[
        "<b>tests</b> job, on Python 3.11 and 3.13: <code>lint-imports</code>, then <code>pytest</code> with coverage and a JUnit report.",
        "<code>HYPOTHESIS_PROFILE=ci</code>: derandomised, so the same commit always gets the same verdict.",
        "<b>nightly</b> job: <code>HYPOTHESIS_PROFILE=nightly</code> (5 000 examples per property), then mutmut with fixed inputs. The score goes to the run summary, and the job fails if any mutant survives.",
        "<b>report</b> job, on <code>main</code> only: the 3.13 test run writes Allure results; the job fetches the trend history from the report already on GitHub Pages, adds failure categories, generates the HTML and deploys it. A fresh checkout never holds the history, so it has to come from the published site.",
        "After you push, open the repository’s <b>Actions</b> tab and check that the first run is green, then open the Allure report from the README badge.",
    ],
    code=[(".github/workflows/ci.yml", """jobs:
  tests:
    strategy: { matrix: { python: ["3.11", "3.13"] } }
    env: { HYPOTHESIS_PROFILE: ci }
    steps:
      - run: pip install -e ".[test]"
      - name: Architecture rules
        run: lint-imports
      - run: pytest --cov --cov-report=term-missing --junitxml=report.xml
  nightly:
    if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'
    env: { HYPOTHESIS_PROFILE: nightly }""")],
    run="git push   # then open the Actions tab",
    exercise="The nightly gate demands 100%. Suppose a new feature lands at 92% and the team needs a week. Change the gate to a threshold kept in one place in the repository, so it can only go up. Where would you put it, and how would CI stop someone lowering it?",
)

# ---------------------------------------------------------------- render

nav = "".join(f'<a href="#{x["id"]}">{i}. {e(x["title"].split(":")[0])}</a>' for i, x in enumerate(L))


def code_block(f, s):
    return (f'<figure class="code"><figcaption><span>{e(f)}</span>'
            f'<button type="button" class="copy">Copy</button></figcaption><pre><code>{e(s)}</code></pre></figure>')


sections = []
for i, x in enumerate(L):
    steps = "".join(f"<li>{s}</li>" for s in x["steps"])
    codes = "".join(code_block(f, s) for f, s in x["code"])
    sections.append(f"""
<section class="band lesson" id="{x['id']}">
 <div class="wrap">
  <header class="lh"><span class="num">Lesson {i}</span>
   <label class="done"><input type="checkbox" id="done-{x['id']}" data-l="{x['id']}"> Done</label></header>
  <h2>{e(x['title'])}</h2>
  <p class="point">{x['point']}</p>
  <div class="cols">
   <div>
    <h3>Why it matters</h3><p>{x['why']}</p>
    <h3>Step by step</h3><ol class="steps">{steps}</ol>
   </div>
   <div>{codes}
    <div class="run"><b>Run it</b><code>{e(x['run'])}</code></div>
    <div class="ex"><b>Your turn</b><p>{x['exercise']}</p></div>
   </div>
  </div>
 </div>
</section>""")

html = (ROOT / "tools" / "course_template.html").read_text()
html = html.replace("{{NAV}}", nav).replace("{{LESSONS}}", "".join(sections)).replace("{{COUNT}}", str(len(L)))
out = ROOT / "docs" / "course" / "index.html"
out.write_text(html)
print(f"wrote {out} ({len(L)} lessons, {len(html)//1024} KB)")
