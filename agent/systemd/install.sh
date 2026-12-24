#!/bin/bash
set -euo pipefail

fail() {
    echo "$*" >&2
    exit 1
}

(( EUID == 0 )) || fail "Run as root to manage the systemd agent."
action=${1:-install}
case "$action" in
    install|setup|update|uninstall) ;;
    *) fail "Usage: sudo $0 [install|setup|update|uninstall]" ;;
esac

agent_dir=$(cd -- "$(dirname -- "$0")/.." && pwd)
agent_root=/opt/orca-agent
venv=$agent_root/.venv
launcher=/usr/local/sbin/orca-agent
service=orca-agent.service
unit_dir=/etc/systemd/system
policy=/etc/sudoers.d/orca-agent
installed_files=("$unit_dir/$service" "$unit_dir/orca-attempt@.service" "$policy" "$launcher")

exec 9>/run/orca-agent-maintenance.lock
flock -n 9 || fail "Another agent maintenance command is running."

resume_agent=false
backup=
replacing=false
old_venv=false
sudoers=

restore_installation() {
    local file
    for file in "${installed_files[@]}"; do
        if [[ -e "$backup$file" ]]; then
            cp -a --remove-destination -- "$backup$file" "$file" || return
        else
            rm -f -- "$file" || return
        fi
    done
    if [[ -e "$backup/.venv" || -L "$backup/.venv" ]]; then
        rm -rf -- "$venv" || return
        mv -- "$backup/.venv" "$venv" || return
    elif ! $old_venv; then
        rm -rf -- "$venv" || return
    fi
    systemctl daemon-reload
}

cleanup() {
    local result=$?
    if $replacing && ! restore_installation; then
        echo "Agent update rollback failed. Any remaining backup files are in $backup." >&2
        exit 1
    fi
    if [[ -n "$backup" ]]; then rm -rf -- "$backup"; fi
    if [[ -n "$sudoers" ]]; then rm -f -- "$sudoers"; fi
    if $resume_agent; then
        systemctl start "$service" || exit 1
    fi
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

stop_agent() {
    local state
    state=$(systemctl show "$service" --property=ActiveState --value)
    case "$state" in
        active|activating|reloading) resume_agent=true ;;
    esac
    systemctl stop "$service"
}

check_idle() {
    local units jobs journal=/var/lib/orca-agent/state.sqlite3
    units=$(systemctl list-units 'orca-attempt@*.service' --state=active,activating,deactivating,reloading --no-legend --no-pager --plain)
    jobs=$(systemctl list-jobs 'orca-attempt@*.service' --no-legend --no-pager)
    [[ -z "$units$jobs" ]] || fail "An ORCA attempt is still running. Wait for it to finish."
    if [[ -e "$journal" ]]; then
        runuser -u orca-agent -- python3.13 -I - "$journal" <<'PYTHON'
from pathlib import Path
import sqlite3
import sys

journal = Path(sys.argv[1]).as_uri()
with sqlite3.connect(f"{journal}?mode=ro", uri=True) as db:
    attempt = db.execute("SELECT attempt_id FROM local_attempt WHERE state != 'closed'").fetchone()
if attempt:
    sys.exit(f"Attempt {attempt[0]} is unfinished. Wait for the agent to finish sending results.")
PYTHON
    fi
}

installed=false
if [[ -f "$unit_dir/$service" ]]; then installed=true; fi
if [[ "$action" == update ]] && ! $installed; then
    fail "No installed agent found. Run sudo ./setup agent to install it."
fi

if $installed; then stop_agent; fi
if $installed || [[ "$action" == uninstall ]]; then check_idle; fi

if [[ "$action" == uninstall ]]; then
    if $installed; then systemctl disable "$service"; fi
    resume_agent=false
    rm -f -- "${installed_files[@]}"
    systemctl daemon-reload
    rm -rf -- "$venv"
    echo "Agent uninstalled. Configuration and journal kept in /etc/orca-agent and /var/lib/orca-agent."
    exit 0
fi

getent passwd orca-agent >/dev/null || useradd --system --home-dir /var/lib/orca-agent --shell /usr/sbin/nologin orca-agent
getent passwd orca-exec >/dev/null || useradd --system --no-create-home --shell /usr/sbin/nologin orca-exec
install -d -m 0700 -o orca-agent -g orca-agent /var/lib/orca-agent /var/lib/orca-agent/attempts /etc/orca-agent
install -d -m 0755 -o root -g root "$agent_root"

sudoers=$(mktemp)
cat > "$sudoers" <<'SUDOERS'
orca-agent ALL=(root) NOPASSWD: /opt/orca-agent/.venv/bin/python -I -m orca_agent.runner control start *, /opt/orca-agent/.venv/bin/python -I -m orca_agent.runner control stop *
SUDOERS
visudo -cf "$sudoers"

if $installed; then
    backup=$(mktemp -d "$agent_root/.previous.XXXXXX")
    for file in "${installed_files[@]}"; do
        if [[ -e "$file" ]]; then
            install -d -- "$(dirname -- "$backup$file")"
            cp -a -- "$file" "$backup$file"
        fi
    done
    if [[ -e "$venv" || -L "$venv" ]]; then old_venv=true; fi
    replacing=true
    if $old_venv; then mv -- "$venv" "$backup/.venv"; fi
fi

# A non-editable install keeps the privileged helper outside the source checkout.
python3.13 -m venv "$venv"
UV_PROJECT_ENVIRONMENT=$venv uv sync --project "$agent_dir" --locked --no-dev --no-editable --reinstall-package orca-agent
"$venv/bin/orca-agent" --version
install -m 0644 "$agent_dir/systemd/$service" "$unit_dir/"
install -m 0644 "$agent_dir/systemd/orca-attempt@.service" "$unit_dir/"
install -m 0440 "$sudoers" "$policy"
install -m 0755 "$agent_dir/systemd/orca-agent" "$launcher"
systemctl daemon-reload
replacing=false

if [[ "$action" == setup ]] && { ! $installed || [[ ! -f /etc/orca-agent/agent.toml ]]; }; then
    "$launcher" setup
    resume_agent=false
fi
