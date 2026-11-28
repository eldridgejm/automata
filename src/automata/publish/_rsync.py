"""rsync publish strategy.

Mirrors the built site to a directory on a remote host over SSH with
``rsync``, deleting remote files that are no longer in the build (so that
withdrawn materials and deleted pages do not linger on the server).
"""

import contextlib
import os
import re
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..exceptions import Error
from ._changes import Change
from ._options import check_options


def publish(
    build_directory: Path,
    config: dict[str, Any],
    project_directory: Path,
    *,
    run: Callable[..., Any] = subprocess.run,
    dry_run: bool = False,
    prepared: None = None,
) -> list[Change] | None:
    """Deploy the built site to a remote host with rsync.

    Parameters
    ----------
    build_directory : Path
        Path to the directory containing the built site.
    config : dict
        Strategy-specific configuration:

        - ``host`` (str): Remote hostname. **Required.**
        - ``remote_path`` (str): Destination path on the remote, taken as it
          is (it is quoted for the remote shell), except that a leading ``~``
          or ``~user`` is a home directory. **Required.**
        - ``user`` (str): SSH username. Optional; defaults to the SSH default.
        - ``delete`` (bool): Whether to delete remote files not in the build.
          Default ``True``.
    project_directory : Path
        The project root (unused; part of the publisher signature).
    run : Callable
        Runs the command (default :func:`subprocess.run`). Tests pass a fake.
    dry_run : bool
        Instead of publishing, return what publishing would change, from
        ``rsync --dry-run --itemize-changes`` (which changes nothing on the
        host).
    prepared : None
        What :func:`prepare` returned. rsync has nothing to prepare, so it is
        unused; the options are checked again either way.

    Returns
    -------
    list[Change] | None
        For a dry run, the files that would be added, modified, or deleted, in
        order of path; otherwise None (a publish doesn't report its changes).

    Raises
    ------
    automata.exceptions.Error
        If ``host`` or ``remote_path`` is missing, an option has the wrong type
        (e.g. ``delete: no``, which YAML reads as the string ``"no"``), rsync
        is not installed, or rsync fails.

    """
    check(config)
    host = config["host"]
    remote_path = config["remote_path"]

    user = config.get("user")
    login = f"{user}@{host}" if user else host
    # how errors name the destination
    destination = f"{login}:{remote_path}"

    # a trailing / makes rsync copy the directory's contents, not the directory
    source = str(build_directory).rstrip("/") + "/"

    # --progress, not --info=progress2, which macOS's rsync (openrsync) rejects
    cmd = ["rsync", "-az"]
    cmd += ["--dry-run", "--itemize-changes"] if dry_run else ["--progress"]
    if config.get("delete", True):
        cmd.append("--delete")
    cmd += [source, f"{login}:{_quoted(remote_path)}"]

    try:
        if dry_run:
            result = run(
                cmd, check=True, capture_output=True, text=True, env=_environment()
            )
            return _itemized_changes(result.stdout)
        run(cmd, check=True, env=_environment())
    except FileNotFoundError:
        raise Error(
            "The rsync publish strategy needs rsync, which was not found on PATH."
        ) from None
    except subprocess.CalledProcessError as e:
        # a dry run's output was captured, not printed
        output = (e.stderr or "").strip() if dry_run else ""
        said = f": {output}" if output else " (its output is above)."
        raise Error(
            f"rsync to {destination} failed with exit status {e.returncode}{said}"
        ) from None
    return None


def prepare(
    config: dict[str, Any],
    project_directory: Path,
    *,
    dry_run: bool = False,
) -> contextlib.AbstractContextManager[None]:
    """Check the configuration before the site is built, so that a mistake in
    it is reported before a long build rather than after. There is nothing
    else to prepare.

    Raises
    ------
    automata.exceptions.Error
        If the configuration is wrong (see :func:`publish`).

    """
    check(config)
    return contextlib.nullcontext()


def check(config: dict[str, Any]) -> None:
    """Raise an Error if the rsync strategy's *config* is wrong (see
    :func:`publish`). Nothing is looked up or run."""
    check_options(
        "rsync",
        config,
        {"delete": bool, "host": str, "remote_path": str, "user": str},
    )
    for key in ("host", "remote_path"):
        if not config.get(key):
            raise Error(f"The rsync publish strategy requires '{key}' in its config.")


def _quoted(remote_path: str) -> str:
    """*remote_path* quoted for the remote shell, which rsync runs it through
    (macOS's openrsync, and GNU rsync with ``RSYNC_OLD_ARGS``; see
    :func:`_environment`), so that spaces and shell syntax in it are taken
    as they are. A leading ``~`` or ``~user`` is left unquoted, for the shell
    to expand."""
    home = re.match(r"~[\w.-]*(?=/|$)", remote_path)
    prefix = home.group() if home else ""
    rest = remote_path[len(prefix) :]
    return prefix + (shlex.quote(rest) if rest else "")


def _environment() -> dict[str, str]:
    """The environment rsync runs in: this one, but with GNU rsync's own
    escaping of the remote path off, as openrsync (macOS's rsync) has none,
    so that the path :func:`_quoted` quotes is quoted once whichever runs."""
    environment = {**os.environ, "RSYNC_OLD_ARGS": "1"}
    environment.pop("RSYNC_PROTECT_ARGS", None)
    return environment


def _itemized_changes(itemized: str) -> list[Change]:
    """The files changed in *itemized*, the output of ``rsync
    --itemize-changes``: each line a code (e.g. ``<f.st......``, sent with
    a new size and time), a space and a path, or ``*deleting``, padded to the
    codes' width, a space and a path. Directories, and files whose contents
    aren't sent, are left out. A file in a directory that is created is
    added, whatever its code says.

    The codes' width is 11 for GNU rsync and 9 for openrsync. If every line is
    a deletion, it can't be told from the lines, and the spaces after
    ``*deleting`` are all taken to be padding.
    """
    lines = [line for line in itemized.splitlines() if " " in line]
    widths = {line.index(" ") for line in lines if not line.startswith("*deleting")}
    width = max(widths, default=None)

    # directories that don't exist on the remote yet: openrsync doesn't mark
    # the files in them as new ("./" is the remote directory itself)
    created: list[str] = []
    changes = []
    for line in lines:
        code = line[: line.index(" ")]
        if code == "*deleting":
            path = line[width + 1 :] if width else line[len(code) :].lstrip(" ")
        else:
            path = line[len(code) + 1 :]
        if code[:2] == "cd" and set(code[2:]) == {"+"}:
            created.append("" if path == "./" else path)
        if not path or path.endswith("/"):
            continue
        if code == "*deleting":
            changes.append(Change("deleted", path))
        # sent (<), received (>), or changed locally (c): a file's contents
        elif len(code) > 2 and code[0] in "<>c" and code[1] == "f":
            new = set(code[2:]) == {"+"} or any(
                path.startswith(directory) for directory in created
            )
            changes.append(Change("added" if new else "modified", path))
    return sorted(changes, key=lambda change: change.path)
