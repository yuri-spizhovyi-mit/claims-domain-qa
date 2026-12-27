"""Real processes, one real SQLite file. The in-memory tests prove the logic; these prove it holds
when separate processes with separate connections race for the same rows (finding F-12)."""

import json
import multiprocessing as mp
import sqlite3
from collections import Counter

import pytest

from claims_qa.claims.adapters.repositories import SqliteClaimRepository
from claims_qa.claims.application import OutboxRelay
from tests.concurrency import workers

CTX = mp.get_context("spawn")  # a clean interpreter per process, as in production
RACERS = 8


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "claims.db")
    SqliteClaimRepository(sqlite3.connect(path))  # create the schema once
    return path


def race(target, db, n, *extra):
    barrier, out = CTX.Barrier(n), CTX.Queue()
    procs = [CTX.Process(target=target, args=(db, i, barrier, out, *extra)) for i in range(n)]
    for p in procs:
        p.start()
    results = [out.get(timeout=60) for _ in procs]
    for p in procs:
        p.join(timeout=60)
    crashes = [r[1] for r in results if isinstance(r, tuple) and r[0] == "crash"]
    assert not crashes, crashes[0]
    return results


def pending_types(db):
    return [type(e).__name__ for _, e in SqliteClaimRepository(sqlite3.connect(db)).pending(10_000)]


@pytest.mark.rule("R-17", "R-23")
def test_of_racing_reviewers_exactly_one_wins(db):
    repo = SqliteClaimRepository(sqlite3.connect(db))
    claim = workers.new_claim("C-1")
    repo.add(claim, claim.pull_events())

    assert Counter(race(workers.review, db, RACERS)) == {"won": 1, "conflict": RACERS - 1}
    assert repo.get("C-1").version == 2
    assert pending_types(db) == ["ClaimFiled", "ReviewStarted"], "only the winner's event is stored"


@pytest.mark.rule("R-17", "R-23")
def test_of_racing_filings_of_one_claim_exactly_one_is_stored(db):
    assert Counter(race(workers.file_same_claim, db, RACERS)) == {"won": 1, "conflict": RACERS - 1}
    assert pending_types(db) == ["ClaimFiled"]


@pytest.mark.rule("R-16", "R-23")
def test_concurrent_writers_lose_nothing(db):
    per_writer = 30
    results = race(workers.write_many, db, 4, per_writer)
    assert results == [("writer", {})] * 4, "no lock errors, no conflicts on separate claims"
    assert Counter(pending_types(db)) == {"ClaimFiled": 4 * per_writer, "ReviewStarted": 4 * per_writer}


@pytest.mark.rule("R-21", "R-24")
def test_two_relay_processes_deliver_each_event_once_and_in_order(db, tmp_path):
    """Two relays (as you would run for availability) drain the outbox while writers fill it.
    Without the lease, runs showed up to 200 duplicates, 99 of them a claim's ClaimFiled arriving
    after its ReviewStarted; with it, none."""
    log = str(tmp_path / "broker.log")
    barrier, out = CTX.Barrier(4), CTX.Queue()
    writers = [CTX.Process(target=workers.write_many, args=(db, i, barrier, out, 40)) for i in range(4)]
    relays = [CTX.Process(target=workers.relay_for, args=(db, log, 3.0, out)) for _ in range(2)]
    for p in relays + writers:
        p.start()
    reports = [out.get(timeout=60) for _ in relays + writers]
    for p in relays + writers:
        p.join(timeout=60)
    crashes = [r[1] for r in reports if r[0] == "crash"]
    assert not crashes, crashes[0]
    assert sorted(r for r in reports if r[0] == "relay") == [("relay", {})] * 2
    assert all(r == ("writer", {}) for r in reports if r[0] == "writer")

    drain = OutboxRelay(SqliteClaimRepository(sqlite3.connect(db)), workers.FileBus(log))
    while drain.run_once():
        pass

    delivered = [tuple(json.loads(line)) for line in open(log)]
    assert pending_types(db) == []
    assert len(delivered) == len(set(delivered)) == 4 * 40 * 2, "each event exactly once"
    reviewed = set()
    for kind, claim_id in delivered:
        if kind == "ReviewStarted":
            reviewed.add(claim_id)
        else:
            assert claim_id not in reviewed, f"{claim_id}: ClaimFiled arrived after its ReviewStarted"
