"""Canonical logical file paths, independent of server storage layout."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
from uuid import UUID


class PathError(ValueError):
    pass


def _validate_spelling(path: str) -> None:
    if not path or path.startswith("/") or "\\" in path or "\x00" in path or re.match(r"^[A-Za-z]:", path):
        raise PathError("Invalid relative path")


def canonical_path(path: str) -> str:
    _validate_spelling(path)
    if any(part in {"", ".", ".."} for part in path.split("/")):
        raise PathError("Expected canonical relative path")
    return path


def resolve_reference(main_input_path: str, reference: str) -> str:
    parts = canonical_path(main_input_path).split("/")[:-1]
    _validate_spelling(reference)
    for part in reference.split("/"):
        if part == "":
            raise PathError("Empty reference path segment")
        if part == ".":
            continue
        if part == "..":
            if not parts:
                raise PathError("Reference escapes input root")
            parts.pop()
        else:
            parts.append(part)
    return canonical_path("/".join(parts))


def validate_tree(paths) -> None:
    files = set()
    for path in paths:
        path = canonical_path(path)
        if path in files:
            raise PathError("Duplicate file path")
        files.add(path)
    for path in files:
        parts = path.split("/")
        for index in range(1, len(parts)):
            if "/".join(parts[:index]) in files:
                raise PathError("File and directory paths conflict")


def storage_key(blob_id: UUID) -> str:
    return f"objects/{blob_id.hex[:2]}/{blob_id}"


@contextmanager
def open_regular(root: Path, relative_path: str):
    """Open through directory descriptors, refusing symlinks and hardlinks."""
    parts = canonical_path(relative_path).split("/")
    directory = None
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        file_descriptor = os.open(
            parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory,
        )
    except OSError:
        raise PathError("File cannot be opened safely") from None
    finally:
        if directory is not None:
            os.close(directory)
    try:
        metadata = os.fstat(file_descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise PathError("Expected a regular file with a single link")
        stream = os.fdopen(file_descriptor, "rb")
    except BaseException:
        os.close(file_descriptor)
        raise
    with stream:
        yield stream
