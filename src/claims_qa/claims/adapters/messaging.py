"""Outbound messaging: domain events become published-language messages for other contexts.

Internal events can change freely; each published message version is a contract
(contracts/<name>.v<N>.json). During a migration Claims publishes several versions side by
side ("expand"), and stops one only when no consumer reads it ("contract"): see
contracts/consumers.json and tests/contract/test_published_language.py.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from claims_qa.claims.domain import ClaimApproved, DomainEvent

Message = dict[str, Any]

# Versions of claims.claim_approved published today. Remove one only when no consumer reads it.
PUBLISHED_VERSIONS: tuple[int, ...] = (1, 2)


def _approved_v1(e: ClaimApproved) -> Message:
    return {
        "type": "claims.claim_approved",
        "schema_version": 1,
        "claim_id": e.claim_id,
        "policy_id": e.policy_id,
        "payable": {"amount": str(e.payable.amount), "currency": e.payable.currency},
    }


def _approved_v2(e: ClaimApproved) -> Message:
    return {
        "type": "claims.claim_approved",
        "schema_version": 2,
        "claim_id": e.claim_id,
        "policy_id": e.policy_id,
        "payable": {"amount_minor": int(e.payable.amount * 100), "currency": e.payable.currency},
        "loss_type": e.loss_type.value,
        "adjuster": e.adjuster,
    }


_APPROVED = {1: _approved_v1, 2: _approved_v2}


def to_messages(event: DomainEvent, versions: tuple[int, ...] = PUBLISHED_VERSIONS) -> list[Message]:
    """Only events other contexts need are published, one message per published version."""
    if isinstance(event, ClaimApproved):
        return [_APPROVED[v](event) for v in versions]
    return []


class InMemoryBus:
    """Publishes translated messages to subscribers and keeps every domain event for tests."""

    def __init__(self) -> None:
        self.events: list[DomainEvent] = []
        self.messages: list[Message] = []
        self._subscribers: list[Callable[[Message], None]] = []

    def subscribe(self, handler: Callable[[Message], None]) -> None:
        self._subscribers.append(handler)

    def publish(self, events: list[DomainEvent]) -> None:
        for event in events:
            self.events.append(event)
            for message in to_messages(event):
                self.messages.append(message)
                for handler in self._subscribers:
                    handler(message)
