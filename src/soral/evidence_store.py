"""Write independent evidence records and account for one saving invocation."""
from contextlib import contextmanager
from hashlib import sha256
import os
from uuid import uuid4

from .evidence import (
    CHUNK, VERSION, DEFAULT_BUDGET, EvidenceError, build_manifest, decode_manifest, encode_manifest,
)
from .evidence_fs import (
    check_publication, directory, discard_stage, exclusive_rename, io_error, root_directory, write_file,
)


class EvidenceWriter:
    def __init__(self, root, budget, publish):
        self.root = root
        self.remaining = budget
        self.run_id = uuid4().hex
        self.publish = publish
        self.exhausted = budget == 0

    @classmethod
    @contextmanager
    def open(cls, path, budget=DEFAULT_BUDGET):
        with root_directory(path, create=True) as root:
            publish = exclusive_rename()
            try:
                check_publication(root, publish)
            except OSError as exc:
                raise io_error(exc, "storage_unavailable") from None
            yield cls(root, budget, publish)

    def save(self, request, result, input_index=0, completion_index=0):
        evidence_id = uuid4().hex
        if self.remaining == 0:
            raise EvidenceError("storage_limit")
        manifest, bodies = build_manifest(request, result, evidence_id, self.run_id,
                                          input_index, completion_index)
        data = encode_manifest(manifest)
        decode_manifest(data, evidence_id)
        checksum = sha256(data).hexdigest().encode("ascii") + b"\n"
        size = len(data) + len(checksum) + sum(map(len, bodies.values()))
        if size > self.remaining:
            self.exhausted = True
            raise EvidenceError("storage_limit")
        stage = f".pending-{uuid4().hex}"
        created = False
        # Charge dirty staging data if cleanup or post-publication sync fails.
        staged_bytes = 0
        published = False
        try:
            os.mkdir(stage, 0o700, dir_fd=self.root)
            created = True
            with directory(self.root, stage) as record:
                if bodies:
                    os.mkdir("bodies", 0o700, dir_fd=record)
                    with directory(record, "bodies") as body_dir:
                        for name, body in bodies.items():
                            staged_bytes += len(body)
                            write_file(body_dir, name, body, CHUNK)
                        os.fsync(body_dir)
                staged_bytes += len(data)
                write_file(record, "manifest.json", data, CHUNK)
                staged_bytes += len(checksum)
                write_file(record, "manifest.sha256", checksum, CHUNK)
                os.fsync(record)
            self.publish(self.root, stage, evidence_id)
            published = True
            try:
                os.fsync(self.root)
            except OSError:
                raise EvidenceError("publication_uncertain") from None
        except OSError as exc:
            raise io_error(exc, "storage_write") from None
        finally:
            if published:
                self.remaining -= size
            elif created:
                discard_stage(self.root, stage)
                try:
                    os.stat(stage, dir_fd=self.root, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                except OSError:
                    self.remaining -= staged_bytes
                else:
                    self.remaining -= staged_bytes
            self.exhausted |= self.remaining == 0

        return {"status": "saved", "id": evidence_id, "run_id": self.run_id,
                "schema_version": VERSION}
