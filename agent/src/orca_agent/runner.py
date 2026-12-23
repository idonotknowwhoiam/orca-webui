"""Trusted Linux/systemd attempt runner. Never executes a command supplied by the server."""

from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import pwd
import signal
import sqlite3
import stat
import subprocess
import sys
from uuid import UUID

from orca_agent.state import canonical_json
from orca_agent.transfers import fsync_directory, hash_file, safe_path

DATA_ROOT = Path("/var/lib/orca-agent")
PYTHON = "/opt/orca-agent/.venv/bin/python"
AGENT_USER = "orca-agent"
EXEC_USER = "orca-exec"


def now():
    return datetime.now(timezone.utc).isoformat()


def boot_id():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def unit_name(attempt_id: str) -> str:
    return f"orca-attempt@{UUID(attempt_id)}.service"


def attempt_root(attempt_id: str) -> Path:
    return DATA_ROOT / "attempts" / str(UUID(attempt_id))


def systemctl(*args, check=True):
    return subprocess.run(["/usr/bin/systemctl", *args], check=check, capture_output=True, text=True)


def control(action: str, attempt_id: str):
    if action not in ("start", "stop"):
        raise ValueError("Unsupported unit control action")
    subprocess.run(["/usr/bin/sudo", "-n", PYTHON, "-I", "-m", "orca_agent.runner", "control", action, str(UUID(attempt_id))], check=True)


def unit_active(attempt_id: str) -> bool:
    result = systemctl("show", unit_name(attempt_id), "--property=ActiveState", "--value", check=False)
    if result.returncode != 0:
        raise RuntimeError("Cannot determine systemd unit state")
    state = result.stdout.strip()
    if state not in {"inactive", "failed", "active", "activating", "deactivating", "reloading", "maintenance"}:
        raise RuntimeError("Unknown systemd unit state")

    if state not in {"inactive", "failed"}:
        return True
    pending = systemctl("show", unit_name(attempt_id), "--property=Job", "--value").stdout.strip()
    if pending not in {"", "0"}:
        return True
    group = systemctl("show", unit_name(attempt_id), "--property=ControlGroup", "--value").stdout.strip()
    if group:
        cgroup = Path("/sys/fs/cgroup") / group.lstrip("/")
        if cgroup.exists():
            events = (cgroup / "cgroup.events").read_text().splitlines()
            if "populated 0" not in events:
                return True
    return False


def read_attempt(attempt_id: str) -> sqlite3.Row:
    # The protected database is authoritative for the immutable local descriptor.
    path = DATA_ROOT / "state.sqlite3"
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM local_attempt WHERE attempt_id=?", (str(UUID(attempt_id)),)).fetchone()
    if row is None or Path(row["local_work_root"]) != attempt_root(attempt_id):
        raise ValueError("Unknown attempt")
    return row


def write_marker(path: Path, payload: dict, *, exclusive=False):
    account = pwd.getpwnam(AGENT_USER)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    target = path if exclusive else path.with_suffix(".tmp")
    if not exclusive:
        target.unlink(missing_ok=True)
    descriptor = os.open(target, flags, 0o600)
    with os.fdopen(descriptor, "w") as file:
        os.fchown(file.fileno(), account.pw_uid, account.pw_gid)
        file.write(canonical_json(payload))
        file.flush()
        os.fsync(file.fileno())
    if not exclusive:
        os.replace(target, path)
    fsync_directory(path.parent)


def mount(source: Path, target: Path, readonly: bool):
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch(exist_ok=True)
    subprocess.run(["/usr/bin/mount", "--bind", str(source), str(target)], check=True)
    if readonly:
        subprocess.run(["/usr/bin/mount", "-o", "remount,bind,ro,nosuid,nodev", str(target)], check=True)


def mount_installation(root: Path, source: Path):
    protected = (DATA_ROOT, Path("/etc/orca-agent"))
    if not source.is_absolute() or source.resolve(strict=True) != source:
        raise ValueError("Runtime installation path changed")
    if (len(source.parts) < 3 and source != Path("/usr")) or any(
        source == path or source in path.parents or path in source.parents for path in protected
    ):
        raise ValueError("Runtime installation would expose a protected directory")
    target = root / source.relative_to("/")
    if not target.exists():
        mount(source, target, True)


def execution_environment(descriptor: dict) -> dict[str, str]:
    orca_root = Path(descriptor["orca_executable"]).parent
    paths = [str(orca_root)]
    libraries = [str(orca_root), str(orca_root / "lib")]
    if descriptor.get("mpi_root"):
        mpi = Path(descriptor["mpi_root"])
        paths.append(str(mpi / "bin"))
        libraries.extend([str(mpi / "lib"), str(mpi / "lib64")])
    paths.extend(["/usr/local/bin", "/usr/bin", "/bin"])
    return {
        "PATH": ":".join(paths), "LD_LIBRARY_PATH": ":".join(libraries),
        "HOME": "/work", "TMPDIR": "/tmp", "LANG": "C",
    }


def prepare_sandbox(attempt_id: str, descriptor: dict) -> Path:
    """The child sees a chroot assembled from read-only runtime resources and one work tree."""
    root = Path(f"/run/orca-attempt-{UUID(attempt_id)}") / "root"
    root.mkdir(parents=True, exist_ok=False, mode=0o755)
    for name in ("usr", "lib", "lib64", "bin", "sbin"):
        source = Path("/") / name
        if source.is_symlink():
            (root / name).symlink_to(os.readlink(source))
        elif source.is_dir():
            mount(source, root / name, True)
    for name in ("ld.so.cache", "passwd", "group", "hosts", "hostname", "nsswitch.conf", "resolv.conf"):
        source = Path("/etc") / name
        if source.exists():
            mount(source.resolve(), root / "etc" / name, True)
    executable = Path(descriptor["orca_executable"]).resolve(strict=True)
    if str(executable) != descriptor["orca_executable"]:
        raise ValueError("Executable path changed")
    if not (root / executable.relative_to("/")).exists():
        mount_installation(root, executable.parent)
    if descriptor.get("mpi_root"):
        mpi = Path(descriptor["mpi_root"])
        mount_installation(root, mpi)
    mount(attempt_root(attempt_id) / "work", root / "work", False)
    for name in ("null", "zero", "random", "urandom"):
        mount(Path("/dev") / name, root / "dev" / name, False)
    (root / "tmp").mkdir(mode=0o1777)
    (root / "tmp").chmod(0o1777)
    (root / "proc").mkdir()
    subprocess.run(["/usr/bin/mount", "-t", "proc", "-o", "nosuid,nodev,noexec,hidepid=2", "proc", str(root / "proc")], check=True)
    # Open MPI uses local shared memory and hardware topology for intra-node ranks.
    shared_memory = root / "dev/shm"
    shared_memory.mkdir()
    subprocess.run(["/usr/bin/mount", "-t", "tmpfs", "-o", "mode=1777,nosuid,nodev,noexec",
                    "tmpfs", str(shared_memory)], check=True)
    for name in ("cpu", "node"):
        source = Path("/sys/devices/system") / name
        if source.is_dir():
            mount(source, root / source.relative_to("/"), True)
    return root


def switch_work_owner(root: Path, uid: int, gid: int):
    for directory, dirs, files in os.walk(root, followlinks=False):
        path = Path(directory)
        os.chown(path, uid, gid, follow_symlinks=False)
        for name in dirs + files:
            child = path / name
            info = child.lstat()
            if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1) or stat.S_ISDIR(info.st_mode):
                os.chown(child, uid, gid, follow_symlinks=False)


def execute(attempt_id: str):
    row = read_attempt(attempt_id)
    descriptor = json.loads(row["execution_descriptor"])
    root = attempt_root(attempt_id)
    meta = root / "metadata"
    if not row["authorization_id"] or not row["launch_intent_at"]:
        raise ValueError("Attempt lacks durable launch authorization")
    main_input = safe_path(descriptor["main_input_path"])
    actual = root / "work" / main_input
    if hash_file(actual)[1] != descriptor["executed_input_sha256"]:
        raise ValueError("Executed input differs from descriptor")
    marker = {"attempt_id": attempt_id, "authorization_id": row["authorization_id"], "boot_id": boot_id(),
              "unit_name": unit_name(attempt_id), "started_at": now()}
    write_marker(meta / "launch.json", marker, exclusive=True)
    account = pwd.getpwnam(EXEC_USER)
    switch_work_owner(root / "work", account.pw_uid, account.pw_gid)
    sandbox = prepare_sandbox(attempt_id, descriptor)

    def isolate():
        os.chroot(sandbox)
        os.chdir(str(Path("/work") / Path(main_input).parent))
        os.setgroups([])
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)
        os.umask(0o077)

    executable = descriptor["orca_executable"]
    environment = execution_environment(descriptor)
    # The root helper holds the log descriptors; the calculation sees only the write ends.
    with (meta / "stdout.log").open("ab", buffering=0) as stdout, (meta / "stderr.log").open("ab", buffering=0) as stderr:
        child = subprocess.Popen([executable, Path(main_input).name], stdout=stdout, stderr=stderr,
                                 env=environment, preexec_fn=isolate, close_fds=True)
        write_marker(meta / "started.json", marker)
        signal.signal(signal.SIGTERM, lambda *_: None)
        code = child.wait()
        os.fsync(stdout.fileno())
        os.fsync(stderr.fileno())
    write_marker(meta / "terminal.json", {**marker, "reason": "exited" if code >= 0 else "external_interruption",
                 "exit_code": code if code >= 0 else None, "signal": -code if code < 0 else None,
                 "process_finished_at": now()})
    return 0 if code == 0 else 1


def post(attempt_id: str):
    root = attempt_root(attempt_id)
    meta = root / "metadata"
    if not (meta / "terminal.json").exists():
        row = read_attempt(attempt_id)
        write_marker(meta / "terminal.json", {"attempt_id": attempt_id, "authorization_id": row["authorization_id"],
                     "boot_id": row["boot_id"], "unit_name": row["unit_name"],
                     "reason": "launch_error" if not (meta / "launch.json").exists() else "external_interruption",
                     "exit_code": None, "signal": None, "process_finished_at": now()})
    account = pwd.getpwnam(AGENT_USER)
    switch_work_owner(root / "work", account.pw_uid, account.pw_gid)


def privileged_control(action: str, attempt_id: str):
    row = read_attempt(attempt_id)
    unit = unit_name(attempt_id)
    if action == "start":
        if not row["authorization_id"] or not row["launch_intent_at"] or (attempt_root(attempt_id) / "metadata/launch.json").exists():
            raise ValueError("Attempt is not eligible for a new launch")
        descriptor = json.loads(row["execution_descriptor"])
        cores = int(descriptor["nprocs"])
        memory = int(descriptor["memory_budget_mib"])
        if cores <= 0 or memory <= 0:
            raise ValueError("Invalid immutable resource allocation")
        systemctl("set-property", "--runtime", unit, f"CPUQuota={cores * 100}%", f"MemoryMax={memory}M")
        systemctl("start", "--no-block", unit)
    elif action == "stop":
        command = row["stop_command_id"]
        if not command:
            raise ValueError("Attempt has no persisted stop request")
        if unit_active(attempt_id):
            systemctl("stop", unit)
            if unit_active(attempt_id):
                raise RuntimeError("Attempt cgroup is still active")
            write_marker(attempt_root(attempt_id) / "metadata/stop-applied.json", {
                "attempt_id": attempt_id, "command_id": command, "no_active_process": True,
            })
    else:
        raise ValueError("Invalid action")


def main():
    parser = argparse.ArgumentParser(description="Trusted ORCA systemd helper")
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("execute", "post"):
        sub.add_parser(mode).add_argument("attempt_id", type=UUID)
    cmd = sub.add_parser("control")
    cmd.add_argument("action", choices=("start", "stop"))
    cmd.add_argument("attempt_id", type=UUID)
    args = parser.parse_args()
    attempt_id = str(args.attempt_id)
    if args.mode == "execute":
        sys.exit(execute(attempt_id))
    if args.mode == "post":
        post(attempt_id)
    if args.mode == "control":
        privileged_control(args.action, attempt_id)


if __name__ == "__main__":
    main()
