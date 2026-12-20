# Linux Collector Prototype — Installation and Operation

This procedure is for a disposable Linux test host only. It is not a production release or signed installer.

## Requirements

- Linux with systemd.
- Python 3.11 or newer.
- Outbound HTTPS access to the OpsPilot API.
- A monitoring source created for the target OpsPilot service by an authorised administrator.

## Prepare the service account and directories

Run as an administrator:

```sh
useradd --system --home /var/lib/opscollector --shell /usr/sbin/nologin collector
install -d -o root -g collector -m 0750 /opt/opscollector
install -d -o root -g collector -m 0750 /etc/opscollector
install -d -o collector -g collector -m 0750 /var/lib/opscollector
```

Install the standalone module and example configuration:

```sh
install -o root -g root -m 0644 apps/api/opspilot_api/collector.py /opt/opscollector/collector.py
install -o root -g collector -m 0640 collector-config.toml /etc/opscollector/collector.toml
install -o root -g root -m 0644 linux-collector.service /etc/systemd/system/opspilot-collector.service
```

Edit `/etc/opscollector/collector.toml` and set the real HTTPS API base URL and service UUID. Do not put the token in this file.

## Provision the existing monitoring-source credential

In OpsPilot, create an ingestion source for the intended service using the existing authenticated administration workflow. Copy its one-time token into the dedicated file:

```sh
install -o collector -g collector -m 0600 /dev/null /etc/opscollector/ingestion-token
editor /etc/opscollector/ingestion-token
chown collector:collector /etc/opscollector/ingestion-token
chmod 0600 /etc/opscollector/ingestion-token
```

The source token is bound by OpsPilot to one service and tenant. The collector does not submit tenant identity. Rotate or revoke the source in OpsPilot if the token is exposed or the collector is decommissioned. After replacing a rotated token file, restart the collector service so it reloads the credential.

## Validate and start

```sh
sudo -u collector /usr/bin/python3 /opt/opscollector/collector.py --config /etc/opscollector/collector.toml --once
systemd-analyze verify /etc/systemd/system/opspilot-collector.service
systemctl daemon-reload
systemctl enable --now opspilot-collector.service
systemctl status opspilot-collector.service
journalctl -u opspilot-collector.service -f
```

The `--once` command validates configuration, token permissions, collection and one delivery cycle. It will send real events to the configured OpsPilot service; use a disposable service and source for this test.

## Stop and remove

```sh
systemctl disable --now opspilot-collector.service
rm /etc/systemd/system/opspilot-collector.service
systemctl daemon-reload
```

Revoke the monitoring source in OpsPilot. Remove the token and state directory only after preserving any queued events required for investigation. This prototype does not provide an automated installer or upgrade/rollback workflow.

## Operational notes

- The SQLite outbox is bounded to 1,000 queued events. When full, new events are rejected and an error is logged; older queued events are not silently discarded.
- Delivery uses verified HTTPS and refuses redirects.
- A 401 indicates an invalid or revoked source token. Correct the source in OpsPilot and replace the local token file with mode 0600.
- The sample config probes local endpoints and systemd units; adjust these to the disposable host before testing.
- No inbound network port is opened by the collector.
