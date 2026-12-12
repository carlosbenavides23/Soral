"""Linux descriptor-relative access and immutable record publication."""
from contextlib import contextmanager, suppress
import ctypes
import errno
import os
from pathlib import Path
import shutil
import stat
import sys
from uuid import uuid4

from .evidence import ID, EvidenceError


def io_error(exc: OSError, default: str) -> EvidenceError:
    codes = {
        errno.EACCES: "storage_permission", errno.EPERM: "storage_permission",
        errno.ENOSPC: "storage_full", errno.EDQUOT: "storage_full",
        errno.ELOOP: "unsafe_storage", errno.ENOTDIR: "unsafe_storage",
        errno.ENOENT: "evidence_missing",
    }
    return EvidenceError(codes.get(exc.errno, default))


def _private(info, mode):
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != mode:
        raise EvidenceError("unsafe_storage")


def _directory(name, parent=None, *, private=True):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if private:
            _private(os.fstat(fd), 0o700)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def directory(parent, name):
    fd = _directory(name, parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _reject_record_directory(fd, name):
    # Check against the anchored inode before creating or probing anything below it.
    markers = 0
    for marker in ("manifest.json", "manifest.sha256"):
        try:
            os.stat(marker, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            continue
        markers += 1
    if markers == 2 or (markers and ID.fullmatch(name)):
        raise EvidenceError("unsafe_storage")


@contextmanager
def root_directory(path, *, create=False):
    if sys.platform != "linux" or not hasattr(os, "O_PATH"):
        raise EvidenceError("storage_unavailable")
    fd = None
    try:
        try:
            parts = Path(path).absolute().parts[1:]
            # Walk even user-supplied path components without following any links.
            fd = _directory("/", private=not parts)
            for index, name in enumerate(parts):
                final = index == len(parts) - 1
                if create and name.startswith(".pending-") and ID.fullmatch(name.removeprefix(".pending-")):
                    raise EvidenceError("unsafe_storage")
                if final and create:
                    try:
                        os.mkdir(name, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                    else:
                        os.fsync(fd)
                child = _directory(name, fd, private=final)
                os.close(fd)
                fd = child
                if create:
                    _reject_record_directory(fd, name)
            if not os.path.isdir("/proc/self/fd"):
                raise EvidenceError("storage_unavailable")
        except (ValueError, UnicodeError):
            raise EvidenceError("unsafe_storage") from None
        except OSError as exc:
            raise io_error(exc, "storage_unavailable" if create else "evidence_unreadable") from None
        yield fd
    finally:
        if fd is not None:
            os.close(fd)


@contextmanager
def regular_file(parent, name):
    # O_PATH acquires the inode without opening a FIFO or a device for I/O.
    path_fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=parent)
    try:
        info = os.fstat(path_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise EvidenceError("unsafe_storage")
        _private(info, 0o600)
        # The proc descriptor refers to the same inode even if its name changes.
        with open(f"/proc/self/fd/{path_fd}", "rb") as stream:
            yield stream
    finally:
        os.close(path_fd)


def write_all(stream, data):
    size = stream.write(data)
    if size != len(data):
        raise EvidenceError("storage_write")


def write_file(parent, name, data, chunk):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    with os.fdopen(fd, "wb", buffering=0) as stream:
        _private(os.fstat(stream.fileno()), 0o600)
        view = memoryview(data)
        for offset in range(0, len(view), chunk):
            write_all(stream, view[offset:offset + chunk])
        os.fsync(stream.fileno())


def exclusive_rename():
    """Resolve Linux renameat2 through the standard library and fail closed."""
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise EvidenceError("storage_unavailable") from None
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int

    def publish(parent, source, target):
        if rename(parent, source.encode("ascii"), parent, target.encode("ascii"), 1):
            code = ctypes.get_errno()
            if code == errno.EEXIST:
                raise EvidenceError("storage_collision")
            if code in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV):
                raise EvidenceError("storage_unavailable")
            raise OSError(code, os.strerror(code))

    return publish


def check_publication(parent, publish):
    # Exercise RENAME_NOREPLACE on this filesystem before starting acquisition.
    probe = f".pending-{uuid4().hex}"
    os.mkdir(probe, 0o700, dir_fd=parent)
    try:
        try:
            publish(parent, probe, probe)
        except EvidenceError as exc:
            if exc.code != "storage_collision":
                raise
        else:
            raise EvidenceError("storage_unavailable")
    finally:
        os.rmdir(probe, dir_fd=parent)
    os.fsync(parent)


def discard_stage(parent, name):
    # The name belongs to this invocation. Never remove other invocations' stages.
    with suppress(OSError):
        shutil.rmtree(name, dir_fd=parent)
