import pytest
from hypothesis import given
from hypothesis import strategies as st

from claims_qa.shared.money import Money
from tests.strategies import money

pytestmark = pytest.mark.rule("R-01")

m = money(max_cents=10**12)


@pytest.mark.rule("R-02")
@given(m, m)
def test_addition_commutes(a, b):
    assert a + b == b + a


@given(m, m, m)
def test_addition_associates(a, b, c):
    assert (a + b) + c == a + (b + c)


@given(m, m)
def test_subtraction_undoes_addition(a, b):
    assert (a + b) - b == a


@given(m)
def test_zero_is_identity(a):
    assert a + Money.zero() == a


@given(m, m)
def test_min_is_one_of_its_arguments_and_not_greater(a, b):
    lo = a.min(b)
    assert lo in (a, b) and lo <= a and lo <= b


@given(st.decimals(allow_nan=False, allow_infinity=False, places=6, min_value=-10**9, max_value=10**9))
def test_always_whole_cents(d):
    assert Money(d).amount.as_tuple().exponent == -2
