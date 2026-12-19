"""Consumer of claims.claim_approved, versions 1 and 2. Idempotent per claim.

A tolerant reader: it accepts every version it declares in SUPPORTED_VERSIONS (which must match
contracts/consumers.json), and because Claims publishes v1 and v2 of the same approval during the
migration, idempotency per claim is what keeps that to one payout.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from claims_qa.payout.domain import Payout
from claims_qa.shared.money import Money

SUPPORTED_VERSIONS = frozenset({1, 2})


class UnsupportedMessage(ValueError):
    pass


def _amount(message: dict[str, Any]) -> Money:
    payable = message["payable"]
    if message["schema_version"] == 1:
        return Money.of(payable["amount"], payable["currency"])
    return Money(Decimal(payable["amount_minor"]) / 100, payable["currency"])


class PayoutService:
    def __init__(self) -> None:
        self.payouts: dict[str, Payout] = {}  # keyed by claim_id

    def on_message(self, message: dict[str, Any]) -> Payout | None:
        if message.get("type") != "claims.claim_approved":
            return None
        if message.get("schema_version") not in SUPPORTED_VERSIONS:
            raise UnsupportedMessage(f"schema_version {message.get('schema_version')!r}")
        claim_id = message["claim_id"]
        if claim_id in self.payouts:  # at-least-once delivery, and v1 + v2 of one approval
            return self.payouts[claim_id]
        payout = Payout(payout_id=f"P-{claim_id}", claim_id=claim_id, amount=_amount(message))
        self.payouts[claim_id] = payout
        return payout
