from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from orca_server.config import token_hash
from orca_server.db import utcnow
from orca_server.main import create_app
from orca_server.models.identity import AgentEnrollment


def sign_in(client, username):
    headers = {"Origin": "https://orca.test"}
    response = client.post("/api/v1/session", headers=headers, json={
        "username": username, "password": f"{username}-password",
    })
    assert response.status_code == 200
    return {**headers, "X-CSRF-Token": response.json()["csrf_token"]}


def test_enrollment_is_scoped_one_time_and_survives_restart(migrated, api_client):
    alice = migrated.users[0].model_copy(update={"can_enroll_agents": True})
    settings = migrated.model_copy(update={"users": (alice, *migrated.users[1:])})
    app = create_app(settings)
    issue = "/api/v1/computers/enrollment"
    redeem = "/api/v1/agent/enrollment"
    installation = str(uuid4())
    with api_client(app) as client:
        assert client.post(issue, json={"name": "new-node"}).status_code == 401
        bob = sign_in(client, "bob")
        assert client.post(issue, headers=bob, json={"name": "new-node"}).status_code == 403
        headers = sign_in(client, "alice")
        assert client.post(issue, headers={"Origin": headers["Origin"]}, json={"name": "new-node"}).status_code == 403
        assert client.post(issue, headers=headers, json={"name": "node-one"}).status_code == 409
        expired = client.post(issue, headers=headers, json={"name": "expired-node"}).json()["code"]
        with app.state.sessions.begin() as db:
            db.scalar(select(AgentEnrollment).where(AgentEnrollment.name == "expired-node")).expires_at = (
                utcnow() - timedelta(seconds=1)
            )
        response = client.post(issue, headers=headers, json={"name": "new-node"})
        assert response.status_code == 201 and response.headers["cache-control"] == "no-store"
        payload = {
            "code": response.json()["code"], "installation_id": installation, "token_hash": token_hash("paired-token"),
        }
        assert client.post(redeem, json={**payload, "code": expired}).status_code == 401
        response = client.post(redeem, json=payload)
        assert response.status_code == 201
        computer_id = response.json()["computer_id"]
        assert client.post(redeem, json=payload).status_code == 401

    with api_client(create_app(settings)) as client:
        poll = client.post(
            "/api/v1/agent/poll",
            headers={"Authorization": "Bearer paired-token"},
            json={
                "installation_id": installation, "agent_version": "0.1.0", "boot_id": str(uuid4()),
                "configured_cores": 1, "configured_memory_mib": 1024,
                "observed_at": utcnow().isoformat(), "ready_for_assignment": False,
            },
        )
        assert poll.status_code == 200 and poll.json()["computer_id"] == computer_id
