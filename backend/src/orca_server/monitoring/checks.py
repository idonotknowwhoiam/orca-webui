"""Technical status and mandatory checks for the initial SCF/SP slice."""

from pathlib import Path
import re

from orca_server.db import utcnow


def classify_input(content: str) -> set[str]:
    keys = set()
    for line in content.splitlines():
        code = line.split("#", 1)[0].strip().lower()
        if code.startswith("!"):
            keys.update(re.findall(r"[a-z][a-z0-9_-]*", code))
        elif code.startswith("%geom"):
            keys.add("geom")
        elif code.startswith("%neb"):
            keys.add("neb")
    required = {"scf"}
    if any(word in keys for word in ("opt", "optts", "tightopt", "looseopt", "geom")):
        required.add("optimization")
    if any(word.startswith("neb") for word in keys):
        required.add("neb")
    if "scan" in content.lower() and "geom" in keys:
        required.add("scan")
    if keys.intersection({"freq", "numfreq", "anfreq"}):
        required.add("frequency")
    if "irc" in keys:
        required.add("irc")
    return required


def result_checks(attempt, stdout: Path, stderr: Path, input_text: str) -> tuple[str, list[dict]]:
    normal = False
    fatal = False
    scf = None
    evidence = None
    for path in (stdout, stderr):
        with path.open("rb") as file:
            while line := file.readline(1024 * 1024):
                text = line.decode("utf-8", errors="replace").upper()
                if "ORCA TERMINATED NORMALLY" in text and path == stdout:
                    normal = True
                if "ERROR TERMINATION" in text or "SCF NOT CONVERGED" in text:
                    fatal = True
                if path == stdout:
                    if "SCF NOT CONVERGED" in text:
                        scf = "fail"
                        evidence = {"channel": "stdout", "offset": file.tell() - len(line), "message": "SCF did not converge"}
                    elif "SCF CONVERGED" in text and scf != "fail":
                        scf = "pass"
                        evidence = {"channel": "stdout", "offset": file.tell() - len(line), "message": "SCF convergence marker"}
    technical = "succeeded" if attempt.termination_reason == "exited" and attempt.exit_code == 0 and normal else "failed"
    checks = []
    now = utcnow().isoformat()
    checks.append({"key": "technical", "required": True, "status": "pass" if technical == "succeeded" else "fail",
                   "evidence": {"message": "Process exit and normal termination marker"}, "checked_at": now})
    checks.append({"key": "error_markers", "required": True, "status": "fail" if fatal else "pass",
                   "evidence": {"message": "Known error markers found" if fatal else "No known error markers"}, "checked_at": now})
    for key in sorted(classify_input(input_text)):
        status = scf if key == "scf" and scf is not None else "not_run"
        checks.append({"key": key, "required": True, "status": status,
                       "evidence": evidence if key == "scf" and evidence else {"message": "Required convergence evidence unavailable"},
                       "checked_at": now})
    return technical, sorted(checks, key=lambda item: item["key"])
