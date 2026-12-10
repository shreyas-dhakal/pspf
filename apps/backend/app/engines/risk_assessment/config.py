"""Organisation risk configuration: labelled 1-5 likelihood x impact matrix, thresholds, appetite, escalation rules.

Stored in `Organisation.settings["risk"]`. Defaults below are EDITABLE product defaults (a conventional 5x5 scale),
not an official or government-mandated scale. Every change bumps `version`; assessments record the version used.
"""
import hashlib
import json
import uuid

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import Organisation

ROLES = ["viewer", "analyst", "approver", "admin", "owner"]
HIGHEST = "$highest"  # sentinel: top rating on the configured scale


class Level(BaseModel):
    level: int = Field(ge=1, le=5)
    label: str = Field(min_length=1, max_length=64)
    definition: str = Field(min_length=1, max_length=500)


class Threshold(BaseModel):
    rating: str = Field(min_length=1, max_length=32)
    min_score: int = Field(ge=1, le=25)


class EscalationRule(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str
    enabled: bool = True
    # Supported conditions: kev_confirmed(bool), exposure_in(list[str]), criticality_min(1-5), lifecycle_min(1-5),
    # exploitation_min(1-5), severity_min(1-5), rating_min(str). Unknown facts never satisfy a condition.
    when: dict
    # Supported actions: min_rating(str|"$highest"), mandatory_treatment(bool), escalate(bool)
    then: dict

    @field_validator("when")
    @classmethod
    def _known_conditions(cls, v: dict) -> dict:
        allowed = {"kev_confirmed", "exposure_in", "criticality_min", "lifecycle_min", "exploitation_min",
                   "severity_min", "rating_min"}
        extra = set(v) - allowed
        if extra:
            raise ValueError(f"Unsupported conditions: {sorted(extra)}")
        if not v:
            raise ValueError("A rule needs at least one condition")
        return v

    @field_validator("then")
    @classmethod
    def _known_actions(cls, v: dict) -> dict:
        extra = set(v) - {"min_rating", "mandatory_treatment", "escalate"}
        if extra:
            raise ValueError(f"Unsupported actions: {sorted(extra)}")
        return v


def _default_likelihood() -> list[Level]:
    d = [("Rare", "Not expected to occur in the foreseeable future given current evidence."),
         ("Unlikely", "Could occur but there is no current indication of exploitation or targeting."),
         ("Possible", "Could occur; weakness exists and exploitation conditions are plausible."),
         ("Likely", "Expected to occur; weakness is exposed and exploitation is publicly feasible."),
         ("Almost certain", "Exploitation is occurring or highly probable (e.g. known-exploited, exposed).")]
    return [Level(level=i + 1, label=a, definition=b) for i, (a, b) in enumerate(d)]


def _default_impact() -> list[Level]:
    d = [("Insignificant", "Negligible effect on organisational outcomes, data or services."),
         ("Minor", "Limited, easily recovered disruption or exposure of low-sensitivity data."),
         ("Moderate", "Noticeable disruption to a business process or exposure of sensitive data."),
         ("Major", "Serious disruption to important processes or significant data compromise."),
         ("Severe", "Critical process failure or compromise of highly sensitive data; widespread effect.")]
    return [Level(level=i + 1, label=a, definition=b) for i, (a, b) in enumerate(d)]


class RiskConfig(BaseModel):
    version: int = 1
    likelihood_levels: list[Level] = Field(default_factory=_default_likelihood)
    impact_levels: list[Level] = Field(default_factory=_default_impact)
    thresholds: list[Threshold] = Field(default_factory=lambda: [
        Threshold(rating="low", min_score=1), Threshold(rating="medium", min_score=5),
        Threshold(rating="high", min_score=10), Threshold(rating="extreme", min_score=17)])
    appetite_max_acceptable_rating: str = "medium"  # ratings above this exceed appetite
    mandatory_treatment_min_rating: str = "high"
    escalation_rules: list[EscalationRule] = Field(default_factory=lambda: [EscalationRule(
        id="kev-exposed-critical", name="Confirmed known-exploited vulnerability on an exposed critical system",
        when={"kev_confirmed": True, "exposure_in": ["public"], "criticality_min": 4},
        then={"min_rating": HIGHEST, "mandatory_treatment": True, "escalate": True})])
    critical_process_ids: list[str] = Field(default_factory=list)
    # Minimum role allowed to approve acceptance of a risk at each rating.
    acceptance_authority: dict[str, str] = Field(default_factory=lambda: {
        "low": "approver", "medium": "approver", "high": "admin", "extreme": "owner"})
    # Reduction (in likelihood levels) allowed ONLY for controls whose effectiveness is evidenced.
    control_effect: dict[str, int] = Field(default_factory=lambda: {"effective": 2, "partial": 1})
    control_max_total_reduction: int = 2
    lifecycle_only_likelihood: int = Field(default=2, ge=1, le=5)
    sensitivity_scale: dict[str, int] = Field(default_factory=lambda: {
        "public": 1, "unclassified": 1, "low": 2, "internal": 2, "official": 2, "medium": 3, "sensitive": 4,
        "high": 4, "protected": 4, "critical": 5, "secret": 5, "top_secret": 5})
    stale_evidence_days: int = Field(default=180, ge=1)

    @model_validator(mode="after")
    def _check(self):
        for lv in (self.likelihood_levels, self.impact_levels):
            if sorted(x.level for x in lv) != [1, 2, 3, 4, 5]:
                raise ValueError("Likelihood and impact scales must define each level 1-5 exactly once")
        ts = sorted(self.thresholds, key=lambda t: t.min_score)
        if not ts or ts[0].min_score != 1:
            raise ValueError("Lowest threshold must start at score 1")
        if len({t.min_score for t in ts}) != len(ts) or len({t.rating for t in ts}) != len(ts):
            raise ValueError("Thresholds must have unique ratings and unique min_score")
        names = [t.rating for t in ts]
        for r in (self.appetite_max_acceptable_rating, self.mandatory_treatment_min_rating):
            if r not in names:
                raise ValueError(f"Rating '{r}' is not on the configured scale {names}")
        for r, role in self.acceptance_authority.items():
            if r not in names or role not in ROLES:
                raise ValueError("acceptance_authority must map configured ratings to valid roles")
        for rule in self.escalation_rules:
            mr = rule.then.get("min_rating")
            if mr and mr != HIGHEST and mr not in names:
                raise ValueError(f"Escalation rule '{rule.id}' references unknown rating '{mr}'")
        return self

    def ordered_ratings(self) -> list[str]:
        return [t.rating for t in sorted(self.thresholds, key=lambda t: t.min_score)]

    def rating_for(self, score: int) -> str:
        out = self.ordered_ratings()[0]
        for t in sorted(self.thresholds, key=lambda t: t.min_score):
            if score >= t.min_score:
                out = t.rating
        return out

    def rating_index(self, rating: str | None) -> int:
        order = self.ordered_ratings()
        return order.index(rating) if rating in order else -1

    def version_label(self) -> str:
        h = hashlib.sha256(json.dumps(self.model_dump(exclude={"version"}), sort_keys=True).encode()).hexdigest()[:8]
        return f"v{self.version}-{h}"


def load_config(db: Session, organisation_id: uuid.UUID) -> RiskConfig:
    org = db.get(Organisation, organisation_id)
    raw = (org.settings or {}).get("risk") if org else None
    return RiskConfig.model_validate(raw) if raw else RiskConfig()


def save_config(db: Session, organisation_id: uuid.UUID, new: RiskConfig) -> RiskConfig:
    """Persist with version bump (caller commits and writes the AuditEvent)."""
    org = db.get(Organisation, organisation_id)
    current = load_config(db, organisation_id)
    new.version = current.version + 1
    s = dict(org.settings or {})
    s["risk"] = new.model_dump(mode="json")
    org.settings = s
    flag_modified(org, "settings")
    return new
