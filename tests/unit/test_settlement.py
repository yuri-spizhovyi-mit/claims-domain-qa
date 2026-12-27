"""Settlement rule, boundary by boundary. payable = min(claimed, limit) - deductible, floor 0."""

import pytest

from claims_qa.claims.domain import settle
from tests.builders import cad, terms

LIMIT, DED = cad(10000), cad(500)


@pytest.mark.rule("R-12", "R-13")
@pytest.mark.parametrize(
    "claimed, expected_payable, expected_reason",
    [
        ("499.99", "0.00", "loss does not exceed the deductible"),
        ("500.00", "0.00", "loss does not exceed the deductible"),
        ("500.01", "0.01", None),
        ("9999.99", "9499.99", None),
        ("10000.00", "9500.00", None),
        ("10000.01", "9500.00", None),  # capped at the limit
        ("1000000", "9500.00", None),
    ],
)
def test_boundaries(claimed, expected_payable, expected_reason):
    payable, reason = settle(cad(claimed), terms(limit=LIMIT, deductible=DED))
    assert payable == cad(expected_payable)
    assert reason == expected_reason


@pytest.mark.rule("R-12")
def test_zero_deductible_pays_in_full():
    assert settle(cad(700), terms(deductible=cad(0))) == (cad(700), None)


@pytest.mark.rule("R-10")
def test_not_in_force_wins_over_everything():
    _, reason = settle(cad(5000), terms(in_force=False, limit=None))
    assert reason == "policy not in force on the incident date"


@pytest.mark.rule("R-11")
def test_uncovered_loss_type():
    assert settle(cad(5000), terms(limit=None)) == (cad(0), "loss type not covered by the policy")
