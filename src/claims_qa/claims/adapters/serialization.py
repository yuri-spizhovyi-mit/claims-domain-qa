"""Claim <-> plain dict. Shared by both repositories so they store exactly the same state."""

from __future__ import annotations

from dataclasses import fields
from datetime import date
from enum import Enum
from typing import Any, get_type_hints

from claims_qa.claims import domain as d
from claims_qa.claims.domain import Claim, ClaimStatus, DomainEvent, LossType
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


# --- Domain events, for the outbox ------------------------------------------------------

EVENT_TYPES: dict[str, type[DomainEvent]] = {
    cls.__name__: cls
    for cls in (d.ClaimFiled, d.ReviewStarted, d.ClaimApproved, d.ClaimRejected, d.ClaimPaid, d.ClaimWithdrawn)
}


def _encode(value: Any) -> Any:
    if isinstance(value, Money):
        return _money(value)
    if isinstance(value, Enum):
        return value.value
    return value


def _decode(kind: Any, value: Any) -> Any:
    if kind is Money:
        return _unmoney(value)
    if issubclass(kind, Enum):  # every event field hint is a class; the round-trip test checks
        return kind(value)
    return value


def event_to_record(event: DomainEvent) -> dict[str, Any]:
    return {"type": type(event).__name__, "body": {f.name: _encode(getattr(event, f.name)) for f in fields(event)}}


def event_from_record(rec: dict[str, Any]) -> DomainEvent:
    cls = EVENT_TYPES[rec["type"]]
    hints = get_type_hints(cls)
    return cls(**{name: _decode(hints[name], value) for name, value in rec["body"].items()})
