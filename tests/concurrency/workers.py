"""Code that runs in separate processes. It lives in its own module so a spawned process can
import it; each worker opens its own connection to the same SQLite file, as a real deployment
would, and reports back through a queue instead of raising."""

from __future__ import annotations

import functools
import json
import sqlite3
import time
import traceback
from collections import Counter
from datetime import date

from claims_qa.claims.adapters.repositories import SqliteClaimRepository
from claims_qa.claims.application import OutboxRelay
from claims_qa.claims.domain import Claim, LossType
from claims_qa.claims.ports import ConcurrencyConflict
from claims_qa.shared.money import Money

D = date(2026, 6, 1)


def always_reports(worker):
    """A worker that dies without reporting leaves the test waiting forever on its queue, and
    pytest hides the child's traceback. So every worker reports, crash or not."""

    @functools.wraps(worker)
    def run(*args):
        out = args[-1] if not isinstance(args[-1], int) else args[-2]
        try:
            worker(*args)
        except BaseException:
            out.put(("crash", traceback.format_exc()))

    return run


def connect(db: str) -> SqliteClaimRepository:
    return SqliteClaimRepository(sqlite3.connect(db))  # SQLite's default 5 s lock wait, on purpose


def start_together(barrier) -> None:
    barrier.wait(timeout=30)  # a racer that crashed early breaks the barrier instead of hanging the rest


def new_claim(claim_id: str) -> Claim:
    return Claim.file(claim_id, "POL-1", LossType.FIRE, D, D, Money.of(500))


def _outcome(action) -> str:
    try:
        action()
        return "won"
    except ConcurrencyConflict:
        return "conflict"
    except Exception as exc:  # anything else is a bug the test should show
        return f"{type(exc).__name__}: {exc}"


@always_reports
def review(db: str, n: int, barrier, out) -> None:
    repo = connect(db)
    claim = repo.get("C-1")  # everyone loads version 1 ...
    start_together(barrier)  # ... then all save at once

    def act():
        claim.start_review(f"adj-{n}")
        repo.save(claim, claim.pull_events())

    out.put(_outcome(act))


@always_reports
def file_same_claim(db: str, n: int, barrier, out) -> None:
    repo = connect(db)
    claim = new_claim("C-SAME")
    start_together(barrier)
    out.put(_outcome(lambda: repo.add(claim, claim.pull_events())))


@always_reports
def write_many(db: str, n: int, barrier, out, claims: int) -> None:
    repo = connect(db)
    start_together(barrier)
    problems: Counter[str] = Counter()
    for i in range(claims):
        cid = f"C-{n}-{i}"

        def act():
            claim = new_claim(cid)
            repo.add(claim, claim.pull_events())
            claim = repo.get(cid)
            claim.start_review("adj")
            repo.save(claim, claim.pull_events())

        outcome = _outcome(act)
        if outcome != "won":
            problems[outcome] += 1
    out.put(("writer", dict(problems)))


class FileBus:
    """A broker stand-in every relay process appends to, so the file is the order consumers see."""

    def __init__(self, path: str) -> None:
        self.path = path

    def publish(self, events) -> None:
        with open(self.path, "a") as f:
            for e in events:
                f.write(json.dumps([type(e).__name__, e.claim_id]) + "\n")


@always_reports
def relay_for(db: str, log: str, seconds: float, out) -> None:
    relay = OutboxRelay(connect(db), FileBus(log))
    errors: Counter[str] = Counter()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        relay.run_once()  # a tight loop on purpose: idle polls must not starve writers (F-12)
        if relay.last_error:
            errors[f"{type(relay.last_error).__name__}: {relay.last_error}"] += 1
    out.put(("relay", dict(errors)))
