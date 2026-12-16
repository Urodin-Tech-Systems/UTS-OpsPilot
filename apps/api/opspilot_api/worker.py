"""MVP 3.1 background worker: outbound integration delivery processing.

Independent process (``python -m opspilot_api.worker``) that polls every
active tenant in turn, atomically claims due outbound deliveries from
each tenant database, and delivers them with bounded concurrency.

Design invariants:
* Tenant discovery goes through the control plane (per-tenant mode:
  ``control.tenants`` active rows) or the narrow 0018 lookup function
  (shared mode). Credentials are resolved per tenant by the existing
  ``TenantDatabaseResolver`` and never logged.
* Claims are atomic (``FOR UPDATE SKIP LOCKED``) with a fencing token;
  HTTP delivery happens outside any DB transaction; finishing is a
  short guarded update. A crashed worker's lease expires and another
  worker reclaims the row (at-least-once delivery, as before: receivers
  deduplicate on the delivery id / dedupe semantics).
* One tenant's failure (unavailable database, bad credentials, claim
  error) is logged with the exception *type* only and never stops
  other tenants.
* Logs never contain payloads, destination URLs, signing secrets,
  tenant credentials or connection strings.
* SIGINT/SIGTERM request a graceful stop: no new claims, queued tasks
  release their claims uncounted, in-flight HTTP (bounded by the
  transport timeout) finishes, then engines are disposed.

Operational status is available via :meth:`BackgroundWorker.status`
and, when ``WORKER_HEALTH_FILE`` is set, as an atomically-written JSON
file checked by the Compose healthcheck.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

import structlog

from .integrations_store import ClaimedDelivery

logger = structlog.get_logger(__name__)

class DeliveryProcessor(Protocol):
    """The store surface the worker needs (satisfied by IntegrationsStore)."""
    def claim_due_deliveries(
        self, *, organisation_id: UUID, worker_id: str, lease_seconds: int, limit: int
    ) -> list[ClaimedDelivery]: ...
    def attempt_claimed(self, claimed: ClaimedDelivery) -> str: ...
    def release_claimed(self, claimed: ClaimedDelivery, *, defer_seconds: int = 0) -> bool: ...

@dataclass(frozen=True)
class RoutedClaim:
    """A claim produced by one of several processors behind a composite."""

    processor: Any
    claimed: Any
    organisation_id: UUID
    delivery_id: UUID


class CompositeProcessor:
    """Run several DeliveryProcessor implementations in one worker.

    Used from MVP 3.3 to process both outbound webhook deliveries and the
    email outbox. Each processor implements the same claim contract; claims
    are wrapped with the owning processor so attempt/release route back to
    the correct store.
    """

    def __init__(self, processors: list[Any]) -> None:
        self._processors = processors

    def claim_due_deliveries(
        self, *, organisation_id: UUID, worker_id: str, lease_seconds: int, limit: int
    ) -> list[RoutedClaim]:
        routed: list[RoutedClaim] = []
        for processor in self._processors:
            rows = processor.claim_due_deliveries(
                organisation_id=organisation_id,
                worker_id=worker_id,
                lease_seconds=lease_seconds,
                limit=limit,
            )
            for claimed in rows:
                reference = getattr(claimed, "delivery_id", None) or getattr(
                    claimed, "outbox_id", None
                )
                if reference is None:
                    raise TypeError("claim is missing a delivery reference")
                routed.append(
                    RoutedClaim(
                        processor=processor,
                        claimed=claimed,
                        organisation_id=claimed.organisation_id,
                        delivery_id=reference,
                    )
                )
        return routed

    def attempt_claimed(self, claimed: Any) -> str:
        if isinstance(claimed, RoutedClaim):
            return claimed.processor.attempt_claimed(claimed.claimed)
        raise TypeError("unrouted claim")

    def release_claimed(self, claimed: Any, *, defer_seconds: int = 0) -> bool:
        if isinstance(claimed, RoutedClaim):
            return claimed.processor.release_claimed(
                claimed.claimed, defer_seconds=defer_seconds
            )
        raise TypeError("unrouted claim")

    def record_worker_heartbeat(self, **kwargs: Any) -> None:
        for processor in self._processors:
            recorder = getattr(processor, "record_worker_heartbeat", None)
            if not callable(recorder):
                continue
            try:
                recorder(**kwargs)
            except Exception as error:
                logger.warning(
                    "worker_heartbeat_failed",
                    organisation_id=str(kwargs.get("organisation_id")),
                    error_type=type(error).__name__,
                )


@dataclass(frozen=True)
class WorkerConfig:
    poll_interval_seconds: float = 5.0
    batch_size: int = 20
    concurrency: int = 4
    lease_seconds: int = 60
    shutdown_timeout_seconds: float = 30.0
    health_file: str | None = None
    def __post_init__(self) -> None:
        if not 0.5 <= self.poll_interval_seconds <= 3600:
            raise ValueError("worker poll interval out of range")
        if not 1 <= self.batch_size <= 200:
            raise ValueError("worker batch size out of range")
        if not 1 <= self.concurrency <= 32:
            raise ValueError("worker concurrency out of range")
        if not 10 <= self.lease_seconds <= 3600:
            raise ValueError("worker lease out of range")
        if not 1.0 <= self.shutdown_timeout_seconds <= 600:
            raise ValueError("worker shutdown timeout out of range")
    @classmethod
    def from_settings(cls, settings: Any) -> WorkerConfig:
        return cls(
            poll_interval_seconds=settings.worker_poll_interval_seconds,
            batch_size=settings.worker_batch_size,
            concurrency=settings.worker_concurrency,
            lease_seconds=settings.worker_lease_seconds,
            shutdown_timeout_seconds=settings.worker_shutdown_timeout_seconds,
            health_file=settings.worker_health_file,
        )

@dataclass
class PollSummary:
    tenants_seen: int = 0
    tenants_failed: int = 0
    claimed: int = 0
    delivered: int = 0
    failed: int = 0
    dead: int = 0
    lost_lease: int = 0
    released: int = 0
    discovery_failed: bool = False
    def as_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}

@dataclass
class _Counters:
    polls: int = 0
    claimed: int = 0
    delivered: int = 0
    failed: int = 0
    dead: int = 0
    lost_lease: int = 0
    released: int = 0
    tenant_failures: int = 0
    discovery_failures: int = 0
    in_flight: int = 0

class BackgroundWorker:
    """Polling worker. ``discover`` returns active tenant organisation ids."""
    def __init__(
        self,
        processor: DeliveryProcessor,
        discover: Any,
        *,
        config: WorkerConfig | None = None,
        worker_id: str | None = None,
        on_dispose: Any = None,
    ) -> None:
        self._processor = processor
        self._discover = discover
        self.config = config or WorkerConfig()
        self.worker_id = worker_id or (
            f"{socket.gethostname()}-{os.getpid()}-{uuid4().hex[:8]}"
        )[:128]
        self._on_dispose = on_dispose
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._counters = _Counters()
        self._started_at: datetime | None = None
        self._last_poll_at: datetime | None = None
        self._last_success_at: datetime | None = None
        self._running = False
        self._executor: ThreadPoolExecutor | None = None
        self._seen_tenants: set[UUID] = set()
    def _record_heartbeat(
        self,
        organisation_id: UUID,
        *,
        status: str,
        success: bool = False,
        error_type: str | None = None,
    ) -> None:
        recorder = getattr(self._processor, "record_worker_heartbeat", None)
        if not callable(recorder):
            return
        snapshot = self.status()
        payload: dict[str, Any] = {
            "organisation_id": organisation_id,
            "worker_id": self.worker_id,
            "status": status,
            "started_at": self._started_at or datetime.now(UTC),
            "last_poll_at": self._last_poll_at or datetime.now(UTC),
            "last_success_at": (
                datetime.now(UTC) if success else self._last_success_at
            ),
            "counts": {
                "polls": snapshot["polls"],
                "claimed": snapshot["claimed"],
                "delivered": snapshot["delivered"],
                "failed": snapshot["failed"],
                "dead": snapshot["dead"],
                "lost_lease": snapshot["lost_lease"],
                "released": snapshot["released"],
                "tenant_failures": snapshot["tenant_failures"],
                "discovery_failures": snapshot["discovery_failures"],
            },
            "last_error_type": error_type,
        }
        try:
            recorder(**payload)
        except Exception as error:
            logger.warning(
                "worker_heartbeat_failed",
                organisation_id=str(organisation_id),
                error_type=type(error).__name__,
            )

    def status(self) -> dict[str, Any]:
        with self._lock:
            counters = _Counters(**vars(self._counters))
            started, last_poll, last_success = (
                self._started_at,
                self._last_poll_at,
                self._last_success_at,
            )
            running = self._running
        healthy = False
        if running and last_success is not None and not self._stop.is_set():
            age = (datetime.now(UTC) - last_success).total_seconds()
            healthy = age <= max(3 * self.config.poll_interval_seconds, 30.0)
        return {
            "status": "running" if running else "stopped",
            "healthy": healthy,
            "worker_id": self.worker_id,
            "started_at": started.isoformat() if started else None,
            "last_poll_at": last_poll.isoformat() if last_poll else None,
            "last_successful_poll_at": last_success.isoformat() if last_success else None,
            "poll_interval_seconds": self.config.poll_interval_seconds,
            "batch_size": self.config.batch_size,
            "concurrency": self.config.concurrency,
            "lease_seconds": self.config.lease_seconds,
            **vars(counters),
        }
    def write_health_file(self, path: str | None = None) -> None:
        target = path or self.config.health_file
        if not target:
            return
        payload = {**self.status(), "written_at": datetime.now(UTC).isoformat()}
        tmp = Path(target).with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        tmp.replace(target)
    def request_stop(self) -> None:
        self._stop.set()
    @property
    def stop_requested(self) -> bool:
        return self._stop.is_set()
    def _executor_or_create(self) -> ThreadPoolExecutor:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self.config.concurrency, thread_name_prefix="opspilot-worker"
            )
        return self._executor
    def _attempt_one(self, claimed: ClaimedDelivery) -> str:
        with self._lock:
            self._counters.in_flight += 1
        try:
            if self._stop.is_set():
                try:
                    self._processor.release_claimed(claimed)
                except Exception as error:
                    logger.warning(
                        "worker_release_failed",
                        organisation_id=str(claimed.organisation_id),
                        delivery_id=str(claimed.delivery_id),
                        error_type=type(error).__name__,
                    )
                return "released"
            return self._processor.attempt_claimed(claimed)
        finally:
            with self._lock:
                self._counters.in_flight -= 1
    def _record_outcome(self, outcome: str) -> None:
        with self._lock:
            if outcome in ("delivered", "failed", "dead", "lost_lease", "released"):
                setattr(self._counters, outcome, getattr(self._counters, outcome) + 1)
    def run_once(self) -> PollSummary:
        summary = PollSummary()
        with self._lock:
            self._counters.polls += 1
            self._last_poll_at = datetime.now(UTC)
        try:
            tenants: list[UUID] = list(self._discover())
        except Exception as error:
            summary.discovery_failed = True
            with self._lock:
                self._counters.discovery_failures += 1
            logger.warning("worker_discovery_failed", error_type=type(error).__name__)
            return summary
        summary.tenants_seen = len(tenants)
        executor = self._executor_or_create()
        for organisation_id in tenants:
            if self._stop.is_set():
                break
            self._seen_tenants.add(organisation_id)
            try:
                claimed_rows = self._processor.claim_due_deliveries(
                    organisation_id=organisation_id,
                    worker_id=self.worker_id,
                    lease_seconds=self.config.lease_seconds,
                    limit=self.config.batch_size,
                )
            except Exception as error:
                summary.tenants_failed += 1
                with self._lock:
                    self._counters.tenant_failures += 1
                logger.warning(
                    "worker_tenant_unavailable",
                    organisation_id=str(organisation_id),
                    error_type=type(error).__name__,
                )
                self._record_heartbeat(
                    organisation_id,
                    status="error",
                    error_type=type(error).__name__,
                )
                continue
            summary.claimed += len(claimed_rows)
            with self._lock:
                self._counters.claimed += len(claimed_rows)
            futures = [executor.submit(self._attempt_one, c) for c in claimed_rows]
            for future in futures:
                try:
                    outcome = future.result()
                except Exception as error:
                    summary.failed += 1
                    self._record_outcome("failed")
                    logger.warning("worker_delivery_failed", error_type=type(error).__name__)
                    continue
                if outcome == "delivered":
                    summary.delivered += 1
                elif outcome == "dead":
                    summary.dead += 1
                elif outcome == "lost_lease":
                    summary.lost_lease += 1
                elif outcome == "released":
                    summary.released += 1
                else:
                    summary.failed += 1
                recorded = (
                    outcome
                    if outcome in ("delivered", "dead", "lost_lease", "released")
                    else "failed"
                )
                self._record_outcome(recorded)
            self._record_heartbeat(
                organisation_id,
                status="stopped" if self._stop.is_set() else (
                    "running" if self._running else "idle"
                ),
                success=True,
            )
        with self._lock:
            self._last_success_at = datetime.now(UTC)
        logger.info("worker_poll_complete", **summary.as_dict())
        return summary
    def run(self, *, max_polls: int | None = None) -> int:
        """Poll until stopped (or max_polls). Returns polls executed."""
        with self._lock:
            self._started_at = datetime.now(UTC)
            self._running = True
        polls = 0
        try:
            while not self._stop.is_set():
                self.run_once()
                polls += 1
                self.write_health_file()
                if max_polls is not None and polls >= max_polls:
                    break
                if self._stop.wait(self.config.poll_interval_seconds):
                    break
        finally:
            with self._lock:
                self._running = False
            for organisation_id in list(self._seen_tenants):
                self._record_heartbeat(organisation_id, status="stopped")
            if self._executor is not None:
                self._executor.shutdown(wait=True, cancel_futures=True)
                self._executor = None
            self.write_health_file()
            if self._on_dispose is not None:
                try:
                    self._on_dispose()
                except Exception as error:
                    logger.warning("worker_dispose_failed", error_type=type(error).__name__)
            logger.info("worker_stopped", polls=polls)
        return polls

def build_worker(settings: Any | None = None) -> BackgroundWorker:
    """Wire the production worker from settings (control-plane discovery)."""
    from .config import get_settings
    from .dependencies import (
        get_email_store,
        get_integrations_store,
        get_scheduled_reports_store,
    )
    from .tenant_routing import get_tenant_resolver
    resolved = settings or get_settings()
    resolver = get_tenant_resolver()
    processor = CompositeProcessor(
        [get_integrations_store(), get_email_store(), get_scheduled_reports_store()]
    )
    config = WorkerConfig.from_settings(resolved)
    def on_dispose() -> None:
        dispose = getattr(resolver, "dispose_all", None)
        if callable(dispose):
            dispose()
    return BackgroundWorker(
        processor,
        resolver.list_active_tenant_ids,
        config=config,
        on_dispose=on_dispose,
    )

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="opspilot-worker")
    parser.add_argument("--once", action="store_true", help="run a single poll cycle and exit")
    args = parser.parse_args(argv)
    from .config import get_settings
    from .logging_config import configure_logging
    settings = get_settings()
    configure_logging(settings.log_level)
    worker = build_worker(settings)
    def _signal_handler(_signum: int, _frame: Any) -> None:
        logger.info("worker_stop_requested")
        worker.request_stop()
    try:
        signal.signal(signal.SIGTERM, _signal_handler)
        signal.signal(signal.SIGINT, _signal_handler)
    except ValueError:
        pass
    logger.info(
        "worker_started",
        poll_interval_seconds=worker.config.poll_interval_seconds,
        concurrency=worker.config.concurrency,
        batch_size=worker.config.batch_size,
        lease_seconds=worker.config.lease_seconds,
    )
    if args.once:
        summary = worker.run_once()
        worker.write_health_file()
        return 1 if summary.discovery_failed else 0
    worker.run()
    return 0

if __name__ == "__main__":
    sys.exit(main())
