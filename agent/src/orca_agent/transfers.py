"""Bounded transfers, complete terminal inventory, and receipt-guarded cleanup."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import stat
from uuid import UUID, uuid5

from orca_agent.state import digest

CHUNK_BYTES = 4 * 1024 * 1024


class InventoryError(RuntimeError):
    pass


def safe_path(path: str) -> str:
    if not path or path.startswith("/") or "\\" in path or "\x00" in path or re.match(r"^[A-Za-z]:", path):
        raise ValueError("Invalid relative path")
    if any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("Invalid relative path")
    return path


def fsync_directory(path: Path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def hash_file(path: Path | str, *, dir_fd: int | None = None) -> tuple[int, str]:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise InventoryError("File is not a regular single-link file")
        hasher = sha256()
        count = 0
        while chunk := os.read(fd, CHUNK_BYTES):
            count += len(chunk)
            hasher.update(chunk)
        after = os.fstat(fd)
        current = os.stat(path, follow_symlinks=False, dir_fd=dir_fd)
        if (before.st_size != count or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ino != current.st_ino or before.st_dev != current.st_dev or after.st_nlink != 1):
            raise InventoryError("File changed during inventory")
        return count, hasher.hexdigest()
    finally:
        os.close(fd)


def materialize(client, assignment: dict, manifest: dict, attempt_root: Path):
    descriptor = {key: manifest[key] for key in ("manifest_id", "main_input_path", "entries")}
    if digest(descriptor) != manifest["digest"] or manifest["digest"] != assignment["manifest_digest"]:
        raise ValueError("Prepared manifest digest mismatch")
    if manifest["manifest_id"] != assignment["prepared_manifest_id"]:
        raise ValueError("Prepared manifest identity mismatch")
    work = attempt_root / "work"
    metadata = attempt_root / "metadata"
    downloads = metadata / "downloads"
    work.mkdir(parents=True, exist_ok=True)
    downloads.mkdir(parents=True, exist_ok=True, mode=0o700)
    paths = [safe_path(entry["relative_path"]) for entry in manifest["entries"]]
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate prepared path")
    for path in paths:
        parts = path.split("/")
        if any("/".join(parts[:index]) in paths for index in range(1, len(parts))):
            raise ValueError("Prepared file/directory path conflict")
    for entry in manifest["entries"]:
        relative = safe_path(entry["relative_path"])
        target = work / relative
        part = downloads / str(UUID(entry["entry_id"]))
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if hash_file(target) != (entry["size_bytes"], entry["sha256"]):
                raise InventoryError("Existing prepared file differs from manifest")
            continue
        if target.is_symlink() or any(parent.is_symlink() for parent in target.parents if parent != work.parent):
            raise InventoryError("Prepared path contains a symbolic link")
        offset = part.stat().st_size if part.exists() else 0
        if offset > entry["size_bytes"]:
            raise InventoryError("Local download exceeds expected file size")
        if offset < entry["size_bytes"]:
            url = f"/attempts/{assignment['attempt_id']}/input-files/{entry['entry_id']}"
            headers = {"Range": f"bytes={offset}-"} if offset else {}
            with client.stream("GET", url, headers=headers) as response:
                response.raise_for_status()
                if offset and response.status_code != 206:
                    raise InventoryError("Server did not honor download range")
                if response.headers.get("X-File-SHA256") != entry["sha256"]:
                    raise InventoryError("Download checksum header mismatch")
                with part.open("ab") as stream:
                    for data in response.iter_bytes(chunk_size=CHUNK_BYTES):
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
        else:
            with part.open("ab") as stream:
                os.fsync(stream.fileno())
        if hash_file(part) != (entry["size_bytes"], entry["sha256"]):
            raise InventoryError("Prepared file checksum mismatch")
        os.replace(part, target)
        fsync_directory(target.parent)
        fsync_directory(downloads)


def inventory_tree(work: Path):
    files, diagnostics = [], []

    def collect(descriptor: int, prefix: str = ""):
        with os.scandir(descriptor) as children:
            for child in children:
                relative = f"{prefix}/{child.name}" if prefix else child.name
                metadata = child.stat(follow_symlinks=False)
                if stat.S_ISDIR(metadata.st_mode):
                    nested = os.open(child.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
                    try:
                        collect(nested, relative)
                    finally:
                        os.close(nested)
                elif not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                    diagnostics.append({"code": "prohibited_file", "relative_path": relative,
                                        "message": "Link or nonregular file excluded"})
                else:
                    safe_path(relative)
                    size, checksum = hash_file(child.name, dir_fd=descriptor)
                    files.append(("work_file", relative, size, checksum))
    try:
        descriptor = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            collect(descriptor)
        finally:
            os.close(descriptor)
    except (OSError, ValueError) as exc:
        raise InventoryError("Complete result inventory cannot be established") from exc
    return files, diagnostics


def inventory(attempt_id: str, root: Path, main_input_path: str, *, remaining=False) -> dict:
    work = root / "work"
    metadata = root / "metadata"
    if work.is_symlink() or metadata.is_symlink():
        raise InventoryError("Attempt directory was replaced")
    if remaining and not work.exists():
        files, diagnostics = [], []
    else:
        files, diagnostics = inventory_tree(work)
    for kind, name, relative in (
        ("stdout", "stdout.log", "stdout.log"), ("stderr", "stderr.log", "stderr.log"),
        ("executed_input", "executed.inp", main_input_path),
    ):
        path = metadata / name
        if remaining and not path.exists() and not path.is_symlink():
            continue
        if kind == "executed_input" and not path.exists() and not path.is_symlink():
            continue
        try:
            size, checksum = hash_file(path)
        except OSError as exc:
            raise InventoryError("Protected result file cannot be read") from exc
        files.append((kind, relative, size, checksum))
    items = [
        {"client_transfer_id": str(uuid5(UUID(attempt_id), f"{kind}:{relative}")),
         "kind": kind, "relative_path": relative, "size_bytes": size, "sha256": checksum}
        for kind, relative, size, checksum in sorted(files)
    ]
    diagnostics.sort(key=lambda row: (row["code"], row.get("relative_path", ""), row["message"]))
    document = {"entries": items, "diagnostics": diagnostics}
    return {**document, "manifest_digest": digest(document)}


def result_path(root: Path, entry: dict) -> Path:
    kind = entry["kind"]
    if kind == "work_file":
        return root / "work" / safe_path(entry["relative_path"])
    return root / "metadata" / {"stdout": "stdout.log", "stderr": "stderr.log", "executed_input": "executed.inp"}[kind]


def upload(client, path: Path, url: str, offset: int, size: int, on_offset=None):
    if offset > size or not path.is_file():
        raise InventoryError("Server offset differs from local file")
    if on_offset is not None:
        on_offset(offset)
    with path.open("rb") as stream:
        stream.seek(offset)
        while offset < size:
            block = stream.read(min(CHUNK_BYTES, size - offset))
            if not block:
                raise InventoryError("Local result shortened during upload")
            response = client.put(url + "/chunks", content=block, headers={
                "Content-Type": "application/octet-stream", "Upload-Offset": str(offset),
                "X-Chunk-SHA256": sha256(block).hexdigest(),
            })
            response.raise_for_status()
            new_offset = response.json()["committed_offset"]
            if new_offset != offset + len(block):
                raise InventoryError("Server upload cursor differs")
            offset = new_offset
            if on_offset is not None:
                on_offset(offset)


def file_descriptors(manifest: dict) -> list:
    return [{key: entry[key] for key in ("kind", "relative_path", "size_bytes", "sha256")} for entry in manifest["entries"]]


def verify_receipt(attempt_id: str, manifest: dict, receipt: dict):
    if receipt["attempt_id"] != attempt_id or receipt["manifest_digest"] != manifest["manifest_digest"]:
        raise InventoryError("Receipt does not match this attempt")
    if receipt["files"] != file_descriptors(manifest):
        raise InventoryError("Receipt file descriptors differ")
    if digest({key: value for key, value in receipt.items() if key != "receipt_digest"}) != receipt["receipt_digest"]:
        raise InventoryError("Receipt checksum differs")


def cleanup(attempt_id: str, root: Path, main_input_path: str, manifest: dict, receipt: dict):
    verify_receipt(attempt_id, manifest, receipt)
    if not root.exists():
        return
    if root.is_symlink():
        raise InventoryError("Attempt root was replaced")
    current = inventory(attempt_id, root, main_input_path, remaining=True)
    previous = { (entry["kind"], entry["relative_path"]): entry for entry in manifest["entries"] }
    for entry in current["entries"]:
        if previous.get((entry["kind"], entry["relative_path"])) != entry:
            raise InventoryError("New or changed result file prevents cleanup")
    if any(item not in manifest["diagnostics"] for item in current["diagnostics"]):
        raise InventoryError("New prohibited file prevents cleanup")
    shutil.rmtree(root)
    fsync_directory(root.parent)
