"""Payout aggregate. Has its own model of money-in-flight; no import from claims."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from claims_qa.shared.money import Money


class PayoutStatus(str, Enum):
    SCHEDULED = "scheduled"
    SENT = "sent"


class PayoutError(ValueError):
    pass


@dataclass(frozen=True)
class Payout:
    """Fields can't be reassigned, so `send` is the only way to change status: resetting it used
    to let a sent payout be sent again (finding F-13)."""

    payout_id: str
    claim_id: str
    amount: Money
    status: PayoutStatus = PayoutStatus.SCHEDULED

    def __post_init__(self) -> None:
        if not self.amount > Money.zero(self.amount.currency):
            raise PayoutError("a payout must be for a positive amount")

    def send(self) -> str:
        if self.status is PayoutStatus.SENT:
            raise PayoutError("payout already sent")
        object.__setattr__(self, "status", PayoutStatus.SENT)
        return f"PAY-{self.payout_id}"
