from pathlib import Path
from uuid import uuid4

import pytest


@pytest.fixture
def test_executable():
    return Path(__file__).resolve().parents[1] / "fixtures/orca/fake_orca.py"


@pytest.fixture
def two_agents(tmp_path, test_executable):
    agents = []
    for index in range(2):
        root = tmp_path / f"agent-{index + 1}"
        root.mkdir()
        agents.append({
            "installation_id": uuid4(),
            "root": root,
            "state_path": root / "state.sqlite3",
            "work_root": root / "work",
            "orca_executable": test_executable,
        })
        agents[-1]["work_root"].mkdir()
    return agents
