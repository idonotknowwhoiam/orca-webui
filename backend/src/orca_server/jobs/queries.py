from sqlalchemy import func, select

from orca_server.api.computers import computer_info
from orca_server.jobs.drafts import job_info
from orca_server.models.identity import Computer
from orca_server.models.jobs import Job, TERMINAL_STATES


def dashboard(db, heartbeat: int) -> dict:
    active = ('preparing', 'running', 'transferring_results')
    visible = Job.archived_at.is_(None)
    def count(states):
        return db.scalar(select(func.count()).select_from(Job).where(visible, Job.state.in_(states)))
    active_jobs = db.scalars(select(Job).where(visible, Job.state.in_(active)).order_by(Job.updated_at.desc())).all()
    latest = db.scalars(select(Job).where(visible, Job.state.in_(TERMINAL_STATES)).order_by(Job.updated_at.desc()).limit(10)).all()
    return {'active_jobs': [job_info(db, job) for job in active_jobs],
            'counts': {'waiting': count(('queued', 'waiting_dependency')), 'blocked': count(('blocked',)), 'completed': count(TERMINAL_STATES)},
            'latest_results': [job_info(db, job) for job in latest],
            'computers': [computer_info(db, computer, heartbeat) for computer in db.scalars(
                select(Computer).where(Computer.archived_at.is_(None)).order_by(Computer.name))]}
