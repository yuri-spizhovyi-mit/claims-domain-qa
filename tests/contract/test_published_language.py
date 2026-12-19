"""Consumer-driven contract for claims.claim_approved v1, between Claims (producer) and Payout
(consumer). The JSON Schema in claims_qa/contracts is the agreement both sides test against."""

import json
from importlib import resources

import pytest
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from claims_qa.claims.adapters.messaging import to_message
from claims_qa.claims.domain import ClaimApproved, ClaimFiled, ClaimPaid, LossType
from claims_qa.payout.application import PayoutService
from claims_qa.shared.money import Money
from tests.strategies import positive_money

SCHEMA = json.loads(resources.files("claims_qa.contracts").joinpath("claim_approved.v1.json").read_text())
validator = Draft202012Validator(SCHEMA)
ids = st.text(st.characters(codec="ascii", categories=["L", "N"]), min_size=1, max_size=12)
currencies = st.sampled_from(["CAD", "USD", "EUR"])


def test_schema_itself_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


# --- Producer side: everything Claims publishes matches the schema ------------------------
@given(ids, ids, positive_money, currencies)
def test_producer_messages_match_the_schema(cid, pid, payable, cur):
    msg = to_message(ClaimApproved(cid, pid, Money(payable.amount, cur)))
    errors = list(validator.iter_errors(msg))
    assert not errors, [e.message for e in errors]


@pytest.mark.parametrize(
    "event",
    [ClaimFiled("C-1", "P-1", LossType.FIRE, Money.of(1)), ClaimPaid("C-1", "PAY-1")],
)
def test_internal_events_are_not_published(event):
    assert to_message(event) is None


# --- Consumer side: Payout accepts every message the schema allows -----------------------
schema_valid_messages = st.fixed_dictionaries(
    {
        "type": st.just("claims.claim_approved"),
        "schema_version": st.just(1),
        "claim_id": ids,
        "policy_id": ids,
        "payable": st.fixed_dictionaries(
            {
                "amount": st.integers(1, 10**9).map(lambda c: f"{c // 100}.{c % 100:02d}"),
                "currency": currencies,
            }
        ),
    }
)


@given(schema_valid_messages)
def test_consumer_accepts_every_schema_valid_message(msg):
    validator.validate(msg)  # the generator itself must stay inside the contract
    payout = PayoutService().on_message(msg)
    assert payout is not None
    assert str(payout.amount.amount) == msg["payable"]["amount"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda m: m.pop("payable"),
        lambda m: m.update(payable={"amount": 4500, "currency": "CAD"}),  # number, not string
        lambda m: m.update(payable={"amount": "4500.5", "currency": "CAD"}),
        lambda m: m.update(extra_field="x"),
        lambda m: m.update(schema_version=2),
    ],
    ids=["missing-payable", "numeric-amount", "one-decimal", "extra-field", "v2"],
)
def test_schema_rejects_breaking_shapes(mutate):
    msg = to_message(ClaimApproved("C-1", "P-1", Money.of("4500.00")))
    mutate(msg)
    assert not validator.is_valid(msg)


def test_bus_publishes_each_public_event_after_internal_ones():
    """Internal events are skipped, not a reason to stop: the approval behind them still goes out."""
    from claims_qa.claims.adapters.messaging import InMemoryBus

    bus, seen = InMemoryBus(), []
    bus.subscribe(seen.append)
    approved = ClaimApproved("C-1", "P-1", Money.of("10.00"))
    bus.publish([ClaimFiled("C-1", "P-1", LossType.FIRE, Money.of(1)), approved])
    assert bus.messages == seen == [to_message(approved)]
    assert len(bus.events) == 2
