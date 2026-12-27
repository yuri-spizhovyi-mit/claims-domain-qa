"""The relay lease, on every adapter: one holder at a time, renewable, expiring, released only by
its holder, and on SQLite shared by every connection to the file (finding F-12)."""

import sqlite3

import pytest

from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository

pytestmark = pytest.mark.rule("R-24")


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture(params=["memory", "sqlite"])
def leased(request):
    clock = _Clock()
    if request.param == "memory":
        return InMemoryClaimRepository(clock), clock
    return SqliteClaimRepository(sqlite3.connect(":memory:"), clock), clock


def test_only_one_owner_holds_the_lease(leased):
    repo, _ = leased
    assert repo.acquire_lease("A", 30)
    assert not repo.acquire_lease("B", 30)


def test_the_holder_renews_its_lease(leased):
    repo, clock = leased
    repo.acquire_lease("A", 30)
    clock.now += 20
    assert repo.acquire_lease("A", 30)  # renewed until now + 30
    clock.now += 20  # 40 s after the first grant, 20 s after the renewal
    assert not repo.acquire_lease("B", 30)


def test_an_expired_lease_can_be_taken_and_not_before(leased):
    repo, clock = leased
    repo.acquire_lease("A", 30)
    clock.now += 30
    assert not repo.acquire_lease("B", 30), "expires strictly after its time"
    clock.now += 0.001
    assert repo.acquire_lease("B", 30)


def test_only_the_holder_can_release(leased):
    repo, _ = leased
    repo.acquire_lease("A", 30)
    repo.release_lease("B")
    assert not repo.acquire_lease("B", 30)
    repo.release_lease("A")
    assert repo.acquire_lease("B", 30)


def test_the_sqlite_lease_is_shared_by_every_connection(tmp_path):
    db = str(tmp_path / "lease.db")
    first, second = SqliteClaimRepository(sqlite3.connect(db)), SqliteClaimRepository(sqlite3.connect(db))
    assert first.acquire_lease("A", 30)
    assert not second.acquire_lease("B", 30)
