from __future__ import annotations

import json
import sqlite3
import tempfile
import urllib.error
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from opspilot_api.collector import (
    CollectorConfig,
    CredentialRejected,
    EventSpool,
    IngestionClient,
    NoRedirect,
    Observation,
    PermanentDeliveryError,
    _severity,
    cpu_percent,
    load_config,
    memory_percent,
)


def config(tmp_path: Path, **overrides) -> CollectorConfig:
    values = {
        "collector_id": "test-host-01",
        "api_base_url": "https://ops.example.test/api",
        "service_id": str(uuid4()),
        "token_file": tmp_path / "token",
        "queue_file": tmp_path / "queue.sqlite3",
        "interval_seconds": 60,
        "timeout_seconds": 3.0,
        "cpu_warning_percent": 80.0,
        "cpu_critical_percent": 95.0,
        "memory_warning_percent": 85.0,
        "memory_critical_percent": 95.0,
        "filesystem_warning_percent": 85.0,
        "filesystem_critical_percent": 95.0,
        "filesystem_paths": ("/",),
        "systemd_services": (),
        "http_endpoints": (),
        "tcp_endpoints": (),
    }
    values.update(overrides)
    return CollectorConfig(**values)


def test_observation_maps_to_existing_ingestion_contract_without_tenant_id():
    observation = Observation(
        "cpu_usage",
        "host",
        44.5,
        "%",
        "ok",
        datetime(2026, 12, 20, 12, 0, tzinfo=UTC),
    )
    payload = observation.event("node-a")
    assert set(payload) == {"source_event_id", "event_type", "severity", "occurred_at", "message"}
    assert payload["event_type"] == "heartbeat"
    assert payload["severity"] == "ok"
    assert len(payload["source_event_id"]) == 64
    assert "tenant_id" not in payload
    assert "44.5" in payload["message"]


def test_observation_identity_is_deterministic():
    observed = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    first = Observation("cpu", "host", 10, "%", "ok", observed).event("node-a")
    second = Observation("cpu", "host", 10, "%", "ok", observed).event("node-a")
    assert first["source_event_id"] == second["source_event_id"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(79.9, "ok"), (80, "warning"), (94.9, "warning"), (95, "critical")],
)
def test_threshold_severity(value, expected):
    assert _severity(value, 80, 95) == expected


def test_cpu_percent_uses_delta_not_lifetime_counters(monkeypatch):
    samples = iter([(1000, 800), (1200, 900)])
    monkeypatch.setattr("opspilot_api.collector._read_cpu", lambda: next(samples))
    monkeypatch.setattr("opspilot_api.collector.time.sleep", lambda _seconds: None)
    assert cpu_percent() == 50.0


def test_cpu_percent_handles_no_counter_progress(monkeypatch):
    monkeypatch.setattr("opspilot_api.collector._read_cpu", lambda: (100, 80))
    monkeypatch.setattr("opspilot_api.collector.time.sleep", lambda _seconds: None)
    assert cpu_percent() == 0.0


def test_memory_percent_uses_memavailable(monkeypatch):
    class FakeFile:
        def __enter__(self):
            return iter(["MemTotal: 1000 kB\n", "MemAvailable: 250 kB\n"])

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(Path, "open", lambda *_args, **_kwargs: FakeFile())
    assert memory_percent() == 75.0


def test_memory_percent_rejects_missing_memavailable(monkeypatch):
    class FakeFile:
        def __enter__(self):
            return iter(["MemAvailable: 250 kB\n"])

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(Path, "open", lambda *_args, **_kwargs: FakeFile())
    with pytest.raises(ValueError):
        memory_percent()


def test_load_config_accepts_https_and_validates_thresholds(tmp_path):
    config_file = tmp_path / "collector.toml"
    config_file.write_text(
        f'''[collector]
collector_id = "edge-01"
api_base_url = "https://ops.example.test"
service_id = "{uuid4()}"
token_file = "{(tmp_path / "token").as_posix()}"
queue_file = "{(tmp_path / "queue.sqlite3").as_posix()}"
interval_seconds = 30
filesystem_paths = ["/", "/var"]
systemd_services = ["nginx.service"]
http_endpoints = ["https://status.example.test/health"]
tcp_endpoints = [{{ host = "127.0.0.1", port = 5432 }}]

[collector.thresholds]
cpu_warning_percent = 75
cpu_critical_percent = 92
''',
        encoding="utf-8",
    )
    loaded = load_config(config_file)
    assert loaded.interval_seconds == 30
    assert loaded.cpu_warning_percent == 75
    assert loaded.systemd_services == ("nginx.service",)
    assert loaded.tcp_endpoints == (("127.0.0.1", 5432),)


def test_config_rejects_plain_http_api(tmp_path):
    config_file = tmp_path / "collector.toml"
    config_file.write_text(
        f'''[collector]
collector_id = "edge-01"
api_base_url = "http://ops.example.test"
service_id = "{uuid4()}"
token_file = "{(tmp_path / "token").as_posix()}"
''',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="HTTPS"):
        load_config(config_file)


def test_config_rejects_invalid_systemd_unit(tmp_path):
    config_file = tmp_path / "collector.toml"
    config_file.write_text(
        f'''[collector]
collector_id = "edge-01"
api_base_url = "https://ops.example.test"
service_id = "{uuid4()}"
token_file = "{(tmp_path / "token").as_posix()}"
systemd_services = ["nginx; touch /tmp/pwned"]
''',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="systemd"):
        load_config(config_file)


def test_spool_persists_events_and_deduplicates(tmp_path):
    spool = EventSpool(tmp_path / "queue.sqlite3")
    payload = {"source_event_id": "event-1", "event_type": "heartbeat"}
    assert spool.enqueue(payload) is True
    assert spool.enqueue(payload) is False
    reopened = EventSpool(tmp_path / "queue.sqlite3")
    assert len(reopened.due()) == 1
    reopened.delivered("event-1")
    assert reopened.due() == []


def test_spool_is_bounded_and_does_not_drop_existing_events(tmp_path):
    spool = EventSpool(tmp_path / "queue.sqlite3", max_rows=1)
    spool.enqueue({"source_event_id": "one"})
    with pytest.raises(OverflowError):
        spool.enqueue({"source_event_id": "two"})
    assert [row[0] for row in spool.due()] == ["one"]


def test_spool_defers_failed_delivery(tmp_path, monkeypatch):
    spool = EventSpool(tmp_path / "queue.sqlite3")
    spool.enqueue({"source_event_id": "event-1"})
    monkeypatch.setattr("opspilot_api.collector.time.time", lambda: 1000.0)
    spool.defer("event-1", attempts=0)
    assert spool.due() == []
    with sqlite3.connect(spool.path) as db:
        attempts, next_attempt = db.execute(
            "SELECT attempts,next_attempt FROM pending_events WHERE source_event_id='event-1'"
        ).fetchone()
    assert attempts == 1
    assert next_attempt == 1001.0


def test_ingestion_client_posts_to_service_bound_endpoint():
    cfg = config(Path(tempfile.gettempdir()))
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    response = MagicMock()
    response.status = 202
    response.read.return_value = json.dumps({"duplicate": True}).encode()
    response.__enter__.return_value = response
    with patch.object(client.opener, "open", return_value=response) as opened:
        duplicate = client.send(
            {
                "source_event_id": "evt-1",
                "event_type": "heartbeat",
                "severity": "ok",
                "occurred_at": "2026-12-20T12:00:00Z",
                "message": "test",
            }
        )
    assert duplicate is True
    request = opened.call_args.args[0]
    assert request.full_url == f"{cfg.api_base_url}/services/{cfg.service_id}/monitoring-events"
    assert request.get_header("X-opspilot-ingestion-token") == "opspilot_ing_" + "x" * 32
    assert request.get_method() == "POST"
    assert opened.call_args.kwargs["timeout"] == cfg.timeout_seconds


def test_ingestion_client_rejects_redirects_without_following_them():
    cfg = config(Path(tempfile.gettempdir()))
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    assert any(isinstance(handler, NoRedirect) for handler in client.opener.handlers)


def test_ingestion_client_surfaces_revoked_token_without_exposing_secret():
    cfg = config(Path(tempfile.gettempdir()))
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    error = urllib.error.HTTPError(client.url, 401, "unauthorized", {}, None)
    with patch.object(client.opener, "open", side_effect=error):
        with pytest.raises(CredentialRejected, match="invalid, revoked or disabled"):
            client.send({"source_event_id": "evt-1"})


def test_token_file_rejects_weak_posix_permissions(tmp_path):
    from opspilot_api.collector import read_token

    token_path = tmp_path / "token"
    token_path.write_text("opspilot_ing_" + "x" * 32, encoding="utf-8")
    token_path.chmod(0o644)
    if __import__("os").name == "posix":
        with pytest.raises(PermissionError):
            read_token(token_path)


def test_token_file_accepts_valid_token(tmp_path):
    from opspilot_api.collector import read_token

    token_path = tmp_path / "token"
    token_path.write_text("opspilot_ing_" + "x" * 32, encoding="utf-8")
    token_path.chmod(0o600)
    assert read_token(token_path).startswith("opspilot_ing_")


def test_spool_dead_letters_permanent_rejections_without_requeue(tmp_path):
    spool = EventSpool(tmp_path / "queue.sqlite3")
    spool.enqueue({"source_event_id": "invalid-event"})
    spool.dead_letter("invalid-event", "HTTP 422 validation failed")
    assert spool.due() == []
    assert spool.counts() == (1, 1)


def test_ingestion_client_classifies_revocation_as_fatal(tmp_path):
    cfg = config(tmp_path)
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    error = urllib.error.HTTPError(client.url, 401, "unauthorized", {}, None)
    with patch.object(client.opener, "open", side_effect=error):
        with pytest.raises(CredentialRejected):
            client.send({"source_event_id": "revoked"})


def test_ingestion_client_classifies_invalid_event_as_permanent(tmp_path):
    cfg = config(tmp_path)
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    error = urllib.error.HTTPError(client.url, 422, "invalid", {}, None)
    with patch.object(client.opener, "open", side_effect=error):
        with pytest.raises(PermanentDeliveryError):
            client.send({"source_event_id": "invalid"})


def test_spool_schema_upgrades_existing_queue_in_place(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE pending_events (source_event_id TEXT PRIMARY KEY, "
            "payload TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, "
            "next_attempt REAL NOT NULL)"
        )
        db.execute(
            "INSERT INTO pending_events(source_event_id,payload,next_attempt) "
            "VALUES('legacy','{}',0)"
        )
    spool = EventSpool(path)
    assert spool.counts() == (1, 0)
    assert [row[0] for row in spool.due()] == ["legacy"]


def test_revoked_credential_keeps_queued_events_for_operator_action(tmp_path, monkeypatch):
    from opspilot_api.collector import run_once

    cfg = config(tmp_path)
    spool = EventSpool(cfg.queue_file)
    observed = Observation("cpu_usage", "host", 91.0, "%", "warning", datetime.now(UTC))
    monkeypatch.setattr("opspilot_api.collector.collect", lambda _cfg: [observed])
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    error = urllib.error.HTTPError(client.url, 401, "unauthorized", {}, None)
    with patch.object(client.opener, "open", side_effect=error):
        with pytest.raises(CredentialRejected):
            run_once(cfg, spool, client)
    pending, dead = spool.counts()
    assert pending == 1
    assert dead == 0


def test_retry_after_is_honoured_for_rate_limit(tmp_path):
    cfg = config(tmp_path)
    client = IngestionClient(cfg, "opspilot_ing_" + "x" * 32)
    error = urllib.error.HTTPError(client.url, 429, "rate limited", {"Retry-After": "17"}, None)
    with patch.object(client.opener, "open", side_effect=error):
        with pytest.raises(urllib.error.HTTPError):
            client.send({"source_event_id": "rate-limited"})
    assert client.retry_after == 17.0


@pytest.mark.skipif(__import__("os").name != "posix", reason="POSIX symlink semantics")
def test_token_file_rejects_symlinks(tmp_path):
    from opspilot_api.collector import read_token

    actual = tmp_path / "actual-token"
    actual.write_text("opspilot_ing_" + "x" * 32, encoding="utf-8")
    actual.chmod(0o600)
    link = tmp_path / "token-link"
    link.symlink_to(actual)
    with pytest.raises(OSError):
        read_token(link)


def test_collector_version_is_available():
    from opspilot_api.collector import COLLECTOR_VERSION

    assert COLLECTOR_VERSION
    assert len(COLLECTOR_VERSION.split(".")) == 3
