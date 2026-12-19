"""Customer onboarding and operational readiness state (MVP 3.5).

Readiness is computed from the tenant's current persisted configuration after
the caller's active membership and named permission have been validated.
Completion is a persisted acknowledgement in ``organisation_onboarding`` and
never bypasses tenant isolation or the permission matrix. Every actual state
change writes one audit row in the same transaction.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .authz import (
    TenantAuthorizationError,
    authorize_organisation,
    permissions_for_role,
)
from .request_context import current_request_id

READ_PERMISSION = "organisation.read"
MANAGE_PERMISSION = "organisation.manage"

STEP_KEYS = (
    "organisation",
    "team",
    "service",
    "monitoring",
    "email",
    "integrations",
    "scheduled_reports",
)


class OnboardingNotReady(Exception):
    """The workspace has not completed every required readiness step."""


@dataclass(frozen=True)
class OnboardingFacts:
    organisation_name: str
    organisation_slug: str
    organisation_status: str
    active_members: int
    active_admins: int
    active_services: int
    active_monitoring_sources: int
    verified_email_providers: int
    enabled_integrations: int
    enabled_scheduled_reports: int
    platform_email_available: bool
    unusable_email_routing_policies: int = 0


@dataclass(frozen=True)
class OnboardingStepRecord:
    key: str
    required: bool
    status: str
    detail: str | None
    blocked_reason: str | None


@dataclass(frozen=True)
class OnboardingRecord:
    organisation_id: UUID
    organisation_name: str
    organisation_slug: str
    organisation_status: str
    role: str
    permissions: tuple[str, ...]
    steps: tuple[OnboardingStepRecord, ...]
    completed_at: datetime | None
    completed_by_member_id: UUID | None
    completed_by_name: str | None
    completion_stale: bool
    required_complete: int
    required_total: int
    recommended_complete: int
    recommended_total: int
    platform_email_available: bool

    @property
    def ready(self) -> bool:
        return self.required_complete == self.required_total


def _step(
    key: str,
    *,
    required: bool,
    status: str,
    detail: str | None = None,
    blocked_reason: str | None = None,
) -> OnboardingStepRecord:
    return OnboardingStepRecord(
        key=key,
        required=required,
        status=status,
        detail=detail,
        blocked_reason=blocked_reason,
    )


def evaluate_onboarding(facts: OnboardingFacts) -> tuple[OnboardingStepRecord, ...]:
    """Return readiness steps from persisted facts without side effects."""
    organisation_complete = (
        facts.organisation_status == "active"
        and bool(facts.organisation_name.strip())
        and bool(facts.organisation_slug.strip())
    )
    if organisation_complete:
        organisation_step = _step(
            "organisation",
            required=True,
            status="complete",
            detail="Organisation profile is configured and active.",
        )
    else:
        organisation_step = _step(
            "organisation",
            required=True,
            status="pending",
            detail="Confirm the workspace profile is active and named.",
        )

    if facts.active_members >= 1 and facts.active_admins >= 1:
        team_step = _step(
            "team",
            required=True,
            status="complete",
            detail=(
                f"{facts.active_members} active member(s) with an active owner or administrator."
            ),
        )
    elif facts.active_admins == 0:
        team_step = _step(
            "team",
            required=True,
            status="blocked",
            detail=f"{facts.active_members} active member(s).",
            blocked_reason="Assign an active owner or administrator.",
        )
    else:
        team_step = _step(
            "team",
            required=True,
            status="pending",
            detail="No active member is configured.",
        )

    if facts.active_services >= 1:
        service_step = _step(
            "service",
            required=True,
            status="complete",
            detail=f"{facts.active_services} active service(s) registered.",
        )
    else:
        service_step = _step(
            "service",
            required=True,
            status="pending",
            detail="No active service is registered.",
        )

    if facts.active_services == 0:
        monitoring_step = _step(
            "monitoring",
            required=True,
            status="blocked",
            detail=None,
            blocked_reason="Create an active service before adding monitoring.",
        )
    elif facts.active_monitoring_sources >= 1:
        monitoring_step = _step(
            "monitoring",
            required=True,
            status="complete",
            detail=(
                f"{facts.active_monitoring_sources} active monitoring source(s) "
                "linked to active services."
            ),
        )
    else:
        monitoring_step = _step(
            "monitoring",
            required=True,
            status="pending",
            detail="Add an active monitoring source to an active service.",
        )

    if facts.unusable_email_routing_policies >= 1:
        email_step = _step(
            "email",
            required=True,
            status="pending",
            detail=(
                f"{facts.unusable_email_routing_policies} enabled email routing policy(ies) "
                "cannot resolve to a verified provider or permitted platform delivery."
            ),
        )
    elif facts.platform_email_available:
        email_step = _step(
            "email",
            required=True,
            status="complete",
            detail="Platform-managed email delivery is configured.",
        )
    elif facts.verified_email_providers >= 1:
        email_step = _step(
            "email",
            required=True,
            status="complete",
            detail=f"{facts.verified_email_providers} verified email provider(s) configured.",
        )
    else:
        email_step = _step(
            "email",
            required=True,
            status="pending",
            detail="Verify an email provider or configure platform email delivery.",
        )

    integrations_step = (
        _step(
            "integrations",
            required=False,
            status="complete",
            detail=f"{facts.enabled_integrations} enabled integration(s).",
        )
        if facts.enabled_integrations >= 1
        else _step(
            "integrations",
            required=False,
            status="pending",
            detail="No enabled integration. Recommended, not required.",
        )
    )

    scheduled_step = (
        _step(
            "scheduled_reports",
            required=False,
            status="complete",
            detail=f"{facts.enabled_scheduled_reports} enabled scheduled report(s).",
        )
        if facts.enabled_scheduled_reports >= 1
        else _step(
            "scheduled_reports",
            required=False,
            status="pending",
            detail="No enabled scheduled report. Recommended, not required.",
        )
    )

    return (
        organisation_step,
        team_step,
        service_step,
        monitoring_step,
        email_step,
        integrations_step,
        scheduled_step,
    )


class OnboardingStore:
    """Tenant-scoped onboarding reads and completion acknowledgements."""

    def __init__(
        self,
        session_factory: sessionmaker[Session] | None = None,
        *,
        tenant_resolver: Any | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._tenant_resolver = tenant_resolver

    def _factory_for(self, account_id: UUID, organisation_id: UUID):
        if self._tenant_resolver is not None:
            return self._tenant_resolver.session_factory_for(account_id, organisation_id)
        return self._session_factory

    @staticmethod
    def _authorize(
        session: Session,
        *,
        account_id: UUID,
        organisation_id: UUID,
        permission: str,
    ):
        return authorize_organisation(
            session,
            account_id=account_id,
            organisation_id=organisation_id,
            permission=permission,
        )

    @staticmethod
    def _audit(
        session: Session,
        *,
        organisation_id: UUID,
        membership_id: UUID,
        action: str,
        details: dict[str, Any],
    ) -> None:
        session.execute(
            text(
                "INSERT INTO audit_events "
                "  (organisation_id, actor_member_id, action, entity_type, "
                "   entity_id, request_id, details) "
                "VALUES "
                "  (:organisation_id, :actor_member_id, :action, 'onboarding', "
                "   :entity_id, :request_id, CAST(:details AS jsonb))"
            ),
            {
                "organisation_id": str(organisation_id),
                "actor_member_id": str(membership_id),
                "action": action,
                "entity_id": str(organisation_id),
                "request_id": current_request_id() or uuid4().hex,
                "details": json.dumps(details, separators=(",", ":")),
            },
        )

    def _load(
        self,
        session: Session,
        *,
        organisation_id: UUID,
        role: str,
        platform_email_available: bool,
    ) -> OnboardingRecord:
        row = (
            session.execute(
                text(
                    "SELECT o.id, o.name, o.slug, o.status, "
                    "  (SELECT count(*) FROM organisation_members m "
                    "    WHERE m.organisation_id = o.id AND m.status = 'active') "
                    "    AS active_members, "
                    "  (SELECT count(*) FROM organisation_members m "
                    "    WHERE m.organisation_id = o.id AND m.status = 'active' "
                    "      AND m.role IN ('owner', 'admin')) AS active_admins, "
                    "  (SELECT count(*) FROM services s "
                    "    WHERE s.organisation_id = o.id AND s.status = 'active') "
                    "    AS active_services, "
                    "  (SELECT count(*) FROM monitoring_sources ms "
                    "    JOIN services s ON s.id = ms.service_id "
                    "      AND s.organisation_id = ms.organisation_id "
                    "    WHERE ms.organisation_id = o.id AND ms.status = 'active' "
                    "      AND s.status = 'active') AS active_monitoring_sources, "
                    "  (SELECT count(*) FROM email_providers p "
                    "    WHERE p.organisation_id = o.id AND p.status = 'verified') "
                    "    AS verified_email_providers, "
                    "  (SELECT count(*) FROM email_routing_policies r "
                    "    WHERE r.organisation_id = o.id AND r.enabled "
                    "      AND NOT EXISTS ("
                    "        SELECT 1 FROM email_providers p "
                    "        WHERE p.organisation_id = r.organisation_id "
                    "          AND p.id = r.primary_provider_id "
                    "          AND p.status = 'verified') "
                    "      AND NOT EXISTS ("
                    "        SELECT 1 FROM email_providers f "
                    "        WHERE f.organisation_id = r.organisation_id "
                    "          AND f.id = r.fallback_provider_id "
                    "          AND f.status = 'verified') "
                    "      AND NOT (r.fallback_policy = 'platform_if_available' "
                    "        AND :platform_email_available)) "
                    "    AS unusable_email_routing_policies, "
                    "  (SELECT count(*) FROM integrations i "
                    "    WHERE i.organisation_id = o.id AND i.status = 'enabled') "
                    "    AS enabled_integrations, "
                    "  (SELECT count(*) FROM scheduled_reports sr "
                    "    WHERE sr.organisation_id = o.id AND sr.enabled) "
                    "    AS enabled_scheduled_reports, "
                    "  ob.completed_at, ob.completed_by_member_id, "
                    "  m.display_name AS completed_by_name "
                    "FROM organisations o "
                    "LEFT JOIN organisation_onboarding ob "
                    "  ON ob.organisation_id = o.id "
                    "LEFT JOIN organisation_members m "
                    "  ON m.organisation_id = ob.organisation_id "
                    "  AND m.id = ob.completed_by_member_id "
                    "WHERE o.id = :organisation_id"
                ),
                {
                    "organisation_id": str(organisation_id),
                    "platform_email_available": platform_email_available,
                },
            )
            .mappings()
            .first()
        )
        if row is None:
            raise TenantAuthorizationError("organisation_not_found")

        facts = OnboardingFacts(
            organisation_name=row["name"],
            organisation_slug=row["slug"],
            organisation_status=row["status"],
            active_members=int(row["active_members"] or 0),
            active_admins=int(row["active_admins"] or 0),
            active_services=int(row["active_services"] or 0),
            active_monitoring_sources=int(row["active_monitoring_sources"] or 0),
            verified_email_providers=int(row["verified_email_providers"] or 0),
            enabled_integrations=int(row["enabled_integrations"] or 0),
            enabled_scheduled_reports=int(row["enabled_scheduled_reports"] or 0),
            platform_email_available=platform_email_available,
            unusable_email_routing_policies=int(
                row["unusable_email_routing_policies"] or 0
            ),
        )
        steps = evaluate_onboarding(facts)
        required_steps = tuple(step for step in steps if step.required)
        recommended_steps = tuple(step for step in steps if not step.required)
        required_complete = sum(step.status == "complete" for step in required_steps)
        completed_at = row["completed_at"]
        completion_stale = completed_at is not None and required_complete < len(required_steps)

        return OnboardingRecord(
            organisation_id=UUID(str(row["id"])),
            organisation_name=row["name"],
            organisation_slug=row["slug"],
            organisation_status=row["status"],
            role=role,
            permissions=tuple(sorted(permissions_for_role(role))),
            steps=steps,
            completed_at=completed_at,
            completed_by_member_id=row["completed_by_member_id"],
            completed_by_name=row["completed_by_name"],
            completion_stale=completion_stale,
            required_complete=required_complete,
            required_total=len(required_steps),
            recommended_complete=sum(
                step.status == "complete" for step in recommended_steps
            ),
            recommended_total=len(recommended_steps),
            platform_email_available=platform_email_available,
        )

    def get_onboarding(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        platform_email_available: bool = False,
    ) -> OnboardingRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=READ_PERMISSION,
            )
            return self._load(
                session,
                organisation_id=organisation_id,
                role=context.role,
                platform_email_available=platform_email_available,
            )

    def complete_onboarding(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        platform_email_available: bool = False,
    ) -> OnboardingRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=MANAGE_PERMISSION,
            )
            current = self._load(
                session,
                organisation_id=organisation_id,
                role=context.role,
                platform_email_available=platform_email_available,
            )
            if not current.ready:
                raise OnboardingNotReady("required_steps_incomplete")
            changed = (
                session.execute(
                    text(
                        "INSERT INTO organisation_onboarding "
                        "  (organisation_id, completed_at, completed_by_member_id) "
                        "VALUES (:organisation_id, now(), :member_id) "
                        "ON CONFLICT (organisation_id) DO UPDATE "
                        "SET completed_at = now(), "
                        "    completed_by_member_id = EXCLUDED.completed_by_member_id, "
                        "    updated_at = now() "
                        "WHERE organisation_onboarding.completed_at IS NULL "
                        "RETURNING organisation_id"
                    ),
                    {
                        "organisation_id": str(organisation_id),
                        "member_id": str(context.membership_id),
                    },
                ).first()
                is not None
            )
            if changed:
                self._audit(
                    session,
                    organisation_id=organisation_id,
                    membership_id=context.membership_id,
                    action="onboarding.completed",
                    details={
                        "required_complete": current.required_complete,
                        "required_total": current.required_total,
                        "recommended_complete": current.recommended_complete,
                        "recommended_total": current.recommended_total,
                    },
                )
            return self._load(
                session,
                organisation_id=organisation_id,
                role=context.role,
                platform_email_available=platform_email_available,
            )

    def reopen_onboarding(
        self,
        *,
        account_id: UUID,
        organisation_id: UUID,
        platform_email_available: bool = False,
    ) -> OnboardingRecord:
        with self._factory_for(account_id, organisation_id)() as session, session.begin():
            context = self._authorize(
                session,
                account_id=account_id,
                organisation_id=organisation_id,
                permission=MANAGE_PERMISSION,
            )
            current = self._load(
                session,
                organisation_id=organisation_id,
                role=context.role,
                platform_email_available=platform_email_available,
            )
            changed = (
                session.execute(
                    text(
                        "UPDATE organisation_onboarding "
                        "SET completed_at = NULL, "
                        "    completed_by_member_id = NULL, "
                        "    updated_at = now() "
                        "WHERE organisation_id = :organisation_id "
                        "  AND completed_at IS NOT NULL "
                        "RETURNING organisation_id"
                    ),
                    {"organisation_id": str(organisation_id)},
                ).first()
                is not None
            )
            if changed:
                self._audit(
                    session,
                    organisation_id=organisation_id,
                    membership_id=context.membership_id,
                    action="onboarding.reopened",
                    details={
                        "required_complete": current.required_complete,
                        "required_total": current.required_total,
                        "recommended_complete": current.recommended_complete,
                        "recommended_total": current.recommended_total,
                    },
                )
            return self._load(
                session,
                organisation_id=organisation_id,
                role=context.role,
                platform_email_available=platform_email_available,
            )
