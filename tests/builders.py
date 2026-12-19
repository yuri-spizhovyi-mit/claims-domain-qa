"""Test data builders: tests name only what matters to them; everything else has a valid default."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

from claims_qa.claims.domain import Claim, ClaimStatus, CoverageTerms, LossType
from claims_qa.policy.domain import Peril, Policy
from claims_qa.shared.money import Money

D = date(2026, 6, 15)


def cad(amount: str | int) -> Money:
    return Money.of(amount, "CAD")


@dataclass
class ClaimBuilder:
    claim_id: str = "C-1"
    policy_id: str = "POL-1"
    loss_type: LossType = LossType.WATER_DAMAGE
    incident_date: date = D
    reported_date: date = D
    claimed: Money = field(default_factory=lambda: cad(5000))
    target: ClaimStatus = ClaimStatus.FILED
    terms: CoverageTerms | None = None

    def claiming(self, amount: str | int) -> ClaimBuilder:
        return replace(self, claimed=cad(amount))

    def in_state(self, status: ClaimStatus) -> ClaimBuilder:
        return replace(self, target=status)

    def build(self) -> Claim:
        """Reach the target state through the public API, never by setting fields."""
        claim = Claim.file(
            self.claim_id, self.policy_id, self.loss_type, self.incident_date, self.reported_date, self.claimed
        )
        t = self.target
        if t is ClaimStatus.WITHDRAWN:
            claim.withdraw()
        elif t is not ClaimStatus.FILED:
            claim.start_review("adj-1")
            if t in (ClaimStatus.APPROVED, ClaimStatus.PAID):
                claim.assess(self.terms or TermsBuilder(policy_id=self.policy_id).build())
            elif t is ClaimStatus.REJECTED:
                claim.assess(TermsBuilder(policy_id=self.policy_id, in_force=False).build())
            if t is ClaimStatus.PAID:
                claim.mark_paid("PAY-1")
        claim.pull_events()  # history is set-up, not what the test asserts
        assert claim.status is t
        return claim


def a_claim() -> ClaimBuilder:
    return ClaimBuilder()


@dataclass
class TermsBuilder:
    policy_id: str = "POL-1"
    in_force: bool = True
    limit: Money | None = field(default_factory=lambda: cad(10000))
    deductible: Money = field(default_factory=lambda: cad(500))

    def build(self) -> CoverageTerms:
        return CoverageTerms(self.policy_id, self.in_force, self.limit, self.deductible)


def terms(**kw) -> CoverageTerms:
    return TermsBuilder(**kw).build()


def a_policy(policy_id: str = "POL-1", **kw) -> Policy:
    defaults = dict(
        holder="A. Holder",
        starts_on=date(2026, 1, 1),
        ends_on=date(2027, 1, 1),
        deductible=cad(500),
        limits={Peril.WATER: cad(10000), Peril.FIRE: cad(250000)},
    )
    defaults.update(kw)
    return Policy(policy_id=policy_id, **defaults)
