"""Consumer of claims.claim_approved v1. Validates the message it gets; idempotent per claim."""

from __future__ import annotations

from typing import Any

from claims_qa.payout.domain import Payout
from claims_qa.shared.money import Money


class UnsupportedMessage(ValueError):
    pass


class PayoutService:
    def __init__(self) -> None:
        self.payouts: dict[str, Payout] = {}  # keyed by claim_id

    def on_message(self, message: dict[str, Any]) -> Payout | None:
        if message.get("type") != "claims.claim_approved":
            return None
        if message.get("schema_version") != 1:
            raise UnsupportedMessage(f"schema_version {message.get('schema_version')!r}")
        claim_id = message["claim_id"]
        if claim_id in self.payouts:  # at-least-once delivery: duplicates are expected
            return self.payouts[claim_id]
        payable = message["payable"]
        payout = Payout(
            payout_id=f"P-{claim_id}",
            claim_id=claim_id,
            amount=Money.of(payable["amount"], payable["currency"]),
        )
        self.payouts[claim_id] = payout
        return payout
