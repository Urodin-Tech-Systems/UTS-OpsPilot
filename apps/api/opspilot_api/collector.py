"""OpsPilot customer-hosted Linux collector prototype.

The collector uses an existing OpsPilot monitoring source token. That token is
bound server-side to exactly one service and tenant; tenant identity is never
accepted from this process or included in the ingestion payload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import signal
import socket
import sqlite3
import ssl
import stat
import subprocess
import threading
import time
import tomllib
import urllib.error
import urllib.request
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

LOG = logging.getLogger("opspilot.collector")
COLLECTOR_VERSION = "0.2.0"
MAX_PAYLOAD_BYTES = 16_384
MAX_QUEUE_ROWS = 1_000
TOKEN_HEADER = "x-opspilot-ingestion-token"
SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_.@:-]{1,128}$")


@dataclass(frozen=True)
class Observation:
    metric: str
    target: str
    value: float | int | str | None
    unit: str
    severity: str
    observed_at: datetime

    def event(self, collector_id: str) -> dict[str, Any]:
        stamp = (
            self.observed_at.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
        )
        identity = (
            f"{collector_id}|{self.metric}|{self.target}|{stamp}|{self.value}|{self.severity}"
        )
        event_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        value = "unavailable" if self.value is None else str(self.value)
        message = (
            f"collector={collector_id} version={COLLECTOR_VERSION} metric={self.metric} "
            f"target={self.target} value={value} unit={self.unit}"
        )
        return {
            "source_event_id": event_id,
            "event_type": "alert" if self.severity != "ok" else "heartbeat",
            "severity": self.severity,
            "occurred_at": stamp,
            "message": message[:1000],
        }


@dataclass(frozen=True)
class CollectorConfig:
    collector_id: str
    api_base_url: str
    service_id: str
    token_file: Path
    queue_file: Path
    interval_seconds: int
    timeout_seconds: float
    cpu_warning_percent: float
    cpu_critical_percent: float
    memory_warning_percent: float
    memory_critical_percent: float
    filesystem_warning_percent: float
    filesystem_critical_percent: float
    filesystem_paths: tuple[str, ...]
    systemd_services: tuple[str, ...]
    http_endpoints: tuple[str, ...]
    tcp_endpoints: tuple[tuple[str, int], ...]


def load_config(path: Path) -> CollectorConfig:
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    item = raw.get("collector")
    if not isinstance(item, dict):
        raise ValueError("Missing [collector] configuration section")
    collector_id = str(item.get("collector_id", "")).strip()
    if not collector_id or len(collector_id) > 128:
        raise ValueError("collector_id must contain 1-128 characters")
    api_base_url = str(item.get("api_base_url", "")).rstrip("/")
    parsed = urlsplit(api_base_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "api_base_url must be an HTTPS origin/base path without credentials, query or fragment"
        )
    service_id = str(item.get("service_id", ""))
    UUID(service_id)
    interval = int(item.get("interval_seconds", 60))
    timeout = float(item.get("timeout_seconds", 5))
    if not 10 <= interval <= 3600:
        raise ValueError("interval_seconds must be between 10 and 3600")
    if not 1 <= timeout <= 30:
        raise ValueError("timeout_seconds must be between 1 and 30")
    thresholds = item.get("thresholds", {})

    def threshold(name: str, default: float) -> float:
        value = float(thresholds.get(name, default))
        if not 0 <= value <= 100:
            raise ValueError(f"{name} must be between 0 and 100")
        return value

    tcp = []
    for endpoint in item.get("tcp_endpoints", []):
        host, port = str(endpoint["host"]), int(endpoint["port"])
        if not host or not 1 <= port <= 65535:
            raise ValueError("Invalid TCP endpoint")
        tcp.append((host, port))
    for service in item.get("systemd_services", []):
        if not SERVICE_NAME_RE.fullmatch(str(service)):
            raise ValueError(f"Invalid systemd unit name: {service!r}")
    http = tuple(str(value) for value in item.get("http_endpoints", []))
    for endpoint in http:
        parsed_endpoint = urlsplit(endpoint)
        if (
            parsed_endpoint.scheme not in {"http", "https"}
            or not parsed_endpoint.hostname
            or parsed_endpoint.username
            or parsed_endpoint.password
        ):
            raise ValueError(f"Invalid HTTP probe URL: {endpoint!r}")
    return CollectorConfig(
        collector_id=collector_id,
        api_base_url=api_base_url,
        service_id=service_id,
        token_file=Path(item["token_file"]),
        queue_file=Path(item.get("queue_file", "/var/lib/opscollector/queue.sqlite3")),
        interval_seconds=interval,
        timeout_seconds=timeout,
        cpu_warning_percent=threshold("cpu_warning_percent", 80),
        cpu_critical_percent=threshold("cpu_critical_percent", 95),
        memory_warning_percent=threshold("memory_warning_percent", 85),
        memory_critical_percent=threshold("memory_critical_percent", 95),
        filesystem_warning_percent=threshold("filesystem_warning_percent", 85),
        filesystem_critical_percent=threshold("filesystem_critical_percent", 95),
        filesystem_paths=tuple(str(value) for value in item.get("filesystem_paths", ["/"])),
        systemd_services=tuple(str(value) for value in item.get("systemd_services", [])),
        http_endpoints=http,
        tcp_endpoints=tuple(tcp),
    )


def read_token(path: Path) -> str:
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
        metadata = os.fstat(handle.fileno())
        if os.name == "posix":
            if not stat.S_ISREG(metadata.st_mode):
                raise PermissionError("Collector credential must be a regular file")
            if metadata.st_uid != os.geteuid():
                raise PermissionError("Collector credential must be owned by the collector account")
            if metadata.st_mode & 0o077:
                raise PermissionError(
                    "Collector token file must not be accessible by group or others (chmod 600)"
                )
        token = handle.read().strip()
    if not token.startswith("opspilot_ing_") or len(token) < 24:
        raise ValueError("Collector token file does not contain a valid OpsPilot ingestion token")
    return token


def _read_cpu() -> tuple[int, int]:
    with Path("/proc/stat").open(encoding="ascii") as handle:
        parts = handle.readline().split()
    if not parts or parts[0] != "cpu" or len(parts) < 5:
        raise ValueError("Unsupported /proc/stat CPU format")
    values = [int(value) for value in parts[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle


def cpu_percent(sample_seconds: float = 0.1) -> float:
    total_before, idle_before = _read_cpu()
    time.sleep(sample_seconds)
    total_after, idle_after = _read_cpu()
    total_delta, idle_delta = total_after - total_before, idle_after - idle_before
    if total_delta <= 0:
        return 0.0
    return round(max(0.0, min(100.0, (1 - idle_delta / total_delta) * 100)), 2)


def memory_percent() -> float:
    values: dict[str, int] = {}
    with Path("/proc/meminfo").open(encoding="ascii") as handle:
        for line in handle:
            key, _, rest = line.partition(":")
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(rest.strip().split()[0])
    total, available = values.get("MemTotal", 0), values.get("MemAvailable", 0)
    if "MemAvailable" not in values or total <= 0 or available < 0 or available > total:
        raise ValueError("Invalid /proc/meminfo values")
    return round((total - available) / total * 100, 2)


def _severity(value: float, warning: float, critical: float) -> str:
    if value >= critical:
        return "critical"
    if value >= warning:
        return "warning"
    return "ok"


def collect(config: CollectorConfig) -> list[Observation]:
    now = datetime.now(UTC)
    observations: list[Observation] = []
    try:
        value = cpu_percent()
        observations.append(
            Observation(
                "cpu_usage",
                "host",
                value,
                "%",
                _severity(value, config.cpu_warning_percent, config.cpu_critical_percent),
                now,
            )
        )
    except (OSError, ValueError) as exc:
        LOG.warning("cpu_collection_failed: %s", type(exc).__name__)
    try:
        value = memory_percent()
        observations.append(
            Observation(
                "memory_usage",
                "host",
                value,
                "%",
                _severity(value, config.memory_warning_percent, config.memory_critical_percent),
                now,
            )
        )
    except (OSError, ValueError) as exc:
        LOG.warning("memory_collection_failed: %s", type(exc).__name__)
    try:
        load = os.getloadavg()
        for period, value in zip(("1m", "5m", "15m"), load, strict=True):
            observations.append(
                Observation("load_average", period, round(value, 2), "load", "ok", now)
            )
    except (AttributeError, OSError):
        LOG.info("load_average_not_available")
    import shutil

    for mount in config.filesystem_paths:
        try:
            usage = shutil.disk_usage(mount)
            percent = round(usage.used / usage.total * 100, 2) if usage.total else 0.0
            observations.append(
                Observation(
                    "filesystem_usage",
                    mount,
                    percent,
                    "%",
                    _severity(
                        percent,
                        config.filesystem_warning_percent,
                        config.filesystem_critical_percent,
                    ),
                    now,
                )
            )
        except OSError as exc:
            LOG.warning(
                "filesystem_collection_failed target=%s error=%s", mount, type(exc).__name__
            )
    for unit in config.systemd_services:
        try:
            result = subprocess.run(
                ["systemctl", "show", "--property=ActiveState", "--value", unit],
                check=False,
                capture_output=True,
                text=True,
                timeout=config.timeout_seconds,
            )
            state = result.stdout.strip().lower() if result.returncode == 0 else "unknown"
            severity = "ok" if state == "active" else "critical"
            observations.append(
                Observation("systemd_service_state", unit, state or "unknown", "", severity, now)
            )
        except (OSError, subprocess.TimeoutExpired):
            observations.append(
                Observation("systemd_service_state", unit, "unknown", "", "critical", now)
            )
    for url in config.http_endpoints:
        started = time.monotonic()
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "OpsPilot-Collector/0.1"})
            with urllib.request.urlopen(
                request, timeout=config.timeout_seconds, context=ssl.create_default_context()
            ) as response:
                latency = round((time.monotonic() - started) * 1000, 2)
                severity = "ok" if 200 <= response.status < 400 else "warning"
                observations.append(
                    Observation("http_endpoint_latency", url, latency, "ms", severity, now)
                )
        except (urllib.error.URLError, TimeoutError, OSError):
            observations.append(
                Observation("http_endpoint_latency", url, None, "ms", "critical", now)
            )
    for host, port in config.tcp_endpoints:
        started = time.monotonic()
        try:
            with socket.create_connection((host, port), timeout=config.timeout_seconds):
                latency = round((time.monotonic() - started) * 1000, 2)
            observations.append(
                Observation("tcp_reachability", f"{host}:{port}", latency, "ms", "ok", now)
            )
        except OSError:
            observations.append(
                Observation("tcp_reachability", f"{host}:{port}", None, "ms", "critical", now)
            )
    observations.append(
        Observation("collector_heartbeat", config.collector_id, 1, "heartbeat", "ok", now)
    )
    return observations


class CredentialRejected(RuntimeError):
    """The server rejected this collector credential; stop instead of retrying."""


class PermanentDeliveryError(RuntimeError):
    """The server rejected an event that will not succeed unchanged."""


class EventSpool:
    """Small durable SQLite outbox; refuses new rows rather than growing without bound."""

    def __init__(self, path: Path, max_rows: int = MAX_QUEUE_ROWS) -> None:
        self.path = path
        self.max_rows = max_rows
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connect().close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS pending_events ("
            "source_event_id TEXT PRIMARY KEY, payload TEXT NOT NULL, "
            "attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL, "
            "state TEXT NOT NULL DEFAULT 'pending', last_error TEXT)"
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(pending_events)")}
        if "state" not in columns:
            connection.execute(
                "ALTER TABLE pending_events ADD COLUMN state TEXT NOT NULL DEFAULT 'pending'"
            )
        if "last_error" not in columns:
            connection.execute("ALTER TABLE pending_events ADD COLUMN last_error TEXT")
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.commit()
        if os.name == "posix":
            os.chmod(self.path, 0o600)
        return connection

    def enqueue(self, payload: dict[str, Any]) -> bool:
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        if len(encoded.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("Monitoring event exceeds the ingestion body limit")
        with closing(self._connect()) as db, db:
            exists = db.execute(
                "SELECT 1 FROM pending_events WHERE source_event_id=?",
                (payload["source_event_id"],),
            ).fetchone()
            if exists:
                return False
            count = db.execute("SELECT count(*) FROM pending_events").fetchone()[0]
            if count >= self.max_rows:
                raise OverflowError("Collector outbox is full; refusing to discard queued events")
            db.execute(
                "INSERT INTO pending_events(source_event_id,payload,next_attempt) VALUES(?,?,?)",
                (payload["source_event_id"], encoded, time.time()),
            )
        return True

    def due(self, limit: int = 50) -> list[tuple[str, str, int]]:
        with closing(self._connect()) as db, db:
            return db.execute(
                "SELECT source_event_id,payload,attempts FROM pending_events "
                "WHERE next_attempt<=? AND state='pending' ORDER BY next_attempt LIMIT ?",
                (time.time(), limit),
            ).fetchall()

    def delivered(self, event_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM pending_events WHERE source_event_id=?", (event_id,))

    def defer(self, event_id: str, attempts: int, *, retry_after: float | None = None) -> None:
        delay = (
            min(900, max(1, retry_after))
            if retry_after is not None
            else min(300, 2 ** min(attempts, 8))
        )
        next_attempt = time.time() + delay
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE pending_events SET attempts=?,next_attempt=?,last_error=NULL "
                "WHERE source_event_id=?",
                (attempts + 1, next_attempt, event_id),
            )

    def dead_letter(self, event_id: str, reason: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute(
                "UPDATE pending_events SET state='dead_letter',last_error=? "
                "WHERE source_event_id=?",
                (reason[:120], event_id),
            )

    def counts(self) -> tuple[int, int]:
        with closing(self._connect()) as db, db:
            row = db.execute(
                "SELECT count(*), count(*) FILTER (WHERE state='dead_letter') FROM pending_events"
            ).fetchone()
        return int(row[0]), int(row[1])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class IngestionClient:
    def __init__(self, config: CollectorConfig, token: str) -> None:
        self.config = config
        self.token = token
        self.retry_after: float | None = None
        self.url = f"{config.api_base_url}/services/{config.service_id}/monitoring-events"
        self.opener = urllib.request.build_opener(
            NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context())
        )

    def send(self, payload: dict[str, Any]) -> bool:
        self.retry_after = None
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        if len(body) > MAX_PAYLOAD_BYTES:
            raise ValueError("Monitoring event exceeds ingestion body limit")
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", TOKEN_HEADER: self.token},
        )
        try:
            with self.opener.open(request, timeout=self.config.timeout_seconds) as response:
                if response.status != 202:
                    raise RuntimeError(f"Unexpected ingestion status: {response.status}")
                result = json.loads(response.read(4096) or b"{}")
                return bool(result.get("duplicate", False))
        except urllib.error.HTTPError as exc:
            if exc.code in {301, 302, 303, 307, 308}:
                raise RuntimeError(
                    "Ingestion endpoint redirect refused; check configured API URL"
                ) from None
            if exc.code in {401, 403}:
                raise CredentialRejected(
                    "OpsPilot rejected the collector credential (invalid, revoked or disabled)"
                ) from None
            if exc.code in {400, 413, 422}:
                raise PermanentDeliveryError(
                    f"OpsPilot rejected the monitoring event (HTTP {exc.code})"
                ) from None
            if exc.code == 429 or 500 <= exc.code <= 599:
                retry_header = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    self.retry_after = float(retry_header) if retry_header else None
                except ValueError:
                    self.retry_after = None
                raise
            raise


def run_once(
    config: CollectorConfig, spool: EventSpool, client: IngestionClient
) -> tuple[int, int]:
    queued = 0
    for observation in collect(config):
        try:
            if spool.enqueue(observation.event(config.collector_id)):
                queued += 1
        except OverflowError:
            LOG.error(
                "collector_outbox_full; event_not_queued metric=%s target=%s",
                observation.metric,
                observation.target,
            )
    delivered = 0
    for event_id, encoded, attempts in spool.due():
        try:
            client.send(json.loads(encoded))
            spool.delivered(event_id)
            delivered += 1
        except CredentialRejected:
            LOG.error("collector_credential_rejected; delivery_stopped")
            raise
        except PermanentDeliveryError as exc:
            LOG.error(
                "collector_event_dead_lettered event_id=%s reason=%s",
                event_id,
                str(exc),
            )
            spool.dead_letter(event_id, str(exc))
        except (OSError, TimeoutError, urllib.error.URLError, RuntimeError, ValueError) as exc:
            retry_after = getattr(client, "retry_after", None)
            LOG.warning(
                "collector_delivery_deferred event_id=%s error=%s", event_id, type(exc).__name__
            )
            spool.defer(event_id, attempts, retry_after=retry_after)
    return queued, delivered


def main() -> int:
    parser = argparse.ArgumentParser(description="OpsPilot Linux monitoring collector")
    parser.add_argument("--config", type=Path, default=Path("/etc/opscollector/collector.toml"))
    parser.add_argument("--once", action="store_true", help="collect and deliver one cycle")
    parser.add_argument(
        "--version", action="version", version=f"OpsPilot Collector {COLLECTOR_VERSION}"
    )
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        token = read_token(config.token_file)
        spool = EventSpool(config.queue_file)
        client = IngestionClient(config, token)
    except (OSError, ValueError, sqlite3.Error) as exc:
        LOG.error("collector_startup_failed error=%s", type(exc).__name__)
        return 2
    stop_event = threading.Event()

    def stop_handler(_signum, _frame):
        stop_event.set()

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    while not stop_event.is_set():
        started = time.monotonic()
        try:
            queued, delivered = run_once(config, spool, client)
        except CredentialRejected:
            return 2
        pending, dead_letter = spool.counts()
        LOG.info(
            "collector_cycle_complete queued=%d delivered=%d pending=%d dead_letter=%d",
            queued,
            delivered,
            pending,
            dead_letter,
        )
        if args.once:
            break
        remaining = max(0, config.interval_seconds - (time.monotonic() - started))
        stop_event.wait(remaining)
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=os.getenv("OPSPILOT_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(message)s",
    )
    raise SystemExit(main())
