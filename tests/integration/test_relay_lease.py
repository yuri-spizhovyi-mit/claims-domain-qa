"""Two relays on one outbox, with the dangerous interleaving forced on purpose: relay B runs
while relay A is in the middle of publishing. Deterministic, so it proves the lease every run
(the multi-process test in tests/concurrency shows the same thing under real load) (F-12)."""

import sqlite3

import pytest

from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository
from claims_qa.claims.application import OutboxRelay
from claims_qa.claims.domain import ClaimFiled, LossType, ReviewStarted
from claims_qa.shared.money import Money
from tests.builders import a_claim

pytestmark = pytest.mark.rule("R-24")

FILED = ClaimFiled("C-1", "POL-1", LossType.FIRE, Money.of(100))
REVIEW = ReviewStarted("C-1", "adj-1")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(params=["memory", "sqlite"])
def outbox(request):
    clock = Clock()
    repo = InMemoryClaimRepository(clock) if request.param == "memory" else SqliteClaimRepository(
        sqlite3.connect(":memory:"), clock
    )
    repo.add(a_claim().build(), [FILED, REVIEW])
    repo.clock = clock
    return repo


class Broker:
    def __init__(self, during_publish=lambda: None):
        self.received, self.during_publish = [], during_publish

    def publish(self, events):
        self.during_publish()
        self.received.extend(events)


@pytest.mark.rule("R-21")
def test_a_second_relay_delivers_nothing_while_the_first_is_publishing(outbox):
    broker = Broker()
    b = OutboxRelay(outbox, broker, owner="B")
    b_delivered = []

    def b_runs_once_mid_publish():
        if not b_delivered:
            b_delivered.append(None)  # guard first: B's own publishes come back through here
            b_delivered[0] = b.run_once()

    broker.during_publish = b_runs_once_mid_publish
    a = OutboxRelay(outbox, broker, owner="A")

    assert a.run_once() == 2
    assert broker.received == [FILED, REVIEW], "no duplicate, no stale ClaimFiled after the review"
    assert b_delivered == [0], "B found the lease taken and backed off"
    assert b.last_error is None


def test_the_lease_is_released_after_a_run(outbox):
    OutboxRelay(outbox, Broker(), owner="A").run_once()
    assert outbox.acquire_lease("B", 30)


def test_the_lease_is_released_after_a_failed_run(outbox):
    def down():
        raise ConnectionError("broker down")

    a = OutboxRelay(outbox, Broker(during_publish=down), owner="A")
    assert a.run_once() == 0 and isinstance(a.last_error, ConnectionError)
    assert outbox.acquire_lease("B", 30), "a failed run must not keep others out"


def test_a_relay_that_loses_its_lease_mid_run_stops(outbox):
    """A stalls past its lease; B takes over; when A wakes up it must not carry on publishing."""
    broker = Broker()

    def stall_then_lose_lease():
        if not broker.received:
            outbox.clock.now += 31  # A's 30 s lease has expired
            assert outbox.acquire_lease("B", 30)

    broker.during_publish = stall_then_lose_lease
    a = OutboxRelay(outbox, broker, owner="A", lease_seconds=30)
    assert a.run_once() == 1, "A finished the event it was publishing, then stopped"
    assert broker.received == [FILED]
    assert [e for _, e in outbox.pending()] == [REVIEW], "left for the lease holder, B"
    assert not outbox.acquire_lease("C", 30), "A's release must not free B's lease"


def test_storage_errors_while_taking_the_lease_are_reported_not_raised(outbox):
    def broken(owner, seconds):
        raise sqlite3.OperationalError("database is locked")

    outbox.acquire_lease = broken
    relay = OutboxRelay(outbox, Broker(), owner="A")
    assert relay.run_once() == 0
    assert str(relay.last_error) == "database is locked"


def test_each_relay_gets_its_own_owner_id_by_default(outbox):
    assert OutboxRelay(outbox, Broker()).owner != OutboxRelay(outbox, Broker()).owner


def test_an_idle_relay_only_reads(outbox):
    """Taking the lease on every idle poll kept SQLite's write lock busy enough that commands
    timed out with 'database is locked' (F-12). An idle run must not write at all."""
    calls = []
    real_acquire, real_release = outbox.acquire_lease, outbox.release_lease
    outbox.acquire_lease = lambda *a: calls.append("acquire") or real_acquire(*a)
    outbox.release_lease = lambda *a: calls.append("release") or real_release(*a)
    relay = OutboxRelay(outbox, Broker(), owner="A")
    assert relay.run_once() == 2  # busy: takes and gives back the lease
    calls.clear()
    relay.last_error = RuntimeError("from an earlier run")
    assert relay.run_once() == 0
    assert calls == [], "an idle run takes no lease, so it writes nothing"
    assert relay.last_error is None, "an idle run is a healthy run"


def test_the_batch_is_read_while_holding_the_lease(outbox):
    """A batch read without the lease can be stale by the time it is published: another relay may
    deliver those events meanwhile, and this one would then resend them after newer ones."""
    real_pending, seen = outbox.pending, []

    def pending(limit=100):
        if limit > 1:  # the batch read, not the idle check
            seen.append(outbox.acquire_lease("B", 30))
        return real_pending(limit)

    outbox.pending = pending
    assert OutboxRelay(outbox, Broker(), owner="A").run_once() == 2
    assert seen == [False], "A already held the lease when it read the batch"


def test_the_default_lease_lasts_30_seconds(outbox):
    broker = Broker()
    taken = []

    def probe():
        if not taken:
            outbox.clock.now += 30
            taken.append(outbox.acquire_lease("B", 30))  # exactly at expiry: still A's
            outbox.clock.now += 0.001
            taken.append(outbox.acquire_lease("B", 30))  # just after: free

    broker.during_publish = probe
    OutboxRelay(outbox, broker, owner="A").run_once()
    assert taken == [False, True]
