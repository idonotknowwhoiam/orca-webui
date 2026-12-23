import argparse
from importlib.metadata import version
import json
import logging
from pathlib import Path
import subprocess
import sys

import httpx

from orca_agent.config import configure, load_config
from orca_agent.protocol import detect_version, make_client, now, run, send
from orca_agent.runner import boot_id, systemctl
from orca_agent.state import State

DEFAULT_CONFIG = Path("/etc/orca-agent/agent.toml")


def main() -> None:
    parser = argparse.ArgumentParser(description="ORCA calculation agent")
    parser.add_argument("--version", action="version", version=version("orca-agent"))
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("configure", "check", "run", "status"):
        commands.add_parser(name).add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "configure":
            configure(args.config)
            return
        config = load_config(args.config)
        if args.command == "run":
            run(args.config)
        elif args.command == "status":
            with State(config.data_root / "state.sqlite3", config.installation_id) as state:
                identity = dict(state.identity())
                row = state.active()
                print(json.dumps({**identity, "active_attempt_id": row["attempt_id"] if row else None,
                                  "active_state": row["state"] if row else None}))
        elif args.command == "check":
            orca_version = detect_version(config)
            systemctl("cat", "orca-attempt@.service")
            with State(config.data_root / "state.sqlite3", config.installation_id) as state, make_client(config) as client:
                row = state.active()
                result = send(client, "POST", "/poll", {
                    "installation_id": str(config.installation_id), "agent_version": version("orca-agent"),
                    "orca_version": orca_version, "configured_cores": config.cores, "configured_memory_mib": config.memory_mib,
                    "observed_at": now(), "boot_id": boot_id(), "ready_for_assignment": False,
                    "local_attempt_id": row["attempt_id"] if row else None,
                    "last_receipt_id": state.identity()["last_receipt_id"],
                })
                state.register(result["computer_id"])
                print(f"Registered computer {result['computer_id']}; ORCA {orca_version}")
    except (ValueError, OSError, httpx.HTTPError, subprocess.SubprocessError) as exc:
        print(f"Agent command failed ({type(exc).__name__})", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
