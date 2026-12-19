"""Application service: one method per use case. Orchestrates, holds no business rules."""

from __future__ import annotations

from datetime import date

from claims_qa.claims.domain import Claim, LossType
from claims_qa.claims.ports import ClaimRepository, CoverageProvider, EventPublisher
from claims_qa.shared.money import Money


class ClaimsService:
    def __init__(self, repo: ClaimRepository, coverage: CoverageProvider, publisher: EventPublisher):
        self._repo = repo
        self._coverage = coverage
        self._publisher = publisher

    def file_claim(
        self,
        claim_id: str,
        policy_id: str,
        loss_type: LossType,
        incident_date: date,
        reported_date: date,
        claimed: Money,
    ) -> Claim:
        claim = Claim.file(claim_id, policy_id, loss_type, incident_date, reported_date, claimed)
        self._repo.add(claim)
        self._publisher.publish(claim.pull_events())
        return claim

    def start_review(self, claim_id: str, adjuster: str) -> Claim:
        return self._change(claim_id, lambda c: c.start_review(adjuster))

    def assess(self, claim_id: str) -> Claim:
        def decide(claim: Claim) -> None:
            terms = self._coverage.terms_for(claim.policy_id, claim.loss_type, claim.incident_date)
            claim.assess(terms)

        return self._change(claim_id, decide)

    def confirm_payment(self, claim_id: str, payment_ref: str) -> Claim:
        return self._change(claim_id, lambda c: c.mark_paid(payment_ref))

    def withdraw(self, claim_id: str) -> Claim:
        return self._change(claim_id, lambda c: c.withdraw())

    def _change(self, claim_id: str, action) -> Claim:
        claim = self._repo.get(claim_id)
        action(claim)
        events = claim.pull_events()
        if events:
            self._repo.save(claim)
            self._publisher.publish(events)
        return claim
