from dataclasses import replace
from datetime import date

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from claims_qa.bootstrap import build
from claims_qa.claims.domain import ClaimStatus, LossType
from claims_qa.policy.domain import Peril, Policy
from claims_qa.shared.money import Money

scenarios("claim_settlement.feature")


@pytest.fixture
def ctx():
    return {"app": build("sqlite")}


@given(parsers.parse('policy "{pid}" runs from {start} to {end}'))
def policy(ctx, pid, start, end):
    ctx["policy"] = Policy(pid, "Holder", date.fromisoformat(start), date.fromisoformat(end), Money.zero())
    ctx["app"].policies[pid] = ctx["policy"]


@given(parsers.parse('it covers "{peril}" up to {limit} {cur} with a deductible of {ded} {cur2}'))
def covers(ctx, peril, limit, cur, ded, cur2):
    # A policy can't be edited (F-13): build the covered version, which is validated again
    policy = ctx["policy"]
    ctx["policy"] = replace(policy, limits={**policy.limits, Peril(peril): Money.of(limit, cur)},
                            deductible=Money.of(ded, cur2))
    ctx["app"].policies[policy.policy_id] = ctx["policy"]


@given(parsers.parse("the policy was cancelled on {day}"))
def cancelled(ctx, day):
    ctx["policy"].cancel(date.fromisoformat(day))


@when(parsers.parse('the holder files a "{loss}" claim for {amount} {cur} on {day}'))
def file_claim(ctx, loss, amount, cur, day):
    d = date.fromisoformat(day)
    ctx["app"].claims.file_claim("C-1", ctx["policy"].policy_id, LossType(loss), d, d, Money.of(amount, cur))


@when("an adjuster assesses it")
def assess(ctx):
    ctx["app"].claims.start_review("C-1", "adj-1")
    ctx["claim"] = ctx["app"].claims.assess("C-1")


@then(parsers.parse("the claim is approved for {amount} {cur}"))
def approved(ctx, amount, cur):
    assert ctx["claim"].status is ClaimStatus.APPROVED
    assert ctx["claim"].payable == Money.of(amount, cur)


@then(parsers.parse('the claim is rejected because "{reason}"'))
def rejected(ctx, reason):
    assert ctx["claim"].status is ClaimStatus.REJECTED
    assert ctx["claim"].rejection_reason == reason


@then(parsers.parse("payout schedules {amount} {cur}"))
def payout_scheduled(ctx, amount, cur):
    assert ctx["app"].payouts.payouts["C-1"].amount == Money.of(amount, cur)


@then("no payout is scheduled")
def no_payout(ctx):
    assert ctx["app"].payouts.payouts == {}
