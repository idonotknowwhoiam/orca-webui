from hashlib import sha256
from uuid import uuid4

import pytest

from orca_server.api.errors import ApiError
from orca_server.files.storage import Storage


def test_durable_chunk_and_replay(tmp_path):
    storage = Storage(tmp_path)
    object_id = uuid4()
    first, second = b"first", b"second"
    assert storage.append(object_id, 0, 0, first, sha256(first).hexdigest()) == len(first)
    # Simulate a crash after bytes reached disk but before the offset committed.
    with storage.part_path(object_id).open("ab") as file:
        file.write(b"uncommitted")
    assert storage.append(object_id, len(first), 0, first, sha256(first).hexdigest()) == len(first)
    with pytest.raises(ApiError):
        storage.append(object_id, len(first), 0, b"wrong", sha256(b"wrong").hexdigest())
    assert storage.append(object_id, len(first), len(first), second, sha256(second).hexdigest()) == len(first + second)
    digest = sha256(first + second).hexdigest()
    final = storage.seal(object_id, len(first + second), digest)
    assert final.read_bytes() == first + second
    assert storage.seal(object_id, len(first + second), digest) == final
    assert storage.append(object_id, len(first + second), 0, first, sha256(first).hexdigest()) == len(first + second)


def test_missing_confirmed_prefix_is_never_recreated(tmp_path):
    storage = Storage(tmp_path)
    object_id = uuid4()
    with pytest.raises(ApiError) as error:
        storage.append(object_id, 10, 10, b"tail", sha256(b"tail").hexdigest())
    assert error.value.status == 409
    assert not storage.part_path(object_id).exists()
