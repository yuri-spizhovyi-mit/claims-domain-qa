"""Rule messages are written for claims handlers, so they are behaviour: pin them exactly.

Mutation testing found ~45 mutants that changed or blanked these messages without any test
noticing (finding F-01, group A).
"""

from datetime import date

import pytest

from claims_qa.claims.domain import Claim, ClaimRuleViolation, LossType
from claims_qa.policy.domain import Peril, PolicyError, PolicyStatus
from claims_qa.shared.money import CurrencyMismatch, Money
from tests.builders import a_claim, a_policy, cad, terms
from claims_qa.claims.domain import ClaimStatus as S

D = date(2026, 3, 1)

CASES = [
    # (what breaks the rule, exception, exact message)
    (lambda: Claim.file("", "POL-1", LossType.FIRE, D, D, cad(1)),
     ClaimRuleViolation, "claim and policy ids are required"),
    (lambda: Claim.file("C-1", "POL-1", LossType.FIRE, D, D, cad(0)),
     ClaimRuleViolation, "claimed amount must be positive"),
    (lambda: Claim.file("C-1", "POL-1", LossType.FIRE, date(2026, 3, 2), D, cad(1)),
     ClaimRuleViolation, "a loss cannot be reported before it happened"),
    (lambda: a_claim().build().start_review(""),
     ClaimRuleViolation, "an adjuster must be named"),
    (lambda: a_claim().in_state(S.UNDER_REVIEW).build().assess(terms(policy_id="POL-X")),
     ClaimRuleViolation, "coverage terms belong to another policy"),
    (lambda: a_claim().in_state(S.UNDER_REVIEW).build().assess(
        terms(limit=Money.of(9, "USD"), deductible=Money.of(1, "USD"))),
     ClaimRuleViolation, "policy currency differs from claim currency"),
    (lambda: a_claim().in_state(S.APPROVED).build().mark_paid(""),
     ClaimRuleViolation, "a payment reference is required"),
    (lambda: Money.of("NaN"), ValueError, "amount must be finite"),
    (lambda: Money.of(1, "cad"), ValueError, "currency must be an ISO 4217 code, got 'cad'"),
    (lambda: Money.of(1, "CAD") + Money.of(1, "USD"), CurrencyMismatch, "CAD vs USD"),
    (lambda: a_policy(starts_on=date(2026, 1, 1), ends_on=date(2026, 1, 1)),
     PolicyError, "policy must end after it starts"),
    (lambda: a_policy(deductible=cad(-1)), PolicyError, "deductible cannot be negative"),
    (lambda: a_policy(limits={Peril.FIRE: Money.of(5, "USD")}),
     PolicyError, "limit for fire is in another currency"),
    (lambda: a_policy(limits={Peril.FIRE: cad(0)}), PolicyError, "limit for fire must be positive"),
    (lambda: a_policy(status=PolicyStatus.CANCELLED),
     PolicyError, "a policy has a cancellation date exactly when it is cancelled"),
    (lambda: a_policy(cancelled_on=date(2026, 5, 1)),
     PolicyError, "a policy has a cancellation date exactly when it is cancelled"),
    (lambda: a_policy().cancel(date(2027, 2, 1)),
     PolicyError, "cancellation date outside policy period"),
]


RULE_OF = {
    "claim and policy ids are required": "R-06",
    "claimed amount must be positive": "R-06",
    "a loss cannot be reported before it happened": "R-06",
    "an adjuster must be named": "R-08",
    "coverage terms belong to another policy": "R-09",
    "policy currency differs from claim currency": "R-09",
    "a payment reference is required": "R-14",
    "amount must be finite": "R-01",
    "currency must be an ISO 4217 code, got 'cad'": "R-01",
    "CAD vs USD": "R-02",
    "policy must end after it starts": "R-03",
    "deductible cannot be negative": "R-03",
    "limit for fire is in another currency": "R-03",
    "limit for fire must be positive": "R-03",
    "a policy has a cancellation date exactly when it is cancelled": "R-05",
    "cancellation date outside policy period": "R-05",
}


@pytest.mark.parametrize(
    "breaks, exc, message",
    [pytest.param(*case, marks=pytest.mark.rule(RULE_OF[case[2]]), id=case[2]) for case in CASES],
)
def test_rule_message(breaks, exc, message):
    with pytest.raises(exc) as raised:
        breaks()
    assert str(raised.value) == message


@pytest.mark.rule("R-05")
def test_cancelling_twice_message():
    p = a_policy()
    p.cancel(date(2026, 6, 1))
    with pytest.raises(PolicyError) as raised:
        p.cancel(date(2026, 7, 1))
    assert str(raised.value) == "policy already cancelled"
