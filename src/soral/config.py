"""Minimal persistent configuration, using TOML and atomic replacement."""
import os
from pathlib import Path
import stat
import tempfile
import tomllib

DEFAULTS = {"warning": True}
MAX_CONFIG_BYTES = 16 * 1024

def config_path() -> Path:
    base = os.environ.get("SORAL_CONFIG_HOME") or os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "soral" / "config.toml"

def _check_config_path(path: Path) -> None:
    if path.parent.is_symlink():
        raise PermissionError("configuration directory must not be a symlink")
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return
    if stat.S_ISLNK(mode):
        raise PermissionError("configuration file must not be a symlink")
    if not stat.S_ISREG(mode):
        raise ValueError("configuration path must point to a regular file")


def load(path: Path) -> dict:
    _check_config_path(path)
    try:
        with path.open("rb") as f:
            raw = f.read(MAX_CONFIG_BYTES + 1)
    except FileNotFoundError:
        return DEFAULTS.copy()
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("configuration file exceeds 16 KiB")
    data = tomllib.loads(raw.decode("utf-8"))
    if set(data) - DEFAULTS.keys() or any(type(v) is not bool for v in data.values()):
        raise ValueError("configuration supports only boolean warning")
    return DEFAULTS | data

def save(path: Path, data: dict) -> None:
    _check_config_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".soral-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(f"warning = {str(data['warning']).lower()}\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
