from uuid import UUID, uuid4

from sqlalchemy import select

from orca_server.config import token_hash
from orca_server.db import utcnow
from orca_server.main import create_app
from orca_server.models.jobs import UserAction
from test_enrollment import sign_in
from test_queue_contract import queued


def operator_settings(settings):
    alice = settings.users[0].model_copy(update={"can_enroll_agents": True})
    return settings.model_copy(update={"users": (alice, *settings.users[1:])})


def agent_poll(client, token, installation, *, ready=False):
    return client.post("/api/v1/agent/poll", headers={"Authorization": f"Bearer {token}"}, json={
        "installation_id": installation, "agent_version": "0.1.0", "boot_id": str(uuid4()),
        "configured_cores": 1, "configured_memory_mib": 1024, "observed_at": utcnow().isoformat(),
        "ready_for_assignment": ready,
    })


def test_archiving_removes_computer_from_working_lists_and_preserves_history(migrated, api_client):
    settings = operator_settings(migrated)
    app = create_app(settings)
    installation = str(uuid4())
    with api_client(app) as client:
        headers = sign_in(client, "bob")
        node, other = client.get("/api/v1/computers").json()
        path = f"/api/v1/computers/{node['id']}"
        archive = path + "/archive"
        assert client.post(archive, headers=headers).status_code == 403

        headers = sign_in(client, "alice")
        assert client.post(archive, headers={"Origin": headers["Origin"]}).status_code == 403
        assert agent_poll(client, "token-one", installation).status_code == 200
        job = queued(client, headers, node["id"])
        blocked = client.post(archive, headers=headers)
        assert blocked.status_code == 409 and blocked.json()["code"] == "computer_has_waiting_jobs"
        job_path = f"/api/v1/jobs/{job['id']}"
        client.post(job_path + "/cancel", headers=headers, json={"revision": job["revision"]}).raise_for_status()

        archived = client.post(archive, headers=headers)
        assert archived.status_code == 200, archived.text
        archived = archived.json()
        assert archived["archived_at"] and not archived["active"] and not archived["online"]
        assert client.post(archive, headers=headers).json() == archived
        assert [row["id"] for row in client.get("/api/v1/computers").json()] == [other["id"]]
        assert client.get("/api/v1/computers?include_archived=true").json()[0] == archived
        assert client.get("/api/v1/dashboard").json()["computers"][0]["id"] == other["id"]
        assert len(client.get("/api/v1/dashboard").json()["computers"]) == 1
        assert client.get(path).json()["name"] == node["name"]
        previous_job = client.get(job_path).json()
        assert previous_job["state"] == "cancelled" and previous_job["computer_id"] == node["id"]
        assert agent_poll(client, "token-one", installation).status_code == 401
        with app.state.sessions.begin() as db:
            actions = list(db.scalars(select(UserAction.action).where(UserAction.target_uuid == UUID(node["id"]))))
            assert actions == ["archive"]

    with api_client(create_app(settings)) as client:
        sign_in(client, "alice")
        assert client.get(path).json() == archived
        assert agent_poll(client, "token-one", installation).status_code == 401


def test_archiving_an_enrolled_computer_requires_no_active_attempt(migrated, api_client):
    with api_client(create_app(operator_settings(migrated))) as client:
        headers = sign_in(client, "alice")
        installation = str(uuid4())
        enrollment = client.post("/api/v1/computers/enrollment", headers=headers, json={"name": "rented-node"})
        enrollment.raise_for_status()
        linked = client.post("/api/v1/agent/enrollment", json={
            "code": enrollment.json()["code"], "installation_id": installation, "token_hash": token_hash("rented-token"),
        })
        linked.raise_for_status()
        computer_id = linked.json()["computer_id"]
        job = queued(client, headers, computer_id)
        poll = agent_poll(client, "rented-token", installation, ready=True)
        assert poll.status_code == 200 and poll.json()["assignment"]["job_id"] == job["id"]

        path = f"/api/v1/computers/{computer_id}"
        blocked = client.post(path + "/archive", headers=headers)
        assert blocked.status_code == 409 and blocked.json()["code"] == "computer_has_active_attempt"
        assert client.get(path).json()["archived_at"] is None
        assert agent_poll(client, "rented-token", installation).status_code == 200
