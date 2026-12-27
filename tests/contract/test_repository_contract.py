"""One contract, every adapter. If the in-memory fake passes and SQLite passes the same tests,
fast tests that use the fake are trustworthy."""

import sqlite3

import pytest

from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository
from claims_qa.claims.domain import ClaimStatus
from claims_qa.claims.ports import ClaimNotFound, ConcurrencyConflict
from tests.builders import ClaimBuilder, a_claim, cad, terms


@pytest.fixture(params=["memory", "sqlite"])
def repo(request):
    if request.param == "memory":
        yield InMemoryClaimRepository()
    else:
        conn = sqlite3.connect(":memory:")
        yield SqliteClaimRepository(conn)
        conn.close()


@pytest.mark.rule("R-16")
@pytest.mark.parametrize("state", list(ClaimStatus))
def test_round_trips_every_state(repo, state):
    claim = a_claim().in_state(state).build()
    repo.add(claim, [])
    loaded = repo.get(claim.claim_id)
    assert loaded == claim  # dataclass equality: every persisted field


@pytest.mark.rule("R-16")
def test_returns_a_copy_not_the_stored_object(repo):
    claim = a_claim().build()
    repo.add(claim, [])
    loaded = repo.get("C-1")
    loaded.start_review("adj")
    assert repo.get("C-1").status is ClaimStatus.FILED, "changes must not persist without save()"


@pytest.mark.rule("R-16", "R-17")
def test_save_persists_changes_and_bumps_version(repo):
    repo.add(a_claim().build(), [])
    claim = repo.get("C-1")
    v = claim.version
    claim.start_review("adj")
    repo.save(claim, [])
    loaded = repo.get("C-1")
    assert loaded.status is ClaimStatus.UNDER_REVIEW
    assert loaded.version == v + 1 == claim.version


@pytest.mark.rule("R-17")
def test_lost_update_is_detected(repo):
    repo.add(a_claim().build(), [])
    alice, bob = repo.get("C-1"), repo.get("C-1")
    alice.start_review("alice")
    repo.save(alice, [])
    bob.withdraw()
    with pytest.raises(ConcurrencyConflict):
        repo.save(bob, [])
    assert repo.get("C-1").status is ClaimStatus.UNDER_REVIEW


@pytest.mark.rule("R-17")
def test_duplicate_add_is_refused(repo):
    repo.add(a_claim().build(), [])
    with pytest.raises(ConcurrencyConflict):
        repo.add(a_claim().build(), [])


@pytest.mark.rule("R-17")
def test_missing_claim(repo):
    with pytest.raises(ClaimNotFound):
        repo.get("nope")
    with pytest.raises(ClaimNotFound):
        repo.save(a_claim().build(), [])


@pytest.mark.rule("R-16")
def test_money_keeps_exact_cents(repo):
    claim = a_claim().claiming("1234.56").in_state(ClaimStatus.UNDER_REVIEW).build()
    claim.assess(terms(deductible=cad("0.07")))
    claim.pull_events()
    repo.add(claim, [])
    assert str(repo.get("C-1").payable) == "1234.49 CAD"


@pytest.mark.rule("R-17")
def test_errors_name_the_claim(repo):
    """Operators read these in logs: the id must be in them."""
    with pytest.raises(ClaimNotFound) as raised:
        repo.get("C-404")
    assert raised.value.args == ("C-404",)
    with pytest.raises(ClaimNotFound) as raised:
        repo.save(a_claim().build(), [])
    assert raised.value.args == ("C-1",)
    repo.add(a_claim().build(), [])
    with pytest.raises(ConcurrencyConflict) as raised:
        repo.add(a_claim().build(), [])
    assert str(raised.value) == "claim C-1 already exists"


@pytest.mark.rule("R-17")
def test_conflict_message_names_the_versions(repo):
    repo.add(a_claim().build(), [])
    alice, bob = repo.get("C-1"), repo.get("C-1")
    alice.start_review("alice")
    repo.save(alice, [])
    bob.withdraw()
    with pytest.raises(ConcurrencyConflict) as raised:
        repo.save(bob, [])
    assert str(raised.value) in ("claim C-1: stored v2, saving v1", "claim C-1 changed since v1")


@pytest.mark.rule("R-16")
def test_keeps_the_currency(repo):
    from claims_qa.shared.money import Money

    claim = ClaimBuilder(claimed=Money.of("75.50", "USD")).build()
    repo.add(claim, [])
    assert repo.get("C-1").claimed == Money.of("75.50", "USD")
