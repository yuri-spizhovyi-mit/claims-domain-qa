"""Application service: one method per use case. Orchestrates, holds no business rules.

Events are never published here directly. They are committed with the claim (the outbox) and
delivered by OutboxRelay, at least once and in order, so a broker outage can delay an approval
but never lose it (finding F-09).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date

from claims_qa.claims.domain import Claim, LossType
from claims_qa.claims.ports import ClaimRepository, CoverageProvider, EventPublisher, Outbox
from claims_qa.shared.money import Money


class ClaimsService:
    def __init__(
        self,
        repo: ClaimRepository,
        coverage: CoverageProvider,
        after_commit: Callable[[], object] = lambda: None,
    ):
        self._repo = repo
        self._coverage = coverage
        self._after_commit = after_commit  # normally OutboxRelay.run_once: deliver right away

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
        self._repo.add(claim, claim.pull_events())
        self._after_commit()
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
            self._repo.save(claim, events)
            self._after_commit()
        return claim


class OutboxRelay:
    """Delivers committed events, oldest first, at least once.

    An event is marked delivered only after publishing it succeeded. On any failure the relay
    stops (so order is kept) and the event stays pending for the next run. A failure after
    publishing but before marking means the event is delivered again: consumers must be
    idempotent, and Payout is.

    Several relays may run against one outbox. A run with work to do first takes the outbox's
    lease and renews it before every event; a relay without the lease delivers nothing, so events
    are never published by two relays at once. An idle run only reads: taking the lease on every
    poll kept SQLite's write lock so busy that commands timed out (finding F-12).
    """

    def __init__(
        self, outbox: Outbox, publisher: EventPublisher, owner: str | None = None, lease_seconds: float = 30.0
    ) -> None:
        self._outbox = outbox
        self._publisher = publisher
        self.owner = owner or uuid.uuid4().hex
        self._lease_seconds = lease_seconds
        self.last_error: Exception | None = None

    def run_once(self) -> int:
        delivered = 0
        try:
            if not self._outbox.pending(limit=1):  # pragma: no mutate  (only emptiness is read)
                self.last_error = None
                return 0  # idle: a read only, so idle relays never compete with commands for the write lock
            if not self._outbox.acquire_lease(self.owner, self._lease_seconds):
                return 0  # another relay is delivering
            try:
                for record_id, event in self._outbox.pending():
                    if not self._outbox.acquire_lease(self.owner, self._lease_seconds):
                        return delivered  # lease lost (we stalled past it): stop, keep order
                    self._publisher.publish([event])
                    self._outbox.mark_delivered(record_id)
                    delivered += 1
            finally:
                self._outbox.release_lease(self.owner)
        except Exception as exc:  # the command already committed; never fail it here
            self.last_error = exc
            return delivered
        self.last_error = None
        return delivered
