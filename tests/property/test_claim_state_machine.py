"""Stateful property test: Hypothesis drives a claim with random command sequences and
compares it to a tiny reference model after every step."""

import pytest
from datetime import date

from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from claims_qa.claims.domain import (
    TERMINAL,
    Claim,
    ClaimApproved,
    ClaimRuleViolation,
    ClaimStatus,
    InvalidTransition,
    LossType,
    settle,
)
from tests.strategies import coverage_terms, positive_money

S = ClaimStatus
# Reference model: what each command does from each state (None = must be refused).
MODEL = {
    "start_review": {S.FILED: S.UNDER_REVIEW},
    "withdraw": {S.FILED: S.WITHDRAWN, S.UNDER_REVIEW: S.WITHDRAWN},
    "mark_paid": {S.APPROVED: S.PAID},
}


class ClaimLifecycle(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.claim: Claim | None = None
        self.expected: ClaimStatus | None = None
        self.history: list[ClaimStatus] = []
        self.events = []

    @precondition(lambda self: self.claim is None)
    @rule(claimed=positive_money, loss=st.sampled_from(list(LossType)))
    def file(self, claimed, loss):
        self.claim = Claim.file("C-1", "POL-1", loss, date(2026, 1, 1), date(2026, 1, 2), claimed)
        self.expected = S.FILED
        self._step()

    def _try(self, command: str, action):
        before = self.claim.status
        target = MODEL[command].get(before)
        try:
            action()
        except InvalidTransition:
            assert target is None, f"{command} wrongly refused from {before}"
        else:
            # mark_paid with the same ref on a paid claim is the one allowed no-op
            if target is None:
                assert command == "mark_paid" and before is S.PAID
            else:
                self.expected = target
        self._step()

    @precondition(lambda self: self.claim is not None)
    @rule()
    def start_review(self):
        self._try("start_review", lambda: self.claim.start_review("adj"))

    @precondition(lambda self: self.claim is not None)
    @rule()
    def withdraw(self):
        self._try("withdraw", self.claim.withdraw)

    @precondition(lambda self: self.claim is not None)
    @rule()
    def mark_paid(self):
        self._try("mark_paid", lambda: self.claim.mark_paid("PAY-1"))

    @precondition(lambda self: self.claim is not None)
    @rule(terms=coverage_terms())
    def assess(self, terms):
        before = self.claim.status
        try:
            self.claim.assess(terms)
        except InvalidTransition:
            assert before is not S.UNDER_REVIEW
        except ClaimRuleViolation:
            raise AssertionError("generated terms always match the claim")
        else:
            assert before is S.UNDER_REVIEW
            payable, reason = settle(self.claim.claimed, terms)
            self.expected = S.REJECTED if reason else S.APPROVED
            if not reason:
                assert self.claim.payable == payable
        self._step()

    def _step(self):
        self.events.extend(self.claim.pull_events())
        self.history.append(self.claim.status)

    @invariant()
    def matches_model(self):
        if self.claim is not None:
            assert self.claim.status is self.expected

    @invariant()
    def terminal_states_are_final(self):
        for i, s in enumerate(self.history):
            if s in TERMINAL:
                assert all(t is s for t in self.history[i:]), self.history

    @invariant()
    def one_event_per_state_change(self):
        changes = sum(1 for a, b in zip(self.history, self.history[1:]) if a is not b)
        if self.history:
            assert len(self.events) == changes + 1  # +1 for ClaimFiled

    @invariant()
    def approved_amount_never_exceeds_claim(self):
        for e in self.events:
            if isinstance(e, ClaimApproved):
                assert e.payable <= self.claim.claimed


TestClaimLifecycle = ClaimLifecycle.TestCase
TestClaimLifecycle.pytestmark = [pytest.mark.rule("R-07", "R-12", "R-15")]
