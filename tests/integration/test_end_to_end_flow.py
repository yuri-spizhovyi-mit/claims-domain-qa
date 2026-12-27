"""All three contexts wired together through the composition root, on both storage adapters."""

from datetime import date

import pytest

from claims_qa.bootstrap import build
from claims_qa.claims.adapters.policy_acl import UnknownPolicy
from claims_qa.claims.domain import ClaimStatus, LossType
from claims_qa.payout.domain import PayoutStatus
from tests.builders import a_policy, cad


@pytest.fixture(params=["memory", "sqlite"])
def app(request):
    app = build(request.param)
    app.policies["POL-1"] = a_policy()
    return app


@pytest.mark.rule("R-14", "R-19", "R-21")
def test_approved_claim_flows_to_a_payout_and_back(app):
    app.claims.file_claim("C-1", "POL-1", LossType.WATER_DAMAGE, date(2026, 6, 1), date(2026, 6, 2), cad(3000))
    app.claims.start_review("C-1", "adj-1")
    claim = app.claims.assess("C-1")
    assert claim.status is ClaimStatus.APPROVED

    payout = app.payouts.payouts["C-1"]
    assert payout.amount == cad(2500)
    ref = payout.send()
    assert payout.status is PayoutStatus.SENT

    paid = app.claims.confirm_payment("C-1", ref)
    assert paid.status is ClaimStatus.PAID
    assert [type(e).__name__ for e in app.bus.events] == [
        "ClaimFiled", "ReviewStarted", "ClaimApproved", "ClaimPaid",
    ]
    # v1 is retired: one approval, one v2 message, one payout
    assert [m["schema_version"] for m in app.bus.messages] == [2]
    assert len(app.payouts.payouts) == 1


@pytest.mark.rule("R-21")
def test_rejected_claim_produces_no_payout(app):
    app.claims.file_claim("C-2", "POL-1", LossType.THEFT, date(2026, 6, 1), date(2026, 6, 1), cad(3000))
    app.claims.start_review("C-2", "adj-1")
    claim = app.claims.assess("C-2")
    assert claim.rejection_reason == "loss type not covered by the policy"
    assert app.payouts.payouts == {}


@pytest.mark.rule("R-18")
def test_acl_maps_water_damage_to_the_water_peril(app):
    terms = app.claims._coverage.terms_for("POL-1", LossType.WATER_DAMAGE, date(2026, 6, 1))
    assert terms.limit == cad(10000)


@pytest.mark.rule("R-18")
def test_unknown_policy_is_reported_not_guessed(app):
    app.claims.file_claim("C-3", "POL-404", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(10))
    app.claims.start_review("C-3", "adj-1")
    with pytest.raises(UnknownPolicy):
        app.claims.assess("C-3")


@pytest.mark.rule("R-15")
def test_no_op_command_publishes_nothing(app):
    app.claims.file_claim("C-4", "POL-1", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(900))
    app.claims.start_review("C-4", "adj-1")
    app.claims.assess("C-4")
    app.claims.confirm_payment("C-4", "PAY-X")
    before = len(app.bus.events)
    app.claims.confirm_payment("C-4", "PAY-X")  # duplicate confirmation
    assert len(app.bus.events) == before


@pytest.mark.rule("R-07")
def test_withdrawal_through_the_service(app):
    app.claims.file_claim("C-5", "POL-1", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(900))
    claim = app.claims.withdraw("C-5")
    assert claim.status is ClaimStatus.WITHDRAWN
    assert app.claims._repo.get("C-5").status is ClaimStatus.WITHDRAWN  # saved, not just changed
    assert type(app.bus.events[-1]).__name__ == "ClaimWithdrawn"


@pytest.mark.rule("R-18")
def test_unknown_policy_error_names_the_policy(app):
    app.claims.file_claim("C-6", "POL-404", LossType.FIRE, date(2026, 6, 1), date(2026, 6, 1), cad(10))
    app.claims.start_review("C-6", "adj-1")
    with pytest.raises(UnknownPolicy) as raised:
        app.claims.assess("C-6")
    assert raised.value.args == ("POL-404",)
