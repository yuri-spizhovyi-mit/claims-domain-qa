"""Claim <-> plain dict. Shared by both repositories so they store exactly the same state."""

from __future__ import annotations

from datetime import date
from typing import Any

from claims_qa.claims.domain import Claim, ClaimStatus, LossType
from claims_qa.shared.money import Money


def _money(m: Money | None) -> dict[str, str] | None:
    return None if m is None else {"amount": str(m.amount), "currency": m.currency}


def _unmoney(d: dict[str, str] | None) -> Money | None:
    return None if d is None else Money.of(d["amount"], d["currency"])


def to_record(claim: Claim) -> dict[str, Any]:
    return {
        "claim_id": claim.claim_id,
        "policy_id": claim.policy_id,
        "loss_type": claim.loss_type.value,
        "incident_date": claim.incident_date.isoformat(),
        "reported_date": claim.reported_date.isoformat(),
        "claimed": _money(claim.claimed),
        "status": claim.status.value,
        "adjuster": claim.adjuster,
        "payable": _money(claim.payable),
        "rejection_reason": claim.rejection_reason,
        "payment_ref": claim.payment_ref,
    }


def from_record(rec: dict[str, Any], version: int) -> Claim:
    claimed = _unmoney(rec["claimed"])
    assert claimed is not None
    return Claim(
        claim_id=rec["claim_id"],
        policy_id=rec["policy_id"],
        loss_type=LossType(rec["loss_type"]),
        incident_date=date.fromisoformat(rec["incident_date"]),
        reported_date=date.fromisoformat(rec["reported_date"]),
        claimed=claimed,
        status=ClaimStatus(rec["status"]),
        adjuster=rec["adjuster"],
        payable=_unmoney(rec["payable"]),
        rejection_reason=rec["rejection_reason"],
        payment_ref=rec["payment_ref"],
        version=version,
    )
