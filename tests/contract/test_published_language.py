"""Consumer-driven contracts for claims.claim_approved, between Claims (producer) and Payout
(consumer). Each published version has a JSON Schema in claims_qa/contracts; both sides test
against it.

v1 -> v2 was a breaking change (the amount moved from a decimal string to integer cents), rolled
out as expand and contract: Claims published both, Payout moved to v2 and updated
contracts/consumers.json, then Claims stopped publishing v1 (findings F-07, F-10). The registry
tests below keep that order for the next change.
"""

import json
from decimal import Decimal
from importlib import resources

import pytest
from hypothesis import given
from hypothesis import strategies as st
from jsonschema import Draft202012Validator

from claims_qa.claims.adapters import messaging
from claims_qa.claims.adapters.messaging import InMemoryBus, to_messages
from claims_qa.claims.domain import ClaimApproved, ClaimFiled, ClaimPaid, LossType
from claims_qa.payout import application as payout_app
from claims_qa.payout.application import PayoutService, UnsupportedMessage
from claims_qa.shared.money import Money
from tests.strategies import loss_types, positive_money

CONTRACTS = resources.files("claims_qa.contracts")


def schema(version: int) -> Draft202012Validator:
    return Draft202012Validator(json.loads(CONTRACTS.joinpath(f"claim_approved.v{version}.json").read_text()))


V = {2: schema(2)}
CONSUMERS = json.loads(CONTRACTS.joinpath("consumers.json").read_text())["consumers"]
ids = st.text(st.characters(codec="ascii", categories=["L", "N"]), min_size=1, max_size=12)
currencies = st.sampled_from(["CAD", "USD", "EUR"])


@st.composite
def approvals(draw):
    payable = draw(positive_money)
    return ClaimApproved(
        draw(ids), draw(ids), Money(payable.amount, draw(currencies)), draw(loss_types), draw(ids)
    )


@pytest.mark.rule("R-19")
@pytest.mark.parametrize("version", sorted(V))
def test_schemas_are_valid(version):
    Draft202012Validator.check_schema(V[version].schema)


# --- Producer side ------------------------------------------------------------------------
@pytest.mark.rule("R-19")
@given(approvals())
def test_producer_publishes_every_version_and_each_matches_its_schema(event):
    messages = to_messages(event)
    assert [m["schema_version"] for m in messages] == list(messaging.PUBLISHED_VERSIONS)
    for m in messages:
        errors = list(V[m["schema_version"]].iter_errors(m))
        assert not errors, [e.message for e in errors]


@pytest.mark.rule("R-19")
@given(approvals())
def test_v2_carries_the_approved_payment_exactly(event):
    (v2,) = to_messages(event)
    assert Decimal(v2["payable"]["amount_minor"]) / 100 == event.payable.amount
    assert v2["payable"]["currency"] == event.payable.currency
    assert (v2["claim_id"], v2["policy_id"]) == (event.claim_id, event.policy_id)
    assert (v2["loss_type"], v2["adjuster"]) == (event.loss_type.value, event.adjuster)


@pytest.mark.rule("R-19")
@pytest.mark.parametrize(
    "event",
    [ClaimFiled("C-1", "P-1", LossType.FIRE, Money.of(1)), ClaimPaid("C-1", "PAY-1")],
)
def test_internal_events_are_not_published(event):
    assert to_messages(event) == []


@pytest.mark.rule("R-19")
def test_bus_publishes_each_public_event_after_internal_ones():
    """Internal events are skipped, not a reason to stop: the approval behind them still goes out."""
    bus, seen = InMemoryBus(), []
    bus.subscribe(seen.append)
    approved = ClaimApproved("C-1", "P-1", Money.of("10.00"), LossType.FIRE, "adj-1")
    bus.publish([ClaimFiled("C-1", "P-1", LossType.FIRE, Money.of(1)), approved])
    assert bus.messages == seen == to_messages(approved)
    assert len(bus.events) == 2


# --- Consumer side ------------------------------------------------------------------------
amounts_minor = st.integers(1, 10**11)


def _v1(cid, cents, cur):
    return {"type": "claims.claim_approved", "schema_version": 1, "claim_id": cid, "policy_id": "P-1",
            "payable": {"amount": f"{cents // 100}.{cents % 100:02d}", "currency": cur}}


def _v2(cid, cents, cur, loss="fire"):
    return {"type": "claims.claim_approved", "schema_version": 2, "claim_id": cid, "policy_id": "P-1",
            "payable": {"amount_minor": cents, "currency": cur}, "loss_type": loss, "adjuster": "adj-1"}


@pytest.mark.rule("R-21")
@given(ids, amounts_minor, currencies)
def test_consumer_accepts_every_schema_valid_v2_message(cid, cents, cur):
    msg = _v2(cid, cents, cur)
    V[2].validate(msg)  # the generator must stay inside the contract
    payout = PayoutService().on_message(msg)
    assert payout.amount == Money(payout.amount.amount, cur)
    assert int(payout.amount.amount * 100) == cents


@pytest.mark.rule("R-20", "R-21")
@given(ids, amounts_minor, currencies, st.booleans())
def test_a_retired_v1_copy_is_ignored_in_either_order(cid, cents, cur, v1_first):
    """A v1 copy (from before the retirement, still queued somewhere) is skipped, not refused."""
    svc = PayoutService()
    if v1_first:
        assert svc.on_message(_v1(cid, cents, cur)) is None
    payout = svc.on_message(_v2(cid, cents, cur))
    if not v1_first:
        assert svc.on_message(_v1(cid, cents, cur)) is None
    assert svc.payouts == {cid: payout}


@pytest.mark.rule("R-21")
def test_unknown_future_version_is_refused_loudly():
    with pytest.raises(UnsupportedMessage) as raised:
        PayoutService().on_message({**_v2("C-1", 100, "CAD"), "schema_version": 3})
    assert str(raised.value) == "schema_version 3"


# --- Breaking shapes are refused -----------------------------------------------------
@pytest.mark.rule("R-19")
@pytest.mark.parametrize(
    "version, mutate",
    [
        (2, lambda m: m.pop("payable")),
        (2, lambda m: m.update(extra_field="x")),
        (2, lambda m: m.update(payable={"amount": "4500.00", "currency": "CAD"})),  # the v1 shape
        (2, lambda m: m.update(payable={"amount_minor": "450000", "currency": "CAD"})),
        (2, lambda m: m.update(payable={"amount_minor": 0, "currency": "CAD"})),
        (2, lambda m: m.update(loss_type="flood")),
        (2, lambda m: m.pop("adjuster")),
    ],
    ids=["missing-payable", "extra-field", "v1-amount-shape",
         "v2-string-cents", "v2-zero", "v2-unknown-loss-type", "v2-missing-adjuster"],
)
def test_schema_rejects_breaking_shapes(version, mutate):
    event = ClaimApproved("C-1", "P-1", Money.of("4500.00"), LossType.FIRE, "adj-1")
    msg = to_messages(event, versions=(version,))[0]
    mutate(msg)
    assert not V[version].is_valid(msg)


# --- Expand and contract: who may stop publishing what -----------------------------------
@pytest.mark.rule("R-20")
def test_every_version_a_consumer_reads_is_still_published():
    """The 'can I retire v1?' check. Fails if Claims drops a version someone still reads."""
    for consumer, reads in CONSUMERS.items():
        for message_type, versions in reads.items():
            missing = set(versions) - set(messaging.PUBLISHED_VERSIONS)
            assert not missing, f"{consumer} still reads {message_type} v{sorted(missing)}"


@pytest.mark.rule("R-20")
def test_nothing_is_published_that_no_consumer_reads():
    """The contract half of expand and contract: once every consumer has moved on, the old
    version must go, so a finished migration can't leave a dead version behind."""
    read = {v for reads in CONSUMERS.values() for v in reads.get("claims.claim_approved", [])}
    unread = set(messaging.PUBLISHED_VERSIONS) - read
    assert not unread, f"claims.claim_approved v{sorted(unread)} is published but no consumer reads it"


@pytest.mark.rule("R-20")
def test_payout_declares_what_its_code_reads():
    """The registry is only useful if it is true: Payout's entry must match its code."""
    assert set(CONSUMERS["payout"]["claims.claim_approved"]) == set(payout_app.SUPPORTED_VERSIONS)


@pytest.mark.rule("R-20")
def test_every_published_version_has_a_schema():
    for v in messaging.PUBLISHED_VERSIONS:
        assert CONTRACTS.joinpath(f"claim_approved.v{v}.json").is_file()
