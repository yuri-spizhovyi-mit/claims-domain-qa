from datetime import date

import pytest

from claims_qa.payout.application import PayoutService, UnsupportedMessage
from claims_qa.payout.domain import Payout, PayoutError
from claims_qa.policy.domain import Peril, PolicyError
from claims_qa.shared.money import Money
from tests.builders import a_policy, cad


class TestPolicy:
    @pytest.mark.rule("R-04")
    def test_in_force_window_is_half_open(self):
        p = a_policy()
        assert not p.in_force_on(date(2025, 12, 31))
        assert p.in_force_on(date(2026, 1, 1))
        assert p.in_force_on(date(2026, 12, 31))
        assert not p.in_force_on(date(2027, 1, 1))

    @pytest.mark.rule("R-04")
    def test_cancellation_ends_cover_from_that_day(self):
        p = a_policy()
        p.cancel(date(2026, 6, 1))
        assert p.in_force_on(date(2026, 5, 31))
        assert not p.in_force_on(date(2026, 6, 1))

    @pytest.mark.rule("R-05")
    @pytest.mark.parametrize("on", [date(2026, 1, 1), date(2027, 1, 1)], ids=["first-day", "last-day"])
    def test_cancellation_is_allowed_on_both_edges_of_the_period(self, on):
        p = a_policy()
        p.cancel(on)
        assert p.cancelled_on == on

    @pytest.mark.rule("R-05")
    def test_cannot_cancel_twice(self):
        p = a_policy()
        p.cancel(date(2026, 6, 1))
        with pytest.raises(PolicyError):
            p.cancel(date(2026, 7, 1))

    @pytest.mark.rule("R-05")
    def test_cancellation_must_fall_in_the_period(self):
        with pytest.raises(PolicyError):
            a_policy().cancel(date(2027, 2, 1))

    @pytest.mark.rule("R-03")
    @pytest.mark.parametrize(
        "kw",
        [
            dict(starts_on=date(2026, 1, 1), ends_on=date(2026, 1, 1)),
            dict(deductible=cad(-1)),
            dict(limits={Peril.FIRE: cad(0)}),
            dict(limits={Peril.FIRE: Money.of(100, "USD")}),
        ],
    )
    def test_invalid_policies_cannot_exist(self, kw):
        with pytest.raises(PolicyError):
            a_policy(**kw)


class TestPayout:
    MSG = {
        "type": "claims.claim_approved",
        "schema_version": 2,
        "claim_id": "C-1",
        "policy_id": "POL-1",
        "payable": {"amount_minor": 450000, "currency": "CAD"},
        "loss_type": "water_damage",
        "adjuster": "adj-1",
    }

    @pytest.mark.rule("R-21")
    def test_schedules_one_payout_per_claim_even_on_redelivery(self):
        svc = PayoutService()
        first = svc.on_message(dict(self.MSG))
        second = svc.on_message(dict(self.MSG))
        assert first is second
        assert len(svc.payouts) == 1
        assert first.amount == cad("4500.00")

    @pytest.mark.rule("R-21")
    def test_payout_records_who_and_what_it_pays(self):
        payout = PayoutService().on_message({**self.MSG, "payable": {"amount_minor": 1230, "currency": "USD"}})
        assert (payout.payout_id, payout.claim_id) == ("P-C-1", "C-1")
        assert payout.amount == Money.of("12.30", "USD")

    @pytest.mark.rule("R-21")
    def test_ignores_other_message_types(self):
        assert PayoutService().on_message({"type": "claims.something_else"}) is None

    @pytest.mark.rule("R-21")
    def test_refuses_unknown_schema_versions(self):
        with pytest.raises(UnsupportedMessage) as raised:
            PayoutService().on_message({**self.MSG, "schema_version": 3})
        assert str(raised.value) == "schema_version 3"

    @pytest.mark.rule("R-22")
    def test_payout_cannot_be_sent_twice_or_be_zero(self):
        p = Payout("P-1", "C-1", cad(1))
        assert p.send() == "PAY-P-1"
        with pytest.raises(PayoutError) as raised:
            p.send()
        assert str(raised.value) == "payout already sent"
        with pytest.raises(PayoutError) as raised:
            Payout("P-2", "C-2", cad(0))
        assert str(raised.value) == "a payout must be for a positive amount"
