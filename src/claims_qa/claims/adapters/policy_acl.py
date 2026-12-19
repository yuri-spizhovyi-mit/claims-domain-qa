"""Anti-corruption layer: translates the Policy context's model into claims' CoverageTerms.

The only place in the claims context allowed to import claims_qa.policy.
"""

from __future__ import annotations

from datetime import date

from claims_qa.claims.domain import CoverageTerms, LossType
from claims_qa.policy.domain import Peril, Policy

# Policy says "water"; claims says "water damage". The mapping lives here and nowhere else.
_PERIL_FOR = {
    LossType.FIRE: Peril.FIRE,
    LossType.WATER_DAMAGE: Peril.WATER,
    LossType.THEFT: Peril.THEFT,
    LossType.STORM: Peril.STORM,
}


class UnknownPolicy(LookupError):
    pass


class PolicyCoverageProvider:
    def __init__(self, policies: dict[str, Policy]) -> None:
        self._policies = policies

    def terms_for(self, policy_id: str, loss_type: LossType, incident_date: date) -> CoverageTerms:
        policy = self._policies.get(policy_id)
        if policy is None:
            raise UnknownPolicy(policy_id)
        return CoverageTerms(
            policy_id=policy.policy_id,
            in_force=policy.in_force_on(incident_date),
            limit=policy.limits.get(_PERIL_FOR[loss_type]),
            deductible=policy.deductible,
        )
