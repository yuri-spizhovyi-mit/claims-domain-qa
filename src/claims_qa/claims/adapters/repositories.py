"""Two ClaimRepository adapters, each also the Outbox. One contract test suite runs against both.

A claim and the events it recorded are stored together or not at all (transactional outbox).
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from typing import Any

from claims_qa.claims.adapters.serialization import event_from_record, event_to_record, from_record, to_record
from claims_qa.claims.domain import Claim, DomainEvent
from claims_qa.claims.ports import ClaimNotFound, ConcurrencyConflict


class InMemoryClaimRepository:
    """Stores copies, never live objects, so it behaves like real storage."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        # (owner, expires_at). With no owner the lease is free whatever the expiry, so the 0.0
        # here and in release_lease would be equivalent mutants.
        self._lease: tuple[str | None, float] = (None, 0.0)  # pragma: no mutate
        self._rows: dict[str, tuple[dict[str, Any], int]] = {}
        self._outbox: list[tuple[int, dict[str, Any]]] = []  # (record_id, event record), pending only
        # Ids only need to be unique and increasing; starting at 2 or stepping by 2 would be
        # equivalent mutants, so these two lines are not mutated.
        self._next_id = 1  # pragma: no mutate

    def add(self, claim: Claim, events: Sequence[DomainEvent]) -> None:
        if claim.claim_id in self._rows:
            raise ConcurrencyConflict(f"claim {claim.claim_id} already exists")
        claim.version = 1
        self._rows[claim.claim_id] = (to_record(claim), 1)
        self._append(events)

    def get(self, claim_id: str) -> Claim:
        try:
            rec, version = self._rows[claim_id]
        except KeyError:
            raise ClaimNotFound(claim_id) from None
        return from_record(dict(rec), version)

    def save(self, claim: Claim, events: Sequence[DomainEvent]) -> None:
        if claim.claim_id not in self._rows:
            raise ClaimNotFound(claim.claim_id)
        _, stored = self._rows[claim.claim_id]
        if stored != claim.version:
            raise ConcurrencyConflict(f"claim {claim.claim_id}: stored v{stored}, saving v{claim.version}")
        claim.version += 1
        self._rows[claim.claim_id] = (to_record(claim), claim.version)
        self._append(events)

    def _append(self, events: Sequence[DomainEvent]) -> None:
        for event in events:
            self._outbox.append((self._next_id, event_to_record(event)))
            self._next_id += 1  # pragma: no mutate

    def pending(self, limit: int = 100) -> list[tuple[int, DomainEvent]]:
        return [(rid, event_from_record(rec)) for rid, rec in self._outbox[:limit]]

    def mark_delivered(self, record_id: int) -> None:
        self._outbox = [(rid, rec) for rid, rec in self._outbox if rid != record_id]

    def acquire_lease(self, owner: str, seconds: float) -> bool:
        holder, expires_at = self._lease
        now = self._clock()
        if holder in (None, owner) or expires_at < now:
            self._lease = (owner, now + seconds)
            return True
        return False

    def release_lease(self, owner: str) -> None:
        if self._lease[0] == owner:
            self._lease = (None, 0.0)  # pragma: no mutate


class SqliteClaimRepository:
    """Optimistic concurrency with a version column and a conditional UPDATE; the outbox rows are
    written in the same transaction as the claim.

    SQL lines carry `pragma: no mutate`: mutmut only changes their letter case, and SQLite
    ignores case in keywords and names, so those mutants are equivalent (finding F-06).
    """

    def __init__(self, conn: sqlite3.Connection, clock: Callable[[], float] = time.time) -> None:
        self._conn = conn
        self._clock = clock
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS claims ("  # pragma: no mutate
                " claim_id TEXT PRIMARY KEY, body TEXT NOT NULL, version INTEGER NOT NULL)"  # pragma: no mutate
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS outbox ("  # pragma: no mutate
                " id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL)"  # pragma: no mutate
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS outbox_lease ("  # pragma: no mutate
                " name TEXT PRIMARY KEY, owner TEXT, expires_at REAL NOT NULL)"  # pragma: no mutate
            )
            exists = self._conn.execute(
                "SELECT 1 FROM outbox_lease WHERE name = 'relay'"  # pragma: no mutate
            ).fetchone()
            if exists is None:  # write only once, not on every start (F-12)
                self._conn.execute(
                    "INSERT OR IGNORE INTO outbox_lease VALUES ('relay', NULL, 0)"  # pragma: no mutate
                )

    def add(self, claim: Claim, events: Sequence[DomainEvent]) -> None:
        try:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO claims (claim_id, body, version) VALUES (?, ?, 1)",  # pragma: no mutate
                    (claim.claim_id, json.dumps(to_record(claim))),
                )
                self._append(events)
        except sqlite3.IntegrityError:
            raise ConcurrencyConflict(f"claim {claim.claim_id} already exists") from None
        claim.version = 1

    def get(self, claim_id: str) -> Claim:
        row = self._conn.execute(
            "SELECT body, version FROM claims WHERE claim_id = ?", (claim_id,)  # pragma: no mutate
        ).fetchone()
        if row is None:
            raise ClaimNotFound(claim_id)
        return from_record(json.loads(row[0]), row[1])

    def save(self, claim: Claim, events: Sequence[DomainEvent]) -> None:
        with self._conn:
            cur = self._conn.execute(
                "UPDATE claims SET body = ?, version = version + 1 WHERE claim_id = ? AND version = ?",  # pragma: no mutate
                (json.dumps(to_record(claim)), claim.claim_id, claim.version),
            )
            if cur.rowcount == 1:
                self._append(events)
        if cur.rowcount == 0:
            exists = self._conn.execute(
                "SELECT 1 FROM claims WHERE claim_id = ?", (claim.claim_id,)  # pragma: no mutate
            ).fetchone()
            if exists is None:
                raise ClaimNotFound(claim.claim_id)
            raise ConcurrencyConflict(f"claim {claim.claim_id} changed since v{claim.version}")
        claim.version += 1

    def _append(self, events: Sequence[DomainEvent]) -> None:
        self._conn.executemany(
            "INSERT INTO outbox (body) VALUES (?)",  # pragma: no mutate
            [(json.dumps(event_to_record(e)),) for e in events],
        )

    def pending(self, limit: int = 100) -> list[tuple[int, DomainEvent]]:
        rows = self._conn.execute(
            "SELECT id, body FROM outbox ORDER BY id LIMIT ?", (limit,)  # pragma: no mutate
        ).fetchall()
        return [(rid, event_from_record(json.loads(body))) for rid, body in rows]

    def mark_delivered(self, record_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM outbox WHERE id = ?", (record_id,))  # pragma: no mutate

    def acquire_lease(self, owner: str, seconds: float) -> bool:
        """One conditional UPDATE, so two processes can't both take the lease."""
        now = self._clock()
        with self._conn:
            cur = self._conn.execute(
                "UPDATE outbox_lease SET owner = ?, expires_at = ? WHERE name = 'relay'"  # pragma: no mutate
                " AND (owner IS NULL OR owner = ? OR expires_at < ?)",  # pragma: no mutate
                (owner, now + seconds, owner, now),
            )
        return cur.rowcount == 1

    def release_lease(self, owner: str) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE outbox_lease SET owner = NULL, expires_at = 0"  # pragma: no mutate
                " WHERE name = 'relay' AND owner = ?",  # pragma: no mutate
                (owner,),
            )
