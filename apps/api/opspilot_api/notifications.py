"""Notifications API (MVP 2C).

Session-backed routes following the incidents pattern: verified session +
CSRF on unsafe methods; recipients are always derived server-side from the
caller's active membership. The organisation id in the path is a selector
only and can never grant access to another tenant's notifications.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel

from .dependencies import RequiredPrincipalDep, SettingsDep, get_notifications_store, require_csrf
from .notifications_store import (
    NotificationPage,
    NotificationRecord,
    NotificationsStore,
    PreferenceRecord,
)

router = APIRouter(tags=["notifications"])


class NotificationResponse(BaseModel):
    id: str
    organisation_id: str
    recipient_member_id: str
    recipient_label: str | None
    category: str
    event_type: str
    title: str
    message: str
    incident_id: str | None
    incident_reference: str | None
    service_id: str | None
    service_identifier: str | None
    service_name: str | None
    read_at: str | None
    created_at: str


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_total: int
    limit: int
    offset: int


class PreferencesResponse(BaseModel):
    organisation_id: str
    member_id: str
    member_label: str | None
    incidents_enabled: bool
    assignments_enabled: bool
    health_enabled: bool
    updated_at: str


class PreferenceUpdate(BaseModel):
    incidents_enabled: bool | None = None
    assignments_enabled: bool | None = None
    health_enabled: bool | None = None


class MarkAllReadResponse(BaseModel):
    updated: int


def _notification_response(record: NotificationRecord) -> NotificationResponse:
    return NotificationResponse(
        id=str(record.id),
        organisation_id=str(record.organisation_id),
        recipient_member_id=str(record.recipient_member_id),
        recipient_label=record.recipient_label,
        category=record.category,
        event_type=record.event_type,
        title=record.title,
        message=record.message,
        incident_id=str(record.incident_id) if record.incident_id else None,
        incident_reference=record.incident_reference,
        service_id=str(record.service_id) if record.service_id else None,
        service_identifier=record.service_identifier,
        service_name=record.service_name,
        read_at=str(record.read_at) if record.read_at else None,
        created_at=str(record.created_at),
    )


def _preference_response(record: PreferenceRecord) -> PreferencesResponse:
    return PreferencesResponse(
        organisation_id=str(record.organisation_id),
        member_id=str(record.member_id),
        member_label=record.member_label,
        incidents_enabled=record.incidents_enabled,
        assignments_enabled=record.assignments_enabled,
        health_enabled=record.health_enabled,
        updated_at=str(record.updated_at),
    )


NotificationsStoreDep = Annotated[NotificationsStore, Depends(get_notifications_store)]


@router.get(
    "/organisations/{organisation_id}/notifications",
    response_model=NotificationListResponse,
)
def list_notifications(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: NotificationsStoreDep,
    unread_only: bool = False,
    category: Annotated[str | None, Query(max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationListResponse:
    response.headers["Cache-Control"] = "no-store"
    page: NotificationPage = store.list_notifications(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        unread_only=unread_only,
        category=category,
        limit=limit,
        offset=offset,
    )
    return NotificationListResponse(
        items=[_notification_response(r) for r in page.items],
        total=page.total,
        unread_total=page.unread_total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/organisations/{organisation_id}/notifications/{notification_id}/read",
    response_model=NotificationResponse,
)
def mark_notification_read(
    organisation_id: UUID,
    notification_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: NotificationsStoreDep,
) -> NotificationResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.mark_read(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        notification_id=notification_id,
    )
    return _notification_response(record)


@router.post(
    "/organisations/{organisation_id}/notifications/read-all",
    response_model=MarkAllReadResponse,
)
def mark_all_notifications_read(
    organisation_id: UUID,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: NotificationsStoreDep,
) -> MarkAllReadResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    updated = store.mark_all_read(
        account_id=principal.account_id,
        organisation_id=organisation_id,
    )
    return MarkAllReadResponse(updated=updated)


@router.get(
    "/organisations/{organisation_id}/notifications/preferences",
    response_model=PreferencesResponse,
)
def get_notification_preferences(
    organisation_id: UUID,
    response: Response,
    principal: RequiredPrincipalDep,
    store: NotificationsStoreDep,
) -> PreferencesResponse:
    response.headers["Cache-Control"] = "no-store"
    record = store.get_preferences(
        account_id=principal.account_id,
        organisation_id=organisation_id,
    )
    return _preference_response(record)


@router.put(
    "/organisations/{organisation_id}/notifications/preferences",
    response_model=PreferencesResponse,
)
def update_notification_preferences(
    organisation_id: UUID,
    payload: PreferenceUpdate,
    request: Request,
    response: Response,
    settings: SettingsDep,
    principal: RequiredPrincipalDep,
    store: NotificationsStoreDep,
) -> PreferencesResponse:
    require_csrf(request, principal, settings)
    response.headers["Cache-Control"] = "no-store"
    record = store.update_preferences(
        account_id=principal.account_id,
        organisation_id=organisation_id,
        incidents_enabled=payload.incidents_enabled,
        assignments_enabled=payload.assignments_enabled,
        health_enabled=payload.health_enabled,
    )
    return _preference_response(record)


__all__ = ["router"]
