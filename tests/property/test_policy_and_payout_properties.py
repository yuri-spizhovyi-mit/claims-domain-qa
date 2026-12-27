"""R-03 and R-22 for any input: a policy or payout is built exactly when its rules hold, judged
by a separate statement of each rule (an oracle), and a payout is sent exactly once however
many times it is asked (finding F-13)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from claims_qa.payout.domain import Payout, PayoutError
from claims_qa.policy.domain import Peril, Policy, PolicyError
from claims_qa.shared.money import Money

currencies = st.sampled_from(["CAD", "USD"])
cents = st.integers(-500, 50_000)
days = st.integers(-3, 400)


def money(c, cur):
    return Money.of(Decimal(c) / 100, cur)


@pytest.mark.rule("R-03")
@given(
    length=days,
    deductible=cents,
    currency=currencies,
    limits=st.dictionaries(st.sampled_from(list(Peril)), st.tuples(cents, currencies), max_size=4),
)
def test_a_policy_exists_exactly_when_it_is_valid(length, deductible, currency, limits):
    start = date(2026, 1, 1)
    parts = dict(
        policy_id="POL-1", holder="H", starts_on=start, ends_on=start + timedelta(days=length),
        deductible=money(deductible, currency), limits={p: money(c, cur) for p, (c, cur) in limits.items()},
    )
    valid = length > 0 and deductible >= 0 and all(c > 0 and cur == currency for c, cur in limits.values())
    try:
        Policy(**parts)
        built = True
    except PolicyError:
        built = False
    assert built == valid


@pytest.mark.rule("R-22")
@given(c=cents, currency=currencies)
def test_a_payout_exists_exactly_when_its_amount_is_positive(c, currency):
    try:
        Payout("P-1", "C-1", money(c, currency))
        built = True
    except PayoutError:
        built = False
    assert built == (c > 0)


@pytest.mark.rule("R-22")
@given(attempts=st.integers(1, 20))
def test_however_often_it_is_asked_a_payout_is_sent_once(attempts):
    payout, refs = Payout("P-1", "C-1", Money.of(10)), []
    for _ in range(attempts):
        try:
            refs.append(payout.send())
        except PayoutError:
            pass
    assert refs == ["PAY-P-1"]
