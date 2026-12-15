---
description: How to run Ansible with only the project's collections.
---

# Running Ansible

Ansible looks for collections in `~/.ansible/collections` and the paths in
`ansible.cfg`, so it can load collections the project doesn't list. [`alai
run`](cli.md#alai-run) and [`alai env`](cli.md#alai-env) set the environment
so Ansible loads only the project's collections.

```console
$ alai run ansible-playbook site.yml -i inventory.ini
```

In the example below, a project adds the `ansible.utils` collection and then
runs an ad hoc `ansible` command with a module from that collection:

[Running a module from a collection just added](casts/run.cast){ .cli-cast }

`alai run` first syncs the project as [`alai sync`](cli.md#alai-sync) does.
It then runs the command with environment variables that make Ansible find
only the project's collections. When the project has a `.venv`, the command
runs in that [virtual environment](#running-in-a-virtual-environment). The
command's output, signals and exit code are passed through unchanged, so it
behaves as if it was run directly.

`alai env` doesn't sync the project, and prints the environment variables
Ansible needs to see the project's collections without running a command.
Use `alai env` to configure a shell or editor:

```console
$ eval "$(alai env)"
$ ansible-doc community.general.ufw
```

## Which collections Ansible sees

alai doesn't install Ansible, so Ansible must already be on the `PATH` or
in the project's [virtual environment](#running-in-a-virtual-environment).
How Ansible is installed is up to you, whether through the system packages,
`pip` in a virtual environment, `pipx`, `uv` or something else.

Currently `alai run` sets the following two environment variables:

| Variable | Value | Why |
|---|---|---|
| `ANSIBLE_COLLECTIONS_PATH` | The [collections directory](projects.md#where-collections-are-installed) | Collections load from there, instead of `~/.ansible/collections` or the paths in `ansible.cfg` |
| `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH` | `False` | Collections installed in Python's `site-packages`, such as those the `ansible` package bundles, aren't loaded |

The variables alai sets and their values aren't a public interface, and alai
can change them at any time. The table is only here to explain how `alai
run` and `alai env` work.

With the variables alai sets, Ansible only sees the configured
[collections_dir](alai-toml.md#projectcollections_dir). The variables also
override any `collections_path` set in `ansible.cfg`.

`ansible-playbook` always checks the `collections/` directory next to the
playbook, and no setting turns that off. alai's default `collections_dir` is
that same directory, so keeping the default means Ansible sees only one set
of collections.

Outside a virtual environment, alai doesn't check the running Ansible
version against the project's `requires_ansible`, and leaves that check to
Ansible. Ansible's
[COLLECTIONS_ON_ANSIBLE_VERSION_MISMATCH](https://docs.ansible.com/projects/ansible/latest/reference_appendices/config.html#collections-on-ansible-version-mismatch)
option sets what happens when a collection's `requires_ansible` doesn't
match the running Ansible. The option can be `warning`, which is the
default, `ignore` or `error`, and can be set in `ansible.cfg`:

```ini
[defaults]
collections_on_ansible_version_mismatch = "error"
```

The option can also be set with an environment variable when running
Ansible:

```console
$ ANSIBLE_COLLECTIONS_ON_ANSIBLE_VERSION_MISMATCH=error \
    alai run ansible-playbook ...
```

## Running in a virtual environment

When a project has a Python virtual environment, `alai run` activates the
environment before running the command, so there's no need to run
`uv run alai run ...` or to activate the environment in the shell first.
alai activates the environment and performs some
[checks](#checking-the-ansible-in-it). By default `alai run` uses `.venv` in
the project root, which is where `uv` and many other tools create it by
default:

```console
$ uv add ansible-core
$ alai run ansible-playbook site.yml
```

The [`project.python.venv`](alai-toml.md#projectpythonvenv) setting chooses
another virtual environment, or turns activation off with `none`. The
setting can also be given with `--python-venv` or `ALAI_PYTHON_VENV`. A
project without a `.venv` runs the command from `PATH`, as it would without
alai.

While `alai run` activates the virtual environment when running the command,
`alai env` only deals with the alai and playbook/collection configuration. It
is expected that an editor already knows how to manage and deal with the
virtual environment rather than requiring `alai env` to also manage that in its
exported environment details.

When another virtual environment is active in the shell, `alai run` still
favours the project's `.venv` by default. It will warn if the `VIRTUAL_ENV`
set differs from `.venv` but can be overriden by setting
`--python-venv active`:

```console
$ source ~/venvs/ansible/bin/activate
$ alai run ansible --version
warning: VIRTUAL_ENV=/home/user/venvs/ansible doesn't match the virtual environment alai selected at .venv
hint: use alai run --python-venv active to run in the shell's active environment instead of .venv
```

### A broken virtual environment

A virtual environment can stop working after it's created, for example when
the Python it was made with is removed or upgraded. Its `bin/python` then
either goes missing or runs a newer Python that can't see the installed
packages. `alai run` checks the environment before syncing.

When `bin/python` is missing, nothing in the environment can run, so
`alai run` fails with an error rather than running the command from outside
the environment:

```console
$ alai run ansible-playbook site.yml
error: the virtual environment .venv can't run because its bin/python is missing or links to a Python that isn't there

hint: recreate .venv, for example with uv venv or python -m venv, then install its packages again
```

When `bin/python` is a different Python from the one the packages were
installed for, `alai run` warns and still runs the command in the
environment. A command that doesn't need the packages still works, and an
Ansible command fails after the warning explains why:

```console
$ alai run ansible-playbook site.yml
warning: the virtual environment .venv has Python 3.14 in bin/python but its packages are for Python 3.13
hint: recreate .venv, for example with uv venv or python -m venv, then install its packages again
```

alai never deletes or recreates a virtual environment, as it doesn't own
it. A `.venv` without a `pyvenv.cfg` isn't a virtual environment, so
`alai run` doesn't activate it. A path given in `project.python.venv`,
`--python-venv` or `VIRTUAL_ENV` that doesn't exist or has no `pyvenv.cfg`
is an error.

### Checking the Ansible in it

`alai run` reads the ansible-core installed in the virtual environment and
warns, without failing, when it doesn't fit the project:

- The installed ansible-core doesn't meet the project's
  [`requires_ansible`](alai-toml.md#projectrequires_ansible), or the
  `requires_ansible` in a collection project's `meta/runtime.yml`.
- The environment's Python isn't one the installed ansible-core lists as
  supported. ansible-core only sets a lowest Python version, so an
  installer can pick a Python that is too new for it.
- The environment has no ansible-core, so an `ansible` command would run
  from outside the environment. The warning names the path that runs.

```console
$ alai run ansible-playbook site.yml
warning: ansible-core 2.19.0 doesn't support Python 3.15 in .venv, only 3.11, 3.12, 3.13
```

The checks only read files in the virtual environment, so they need no
network access.

## Collections the lock doesn't list

Unlike `alai sync`, `alai run` keeps collections in the collections
directory that `alai.lock` doesn't list, so a collection you're working on
before adding it to the lock isn't deleted. `alai run` warns about those
collections and still lets Ansible use them:

```console
$ alai run ansible-playbook site.yml
warning: Ansible can load collections alai.lock doesn't list here, from collections: my.work
hint: alai run --exact or alai sync will remove the collections alai.lock doesn't list
hint: to keep a collection, add it to the project with alai add
```

To remove those collections as `alai sync` would, run with `--exact`. To
keep them without the warning, run with `--inexact`.

## Options

`alai run` takes the options of `alai sync` that choose what's
installed, for example the [groups](managing-collections.md#groups),
`--locked`, `--frozen`, the upgrade and reinstall options, and the index,
cache and collections directory settings.

| Option | |
|---|---|
| `--no-sync` | Run without locking or installing anything. Can't be used with `--locked` or `--frozen` |
| `--exact` | Remove installed collections `alai.lock` doesn't list before running, rather than warn of them |
| `--inexact` | Keep installed collections `alai.lock` doesn't list without warning of them. Can't be used with `--exact` |
| `--python-venv <dir>` | The [virtual environment](#running-in-a-virtual-environment) to run the command in, as `auto`, `active`, `none` or its directory |

`alai run` needs an `alai.toml`, as without a project there's no collections
directory to point Ansible at.

## In a collection project

In a [collection project](projects.md#collection-project),
`alai run` and `alai env` set two more variables:

| Variable | Value | Why |
|---|---|---|
| `ANSIBLE_TEST_CONTENT_ROOT` | `<collections_dir>/ansible_collections/<namespace>/<name>`, the collection's link | ansible-test needs the collection at a path ending in `ansible_collections/<namespace>/<name>`, which the link gives it wherever the checkout is |
| `PYDEVD_RESOLVE_SYMLINKS` | `1` | The collection is loaded through its link, so debuggers built on debugpy, such as VS Code's, show its files in the checkout rather than through the collection cache |

A playbook project with an
[editable directory](collection-sources.md#an-editable-directory) source
loads that collection through a link too, so `PYDEVD_RESOLVE_SYMLINKS` is set
there as well.

Tools like `ansible-test` can then run from a checkout anywhere, rather than
only in the expected `ansible_collections/<namespace>/<name>` directory:

```console
$ alai run ansible-test sanity --docker
$ alai run ansible-test integration --local my_target
$ alai run ansible-doc my_ns.my_col.my_module
```

!!! warning "`ansible-test units --local` and `--venv` don't work"

    `ansible-test units --local` and every command with `--venv` don't work
    in a collection project, as ansible-test resolves the collection's link.
    Use `--docker` instead.

To run a playbook in the collection's `playbooks/` directory, give its fully
qualified name `<namespace>.<name>.<playbook>` rather than its path:

```console
$ alai run ansible-playbook my_ns.my_col.playbook
```

When a playbook is run by its path, plugin short names in it no longer
resolve to the collection that holds the playbook.

[Running a collection's playbook by name](casts/run-collection-playbook.cast){ .cli-cast }

Ansible loads the collection project through its link in the [collections
directory](projects.md#collection-project), so every path Ansible shows for
the collection is under that directory rather than where you checked it out.
Such a path starts with
`~/.cache/alai/envs/<id>/ansible_collections/<namespace>/<name>/`, and shows
up in tracebacks, verbose output, `ansible-doc`'s output, a plugin's
`__file__` and ansible-test's messages. The files at those paths are the
same files as in your checkout, as Ansible only reaches them through the
link.

## In a shell, CI or an editor

To use the project's collections from a shell or editor, `alai env` prints
the environment variables that tell Ansible where to find them. Pass its
output to your shell's `eval` or the equivalent, and see
[Editors](editors.md) for how to configure a particular editor.

`alai env` never locks or installs collections, so it's quick enough to run
whenever a shell enters the project. To make sure the collections are
installed, run `alai sync` before `alai env`:

```console
$ alai sync && eval "$(alai env)"
```

| Use | How |
|---|---|
| A POSIX shell | `eval "$(alai env)"` |
| fish | `alai env | source` |
| PowerShell | `alai env --output-format pwsh | Out-String | Invoke-Expression` |
| direnv | `eval "$(alai env)"` in `.envrc` |
| A CI step | `alai sync --locked`, then `alai env --output-format dotenv >> "$GITHUB_ENV"` on GitHub Actions |
| An editor | `alai env --output-format dotenv > .vscode/alai.env`, for editors that read `KEY=VALUE` lines (see [Editors](editors.md) for running and debugging Ansible in VS Code) |

`--output-format` can be `sh`, `fish`, `pwsh` or `dotenv`.
