"""Email provider adapters (MVP 3.3).

Adapters implement the common :class:`EmailAdapter` contract. HTTP providers
use an injectable transport so tests can simulate provider responses without
network access. SMTP uses an injectable factory for the same reason.
Errors returned to the pipeline are classified codes only: no message
bodies, credentials or provider response text are propagated.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import socket
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Any
from urllib.parse import quote, urlsplit

from .provider import (
    DeliveryResult,
    EmailAdapter,
    EmailConfigError,
    EmailProviderType,
    OutboundEmail,
    SmtpAuthMode,
    VerificationResult,
    classify_http_status,
    classify_smtp_code,
)

SENDER_EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
_CONSUMER_SMTP_HOSTS = frozenset(
    {"smtp.gmail.com", "smtp-mail.outlook.com", "smtp.office365.com"}
)


def _valid_port(value: Any, default: int) -> int:
    try:
        port = int(value if value is not None else default)
    except (TypeError, ValueError):
        raise EmailConfigError("invalid_port") from None
    if not 1 <= port <= 65535:
        raise EmailConfigError("invalid_port")
    return port


def _timeout(value: Any, default: float = 30.0) -> float:
    try:
        timeout = float(value if value is not None else default)
    except (TypeError, ValueError):
        raise EmailConfigError("invalid_timeout") from None
    if not 1.0 <= timeout <= 300.0:
        raise EmailConfigError("invalid_timeout")
    return timeout


def _header_safe(value: str, *, field: str) -> str:
    if not isinstance(value, str) or "\r" in value or "\n" in value:
        raise EmailConfigError(f"invalid_{field}")
    return value


def _extract_header(headers: dict[str, str] | None, name: str) -> str | None:
    if not headers:
        return None
    lowered = {str(k).lower(): v for k, v in headers.items()}
    value = lowered.get(name.lower())
    return str(value)[:255] if value else None


def _retry_after(headers: dict[str, str] | None) -> int | None:
    raw = _extract_header(headers, "retry-after")
    if not raw:
        return None
    try:
        return max(1, min(3600, int(raw)))
    except ValueError:
        return None


@dataclass(frozen=True)
class HttpResponse:
    """Minimal HTTP response used by provider adapters."""

    status_code: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict[str, Any]:
        if not self.body:
            return {}
        try:
            value = json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
        return value if isinstance(value, dict) else {}


HttpTransport = Callable[[str, str, dict[str, str], bytes, float], HttpResponse]


def default_http_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout: float,
) -> HttpResponse:
    import httpx

    response = httpx.request(
        method,
        url,
        headers=headers,
        content=body,
        timeout=timeout,
        follow_redirects=False,
    )
    return HttpResponse(
        status_code=int(response.status_code),
        headers={k.lower(): v for k, v in response.headers.items()},
        body=response.content,
    )


# --------------------------------------------------------------------- SMTP
def default_smtp_factory(config: dict[str, Any]):
    import smtplib

    host = str(config.get("host") or "").strip()
    port = _valid_port(config.get("port"), 587)
    timeout = _timeout(config.get("timeout_seconds"))
    implicit_tls = bool(config.get("use_tls")) and port == 465
    if implicit_tls:
        context = ssl.create_default_context()
        return smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    return smtplib.SMTP(host, port, timeout=timeout)


class SmtpAdapter(EmailAdapter):
    provider_type = EmailProviderType.SMTP

    def __init__(self, smtp_factory: Callable[[dict[str, Any]], Any] | None = None) -> None:
        self._factory = smtp_factory or default_smtp_factory

    @staticmethod
    def _needs_starttls(config: dict[str, Any]) -> bool:
        port = _valid_port(config.get("port"), 587)
        if port == 465:
            return False
        return bool(config.get("starttls_required", config.get("use_tls", True)))

    def _open(self, config: dict[str, Any], credentials: dict[str, Any]):
        client = self._factory(config)
        try:
            if hasattr(client, "ehlo"):
                client.ehlo()
            if self._needs_starttls(config) and hasattr(client, "starttls"):
                context = ssl.create_default_context()
                client.starttls(context=context)
                client.ehlo()
            self._authenticate(client, config, credentials)
            return client
        except Exception:
            self._close(client)
            raise

    @staticmethod
    def _authenticate(
        client: Any, config: dict[str, Any], credentials: dict[str, Any]
    ) -> None:
        mode = str(config.get("auth_mode") or SmtpAuthMode.LOGIN.value)
        if mode == SmtpAuthMode.NONE.value:
            return
        username = str(credentials.get("username") or "")
        if not username:
            raise EmailConfigError("missing_smtp_username")
        if mode in (SmtpAuthMode.LOGIN.value, SmtpAuthMode.PLAIN.value):
            password = str(credentials.get("password") or "")
            if not password:
                raise EmailConfigError("missing_smtp_password")
            client.login(username, password)
            return
        if mode == SmtpAuthMode.OAUTHBEARER.value:
            token = str(credentials.get("access_token") or credentials.get("password") or "")
            if not token:
                raise EmailConfigError("missing_smtp_access_token")
            auth_string = f"n,a={username},\x01auth=Bearer {token}\x01\x01"

            def _authobject(_challenge: Any) -> str:
                return auth_string

            client.auth("OAUTHBEARER", _authobject, initial_response_ok=True)
            return
        raise EmailConfigError("invalid_auth_mode")

    @staticmethod
    def _close(client: Any) -> None:
        for method in ("quit", "close"):
            fn = getattr(client, method, None)
            if callable(fn):
                try:
                    fn()
                    return
                except Exception:
                    continue

    @staticmethod
    def _build_message(message: OutboundEmail) -> EmailMessage:
        _header_safe(message.sender_address, field="sender_address")
        _header_safe(message.recipient_email, field="recipient_email")
        _header_safe(message.subject, field="subject")
        if message.reply_to_address:
            _header_safe(message.reply_to_address, field="reply_to_address")
        msg = EmailMessage()
        msg["From"] = formataddr((message.sender_name, message.sender_address))
        if message.recipient_name:
            msg["To"] = formataddr((message.recipient_name, message.recipient_email))
        else:
            msg["To"] = message.recipient_email
        msg["Subject"] = message.subject
        if message.reply_to_address:
            msg["Reply-To"] = message.reply_to_address
        msg["Message-ID"] = message.message_id or make_msgid()
        for key, value in message.headers.items():
            _header_safe(str(value), field="header")
            msg[str(key)] = str(value)
        msg.set_content(message.text_body)
        msg.add_alternative(message.html_body, subtype="html")
        return msg

    def send(
        self,
        message: OutboundEmail,
        config: dict[str, Any],
        credentials: dict[str, Any],
    ) -> DeliveryResult:
        client = None
        try:
            msg = self._build_message(message)
            client = self._open(config, credentials)
            client.send_message(msg)
            return DeliveryResult(delivered=True, provider_message_id=msg["Message-ID"])
        except EmailConfigError as error:
            return DeliveryResult(delivered=False, error_code=error.code, permanent=True)
        except Exception as error:
            return self._classify_exception(error)
        finally:
            if client is not None:
                self._close(client)

    def verify(
        self, config: dict[str, Any], credentials: dict[str, Any]
    ) -> VerificationResult:
        client = None
        try:
            client = self._open(config, credentials)
            if hasattr(client, "noop"):
                client.noop()
            elif hasattr(client, "docmd"):
                client.docmd("NOOP")
            return VerificationResult(ok=True)
        except EmailConfigError as error:
            return VerificationResult(ok=False, error_code=error.code)
        except Exception as error:
            result = self._classify_exception(error)
            return VerificationResult(ok=False, error_code=result.error_code)
        finally:
            if client is not None:
                self._close(client)

    @staticmethod
    def _classify_exception(error: Exception) -> DeliveryResult:
        name = type(error).__name__
        code = getattr(error, "smtp_code", None)
        if name == "SMTPAuthenticationError":
            return DeliveryResult(
                delivered=False,
                error_code="authentication_failed",
                permanent=True,
                response_status=code if isinstance(code, int) else 535,
            )
        if name == "SMTPRecipientsRefused":
            recipients = getattr(error, "recipients", {}) or {}
            for detail in recipients.values():
                rcode = detail[0] if isinstance(detail, (tuple, list)) and detail else None
                if isinstance(rcode, int):
                    error_code, permanent, _ = classify_smtp_code(rcode)
                    return DeliveryResult(
                        delivered=False,
                        error_code=error_code,
                        permanent=permanent,
                        response_status=rcode,
                    )
            return DeliveryResult(
                delivered=False, error_code="recipient_refused", permanent=True
            )
        if name in ("SMTPDataError", "SMTPServerDisconnected", "SMTPResponseException"):
            if isinstance(code, int):
                error_code, permanent, _ = classify_smtp_code(code)
                return DeliveryResult(
                    delivered=False,
                    error_code=error_code,
                    permanent=permanent,
                    response_status=code,
                )
        if isinstance(error, (TimeoutError, socket.timeout)):
            return DeliveryResult(delivered=False, error_code="connection_timeout", permanent=False)
        if isinstance(error, ConnectionRefusedError):
            return DeliveryResult(delivered=False, error_code="connection_refused", permanent=False)
        if isinstance(error, (ssl.SSLError, ConnectionError, OSError)):
            return DeliveryResult(delivered=False, error_code="connection_error", permanent=False)
        if isinstance(code, int):
            error_code, permanent, _ = classify_smtp_code(code)
            return DeliveryResult(
                delivered=False,
                error_code=error_code,
                permanent=permanent,
                response_status=code,
            )
        return DeliveryResult(delivered=False, error_code="smtp_error", permanent=False)


# ----------------------------------------------------------------- HTTP base
class _HttpProviderAdapter(EmailAdapter):
    def __init__(self, transport: HttpTransport | None = None) -> None:
        self._transport = transport or default_http_transport

    def _request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes,
        timeout: float,
    ) -> HttpResponse:
        return self._transport(method, url, headers, body, timeout)

    @staticmethod
    def _transport_failure(error: Exception) -> DeliveryResult:
        if isinstance(error, (TimeoutError, socket.timeout)):
            return DeliveryResult(delivered=False, error_code="connection_timeout", permanent=False)
        return DeliveryResult(delivered=False, error_code="transport_error", permanent=False)


class SendGridAdapter(_HttpProviderAdapter):
    provider_type = EmailProviderType.SENDGRID
    BASE_URL = "https://api.sendgrid.com/v3/mail/send"

    def send(
        self, message: OutboundEmail, config: dict[str, Any], credentials: dict[str, Any]
    ) -> DeliveryResult:
        api_key = str(credentials.get("api_key") or "")
        if not api_key:
            return DeliveryResult(delivered=False, error_code="missing_api_key", permanent=True)
        timeout = _timeout(config.get("timeout_seconds"))
        payload = {
            "personalizations": [
                {
                    "to": [
                        {
                            "email": message.recipient_email,
                            **({"name": message.recipient_name} if message.recipient_name else {}),
                        }
                    ]
                }
            ],
            "from": {"email": message.sender_address, "name": message.sender_name},
            "reply_to": {"email": message.reply_to_address}
            if message.reply_to_address
            else None,
            "subject": message.subject,
            "content": [
                {"type": "text/plain", "value": message.text_body},
                {"type": "text/html", "value": message.html_body},
            ],
        }
        payload = {k: v for k, v in payload.items() if v is not None}
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            response = self._request(
                "POST",
                self.BASE_URL,
                headers,
                json.dumps(payload).encode("utf-8"),
                timeout,
            )
        except Exception as error:
            return self._transport_failure(error)
        delivered, error_code, permanent = classify_http_status(response.status_code)
        return DeliveryResult(
            delivered=delivered,
            error_code=error_code,
            permanent=permanent,
            response_status=response.status_code,
            provider_message_id=_extract_header(response.headers, "x-message-id"),
            retry_after_seconds=_retry_after(response.headers) if not delivered else None,
        )

    def verify(
        self, config: dict[str, Any], credentials: dict[str, Any]
    ) -> VerificationResult:
        api_key = str(credentials.get("api_key") or "")
        if not api_key:
            return VerificationResult(ok=False, error_code="missing_api_key")
        timeout = _timeout(config.get("timeout_seconds"))
        try:
            response = self._request(
                "GET",
                "https://api.sendgrid.com/v3/user/email",
                {"Authorization": f"Bearer {api_key}"},
                b"",
                timeout,
            )
        except Exception as error:
            return VerificationResult(
                ok=False, error_code=self._transport_failure(error).error_code
            )
        if 200 <= response.status_code < 300:
            return VerificationResult(ok=True, response_status=response.status_code)
        _, error_code, _ = classify_http_status(response.status_code)
        return VerificationResult(
            ok=False, error_code=error_code, response_status=response.status_code
        )


class MailgunAdapter(_HttpProviderAdapter):
    provider_type = EmailProviderType.MAILGUN
    DEFAULT_BASE = "https://api.mailgun.net"

    def send(
        self, message: OutboundEmail, config: dict[str, Any], credentials: dict[str, Any]
    ) -> DeliveryResult:
        api_key = str(credentials.get("api_key") or "")
        domain = str(config.get("domain") or credentials.get("domain") or "").strip()
        if not api_key or not domain:
            return DeliveryResult(delivered=False, error_code="missing_credentials", permanent=True)
        timeout = _timeout(config.get("timeout_seconds"))
        base = str(config.get("base_url") or self.DEFAULT_BASE).rstrip("/")
        url = f"{base}/v3/{quote(domain, safe='')}/messages"
        fields = {
            "from": formataddr((message.sender_name, message.sender_address)),
            "to": message.recipient_email,
            "subject": message.subject,
            "text": message.text_body,
            "html": message.html_body,
        }
        if message.reply_to_address:
            fields["h:Reply-To"] = message.reply_to_address
        body = "&".join(
            f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in fields.items()
        ).encode("utf-8")
        token = base64.b64encode(f"api:{api_key}".encode()).decode("ascii")
        headers = {
            "Authorization": f"Basic {token}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            response = self._request("POST", url, headers, body, timeout)
        except Exception as error:
            return self._transport_failure(error)
        delivered, error_code, permanent = classify_http_status(response.status_code)
        provider_message_id = None
        if delivered:
            raw_id = response.json().get("id")
            if isinstance(raw_id, str):
                provider_message_id = raw_id[:255]
        return DeliveryResult(
            delivered=delivered,
            error_code=error_code,
            permanent=permanent,
            response_status=response.status_code,
            provider_message_id=provider_message_id,
            retry_after_seconds=_retry_after(response.headers) if not delivered else None,
        )

    def verify(
        self, config: dict[str, Any], credentials: dict[str, Any]
    ) -> VerificationResult:
        api_key = str(credentials.get("api_key") or "")
        domain = str(config.get("domain") or credentials.get("domain") or "").strip()
        if not api_key or not domain:
            return VerificationResult(ok=False, error_code="missing_credentials")
        timeout = _timeout(config.get("timeout_seconds"))
        base = str(config.get("base_url") or self.DEFAULT_BASE).rstrip("/")
        url = f"{base}/v3/domains/{quote(domain, safe='')}"
        token = base64.b64encode(f"api:{api_key}".encode()).decode("ascii")
        try:
            response = self._request(
                "GET", url, {"Authorization": f"Basic {token}"}, b"", timeout
            )
        except Exception as error:
            return VerificationResult(
                ok=False, error_code=self._transport_failure(error).error_code
            )
        if 200 <= response.status_code < 300:
            return VerificationResult(ok=True, response_status=response.status_code)
        _, error_code, _ = classify_http_status(response.status_code)
        return VerificationResult(
            ok=False, error_code=error_code, response_status=response.status_code
        )


def _signing_key(secret: str, date_stamp: str, region: str, service: str) -> bytes:
    key = ("AWS4" + secret).encode("utf-8")
    date_key = hmac.new(key, date_stamp.encode("utf-8"), hashlib.sha256).digest()
    region_key = hmac.new(date_key, region.encode("utf-8"), hashlib.sha256).digest()
    service_key = hmac.new(region_key, service.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(service_key, b"aws4_request", hashlib.sha256).digest()


def sigv4_headers(
    *,
    method: str,
    url: str,
    region: str,
    service: str,
    headers: dict[str, str],
    body: bytes,
    access_key_id: str,
    secret_access_key: str,
    session_token: str | None = None,
    now: datetime | None = None,
) -> dict[str, str]:
    """Return headers signed with AWS Signature Version 4."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    amz_date = moment.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = moment.strftime("%Y%m%d")
    parsed = urlsplit(url)
    host = parsed.netloc
    canonical_uri = quote(parsed.path or "/", safe="/~")
    payload_hash = hashlib.sha256(body).hexdigest()
    signed: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if session_token:
        signed["x-amz-security-token"] = session_token
    for key, value in headers.items():
        signed[key.lower()] = str(value).strip()
    header_names = sorted(signed)
    canonical_headers = "".join(f"{name}:{signed[name]}\n" for name in header_names)
    signed_headers = ";".join(header_names)
    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            parsed.query,
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _signing_key(secret_access_key, date_stamp, region, service)
    signature = hmac.new(
        signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    result = dict(headers)
    result["Host"] = host
    result["X-Amz-Date"] = amz_date
    result["X-Amz-Content-Sha256"] = payload_hash
    if session_token:
        result["X-Amz-Security-Token"] = session_token
    result["Authorization"] = authorization
    return result


class SesAdapter(_HttpProviderAdapter):
    provider_type = EmailProviderType.SES

    def _endpoint(self, config: dict[str, Any], path: str) -> tuple[str, str]:
        region = str(config.get("region") or "us-east-1").strip()
        base = str(config.get("base_url") or f"https://email.{region}.amazonaws.com")
        return base.rstrip("/") + path, region

    def send(
        self, message: OutboundEmail, config: dict[str, Any], credentials: dict[str, Any]
    ) -> DeliveryResult:
        access_key = str(credentials.get("access_key_id") or "")
        secret_key = str(credentials.get("secret_access_key") or "")
        if not access_key or not secret_key:
            return DeliveryResult(delivered=False, error_code="missing_credentials", permanent=True)
        session_token = credentials.get("session_token")
        timeout = _timeout(config.get("timeout_seconds"))
        url, region = self._endpoint(config, "/v2/email/outbound-emails")
        body_obj: dict[str, Any] = {
            "FromEmailAddress": formataddr((message.sender_name, message.sender_address)),
            "Destination": {"ToAddresses": [message.recipient_email]},
            "Content": {
                "Simple": {
                    "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                    "Body": {
                        "Text": {"Data": message.text_body, "Charset": "UTF-8"},
                        "Html": {"Data": message.html_body, "Charset": "UTF-8"},
                    },
                }
            },
        }
        if message.reply_to_address:
            body_obj["ReplyToAddresses"] = [message.reply_to_address]
        body = json.dumps(body_obj).encode("utf-8")
        headers = sigv4_headers(
            method="POST",
            url=url,
            region=region,
            service="ses",
            headers={"Content-Type": "application/json"},
            body=body,
            access_key_id=access_key,
            secret_access_key=secret_key,
            session_token=str(session_token) if session_token else None,
        )
        try:
            response = self._request("POST", url, headers, body, timeout)
        except Exception as error:
            return self._transport_failure(error)
        if 200 <= response.status_code < 300:
            provider_id = response.json().get("MessageId")
            return DeliveryResult(
                delivered=True,
                response_status=response.status_code,
                provider_message_id=str(provider_id)[:255] if provider_id else None,
            )
        delivered, error_code, permanent = classify_http_status(response.status_code)
        error_type = str(response.json().get("__type") or "")
        if "Throttl" in error_type or "TooManyRequests" in error_type:
            error_code, permanent = "throttled", False
        elif "MessageRejected" in error_type or "MailFromDomainNotVerified" in error_type:
            error_code, permanent = "invalid_sender", True
        elif response.status_code == 403:
            error_code, permanent = "authentication_failed", True
        return DeliveryResult(
            delivered=delivered,
            error_code=error_code,
            permanent=permanent,
            response_status=response.status_code,
            retry_after_seconds=_retry_after(response.headers) if not delivered else None,
        )

    def verify(
        self, config: dict[str, Any], credentials: dict[str, Any]
    ) -> VerificationResult:
        access_key = str(credentials.get("access_key_id") or "")
        secret_key = str(credentials.get("secret_access_key") or "")
        if not access_key or not secret_key:
            return VerificationResult(ok=False, error_code="missing_credentials")
        session_token = credentials.get("session_token")
        timeout = _timeout(config.get("timeout_seconds"))
        url, region = self._endpoint(config, "/v2/email/account")
        headers = sigv4_headers(
            method="GET",
            url=url,
            region=region,
            service="ses",
            headers={},
            body=b"",
            access_key_id=access_key,
            secret_access_key=secret_key,
            session_token=str(session_token) if session_token else None,
        )
        try:
            response = self._request("GET", url, headers, b"", timeout)
        except Exception as error:
            return VerificationResult(
                ok=False, error_code=self._transport_failure(error).error_code
            )
        if 200 <= response.status_code < 300:
            return VerificationResult(ok=True, response_status=response.status_code)
        _, error_code, _ = classify_http_status(response.status_code)
        if response.status_code == 403:
            error_code = "authentication_failed"
        return VerificationResult(
            ok=False, error_code=error_code, response_status=response.status_code
        )


class BrevoAdapter(_HttpProviderAdapter):
    provider_type = "brevo"

    def send(self, message, config, credentials):
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key:
            return DeliveryResult(delivered=False, error_code="missing_api_key", permanent=True)
        timeout = _timeout(config.get("timeout_seconds"))
        payload = {
            "sender": {"email": message.sender_address, "name": message.sender_name},
            "to": [{"email": message.recipient_email}],
            "subject": message.subject,
            "htmlContent": message.html_body,
            "textContent": message.text_body,
        }
        if message.reply_to_address:
            payload["headers"] = {"Reply-To": message.reply_to_address}
        headers = {"api-key": api_key, "Content-Type": "application/json"}
        try:
            response = self._request(
                "POST",
                "https://api.brevo.com/v3/smtp/email",
                headers,
                json.dumps(payload).encode("utf-8"),
                timeout,
            )
        except Exception as error:
            return self._transport_failure(error)
        delivered, error_code, permanent = classify_http_status(response.status_code)
        return DeliveryResult(
            delivered=delivered,
            error_code=error_code,
            permanent=permanent,
            response_status=response.status_code,
            provider_message_id=(response.json().get("messageId") if delivered else None),
            retry_after_seconds=_retry_after(response.headers) if not delivered else None,
        )

    def verify(self, config, credentials):
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key:
            return VerificationResult(ok=False, error_code="missing_api_key")
        sender_address = str(config.get("sender_address") or "").strip().lower()
        if not email_address_valid(sender_address):
            return VerificationResult(ok=False, error_code="invalid_sender_address")
        sender_domain = sender_address.rsplit("@", 1)[1]
        timeout = _timeout(config.get("timeout_seconds"))
        headers = {"api-key": api_key}
        try:
            account = self._request(
                "GET", "https://api.brevo.com/v3/account", headers, b"", timeout
            )
            if not 200 <= account.status_code < 300:
                _, error_code, _ = classify_http_status(account.status_code)
                return VerificationResult(
                    ok=False, error_code=error_code, response_status=account.status_code
                )
            domain = self._request(
                "GET",
                f"https://api.brevo.com/v3/senders/domains/{sender_domain}",
                headers,
                b"",
                timeout,
            )
            if domain.status_code == 404:
                return VerificationResult(
                    ok=False,
                    error_code="sender_domain_not_configured",
                    response_status=domain.status_code,
                )
            if not 200 <= domain.status_code < 300:
                _, error_code, _ = classify_http_status(domain.status_code)
                return VerificationResult(
                    ok=False, error_code=error_code, response_status=domain.status_code
                )
            domain_data = domain.json()
            if not domain_data.get("verified") or not domain_data.get("authenticated"):
                return VerificationResult(
                    ok=False,
                    error_code="sender_domain_not_verified",
                    response_status=domain.status_code,
                )
            senders = self._request(
                "GET", "https://api.brevo.com/v3/senders", headers, b"", timeout
            )
            if not 200 <= senders.status_code < 300:
                _, error_code, _ = classify_http_status(senders.status_code)
                return VerificationResult(
                    ok=False, error_code=error_code, response_status=senders.status_code
                )
            sender_rows = senders.json().get("senders", [])
            sender = next(
                (
                    item
                    for item in sender_rows
                    if str(item.get("email") or "").strip().lower() == sender_address
                ),
                None,
            )
            if sender is None or sender.get("active") is not True:
                return VerificationResult(
                    ok=False,
                    error_code="sender_not_verified",
                    response_status=senders.status_code,
                )
            return VerificationResult(ok=True, response_status=senders.status_code)
        except Exception as error:
            return VerificationResult(
                ok=False, error_code=self._transport_failure(error).error_code
            )



class ResendAdapter(_HttpProviderAdapter):
    provider_type = "resend"

    def send(self, message, config, credentials):
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key:
            return DeliveryResult(delivered=False, error_code="missing_api_key", permanent=True)
        timeout = _timeout(config.get("timeout_seconds"))
        payload = {
            "from": message.sender_address,
            "to": [message.recipient_email],
            "subject": message.subject,
            "html": message.html_body,
            "text": message.text_body,
        }
        if message.reply_to_address:
            payload["reply_to"] = message.reply_to_address
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        try:
            response = self._request(
                "POST",
                "https://api.resend.com/emails",
                headers,
                json.dumps(payload).encode("utf-8"),
                timeout,
            )
        except Exception as error:
            return self._transport_failure(error)
        delivered, error_code, permanent = classify_http_status(response.status_code)
        return DeliveryResult(
            delivered=delivered,
            error_code=error_code,
            permanent=permanent,
            response_status=response.status_code,
            provider_message_id=(response.json().get("id") if delivered else None),
            retry_after_seconds=_retry_after(response.headers) if not delivered else None,
        )

    def verify(self, config, credentials):
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key:
            return VerificationResult(ok=False, error_code="missing_api_key")
        sender_address = str(config.get("sender_address") or "").strip().lower()
        if not email_address_valid(sender_address):
            return VerificationResult(ok=False, error_code="invalid_sender_address")
        sender_domain = sender_address.rsplit("@", 1)[1]
        timeout = _timeout(config.get("timeout_seconds"))
        try:
            response = self._request(
                "GET",
                "https://api.resend.com/domains?limit=100",
                {"Authorization": f"Bearer {api_key}"},
                b"",
                timeout,
            )
        except Exception as error:
            return VerificationResult(
                ok=False, error_code=self._transport_failure(error).error_code
            )
        if not 200 <= response.status_code < 300:
            _, error_code, _ = classify_http_status(response.status_code)
            return VerificationResult(
                ok=False, error_code=error_code, response_status=response.status_code
            )
        domains = response.json().get("data", [])
        domain = next(
            (
                item
                for item in domains
                if str(item.get("name") or "").strip().lower() == sender_domain
            ),
            None,
        )
        if domain is None:
            return VerificationResult(
                ok=False,
                error_code="sender_domain_not_configured",
                response_status=response.status_code,
            )
        if str(domain.get("status") or "").lower() != "verified":
            return VerificationResult(
                ok=False,
                error_code="sender_domain_not_verified",
                response_status=response.status_code,
            )
        sending = (domain.get("capabilities") or {}).get("sending")
        if sending is not None and str(sending).lower() != "enabled":
            return VerificationResult(
                ok=False,
                error_code="sender_domain_not_enabled",
                response_status=response.status_code,
            )
        return VerificationResult(ok=True, response_status=response.status_code)



class PlatformAdapter(EmailAdapter):
    """Delegates to the centrally configured platform provider adapter."""

    provider_type = EmailProviderType.PLATFORM

    def __init__(self, inner: EmailAdapter) -> None:
        self._inner = inner
        self.provider_type = inner.provider_type

    def send(
        self, message: OutboundEmail, config: dict[str, Any], credentials: dict[str, Any]
    ) -> DeliveryResult:
        return self._inner.send(message, config, credentials)

    def verify(
        self, config: dict[str, Any], credentials: dict[str, Any]
    ) -> VerificationResult:
        return self._inner.verify(config, credentials)


# ---------------------------------------------------------------- validation
def email_address_valid(value: str | None) -> bool:
    import re

    return isinstance(value, str) and bool(re.match(SENDER_EMAIL_REGEX, value))


def validate_provider_config(
    provider_type: str,
    config: dict[str, Any],
    credentials: dict[str, Any],
    sender_address: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and normalise tenant provider configuration/credentials.

    Raises :class:`EmailConfigError` with a stable code. Secrets are never
    echoed in error codes.
    """
    if not email_address_valid(sender_address):
        raise EmailConfigError("invalid_sender_address")
    if provider_type == EmailProviderType.PLATFORM.value:
        raise EmailConfigError("platform_provider_managed_centrally")
    if not isinstance(config, dict) or not isinstance(credentials, dict):
        raise EmailConfigError("invalid_configuration")
    if provider_type == EmailProviderType.SMTP.value:
        host = str(config.get("host") or "").strip()
        if not host or len(host) > 253:
            raise EmailConfigError("invalid_smtp_host")
        port = _valid_port(config.get("port"), 587)
        mode = str(config.get("auth_mode") or SmtpAuthMode.LOGIN.value)
        if mode not in {m.value for m in SmtpAuthMode}:
            raise EmailConfigError("invalid_auth_mode")
        timeout = _timeout(config.get("timeout_seconds"))
        normalized = {
            "host": host,
            "port": port,
            "use_tls": bool(config.get("use_tls", True)),
            "starttls_required": bool(config.get("starttls_required", port != 465)),
            "auth_mode": mode,
            "timeout_seconds": timeout,
        }
        for optional in ("rate_limit_per_minute", "max_recipients_per_message"):
            if optional in config:
                try:
                    number = int(config[optional])
                except (TypeError, ValueError):
                    raise EmailConfigError("invalid_limits") from None
                if not 1 <= number <= 100000:
                    raise EmailConfigError("invalid_limits")
                normalized[optional] = number
        if host.lower() in _CONSUMER_SMTP_HOSTS:
            if mode == SmtpAuthMode.NONE.value:
                raise EmailConfigError("consumer_smtp_requires_authentication")
            if not config.get("allow_consumer_smtp"):
                raise EmailConfigError("consumer_smtp_limits_not_acknowledged")
            normalized["allow_consumer_smtp"] = True
        if mode == SmtpAuthMode.NONE.value:
            creds: dict[str, Any] = {}
        else:
            username = str(credentials.get("username") or "").strip()
            if not username:
                raise EmailConfigError("missing_smtp_username")
            creds = {"username": username}
            if mode == SmtpAuthMode.OAUTHBEARER.value:
                token = str(credentials.get("access_token") or credentials.get("password") or "")
                if not token:
                    raise EmailConfigError("missing_smtp_access_token")
                creds["access_token"] = token
            else:
                password = str(credentials.get("password") or "")
                if not password:
                    raise EmailConfigError("missing_smtp_password")
                creds["password"] = password
        return normalized, creds
    if provider_type == EmailProviderType.SENDGRID.value:
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key or len(api_key) > 512:
            raise EmailConfigError("missing_api_key")
        normalized = {"timeout_seconds": _timeout(config.get("timeout_seconds"))}
        return normalized, {"api_key": api_key}
    if provider_type == EmailProviderType.MAILGUN.value:
        api_key = str(credentials.get("api_key") or "").strip()
        domain = str(config.get("domain") or "").strip()
        if not api_key or len(api_key) > 512:
            raise EmailConfigError("missing_api_key")
        if not domain or len(domain) > 253:
            raise EmailConfigError("invalid_mailgun_domain")
        normalized = {
            "domain": domain,
            "timeout_seconds": _timeout(config.get("timeout_seconds")),
        }
        if config.get("base_url"):
            parsed = urlsplit(str(config["base_url"]))
            if parsed.scheme != "https" or not parsed.netloc:
                raise EmailConfigError("invalid_base_url")
            normalized["base_url"] = str(config["base_url"]).rstrip("/")
        return normalized, {"api_key": api_key}
    if provider_type == EmailProviderType.SES.value:
        access_key = str(credentials.get("access_key_id") or "").strip()
        secret_key = str(credentials.get("secret_access_key") or "").strip()
        region = str(config.get("region") or "").strip()
        if not access_key or not secret_key:
            raise EmailConfigError("missing_credentials")
        if not region or len(region) > 64:
            raise EmailConfigError("invalid_region")
        normalized = {
            "region": region,
            "timeout_seconds": _timeout(config.get("timeout_seconds")),
        }
        if config.get("base_url"):
            parsed = urlsplit(str(config["base_url"]))
            if parsed.scheme != "https" or not parsed.netloc:
                raise EmailConfigError("invalid_base_url")
            normalized["base_url"] = str(config["base_url"]).rstrip("/")
        creds = {"access_key_id": access_key, "secret_access_key": secret_key}
        if credentials.get("session_token"):
            creds["session_token"] = str(credentials["session_token"])
        return normalized, creds
    if provider_type in {EmailProviderType.BREVO.value, EmailProviderType.RESEND.value}:
        api_key = str(credentials.get("api_key") or "").strip()
        if not api_key or len(api_key) > 512:
            raise EmailConfigError("missing_api_key")
        normalized = {"timeout_seconds": _timeout(config.get("timeout_seconds"))}
        return normalized, {"api_key": api_key}
    raise EmailConfigError("invalid_provider_type")


def adapter_for(
    provider_type: EmailProviderType | str,
    *,
    transport: HttpTransport | None = None,
    smtp_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> EmailAdapter:
    value = provider_type.value if isinstance(provider_type, EmailProviderType) else str(
        provider_type
    )
    if value == EmailProviderType.SMTP.value:
        return SmtpAdapter(smtp_factory)
    if value == EmailProviderType.SENDGRID.value:
        return SendGridAdapter(transport)
    if value == EmailProviderType.MAILGUN.value:
        return MailgunAdapter(transport)
    if value == EmailProviderType.SES.value:
        return SesAdapter(transport)
    if value == EmailProviderType.BREVO.value:
        return BrevoAdapter(transport)
    if value == EmailProviderType.RESEND.value:
        return ResendAdapter(transport)
    raise EmailConfigError("invalid_provider_type")


__all__ = [
    "BrevoAdapter",
    "HttpResponse",
    "ResendAdapter",
    "MailgunAdapter",
    "PlatformAdapter",
    "SendGridAdapter",
    "SesAdapter",
    "SmtpAdapter",
    "adapter_for",
    "default_http_transport",
    "default_smtp_factory",
    "email_address_valid",
    "sigv4_headers",
    "validate_provider_config",
]
