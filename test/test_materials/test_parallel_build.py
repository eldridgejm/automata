"""Tests for building materials in parallel (the ``jobs`` option of build())."""

import datetime
import os
import pathlib
import signal
import time

import pytest
from pytest import raises

import automata.materials
from automata.hooks import BuildHooks
from automata.materials import (
    Collection,
    Publication,
    PublicationSchema,
    UnbuiltArtifact,
    Universe,
)
from automata.materials.exceptions import BuildError

# helpers ==============================================================================


def _universe(tmp_path: pathlib.Path, recipes: dict) -> Universe:
    """A universe with one collection per key of *recipes*: each maps
    publication names to {artifact path: recipe (or an UnbuiltArtifact's
    keyword arguments)}. Each publication's directory is made in *tmp_path*."""
    collections = {}
    for collection_name, publications in recipes.items():
        built_publications = {}
        for publication_name, artifacts in publications.items():
            workdir = tmp_path / collection_name / publication_name
            workdir.mkdir(parents=True, exist_ok=True)
            built_artifacts = {}
            for path, definition in artifacts.items():
                if not isinstance(definition, dict):
                    definition = {"recipe": definition}
                built_artifacts[path] = UnbuiltArtifact(
                    workdir=workdir, path=path, **definition
                )
            built_publications[publication_name] = Publication(
                metadata={}, artifacts=built_artifacts
            )
        collections[collection_name] = Collection(
            publication_schema=PublicationSchema(required_artifacts=[]),
            publications=built_publications,
        )
    return Universe(collections=collections)


def _recording_hooks() -> tuple[BuildHooks, list]:
    """Build hooks that record, in order, each hook fired and its argument."""
    hooks = BuildHooks()
    calls: list = []
    for name in [
        "on_build_materials_node",
        "on_build_artifact_too_soon",
        "on_build_artifact_not_ready",
        "on_build_artifact_missing",
        "on_build_artifact_recipe",
        "on_build_artifact_recipe_done",
        "on_build_artifact_success",
        "on_build_waiting_for_recipes",
    ]:
        getattr(hooks, name).register()(
            lambda args, name=name: calls.append((name, args))
        )
    return hooks, calls


# waits (up to 10 s) until every file named exists, so that the recipes running
# it must be running at the same time; exits with status 3 if they don't appear
_RENDEZVOUS = (
    "touch {mine}; for i in $(seq 1 200); do "
    "if [ {all} ]; then touch {out}; exit 0; fi; sleep 0.05; done; exit 3"
)


def _rendezvous(tmp_path: pathlib.Path, mine: str, names: list[str], out: str) -> str:
    marks = [tmp_path / f"{name}.started" for name in names]
    return _RENDEZVOUS.format(
        mine=tmp_path / f"{mine}.started",
        all=" -a ".join(f"-e {mark}" for mark in marks),
        out=out,
    )


# results and hooks are the same as when built one at a time ==========================


def _mixed_universe(tmp_path):
    """Publications with recipes, no recipe, a missing_ok artifact, one not
    ready, and one not released yet."""
    (tmp_path / "notes" / "02").mkdir(parents=True)
    (tmp_path / "notes" / "02" / "given.pdf").write_text("given")
    return _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {
                    "homework.pdf": "sleep 0.1; echo hw >> log; touch homework.pdf",
                    "solution.pdf": "echo sol >> log; touch solution.pdf",
                },
                "02": {
                    "homework.pdf": "touch homework.pdf",
                    "solution.pdf": {"recipe": "touch solution.pdf", "ready": False},
                },
            },
            "notes": {
                "01": {
                    "notes.pdf": "echo some output; touch notes.pdf",
                    "extra.pdf": {"recipe": "true", "missing_ok": True},
                },
                "02": {
                    "given.pdf": {"recipe": None},
                    "later.pdf": {
                        "recipe": "touch later.pdf",
                        "release_time": datetime.datetime(2099, 1, 1),
                    },
                },
            },
        },
    )


def _without_recipe_hooks(calls):
    return [(name, args) for name, args in calls if name != "on_build_artifact_recipe"]


def test_parallel_build_gives_the_same_results_and_hooks_as_a_serial_build(
    tmp_path,
):
    # given
    serial_hooks, serial_calls = _recording_hooks()
    parallel_hooks, parallel_calls = _recording_hooks()

    # when
    serial = automata.materials.build(
        _mixed_universe(tmp_path / "serial"), jobs=1, hooks=serial_hooks
    )
    parallel = automata.materials.build(
        _mixed_universe(tmp_path / "parallel"), jobs=4, hooks=parallel_hooks
    )

    # then: the same tree (but for where it was built), in the same order
    def relative(universe, root):
        return [
            (c, p, a, artifact.workdir.relative_to(root), artifact.stdout)
            for c, collection in universe.collections.items()
            for p, publication in collection.publications.items()
            for a, artifact in publication.artifacts.items()
        ]

    assert relative(serial, tmp_path / "serial") == relative(
        parallel, tmp_path / "parallel"
    )

    # and the hooks fired with the same arguments, in the same order, but for
    # the recipe hook, which fires as each recipe starts
    def relative_calls(calls, root):
        def fix(args):
            if hasattr(args, "workdir"):
                return {**vars(args), "workdir": args.workdir.relative_to(root)}
            return vars(args)

        return [(name, fix(args)) for name, args in calls]

    assert relative_calls(
        _without_recipe_hooks(serial_calls), tmp_path / "serial"
    ) == relative_calls(_without_recipe_hooks(parallel_calls), tmp_path / "parallel")

    def recipe_calls(calls, root):
        return sorted(
            (str(args.workdir.relative_to(root)), args.path)
            for name, args in calls
            if name == "on_build_artifact_recipe"
        )

    assert recipe_calls(serial_calls, tmp_path / "serial") == recipe_calls(
        parallel_calls, tmp_path / "parallel"
    )


def test_a_publications_recipes_run_one_at_a_time_in_order(tmp_path):
    # given: in each publication, recipes that fail if another of its recipes
    # is running at the same time (holding the lock directory)
    def guarded(name):
        return (
            f"mkdir lock || exit 9; echo {name} >> order; sleep 0.2; "
            f"touch {name}; rmdir lock"
        )

    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                f"{n:02}": {f"{name}.pdf": guarded(f"{name}.pdf") for name in "abc"}
                for n in range(1, 4)
            }
        },
    )

    # when
    automata.materials.build(universe, jobs=8)

    # then
    for n in range(1, 4):
        order = (tmp_path / "homeworks" / f"{n:02}" / "order").read_text()
        assert order.split() == ["a.pdf", "b.pdf", "c.pdf"]


def test_a_publication_built_on_its_own_runs_its_recipes_one_at_a_time(tmp_path):
    # given: recipes that fail if they overlap, in different directories (so
    # only their publication says they mustn't)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    lock = tmp_path / "lock"
    recipe = f"mkdir {lock} || exit 9; sleep 0.2; touch out.pdf; rmdir {lock}"
    publication = Publication(
        metadata={},
        artifacts={
            name: UnbuiltArtifact(
                workdir=tmp_path / name, path="out.pdf", recipe=recipe
            )
            for name in "ab"
        },
    )

    # when / then
    automata.materials.build(publication, jobs=2)


def test_recipes_sharing_a_working_directory_run_one_at_a_time(tmp_path):
    # given: two publications with the same working directory
    lock = tmp_path / "lock"

    def guarded(name):
        return f"mkdir {lock} || exit 9; sleep 0.2; touch {name}; rmdir {lock}"

    publications = {
        name: Publication(
            metadata={},
            artifacts={
                f"{name}.pdf": UnbuiltArtifact(
                    workdir=tmp_path, path=f"{name}.pdf", recipe=guarded(f"{name}.pdf")
                )
            },
        )
        for name in "ab"
    }
    universe = Universe(
        collections={
            "c": Collection(
                publication_schema=PublicationSchema(required_artifacts=[]),
                publications=publications,
            )
        }
    )

    # when / then
    automata.materials.build(universe, jobs=2)


def test_different_publications_recipes_run_at_the_same_time(tmp_path):
    # given: three publications whose recipes finish only once all three have
    # started
    names = ["a", "b", "c"]
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                name: {"out.pdf": _rendezvous(tmp_path, name, names, "out.pdf")}
                for name in names
            }
        },
    )

    # when / then: (one at a time, the first would give up and fail)
    automata.materials.build(universe, jobs=3)


def test_no_more_recipes_run_at_once_than_jobs(tmp_path):
    # given: recipes that record how many of them are running
    counter = tmp_path / "running"
    # (count running = starts - ends, sampled at each start)
    recipe = (
        f"echo + >> {counter}; "
        f"s=$(grep -c + {counter}); e=$(grep -c - {counter} || true); "
        f"echo $((s - e)) > peak; sleep 0.2; echo - >> {counter}; touch out.pdf"
    )
    universe = _universe(
        tmp_path, {"homeworks": {f"{n}": {"out.pdf": recipe} for n in range(6)}}
    )

    # when
    automata.materials.build(universe, jobs=2)

    # then
    peaks = [
        int((tmp_path / "homeworks" / f"{n}" / "peak").read_text()) for n in range(6)
    ]
    assert max(peaks) <= 2


def test_jobs_must_be_at_least_one(tmp_path):
    universe = _universe(tmp_path, {"homeworks": {"01": {"a.pdf": "touch a.pdf"}}})

    with raises(ValueError):
        automata.materials.build(universe, jobs=0)


# output ===============================================================================


def test_verbose_parallel_output_is_printed_whole_in_order(tmp_path, capfd):
    # given: recipes whose output would interleave if it went straight to the
    # terminal; the first finishes last
    def chatty(name, pause):
        return (
            f"echo {name} 1; sleep {pause}; echo {name} 2; sleep {pause}; "
            f"echo {name} 3 >&2; touch {name}.pdf"
        )

    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": chatty("a", 0.2)},
                "02": {"b.pdf": chatty("b", 0.05)},
                "03": {"c.pdf": chatty("c", 0.01)},
            }
        },
    )

    # when
    automata.materials.build(universe, jobs=3, verbose=True)

    # then: each recipe's output is together, in the order of the materials
    out, _ = capfd.readouterr()
    assert out == "".join(f"{n} 1\n{n} 2\n{n} 3\n" for n in "abc")


def test_the_recipe_done_hook_has_the_recipes_output(tmp_path):
    hooks, calls = _recording_hooks()
    universe = _universe(
        tmp_path,
        {"homeworks": {"01": {"a.pdf": "echo out; echo err >&2; touch a.pdf"}}},
    )

    automata.materials.build(universe, jobs=2, hooks=hooks)

    (done,) = [args for name, args in calls if name == "on_build_artifact_recipe_done"]
    assert done.path == "a.pdf"
    assert done.recipe == "echo out; echo err >&2; touch a.pdf"
    assert done.returncode == 0
    assert done.output == "out\nerr\n"


# failures =============================================================================


def test_a_failure_is_reported_as_in_a_serial_build(tmp_path):
    def universe(root):
        return _universe(
            root,
            {
                "homeworks": {
                    "01": {"a.pdf": "touch a.pdf"},
                    "02": {"b.pdf": "echo it broke; exit 4"},
                }
            },
        )

    with raises(BuildError) as serial:
        automata.materials.build(universe(tmp_path / "serial"), jobs=1)
    with raises(BuildError) as parallel:
        automata.materials.build(universe(tmp_path / "parallel"), jobs=4)

    assert parallel.value.key_path == ["homeworks", "02", "b.pdf"]
    assert str(parallel.value) == str(serial.value).replace("serial", "parallel")
    assert "exit status 4" in str(parallel.value)
    assert "it broke" in str(parallel.value)


def test_after_a_failure_no_new_recipes_start_but_running_ones_finish(tmp_path):
    # given: with two jobs, a recipe that fails at once, one that is still
    # running when it does, and ones after them (in the failing publication,
    # and in another) that haven't started
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": "exit 1", "after.pdf": "touch after.pdf"},
                "02": {"slow.pdf": "sleep 0.5; touch slow.pdf"},
                "03": {"later.pdf": "touch later.pdf"},
            }
        },
    )

    # when
    with raises(BuildError) as error:
        automata.materials.build(universe, jobs=2)

    # then
    assert error.value.key_path == ["homeworks", "01", "a.pdf"]
    homeworks = tmp_path / "homeworks"
    assert (homeworks / "02" / "slow.pdf").exists()
    assert not (homeworks / "01" / "after.pdf").exists()
    assert not (homeworks / "03" / "later.pdf").exists()


def test_after_a_failure_the_wait_for_running_recipes_is_announced(tmp_path):
    # given: a failure while two other recipes are still running
    hooks, calls = _recording_hooks()
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": "sleep 0.5; touch a.pdf"},
                "02": {"b.pdf": "sleep 0.5; touch b.pdf"},
                "03": {"c.pdf": "exit 1"},
            }
        },
    )

    # when
    with raises(BuildError):
        automata.materials.build(universe, jobs=3, hooks=hooks)

    # then: once, naming them, before they finished
    (waiting,) = [a for name, a in calls if name == "on_build_waiting_for_recipes"]
    assert sorted(
        str((r.workdir / r.path).relative_to(tmp_path)) for r in waiting.running
    ) == ["homeworks/01/a.pdf", "homeworks/02/b.pdf"]
    assert (tmp_path / "homeworks" / "01" / "a.pdf").exists()


def test_a_failure_with_nothing_running_announces_no_wait(tmp_path):
    hooks, calls = _recording_hooks()
    universe = _universe(tmp_path, {"homeworks": {"01": {"a.pdf": "exit 1"}}})

    with raises(BuildError):
        automata.materials.build(universe, jobs=3, hooks=hooks)

    assert not [a for name, a in calls if name == "on_build_waiting_for_recipes"]


def test_a_failure_stops_recipes_that_come_before_it_but_havent_started(tmp_path):
    # given: a failure (in the second publication) while the first
    # publication's first recipe runs, before its second has started
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": "sleep 0.3; touch a.pdf", "b.pdf": "touch b.pdf"},
                "02": {"c.pdf": "exit 1"},
            }
        },
    )

    # when
    with raises(BuildError) as error:
        automata.materials.build(universe, jobs=2)

    # then
    assert error.value.key_path == ["homeworks", "02", "c.pdf"]
    assert (tmp_path / "homeworks" / "01" / "a.pdf").exists()
    assert not (tmp_path / "homeworks" / "01" / "b.pdf").exists()


def test_the_first_failure_in_the_materials_order_is_reported(tmp_path):
    # given: two failures, the later (in the materials' order) failing first
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": "sleep 0.3; exit 1"},
                "02": {"b.pdf": "exit 2"},
            }
        },
    )

    with raises(BuildError) as error:
        automata.materials.build(universe, jobs=2)

    assert error.value.key_path == ["homeworks", "01", "a.pdf"]


def test_a_missing_file_is_a_failure_too(tmp_path):
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"a.pdf": "true", "b.pdf": "touch b.pdf"},
                "02": {"c.pdf": "touch c.pdf"},
            }
        },
    )

    with raises(BuildError) as error:
        automata.materials.build(universe, jobs=2)

    assert error.value.key_path == ["homeworks", "01", "a.pdf"]
    assert "was not created" in str(error.value)
    assert not (tmp_path / "homeworks" / "01" / "b.pdf").exists()


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


@pytest.mark.parametrize(
    "jobs, how",
    [(1, "interrupt"), (3, "interrupt"), (3, "terminate"), (3, "hang up")],
)
def test_an_interrupted_build_stops_its_recipes(tmp_path, jobs, how):
    # given: a recipe that starts a long-running program (whose pid it writes
    # down), and then, while it runs, an interrupt (as from Ctrl-C) in the hook
    # announcing another recipe
    pid_file = tmp_path / "pid"
    universe = _universe(
        tmp_path,
        {
            "homeworks": {
                "01": {"slow.pdf": f"sleep 30 & echo $! > {pid_file}; wait"},
                "02": {"b.pdf": "touch b.pdf"},
            }
        },
    )
    hooks = BuildHooks()

    @hooks.on_build_artifact_recipe.register()
    def interrupt(args):
        if args.path == "b.pdf":
            for _ in range(100):
                if pid_file.exists() and pid_file.read_text().strip():
                    break
                time.sleep(0.05)
            if how == "interrupt":
                raise KeyboardInterrupt
            os.kill(os.getpid(), {"terminate": signal.SIGTERM}.get(how, signal.SIGHUP))
            time.sleep(5)

    # when
    start = time.monotonic()
    with raises(KeyboardInterrupt if how == "interrupt" else SystemExit):
        if jobs == 1:
            # (one at a time, the interrupt arrives during the slow recipe)
            signal.setitimer(signal.ITIMER_REAL, 0.5)
            previous = signal.signal(
                signal.SIGALRM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt)
            )
            try:
                automata.materials.build(universe, jobs=jobs)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, previous)
        else:
            automata.materials.build(universe, jobs=jobs, hooks=hooks)

    # then: it stopped at once, and so did the recipe's program (and it left
    # the signals as they were)
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    assert time.monotonic() - start < 10
    pid = int(pid_file.read_text())
    for _ in range(100):
        if _gone(pid):
            break
        time.sleep(0.05)
    assert _gone(pid)


def test_stopping_kills_a_program_that_ignores_the_request_to_exit(tmp_path):
    # given: a recipe whose program ignores SIGTERM, and outlives the recipe's
    # shell (which exits when asked)
    import threading

    from automata.materials._build import _Recipes

    pid_file = tmp_path / "pid"
    recipes = _Recipes()
    recipes.grace = 0.5
    recipe = f"sh -c 'trap \"\" TERM; echo $$ > {pid_file}; sleep 30' & sleep 30"
    thread = threading.Thread(target=recipes, args=(recipe,), kwargs={"shell": True})
    thread.start()
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        time.sleep(0.05)
    pid = int(pid_file.read_text())

    # when
    start = time.monotonic()
    recipes.stop()

    # then it was killed once the grace period was over
    try:
        assert time.monotonic() - start < 5
        for _ in range(40):
            if _gone(pid):
                break
            time.sleep(0.05)
        assert _gone(pid)
    finally:
        if not _gone(pid):
            os.kill(pid, signal.SIGKILL)
        thread.join()
