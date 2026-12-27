"""The transactional outbox, on every adapter: a claim and its events are stored together or not
at all, and pending events come back oldest first, unchanged, even after a restart (F-09)."""

import sqlite3

import pytest
from hypothesis import given
from hypothesis import strategies as st

from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository
from claims_qa.claims.adapters.serialization import EVENT_TYPES, event_from_record, event_to_record
from claims_qa.claims.domain import (
    ClaimApproved, ClaimFiled, ClaimPaid, ClaimRejected, ClaimWithdrawn, DomainEvent, LossType, ReviewStarted,
)
from claims_qa.claims.ports import ClaimNotFound, ConcurrencyConflict
from claims_qa.shared.money import Money
from tests.builders import a_claim
from tests.strategies import loss_types, positive_money

pytestmark = pytest.mark.rule("R-23")


@pytest.fixture(params=["memory", "sqlite"])
def repo(request):
    if request.param == "memory":
        yield InMemoryClaimRepository()
    else:
        conn = sqlite3.connect(":memory:")
        yield SqliteClaimRepository(conn)
        conn.close()


FILED = ClaimFiled("C-1", "POL-1", LossType.FIRE, Money.of(100))
REVIEW = ReviewStarted("C-1", "adj-1")


@pytest.mark.rule("R-24")
def test_events_are_stored_with_the_claim_in_order(repo):
    repo.add(a_claim().build(), [FILED, REVIEW])
    assert [e for _, e in repo.pending()] == [FILED, REVIEW]
    ids = [rid for rid, _ in repo.pending()]
    assert ids == sorted(ids) and len(set(ids)) == 2


@pytest.mark.rule("R-24")
def test_save_appends_after_earlier_events(repo):
    repo.add(a_claim().build(), [FILED])
    claim = repo.get("C-1")
    claim.start_review("adj-1")
    repo.save(claim, claim.pull_events())
    assert [e for _, e in repo.pending()] == [FILED, REVIEW]


def test_mark_delivered_removes_only_that_event(repo):
    repo.add(a_claim().build(), [FILED, REVIEW])
    first, _ = repo.pending()[0]
    repo.mark_delivered(first)
    assert [e for _, e in repo.pending()] == [REVIEW]


def test_pending_hands_out_batches_of_100_by_default(repo):
    claim = a_claim().build()
    repo.add(claim, [ReviewStarted("C-1", f"adj-{i}") for i in range(101)])
    batch = repo.pending()
    assert len(batch) == 100
    assert batch[0][1] == ReviewStarted("C-1", "adj-0")


def test_pending_respects_the_limit(repo):
    repo.add(a_claim().build(), [FILED, REVIEW])
    assert [e for _, e in repo.pending(limit=1)] == [FILED]


# --- Together or not at all ---------------------------------------------------------------
def test_refused_save_stores_no_events(repo):
    repo.add(a_claim().build(), [])
    alice, bob = repo.get("C-1"), repo.get("C-1")
    alice.start_review("alice")
    repo.save(alice, alice.pull_events())
    bob.withdraw()
    with pytest.raises(ConcurrencyConflict):
        repo.save(bob, bob.pull_events())
    assert [type(e).__name__ for _, e in repo.pending()] == ["ReviewStarted"]


def test_refused_add_stores_no_events(repo):
    repo.add(a_claim().build(), [FILED])
    with pytest.raises(ConcurrencyConflict):
        repo.add(a_claim().build(), [REVIEW])
    assert [e for _, e in repo.pending()] == [FILED]


def test_save_of_a_missing_claim_stores_no_events(repo):
    with pytest.raises(ClaimNotFound):
        repo.save(a_claim().build(), [FILED])
    assert repo.pending() == []


@pytest.mark.rule("R-24")
def test_sqlite_outbox_survives_a_restart():
    """A new repository on the same database (a restarted process) still sees what's pending."""
    conn = sqlite3.connect(":memory:")
    SqliteClaimRepository(conn).add(a_claim().build(), [FILED])
    assert [e for _, e in SqliteClaimRepository(conn).pending()] == [FILED]


# --- Every event type survives the outbox unchanged ----------------------------------------
ids = st.text(st.characters(codec="ascii", categories=["L", "N"]), min_size=1, max_size=10)
any_event = st.one_of(
    st.builds(ClaimFiled, ids, ids, loss_types, positive_money),
    st.builds(ReviewStarted, ids, ids),
    st.builds(ClaimApproved, ids, ids, positive_money, loss_types, ids),
    st.builds(ClaimRejected, ids, ids),
    st.builds(ClaimPaid, ids, ids),
    st.builds(ClaimWithdrawn, ids),
)


@given(any_event)
def test_every_event_round_trips(event):
    assert event_from_record(event_to_record(event)) == event


def test_every_domain_event_can_go_through_the_outbox():
    """A new event type that the outbox can't store would be lost: fail here instead."""
    def subclasses(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from subclasses(sub)

    assert set(subclasses(DomainEvent)) == set(EVENT_TYPES.values())

