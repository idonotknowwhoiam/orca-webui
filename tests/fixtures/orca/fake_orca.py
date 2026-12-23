#!/usr/bin/env python3
"""Deterministic test executable, controlled by ORCA_FAKE_* environment variables."""

import os
from pathlib import Path
import signal
import sys
import time


def main() -> int:
    if len(sys.argv) == 2 and sys.argv[1] in {"--version", "-v"}:
        print("Fake ORCA 6.1.0")
        return 0
    if len(sys.argv) != 2:
        return 2
    input_path = Path(sys.argv[1])
    if not input_path.is_file():
        return 2

    mode = os.environ.get("ORCA_FAKE_MODE", "success")
    delay = float(os.environ.get("ORCA_FAKE_DELAY", "0"))
    if mode not in {"success", "unconverged", "failure", "interrupt"}:
        raise ValueError("unknown test mode")
    fixture = "unconverged.out" if mode == "unconverged" else "converged.out"
    lines = (Path(__file__).parent / "scf" / fixture).read_text().splitlines()
    print("fake ORCA diagnostic on stderr", file=sys.stderr, flush=True)
    input_path.with_suffix(".xyz").write_text("1\nsynthetic geometry\nH 0 0 0\n")
    size = int(os.environ.get("ORCA_FAKE_BINARY_BYTES", "128"))
    block = bytes(range(256)) * 4096
    with input_path.with_suffix(".gbw").open("wb") as file:
        while size > 0:
            chunk = block[:min(size, len(block))]
            file.write(chunk)
            size -= len(chunk)
    for line in lines[:-1]:
        print(line, flush=True)
        time.sleep(delay)
    if mode == "failure":
        print("controlled failure", file=sys.stderr, flush=True)
        return 1
    if mode == "interrupt":
        os.kill(os.getpid(), signal.SIGTERM)
    print(lines[-1], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
