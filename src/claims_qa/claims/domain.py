"""Claims domain model: the Claim aggregate, its events, and the settlement rule.

This module imports nothing outside the claims context except the shared kernel (Money).
The architecture tests enforce that.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from claims_qa.shared.money import Money


# --- Ubiquitous language -------------------------------------------------------------


class LossType(str, Enum):
    """The claims team's word for what happened. Policy calls it a 'peril'; the ACL maps."""

    FIRE = "fire"
    WATER_DAMAGE = "water_damage"
    THEFT = "theft"
    STORM = "storm"


class ClaimStatus(str, Enum):
    FILED = "filed"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    PAID = "paid"
    WITHDRAWN = "withdrawn"


TERMINAL = frozenset({ClaimStatus.REJECTED, ClaimStatus.PAID, ClaimStatus.WITHDRAWN})


class ClaimRuleViolation(ValueError):
    """A business rule said no. The message is written for a claims handler."""


class InvalidTransition(ClaimRuleViolation):
    pass


@dataclass(frozen=True)
class CoverageTerms:
    """What the claims context needs to know about a policy, in its own terms."""

    policy_id: str
    in_force: bool
    limit: Money | None  # None: this loss type is not covered
    deductible: Money


# --- Domain events -------------------------------------------------------------------


@dataclass(frozen=True)
class DomainEvent:
    claim_id: str


@dataclass(frozen=True)
class ClaimFiled(DomainEvent):
    policy_id: str
    loss_type: LossType
    claimed: Money


@dataclass(frozen=True)
class ReviewStarted(DomainEvent):
    adjuster: str


@dataclass(frozen=True)
class ClaimApproved(DomainEvent):
    policy_id: str
    payable: Money
    loss_type: LossType
    adjuster: str


@dataclass(frozen=True)
class ClaimRejected(DomainEvent):
    reason: str


@dataclass(frozen=True)
class ClaimPaid(DomainEvent):
    payment_ref: str


@dataclass(frozen=True)
class ClaimWithdrawn(DomainEvent):
    pass


# --- Domain service: settlement --------------------------------------------------------


def settle(claimed: Money, terms: CoverageTerms) -> tuple[Money, str | None]:
    """Return (payable, rejection_reason). Exactly one of them is meaningful.

    payable = min(claimed, limit) - deductible, and a claim with nothing payable is rejected.
    """
    if not terms.in_force:
        return Money.zero(claimed.currency), "policy not in force on the incident date"
    if terms.limit is None:
        return Money.zero(claimed.currency), "loss type not covered by the policy"
    payable = (claimed.min(terms.limit) - terms.deductible).floor_at_zero()
    if payable.is_zero:
        return payable, "loss does not exceed the deductible"
    return payable, None


# --- Aggregate -------------------------------------------------------------------------


@dataclass
class Claim:
    claim_id: str
    policy_id: str
    loss_type: LossType
    incident_date: date
    reported_date: date
    claimed: Money
    status: ClaimStatus = ClaimStatus.FILED
    adjuster: str | None = None
    payable: Money | None = None
    rejection_reason: str | None = None
    payment_ref: str | None = None
    version: int = 0
    _pending: list[DomainEvent] = field(default_factory=list, repr=False, compare=False)

    # Factory: the only way to create a new claim, so every claim starts valid.
    @classmethod
    def file(
        cls,
        claim_id: str,
        policy_id: str,
        loss_type: LossType,
        incident_date: date,
        reported_date: date,
        claimed: Money,
    ) -> Claim:
        if not claim_id or not policy_id:
            raise ClaimRuleViolation("claim and policy ids are required")
        if not claimed > Money.zero(claimed.currency):
            raise ClaimRuleViolation("claimed amount must be positive")
        if reported_date < incident_date:
            raise ClaimRuleViolation("a loss cannot be reported before it happened")
        claim = cls(claim_id, policy_id, loss_type, incident_date, reported_date, claimed)
        claim._record(ClaimFiled(claim_id, policy_id, loss_type, claimed))
        return claim

    def start_review(self, adjuster: str) -> None:
        self._require(ClaimStatus.FILED, action="start review")
        if not adjuster:
            raise ClaimRuleViolation("an adjuster must be named")
        self.status = ClaimStatus.UNDER_REVIEW
        self.adjuster = adjuster
        self._record(ReviewStarted(self.claim_id, adjuster))

    def assess(self, terms: CoverageTerms) -> None:
        """Decide the claim against the policy terms: approve with a payable amount, or reject."""
        self._require(ClaimStatus.UNDER_REVIEW, action="assess")
        if terms.policy_id != self.policy_id:
            raise ClaimRuleViolation("coverage terms belong to another policy")
        if terms.deductible.currency != self.claimed.currency:
            raise ClaimRuleViolation("policy currency differs from claim currency")
        payable, reason = settle(self.claimed, terms)
        if reason is not None:
            self.status = ClaimStatus.REJECTED
            self.rejection_reason = reason
            self._record(ClaimRejected(self.claim_id, reason))
        else:
            self.status = ClaimStatus.APPROVED
            self.payable = payable
            assert self.adjuster is not None  # set by start_review, the only way into UNDER_REVIEW
            self._record(ClaimApproved(self.claim_id, self.policy_id, payable, self.loss_type, self.adjuster))

    def mark_paid(self, payment_ref: str) -> None:
        if self.status is ClaimStatus.PAID and self.payment_ref == payment_ref:
            return  # idempotent: the same payment confirmation may arrive twice
        self._require(ClaimStatus.APPROVED, action="mark as paid")
        if not payment_ref:
            raise ClaimRuleViolation("a payment reference is required")
        self.status = ClaimStatus.PAID
        self.payment_ref = payment_ref
        self._record(ClaimPaid(self.claim_id, payment_ref))

    def withdraw(self) -> None:
        self._require(ClaimStatus.FILED, ClaimStatus.UNDER_REVIEW, action="withdraw")
        self.status = ClaimStatus.WITHDRAWN
        self._record(ClaimWithdrawn(self.claim_id))

    # --- events ----------------------------------------------------------------------

    def pull_events(self) -> list[DomainEvent]:
        events, self._pending = self._pending, []
        return events

    def _record(self, event: DomainEvent) -> None:
        self._pending.append(event)

    def _require(self, *allowed: ClaimStatus, action: str) -> None:
        if self.status not in allowed:
            raise InvalidTransition(f"cannot {action} a claim that is {self.status.value}")
