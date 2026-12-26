"""Composition root: wires the contexts together. The only module that sees all of them."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from claims_qa.claims.adapters.messaging import InMemoryBus
from claims_qa.claims.adapters.policy_acl import PolicyCoverageProvider
from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository
from claims_qa.claims.application import ClaimsService, OutboxRelay
from claims_qa.payout.application import PayoutService
from claims_qa.policy.domain import Policy


@dataclass
class App:
    claims: ClaimsService
    payouts: PayoutService
    bus: InMemoryBus
    policies: dict[str, Policy]
    relay: OutboxRelay


def build(storage: str = "memory") -> App:
    policies: dict[str, Policy] = {}
    bus = InMemoryBus()
    payouts = PayoutService()
    bus.subscribe(payouts.on_message)
    repo = (
        SqliteClaimRepository(sqlite3.connect(":memory:"))
        if storage == "sqlite"
        else InMemoryClaimRepository()
    )
    relay = OutboxRelay(repo, bus)  # the repository is also the outbox
    claims = ClaimsService(repo, PolicyCoverageProvider(policies), after_commit=relay.run_once)
    return App(claims, payouts, bus, policies, relay)
