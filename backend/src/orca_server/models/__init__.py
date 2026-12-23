from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from orca_server.models import identity  # noqa: E402,F401
from orca_server.models import jobs, attempts, storage, monitoring  # noqa: E402,F401
