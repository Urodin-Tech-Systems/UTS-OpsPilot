#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this uninstaller as root (sudo)." >&2
  exit 1
fi

systemctl disable --now opspilot-collector.service 2>/dev/null || true
rm -f /etc/systemd/system/opspilot-collector.service
systemctl daemon-reload
echo "Service unit removed. Configuration, credentials, queued events and service account were preserved."
echo "After revoking the source credential and exporting any required queued events, remove:"
echo "  /opt/opscollector"
echo "  /etc/opscollector"
echo "  /var/lib/opscollector"
echo "The collector account was deliberately not deleted automatically."
