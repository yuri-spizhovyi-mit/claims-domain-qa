"""Composition root: wires the contexts together. The only module that sees all of them."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from claims_qa.claims.adapters.messaging import InMemoryBus
from claims_qa.claims.adapters.policy_acl import PolicyCoverageProvider
from claims_qa.claims.adapters.repositories import InMemoryClaimRepository, SqliteClaimRepository
from claims_qa.claims.application import ClaimsService
from claims_qa.payout.application import PayoutService
from claims_qa.policy.domain import Policy


@dataclass
class App:
    claims: ClaimsService
    payouts: PayoutService
    bus: InMemoryBus
    policies: dict[str, Policy]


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
    claims = ClaimsService(repo, PolicyCoverageProvider(policies), bus)
    return App(claims, payouts, bus, policies)
