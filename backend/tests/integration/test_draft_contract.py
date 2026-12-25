from hashlib import sha256
from uuid import uuid4

from orca_server.main import create_app
from orca_server.models.identity import Computer
from sqlalchemy import select


def authenticated(client):
    origin = {"Origin": "https://orca.test"}
    result = client.post("/api/v1/session", json={"username": "alice", "password": "alice-password"}, headers=origin)
    assert result.status_code == 200
    return {**origin, "X-CSRF-Token": result.json()["csrf_token"]}


def create_draft(client, headers):
    project = client.post("/api/v1/projects", headers=headers, json={"name": f"Study {uuid4()}", "description": "SCF"})
    assert project.status_code == 201, project.text
    job = client.post("/api/v1/jobs", headers=headers, json={"project_id": project.json()["id"], "title": "Single point"})
    assert job.status_code == 201, job.text
    return job.json()


def begin(client, headers, job, path, data):
    base = f"/api/v1/jobs/{job['id']}/input/transfers"
    result = client.post(base, headers=headers, json={
        "client_transfer_id": str(uuid4()), "revision": job["revision"], "relative_path": path,
        "size_bytes": len(data), "sha256": sha256(data).hexdigest(),
    })
    assert result.status_code == 201, result.text
    return base + "/" + result.json()["transfer_id"]


def chunk(client, headers, url, data, offset):
    return client.put(url + "/chunks", headers={
        **headers, "Content-Type": "application/octet-stream", "Upload-Offset": str(offset),
        "X-Chunk-SHA256": sha256(data).hexdigest(),
    }, content=data)


def test_draft_resume_publish_submit(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        data = b"! SP\n* xyz 0 1\nH 0 0 0\n*\n"
        transfer = begin(client, headers, job, "folder/main.inp", data)
        assert chunk(client, headers, transfer, data[:5], 0).json()["committed_offset"] == 5
        assert chunk(client, headers, transfer, data[:5], 0).json()["committed_offset"] == 5
        assert chunk(client, headers, transfer, b"bad", 9).status_code == 409
        base = f"/api/v1/jobs/{job['id']}"
        assert len(client.get(base + "/input").json()["pending_transfers"]) == 1
        assert client.get(transfer).json()["committed_offset"] == 5
        with app.state.sessions.begin() as db:
            computer_id = str(db.scalar(select(Computer.id)))
        assert client.post(base + "/submit", headers=headers, json={"revision": job["revision"], "computer_id": computer_id}).status_code == 409
        assert chunk(client, headers, transfer, data[5:], 5).status_code == 200
        complete = client.post(transfer + "/complete", headers=headers, json={"revision": job["revision"]})
        assert complete.status_code == 200, complete.text
        entry = complete.json()["entry"]
        revision = complete.json()["revision"]
        assert client.post(transfer + "/complete", headers=headers, json={"revision": job["revision"]}).json() == complete.json()
        assert client.get(base + "/input/files/" + entry["id"]).content == data
        assert client.patch(base + "/draft", headers=headers, json={"revision": job["revision"], "main_input_path": "folder/main.inp"}).status_code == 409
        patched = client.patch(base + "/draft", headers=headers, json={"revision": revision, "main_input_path": "folder/main.inp", "computer_id": computer_id})
        assert patched.status_code == 200, patched.text
        submitted = client.post(base + "/submit", headers=headers, json={"revision": patched.json()["revision"], "computer_id": computer_id})
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["state"] == "queued"
        assert client.patch(base + "/draft", headers=headers, json={"revision": submitted.json()["revision"], "title": "late"}).status_code == 409


def test_abandon_and_unsafe_path(migrated, api_client):
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        base = f"/api/v1/jobs/{job['id']}/input/transfers"
        data = b"input"
        invalid = client.post(base, headers=headers, json={
            "client_transfer_id": str(uuid4()), "revision": job["revision"], "relative_path": "../escape",
            "size_bytes": len(data), "sha256": sha256(data).hexdigest(),
        })
        assert invalid.status_code in (403, 422)
        transfer = begin(client, headers, job, "one.inp", data)
        response = client.request("DELETE", transfer, headers=headers, json={"revision": job["revision"], "confirm": True})
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "abandoned"
        assert chunk(client, headers, transfer, data, 0).status_code == 409
        assert client.post(transfer + "/complete", headers=headers, json={"revision": response.json()["revision"]}).status_code == 409


def test_concurrent_publish_and_abandon(migrated, api_client):
    from concurrent.futures import ThreadPoolExecutor

    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        transfer = begin(client, headers, job, "job.inp", b"input")
        assert chunk(client, headers, transfer, b"input", 0).status_code == 200
        with ThreadPoolExecutor(max_workers=2) as pool:
            publishing = pool.submit(client.post, transfer + "/complete", headers=headers, json={"revision": job["revision"]})
            abandoning = pool.submit(client.request, "DELETE", transfer, headers=headers, json={"revision": job["revision"], "confirm": True})
            outcomes = [publishing.result(), abandoning.result()]
        assert sorted(response.status_code for response in outcomes) == [200, 409]
        info = client.get(f"/api/v1/jobs/{job['id']}/input").json()
        assert info["pending_transfers"] == []
        assert len(info["uploaded_entries"]) == (1 if outcomes[0].status_code == 200 else 0)


def test_submit_missing_reference_and_checksum_conflict(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as client:
        headers = authenticated(client)
        job = create_draft(client, headers)
        data = b"! SP\n* xyzfile 0 1 ../missing.xyz\n"
        transfer = begin(client, headers, job, "folder/main.inp", data)
        invalid = client.put(transfer + "/chunks", headers={
            **headers, "Content-Type": "application/octet-stream", "Upload-Offset": "0",
            "X-Chunk-SHA256": "0" * 64,
        }, content=data)
        assert invalid.status_code == 409
        assert invalid.json()["details"]["committed_offset"] == 0
        assert chunk(client, headers, transfer, data, 0).status_code == 200
        result = client.post(transfer + "/complete", headers=headers, json={"revision": job["revision"]})
        assert result.status_code == 200
        with app.state.sessions.begin() as db:
            computer_id = str(db.scalar(select(Computer.id)))
        base = f"/api/v1/jobs/{job['id']}"
        result = client.patch(base + "/draft", headers=headers, json={"revision": result.json()["revision"], "main_input_path": "folder/main.inp"})
        result = client.post(base + "/submit", headers=headers, json={"revision": result.json()["revision"], "computer_id": computer_id})
        assert result.status_code == 422
        assert result.json()["code"] == "missing_input_reference"
        assert client.get(base).json()["state"] == "draft"


def test_nested_project_api_refreshes_the_filesystem_tree(migrated, api_client):
    with api_client(create_app(migrated)) as client:
        headers = authenticated(client)
        root = client.post("/api/v1/projects", headers=headers, json={"name": "Study"}).json()
        response = client.post("/api/v1/projects", headers=headers, json={"name": "Series", "parent_id": root["id"]})
        assert response.status_code == 201
        child = response.json()
        assert child["parent_id"] == root["id"]
        assert child["relative_path"] == "Study/Series"
        assert child["revision"] == 0
        assert client.post("/api/v1/projects", headers=headers, json={"name": "Series", "parent_id": root["id"]}).status_code == 409
        assert (migrated.server.file_root / "projects/Study/Series/.orca-project.json").is_file()
        (migrated.server.file_root / "projects/Study/External").mkdir()
        children = client.get("/api/v1/projects", params={"parent_id": root["id"]}).json()["items"]
        assert {item["name"] for item in children} == {"Series", "External"}
        assert [item["id"] for item in client.get("/api/v1/projects").json()["items"]] == [root["id"]]
    with api_client(create_app(migrated)) as client:
        authenticated(client)
        assert client.get(f"/api/v1/projects/{child['id']}").json() == child
