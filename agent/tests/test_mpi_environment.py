from pathlib import Path
from uuid import uuid4

import pytest

from orca_agent.config import Config, load_config, save_config
from orca_agent import runner
from orca_agent.runner import execution_environment


def test_separate_mpi_installation_is_preserved_in_config(tmp_path):
    executable = tmp_path / "orca" / "orca"
    executable.parent.mkdir()
    executable.touch(mode=0o755)
    mpi = tmp_path / "mpi"
    (mpi / "bin").mkdir(parents=True)
    (mpi / "bin" / "mpirun").touch(mode=0o755)
    config = Config(
        server_url="https://orca.test", token="test-token", orca_executable=executable,
        cores=1, memory_mib=64, installation_id=uuid4(), data_root=tmp_path / "data",
        mpi_root=mpi,
    )
    path = tmp_path / "agent.toml"
    save_config(path, config)
    assert load_config(path) == config


def test_runtime_environment_prefers_configured_mpi():
    env = execution_environment({"orca_executable": "/opt/orca/orca", "mpi_root": "/opt/openmpi"})
    assert env["PATH"].split(":")[:2] == ["/opt/orca", "/opt/openmpi/bin"]
    assert env["LD_LIBRARY_PATH"].split(":") == ["/opt/orca", "/opt/orca/lib", "/opt/openmpi/lib", "/opt/openmpi/lib64"]
    assert "HOME" in env and env["HOME"] == "/work"
    legacy = execution_environment({"orca_executable": "/opt/orca/orca"})
    assert "/opt/openmpi" not in legacy["PATH"]


def test_external_runtime_mount_is_read_only_and_excludes_agent_state(tmp_path, monkeypatch):
    root = (tmp_path / "sandbox").resolve()
    root.mkdir()
    mpi = (tmp_path / "mpi").resolve()
    mpi.mkdir()
    data = (tmp_path / "protected").resolve()
    data.mkdir()
    monkeypatch.setattr(runner, "DATA_ROOT", data)
    mounts = []
    monkeypatch.setattr(runner, "mount", lambda source, target, readonly: mounts.append((source, target, readonly)))

    runner.mount_installation(root, mpi)
    assert mounts == [(mpi, root / mpi.relative_to("/"), True)]
    with pytest.raises(ValueError, match="protected directory"):
        runner.mount_installation(root, data)
    with pytest.raises(ValueError, match="protected directory"):
        runner.mount_installation(root, data.parent)
