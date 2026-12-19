"""Email provider adapter unit tests (MVP 3.3, no database/network)."""

from __future__ import annotations

import json
import smtplib
from datetime import UTC, datetime

import pytest
from opspilot_api.email.adapters import (
    BrevoAdapter,
    HttpResponse,
    MailgunAdapter,
    PlatformAdapter,
    ResendAdapter,
    SendGridAdapter,
    SesAdapter,
    SmtpAdapter,
    adapter_for,
    email_address_valid,
    sigv4_headers,
    validate_provider_config,
)
from opspilot_api.email.adapters_brevo import BrevoAdapter as PublicBrevoAdapter
from opspilot_api.email.adapters_resend import ResendAdapter as PublicResendAdapter
from opspilot_api.email.provider import (
    EmailConfigError,
    OutboundEmail,
    SmtpAuthMode,
)


def _message() -> OutboundEmail:
    return OutboundEmail(
        recipient_email="alex@example.com",
        recipient_name="Alex",
        sender_name="Acme Ops",
        sender_address="ops@example.com",
        reply_to_address="support@example.com",
        subject="Test subject",
        html_body="<p>Hello</p>",
        text_body="Hello",
    )


class FakeSmtpClient:
    def __init__(self, *, send_error: Exception | None = None, verify_error=None) -> None:
        self.send_error = send_error
        self.verify_error = verify_error
        self.calls: list[object] = []
        self.sent: list[object] = []

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, context=None):
        self.calls.append(("starttls", context is not None))

    def login(self, username, password):
        self.calls.append(("login", username, password))

    def auth(self, mechanism, authobject, initial_response_ok=True):
        self.calls.append(("auth", mechanism, authobject(None), initial_response_ok))

    def send_message(self, message):
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(message)

    def noop(self):
        if self.verify_error is not None:
            raise self.verify_error
        self.calls.append("noop")

    def quit(self):
        self.calls.append("quit")


# --------------------------------------------------------------------- SMTP
def test_smtp_send_success_uses_starttls_and_login() -> None:
    fake = FakeSmtpClient()
    adapter = SmtpAdapter(lambda config: fake)
    config = {
        "host": "mail.example.com",
        "port": 587,
        "auth_mode": SmtpAuthMode.LOGIN.value,
        "starttls_required": True,
    }
    result = adapter.send(_message(), config, {"username": "user", "password": "pass"})
    assert result.delivered is True
    assert result.provider_message_id
    assert fake.sent and fake.sent[0]["Subject"] == "Test subject"
    assert ("login", "user", "pass") in fake.calls
    assert ("starttls", True) in fake.calls


def test_smtp_auth_failure_is_permanent() -> None:
    fake = FakeSmtpClient(send_error=smtplib.SMTPAuthenticationError(535, b"bad auth"))
    adapter = SmtpAdapter(lambda config: fake)
    result = adapter.send(
        _message(), {"host": "mail.example.com", "port": 587}, {"username": "u", "password": "p"}
    )
    assert result.delivered is False
    assert result.permanent is True
    assert result.error_code == "authentication_failed"


def test_smtp_temporary_error_is_retryable() -> None:
    fake = FakeSmtpClient(send_error=smtplib.SMTPServerDisconnected("421 try later"))
    adapter = SmtpAdapter(lambda config: fake)
    result = adapter.send(
        _message(), {"host": "mail.example.com", "port": 587}, {"username": "u", "password": "p"}
    )
    assert result.delivered is False
    assert result.permanent is False


def test_smtp_oauthbearer_and_verify() -> None:
    fake = FakeSmtpClient()
    adapter = SmtpAdapter(lambda config: fake)
    config = {"host": "mail.example.com", "port": 465, "auth_mode": "oauth_bearer"}
    result = adapter.send(_message(), config, {"username": "u", "access_token": "tok"})
    assert result.delivered is True
    auth_call = [c for c in fake.calls if isinstance(c, tuple) and c[0] == "auth"][0]
    assert auth_call[1] == "OAUTHBEARER"
    assert "Bearer tok" in auth_call[2]
    verification = adapter.verify(config, {"username": "u", "access_token": "tok"})
    assert verification.ok is True


def test_smtp_header_injection_rejected() -> None:
    fake = FakeSmtpClient()
    adapter = SmtpAdapter(lambda config: fake)
    bad = OutboundEmail(
        recipient_email="alex@example.com",
        recipient_name=None,
        sender_name="Acme",
        sender_address="ops@example.com",
        reply_to_address=None,
        subject="Hello\r\nBcc: attacker@example.com",
        html_body="<p>x</p>",
        text_body="x",
    )
    result = adapter.send(bad, {"host": "mail.example.com"}, {})
    assert result.delivered is False
    assert result.permanent is True
    assert fake.sent == []


# --------------------------------------------------------------------- HTTP
def test_sendgrid_send_success_and_payload() -> None:
    captured = {}

    def transport(method, url, headers, body, timeout):
        captured.update(method=method, url=url, headers=headers, body=body, timeout=timeout)
        return HttpResponse(202, {"x-message-id": "sg-123"}, b"")

    result = SendGridAdapter(transport).send(_message(), {}, {"api_key": "SG.test"})
    assert result.delivered is True
    assert result.provider_message_id == "sg-123"
    payload = json.loads(captured["body"])
    assert payload["personalizations"][0]["to"][0]["email"] == "alex@example.com"
    assert payload["content"][1]["type"] == "text/html"
    assert captured["headers"]["Authorization"] == "Bearer SG.test"


def test_sendgrid_rate_limit_uses_retry_after() -> None:
    def transport(method, url, headers, body, timeout):
        return HttpResponse(429, {"retry-after": "120"}, b"")

    result = SendGridAdapter(transport).send(_message(), {}, {"api_key": "SG.test"})
    assert result.delivered is False
    assert result.permanent is False
    assert result.retry_after_seconds == 120


def test_sendgrid_auth_failure_permanent() -> None:
    def transport(method, url, headers, body, timeout):
        return HttpResponse(401, {}, b"")

    result = SendGridAdapter(transport).send(_message(), {}, {"api_key": "bad"})
    assert result.delivered is False
    assert result.permanent is True
    assert result.error_code == "authentication_failed"


def test_mailgun_send_and_verify() -> None:
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, headers, body))
        if method == "POST":
            return HttpResponse(200, {}, b'{"id": "<abc@example.com>"}')
        return HttpResponse(200, {}, b'{"domain": "mg.example.com"}')

    adapter = MailgunAdapter(transport)
    config = {"domain": "mg.example.com"}
    result = adapter.send(_message(), config, {"api_key": "key-test"})
    assert result.delivered is True
    assert result.provider_message_id == "<abc@example.com>"
    assert b"subject=Test%20subject" in calls[0][3]
    assert calls[0][2]["Authorization"].startswith("Basic ")
    assert adapter.verify(config, {"api_key": "key-test"}).ok is True


def test_ses_sigv4_is_deterministic_and_send_classifies_errors() -> None:
    fixed = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    first = sigv4_headers(
        method="POST",
        url="https://email.eu-west-1.amazonaws.com/v2/email/outbound-emails",
        region="eu-west-1",
        service="ses",
        headers={"Content-Type": "application/json"},
        body=b"{}",
        access_key_id="AKID",
        secret_access_key="secret",
        now=fixed,
    )
    second = sigv4_headers(
        method="POST",
        url="https://email.eu-west-1.amazonaws.com/v2/email/outbound-emails",
        region="eu-west-1",
        service="ses",
        headers={"Content-Type": "application/json"},
        body=b"{}",
        access_key_id="AKID",
        secret_access_key="secret",
        now=fixed,
    )
    assert first["Authorization"] == second["Authorization"]
    assert first["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKID/20260102/")
    assert "SignedHeaders=" in first["Authorization"]

    def ok_transport(method, url, headers, body, timeout):
        assert "Authorization" in headers
        return HttpResponse(200, {}, b'{"MessageId": "ses-1"}')

    creds = {"access_key_id": "AKID", "secret_access_key": "secret"}
    result = SesAdapter(ok_transport).send(_message(), {"region": "eu-west-1"}, creds)
    assert result.delivered is True
    assert result.provider_message_id == "ses-1"

    def rejected_transport(method, url, headers, body, timeout):
        return HttpResponse(400, {}, b'{"__type": "MessageRejected"}')

    rejected = SesAdapter(rejected_transport).send(_message(), {"region": "eu-west-1"}, creds)
    assert rejected.delivered is False
    assert rejected.permanent is True
    assert rejected.error_code == "invalid_sender"

    def throttled_transport(method, url, headers, body, timeout):
        return HttpResponse(400, {}, b'{"__type": "ThrottlingException"}')

    throttled = SesAdapter(throttled_transport).send(_message(), {"region": "eu-west-1"}, creds)
    assert throttled.delivered is False
    assert throttled.permanent is False
    assert throttled.error_code == "throttled"


def test_platform_adapter_delegates() -> None:
    def transport(method, url, headers, body, timeout):
        return HttpResponse(202, {}, b"")

    platform = PlatformAdapter(SendGridAdapter(transport))
    result = platform.send(_message(), {}, {"api_key": "SG.x"})
    assert result.delivered is True


# --------------------------------------------------------------- validation
def test_validation_smtp_and_consumer_limits() -> None:
    config, creds = validate_provider_config(
        "smtp",
        {"host": "mail.example.com", "port": 587, "rate_limit_per_minute": 60},
        {"username": "u", "password": "p"},
        "ops@example.com",
    )
    assert config["port"] == 587 and config["auth_mode"] == "login"
    assert creds == {"username": "u", "password": "p"}

    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config(
            "smtp",
            {"host": "smtp.gmail.com", "port": 587},
            {"username": "u", "password": "p"},
            "ops@example.com",
        )
    assert exc.value.code == "consumer_smtp_limits_not_acknowledged"

    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config(
            "smtp",
            {
                "host": "smtp.gmail.com",
                "port": 587,
                "allow_consumer_smtp": True,
                "auth_mode": "none",
            },
            {},
            "ops@example.com",
        )
    assert exc.value.code == "consumer_smtp_requires_authentication"


def test_validation_sender_and_provider_specific_fields() -> None:
    assert email_address_valid("ops@example.com")
    assert not email_address_valid("not-an-email")
    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config("sendgrid", {}, {"api_key": "SG.x"}, "bad-address")
    assert exc.value.code == "invalid_sender_address"
    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config("sendgrid", {}, {}, "ops@example.com")
    assert exc.value.code == "missing_api_key"
    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config("mailgun", {}, {"api_key": "k"}, "ops@example.com")
    assert exc.value.code == "invalid_mailgun_domain"
    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config("ses", {"region": "eu-west-1"}, {}, "ops@example.com")
    assert exc.value.code == "missing_credentials"
    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config("platform", {}, {}, "ops@example.com")
    assert exc.value.code == "platform_provider_managed_centrally"


def test_brevo_send_and_verify_use_api_key_header() -> None:
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, headers, body))
        if method == "POST":
            return HttpResponse(201, {}, b'{"messageId":"brevo-123"}')
        if url.endswith("/v3/account"):
            return HttpResponse(200, {}, b'{"email":"ops@example.com"}')
        if url.endswith("/v3/senders/domains/example.com"):
            return HttpResponse(
                200, {}, b'{"domain":"example.com","verified":true,"authenticated":true}'
            )
        if url.endswith("/v3/senders"):
            return HttpResponse(200, {}, b'{"senders":[{"email":"ops@example.com","active":true}]}')
        raise AssertionError(f"Unexpected Brevo request: {method} {url}")

    adapter = BrevoAdapter(transport)
    result = adapter.send(_message(), {}, {"api_key": "brevo-test"})
    assert result.delivered is True
    assert result.provider_message_id == "brevo-123"
    assert calls[0][2]["api-key"] == "brevo-test"
    assert "Authorization" not in calls[0][2]
    assert (
        adapter.verify({"sender_address": "ops@example.com"}, {"api_key": "brevo-test"}).ok is True
    )
    assert calls[1][2]["api-key"] == "brevo-test"
    assert calls[2][1].endswith("/v3/senders/domains/example.com")
    assert calls[3][1].endswith("/v3/senders")


def test_resend_send_and_verify_use_bearer_auth() -> None:
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, headers, body))
        if method == "POST":
            return HttpResponse(200, {}, b'{"id":"re_123"}')
        return HttpResponse(
            200,
            {},
            b'{"data":[{"name":"example.com","status":"verified",'
            b'"capabilities":{"sending":"enabled"}}],"has_more":false}',
        )

    adapter = ResendAdapter(transport)
    result = adapter.send(_message(), {}, {"api_key": "re_test"})
    assert result.delivered is True
    assert result.provider_message_id == "re_123"
    assert calls[0][2]["Authorization"] == "Bearer re_test"
    assert adapter.verify({"sender_address": "ops@example.com"}, {"api_key": "re_test"}).ok is True
    assert calls[1][0] == "GET"
    assert calls[1][1] == "https://api.resend.com/domains?limit=100"
    assert calls[1][2]["Authorization"] == "Bearer re_test"


@pytest.mark.parametrize("provider", ["brevo", "resend"])
def test_new_provider_config_validation_and_registry(provider: str) -> None:
    config, credentials = validate_provider_config(
        provider, {}, {"api_key": "provider-test-key"}, "ops@example.com"
    )
    assert config["timeout_seconds"] == 30.0
    assert credentials == {"api_key": "provider-test-key"}
    assert adapter_for(provider).provider_type == provider

    with pytest.raises(EmailConfigError) as exc:
        validate_provider_config(provider, {}, {}, "ops@example.com")
    assert exc.value.code == "missing_api_key"


@pytest.mark.parametrize(
    ("adapter", "provider"),
    [(BrevoAdapter, "brevo"), (ResendAdapter, "resend")],
)
def test_free_provider_throttling_is_retryable(adapter, provider: str) -> None:
    def transport(method, url, headers, body, timeout):
        return HttpResponse(429, {"retry-after": "45"}, b'{"message":"rate limit"}')

    result = adapter(transport).send(_message(), {}, {"api_key": f"{provider}-test"})
    assert result.delivered is False
    assert result.error_code == "throttled"
    assert result.permanent is False
    assert result.response_status == 429
    assert result.retry_after_seconds == 45


def test_public_provider_adapter_modules_export_registry_implementations() -> None:
    assert PublicBrevoAdapter is BrevoAdapter
    assert PublicResendAdapter is ResendAdapter


def test_brevo_verification_rejects_unauthenticated_sender_domain() -> None:
    responses = [
        HttpResponse(200, {}, b'{"email":"ops@example.com"}'),
        HttpResponse(200, {}, b'{"domain":"example.com","verified":true,"authenticated":false}'),
    ]

    def transport(method, url, headers, body, timeout):
        return responses.pop(0)

    result = BrevoAdapter(transport).verify(
        {"sender_address": "ops@example.com"}, {"api_key": "brevo-test"}
    )
    assert result.ok is False
    assert result.error_code == "sender_domain_not_verified"
    assert responses == []


def test_brevo_verification_rejects_inactive_sender_identity() -> None:
    responses = [
        HttpResponse(200, {}, b'{"email":"ops@example.com"}'),
        HttpResponse(200, {}, b'{"domain":"example.com","verified":true,"authenticated":true}'),
        HttpResponse(200, {}, b'{"senders":[{"email":"ops@example.com","active":false}]}'),
    ]

    def transport(method, url, headers, body, timeout):
        return responses.pop(0)

    result = BrevoAdapter(transport).verify(
        {"sender_address": "ops@example.com"}, {"api_key": "brevo-test"}
    )
    assert result.ok is False
    assert result.error_code == "sender_not_verified"


def test_resend_verification_rejects_missing_or_pending_sender_domain() -> None:
    for payload, expected in [
        (b'{"data":[],"has_more":false}', "sender_domain_not_configured"),
        (b'{"data":[{"name":"example.com","status":"pending"}]}', "sender_domain_not_verified"),
        (
            b'{"data":[{"name":"example.com","status":"verified","capabilities":{"sending":"disabled"}}]}',
            "sender_domain_not_enabled",
        ),
    ]:
        adapter = ResendAdapter(
            lambda method, url, headers, body, timeout, response_body=payload: HttpResponse(
                200, {}, response_body
            )
        )
        result = adapter.verify({"sender_address": "ops@example.com"}, {"api_key": "re_test"})
        assert result.ok is False
        assert result.error_code == expected


@pytest.mark.parametrize("provider", ["brevo", "resend"])
def test_new_provider_verification_requires_sender_address(provider: str) -> None:
    adapter = adapter_for(provider)
    result = adapter.verify({}, {"api_key": "provider-test-key"})
    assert result.ok is False
    assert result.error_code == "invalid_sender_address"
