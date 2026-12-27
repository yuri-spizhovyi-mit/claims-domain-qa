"""R-03, a policy is valid, at every edge and for its whole life. Construction-time checks
alone let a policy become invalid later: the caller's limits dict was shared, and every field
could be reassigned (finding F-13)."""

import dataclasses
from datetime import date

import pytest

from claims_qa.policy.domain import Peril, PolicyError, PolicyStatus
from claims_qa.shared.money import Money
from tests.builders import a_policy, cad

pytestmark = pytest.mark.rule("R-03")


# --- Edges that must be accepted ---------------------------------------------------------
@pytest.mark.parametrize(
    "kw",
    [
        dict(starts_on=date(2026, 1, 1), ends_on=date(2026, 1, 2)),  # the shortest valid policy: one day
        dict(deductible=cad(0)),
        dict(limits={Peril.FIRE: cad("0.01")}),
        dict(deductible=Money.of(100, "USD"), limits={Peril.FIRE: Money.of(5000, "USD")}),  # any one currency
    ],
    ids=["one-day-policy", "zero-deductible", "one-cent-limit", "usd-policy"],
)
def test_valid_edges_are_accepted(kw):
    a_policy(**kw)


# --- Edges that must be refused, with the rule they break -------------------------------
@pytest.mark.parametrize(
    "kw, message",
    [
        (dict(starts_on=date(2026, 1, 2), ends_on=date(2026, 1, 1)), "policy must end after it starts"),
        (dict(deductible=cad("-0.01")), "deductible cannot be negative"),
        (dict(limits={Peril.FIRE: cad("-0.01")}), "limit for fire must be positive"),
        (dict(limits={Peril.WATER: cad(5), Peril.FIRE: cad(0)}), "limit for fire must be positive"),
        (dict(limits={Peril.WATER: cad(5), Peril.THEFT: Money.of(5, "EUR")}), "limit for theft is in another currency"),
    ],
    ids=["ends-before-start", "deductible-minus-a-cent", "negative-limit", "bad-limit-after-a-good-one",
         "second-limit-in-another-currency"],
)
def test_invalid_edges_are_refused_and_named(kw, message):
    with pytest.raises(PolicyError) as raised:
        a_policy(**kw)
    assert str(raised.value) == message


# --- The rule holds for the policy's whole life ------------------------------------------
def test_editing_the_dict_passed_in_does_not_change_the_policy():
    template = {Peril.FIRE: cad(100)}
    policy = a_policy(limits=template)
    template[Peril.FIRE] = cad(-5)  # e.g. a template reused for the next policy
    template[Peril.THEFT] = cad(1)
    assert dict(policy.limits) == {Peril.FIRE: cad(100)}


def test_limits_cannot_be_changed_in_place():
    policy = a_policy()
    with pytest.raises(TypeError):
        policy.limits[Peril.FIRE] = cad(-5)


@pytest.mark.parametrize(
    "field, value",
    [("deductible", cad(-1)), ("ends_on", date(2025, 1, 1)), ("starts_on", date(2030, 1, 1)),
     ("limits", {Peril.FIRE: cad(-5)}), ("status", PolicyStatus.CANCELLED), ("cancelled_on", date(2026, 5, 1))],
)
def test_fields_cannot_be_reassigned(field, value):
    policy = a_policy()
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(policy, field, value)


def test_a_changed_policy_is_a_new_policy_and_is_validated_again():
    policy = a_policy()
    assert dataclasses.replace(policy, deductible=cad(0)).deductible == cad(0)
    with pytest.raises(PolicyError, match="deductible cannot be negative"):
        dataclasses.replace(policy, deductible=cad(-1))


def test_cancel_is_still_the_way_to_cancel():
    policy = a_policy()
    policy.cancel(date(2026, 6, 1))
    assert (policy.status, policy.cancelled_on) == (PolicyStatus.CANCELLED, date(2026, 6, 1))
