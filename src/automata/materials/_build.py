"""Provides build(), which recursively builds artifacts."""

import contextlib
import dataclasses
import datetime
import os
import pathlib
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any, Optional, TypedDict, Unpack, cast, overload

from automata.hooks import (
    BuildArtifactHookArgs,
    BuildArtifactRecipeDoneHookArgs,
    BuildArtifactSuccessHookArgs,
    BuildHooks,
    BuildMaterialsNodeHookArgs,
    BuildWaitingHookArgs,
)

from ..util.resolution import instant, local_time, now
from ._types import (
    BuiltArtifact,
    Collection,
    ExportedArtifact,
    Publication,
    UnbuiltArtifact,
    Universe,
    node_type_name,
)
from .exceptions import BuildError


def _artifact_to_hook_args(artifact: UnbuiltArtifact) -> BuildArtifactHookArgs:
    """Convert an UnbuiltArtifact to BuildArtifactHookArgs."""
    release_time = artifact.release_time.isoformat() if artifact.release_time else None
    return BuildArtifactHookArgs(
        workdir=artifact.workdir,
        path=artifact.path,
        recipe=artifact.recipe,
        release_time=release_time,
        ready=artifact.ready,
        missing_ok=artifact.missing_ok,
    )


# how many lines of a failed recipe's output to show
_OUTPUT_LINES_SHOWN = 30


def _describe_output(output: str | None) -> str:
    """The end of a recipe's output, for an error message."""
    if output is None:
        return "\n(See the recipe's output shown above.)"
    lines = output.rstrip("\n").splitlines()
    if not lines:
        return "\n(The recipe printed no output.)"
    if len(lines) <= _OUTPUT_LINES_SHOWN:
        header = "Output:"
    else:
        header = f"Output (last {_OUTPUT_LINES_SHOWN} of {len(lines)} lines):"
    shown = lines[-_OUTPUT_LINES_SHOWN:]
    return f"\n{header}\n" + "\n".join(f"  {line}" for line in shown)


def _escape(value: object) -> str:
    """Escape braces so a value can go into a BuildError summary."""
    return str(value).replace("{", "{{").replace("}", "}}")


# running recipes ======================================================================


class _Stopped(Exception):
    """Raised by :class:`_Recipes` for a recipe started after it was stopped."""


class _Recipes:
    """Runs recipes (like :func:`subprocess.run`), each in a process group of
    its own, so that :meth:`stop` can stop every recipe still running, and
    whatever programs it started, from any thread."""

    # how long a recipe has to exit after being asked to, before it is killed
    grace = 5.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: set[subprocess.Popen] = set()
        self._stopped = False

    def __call__(self, args: str, **kwargs: Any) -> subprocess.CompletedProcess:
        with self._lock:
            if self._stopped:
                raise _Stopped
            if os.name == "posix":
                kwargs["process_group"] = 0
            proc = subprocess.Popen(args, **kwargs)
            self._running.add(proc)
        try:
            stdout, stderr = proc.communicate()
        finally:
            with self._lock:
                self._running.discard(proc)
        return subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)

    def stop(self) -> None:
        """Stop the recipes running, and whatever programs they started (asking
        them to exit, then, after :attr:`grace` seconds, killing those still
        running), and don't start any more."""
        with self._lock:
            self._stopped = True
            running = list(self._running)
        for proc in running:
            self._signal(proc, signal.SIGTERM)
        deadline = time.monotonic() + self.grace
        # wait for every program, not only the recipe's shell, which may exit
        # leaving one that ignores the request running
        while any(self._is_running(proc) for proc in running):
            if time.monotonic() > deadline:
                for proc in running:
                    self._signal(proc, signal.SIGKILL)
                break
            time.sleep(0.02)

    @staticmethod
    def _is_running(proc: subprocess.Popen) -> bool:
        """Whether *proc*, or (on POSIX) a program in its process group, is
        still running."""
        if proc.poll() is None:
            return True
        if os.name != "posix":
            return False
        try:
            os.killpg(proc.pid, 0)
        except (ProcessLookupError, PermissionError):
            return False
        return True

    @staticmethod
    def _signal(proc: subprocess.Popen, signum: int) -> None:
        try:
            if os.name == "posix":
                os.killpg(proc.pid, signum)
            elif signum == signal.SIGTERM:
                proc.terminate()
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError):
            pass


@contextlib.contextmanager
def _exit_on_termination() -> Iterator[None]:
    """Within, SIGTERM and SIGHUP (if they would just end automata) raise
    SystemExit instead, so that the recipes running, which are in process
    groups of their own and so aren't sent them too, are stopped before
    automata exits, rather than left running."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def exit(signum: int, frame: Any) -> None:
        raise SystemExit(128 + signum)

    previous = {}
    for name in ["SIGTERM", "SIGHUP"]:
        signum = getattr(signal, name, None)
        if signum is not None and signal.getsignal(signum) == signal.SIG_DFL:
            previous[signum] = signal.signal(signum, exit)
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def resolve_jobs(jobs: int | None) -> int:
    """How many recipes :func:`build` runs at once, given its *jobs*: by
    default (None), one per CPU."""
    if jobs is None:
        return os.cpu_count() or 1
    if jobs < 1:
        raise ValueError(f"jobs must be at least 1, not {jobs}.")
    return jobs


def output_is_live(verbose: bool, jobs: int) -> bool:
    """Whether :func:`build` lets recipes' output go straight to the terminal
    as they run (rather than capturing it): with *verbose*, when one runs at a
    time."""
    return verbose and jobs == 1


# the plan =============================================================================


@dataclasses.dataclass(eq=False)
class _Task:
    """An artifact to build, and, once its recipe has run, how that went."""

    artifact: UnbuiltArtifact
    # its keys from the root (e.g. homeworks, 01-intro, homework.pdf), for errors
    key_path: list[str]
    # tasks of the same group have their recipes run one at a time: at first,
    # those of a publication; then, also those sharing a working directory
    group: Any = None
    # why it isn't built: "too soon", "not ready", or None (it is)
    skip: str | None = None
    started: bool = False
    finished: bool = False
    proc: Any = None
    # its recipe's output, if captured
    output: str | None = None
    # its file exists (checked once its recipe has finished)
    exists: bool = False
    # why it failed, once its recipe has finished
    error: BuildError | None = None


def _skip_reason(
    artifact: UnbuiltArtifact,
    ignore_release_time: bool,
    ignore_ready: bool,
    current_time: datetime.datetime,
) -> str | None:
    if (
        not ignore_release_time
        and artifact.release_time is not None
        and instant(artifact.release_time) > instant(current_time)
    ):
        return "too soon"
    if not artifact.ready and not ignore_ready:
        return "not ready"
    return None


def _plan(
    node: Any,
    key_path: list[str],
    publication: Any,
    steps: list[BuildMaterialsNodeHookArgs | _Task],
    skip: Any,
) -> None:
    """Add the steps of building *node* to *steps*, in the order a serial build
    takes them: its tasks, and, before each node, its on_build_materials_node
    hook's arguments."""
    if isinstance(node, UnbuiltArtifact):
        task = _Task(artifact=node, key_path=key_path, skip=skip(node))
        # (an artifact built on its own is its own group)
        task.group = id(publication) if publication is not None else id(task)
        steps.append(task)
        return
    if isinstance(node, Publication):
        publication = node
    for child_key, child in node._children.items():
        if isinstance(child, (BuiltArtifact, ExportedArtifact)):
            raise ValueError("Cannot build an already built artifact.")
        assert isinstance(child, (Collection, Publication, UnbuiltArtifact))
        steps.append(BuildMaterialsNodeHookArgs(child_key, node_type_name(child)))
        # (a key of "." names no level of the path)
        child_path = key_path if child_key == "." else [*key_path, child_key]
        _plan(child, child_path, publication, steps, skip)


def _group_tasks(tasks: list[_Task]) -> None:
    """Merge the groups of tasks that share a working directory, so that their
    recipes, too, run one at a time."""
    parent: dict[Any, Any] = {}

    def find(key: Any) -> Any:
        while parent.setdefault(key, key) != key:
            key = parent[key]
        return key

    for task in tasks:
        parent[find(("workdir", task.artifact.workdir))] = find(task.group)
    for task in tasks:
        task.group = find(task.group)


def _assemble(node: Any, results: Iterator[BuiltArtifact | None]) -> Any:
    """*node*, with each artifact replaced by its result (taken in order from
    *results*), and those not built left out."""
    if isinstance(node, UnbuiltArtifact):
        return next(results)
    children = {}
    for key, child in node._children.items():
        result = _assemble(child, results)
        # if a node is not built (perhaps due to it not being ready), the
        # result is None, and it is left out of the tree
        if result is not None:
            children[key] = result
    return node._replace_children(children)


# building =============================================================================


class _Builder:
    """Runs the recipes of the *steps*' tasks, up to *jobs* at a time (on
    worker threads), and, on the calling thread, fires the hooks, prints the
    output, and raises the failures, in the order of the steps."""

    def __init__(
        self,
        steps: list[BuildMaterialsNodeHookArgs | _Task],
        *,
        jobs: int,
        verbose: bool,
        run: Any,
        exists: Any,
        hooks: BuildHooks,
    ):
        self.steps, self.jobs, self.verbose = steps, jobs, verbose
        self.run, self.exists, self.hooks = run, exists, hooks
        self.tasks = [step for step in steps if isinstance(step, _Task)]
        # captured, unless it can go straight to the terminal: with verbose,
        # when one recipe runs at a time
        self.capture = not output_is_live(verbose, jobs)
        # the tasks whose recipes are yet to start, in order
        self.waiting = [
            task
            for task in self.tasks
            if task.skip is None and task.artifact.recipe is not None
        ]
        self.running: dict[Future, _Task] = {}
        self.busy: set[Any] = set()
        # set once a recipe fails: no more are started
        self.stopping = False
        # whether the wait for the recipes running has been announced
        self.announced = False

    def build(self) -> list[BuiltArtifact | None]:
        with (
            _exit_on_termination(),
            ThreadPoolExecutor(max_workers=self.jobs) as self.executor,
        ):
            try:
                self._start_more()
                return [self._finish(task) for task in self.tasks_in_order()]
            except Exception:
                # let the recipes running finish (without starting more), so
                # that none is left half done
                self.stopping = True
                try:
                    self._announce_wait()
                    self._wait_for_running()
                except BaseException:
                    self._stop()
                    raise
                raise
            except BaseException:
                # (e.g. KeyboardInterrupt, or SystemExit on SIGTERM) stop the
                # recipes running
                self._stop()
                raise

    def tasks_in_order(self) -> Iterator[_Task]:
        """The tasks, in order, firing the hooks of the nodes between them."""
        for step in self.steps:
            if isinstance(step, _Task):
                yield step
            else:
                self.hooks.on_build_materials_node(step)

    # scheduling -----------------------------------------------------------------------

    def _start(self, task: _Task) -> None:
        self.waiting.remove(task)
        self.busy.add(task.group)
        task.started = True
        artifact = task.artifact
        self.hooks.on_build_artifact_recipe(_artifact_to_hook_args(artifact))
        kwargs: dict[str, Any] = {"cwd": artifact.workdir, "stdin": subprocess.DEVNULL}
        if self.capture:
            # one stream, so stdout and stderr stay in the order printed
            kwargs["stdout"] = subprocess.PIPE
            kwargs["stderr"] = subprocess.STDOUT
        future = self.executor.submit(self.run, artifact.recipe, shell=True, **kwargs)
        self.running[future] = task

    def _start_more(self) -> None:
        """Start recipes, in order, while there are jobs free, each when no
        other recipe of its group is running (with one job, a recipe starts
        only once it is reached in order, as in a serial build)."""
        if self.jobs == 1:
            return
        while not self.stopping and len(self.running) < self.jobs:
            task = next((t for t in self.waiting if t.group not in self.busy), None)
            if task is None:
                return
            self._start(task)

    def _wait(self) -> None:
        """Wait for a recipe to finish, and note how it went."""
        done, _ = wait(self.running, return_when=FIRST_COMPLETED)
        for future in done:
            task = self.running.pop(future)
            self.busy.discard(task.group)
            try:
                proc = future.result()
            except (OSError, ValueError) as exc:
                # e.g. its working directory doesn't exist, or it has a NUL
                self._not_started(task, exc)
            else:
                self._finished(task, proc)
        self._start_more()

    def _not_started(self, task: _Task, exc: OSError | ValueError) -> None:
        """Note that *task*'s recipe couldn't be started, because of *exc*."""
        task.finished = True
        artifact = task.artifact
        task.error = BuildError(
            f"The recipe for {{name}} couldn't be started: {_escape(exc)}",
            fallback_name=str(artifact.workdir / artifact.path),
            details=(
                f"\n  recipe: {artifact.recipe!r}"
                f"\n  in working directory: {artifact.workdir}"
            ),
        )
        task.error.key_path[:] = task.key_path
        self.stopping = True
        self._announce_wait()

    def _wait_for_running(self) -> None:
        while self.running:
            done, _ = wait(self.running)
            for future in done:
                self.running.pop(future)

    def _stop(self) -> None:
        self.stopping = True
        stop = getattr(self.run, "stop", None)
        if stop is not None:
            stop()

    def _finished(self, task: _Task, proc: Any) -> None:
        task.finished, task.proc = True, proc
        artifact = task.artifact
        if isinstance(proc.stdout, bytes):
            task.output = proc.stdout.decode(errors="replace")
        elif isinstance(proc.stdout, str):
            task.output = proc.stdout
        # (otherwise, not captured (verbose): it went to the terminal)

        path = artifact.workdir / artifact.path
        if proc.returncode:
            task.error = self._recipe_error(
                task, f"Building {{name}} failed (exit status {proc.returncode})."
            )
        else:
            task.exists = self.exists(path)
            if not task.exists and not artifact.missing_ok:
                task.error = self._recipe_error(
                    task,
                    f"Recipe for {{name}} finished, but {_escape(artifact.path)} "
                    f"was not created (expected at {_escape(path)}).",
                )
        if task.error is not None:
            task.error.key_path[:] = task.key_path
            self.stopping = True
            self._announce_wait()

    def _announce_wait(self) -> None:
        """Say (once) that, the build having failed, it waits for the recipes
        still running, if there are any."""
        if self.announced or not self.running:
            return
        self.announced = True
        running = [t for t in self.tasks if t in self.running.values()]
        self.hooks.on_build_waiting_for_recipes(
            BuildWaitingHookArgs(
                running=[_artifact_to_hook_args(t.artifact) for t in running]
            )
        )

    def _recipe_error(self, task: _Task, summary: str) -> BuildError:
        """The error for *task*'s recipe, which failed as *summary* says."""
        artifact = task.artifact
        # with verbose, the output is shown in full, so an error points to it
        output = None if self.verbose else task.output
        return BuildError(
            summary,
            fallback_name=str(artifact.workdir / artifact.path),
            details=(
                f"\n  recipe: {artifact.recipe}"
                f"\n  in working directory: {artifact.workdir}"
                + _describe_output(output)
            ),
        )

    def _first_failure(self) -> BuildError:
        return next(t.error for t in self.tasks if t.error is not None)

    # finishing, in order --------------------------------------------------------------

    def _finish(self, task: _Task) -> BuiltArtifact | None:
        """Finish *task*, in order: fire its hooks, print its recipe's output,
        and raise its failure."""
        artifact = task.artifact
        if task.skip == "too soon":
            self.hooks.on_build_artifact_too_soon(_artifact_to_hook_args(artifact))
            return None
        if task.skip == "not ready":
            self.hooks.on_build_artifact_not_ready(_artifact_to_hook_args(artifact))
            return None

        if artifact.recipe is None:
            returncode = None
            task.exists = self.exists(artifact.workdir / artifact.path)
        else:
            while not task.finished:
                if not task.started:
                    if self.stopping:
                        # another recipe failed, so this one won't run
                        raise self._first_failure()
                    if self.jobs == 1 or not self.running:
                        self._start(task)
                self._wait()
            if task.proc is None:
                # its recipe couldn't be started
                assert task.error is not None
                raise task.error
            self.hooks.on_build_artifact_recipe_done(
                BuildArtifactRecipeDoneHookArgs(
                    workdir=artifact.workdir,
                    path=artifact.path,
                    recipe=artifact.recipe,
                    returncode=task.proc.returncode,
                    output=task.output,
                )
            )
            if self.verbose and self.capture and task.output:
                sys.stdout.write(task.output)
                if not task.output.endswith("\n"):
                    sys.stdout.write("\n")
                sys.stdout.flush()
            if task.error is not None:
                raise task.error
            returncode = task.proc.returncode

        path = artifact.workdir / artifact.path
        if not task.exists:
            if artifact.missing_ok:
                self.hooks.on_build_artifact_missing(_artifact_to_hook_args(artifact))
                return None
            error = BuildError(
                f"Artifact {{name}} has no recipe, and its file {_escape(path)} "
                f"does not exist.",
                fallback_name=str(path),
            )
            error.key_path[:] = task.key_path
            raise error

        self.hooks.on_build_artifact_success(
            BuildArtifactSuccessHookArgs(
                workdir=artifact.workdir, path=artifact.path, returncode=returncode
            )
        )
        return BuiltArtifact(
            workdir=artifact.workdir,
            path=artifact.path,
            returncode=returncode,
            stdout=task.output,
            stderr=None,
        )


# overloads for build() ----------------------------------------------------------------

# The following overloads are used to provide type hints for the build()
# function. Standard generics won't work here, because the return type of
# build() depends on the type of the input.


class BuildOptions(TypedDict, total=False):
    ignore_release_time: bool
    ignore_ready: bool
    verbose: bool
    jobs: Optional[int]
    hooks: Optional[BuildHooks]
    run: Any
    current_time: Optional[datetime.datetime]
    exists: Any


@overload
def build(
    root: Universe[UnbuiltArtifact], **kwargs: Unpack[BuildOptions]
) -> Universe[BuiltArtifact]: ...


@overload
def build(
    root: Collection[UnbuiltArtifact], **kwargs: Unpack[BuildOptions]
) -> Collection[BuiltArtifact]: ...


@overload
def build(
    root: Publication[UnbuiltArtifact], **kwargs: Unpack[BuildOptions]
) -> Publication[BuiltArtifact]: ...


@overload
def build(root: UnbuiltArtifact, **kwargs: Unpack[BuildOptions]) -> BuiltArtifact: ...


# build() ==============================================================================


def build(
    root: Universe[UnbuiltArtifact]
    | Collection[UnbuiltArtifact]
    | Publication[UnbuiltArtifact]
    | UnbuiltArtifact,
    *,
    ignore_release_time: bool = False,
    ignore_ready: bool = False,
    verbose: bool = False,
    jobs: int | None = None,
    hooks: Optional[BuildHooks] = None,
    current_time: datetime.datetime | None = None,
    run=None,
    exists=pathlib.Path.exists,
) -> (
    Universe[BuiltArtifact]
    | Collection[BuiltArtifact]
    | Publication[BuiltArtifact]
    | BuiltArtifact
):
    """Build all artifacts contained under the given root node.

    Parameters
    ----------
    root : Universe | Collection | Publication | UnbuiltArtifact
        The thing to build. Operates recursively, so if given a
        universe, collection, or publication, it will build all of the
        artifacts within. All of the artifacts must be instances of
        :class:`UnbuiltArtifact`.
    ignore_release_time : bool
        If ``True``, all artifacts will be built, even if their release time
        has not yet passed.
    ignore_ready : bool
        If ``True``, all artifacts will be built, even if they are marked as
        not ready.
    verbose : bool
        If ``True``, show each recipe's output: as it runs, when building one
        at a time (``jobs=1``), and otherwise whole, once it has finished, in
        the order of the materials. By default, it is captured, and shown only
        in the error if the recipe fails.
    jobs : int | None
        How many recipes to run at once (default: one per CPU). Those of one
        publication, or sharing a working directory, still run one at a time,
        in order. With 1, the materials are built one at a time, in order.
    hooks : BuildHooks
        A :class:`Hooks` instance containing hooks to be invoked at various
        points during the build process. If not provided, a default instance
        with no registered implementations will be used.

    Returns
    -------
    Optional[type(root)]
        A copy of the root where each leaf artifact is replaced with
        an instance of :class:`BuiltArtifact`, and those not built are left
        out. If the root is an artifact that is not built, ``None`` is
        returned. If it is already a :class:`BuiltArtifact`, it is returned
        as it is.

    Raises
    ------
    BuildError
        If a recipe fails or can't be started (e.g. its working directory
        doesn't exist), or an artifact's file doesn't exist after it is built.

    Note
    ----
    If an artifact is not yet released, either due to its release time being in
    the future or because it is marked as not ready, its recipe will not be
    run, and it is left out of the result. A publication is kept even if none
    of its artifacts is built (with no artifacts), and so are the collections
    and the universe. So if the root node is an artifact that is not built, the
    result of this function is None; otherwise, it is the root, with only
    :class:`BuiltArtifact` instances as its leaves.

    However many recipes run at once, the hooks fire on the calling thread,
    and in the order of the materials, as when building them one at a time,
    but for ``on_build_artifact_recipe``, which fires just before each recipe
    starts. If a recipe fails, no more are started; those running are let
    finish (``on_build_waiting_for_recipes`` says which), and then the
    failure that comes first in the order of the materials is raised. If the
    build is interrupted (e.g. by Ctrl-C), the recipes running are stopped.

    If an artifact inside the root isn't an instance of :class:`UnbuiltArtifact`,
    a ``ValueError`` is raised.

    """
    if isinstance(root, BuiltArtifact):
        return root
    if hooks is None:
        hooks = BuildHooks()
    jobs = resolve_jobs(jobs)
    if run is None:
        run = _Recipes()
    if current_time is None:
        current_time = now()
    # as a naive local time, as hooks see it (_skip_reason compares instants, so
    # that a time in the repeated hour when daylight saving time ends is in order)
    current_time = local_time(current_time)

    def skip(artifact: UnbuiltArtifact) -> str | None:
        return _skip_reason(artifact, ignore_release_time, ignore_ready, current_time)

    steps: list[BuildMaterialsNodeHookArgs | _Task] = []
    _plan(root, [], None, steps, skip)
    tasks = [step for step in steps if isinstance(step, _Task)]
    _group_tasks(tasks)
    results = _Builder(
        steps, jobs=jobs, verbose=verbose, run=run, exists=exists, hooks=hooks
    ).build()

    if isinstance(root, UnbuiltArtifact):
        return cast(BuiltArtifact, results[0])
    return cast(
        Universe[BuiltArtifact]
        | Collection[BuiltArtifact]
        | Publication[BuiltArtifact],
        _assemble(root, iter(results)),
    )
