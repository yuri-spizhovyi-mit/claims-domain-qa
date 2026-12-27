"""R-22, a payout is for a positive amount and is sent once, at every edge and for its whole life.
A sent payout could have its status reset and be sent again (finding F-13)."""

import dataclasses

import pytest

from claims_qa.payout.application import PayoutService
from claims_qa.payout.domain import Payout, PayoutError, PayoutStatus
from claims_qa.shared.money import Money
from tests.builders import cad

pytestmark = pytest.mark.rule("R-22")


@pytest.mark.parametrize("amount", [cad("0.01"), cad(1_000_000), Money.of("0.01", "USD")], ids=str)
def test_any_positive_amount_is_accepted(amount):
    assert Payout("P-1", "C-1", amount).amount == amount


@pytest.mark.parametrize("amount", [cad(0), cad("-0.01"), Money.of(0, "USD")], ids=str)
def test_zero_and_negative_amounts_are_refused(amount):
    with pytest.raises(PayoutError) as raised:
        Payout("P-1", "C-1", amount)
    assert str(raised.value) == "a payout must be for a positive amount"


def test_a_new_payout_is_scheduled_and_sending_marks_it_sent():
    payout = Payout("P-1", "C-1", cad(10))
    assert payout.status is PayoutStatus.SCHEDULED
    assert payout.send() == "PAY-P-1"
    assert payout.status is PayoutStatus.SENT


def test_a_refused_second_send_leaves_it_sent():
    payout = Payout("P-1", "C-1", cad(10))
    payout.send()
    with pytest.raises(PayoutError, match="payout already sent"):
        payout.send()
    assert payout.status is PayoutStatus.SENT


@pytest.mark.parametrize("field, value", [("status", PayoutStatus.SCHEDULED), ("amount", cad(0)),
                                          ("claim_id", "C-OTHER"), ("payout_id", "P-OTHER")])
def test_a_payout_cannot_be_edited_around_its_rules(field, value):
    """Resetting status let a sent payout be sent again; editing amount made it zero."""
    payout = Payout("P-1", "C-1", cad(10))
    payout.send()
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(payout, field, value)
    with pytest.raises(PayoutError, match="payout already sent"):
        payout.send()


@pytest.mark.parametrize("amount_minor", [0, -1])
def test_a_message_that_slips_past_the_schema_with_no_amount_pays_nothing(amount_minor):
    """The v2 schema forbids amount_minor < 1; if a message breaks it anyway, Payout refuses
    loudly and records nothing, rather than scheduling a zero or negative payment."""
    service = PayoutService()
    message = {"type": "claims.claim_approved", "schema_version": 2, "claim_id": "C-1", "policy_id": "POL-1",
               "payable": {"amount_minor": amount_minor, "currency": "CAD"}, "loss_type": "fire", "adjuster": "a"}
    with pytest.raises(PayoutError):
        service.on_message(message)
    assert service.payouts == {}
