"""Policy aggregate. Owned by underwriting; the claims context only reads it through an ACL."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from types import MappingProxyType

from claims_qa.shared.money import Money


class Peril(str, Enum):
    FIRE = "fire"
    WATER = "water"
    THEFT = "theft"
    STORM = "storm"


class PolicyStatus(str, Enum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Policy:
    """Valid for its whole life, not only when built (finding F-13): fields can't be reassigned,
    limits are a read-only copy of what was passed in, and `cancel` is the one change allowed.
    To change anything else, build a new policy (`dataclasses.replace`), which is checked again."""

    policy_id: str
    holder: str
    starts_on: date
    ends_on: date
    deductible: Money
    limits: Mapping[Peril, Money] = field(default_factory=dict)
    status: PolicyStatus = PolicyStatus.ACTIVE
    cancelled_on: date | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "limits", MappingProxyType(dict(self.limits)))
        if self.ends_on <= self.starts_on:
            raise PolicyError("policy must end after it starts")
        if (self.status is PolicyStatus.CANCELLED) != (self.cancelled_on is not None):
            raise PolicyError("a policy has a cancellation date exactly when it is cancelled")
        if self.deductible.is_negative:
            raise PolicyError("deductible cannot be negative")
        for peril, limit in self.limits.items():
            if limit.currency != self.deductible.currency:
                raise PolicyError(f"limit for {peril.value} is in another currency")
            if not limit > Money.zero(limit.currency):
                raise PolicyError(f"limit for {peril.value} must be positive")

    def in_force_on(self, day: date) -> bool:
        if not (self.starts_on <= day < self.ends_on):
            return False
        if self.cancelled_on is not None:  # set exactly when cancelled (checked in __post_init__)
            return day < self.cancelled_on
        return True

    def cancel(self, on: date) -> None:
        if self.status is PolicyStatus.CANCELLED:
            raise PolicyError("policy already cancelled")
        if not (self.starts_on <= on <= self.ends_on):
            raise PolicyError("cancellation date outside policy period")
        object.__setattr__(self, "status", PolicyStatus.CANCELLED)
        object.__setattr__(self, "cancelled_on", on)
