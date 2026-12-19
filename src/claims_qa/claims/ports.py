"""Ports: what the claims application needs from the outside world."""

from __future__ import annotations

from datetime import date
from typing import Protocol

from claims_qa.claims.domain import Claim, CoverageTerms, DomainEvent, LossType


class ClaimNotFound(LookupError):
    pass


class ConcurrencyConflict(RuntimeError):
    """Someone else saved this claim since it was loaded."""


class ClaimRepository(Protocol):
    def add(self, claim: Claim) -> None: ...
    def get(self, claim_id: str) -> Claim: ...
    def save(self, claim: Claim) -> None: ...


class CoverageProvider(Protocol):
    def terms_for(self, policy_id: str, loss_type: LossType, incident_date: date) -> CoverageTerms: ...


class EventPublisher(Protocol):
    def publish(self, events: list[DomainEvent]) -> None: ...
