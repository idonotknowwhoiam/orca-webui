#!/bin/sh
set -eu
if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root to install systemd units and service accounts" >&2
    exit 1
fi
agent_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
getent passwd orca-agent >/dev/null || useradd --system --home-dir /var/lib/orca-agent --shell /usr/sbin/nologin orca-agent
getent passwd orca-exec >/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin orca-exec
install -d -m 0700 -o orca-agent -g orca-agent /var/lib/orca-agent /var/lib/orca-agent/attempts /etc/orca-agent
install -d -m 0755 -o root -g root /opt/orca-agent
# Upgrade code without modifying existing state or config. Non-editable install
# keeps the privileged helper outside an agent-writable source checkout.
python3.13 -m venv /opt/orca-agent/.venv
UV_PROJECT_ENVIRONMENT=/opt/orca-agent/.venv uv sync --project "$agent_dir" --locked --no-dev --no-editable --reinstall-package orca-agent
install -m 0644 "$agent_dir/systemd/orca-agent.service" /etc/systemd/system/
install -m 0644 "$agent_dir/systemd/orca-attempt@.service" /etc/systemd/system/
sudoers=$(mktemp)
trap 'rm -f "$sudoers"' EXIT
cat > "$sudoers" <<'SUDOERS'
orca-agent ALL=(root) NOPASSWD: /opt/orca-agent/.venv/bin/python -I -m orca_agent.runner control start *, /opt/orca-agent/.venv/bin/python -I -m orca_agent.runner control stop *
SUDOERS
visudo -cf "$sudoers"
install -m 0440 "$sudoers" /etc/sudoers.d/orca-agent
install -m 0755 "$agent_dir/systemd/orca-agent" /usr/local/sbin/orca-agent
systemctl daemon-reload
