"""Given a claim in some state, when a command arrives, then these events (or this refusal).

Assertions are on domain events, the aggregate's observable output, not on private fields.
"""

from datetime import date

import pytest

from claims_qa.claims.domain import (
    Claim,
    ClaimApproved,
    ClaimFiled,
    ClaimPaid,
    ClaimRejected,
    ClaimRuleViolation,
    ClaimStatus,
    ClaimWithdrawn,
    InvalidTransition,
    LossType,
    ReviewStarted,
)
from tests.builders import a_claim, cad, terms

S = ClaimStatus


class TestFiling:
    @pytest.mark.rule("R-06", "R-15")
    def test_filing_records_claim_filed(self):
        claim = Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 1), date(2026, 3, 2), cad(800))
        assert claim.pull_events() == [ClaimFiled("C-9", "POL-1", LossType.FIRE, cad(800))]
        assert claim.status is S.FILED

    @pytest.mark.rule("R-06")
    def test_filing_keeps_every_fact_of_the_loss(self):
        claim = Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 1), date(2026, 3, 2), cad(800))
        assert (claim.claim_id, claim.policy_id, claim.loss_type) == ("C-9", "POL-1", LossType.FIRE)
        assert (claim.incident_date, claim.reported_date) == (date(2026, 3, 1), date(2026, 3, 2))
        assert claim.claimed == cad(800)

    @pytest.mark.rule("R-06")
    def test_same_day_report_is_allowed(self):
        Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 1), date(2026, 3, 1), cad(1))

    @pytest.mark.rule("R-06")
    def test_cannot_report_before_the_incident(self):
        with pytest.raises(ClaimRuleViolation, match="before it happened"):
            Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 2), date(2026, 3, 1), cad(800))

    @pytest.mark.rule("R-06")
    @pytest.mark.parametrize("amount", [0, -1, "-0.01"])
    def test_claimed_amount_must_be_positive(self, amount):
        with pytest.raises(ClaimRuleViolation, match="positive"):
            Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 1), date(2026, 3, 1), cad(amount))

    @pytest.mark.rule("R-06")
    def test_smallest_positive_amount_is_accepted(self):
        Claim.file("C-9", "POL-1", LossType.FIRE, date(2026, 3, 1), date(2026, 3, 1), cad("0.01"))

    @pytest.mark.rule("R-06")
    @pytest.mark.parametrize("cid,pid", [("", "POL-1"), ("C-1", "")])
    def test_ids_are_required(self, cid, pid):
        with pytest.raises(ClaimRuleViolation):
            Claim.file(cid, pid, LossType.FIRE, date(2026, 3, 1), date(2026, 3, 1), cad(1))


class TestReviewAndAssessment:
    @pytest.mark.rule("R-08", "R-15")
    def test_review_names_the_adjuster(self):
        claim = a_claim().build()
        claim.start_review("adj-7")
        assert claim.pull_events() == [ReviewStarted("C-1", "adj-7")]
        assert claim.adjuster == "adj-7"

    @pytest.mark.rule("R-08")
    def test_review_needs_an_adjuster(self):
        with pytest.raises(ClaimRuleViolation):
            a_claim().build().start_review("")

    @pytest.mark.rule("R-12", "R-15")
    def test_approval_pays_claimed_minus_deductible(self):
        claim = a_claim().claiming(5000).in_state(S.UNDER_REVIEW).build()
        claim.assess(terms(limit=cad(10000), deductible=cad(500)))
        assert claim.pull_events() == [ClaimApproved("C-1", "POL-1", cad(4500), LossType.WATER_DAMAGE, "adj-1")]
        assert claim.payable == cad(4500)  # the event and the stored state must agree

    @pytest.mark.rule("R-11", "R-15")
    def test_rejection_gives_a_reason(self):
        claim = a_claim().in_state(S.UNDER_REVIEW).build()
        claim.assess(terms(limit=None))
        assert claim.pull_events() == [ClaimRejected("C-1", "loss type not covered by the policy")]
        assert claim.rejection_reason == "loss type not covered by the policy"
        assert claim.payable is None

    @pytest.mark.rule("R-09")
    def test_terms_from_another_policy_are_refused(self):
        claim = a_claim().in_state(S.UNDER_REVIEW).build()
        with pytest.raises(ClaimRuleViolation, match="another policy"):
            claim.assess(terms(policy_id="POL-OTHER"))
        assert claim.pull_events() == []

    @pytest.mark.rule("R-09")
    def test_currency_mismatch_is_refused(self):
        from claims_qa.shared.money import Money

        claim = a_claim().in_state(S.UNDER_REVIEW).build()
        with pytest.raises(ClaimRuleViolation, match="currency"):
            claim.assess(terms(limit=Money.of(100, "USD"), deductible=Money.of(1, "USD")))


class TestPaymentAndWithdrawal:
    @pytest.mark.rule("R-14", "R-15")
    def test_payment_confirmation(self):
        claim = a_claim().in_state(S.APPROVED).build()
        claim.mark_paid("PAY-77")
        assert claim.pull_events() == [ClaimPaid("C-1", "PAY-77")]

    @pytest.mark.rule("R-14")
    def test_duplicate_payment_confirmation_is_a_no_op(self):
        claim = a_claim().in_state(S.PAID).build()  # paid with PAY-1
        claim.mark_paid("PAY-1")
        assert claim.pull_events() == []

    @pytest.mark.rule("R-14")
    def test_a_different_payment_for_a_paid_claim_is_refused(self):
        with pytest.raises(InvalidTransition):
            a_claim().in_state(S.PAID).build().mark_paid("PAY-2")

    @pytest.mark.rule("R-07", "R-15")
    @pytest.mark.parametrize("state", [S.FILED, S.UNDER_REVIEW])
    def test_open_claims_can_be_withdrawn(self, state):
        claim = a_claim().in_state(state).build()
        claim.withdraw()
        assert claim.pull_events() == [ClaimWithdrawn("C-1")]


# The full transition table. Every (state, command) pair not listed as allowed must be refused.
COMMANDS = {
    "start_review": lambda c: c.start_review("adj-1"),
    "assess": lambda c: c.assess(terms()),
    "mark_paid": lambda c: c.mark_paid("PAY-NEW"),
    "withdraw": lambda c: c.withdraw(),
}
VERB = {"start_review": "start review", "assess": "assess", "mark_paid": "mark as paid", "withdraw": "withdraw"}
ALLOWED = {
    (S.FILED, "start_review"),
    (S.FILED, "withdraw"),
    (S.UNDER_REVIEW, "assess"),
    (S.UNDER_REVIEW, "withdraw"),
    (S.APPROVED, "mark_paid"),
}


@pytest.mark.rule("R-07")
@pytest.mark.parametrize("state", list(S))
@pytest.mark.parametrize("command", list(COMMANDS))
def test_transition_table(state, command):
    claim = a_claim().in_state(state).build()
    if (state, command) in ALLOWED:
        COMMANDS[command](claim)
        assert len(claim.pull_events()) == 1
    else:
        with pytest.raises(InvalidTransition) as raised:
            COMMANDS[command](claim)
        assert str(raised.value) == f"cannot {VERB[command]} a claim that is {state.value}"
        assert claim.status is state, "a refused command must not change state"
        assert claim.pull_events() == []
