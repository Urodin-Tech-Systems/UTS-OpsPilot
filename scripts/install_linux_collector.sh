#!/usr/bin/env bash
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this installer as root (sudo)." >&2
  exit 1
fi

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="/usr/bin/python3"
INSTALL_DIR="/opt/opscollector"
CONFIG_DIR="/etc/opscollector"
STATE_DIR="/var/lib/opscollector"
SERVICE_FILE="/etc/systemd/system/opspilot-collector.service"

if ! "${PYTHON_BIN}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 or newer is required." >&2
  exit 1
fi

if ! getent passwd collector >/dev/null; then
  useradd --system --home-dir "${STATE_DIR}" --shell /usr/sbin/nologin collector
fi

install -d -o root -g root -m 0755 "${INSTALL_DIR}"
install -d -o root -g collector -m 0750 "${CONFIG_DIR}"
install -d -o collector -g collector -m 0700 "${STATE_DIR}"
install -o root -g root -m 0644 "${SOURCE_ROOT}/apps/api/opspilot_api/collector.py" "${INSTALL_DIR}/collector.py"
install -o root -g root -m 0644 "${SOURCE_ROOT}/linux-collector.service" "${SERVICE_FILE}"

if [[ ! -f "${CONFIG_DIR}/collector.toml" ]]; then
  install -o root -g collector -m 0640 "${SOURCE_ROOT}/collector-config.toml" "${CONFIG_DIR}/collector.toml"
else
  echo "Preserving existing ${CONFIG_DIR}/collector.toml"
fi

if [[ ! -f "${CONFIG_DIR}/ingestion-token" ]]; then
  install -o collector -g collector -m 0600 /dev/null "${CONFIG_DIR}/ingestion-token"
  echo "Created empty credential file. Populate it with the one-time monitoring-source token."
else
  echo "Preserving existing collector credential file."
fi

systemctl daemon-reload
echo "Installed OpsPilot collector files."
echo "Edit ${CONFIG_DIR}/collector.toml and populate ${CONFIG_DIR}/ingestion-token."
echo "Validate with: sudo -u collector ${PYTHON_BIN} ${INSTALL_DIR}/collector.py --config ${CONFIG_DIR}/collector.toml --once"
echo "Start with: systemctl enable --now opspilot-collector.service"
