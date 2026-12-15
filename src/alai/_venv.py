# Copyright: (c) 2026, Jordan Borean (@jborean93) <jborean93@gmail.com>
# MIT License (see LICENSE or https://opensource.org/licenses/MIT)

"""The Python virtual environment ``alai run`` runs a command in: which one ``python_venv`` chooses, whether it can
still run, the environment variables that activate it as its ``activate`` script would, and the warnings when the
ansible-core in it doesn't fit the project.

POSIX only, as ``alai run`` replaces itself with ``os.execve``: a venv's scripts are in ``bin/`` and its packages in
``lib/<python>/site-packages``. Where ``sys.platlibdir`` is ``lib64``, as on Fedora, packages with compiled code go
under ``lib64/`` instead, a directory of its own in a venv ``python -m venv`` makes. Only ``lib/`` is read: every venv
has it, and ansible-core, which is pure Python, is always installed there.
"""

from __future__ import annotations

import collections.abc as _c
import os
import re

from ._common import Error, Record, home_path, inside
from ._config import Settings
from ._manifest import Manifest
from ._output import debug, shown_path, warn

VENV_DIR = ".venv"
"""The virtual environment ``auto`` looks for beside the project's config file, as uv puts one there."""

_VERSIONED_RE = re.compile(r"[a-z]*(\d+\.\d+t?)")
"""A name ending in a Python version, such as ``python3.13``, or ``python3.14t`` for a free-threaded build. A venv's
``lib/`` directory is named so, and an interpreter's file often is too, as ``/usr/bin/python3.13`` is. Only the
version is compared, whatever the implementation's name before it."""


class Venv(Record):
    """A virtual environment whose ``bin/python`` is there to run."""

    __slots__ = ("path", "python", "site_packages")

    def __init__(self, path: str, python: str | None, site_packages: str | None) -> None:
        self.path = path
        """The venv's directory, absolute."""
        self.python = python
        """``bin/python``'s version, such as ``3.13``, or ``3.14t`` for a free-threaded build, or None when it can't
        be told without starting it."""
        self.site_packages = site_packages
        """Where ``bin/python`` loads packages from, or None when the venv has none for it, as when ``bin/python``
        has become another Python since the packages were installed."""

    @property
    def bin_dir(self) -> str:
        return os.path.join(self.path, "bin")


def find_venv(settings: Settings, environ: _c.Mapping[str, str]) -> Venv | None:
    """The virtual environment ``python_venv`` chooses, checked that it can run, or None to run without one.

    Raises Error when the one chosen is missing or can't run. alai doesn't fix or recreate it, as it doesn't own it,
    and falling back to whatever is on ``PATH`` would hide the problem.
    """
    value = settings.python_venv
    source = settings.sources["python_venv"]
    if value == "none":
        debug(f"Not activating a virtual environment because python_venv is none (from {home_path(source)})")
        return None
    if value == "active":
        if active := environ.get("VIRTUAL_ENV"):
            path = os.path.abspath(active)
            debug(f"Using the active virtual environment {home_path(path)}, from VIRTUAL_ENV")
            return check_venv(path, "from VIRTUAL_ENV")
        debug(f"Looking for {VENV_DIR} in the project root because VIRTUAL_ENV isn't set")
    if value in ("auto", "active"):
        path = os.path.join(settings.project.root, VENV_DIR)
        if not os.path.isdir(path):
            debug(f"Not activating a virtual environment because there's no {home_path(path)}")
            return None
        # Without pyvenv.cfg its Python wouldn't run as a venv's, so a .venv without one is something else. uv uses
        # it anyway, but a path asked for by name is an error below.
        if not os.path.isfile(os.path.join(path, "pyvenv.cfg")):
            debug(f"Not activating {home_path(path)} because it has no pyvenv.cfg")
            return None
        debug(f"Using the virtual environment {home_path(path)}")
        return check_venv(path)
    debug(f"Using the virtual environment {home_path(value)}, from {home_path(source)}")
    return check_venv(value, f"python_venv from {home_path(source)}")


def check_venv(path: str, why: str = "") -> Venv:
    """The virtual environment at ``path`` once it's checked: it has a ``pyvenv.cfg`` and a ``bin/python``, or it's an
    error. ``why`` says where ``path`` came from, for errors, when the path alone doesn't.

    A warning says when ``bin/python`` isn't the Python its packages are for. That catches a venv whose ``bin/python``
    links to an unversioned ``/usr/bin/python3``, which a system upgrade can move to a newer Python that doesn't see
    the packages installed for the old one. The venv is still used, as uv run --no-sync does, so a command that
    doesn't need its packages still runs, and one that does fails after the warning says why.

    Nothing is started, as that would slow every run, so the version is read from file names and ``pyvenv.cfg``.
    """
    shown = shown_path(path) + (f" ({why})" if why else "")
    if not os.path.isdir(path):
        raise Error(f"the virtual environment {shown} doesn't exist")
    if not os.path.isfile(os.path.join(path, "pyvenv.cfg")):
        raise Error(f"{shown} isn't a virtual environment because it has no pyvenv.cfg")
    python = os.path.join(path, "bin", "python")
    if not os.path.isfile(python):
        raise Error(
            f"the virtual environment {shown} can't run because its bin/python is missing or links to a Python that "
            + "isn't there",
            hint=_recreate(path),
        )
    lib = os.path.join(path, "lib")
    try:
        names = sorted(os.listdir(lib))
    except OSError:
        names = []
    # Each Python version the venv has packages for, by the directory they're in.
    packages = {
        match[1]: os.path.join(lib, name, "site-packages")
        for name in names
        if (match := _VERSIONED_RE.fullmatch(name)) and os.path.isdir(os.path.join(lib, name, "site-packages"))
    }
    # The name of the file bin/python finally links to, such as /usr/bin/python3.13, says its version.
    if match := _VERSIONED_RE.fullmatch(os.path.basename(os.path.realpath(python))):
        version = match[1]
        if version not in packages:
            have = f"its packages are for Python {', '.join(packages)}" if packages else "it has no site-packages"
            warn(f"the virtual environment {shown} has Python {version} in bin/python but {have}", hint=_recreate(path))
        return Venv(os.path.abspath(path), version, packages.get(version))
    # A copied interpreter, as --copies makes, isn't named for its version. Nothing outside the venv can change it, so
    # the version pyvenv.cfg recorded when the venv was made still holds. That doesn't say whether the build is
    # free-threaded, so either directory for it will do.
    version = _recorded_version(path)
    if version is not None and version not in packages and f"{version}t" in packages:
        version += "t"
    if version is None or version not in packages:
        debug(f"Not checking the ansible-core in {shown} because the version of its bin/python isn't known")
        return Venv(os.path.abspath(path), None, None)
    return Venv(os.path.abspath(path), version, packages[version])


def _recorded_version(path: str) -> str | None:
    """The Python version, such as ``3.13``, the ``pyvenv.cfg`` in the venv at ``path`` records: ``version`` from
    ``python -m venv``, or ``version_info`` from uv and virtualenv."""
    try:
        with open(os.path.join(path, "pyvenv.cfg"), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    for line in lines:
        key, _, value = line.partition("=")
        if key.strip() in ("version", "version_info") and (match := re.match(r"(\d+\.\d+)", value.strip())):
            return match[1]
    return None


def _recreate(path: str) -> str:
    return f"recreate {shown_path(path)}, for example with uv venv or python -m venv, then install its packages again"


def activate(venv: Venv, environ: _c.Mapping[str, str], *, active_chosen: bool) -> dict[str, str]:
    """``environ`` with ``venv`` activated, as its ``activate`` script and ``uv run`` do: its ``bin/`` first on
    ``PATH`` and ``VIRTUAL_ENV`` set. ``active_chosen`` is whether ``python_venv`` is ``active``, so a different
    ``VIRTUAL_ENV`` was ignored on purpose."""
    current = environ.get("VIRTUAL_ENV")
    if current and not active_chosen and os.path.realpath(current) != os.path.realpath(venv.path):
        # As uv run warns when VIRTUAL_ENV isn't the project's environment.
        shown = shown_path(venv.path)
        warn(
            f"VIRTUAL_ENV={current} doesn't match the virtual environment alai selected at {shown}",
            hint=f"use alai run --python-venv active to run in the shell's active environment instead of {shown}",
        )
    out = dict(environ)
    path = out.get("PATH", os.defpath)
    first = path.split(os.pathsep, 1)[0]
    if not first or os.path.normpath(first) != venv.bin_dir:
        out["PATH"] = f"{venv.bin_dir}{os.pathsep}{path}" if path else venv.bin_dir
    out["VIRTUAL_ENV"] = venv.path
    # uv run leaves PYTHONHOME, but one pointing at another Python stops the venv's interpreter starting at all,
    # and activate unsets it too.
    out.pop("PYTHONHOME", None)
    return out


def check_environment(venv: Venv, manifest: Manifest, command: str) -> None:
    """Warn, without failing, when the venv's ansible-core doesn't fit the project: it doesn't meet the project's
    ``requires_ansible``, or doesn't list the venv's Python as one it supports. ``command`` is the path ``alai run``
    is about to run, to warn when it's an Ansible command from outside a venv that has no ansible-core.

    Only files in the venv are read, so this needs no network and doesn't start Python.
    """
    if venv.python is None:
        return
    core = _ansible_core(venv.site_packages) if venv.site_packages else None
    if core is None:
        if os.path.basename(command).startswith("ansible") and not inside(
            os.path.realpath(command), os.path.realpath(venv.bin_dir)
        ):
            warn(f"ansible-core isn't installed in the selected virtual environment {shown_path(venv.path)}")
            warn(f"the Ansible command {home_path(command)} comes from outside the virtual environment")
        return
    version, pythons = core
    if manifest.requires_ansible is not None:
        from alai_core.pep440 import Version

        where = "meta/runtime.yml" if manifest.root is not None else "project.requires_ansible"
        try:
            parsed = Version(version)
        except ValueError:
            debug(f"Not checking ansible-core {version} against {where} because it isn't a PEP 440 version")
        else:
            if not manifest.requires_ansible.contains(parsed):
                warn(
                    f"ansible-core {version} in {shown_path(venv.path)} doesn't meet the project's requires_ansible "
                    + f"{manifest.requires_ansible.text} from {where}"
                )
    # ansible-core's Requires-Python has only a lower bound, so a resolver can pick a Python too new for it. Its
    # classifiers list the versions it runs on.
    # Classifiers don't say whether a build is free-threaded, so 3.14t is checked as 3.14.
    python = venv.python.removesuffix("t")
    if pythons and python not in pythons:
        warn(
            f"ansible-core {version} doesn't support Python {python} in {shown_path(venv.path)}, only {', '.join(pythons)}"
        )


def _ansible_core(site_packages: str) -> tuple[str, list[str]] | None:
    """The version of the ansible-core installed in ``site_packages``, and the Python versions its classifiers list,
    or None when it isn't installed there."""
    try:
        names = sorted(os.listdir(site_packages))
    except OSError:
        return None
    # Installers name it for the normalized project name, ansible_core.
    found = [n for n in names if n.lower().startswith("ansible_core-") and n.endswith(".dist-info")]
    if not found:
        return None
    metadata = os.path.join(site_packages, found[-1], "METADATA")
    try:
        with open(metadata, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        debug(f"Can't read {home_path(metadata)}: {e}")
        return None
    version = ""
    pythons: list[str] = []
    # The headers end at the first blank line, where the description starts. Parsed by hand, as the email module
    # costs more to import than this takes.
    for line in text.split("\n\n", 1)[0].splitlines():
        key, _, value = line.partition(":")
        value = value.strip()
        if key == "Version":
            version = value
        elif key == "Classifier" and (match := re.fullmatch(r"Programming Language :: Python :: (\d+\.\d+)", value)):
            pythons.append(match[1])
    return (version, pythons) if version else None
