from datetime import datetime, timedelta, timezone
from uuid import UUID

from orca_server.main import create_app
from orca_server.models.jobs import Job
from test_draft_contract import authenticated, create_draft


def test_creation_sort_keeps_stable_pages_with_ties_and_deleted_cursor(migrated, api_client):
    app = create_app(migrated)
    with api_client(app) as client:
        example = create_draft(client, authenticated(client))
        when = datetime(2026, 12, 25, tzinfo=timezone.utc)
        oldest, earlier_tie, later_tie, newest = (UUID(int=value) for value in (4, 2, 3, 1))
        with app.state.sessions.begin() as db:
            original = db.get(Job, UUID(example["id"]))
            for job_id, created_at in (
                (oldest, when), (earlier_tie, when + timedelta(seconds=1)),
                (later_tie, when + timedelta(seconds=1)), (newest, when + timedelta(seconds=2)),
            ):
                db.add(Job(id=job_id, author_id=original.author_id, project_id=original.project_id,
                           title="Sort fixture", created_at=created_at))

        def page(**params):
            response = client.get("/api/v1/jobs", params={"search": "Sort fixture", "limit": 2, **params})
            response.raise_for_status()
            data = response.json()
            return [UUID(item["id"]) for item in data["items"]], data["next_cursor"]

        assert page() == ([newest, earlier_tie], str(earlier_tie))
        assert page(cursor=str(earlier_tie)) == ([later_tie, oldest], None)
        ascending, cursor = page(sort="created_asc")
        assert ascending == [oldest, earlier_tie]
        assert page(sort="created_asc", cursor=cursor) == ([later_tie, newest], None)

        descending, cursor = page(sort="created_desc")
        assert descending == [newest, later_tie]
        with app.state.sessions.begin() as db:
            db.delete(db.get(Job, later_tie))
        assert page(sort="created_desc", cursor=cursor) == ([earlier_tie, oldest], None)

        invalid = client.get("/api/v1/jobs", params={"sort": "created_desc", "cursor": str(newest)})
        assert invalid.status_code == 422
