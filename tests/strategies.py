"""Hypothesis strategies for the domain's value objects."""

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import strategies as st

from claims_qa.claims.domain import CoverageTerms, LossType
from claims_qa.shared.money import Money

cents = st.integers(min_value=0, max_value=10**9)


def money(min_cents: int = 0, max_cents: int = 10**9, currency: str = "CAD"):
    return st.integers(min_cents, max_cents).map(lambda c: Money(Decimal(c) / 100, currency))


positive_money = money(min_cents=1)
loss_types = st.sampled_from(list(LossType))
dates = st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 12, 31))


@st.composite
def incident_and_report(draw):
    incident = draw(dates)
    return incident, incident + timedelta(days=draw(st.integers(0, 365)))


@st.composite
def coverage_terms(draw, policy_id: str = "POL-1"):
    return CoverageTerms(
        policy_id=policy_id,
        in_force=draw(st.booleans()),
        limit=draw(st.none() | positive_money),
        deductible=draw(money(max_cents=10**7)),
    )
