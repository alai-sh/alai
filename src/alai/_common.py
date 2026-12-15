# Copyright: (c) 2026, Jordan Borean (@jborean93) <jborean93@gmail.com>
# MIT License (see LICENSE or https://opensource.org/licenses/MIT)

"""What several modules share: the error type the CLI reports, and what reading ``alai.toml`` needs in both ``_config``
and ``_manifest``."""

from __future__ import annotations

import collections.abc as _c
import os
import re

# typing.TYPE_CHECKING without importing typing, which this module, loaded by every command, otherwise doesn't need.
TYPE_CHECKING = False
if TYPE_CHECKING:
    from alai_core.semver import Version
    from alai_core.toml import Document

NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")
"""Index and group names: lowercase, so each is spelled one way in files and on the command line."""


def no_group(flag: str, name: str, known: _c.Iterable[str]) -> ConfigError:
    """The error for ``flag`` naming a group that alai.toml, with the groups ``known``, doesn't have."""
    have = ", ".join(f"'{g}'" for g in sorted(known))
    return ConfigError(f"{flag}: alai.toml has no group '{name}'" + (f" (it has {have})" if have else ""))


def check_name_of(kind: str, name: str, where: str) -> None:
    """Refuse ``name``, as an index or group name (``kind``), unless ``NAME_RE`` matches it."""
    if not NAME_RE.fullmatch(name):
        raise ConfigError(
            f"{where}: invalid {kind} name '{name}', use lowercase letters, digits, '-' and '_', starting with a "
            + "letter or digit"
        )


SHA256_RE = re.compile(r"[0-9a-f]{64}")
"""A SHA-256 as the index, the lock and the cache write one: lowercase hex."""


class Error(Exception):
    """A failure to report to the user as ``error: <message>``, without a traceback, then a ``hint: `` line for each
    of ``hint``, which says what to do about it."""

    def __init__(self, message: str, *, hint: str | _c.Sequence[str] | None = None) -> None:
        super().__init__(message)
        self.hints = as_hints(hint)


def as_hints(hint: str | _c.Sequence[str] | None) -> tuple[str, ...]:
    """``hint`` as the hints it holds: one string, several, or none."""
    if hint is None:
        return ()
    return (hint,) if isinstance(hint, str) else tuple(hint)


EXIT_ERROR = 2
"""An ``Error`` was reported, or the command line was wrong, as argparse exits."""
EXIT_STALE = 1
"""``--check`` or ``--locked`` found the lock missing, or resolving would change it."""
EXIT_NOT_FOUND = 1
"""Nothing matched, as ``uv pip show`` exits 1 for a package it can't find. uv says so with a warning, but alai
reports it as an error, since the exit code says one happened and -q mustn't hide why."""


MAX_THREADS = 4
"""The most extracting, and the most installing, at once, or one per CPU if there are fewer: both write to the disk,
and more writers only contend there. On a 16-thread machine with btrfs, sivel.acd cold took 6.09 s with 16 of each,
5.15 s with 4 and 5.05 s with 2, and 4 was the best warm and for the largest collections; on a 6-CPU VM with XFS, 2 and
3 beat 6. Only on tmpfs did more win (1.45 s with 16 against 1.65 s with 4)."""


def worker_threads() -> int:
    """How many artifacts extract, and how many collections install, at once: see ``MAX_THREADS``."""
    return min(os.cpu_count() or 1, MAX_THREADS)


class ConfigError(Error):
    """A config file, environment variable or flag holds an invalid value."""


class Record:
    """A value class with equality and repr from its ``__slots__``.

    Used instead of dataclasses, which cost ~3.5 ms to import and apply on every command.
    """

    __slots__: tuple[str, ...] = ()

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and all(getattr(self, n) == getattr(other, n) for n in self.__slots__)

    def __repr__(self) -> str:
        fields = ", ".join(f"{n}={getattr(self, n)!r}" for n in self.__slots__)
        return f"{type(self).__name__}({fields})"


def as_table(value: object) -> dict[str, object] | None:
    # TOML tables and JSON objects always have string keys.
    return value if isinstance(value, dict) else None  # pyright: ignore[reportUnknownVariableType]


def as_list(value: object) -> list[object] | None:
    # TOML and JSON arrays come back as list[Any]; this names them as list[object] for the type checker.
    return value if isinstance(value, list) else None  # pyright: ignore[reportUnknownVariableType]


def as_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def string_list(value: object) -> list[str] | None:
    """``value`` when it's a list of strings, else None, for the caller to say what it must be."""
    items = as_list(value)
    if items is None or not all(isinstance(v, str) for v in items):
        return None
    return items  # pyright: ignore[reportReturnType]


def sha256_file(path: str) -> str:
    """The SHA-256 of the file at ``path``, read in chunks; OSError if it can't be read."""
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def file_url_to_path(url: str) -> str:
    """The path a ``file://`` URL names; ValueError if it names another host, which only Windows can reach."""
    import urllib.parse
    import urllib.request

    parts = urllib.parse.urlsplit(url)
    if parts.netloc not in ("", "localhost"):
        raise ValueError("a file URL can't name another host")
    return urllib.request.url2pathname(parts.path)


def inside(path: str, parent: str) -> bool:
    """Whether ``path`` is ``parent`` or under it. Both are absolute and resolved alike (``os.path.realpath``) by
    the caller, so a symlink doesn't hide one in the other."""
    return os.path.commonpath((path, parent)) == parent


WORKDIR_PREFIX = ".tmp-"
"""What a ``cache_workdir`` is named with, in the cache directory it's made in."""
_WORKDIR_STALE = 24 * 60 * 60
"""How old a work directory is before a killed run is taken to have left it: a day, far longer than a download or an
extraction takes."""


def cache_workdir(root: str) -> str:
    """A new temporary directory in the cache directory ``root``, made if it isn't there, for the caller to remove.
    The work directories a killed run left there are removed once they're a day old. OSError if it can't be made."""
    import contextlib
    import shutil
    import tempfile
    import time

    os.makedirs(root, exist_ok=True)
    cutoff = time.time() - _WORKDIR_STALE
    for name in os.listdir(root):
        if name.startswith(WORKDIR_PREFIX):
            path = os.path.join(root, name)
            with contextlib.suppress(OSError):
                if os.lstat(path).st_mtime < cutoff:
                    shutil.rmtree(path, ignore_errors=True)
    return tempfile.mkdtemp(dir=root, prefix=WORKDIR_PREFIX)


def rename_into_cache(source: str, target: str) -> None:
    """Move the directory ``source`` to ``target`` in the cache. When another alai put ``target`` there meanwhile,
    theirs is as good as ours and is kept; any other OSError is raised."""
    try:
        os.rename(source, target)
    except OSError:
        if not os.path.isdir(target):
            raise


def manifest_info(path: str) -> tuple[str, Version] | None:
    """The collection the ``MANIFEST.json`` at ``path`` is for, with its version, or None if it can't be read or
    doesn't say."""
    import json

    from alai_core.semver import Version

    try:
        with open(path, "rb") as f:
            info = json.load(f)["collection_info"]
        return f"{info['namespace']}.{info['name']}", Version(info["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_atomic(path: str, data: bytes, *, mode: int | None = None) -> None:
    """Write ``data`` to ``path`` beside it and rename it over, so a reader never sees half a file; with ``mode``,
    the permissions to give it, else the umask's. OSError if it can't be written, with nothing left behind."""
    import contextlib
    import secrets

    temp = f"{path}.{secrets.token_hex(4)}.tmp"
    try:
        with open(temp, "xb") as f:
            f.write(data)
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temp)
        raise


def read_toml(path: str) -> dict[str, object]:
    """The TOML file at ``path``: a config file, ``alai.toml`` or ``alai.lock``."""
    # Imported here so a command run without any config files never loads the extension for it.
    from alai_core.toml import TomlError, read

    try:
        return read(path)
    except (TomlError, OSError) as e:
        raise _toml_error(path, e) from e


def read_toml_document(path: str) -> Document:
    """The TOML file at ``path`` to edit, ``alai.toml`` for ``alai add``, read as ``read_toml`` reads one."""
    from alai_core.toml import Document, TomlError

    try:
        return Document.from_path(path)
    except (TomlError, OSError) as e:
        raise _toml_error(path, e) from e


def home_path(path: str) -> str:
    """``path`` with a leading home directory shortened to ``~``, for display."""
    home = os.path.expanduser("~")
    if home != "~" and (path == home or path.startswith(home + os.sep)):
        return "~" + path[len(home) :]
    return path


def _toml_error(path: str, e: Exception) -> ConfigError:
    """A file that can't be read, or isn't UTF-8 or valid TOML, as an error naming it."""
    if isinstance(e, OSError):
        return ConfigError(f"can't read {home_path(path)}: {e.strerror or e}")
    return ConfigError(f"{home_path(path)}: invalid TOML: {e}")


TRUE_WORDS = frozenset(("1", "true", "yes", "on"))
FALSE_WORDS = frozenset(("0", "false", "no", "off"))
"""The words a boolean environment variable takes, in any case."""


def parse_bool(value: str, where: str) -> bool:
    """``value`` as one of the boolean words, in any case; ConfigError naming ``where`` if it's none of them."""
    lowered = value.lower()
    if lowered in TRUE_WORDS:
        return True
    if lowered in FALSE_WORDS:
        return False
    raise ConfigError(f"{where}: expected a boolean (1, true, yes, on, 0, false, no, off), got '{value}'")


def env_bool(environ: _c.Mapping[str, str], name: str) -> bool:
    """The boolean environment variable ``name``: False when unset or empty."""
    value = environ.get(name) or ""
    return parse_bool(value, name) if value else False


def selects(selection: bool | _c.Collection[str], name: str) -> bool:
    """Whether ``name`` is in ``selection``: everything (True), nothing (False), or the names given, as ``--upgrade``
    and ``--upgrade-collection``, or ``--reinstall`` and ``--reinstall-collection``, choose collections."""
    return selection is True or (selection is not False and name in selection)
