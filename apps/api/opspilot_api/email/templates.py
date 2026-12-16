"""Safe email template rendering and built-in defaults (MVP 3.3).

Templates use ``{{ variable }}`` placeholders. Substitution is a single pass
(inserted values are never re-expanded), HTML output is escaped by default
and URL-typed variables are restricted to http(s). Unknown placeholders render
as empty strings so previews are deterministic.
"""

from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .provider import EmailMessageCategory

PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")
URL_VARIABLES = frozenset(
    {"action_url", "logo_url", "support_url", "incident_url", "report_url"}
)
BRANDING_DEFAULTS: dict[str, Any] = {
    "brand_name": None,
    "primary_color": "#1f4e79",
    "logo_url": None,
    "support_email": None,
}


class TemplateValidationError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


def _safe_url(value: str) -> str:
    candidate = value.strip()
    if not candidate:
        return ""
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if any(ch in candidate for ch in "\r\n\t"):
        return ""
    return candidate


def substitute(template: str, variables: dict[str, Any], *, html_escape: bool = False) -> str:
    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        raw = variables.get(name, "")
        if raw is None:
            raw = ""
        value = str(raw)
        if name in URL_VARIABLES:
            value = _safe_url(value)
        if html_escape:
            return _html.escape(value, quote=True)
        return value

    return PLACEHOLDER_RE.sub(_replace, template)


def validate_template(subject: str, html_body: str, text_body: str) -> None:
    if not isinstance(subject, str) or not subject.strip() or len(subject.strip()) > 200:
        raise TemplateValidationError("invalid_subject_template")
    if "\r" in subject or "\n" in subject:
        raise TemplateValidationError("invalid_subject_template")
    if not isinstance(html_body, str) or not 1 <= len(html_body) <= 50000:
        raise TemplateValidationError("invalid_html_template")
    if not isinstance(text_body, str) or not 1 <= len(text_body) <= 20000:
        raise TemplateValidationError("invalid_text_template")



def _coerce_branding(branding: dict[str, Any] | None) -> dict[str, Any]:
    values = dict(BRANDING_DEFAULTS)
    if branding:
        for key in values:
            if branding.get(key) is not None:
                values[key] = branding[key]
    color = str(values.get("primary_color") or "#1f4e79")
    if not re.match(r"^#[0-9A-Fa-f]{6}$", color):
        color = "#1f4e79"
    values["primary_color"] = color
    logo = values.get("logo_url")
    values["logo_url"] = _safe_url(str(logo)) if logo else None
    return values


def _wrap_html(content: str, *, brand_name: str, primary_color: str, logo_url: str | None,
               support_email: str | None) -> str:
    stripped = content.lstrip().lower()
    if stripped.startswith(("<!doctype", "<html")):
        return content
    logo = (
        f'<img src="{_html.escape(logo_url, quote=True)}" alt="" '
        'style="max-height:40px;display:block;margin-bottom:12px;">'
        if logo_url
        else ""
    )
    footer = (
        f'<p style="color:#6b7280;font-size:12px;margin-top:24px;">'
        f"Questions? Contact {_html.escape(support_email, quote=True)}</p>"
        if support_email
        else ""
    )
    safe_brand = _html.escape(brand_name, quote=True)
    return (
        "<!doctype html><html><body style=\"font-family:Arial,sans-serif;"
        "background:#f3f4f6;margin:0;padding:24px;\">"
        '<div style="max-width:600px;margin:0 auto;background:#ffffff;'
        'border-radius:8px;overflow:hidden;border-top:4px solid '
        f'{primary_color};">'
        f'<div style="padding:20px 24px;border-bottom:1px solid #e5e7eb;">{logo}'
        f'<span style="font-size:16px;font-weight:bold;color:{primary_color};">'
        f"{safe_brand}</span></div>"
        '<div style="padding:24px;color:#111827;font-size:14px;line-height:1.5;">'
        f"{content}</div>"
        f'<div style="padding:16px 24px;background:#f9fafb;">{footer}</div>'
        "</div></body></html>"
    )


def render_email(
    *,
    subject_template: str,
    html_template: str,
    text_template: str,
    variables: dict[str, Any],
    branding: dict[str, Any] | None = None,
) -> RenderedEmail:
    brand = _coerce_branding(branding)
    merged: dict[str, Any] = dict(variables)
    brand_name = str(
        brand.get("brand_name") or merged.get("organisation_name") or "UTS OpsPilot"
    )
    merged.setdefault("brand_name", brand_name)
    merged.setdefault("organisation_name", brand_name)
    merged.setdefault("primary_color", brand["primary_color"])
    if brand.get("logo_url"):
        merged.setdefault("logo_url", brand["logo_url"])
    if brand.get("support_email"):
        merged.setdefault("support_email", brand["support_email"])
    merged.setdefault("year", datetime.now(UTC).year)

    subject = substitute(subject_template, merged).strip()
    if not subject or len(subject) > 200 or "\r" in subject or "\n" in subject:
        raise TemplateValidationError("rendered_subject_invalid")
    html_content = substitute(html_template, merged, html_escape=True)
    text_body = substitute(text_template, merged).strip()
    if not html_content.strip() or not text_body:
        raise TemplateValidationError("rendered_body_empty")
    html_body = _wrap_html(
        html_content,
        brand_name=brand_name,
        primary_color=str(brand["primary_color"]),
        logo_url=brand.get("logo_url"),
        support_email=brand.get("support_email"),
    )
    if len(html_body) > 50000:
        raise TemplateValidationError("rendered_html_too_large")
    if len(text_body) > 20000:
        raise TemplateValidationError("rendered_text_too_large")
    return RenderedEmail(subject=subject, html_body=html_body, text_body=text_body)


def sample_variables(
    category: str, *, organisation_name: str = "Acme Operations"
) -> dict[str, Any]:
    return {
        "recipient_name": "Alex Example",
        "recipient_email": "alex@example.com",
        "organisation_name": organisation_name,
        "brand_name": organisation_name,
        "role": "member",
        "invited_by": "Morgan Owner",
        "event_type": "incident_created",
        "title": "Example notification",
        "message": "This is a preview of the email body.",
        "incident_reference": "INC-1001",
        "incident_severity": "high",
        "service_name": "Payments API",
        "service_identifier": "payments-api",
        "action_url": "https://app.example.com/",
        "support_email": "support@example.com",
        "primary_color": "#1f4e79",
        "logo_url": "https://app.example.com/logo.png",
        "category": category,
        "year": datetime.now(UTC).year,
    }


def _default(
    category: EmailMessageCategory,
    subject: str,
    heading: str,
    paragraph: str,
) -> dict[str, str]:
    html = (
        f"<h2 style=\"margin-top:0;\">{heading}</h2>"
        "<p>Hello {{ recipient_name }},</p>"
        f"<p>{paragraph}</p>"
        "<p style=\"color:#6b7280;\">Organisation: {{ organisation_name }}</p>"
    )
    text = (
        f"{heading}\n\nHello {{{{ recipient_name }}}},\n\n"
        f"{paragraph}\n\nOrganisation: {{{{ organisation_name }}}}\n"
    )
    return {"subject": subject, "html": html, "text": text}


DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    EmailMessageCategory.ACCOUNT_VERIFICATION.value: _default(
        EmailMessageCategory.ACCOUNT_VERIFICATION,
        "Verify your {{ organisation_name }} account",
        "Verify your account",
        'Use this link to verify your account: <a href="{{ action_url }}">Verify</a>',
    ),
    EmailMessageCategory.INVITATION.value: _default(
        EmailMessageCategory.INVITATION,
        "You have been invited to {{ organisation_name }}",
        "You're invited",
        '{{ invited_by }} invited you to join {{ organisation_name }} as {{ role }}. '
        '<a href="{{ action_url }}">Open OpsPilot</a>',
    ),
    EmailMessageCategory.PASSWORD_RESET.value: _default(
        EmailMessageCategory.PASSWORD_RESET,
        "Reset your {{ organisation_name }} password",
        "Password reset",
        "A password reset was requested. If this was not you, ignore this email.",
    ),
    EmailMessageCategory.LOGIN_SECURITY.value: _default(
        EmailMessageCategory.LOGIN_SECURITY,
        "Security notice for your {{ organisation_name }} account",
        "Login security notice",
        "We detected a security-relevant event on your account: {{ event_type }}.",
    ),
    EmailMessageCategory.INCIDENT_CREATED.value: _default(
        EmailMessageCategory.INCIDENT_CREATED,
        "[{{ organisation_name }}] New incident {{ incident_reference }}",
        "New incident",
        "Incident {{ incident_reference }} ({{ incident_severity }}) was created on "
        "{{ service_name }}: {{ title }}",
    ),
    EmailMessageCategory.INCIDENT_ESCALATION.value: _default(
        EmailMessageCategory.INCIDENT_ESCALATION,
        "[{{ organisation_name }}] Escalation: {{ incident_reference }}",
        "Incident escalated",
        "Incident {{ incident_reference }} on {{ service_name }} escalated to "
        "{{ incident_severity }}: {{ title }}",
    ),
    EmailMessageCategory.INCIDENT_ASSIGNED.value: _default(
        EmailMessageCategory.INCIDENT_ASSIGNED,
        "[{{ organisation_name }}] Incident {{ incident_reference }} assigned to you",
        "Incident assigned",
        "You have been assigned incident {{ incident_reference }}: {{ title }} "
        '(<a href="{{ action_url }}">view incident</a>)',
    ),
    EmailMessageCategory.INCIDENT_STATUS_CHANGE.value: _default(
        EmailMessageCategory.INCIDENT_STATUS_CHANGE,
        "[{{ organisation_name }}] Incident {{ incident_reference }} update",
        "Incident update",
        "Incident {{ incident_reference }} changed status: {{ title }}. {{ message }}",
    ),
    EmailMessageCategory.SERVICE_HEALTH_ALERT.value: _default(
        EmailMessageCategory.SERVICE_HEALTH_ALERT,
        "[{{ organisation_name }}] Service health alert: {{ service_name }}",
        "Service health alert",
        "Service {{ service_name }} ({{ service_identifier }}) changed health: {{ message }}",
    ),
    EmailMessageCategory.SCHEDULED_REPORT.value: _default(
        EmailMessageCategory.SCHEDULED_REPORT,
        "[{{ organisation_name }}] Scheduled report: {{ title }}",
        "Scheduled report",
        "Your scheduled report {{ title }} is ready. {{ message }}",
    ),
    EmailMessageCategory.ADMIN_NOTIFICATION.value: _default(
        EmailMessageCategory.ADMIN_NOTIFICATION,
        "[{{ organisation_name }}] {{ title }}",
        "Notification",
        "{{ message }}",
    ),
}


def default_template(category: str) -> dict[str, str]:
    try:
        return dict(DEFAULT_TEMPLATES[category])
    except KeyError:
        raise TemplateValidationError("invalid_category") from None


__all__ = [
    "BRANDING_DEFAULTS",
    "DEFAULT_TEMPLATES",
    "PLACEHOLDER_RE",
    "RenderedEmail",
    "TemplateValidationError",
    "URL_VARIABLES",
    "default_template",
    "render_email",
    "sample_variables",
    "substitute",
    "validate_template",
]
