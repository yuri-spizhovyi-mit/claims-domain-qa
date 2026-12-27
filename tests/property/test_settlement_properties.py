"""Rules the settlement must keep for every input, not just the examples we thought of."""

import pytest
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from claims_qa.claims.domain import CoverageTerms, settle
from claims_qa.shared.money import Money
from tests.strategies import coverage_terms, positive_money

pytestmark = pytest.mark.rule("R-12")


@given(positive_money, coverage_terms())
def test_never_pays_more_than_claimed_or_the_limit(claimed, terms):
    payable, _ = settle(claimed, terms)
    assert payable <= claimed
    if terms.limit is not None:
        assert payable <= terms.limit


@given(positive_money, coverage_terms())
def test_never_negative(claimed, terms):
    payable, _ = settle(claimed, terms)
    assert not payable.is_negative


@pytest.mark.rule("R-13")
@given(positive_money, coverage_terms())
def test_rejected_exactly_when_nothing_is_payable(claimed, terms):
    payable, reason = settle(claimed, terms)
    assert (reason is not None) == payable.is_zero


@given(positive_money, positive_money, coverage_terms())
def test_claiming_more_never_pays_less(a, b, terms):
    lo, hi = (a, b) if a <= b else (b, a)
    assert settle(lo, terms)[0] <= settle(hi, terms)[0]


@given(positive_money, coverage_terms())
def test_a_bigger_deductible_never_pays_more(claimed, terms):
    from dataclasses import replace

    bigger = replace(terms, deductible=terms.deductible + Money.of(1))
    assert settle(claimed, bigger)[0] <= settle(claimed, terms)[0]


@given(st.integers(0, 10**7), st.integers(1, 10**7), st.integers(0, 10**7))
def test_covered_in_force_claim_above_cap_pays_limit_minus_deductible(ded_c, gap_c, over_c):
    # Build the case directly instead of filtering random ones: deductible < limit <= claimed.
    deductible = Money(Decimal(ded_c) / 100)
    limit = deductible + Money(Decimal(gap_c) / 100)
    claimed = limit + Money(Decimal(over_c) / 100)
    terms = CoverageTerms("POL-1", True, limit, deductible)
    assert settle(claimed, terms) == (limit - deductible, None)
