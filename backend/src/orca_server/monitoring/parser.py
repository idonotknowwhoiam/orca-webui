"""Streaming ORCA 6.1 progress parser. Context is reproducible from complete log lines."""
from dataclasses import dataclass
import math
import re

from orca_server.monitoring.checks import VERSION, FREQUENCY, SCAN_POINT

NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?'
SCF_ROW = re.compile(rf'^\s*(\d+)\s+({NUMBER})\s+({NUMBER})(?:\s+({NUMBER})\s+({NUMBER}))?')
SCF_HEADER = re.compile(r'^\s*iter(?:ation)?\s+Energy\s+\(Eh\)\s+Delta-E\b', re.I)
SCF_END = re.compile(r'\bSCF\s+(?:NOT\s+)?CONVERGED\b', re.I)
FINAL_ENERGY = re.compile(rf'FINAL SINGLE POINT ENERGY\s+({NUMBER})', re.I)
OPT_CYCLE = re.compile(r'GEOMETRY OPTIMIZATION CYCLE\s+(\d+)', re.I)
OPT_CRITERION = re.compile(rf'^\s*(Energy change|RMS gradient|MAX gradient|RMS step|MAX step)\s+({NUMBER})\s+({NUMBER})\s+(YES|NO)\b', re.I)
NEB_ITERATION = re.compile(r'^\s*(?:NEB\s+)?ITERATION\s+(\d+)\b', re.I)
NEB_VALUE = re.compile(rf'^\s*(MAX FORCE|RMS FORCE|BARRIER)\s+({NUMBER})(?:\s+(Eh|eV|kcal/mol))?', re.I)
NEB_TABLE_HEADER = re.compile(r'^\s*OPTIM\.\s+ITERATION\s+(?:HEI|CI)\s+E\((?:HEI|CI)\)-E\(0\)\s+MAX\(\|FP\|\)\s+RMS\(FP\)')
NEB_TABLE_ROW = re.compile(rf'^\s*[A-Z][A-Z0-9-]*\s+(\d+)\s+\d+\s+({NUMBER})\s+({NUMBER})\s+({NUMBER})\s+{NUMBER}(?:\s+{NUMBER}\s+{NUMBER})?\s*$')
SCAN_COORDINATE = re.compile(rf'^\s*SCAN COORDINATE\s+({NUMBER})', re.I)
IRC_STEP = re.compile(r'\bIRC\s+(?:STEP|ITERATION)\s+(\d+)', re.I)
IRC_DIRECTION = re.compile(r'^\s*\**\s*(FORWARD|BACKWARD|DOWNHILL) IRC\s*\**\s*$')
IRC_TABLE_HEADER = re.compile(r'^\s*ITERATION\s+E\(EH\)\s+DE\(KCAL/MOL\)\s+MAX\(\|G\|\)\s+RMS\(G\)')
IRC_TABLE_ROW = re.compile(rf'^\s*(\d+)\s+({NUMBER})\s+{NUMBER}\s+{NUMBER}\s+{NUMBER}\s*$')
MAX_LINE = 1024 * 1024


@dataclass(frozen=True)
class Sample:
    kind: str
    stage: str
    value: float
    unit: str | None
    iteration: int | None
    point: int | None


class OrcaParser:
    def __init__(self):
        self.version: str | None = None
        self.stage = 'unknown'
        self.iteration: int | None = None
        self.point: int | None = None
        self.total_points: int | None = None
        self.completed_points = 0
        self.scan_completed_point: int | None = None
        self.scf_table = False
        self.scf_count = 0
        self.context = 'unknown'
        self.irc_stage = 'irc'
        self.irc_table = False

    def feed(self, line: str) -> list[Sample]:
        text = line.upper()
        if found := VERSION.search(text):
            self.version = found.group(1)
        if self.version is not None and self.version.split('.')[:2] != ['6', '1']:
            return []
        samples = []

        def emit(kind: str, raw, unit: str | None, iteration=None):
            value = float(str(raw).replace('D', 'E').replace('d', 'e'))
            if math.isfinite(value):
                samples.append(Sample(kind, self.stage, value, unit, self.iteration if iteration is None else iteration, self.point))

        if found := SCAN_POINT.search(text):
            self.point = int(found.group(1))
            self.context = 'scan'
            self.stage = f'scan:{self.point}'
            self.iteration = None
            if found.group(2):
                self.total_points = int(found.group(2))
                emit('scan_total', self.total_points, 'points')
        elif 'NEB ITERATIONS' in text or NEB_TABLE_HEADER.match(text):
            self.context, self.stage = 'neb', 'neb'
            self.iteration = None
        elif text.strip(' *\r\n') == 'TS OPTIMIZATION':
            self.context, self.stage = 'ts', 'ts'
            self.iteration = None
        elif found := OPT_CYCLE.search(text):
            self.iteration = int(found.group(1))
            if self.context == 'scan':
                self.stage = f'scan:{self.point}/opt'
            else:
                self.context = 'ts' if self.context == 'ts' else 'opt'
                self.stage = self.context
        elif 'VIBRATIONAL FREQUENCIES' in text:
            self.context, self.stage = 'frequency', 'frequency'
            self.iteration = None
        elif found := IRC_DIRECTION.match(text):
            self.irc_stage = f'irc:{found.group(1).lower()}'
            self.context, self.stage = 'irc', self.irc_stage
            self.iteration = None
        elif found := IRC_STEP.search(text):
            self.context, self.stage = 'irc', self.irc_stage
            self.iteration = int(found.group(1))
        elif 'IRC PATH' in text:
            self.context, self.stage = 'irc', self.irc_stage
            self.iteration = None

        if 'SCF ITERATIONS' in text or SCF_HEADER.match(text):
            if not self.scf_table:
                self.scf_count += 1
            self.scf_table = True
            self.stage = 'scf' if self.scf_count == 1 else f'scf:{self.scf_count}'
        if self.scf_table and (row := SCF_ROW.match(text)):
            iteration = int(row.group(1))
            emit('scf_energy', row.group(2), 'Eh', iteration)
            emit('scf_delta_energy', row.group(3), 'Eh', iteration)
            if row.group(4) is not None:
                emit('scf_rms_density', row.group(4), None, iteration)
                emit('scf_max_density', row.group(5), None, iteration)
        if SCF_END.search(text):
            self.scf_table = False
            if self.context == 'irc':
                self.stage = self.irc_stage
            elif self.context != 'unknown':
                self.stage = f'scan:{self.point}/opt' if self.context == 'scan' else self.context
        if self.context == 'irc' and IRC_TABLE_HEADER.match(text):
            self.irc_table = True
        elif self.irc_table:
            if found := IRC_TABLE_ROW.match(text):
                self.iteration = int(found.group(1))
                emit('irc_energy', found.group(2), 'Eh')
            elif text.strip() and not text.lstrip().startswith('CONVERGENCE THRESHOLDS'):
                self.irc_table = False
        if self.context == 'neb':
            if found := NEB_TABLE_ROW.match(text):
                self.iteration = int(found.group(1))
                emit('neb_barrier', found.group(2), 'Eh')
                emit('neb_force', found.group(3), 'Eh/bohr')
                emit('neb_rms_force', found.group(4), 'Eh/bohr')
            elif found := NEB_ITERATION.match(text):
                self.iteration = int(found.group(1))
            if found := NEB_VALUE.match(text):
                key = {'MAX FORCE': 'neb_force', 'RMS FORCE': 'neb_rms_force', 'BARRIER': 'neb_barrier'}[found.group(1)]
                emit(key, found.group(2), found.group(3) or ('Eh/bohr' if 'FORCE' in found.group(1) else None))
        if found := FINAL_ENERGY.search(text):
            kind = {'opt': 'opt_energy', 'ts': 'opt_energy', 'scan': 'scan_energy', 'irc': 'irc_energy'}.get(self.context, 'final_energy')
            emit(kind, found.group(1), 'Eh')
            if kind != 'final_energy':
                emit('final_energy', found.group(1), 'Eh')
        if self.context in {'opt', 'ts', 'scan'} and (found := OPT_CRITERION.match(text)):
            criterion = found.group(1).lower().replace(' ', '_')
            unit = 'Eh' if criterion == 'energy_change' else 'Eh/bohr' if 'gradient' in criterion else 'bohr'
            emit('opt_' + criterion, found.group(2), unit)
            emit('opt_' + criterion + '_tolerance', found.group(3), unit)
        if self.context == 'scan':
            if found := SCAN_COORDINATE.match(text):
                emit('scan_coordinate', found.group(1), None)
            if 'THE OPTIMIZATION HAS CONVERGED' in text and self.point != self.scan_completed_point:
                self.completed_points += 1
                self.scan_completed_point = self.point
                emit('scan_completed', self.completed_points, 'points')
        if self.context == 'frequency' and (found := FREQUENCY.match(text)):
            index = int(text.split(':', 1)[0].strip())
            emit('frequency', found.group(1), 'cm⁻¹', index)
        return samples
