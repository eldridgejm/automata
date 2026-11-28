"""Git publish strategy.

Pushes the contents of the build directory to a branch of any git
repository: a remote of the project's repository (default ``origin``), or a
repository given by its URL. The gh-pages strategy is this, for a GitHub
repository's ``gh-pages`` branch.
"""

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..exceptions import Error
from ._changes import Change, Status
from ._options import check_options

# git's letters for the changes it lists, and what they mean: T is a change of
# type (e.g. a symlink on the branch that is a file in the build)
_STATUSES: dict[str, Status] = {
    "A": "added",
    "M": "modified",
    "T": "modified",
    "D": "deleted",
}

# The temporary repository's own config, overriding the user's global config,
# which would otherwise change what is published or stop it: no hooks, no
# signing, no line-ending conversion or attributes, and no excludes. (The rest
# of the global config, e.g. credential helpers for the push, still applies.)
_ISOLATION = """\
[core]
\thooksPath = /dev/null
\tautocrlf = false
\tsafecrlf = false
\tattributesFile = /dev/null
\texcludesFile = /dev/null
\tfsmonitor = false
[commit]
\tgpgSign = false
[push]
\tgpgSign = false
"""

# what a Checkout's temporary directory is named, and the file in it naming the
# process that made it
_PREFIX = "automata-publish-"
_OWNER = "owner"
# how old a temporary directory without an owner must be to be removed
_STALE_AFTER = 60 * 60


def prepare(
    config: dict[str, Any],
    project_directory: Path,
    *,
    dry_run: bool = False,
) -> "Checkout":
    """Start fetching the branch :func:`publish` will publish to, so that it
    can be fetched while the site builds.

    The configuration (and, unless *dry_run*, the commit identity) is checked
    at once; the fetch runs in the background, and its errors are raised by
    :func:`publish`. Pass the result to :func:`publish` as *prepared*, and
    close it afterwards (it is a context manager).

    Raises
    ------
    automata.exceptions.Error
        If the configuration is wrong (see :func:`publish`), or no commit
        identity can be found.

    """
    url, source = _repository(config, project_directory)
    if not dry_run:
        identity(config, project_directory, "git")
    return Checkout(url, source, config["branch"], "git")


def check(config: dict[str, Any]) -> None:
    """Raise an Error if the git strategy's *config* is wrong (see
    :func:`publish`). Nothing is looked up: a remote that doesn't exist is
    found when publishing."""
    check_options(
        "git",
        config,
        dict.fromkeys(
            ("branch", "message", "remote", "url", "user_email", "user_name"), str
        ),
    )
    if "remote" in config and "url" in config:
        raise Error(
            'The git publish strategy takes "remote" (a remote of the project\'s git '
            'repository) or "url" (any repository), not both.'
        )
    if "branch" not in config:
        raise Error(
            'The git publish strategy needs a "branch" to publish to (whose '
            "contents it replaces)."
        )


def _repository(config: dict[str, Any], project_directory: Path) -> tuple[str, str]:
    """The URL of the repository the git strategy's *config* publishes to, and
    how errors describe it, after checking the config."""
    check(config)
    if "url" in config:
        url = relative_to(project_directory, config["url"])
        return url, redacted(url)
    remote = config.get("remote", "origin")
    url = remote_url(remote, project_directory, "git")
    return url, f'remote "{remote}" ({redacted(url)})'


def publish(
    build_directory: Path,
    config: dict[str, Any],
    project_directory: Path,
    *,
    dry_run: bool = False,
    prepared: "Checkout | None" = None,
) -> list[Change]:
    """Replace the contents of a branch of a git repository with the built site.

    The site replaces the contents of the branch, in a single commit (no commit
    is made if nothing changed).

    Parameters
    ----------
    build_directory : Path
        Path to the directory containing the built site.
    config : dict
        Strategy-specific configuration:

        - ``branch`` (str): The branch to publish to. Required.
        - ``url`` (str): The URL of the repository to push to, which needn't
          be a remote of the project's repository (or the project needn't be
          in one), e.g. ``"https://github.com/org/site.git"``. A relative local
          path is relative to the project.
        - ``remote`` (str): In place of ``url``, the name of a remote of the
          project's repository. Default ``"origin"``.
        - ``message``, ``user_name``, ``user_email``: see :func:`push`.
    project_directory : Path
        The project root, whose git repository defines the remotes and the
        default identity.
    dry_run : bool
        Instead of publishing, return what publishing would change (see
        :func:`push`).
    prepared : Checkout | None
        The branch, already being fetched by :func:`prepare` with the same
        *config*; by default, it is fetched now.

    Returns
    -------
    list[Change]
        The changes made (or, for a dry run, that would be), in order of path.

    Raises
    ------
    automata.exceptions.Error
        If there is no ``branch``, both ``remote`` and ``url`` are given, an
        option isn't a string, or publishing fails.

    """
    # a checkout prepared by the caller is closed by the caller
    fetching = (
        prepare(config, project_directory, dry_run=dry_run)
        if prepared is None
        else contextlib.nullcontext(prepared)
    )
    with fetching as checkout:
        return push(
            build_directory,
            project_directory,
            checkout,
            message=config.get("message", "Publish the site"),
            config=config,
            dry_run=dry_run,
        )


class Checkout:
    """A temporary repository into which *branch* of the repository at *url*
    is fetched, in a background thread, ready for :func:`push`.

    Only the branch's latest commit and its trees are fetched, not its history
    or file contents, and the tree is put in the index (not the working tree).
    A branch that doesn't exist becomes an orphan branch, to be made by the
    push; but only one that doesn't exist: if the repository can't be read,
    :meth:`wait` raises, and nothing is pushed.

    The repository is made in a new directory in *temporary_directory*
    (default: the system's), after removing the directories that earlier
    Checkouts there left behind (a publish that was killed). *url* isn't
    stored in the repository's config (it may hold a token), but given to
    each command in its environment, and errors show it with its password
    redacted.

    *source* describes the repository in errors (e.g. ``remote "origin"
    (<url>)``), and *strategy* names the strategy publishing. Commands are
    started with *popen* (default :class:`subprocess.Popen`; tests pass a
    fake).

    :meth:`close` stops the fetch, if it is still running, and removes the
    repository; a ``with`` block closes it on leaving.
    """

    def __init__(
        self,
        url: str,
        source: str,
        branch: str,
        strategy: str,
        *,
        popen: Callable[..., subprocess.Popen] = subprocess.Popen,
        temporary_directory: Path | None = None,
    ):
        self.url = url
        self.source = source
        self.branch = branch
        self.strategy = strategy
        parent = Path(temporary_directory or tempfile.gettempdir())
        _remove_stale(parent)
        self._base = Path(tempfile.mkdtemp(prefix=_PREFIX, dir=parent))
        (self._base / _OWNER).write_text(str(os.getpid()))
        self.directory = self._base / "repository"
        self.directory.mkdir()
        # the branch's commit when it was fetched, or "" if it didn't exist
        self.fetched = ""
        self._popen = popen
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._closed = False
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._fetch, daemon=True)
        self._thread.start()

    def __enter__(self) -> "Checkout":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def wait(self) -> None:
        """Wait for the fetch to finish, raising its error if it failed."""
        self._thread.join()
        if self._error is not None:
            raise self._error

    def close(self) -> None:
        """Stop the fetch if it is running, and remove the repository."""
        with self._lock:
            self._closed = True
            if self._process is not None:
                _stop(self._process)
        self._thread.join()
        shutil.rmtree(self._base, ignore_errors=True)

    def run(self, *args: str) -> subprocess.CompletedProcess:
        """Run a command in the repository, raising an Error if it fails."""
        result = self._run(*args)
        if result.returncode != 0:
            raise Error(
                self._redact(
                    f"{self.strategy} publishing failed: `{' '.join(args)}` exited "
                    f"with status {result.returncode}: {result.stderr.strip()}"
                )
            )
        return result

    def _redact(self, text: str) -> str:
        """*text*, with the URL's password (if any) redacted."""
        return text.replace(self.url, redacted(self.url))

    def _environment(self) -> dict[str, str]:
        """The environment git runs in: this one, with the URL of the remote
        ``origin`` set in it, rather than in the repository's config."""
        environment = dict(os.environ)
        count = int(environment.get("GIT_CONFIG_COUNT") or 0)
        environment[f"GIT_CONFIG_KEY_{count}"] = "remote.origin.url"
        environment[f"GIT_CONFIG_VALUE_{count}"] = self.url
        environment["GIT_CONFIG_COUNT"] = str(count + 1)
        return environment

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        with self._lock:
            if self._closed:
                raise _Closed()
            # in a session of its own, so that stopping it stops the processes
            # it starts (e.g. ssh)
            process = self._popen(
                list(args),
                cwd=self.directory,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                env=self._environment(),
            )
            self._process = process
        try:
            stdout, stderr = process.communicate()
        finally:
            with self._lock:
                self._process = None
        return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)

    def _fetch(self) -> None:
        try:
            self.run("git", "init")
            with open(self.directory / ".git" / "config", "a") as config:
                config.write(_ISOLATION)

            # Check whether the branch exists. Only a branch that doesn't exist
            # may start over as an orphan: if the remote can't be read, the
            # push would replace the branch's history.
            listed = self._run(
                "git", "ls-remote", "--heads", "origin", f"refs/heads/{self.branch}"
            )
            if listed.returncode != 0:
                raise Error(
                    self._redact(
                        f"{self.strategy} publishing could not read branch "
                        f'"{self.branch}" from {self.source}: '
                        f"{listed.stderr.strip()}"
                    )
                )
            if listed.stdout.strip():
                # Fetch only the branch's latest commit and its trees, not the
                # file contents (blobs) or history: comparing the site needs
                # only the paths and hashes in the trees, and downloading the
                # files is slow. A server that can't filter sends everything
                # instead.
                self.run(
                    "git",
                    "fetch",
                    "--depth",
                    "1",
                    "--filter=blob:none",
                    "origin",
                    self.branch,
                )
                # Put the branch's tree in the index but nothing in the working
                # tree (which would need the blobs). The build copied in by
                # push() then becomes the whole working tree, and `git add -A`
                # stages deletions for paths it lacks.
                self.run("git", "symbolic-ref", "HEAD", f"refs/heads/{self.branch}")
                self.run("git", "reset", "--quiet", "FETCH_HEAD")
                self.fetched = self.run("git", "rev-parse", "FETCH_HEAD").stdout.strip()
            else:
                # Branch doesn't exist yet — start with an orphan
                self.run("git", "checkout", "--orphan", self.branch)
        except BaseException as error:  # raised by wait(), in the main thread
            self._error = error


class _Closed(Exception):
    """Raised in a Checkout's fetch when the Checkout has been closed."""


def _remove_stale(parent: Path) -> None:
    """Remove the directories in *parent* that Checkouts made and left behind:
    those whose owner (the process that made it) is no longer running, or,
    without an owner, that are over an hour old."""
    for directory in parent.glob(f"{_PREFIX}*"):
        try:
            owner = int((directory / _OWNER).read_text())
        except (OSError, ValueError):
            try:
                stale = time.time() - directory.stat().st_mtime > _STALE_AFTER
            except OSError:
                continue
        else:
            stale = not _running(owner)
        if stale and directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)


def _running(pid: int) -> bool:
    """Whether the process *pid* is running."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # another user's
        return True
    return True


def _stop(process: subprocess.Popen) -> None:
    """Stop *process* and the processes it started (its session)."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def push(
    build_directory: Path,
    project_directory: Path,
    checkout: Checkout,
    message: str,
    config: dict[str, Any],
    dry_run: bool = False,
) -> list[Change]:
    """Replace the contents of the branch fetched into *checkout* with the
    build directory, in a single commit (none if nothing changed), and return
    the changes the commit made, in order of path.

    Every file in the build is published, even one a ``.gitignore`` (in the
    build, or the user's global excludes) would have git ignore. A ``.git``
    anywhere in the build is left out, so that a directory that is a git
    repository is published as its files. Symlinks are published as the files
    they point to.

    If *dry_run*, everything is done short of committing and pushing (the
    repository is left as it is), and the changes the commit would make are
    returned; no identity is needed.

    The commit's message is *message*, and its author is ``user_name`` and
    ``user_email`` from *config*, or else the project's git identity (``git
    config user.name`` and ``user.email``, local or global), or else the
    ``GIT_COMMITTER_NAME`` and ``GIT_COMMITTER_EMAIL`` environment variables.

    The push replaces the branch only if it is still as it was fetched (or
    still doesn't exist), so commits pushed since then aren't lost.

    Raises
    ------
    automata.exceptions.Error
        If no commit identity can be found, the branch can't be read, the
        build has a symlink to nothing, or a git command fails.

    """
    strategy, branch, tmp = checkout.strategy, checkout.branch, checkout.directory
    if not dry_run:
        user_name, user_email = identity(config, project_directory, strategy)

    checkout.wait()

    # Copy build contents into the temp repo. A .git in the build directory
    # (e.g. if it is a checkout) would replace the temp repo's, and one in a
    # subdirectory would make it a submodule, without its files.
    try:
        shutil.copytree(
            build_directory,
            tmp,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".git"),
        )
    except shutil.Error as e:
        raise Error(_copy_error(build_directory, e, strategy)) from None

    # Commit and push. --force: add even what a .gitignore would ignore
    checkout.run("git", "add", "--all", "--force")

    staged = checkout.run(
        "git", "diff", "--cached", "--name-status", "--no-renames", "-z"
    )
    changes = _staged_changes(staged.stdout)
    if dry_run or not changes:
        return changes

    checkout.run(
        "git",
        "-c",
        f"user.name={user_name}",
        "-c",
        f"user.email={user_email}",
        "commit",
        "-m",
        message,
    )
    checkout.run(
        "git",
        "push",
        f"--force-with-lease=refs/heads/{branch}:{checkout.fetched}",
        "origin",
        f"HEAD:refs/heads/{branch}",
    )
    return changes


def _copy_error(build_directory: Path, error: shutil.Error, strategy: str) -> str:
    """What went wrong copying *build_directory*, as *error* says, for an
    Error: in particular, which symlinks point to nothing."""
    problems = []
    for source, _, why in error.args[0]:
        path = Path(source)
        relative = (
            path.relative_to(build_directory)
            if path.is_relative_to(build_directory)
            else path
        )
        if path.is_symlink() and not path.exists():
            problems.append(
                f'"{relative}" is a symlink to "{os.readlink(path)}", which '
                "doesn't exist"
            )
        else:
            problems.append(f'"{relative}" could not be copied: {why}')
    return f"{strategy} publishing failed: in the build, {'; '.join(problems)}."


def _staged_changes(listed: str) -> list[Change]:
    """The changes in *listed*, the output of ``git diff --name-status -z``:
    a status letter and a path, each ended by a NUL."""
    fields = listed.split("\0")
    changes = [
        Change(_STATUSES[status], path)
        for status, path in zip(fields[0::2], fields[1::2], strict=False)
        if status in _STATUSES
    ]
    return sorted(changes, key=lambda change: change.path)


def identity(
    config: dict[str, Any], project_directory: Path, strategy: str
) -> tuple[str, str]:
    """The name and email to commit with (see :func:`push`)."""
    identity = []
    for key, git_key, env_var in [
        ("user_name", "user.name", "GIT_COMMITTER_NAME"),
        ("user_email", "user.email", "GIT_COMMITTER_EMAIL"),
    ]:
        value = (
            config.get(key)
            or _git_config(git_key, project_directory)
            or os.environ.get(env_var)
        )
        if not value:
            raise Error(
                f"The {strategy} publish strategy needs a git identity to commit "
                "with, but none is set. Set user_name and user_email in the "
                "strategy's config in automata.yaml, or set git's user.name and "
                "user.email (git config user.name ...)."
            )
        identity.append(value)
    return identity[0], identity[1]


def _git_config(key: str, project_directory: Path) -> str | None:
    """A git config value as seen from the project's repository, or None."""
    result = subprocess.run(
        ["git", "config", "--get", key],
        cwd=project_directory,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() or None


def remote_url(remote: str, project_directory: Path, strategy: str) -> str:
    """The URL of a git remote configured in the project's repository."""
    result = subprocess.run(
        ["git", "remote", "get-url", remote],
        cwd=project_directory,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise Error(
            f'The {strategy} publish strategy could not find git remote "{remote}" '
            f"in {project_directory}: {result.stderr.strip()}"
        )
    return relative_to(project_directory, result.stdout.strip())


def relative_to(project_directory: Path, url: str) -> str:
    """*url*, or, if it is a relative local path, the path it names relative to
    *project_directory* (the push runs in a temporary directory)."""
    if "://" not in url and ":" not in url and not Path(url).is_absolute():
        return str((project_directory / url).resolve())
    return url


def redacted(url: str) -> str:
    """*url*, with its password (e.g. a token, in
    ``https://user:token@host/...``) replaced by ``***``."""
    try:
        parts = urllib.parse.urlsplit(url)
        password = parts.password
    except ValueError:
        return url
    if not password:
        return url
    userinfo, _, host = parts.netloc.rpartition("@")
    user = userinfo.partition(":")[0]
    return urllib.parse.urlunsplit(parts._replace(netloc=f"{user}:***@{host}"))
