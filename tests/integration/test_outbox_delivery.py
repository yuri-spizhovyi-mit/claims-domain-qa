"""Failure injection between commit and delivery. Before the outbox, one broker outage left an
approved claim that Payout never heard of and that could not be assessed again (F-09)."""

import sqlite3
from datetime import date

import pytest

from claims_qa.bootstrap import build
from claims_qa.claims.adapters.messaging import InMemoryBus
from claims_qa.claims.adapters.policy_acl import PolicyCoverageProvider
from claims_qa.claims.adapters.repositories import SqliteClaimRepository
from claims_qa.claims.application import ClaimsService, OutboxRelay
from claims_qa.claims.domain import ClaimStatus, LossType
from claims_qa.payout.application import PayoutService
from tests.builders import a_policy, cad

pytestmark = pytest.mark.rule("R-24")


class Broker:
    """Wraps the bus; `down_for` makes the next N publishes fail."""

    def __init__(self, bus):
        self.bus, self.down_for, self.calls = bus, 0, 0

    def publish(self, events):
        self.calls += 1
        if self.down_for:
            self.down_for -= 1
            raise ConnectionError("broker unavailable")
        self.bus.publish(events)


def wired(storage="sqlite"):
    app = build(storage)
    app.policies["POL-1"] = a_policy()
    broker = Broker(app.bus)
    app.relay._publisher = broker
    return app, broker


def approve(app, cid="C-1"):
    app.claims.file_claim(cid, "POL-1", LossType.WATER_DAMAGE, date(2026, 6, 1), date(2026, 6, 1), cad(3000))
    app.claims.start_review(cid, "adj-1")


@pytest.mark.parametrize("storage", ["memory", "sqlite"])
def test_a_broker_outage_delays_the_approval_but_never_loses_it(storage):
    app, broker = wired(storage)
    approve(app)
    broker.down_for = 1
    claim = app.claims.assess("C-1")  # the command succeeds: the approval is committed
    assert claim.status is ClaimStatus.APPROVED
    assert app.payouts.payouts == {}
    assert isinstance(app.relay.last_error, ConnectionError)
    assert [type(e).__name__ for _, e in app.claims._repo.pending()] == ["ClaimApproved"]

    assert app.relay.run_once() == 1  # broker back: the next run delivers it
    assert app.payouts.payouts["C-1"].amount == cad(2500)
    assert app.relay.last_error is None
    assert app.claims._repo.pending() == []


@pytest.mark.rule("R-21")
def test_a_crash_after_publishing_redelivers_and_payout_stays_single():
    app, broker = wired()
    approve(app)
    repo = app.claims._repo
    real_mark, crashed = repo.mark_delivered, []

    def crash_once(record_id):
        if not crashed:
            crashed.append(record_id)
            raise RuntimeError("process killed before marking delivered")
        real_mark(record_id)

    repo.mark_delivered = crash_once
    app.claims.assess("C-1")  # published, then "crashed" before marking
    assert len(app.payouts.payouts) == 1
    assert app.relay.run_once() == 1  # redelivered: at least once
    approvals = [m for m in app.bus.messages if m["schema_version"] == 2]
    assert len(approvals) == 2, "the approval really was delivered twice"
    assert len(app.payouts.payouts) == 1, "Payout's idempotency absorbs the duplicate"


def test_delivery_stops_at_a_failure_to_keep_order():
    app, broker = wired()
    approve(app, "C-1")
    broker.down_for = 2  # both the withdrawal's delivery and the next attempt fail
    app.claims.withdraw("C-1")
    app.claims.file_claim("C-2", "POL-1", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(10))
    # The relay retried the oldest event first and stopped: C-2's ClaimFiled did not overtake it
    assert [type(e).__name__ for _, e in app.claims._repo.pending()] == ["ClaimWithdrawn", "ClaimFiled"]
    assert "ClaimWithdrawn" not in [type(e).__name__ for e in app.bus.events]
    app.relay.run_once()
    assert [type(e).__name__ for e in app.bus.events][-2:] == ["ClaimWithdrawn", "ClaimFiled"]


def test_pending_events_are_delivered_after_a_restart():
    conn = sqlite3.connect(":memory:")
    policies = {"POL-1": a_policy()}
    payouts = PayoutService()

    def start():  # a fresh process on the same database
        bus = InMemoryBus()
        bus.subscribe(payouts.on_message)
        broker = Broker(bus)
        repo = SqliteClaimRepository(conn)
        relay = OutboxRelay(repo, broker)
        return ClaimsService(repo, PolicyCoverageProvider(policies), after_commit=relay.run_once), relay, broker

    claims, _, broker = start()
    claims.file_claim("C-1", "POL-1", LossType.WATER_DAMAGE, date(2026, 6, 1), date(2026, 6, 1), cad(3000))
    claims.start_review("C-1", "adj-1")
    broker.down_for = 99
    claims.assess("C-1")  # committed, never delivered; then the process dies

    _, relay, _ = start()
    assert relay.run_once() == 1
    assert payouts.payouts["C-1"].amount == cad(2500)


def test_relay_reports_how_many_it_delivered_and_starts_clean():
    app, broker = wired()
    assert app.relay.last_error is None
    broker.down_for = 2  # the relay runs after each of approve()'s two commits; both fail
    approve(app)  # ClaimFiled and ReviewStarted are both still pending
    assert app.relay.run_once() == 2
    assert app.relay.run_once() == 0


@pytest.mark.rule("R-23")
def test_without_a_relay_the_service_still_commits():
    """The default after_commit does nothing: commands never depend on delivery."""
    conn = sqlite3.connect(":memory:")
    repo = SqliteClaimRepository(conn)
    svc = ClaimsService(repo, PolicyCoverageProvider({"POL-1": a_policy()}))
    svc.file_claim("C-1", "POL-1", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(10))
    assert [type(e).__name__ for _, e in repo.pending()] == ["ClaimFiled"]
