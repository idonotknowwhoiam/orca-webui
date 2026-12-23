"""Technical status and applicable ORCA 6.1 convergence checks."""
from pathlib import Path
import re

from orca_server.db import utcnow

VERSION = re.compile(r'PROGRAM VERSION\s+(\d+\.\d+(?:\.\d+)?)', re.I)
FAILURE = re.compile(r'ERROR TERMINATION|ORCA FINISHED BY ERROR|(?:SCF|OPTIMIZATION|NEB|IRC|SCAN).*?(?:NOT CONVERGED|DID NOT CONVERGE|FAILED TO CONVERGE|NOT CONVERGE)', re.I)
FREQUENCY = re.compile(r'^\s*\d+\s*:\s*([+-]?\d+(?:\.\d+)?)\s+cm\s*(?:\*\*-1|\^-1|-1)', re.I)
SCAN_POINT = re.compile(r'(?:RELAXED SURFACE SCAN STEP|SCAN POINT)\s+(\d+)(?:\s+(?:OF|/)\s*(\d+))?', re.I)


def classify_input(content: str) -> set[str]:
    commands = []
    clean = []
    for line in content.splitlines():
        code = line.split('#', 1)[0].strip().lower()
        clean.append(code)
        if code.startswith('!'):
            commands.extend(re.findall(r'[a-z][a-z0-9_-]*', code))
    keys = set(commands)
    full = '\n'.join(clean)
    if not commands:
        return {'applicability'}
    neb = {word for word in keys if word == 'neb' or word.startswith('neb-')}
    scan = '%geom' in full and re.search(r'\bscan\b', full)
    opt = keys.intersection({'opt', 'optts', 'tightopt', 'looseopt', 'verytightopt', 'copt'})
    if scan:
        return {'scf', 'scan'}
    if neb:
        return {'scf', 'neb'} | ({'optimization'} if 'neb-ts' in neb else set())
    if opt:
        return {'scf', 'optimization'}
    if keys.intersection({'freq', 'numfreq', 'anfreq', 'irc'}):
        return set()
    if keys.intersection({'sp', 'hf', 'rhf', 'uhf', 'rks', 'uks', 'b3lyp', 'pbe', 'pbe0', 'bp86', 'mp2', 'ccsd', 'ccsd(t)', 'r2scan', 'r2scan-3c', 'b97-3c', 'wb97x-d3'}):
        return {'scf'}
    if keys.intersection({'md', 'esd', 'tddft', 'cis', 'plot', 'properties'}):
        return set()
    return {'applicability'}


def result_checks(attempt, stdout: Path, stderr: Path, input_text: str) -> tuple[str, list[dict]]:
    required = classify_input(input_text)
    normal = False
    version = None
    statuses = {}
    evidence = {}
    fatal = None
    scan_points = set()
    converged_points = set()
    point = None
    total = None
    frequencies = 0
    # The input declaration is the authority for the number of required relaxed scan points.
    scan_input = '\n'.join(line.split('#', 1)[0] for line in input_text.splitlines())
    scan_counts = re.findall(r'=\s*[+-]?[\d.]+\s*,\s*[+-]?[\d.]+\s*,\s*(\d+)\b', scan_input)
    expected_points = int(scan_counts[0]) if len(scan_counts) == 1 else None
    imaginary = 0

    def record(key, status, channel, offset, text):
        if statuses.get(key) != 'fail':
            statuses[key] = status
            evidence[key] = {'channel': channel, 'offset': offset, 'message': text.strip()[:500]}

    for channel, path in (('stdout', stdout), ('stderr', stderr)):
        with path.open('rb') as file:
            while line := file.readline(1024 * 1024):
                text = line.decode('utf-8', errors='replace').upper()
                offset = file.tell() - len(line)
                if FAILURE.search(text):
                    fatal = {'channel': channel, 'offset': offset, 'message': text.strip()[:500]}
                if channel != 'stdout':
                    continue
                if found := VERSION.search(text):
                    version = found.group(1)
                if 'ORCA TERMINATED NORMALLY' in text:
                    normal = True
                if 'SCF NOT CONVERGED' in text or 'SCF DID NOT CONVERGE' in text:
                    record('scf', 'fail', channel, offset, text)
                elif 'SCF CONVERGED' in text:
                    record('scf', 'pass', channel, offset, text)
                if found := SCAN_POINT.search(text):
                    point = int(found.group(1))
                    scan_points.add(point)
                    if found.group(2):
                        total = int(found.group(2))
                if 'NEB' in text and ('CONVERGED' in text or 'CONVERGE' in text):
                    if FAILURE.search(text):
                        record('neb', 'fail', channel, offset, text)
                    elif 'CONVERGED' in text:
                        record('neb', 'pass', channel, offset, text)
                elif 'OPTIMIZATION' in text and ('CONVERGED' in text or 'CONVERGE' in text):
                    if FAILURE.search(text):
                        record('optimization', 'fail', channel, offset, text)
                        if point is not None:
                            record('scan', 'fail', channel, offset, text)
                    elif 'CONVERGED' in text:
                        if 'neb' not in required or statuses.get('neb') == 'pass':
                            record('optimization', 'pass', channel, offset, text)
                        if point is not None:
                            converged_points.add(point)
                if found := FREQUENCY.match(text):
                    frequencies += 1
                    imaginary += float(found.group(1)) < 0
    if (expected_points and (total is None or total == expected_points) and len(scan_points) == expected_points
            and min(scan_points) == 1 and max(scan_points) == expected_points
            and converged_points == scan_points and statuses.get('scan') != 'fail'):
        record('scan', 'pass', 'stdout', 0, f'{expected_points} scan points converged')
    technical = 'succeeded' if attempt.termination_reason == 'exited' and attempt.exit_code == 0 and normal else 'failed'
    checked_at = utcnow().isoformat()
    checks = [
        {'key': 'technical', 'required': True, 'status': 'pass' if technical == 'succeeded' else 'fail',
         'evidence': {'message': 'Process exit and normal termination marker'}, 'checked_at': checked_at},
        {'key': 'error_markers', 'required': True, 'status': 'fail' if fatal else 'pass',
         'evidence': fatal or {'message': 'No known error markers'}, 'checked_at': checked_at},
    ]
    supported = version is not None and version.split('.')[:2] == ['6', '1']
    for key in sorted(required):
        status = statuses.get(key, 'not_run')
        reason = evidence.get(key, {'message': 'Required convergence evidence unavailable'})
        if not supported and status != 'fail':
            status, reason = 'not_run', {'message': f'Unsupported or unknown ORCA version: {version or "unknown"}'}
        if key == 'applicability':
            reason = {'message': 'Calculation type could not be determined'}
        checks.append({'key': key, 'required': True, 'status': status, 'evidence': reason, 'checked_at': checked_at})
    if frequencies or re.search(r'\b(?:freq|numfreq|anfreq)\b', input_text, re.I):
        checks.append({'key': 'frequency', 'required': False, 'status': 'pass' if frequencies else 'not_run',
                       'evidence': {'message': f'{frequencies} frequencies, {imaginary} imaginary', 'count': frequencies, 'imaginary': imaginary},
                       'checked_at': checked_at})
    return technical, sorted(checks, key=lambda item: item['key'])
