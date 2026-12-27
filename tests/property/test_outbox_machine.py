"""Stateful property test of delivery: random commands, broker outages, crashes between publishing
and marking delivered, and process restarts. Once the broker is healthy again and the relay
drains, nothing is lost, each claim's events arrive in order, and each approved claim has exactly
one payout (F-09)."""

import pytest
import sqlite3
from datetime import date

from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, precondition, rule

from claims_qa.claims.adapters.messaging import InMemoryBus
from claims_qa.claims.adapters.policy_acl import PolicyCoverageProvider
from claims_qa.claims.adapters.repositories import SqliteClaimRepository
from claims_qa.claims.application import ClaimsService, OutboxRelay
from claims_qa.claims.domain import ClaimRuleViolation, ClaimStatus, LossType
from claims_qa.payout.application import PayoutService
from tests.builders import a_policy, cad

D = date(2026, 6, 1)


class FlakyBroker:
    def __init__(self, bus):
        self.bus, self.up = bus, True

    def publish(self, events):
        if not self.up:
            raise ConnectionError("broker down")
        self.bus.publish(events)


class CrashyOutbox:
    """Passes through, except that it can 'die' once between publish and mark_delivered."""

    def __init__(self, repo):
        self.repo, self.crash_next_mark = repo, False

    def pending(self, limit=100):
        return self.repo.pending(limit)

    def acquire_lease(self, owner, seconds):
        return self.repo.acquire_lease(owner, seconds)

    def release_lease(self, owner):
        self.repo.release_lease(owner)

    def mark_delivered(self, record_id):
        if self.crash_next_mark:
            self.crash_next_mark = False
            raise RuntimeError("killed before marking delivered")
        self.repo.mark_delivered(record_id)


class Delivery(RuleBasedStateMachine):
    @initialize()
    def boot(self):
        self.conn = sqlite3.connect(":memory:")
        self.policies = {"POL-1": a_policy()}
        self.payouts = PayoutService()  # Payout runs elsewhere: it survives Claims' restarts
        self.delivered = []  # every event the broker accepted, duplicates included
        self.expected: dict[str, list[str]] = {}  # per claim, event types committed, in order
        self.n = 0
        self.start()

    def start(self):
        bus = InMemoryBus()
        bus.subscribe(self.payouts.on_message)
        bus.subscribe(lambda m: None)
        self.bus = bus
        self.broker = FlakyBroker(bus)
        repo = SqliteClaimRepository(self.conn)
        self.outbox = CrashyOutbox(repo)
        self.relay = OutboxRelay(self.outbox, self.broker)
        self.svc = ClaimsService(repo, PolicyCoverageProvider(self.policies), after_commit=self.relay.run_once)

    def _record_delivered(self):
        self.delivered.extend(self.bus.events)
        self.bus.events.clear()

    def _do(self, cid, command, event_of):
        try:
            claim = command()
        except ClaimRuleViolation:
            return  # refused by the domain: nothing committed
        finally:
            self._record_delivered()
        event = event_of(claim)
        if event:
            self.expected.setdefault(cid, []).append(event)

    # --- commands ------------------------------------------------------------------------
    @rule(amount=st.integers(1, 30000), loss=st.sampled_from([LossType.WATER_DAMAGE, LossType.FIRE, LossType.THEFT]))
    def file(self, amount, loss):
        self.n += 1
        cid = f"C-{self.n}"
        self._do(cid, lambda: self.svc.file_claim(cid, "POL-1", loss, D, D, cad(amount)), lambda c: "ClaimFiled")

    def _claim(self, data):
        return data.draw(st.sampled_from(sorted(self.expected)))

    @precondition(lambda self: self.expected)
    @rule(data=st.data())
    def start_review(self, data):
        cid = self._claim(data)
        self._do(cid, lambda: self.svc.start_review(cid, "adj-1"), lambda c: "ReviewStarted")

    @precondition(lambda self: self.expected)
    @rule(data=st.data())
    def assess(self, data):
        cid = self._claim(data)
        self._do(cid, lambda: self.svc.assess(cid),
                 lambda c: "ClaimApproved" if c.status is ClaimStatus.APPROVED else "ClaimRejected")

    @precondition(lambda self: self.expected)
    @rule(data=st.data())
    def confirm_payment(self, data):
        cid = self._claim(data)
        before = self.expected.get(cid, [])[-1:]
        self._do(cid, lambda: self.svc.confirm_payment(cid, "PAY-1"),
                 lambda c: None if before == ["ClaimPaid"] else "ClaimPaid")  # repeat is a no-op

    @precondition(lambda self: self.expected)
    @rule(data=st.data())
    def withdraw(self, data):
        cid = self._claim(data)
        self._do(cid, lambda: self.svc.withdraw(cid), lambda c: "ClaimWithdrawn")

    # --- faults --------------------------------------------------------------------------
    @rule(up=st.booleans())
    def broker_state(self, up):
        self.broker.up = up

    @rule()
    def crash_before_next_mark(self):
        self.outbox.crash_next_mark = True

    @rule()
    def relay_runs(self):
        self.relay.run_once()
        self._record_delivered()

    @rule()
    def restart_claims_process(self):
        self.start()

    # --- the property ----------------------------------------------------------------------
    def teardown(self):
        if not hasattr(self, "conn"):
            return
        self.broker.up = True
        self.outbox.crash_next_mark = False
        while self.relay.run_once():
            pass
        self._record_delivered()
        assert self.outbox.pending() == [], "everything committed is delivered in the end"

        for cid, expected in self.expected.items():
            seen = []
            for e in self.delivered:  # at least once: drop redeliveries, keep first arrivals
                if e.claim_id == cid and e not in seen:
                    seen.append(e)
            assert [type(e).__name__ for e in seen] == expected, cid

        approved = {cid for cid, ev in self.expected.items() if "ClaimApproved" in ev}
        assert set(self.payouts.payouts) == approved, "one payout per approved claim, no more"


TestDelivery = Delivery.TestCase
TestDelivery.pytestmark = [pytest.mark.rule("R-21", "R-24")]
