"""Transport-independent metadata and verified artifact access."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import os
from tempfile import TemporaryFile
from typing import BinaryIO

from .evidence import (
    CHUNK, DEFAULT_READ_BUDGET, DIGEST, ID, MAX_MANIFEST, EvidenceError, artifact_name, decode_manifest,
)
from .evidence_fs import directory, io_error, regular_file, root_directory, write_all


def _digest(parent, name, limit):
    with regular_file(parent, name) as stream:
        return stream.read(limit + 1)


def _membership(parent, expected):
    unseen = set(expected)
    with os.scandir(parent) as entries:
        for item in entries:
            if item.name not in unseen:
                raise EvidenceError("invalid_manifest")
            unseen.remove(item.name)
    if unseen:
        raise EvidenceError("evidence_missing")


class EvidenceReader:
    def __init__(self, root):
        self.root = root

    @classmethod
    @contextmanager
    def open(cls, path):
        with root_directory(path) as root:
            yield cls(root)

    def entries(self, *, unfinished=False):
        """Yield record IDs in directory order with no body I/O or global catalog."""
        try:
            with os.scandir(self.root) as entries:
                for item in entries:
                    if ID.fullmatch(item.name):
                        yield item.name
                    elif unfinished and item.name.startswith(".pending-"):
                        yield None
        except OSError as exc:
            raise io_error(exc, "evidence_unreadable") from None

    @contextmanager
    def record(self, evidence_id):
        if not ID.fullmatch(evidence_id):
            raise EvidenceError("unsafe_storage")
        try:
            with directory(self.root, evidence_id) as fd:
                data = _digest(fd, "manifest.json", MAX_MANIFEST)
                if len(data) > MAX_MANIFEST:
                    raise EvidenceError("manifest_limit")
                digest = _digest(fd, "manifest.sha256", 65)
                if (len(digest) != 65 or not digest.endswith(b"\n")
                        or DIGEST.fullmatch(digest[:64].decode("ascii", errors="replace")) is None
                        or digest[:64] != sha256(data).hexdigest().encode("ascii")):
                    raise EvidenceError("evidence_changed")
                yield EvidenceRecord(fd, decode_manifest(data, evidence_id))
        except OSError as exc:
            raise io_error(exc, "evidence_unreadable") from None


class VerifiedBody:
    """Read-only access to the private verified copy while its context is open."""
    def __init__(self, stream: BinaryIO):
        self._stream = stream

    def read(self, size=CHUNK):
        if not 0 <= size <= CHUNK:
            raise ValueError("Read size must be between zero and 64 KiB.")
        try:
            return self._stream.read(size)
        except OSError as exc:
            raise io_error(exc, "evidence_unreadable") from None

    def seek(self, offset):
        return self._stream.seek(offset)

    @property
    def closed(self):
        return self._stream.closed


class EvidenceRecord:
    def __init__(self, fd, manifest):
        self._fd = fd
        self.manifest = manifest

    def exchange(self, hop=None):
        index = self.manifest["acquisition"]["selected_exchange_index"] if hop is None else hop
        if index is None:
            return None
        exchanges = self.manifest["exchanges"]
        if not 0 <= index < len(exchanges):
            raise EvidenceError("hop_missing")
        return exchanges[index]

    def _artifacts(self):
        return {artifact_name(entry["hop_index"]): entry["body"]
                for entry in self.manifest["exchanges"] if entry["body"] is not None}

    def check_membership(self):
        bodies = self._artifacts()
        expected = {"manifest.json", "manifest.sha256"}
        if bodies:
            expected.add("bodies")
        _membership(self._fd, expected)
        if bodies:
            with directory(self._fd, "bodies") as folder:
                _membership(folder, bodies)

    @staticmethod
    def _check_body(folder, name, descriptor, snapshot=None, *, snapshot_limit=None):
        expected = descriptor["retained_bytes"]
        digest = sha256()
        with regular_file(folder, name) as stream:
            if os.fstat(stream.fileno()).st_size != expected:
                raise EvidenceError("evidence_changed")
            remaining = expected
            allowance = snapshot_limit
            while remaining:
                block = stream.read(min(CHUNK, remaining))
                if not block:
                    raise EvidenceError("evidence_changed")
                remaining -= len(block)
                digest.update(block)
                if snapshot is not None:
                    if allowance is not None:
                        if len(block) > allowance:
                            raise EvidenceError("snapshot_limit")
                        allowance -= len(block)
                    write_all(snapshot, block)
            if stream.read(1) or digest.hexdigest() != descriptor["sha256"]:
                raise EvidenceError("evidence_changed")

    def verify_artifacts(self):
        """Yield one result per artifact so verification can count completed checks."""
        bodies = self._artifacts()
        self.check_membership()
        if bodies:
            with directory(self._fd, "bodies") as folder:
                for name, descriptor in bodies.items():
                    self._check_body(folder, name, descriptor)
                    yield name

    @contextmanager
    def verified_body(self, hop=None, *, max_read_bytes=DEFAULT_READ_BUDGET):
        """Yield a verified, seekable stream valid for the duration of the context."""
        self.check_membership()
        entry = self.exchange(hop)
        descriptor = None if entry is None else entry["body"]
        if descriptor is None:
            yield None
            return
        name = artifact_name(entry["hop_index"])
        with directory(self._fd, "bodies") as folder:
            if descriptor["retained_bytes"] <= CHUNK:
                with BytesIO() as buffer:
                    self._check_body(folder, name, descriptor, buffer)
                    verified = buffer.getvalue()
                with BytesIO(verified) as stream:
                    yield VerifiedBody(stream)
            else:
                if descriptor["retained_bytes"] > max_read_bytes:
                    raise EvidenceError("snapshot_limit")
                # Anonymous private file with a caller-controlled logical byte limit.
                try:
                    snapshot = TemporaryFile(mode="w+b")
                except OSError as exc:
                    raise io_error(exc, "storage_write") from None
                with snapshot:
                    try:
                        self._check_body(folder, name, descriptor, snapshot, snapshot_limit=max_read_bytes)
                        snapshot.flush()
                        snapshot.seek(0)
                    except OSError as exc:
                        raise io_error(exc, "evidence_unreadable") from None
                    yield VerifiedBody(snapshot)
