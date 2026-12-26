"""Consumer of claims.claim_approved v2. Idempotent per claim.

SUPPORTED_VERSIONS must match contracts/consumers.json. RETIRED_VERSIONS are versions Payout used
to read and has dropped: while Claims may still publish them, a copy is ignored, because the same
approval also arrives in a supported version. Any other version (an unknown future one) is refused
loudly, so a contract change can't slip past unnoticed (findings F-07, F-10).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from claims_qa.payout.domain import Payout
from claims_qa.shared.money import Money

SUPPORTED_VERSIONS = frozenset({2})
RETIRED_VERSIONS = frozenset({1})


class UnsupportedMessage(ValueError):
    pass


class PayoutService:
    def __init__(self) -> None:
        self.payouts: dict[str, Payout] = {}  # keyed by claim_id

    def on_message(self, message: dict[str, Any]) -> Payout | None:
        if message.get("type") != "claims.claim_approved":
            return None
        version = message.get("schema_version")
        if version in RETIRED_VERSIONS:
            return None
        if version not in SUPPORTED_VERSIONS:
            raise UnsupportedMessage(f"schema_version {version!r}")
        claim_id = message["claim_id"]
        if claim_id in self.payouts:  # at-least-once delivery: duplicates are expected
            return self.payouts[claim_id]
        payable = message["payable"]
        payout = Payout(
            payout_id=f"P-{claim_id}",
            claim_id=claim_id,
            amount=Money(Decimal(payable["amount_minor"]) / 100, payable["currency"]),
        )
        self.payouts[claim_id] = payout
        return payout
