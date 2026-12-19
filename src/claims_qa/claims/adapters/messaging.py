"""Outbound messaging: domain events become published-language messages for other contexts.

Internal events can change freely; the published message is a contract (contracts/*.json).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from claims_qa.claims.domain import ClaimApproved, DomainEvent

Message = dict[str, Any]


def to_message(event: DomainEvent) -> Message | None:
    """Only events other contexts need are published. Others stay inside claims."""
    if isinstance(event, ClaimApproved):
        return {
            "type": "claims.claim_approved",
            "schema_version": 1,
            "claim_id": event.claim_id,
            "policy_id": event.policy_id,
            "payable": {"amount": str(event.payable.amount), "currency": event.payable.currency},
        }
    return None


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
            message = to_message(event)
            if message is None:
                continue
            self.messages.append(message)
            for handler in self._subscribers:
                handler(message)
