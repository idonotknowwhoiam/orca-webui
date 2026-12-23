from uuid import uuid4

from orca_agent.state import State


def test_state_keeps_installation_on_restart(tmp_path):
    installation = uuid4()
    with State(tmp_path / "agent.sqlite3", installation) as state:
        assert state.installation_id == installation
    with State(tmp_path / "agent.sqlite3", installation) as state:
        assert state.installation_id == installation


def test_inventory_and_receipt_cleanup(tmp_path):
    from orca_agent.state import digest
    from orca_agent.transfers import cleanup, file_descriptors, inventory, InventoryError
    import pytest

    attempt = str(uuid4())
    root = tmp_path / attempt
    work = root / "work"
    metadata = root / "metadata"
    work.mkdir(parents=True)
    metadata.mkdir()
    (work / "sample.inp").write_text("! SP")
    (metadata / "executed.inp").write_text("! SP")
    (metadata / "stdout.log").write_text("output")
    (metadata / "stderr.log").touch()
    manifest = inventory(attempt, root, "sample.inp")
    receipt = {"attempt_id": attempt, "manifest_digest": manifest["manifest_digest"],
               "files": file_descriptors(manifest), "receipt_id": str(uuid4())}
    receipt["receipt_digest"] = digest(receipt)
    (work / "additional").write_text("new")
    with pytest.raises(InventoryError):
        cleanup(attempt, root, "sample.inp", manifest, receipt)
    assert (work / "sample.inp").exists()
    (work / "additional").unlink()
    cleanup(attempt, root, "sample.inp", manifest, receipt)
    assert not root.exists()


def test_descriptor_and_authorization_are_immutable(tmp_path):
    import json
    import pytest

    installation = uuid4()
    attempt = str(uuid4())
    assignment = {"attempt_id": attempt, "job_id": str(uuid4()), "prepared_manifest_id": str(uuid4()), "manifest_digest": "0" * 64}
    descriptor = {"orca_executable": "/opt/orca/orca", "nprocs": 2, "maxcore_mib": 1536}
    authorization = str(uuid4())
    state_path = tmp_path / "state.sqlite3"
    with State(state_path, installation) as state:
        state.accept_assignment(assignment, tmp_path / attempt)
        state.set_once(attempt, "execution_descriptor", descriptor)
        state.set_once(attempt, "authorization_id", authorization)
        state.add_event(attempt, "started", "2026-12-23T00:00:00Z", {"authorization_id": authorization})
        with pytest.raises(ValueError):
            state.accept_assignment({**assignment, "attempt_id": str(uuid4())}, tmp_path / "other")
    with State(state_path, installation) as state:
        row = state.active()
        assert json.loads(row["execution_descriptor"]) == descriptor
        assert row["authorization_id"] == authorization
        assert state.pending_events(attempt)[0]["seq"] == 1
        with pytest.raises(ValueError):
            state.set_once(attempt, "execution_descriptor", {**descriptor, "nprocs": 4})
        with pytest.raises(ValueError):
            state.set_once(attempt, "authorization_id", str(uuid4()))
        with pytest.raises(ValueError):
            state.close_attempt(attempt)


def test_incomplete_inventory_retains_all_bytes(tmp_path, monkeypatch):
    from orca_agent import transfers
    import pytest

    root = tmp_path / str(uuid4())
    work = root / "work"
    meta = root / "metadata"
    work.mkdir(parents=True)
    meta.mkdir()
    for name in ("one", "two", "three"):
        (work / name).write_text(name)
    (meta / "stdout.log").touch()
    (meta / "stderr.log").touch()
    hash_file = transfers.hash_file

    def failing_hash(path, **kwargs):
        if str(path) == "two":
            raise OSError("injected read failure")
        return hash_file(path, **kwargs)

    monkeypatch.setattr(transfers, "hash_file", failing_hash)
    with pytest.raises(transfers.InventoryError):
        transfers.inventory(root.name, root, "main.inp")
    assert sorted(p.name for p in work.iterdir()) == ["one", "three", "two"]
    monkeypatch.setattr(transfers, "hash_file", hash_file)
    assert len(transfers.inventory(root.name, root, "main.inp")["entries"]) == 5


def test_cleanup_rejects_changed_file_and_accepts_verified_subset(tmp_path):
    from orca_agent.state import digest
    from orca_agent.transfers import cleanup, file_descriptors, inventory, InventoryError
    import pytest

    attempt = str(uuid4())
    root = tmp_path / attempt
    work, metadata = root / "work", root / "metadata"
    work.mkdir(parents=True)
    metadata.mkdir()
    (work / "one").write_text("one")
    (work / "two").write_text("two")
    (metadata / "stdout.log").touch()
    (metadata / "stderr.log").touch()
    manifest = inventory(attempt, root, "main.inp")
    receipt = {"attempt_id": attempt, "manifest_digest": manifest["manifest_digest"],
               "files": file_descriptors(manifest), "receipt_id": str(uuid4())}
    receipt["receipt_digest"] = digest(receipt)
    (work / "two").write_text("changed")
    with pytest.raises(InventoryError):
        cleanup(attempt, root, "main.inp", manifest, receipt)
    assert (work / "one").exists()
    (work / "two").write_text("two")
    (work / "one").unlink()  # Simulate an interrupted cleanup after receipt commit.
    cleanup(attempt, root, "main.inp", manifest, receipt)
    assert not root.exists()


def test_enumeration_failure_blocks_inventory(tmp_path, monkeypatch):
    from orca_agent import transfers
    import pytest

    root = tmp_path / str(uuid4())
    work = root / "work"
    work.mkdir(parents=True)
    (work / "one").write_text("preserve")
    def failure(_):
        raise OSError("injected enumeration failure")
    monkeypatch.setattr(transfers.os, "scandir", failure)
    with pytest.raises(transfers.InventoryError):
        transfers.inventory(root.name, root, "main.inp")
    assert (work / "one").read_text() == "preserve"
