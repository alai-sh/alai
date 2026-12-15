# Copyright: (c) 2026, Jordan Borean (@jborean93) <jborean93@gmail.com>
# MIT License (see LICENSE or https://opensource.org/licenses/MIT)

from __future__ import annotations

import collections.abc as _c
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import installed_names, lines, write_project

from alai._cli import main
from alai._common import EXIT_ERROR, EXIT_STALE


class Exec(Exception):
    """Raised in place of os.execve, which would replace the test run."""

    def __init__(self, path: str, argv: list[str], env: dict[str, str]) -> None:
        super().__init__(path)
        self.path = path
        self.argv = argv
        self.env = env


@pytest.fixture(autouse=True)
def no_exec(monkeypatch: pytest.MonkeyPatch) -> None:
    def execve(path: str, argv: list[str], env: dict[str, str]) -> None:
        raise Exec(path, argv, env)

    monkeypatch.setattr(os, "execve", execve)


def run(*args: str) -> Exec:
    with pytest.raises(Exec) as e:
        _ = main(["run", *args])
    return e.value


class TestRun:
    def test_syncs_then_runs(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["a.a"])

        ran = run("sh", "-c", "true")

        assert ran.path == shutil.which("sh")
        assert ran.argv == ["sh", "-c", "true"]
        assert ran.env["ANSIBLE_COLLECTIONS_PATH"] == str(project / "collections")
        assert ran.env["ANSIBLE_COLLECTIONS_SCAN_SYS_PATH"] == "False"
        assert ran.env["HOME"] == os.environ["HOME"]
        assert installed_names(project / "collections") == ["a.a", "b.b"]
        assert (project / "alai.lock").is_file()
        # As uv run syncs: only what changed, without each collection's line.
        assert lines(capsys.readouterr().err) == ["Prepared 2 collections", "Installed 2 collections"]

    def test_nothing_to_do_is_silent(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["a.a"])
        _ = run("true")
        _ = capsys.readouterr()

        _ = run("true")

        assert capsys.readouterr().err == ""

    def test_verbose_lists_collections(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["c.c"])

        _ = run("-v", "true")

        assert " + c.c==1.0.0" in lines(capsys.readouterr().err)

    def test_arguments_go_to_the_command(self, project: Path) -> None:
        write_project(project, [])

        ran = run("true", "--exact", "-v", "--", "--no-sync")

        assert ran.argv == ["true", "--exact", "-v", "--", "--no-sync"]

    def test_double_dash_before_the_command(self, project: Path) -> None:
        write_project(project, [])

        assert run("--", "true", "-h").argv == ["true", "-h"]

    def test_command_by_path(self, project: Path, tmp_path: Path) -> None:
        write_project(project, [])
        script = tmp_path / "script"
        _ = script.write_text("#!/bin/sh\n")
        script.chmod(0o755)

        assert run(str(script)).path == str(script)

    def test_warns_of_unlisted_collections(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["c.c"])
        (project / "collections/ansible_collections/my/work").mkdir(parents=True)

        ran = run("true")

        assert installed_names(project / "collections") == ["c.c", "my.work"]
        assert ran.argv == ["true"]
        assert capsys.readouterr().err.splitlines()[-3:] == [
            "warning: Ansible can load collections alai.lock doesn't list here, from collections: my.work",
            "hint: alai run --exact or alai sync will remove the collections alai.lock doesn't list",
            "hint: to keep a collection, add it to the project with alai add",
        ]

    def test_warns_of_namespace_links(self, project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        (tmp_path / "elsewhere/one").mkdir(parents=True)
        (project / "collections/ansible_collections").mkdir(parents=True)
        (project / "collections/ansible_collections/linked").symlink_to(tmp_path / "elsewhere")

        _ = run("true")

        assert "from collections: linked.* (a link)" in capsys.readouterr().err

    def test_inexact_keeps_them_quietly(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["c.c"])
        (project / "collections/ansible_collections/my/work").mkdir(parents=True)

        _ = run("--inexact", "true")

        assert installed_names(project / "collections") == ["c.c", "my.work"]
        assert "warning" not in capsys.readouterr().err

    def test_exact_and_inexact(self, project: Path) -> None:
        write_project(project, [])

        with pytest.raises(SystemExit):
            _ = main(["run", "--exact", "--inexact", "true"])

    def test_exact_removes_unlisted_collections(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["c.c"])
        (project / "collections/ansible_collections/my/work").mkdir(parents=True)

        _ = run("--exact", "true")

        assert installed_names(project / "collections") == ["c.c"]
        assert "warning" not in capsys.readouterr().err

    def test_no_sync(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["a.a"])

        ran = run("--no-sync", "true")

        assert ran.env["ANSIBLE_COLLECTIONS_PATH"] == str(project / "collections")
        assert not (project / "alai.lock").exists()
        assert not (project / "collections").exists()
        assert capsys.readouterr().err == ""

    def test_locked_without_a_lock(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, ["a.a"])

        assert main(["run", "--locked", "true"]) == EXIT_STALE

        assert "there's no alai.lock, and --locked was given" in capsys.readouterr().err

    def test_no_sync_with_locked(self, project: Path) -> None:
        write_project(project, [])

        with pytest.raises(SystemExit):
            _ = main(["run", "--no-sync", "--locked", "true"])

    def test_needs_a_project(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["run", "true"]) == EXIT_ERROR

        assert "no alai.toml found in" in capsys.readouterr().err

    def test_needs_a_command(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            _ = main(["run"])

        assert "COMMAND" in capsys.readouterr().err

    def test_command_not_found(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])

        assert main(["run", "no-such-command-here"]) == EXIT_ERROR

        assert capsys.readouterr().err.splitlines()[-1] == "error: can't run no-such-command-here: it isn't on PATH"

    def test_no_such_file(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])

        assert main(["run", "./missing"]) == EXIT_ERROR

        assert capsys.readouterr().err.splitlines()[-1] == "error: can't run ./missing: there's no such executable file"

    def test_exec_fails(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_project(project, [])

        def execve(path: str, argv: list[str], env: dict[str, str]) -> None:
            raise OSError(8, "Exec format error")

        monkeypatch.setattr(os, "execve", execve)

        assert main(["run", "true"]) == EXIT_ERROR

        assert (
            capsys.readouterr().err.splitlines()[-1]
            == f"error: can't run true ({shutil.which('true')}): Exec format error"
        )


def test_replaces_alai(project: Path) -> None:
    """A real exec, in a process of its own: the command's output, exit code and environment are its own."""
    write_project(project, [])
    code = "import os, sys; print(os.environ['ANSIBLE_COLLECTIONS_PATH']); sys.exit(3)"

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alai", "run", sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )

    assert (result.returncode, result.stdout) == (3, f"{project / 'collections'}\n")


def make_venv(path: Path, python: str = "python3.13", lib: str | None = None) -> Path:
    """A virtual environment's layout at ``path``, without an interpreter that runs: ``bin/python`` links to a file
    named ``python``, as a venv's does to the Python it was made with, and the packages are under ``lib/<lib>``."""
    (path / "bin").mkdir(parents=True)
    _ = (path / "pyvenv.cfg").write_text("home = /usr/bin\n")
    interpreter = path.parent / "pythons" / path.name / python
    interpreter.parent.mkdir(parents=True)
    _ = interpreter.write_text("")
    (path / "bin" / "python").symlink_to(interpreter)
    (path / "lib" / (lib or python) / "site-packages").mkdir(parents=True)
    return path


def install_ansible_core(venv: Path, version: str, pythons: _c.Sequence[str] = ()) -> None:
    """ansible-core's metadata as an installer leaves it, without its files."""
    (site,) = (venv / "lib").glob("*/site-packages")
    dist_info = site / f"ansible_core-{version}.dist-info"
    dist_info.mkdir()
    classifiers = "".join(f"Classifier: Programming Language :: Python :: {p}\n" for p in pythons)
    _ = (dist_info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: ansible-core\nVersion: {version}\n{classifiers}\n"
        + "Version: 0.0 in the description isn't a header\n"
    )


def ansible_command(venv: Path | None, tmp_path: Path) -> None:
    """An ``ansible-playbook`` script in ``venv``'s ``bin/``, or with None, one on PATH outside any venv."""
    directory = venv / "bin" if venv else tmp_path / "outside"
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "ansible-playbook"
    _ = script.write_text("#!/bin/sh\n")
    script.chmod(0o755)


class TestVenv:
    @pytest.fixture(autouse=True)
    def no_active_venv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        monkeypatch.delenv("PYTHONHOME", raising=False)

    def test_no_venv(self, project: Path) -> None:
        write_project(project, [])

        ran = run("--no-sync", "true")

        assert ran.env["PATH"] == os.environ["PATH"]
        assert "VIRTUAL_ENV" not in ran.env

    def test_activates_dot_venv(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        monkeypatch.setenv("PYTHONHOME", "/elsewhere")
        ansible_command(venv, project)

        ran = run("--no-sync", "ansible-playbook")

        assert ran.path == str(venv / "bin" / "ansible-playbook")
        assert ran.env["PATH"] == f"{venv / 'bin'}{os.pathsep}{os.environ['PATH']}"
        assert ran.env["VIRTUAL_ENV"] == str(venv)
        assert "PYTHONHOME" not in ran.env

    def test_found_from_a_subdirectory(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        (project / "playbooks").mkdir()
        monkeypatch.chdir(project / "playbooks")

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)

    def test_already_first_on_path(self, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        path = f"{venv / 'bin'}{os.pathsep}{os.environ['PATH']}"
        monkeypatch.setenv("PATH", path)

        assert run("--no-sync", "true").env["PATH"] == path

    def test_none(self, project: Path) -> None:
        write_project(project, [], extra='[project.python]\nvenv = "none"\n')
        _ = make_venv(project / ".venv")

        assert "VIRTUAL_ENV" not in run("--no-sync", "true").env

    def test_path(self, project: Path, tmp_path: Path) -> None:
        write_project(project, [], extra='[project.python]\nvenv = "../envs/one"\n')
        venv = make_venv(tmp_path / "envs" / "one")

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)

    def test_flag_beats_the_file(self, project: Path, tmp_path: Path) -> None:
        write_project(project, [], extra='[project.python]\nvenv = "none"\n')
        venv = make_venv(tmp_path / "flag-venv")

        assert run("--no-sync", "--python-venv", str(venv), "true").env["VIRTUAL_ENV"] == str(venv)

    def test_other_active_venv_ignored(
        self, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / "other"))

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)
        assert capsys.readouterr().err.splitlines() == [
            f"warning: VIRTUAL_ENV={tmp_path / 'other'} doesn't match the virtual environment alai selected at .venv",
            "hint: use alai run --python-venv active to run in the shell's active environment instead of .venv",
        ]

    def test_same_active_venv_quiet(
        self, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        monkeypatch.setenv("VIRTUAL_ENV", str(venv))

        _ = run("--no-sync", "true")

        assert capsys.readouterr().err == ""

    def test_active(self, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        write_project(project, [])
        _ = make_venv(project / ".venv")
        other = make_venv(tmp_path / "other")
        monkeypatch.setenv("VIRTUAL_ENV", str(other))

        assert run("--no-sync", "--python-venv", "active", "true").env["VIRTUAL_ENV"] == str(other)

    def test_active_without_virtual_env(self, project: Path) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")

        assert run("--no-sync", "--python-venv", "active", "true").env["VIRTUAL_ENV"] == str(venv)

    @pytest.mark.parametrize(
        ("setup", "message"),
        [
            pytest.param(
                None, "the virtual environment missing (python_venv from --python-venv) doesn't exist", id="missing"
            ),
            pytest.param(
                "no-cfg",
                "missing (python_venv from --python-venv) isn't a virtual environment because it has no pyvenv.cfg",
                id="no-cfg",
            ),
            pytest.param(
                "no-python",
                "the virtual environment missing (python_venv from --python-venv) can't run because its bin/python is "
                + "missing or links to a Python that isn't there",
                id="no-python",
            ),
        ],
    )
    def test_broken(self, project: Path, capsys: pytest.CaptureFixture[str], setup: str | None, message: str) -> None:
        write_project(project, [])
        if setup == "no-cfg":
            (project / "missing").mkdir()
        elif setup == "no-python":
            venv = make_venv(project / "missing")
            (venv.parent / "pythons" / "missing" / "python3.13").unlink()

        assert main(["run", "--python-venv", "missing", "true"]) == EXIT_ERROR

        assert lines(capsys.readouterr().err)[0] == f"error: {message}"
        # Checked before syncing, so a broken venv fails without waiting for it.
        assert not (project / "alai.lock").exists()

    def test_dot_venv_without_pyvenv_cfg_skipped(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        (project / ".venv" / "bin").mkdir(parents=True)

        assert "VIRTUAL_ENV" not in run("--no-sync", "true").env
        assert capsys.readouterr().err == ""

    def test_python_moved_warns(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv", "python3.14", lib="python3.13")

        ran = run("--no-sync", "true")

        # Still used, so a command that doesn't need the packages runs.
        assert ran.env["VIRTUAL_ENV"] == str(venv)
        assert capsys.readouterr().err.splitlines() == [
            "warning: the virtual environment .venv has Python 3.14 in bin/python but its packages are for Python 3.13",
            "hint: recreate .venv, for example with uv venv or python -m venv, then install its packages again",
        ]

    def test_no_site_packages_warns(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv")
        shutil.rmtree(venv / "lib")

        _ = run("--no-sync", "true")

        assert "has Python 3.13 in bin/python but it has no site-packages\n" in capsys.readouterr().err

    @pytest.mark.parametrize("python", ["python3.14t", "pypy3.11"])
    def test_named_for_its_version(self, project: Path, capsys: pytest.CaptureFixture[str], python: str) -> None:
        """Only the version in the name is compared, so a free-threaded build or another implementation needs
        nothing of its own."""
        write_project(project, [])
        venv = make_venv(project / ".venv", python)

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize(
        ("cfg", "lib"),
        [
            pytest.param("version = 3.13.1", "python3.13", id="venv"),
            pytest.param("version_info = 3.13.1.final.0", "python3.13", id="virtualenv"),
            pytest.param("version_info = 3.14.0", "python3.14t", id="free-threaded"),
        ],
    )
    def test_copied_interpreter_uses_pyvenv_cfg(
        self, project: Path, capsys: pytest.CaptureFixture[str], cfg: str, lib: str
    ) -> None:
        """A venv made with --copies has a bin/python that isn't named for its version, so pyvenv.cfg says it."""
        write_project(project, [], extra='requires_ansible = ">=2.18"\n')
        venv = make_venv(project / ".venv", "python", lib=lib)
        (venv / "bin" / "python").unlink()
        _ = (venv / "bin" / "python").write_text("")
        _ = (venv / "pyvenv.cfg").write_text(f"home = /usr/bin\n{cfg}\n")
        install_ansible_core(venv, "2.17.0")

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)
        # Its packages were found, so ansible-core is checked.
        assert "ansible-core 2.17.0 in .venv doesn't meet" in capsys.readouterr().err

    def test_unknown_version_skips_the_checks(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [], extra='requires_ansible = ">=2.18"\n')
        venv = make_venv(project / ".venv", "python", lib="python3.13")
        install_ansible_core(venv, "2.17.0")

        assert run("--no-sync", "true").env["VIRTUAL_ENV"] == str(venv)
        assert capsys.readouterr().err == ""


class TestEnvironmentChecks:
    @pytest.fixture(autouse=True)
    def no_active_venv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)

    def test_all_good(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [], extra='requires_ansible = ">=2.17"\n')
        venv = make_venv(project / ".venv")
        install_ansible_core(venv, "2.18.1", ["3.11", "3.12", "3.13"])
        ansible_command(venv, project)

        _ = run("--no-sync", "ansible-playbook")

        assert capsys.readouterr().err == ""

    def test_requires_ansible(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        _ = (project / "alai.toml").write_text('[project]\nrequires_ansible = ">=2.18"\n')
        venv = make_venv(project / ".venv")
        install_ansible_core(venv, "2.17.0")

        _ = run("--no-sync", "true")

        assert capsys.readouterr().err.splitlines() == [
            "warning: ansible-core 2.17.0 in .venv doesn't meet the project's requires_ansible >=2.18 from "
            + "project.requires_ansible"
        ]

    def test_unsupported_python(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        venv = make_venv(project / ".venv", "python3.15")
        install_ansible_core(venv, "2.19.0", ["3.11", "3.12", "3.13"])

        _ = run("--no-sync", "true")

        assert capsys.readouterr().err.splitlines() == [
            "warning: ansible-core 2.19.0 doesn't support Python 3.15 in .venv, only 3.11, 3.12, 3.13"
        ]

    def test_no_ansible_core(
        self, project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_project(project, [])
        _ = make_venv(project / ".venv")
        ansible_command(None, tmp_path)
        monkeypatch.setenv("PATH", f"{tmp_path / 'outside'}{os.pathsep}{os.environ['PATH']}")

        ran = run("--no-sync", "ansible-playbook")

        assert ran.path == str(tmp_path / "outside" / "ansible-playbook")
        assert capsys.readouterr().err.splitlines() == [
            "warning: ansible-core isn't installed in the selected virtual environment .venv",
            f"warning: the Ansible command {tmp_path / 'outside' / 'ansible-playbook'} comes from outside the "
            + "virtual environment",
        ]

    def test_no_ansible_core_other_command_quiet(self, project: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_project(project, [])
        _ = make_venv(project / ".venv")

        _ = run("--no-sync", "true")

        assert capsys.readouterr().err == ""
