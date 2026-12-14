"""Database-backed identity and session operations through the auth pool.

This module calls the reviewed ``auth.*`` SECURITY DEFINER functions with their
actual existing signatures. It never issues ad-hoc DML against auth tables and
never constructs SQL from request data. Each method opens a short transaction,
so no database transaction is held while the API talks to the identity provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class ResolvedIdentity:
    account_id: UUID
    account_status: str


@dataclass(frozen=True)
class SessionRecord:
    session_id: UUID
    account_id: UUID
    idle_expires_at: datetime
    absolute_expires_at: datetime


@dataclass(frozen=True)
class OidcTransactionRecord:
    nonce: str
    code_verifier_ciphertext: bytes
    return_path: str
    request_id: UUID


@dataclass(frozen=True)
class OidcTransactionCreated:
    transaction_id: UUID
    expires_at: datetime


class AuthStore:
    """Narrow wrapper around the auth-function boundary."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create_oidc_transaction(
        self,
        *,
        state_digest: bytes,
        binding_digest: bytes,
        nonce: str,
        code_verifier_ciphertext: bytes,
        return_path: str,
        request_id: UUID,
    ) -> OidcTransactionCreated | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT transaction_id, expires_at "
                        "FROM auth.create_oidc_transaction("
                        ":state_digest, :binding_digest, :nonce, :code_verifier, "
                        ":return_path, :request_id)"
                    ),
                    {
                        "state_digest": state_digest,
                        "binding_digest": binding_digest,
                        "nonce": nonce,
                        "code_verifier": code_verifier_ciphertext,
                        "return_path": return_path,
                        "request_id": request_id,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return OidcTransactionCreated(
            transaction_id=row["transaction_id"],
            expires_at=row["expires_at"],
        )

    def consume_oidc_transaction(
        self,
        state_digest: bytes,
        binding_digest: bytes,
    ) -> OidcTransactionRecord | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT nonce, code_verifier_ciphertext, return_path, request_id "
                        "FROM auth.consume_oidc_transaction(:state_digest, :binding_digest)"
                    ),
                    {"state_digest": state_digest, "binding_digest": binding_digest},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return OidcTransactionRecord(
            nonce=row["nonce"],
            code_verifier_ciphertext=bytes(row["code_verifier_ciphertext"]),
            return_path=row["return_path"],
            request_id=row["request_id"],
        )

    def resolve_identity(self, issuer: str, subject: str) -> ResolvedIdentity | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT account_id, account_status "
                        "FROM auth.resolve_verified_identity(:issuer, :subject)"
                    ),
                    {"issuer": issuer, "subject": subject},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return ResolvedIdentity(
            account_id=row["account_id"],
            account_status=row["account_status"],
        )

    def create_session(
        self,
        *,
        issuer: str,
        subject: str,
        session_digest: bytes,
        request_id: UUID,
        id_token_ciphertext: bytes | None = None,
    ) -> SessionRecord | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT session_id, account_id, idle_expires_at, absolute_expires_at "
                        "FROM auth.create_session(:issuer, :subject, :digest, :request_id)"
                    ),
                    {
                        "issuer": issuer,
                        "subject": subject,
                        "digest": session_digest,
                        "request_id": request_id,
                    },
                )
                .mappings()
                .first()
            )
            # Attach the encrypted RP-logout hint in the same transaction
            # that creates the session, so hint and session commit together.
            if row is not None and id_token_ciphertext is not None:
                session.execute(
                    text("SELECT auth.set_session_id_token(:digest, :ciphertext)"),
                    {"digest": session_digest, "ciphertext": id_token_ciphertext},
                )
        if row is None:
            return None
        return _session_record(row)

    def get_session_id_token_ciphertext(self, session_digest: bytes) -> bytes | None:
        """Return the encrypted logout hint for a live session, if stored."""
        with self._session_factory() as session, session.begin():
            value = session.execute(
                text("SELECT auth.get_session_id_token_ciphertext(:digest)"),
                {"digest": session_digest},
            ).scalar_one()
        return bytes(value) if value is not None else None

    def validate_session(self, session_digest: bytes) -> SessionRecord | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT session_id, account_id, idle_expires_at, absolute_expires_at "
                        "FROM auth.validate_session(:digest)"
                    ),
                    {"digest": session_digest},
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return _session_record(row)

    def rotate_session(
        self,
        *,
        old_digest: bytes,
        new_digest: bytes,
        request_id: UUID,
    ) -> SessionRecord | None:
        with self._session_factory() as session, session.begin():
            row = (
                session.execute(
                    text(
                        "SELECT session_id, account_id, idle_expires_at, absolute_expires_at "
                        "FROM auth.rotate_session(:old_digest, :new_digest, :request_id)"
                    ),
                    {
                        "old_digest": old_digest,
                        "new_digest": new_digest,
                        "request_id": request_id,
                    },
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        return _session_record(row)

    def revoke_session(
        self,
        *,
        session_digest: bytes,
        request_id: UUID,
        reason_code: str,
    ) -> bool:
        with self._session_factory() as session, session.begin():
            revoked = session.execute(
                text("SELECT auth.revoke_session(:digest, :request_id, :reason_code)"),
                {
                    "digest": session_digest,
                    "request_id": request_id,
                    "reason_code": reason_code,
                },
            ).scalar_one()
        return bool(revoked)

    def record_login_failure(self, *, request_id: UUID, reason_code: str) -> None:
        with self._session_factory() as session, session.begin():
            session.execute(
                text("SELECT auth.record_login_failure(:request_id, :reason_code)"),
                {"request_id": request_id, "reason_code": reason_code},
            )


def _session_record(row) -> SessionRecord:
    return SessionRecord(
        session_id=row["session_id"],
        account_id=row["account_id"],
        idle_expires_at=row["idle_expires_at"],
        absolute_expires_at=row["absolute_expires_at"],
    )
