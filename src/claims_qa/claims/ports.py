"""Ports: what the claims application needs from the outside world."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from claims_qa.claims.domain import Claim, CoverageTerms, DomainEvent, LossType


class ClaimNotFound(LookupError):
    pass


class ConcurrencyConflict(RuntimeError):
    """Someone else saved this claim since it was loaded."""


class ClaimRepository(Protocol):
    """Stores a claim and the events it recorded in ONE transaction (the transactional outbox).

    `events` is required on purpose: a claim saved without its events is how an approval used to
    get lost (finding F-09).
    """

    def add(self, claim: Claim, events: Sequence[DomainEvent]) -> None: ...
    def get(self, claim_id: str) -> Claim: ...
    def save(self, claim: Claim, events: Sequence[DomainEvent]) -> None: ...


class Outbox(Protocol):
    """Events committed with their claim and not yet delivered, oldest first."""

    def pending(self, limit: int = 100) -> list[tuple[int, DomainEvent]]: ...
    def mark_delivered(self, record_id: int) -> None: ...


class CoverageProvider(Protocol):
    def terms_for(self, policy_id: str, loss_type: LossType, incident_date: date) -> CoverageTerms: ...


class EventPublisher(Protocol):
    def publish(self, events: list[DomainEvent]) -> None: ...
