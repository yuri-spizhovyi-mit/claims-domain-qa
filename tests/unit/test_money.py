from decimal import Decimal

import pytest

from claims_qa.shared.money import CurrencyMismatch, Money


def test_equal_by_value_not_identity():
    assert Money.of("10.00") == Money.of(10)
    assert Money.of("10.00") is not Money.of(10)


def test_rounds_to_cents_half_even():
    assert Money.of("0.125").amount == Decimal("0.12")
    assert Money.of("0.135").amount == Decimal("0.14")


def test_never_mixes_currencies():
    with pytest.raises(CurrencyMismatch):
        Money.of(1, "CAD") + Money.of(1, "USD")
    with pytest.raises(CurrencyMismatch):
        Money.of(1, "CAD") < Money.of(1, "USD")


@pytest.mark.parametrize("code", ["cad", "CA", "CADX", "C4D", ""])
def test_rejects_bad_currency_codes(code):
    with pytest.raises(ValueError):
        Money.of(1, code)


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity"])
def test_rejects_non_finite_amounts(bad):
    with pytest.raises(ValueError):
        Money.of(bad)


def test_is_immutable():
    m = Money.of(1)
    with pytest.raises(AttributeError):
        m.amount = Decimal("2")  # type: ignore[misc]


def test_floor_at_zero_and_min():
    assert Money.of(-3).floor_at_zero() == Money.zero()
    assert Money.of(3).floor_at_zero() == Money.of(3)
    assert Money.of(3).min(Money.of(2)) == Money.of(2)
    assert Money.of(2).min(Money.of(3)) == Money.of(2)
