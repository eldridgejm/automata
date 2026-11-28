import datetime
import pathlib
import subprocess
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from pytest import raises

import automata.materials
from automata.hooks import (
    BuildArtifactHookArgs,
    BuildArtifactSuccessHookArgs,
    BuildHooks,
    BuildMaterialsNodeHookArgs,
)
from automata.materials.exceptions import BuildError
from automata.util.resolution import times_in


def test_build_artifact_integration(default_example_course):
    # given
    universe = automata.materials.discover(default_example_course.path)
    artifact = (
        universe.collections["homeworks"]
        .publications["01-intro"]
        .artifacts["solution.pdf"]
    )

    # when
    result = automata.materials.build(artifact)

    # then
    assert (
        default_example_course.path / "homeworks" / "01-intro" / "solution.pdf"
    ).exists()
    assert result.workdir == artifact.workdir
    assert result.path == artifact.path
    assert result.path


def test_build_artifact_when_release_time_is_in_future():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        release_time=datetime.datetime(2020, 2, 28, 23, 59, 0),
    )

    proc = Mock()
    proc.returncode = 0
    run = Mock(return_value=proc)
    current_time = datetime.datetime(2020, 1, 1, 0, 0, 0)

    # when
    result = automata.materials.build(artifact, run=run, current_time=current_time)

    # then
    assert result is None
    assert not run.called


def test_build_artifact_when_not_ready():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        release_time=datetime.datetime(2020, 2, 28, 23, 59, 0),
        ready=False,
    )

    proc = Mock()
    proc.returncode = 0
    run = Mock(return_value=proc)
    current_time = datetime.datetime(2020, 3, 1, 0, 0, 0)

    # when
    result = automata.materials.build(artifact, run=run, current_time=current_time)

    # then
    assert result is None
    assert not run.called


def test_build_artifact_when_release_time_is_in_future_ignore_release_time():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        release_time=datetime.datetime(2020, 2, 28, 23, 59, 0),
    )

    proc = Mock()
    proc.returncode = 0
    run = Mock(return_value=proc)
    current_time = datetime.datetime(2020, 1, 1, 0, 0, 0)
    exists = Mock(return_value=True)

    # when
    result = automata.materials.build(
        artifact,
        run=run,
        current_time=current_time,
        exists=exists,
        ignore_release_time=True,
    )

    # then
    assert result.path
    assert run.called


def test_build_artifact_when_recipe_is_none():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(), path="foo.pdf", recipe=None
    )

    run = Mock()
    exists = Mock(return_value=True)

    # when
    result = automata.materials.build(artifact, run=run, exists=exists)

    # then
    assert result.path
    assert not run.called


def test_build_artifact_when_recipe_is_none_raises_if_no_path():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(), path="foo.pdf", recipe=None
    )

    run = Mock()
    exists = Mock(return_value=False)

    # when
    with raises(automata.materials.exceptions.BuildError):
        automata.materials.build(artifact, run=run, exists=exists)


def test_build_artifact_when_recipe_is_none_does_not_raise_if_missing_ok():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(), path="foo.pdf", recipe=None, missing_ok=True
    )

    run = Mock()
    exists = Mock(return_value=False)

    # when
    result = automata.materials.build(artifact, run=run, exists=exists)
    assert result is None


def test_build_artifact_raises_if_no_file():
    # given
    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(), path="foo.pdf", recipe="touch bar"
    )

    run = Mock()
    exists = Mock(return_value=False)

    # when
    with raises(automata.materials.exceptions.BuildError):
        automata.materials.build(artifact, run=run, exists=exists)


def test_build_collection(default_example_course):
    # given
    universe = automata.materials.discover(default_example_course.path)

    # when
    built_universe = automata.materials.build(universe)

    # then
    assert (
        default_example_course.path / "homeworks" / "01-intro" / "solution.pdf"
    ).exists()
    build_result = (
        built_universe.collections["homeworks"]
        .publications["01-intro"]
        .artifacts["solution.pdf"]
    )

    assert build_result.path

    # check that a deep copy is made
    del universe.collections["homeworks"]
    assert "homeworks" in built_universe.collections

    # check that artifacts that have not been released are not built
    assert (
        "solution.pdf"
        not in built_universe.collections["homeworks"]
        .publications["02-python"]
        .artifacts
    )

    # check that publications that have not been released are not build
    assert (
        "04-publication_not_released"
        not in built_universe.collections["homeworks"].publications
    )


# build error message tests
# --------------------------------------------------------------------------------------


def test_build_error_message_includes_stderr_on_recipe_failure(temporary_course):
    """Test that build errors include stderr output when a recipe fails."""
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts:
                - homework.pdf
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
        metadata: {}
        artifacts:
            homework.pdf:
                recipe: echo "custom error message from recipe" >&2 && exit 1
        """,
    )

    universe = automata.materials.discover(temporary_course.path)

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    error_message = str(exc_info.value)
    assert "custom error message from recipe" in error_message


def test_build_error_message_on_missing_artifact(temporary_course):
    """Test that build errors clearly indicate when an artifact file is missing."""
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts:
                - homework.pdf
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
        metadata: {}
        artifacts:
            homework.pdf:
                recipe: echo "this does not create homework.pdf"
        """,
    )

    universe = automata.materials.discover(temporary_course.path)

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    error_message = str(exc_info.value)
    assert error_message.startswith(
        "Recipe for homeworks/01-intro/homework.pdf finished, but homework.pdf "
        "was not created"
    )
    assert "this does not create homework.pdf" in error_message  # its output


def test_build_error_message_includes_artifact_path(temporary_course):
    """Test that build errors include the full path to the artifact."""
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts:
                - output/homework.pdf
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
        metadata: {}
        artifacts:
            output/homework.pdf:
                path: output/homework.pdf
                recipe: mkdir -p output && echo "not creating the file"
        """,
    )

    universe = automata.materials.discover(temporary_course.path)

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    error_message = str(exc_info.value)
    assert "output/homework.pdf" in error_message


def _failing_course(temporary_course, recipe):
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts:
                - homework.pdf
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        f"""
        metadata: {{}}
        artifacts:
            homework.pdf:
                recipe: {recipe}
        """,
    )
    return automata.materials.discover(temporary_course.path)


def test_recipe_failure_names_the_artifact_command_directory_and_status(
    temporary_course,
):
    universe = _failing_course(temporary_course, "echo compiling && exit 3")

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    message = str(exc_info.value)
    assert message.startswith(
        "Building homeworks/01-intro/homework.pdf failed (exit status 3)."
    )
    assert "recipe: echo compiling && exit 3" in message
    assert (
        f"in working directory: {temporary_course.path / 'homeworks' / '01-intro'}"
        in message
    )


def test_recipe_failure_shows_stdout_and_stderr_in_order(temporary_course):
    # LaTeX writes its errors to stdout, not stderr
    universe = _failing_course(
        temporary_course,
        "echo 'first (stdout)' && echo 'second (stderr)' >&2 "
        "&& echo '! Undefined control sequence.' && exit 1",
    )

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    message = str(exc_info.value)
    first = message.index("first (stdout)")
    second = message.index("second (stderr)")
    third = message.index("! Undefined control sequence.")
    assert first < second < third


def test_recipe_failure_shows_only_the_last_lines_of_long_output(temporary_course):
    universe = _failing_course(
        temporary_course, "for i in $(seq 1 100); do echo line-$i; done; exit 1"
    )

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    message = str(exc_info.value)
    assert "line-100" in message
    assert "line-71" in message
    assert "line-70\n" not in message
    assert "last 30 of 100 lines" in message


def test_missing_file_without_a_recipe_names_the_artifact(temporary_course):
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts:
                - homework.pdf
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
        metadata: {}
        artifacts:
            homework.pdf:
                path: homework.pdf
        """,
    )
    universe = automata.materials.discover(temporary_course.path)

    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe)

    message = str(exc_info.value)
    assert "homeworks/01-intro/homework.pdf" in message
    assert "does not exist" in message


def test_verbose_serial_build_streams_output_instead_of_capturing_it(
    temporary_course,
):
    # given: a fake runner that records how it was asked to run the recipe
    universe = _failing_course(temporary_course, "make homework.pdf")
    calls = []

    def run(cmd, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(cmd, 2)

    # when
    with raises(automata.materials.exceptions.BuildError) as exc_info:
        automata.materials.build(universe, verbose=True, jobs=1, run=run)

    # then: output was not captured, and the message points to it
    assert "stdout" not in calls[0]
    assert "output shown above" in str(exc_info.value)


def test_build_raises_when_artifact_already_built():
    """Test that build() raises ValueError when given an already-built artifact."""
    # given: a publication containing an already-built artifact
    built_artifact = automata.materials.BuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        returncode=0,
        stdout="",
        stderr="",
    )
    publication = automata.materials.Publication(
        metadata={},
        artifacts={"foo.pdf": built_artifact},
    )

    # when/then: building should raise ValueError
    with raises(ValueError) as exc_info:
        automata.materials.build(publication)

    assert "Cannot build an already built artifact" in str(exc_info.value)


# build hooks tests
# --------------------------------------------------------------------------------------


def _fake_run_success(cmd, **kwargs):
    """Fake subprocess.run that always succeeds."""

    class FakeProc:
        returncode = 0
        stdout = b""
        stderr = b""

    return FakeProc()


def _fake_exists_true(path):
    """Fake Path.exists that always returns True."""
    return True


def _fake_exists_false(path):
    """Fake Path.exists that always returns False."""
    return False


def test_build_invokes_on_build_materials_node_hook(default_example_course):
    """Test that on_build_materials_node hook is invoked for each node."""
    # given
    nodes = []
    hooks = BuildHooks()

    @hooks.on_build_materials_node.register()
    def track_nodes(args: BuildMaterialsNodeHookArgs) -> None:
        nodes.append((args.key, args.node_type))

    universe = automata.materials.discover(default_example_course.path)

    # when
    automata.materials.build(universe, hooks=hooks)

    # then
    assert len(nodes) > 0
    node_types = {node_type for _, node_type in nodes}
    assert "collection" in node_types
    assert "publication" in node_types


def test_build_invokes_on_build_artifact_too_soon_hook():
    """Test that on_build_artifact_too_soon fires when release time hasn't passed."""
    # given
    too_soon_artifacts = []
    hooks = BuildHooks()

    @hooks.on_build_artifact_too_soon.register()
    def track_too_soon(args: BuildArtifactHookArgs) -> None:
        too_soon_artifacts.append(args.path)

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        release_time=datetime.datetime(2020, 2, 28, 23, 59, 0),
    )
    current_time = datetime.datetime(2020, 1, 1, 0, 0, 0)

    # when
    automata.materials.build(artifact, current_time=current_time, hooks=hooks)

    # then
    assert len(too_soon_artifacts) == 1
    assert too_soon_artifacts[0] == "foo.pdf"


def test_build_invokes_on_build_artifact_not_ready_hook():
    """Test that on_build_artifact_not_ready fires when an artifact is not ready."""
    # given
    not_ready_artifacts = []
    hooks = BuildHooks()

    @hooks.on_build_artifact_not_ready.register()
    def track_not_ready(args: BuildArtifactHookArgs) -> None:
        not_ready_artifacts.append(args.path)

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        ready=False,
    )

    # when
    automata.materials.build(artifact, hooks=hooks)

    # then
    assert len(not_ready_artifacts) == 1
    assert not_ready_artifacts[0] == "foo.pdf"


def test_build_invokes_on_build_artifact_missing_hook():
    """Test that on_build_artifact_missing fires when missing_ok allows it."""
    # given
    missing_artifacts = []
    hooks = BuildHooks()

    @hooks.on_build_artifact_missing.register()
    def track_missing(args: BuildArtifactHookArgs) -> None:
        missing_artifacts.append(args.path)

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe=None,
        missing_ok=True,
    )

    # when
    automata.materials.build(artifact, exists=_fake_exists_false, hooks=hooks)

    # then
    assert len(missing_artifacts) == 1
    assert missing_artifacts[0] == "foo.pdf"


def test_build_invokes_on_build_artifact_recipe_hook():
    """Test that on_build_artifact_recipe hook is invoked when running a recipe."""
    # given
    recipe_artifacts = []
    hooks = BuildHooks()

    @hooks.on_build_artifact_recipe.register()
    def track_recipe(args: BuildArtifactHookArgs) -> None:
        recipe_artifacts.append((args.path, args.recipe))

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
    )

    # when
    automata.materials.build(
        artifact, run=_fake_run_success, exists=_fake_exists_true, hooks=hooks
    )

    # then
    assert len(recipe_artifacts) == 1
    assert recipe_artifacts[0] == ("foo.pdf", "echo hi")


def test_build_invokes_on_build_artifact_success_hook():
    """Test that on_build_artifact_success hook is invoked when build succeeds."""
    # given
    success_artifacts = []
    hooks = BuildHooks()

    @hooks.on_build_artifact_success.register()
    def track_success(args: BuildArtifactSuccessHookArgs) -> None:
        success_artifacts.append((args.path, args.returncode))

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
    )

    # when
    automata.materials.build(
        artifact, run=_fake_run_success, exists=_fake_exists_true, hooks=hooks
    )

    # then
    assert len(success_artifacts) == 1
    assert success_artifacts[0] == ("foo.pdf", 0)


def test_on_build_artifact_success_shell_script_receives_json(tmp_path):
    """Test that shell script on on_build_artifact_success receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.json"
    hooks = BuildHooks()
    hooks.on_build_artifact_success.register_shell_script(f"cat > {output_file}")

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
    )

    # when
    automata.materials.build(
        artifact, run=_fake_run_success, exists=_fake_exists_true, hooks=hooks
    )

    # then
    content = json.loads(output_file.read_text())
    assert "path" in content
    assert content["path"] == "foo.pdf"
    assert content["returncode"] == 0


def test_on_build_materials_node_shell_script_receives_json(
    default_example_course, tmp_path
):
    """Test that shell script on on_build_materials_node receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.jsonl"
    hooks = BuildHooks()
    hooks.on_build_materials_node.register_shell_script(
        f"cat >> {output_file} && echo >> {output_file}"
    )

    universe = automata.materials.discover(default_example_course.path)

    # when
    automata.materials.build(universe, hooks=hooks)

    # then
    lines = output_file.read_text().strip().split("\n")
    assert len(lines) > 0
    for line in lines:
        content = json.loads(line)
        assert "key" in content
        assert "node_type" in content
        assert content["node_type"] in ("collection", "publication", "artifact")


def test_on_build_artifact_too_soon_shell_script_receives_json(tmp_path):
    """Test that shell script on on_build_artifact_too_soon receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.json"
    hooks = BuildHooks()
    hooks.on_build_artifact_too_soon.register_shell_script(f"cat > {output_file}")

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        release_time=datetime.datetime(2020, 2, 28, 23, 59, 0),
    )
    current_time = datetime.datetime(2020, 1, 1, 0, 0, 0)

    # when
    automata.materials.build(artifact, current_time=current_time, hooks=hooks)

    # then
    content = json.loads(output_file.read_text())
    assert content["path"] == "foo.pdf"
    assert content["recipe"] == "echo hi"
    assert "release_time" in content


def test_on_build_artifact_not_ready_shell_script_receives_json(tmp_path):
    """Test that shell script on on_build_artifact_not_ready receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.json"
    hooks = BuildHooks()
    hooks.on_build_artifact_not_ready.register_shell_script(f"cat > {output_file}")

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
        ready=False,
    )

    # when
    automata.materials.build(artifact, hooks=hooks)

    # then
    content = json.loads(output_file.read_text())
    assert content["path"] == "foo.pdf"
    assert content["ready"] is False


def test_on_build_artifact_missing_shell_script_receives_json(tmp_path):
    """Test that shell script on on_build_artifact_missing receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.json"
    hooks = BuildHooks()
    hooks.on_build_artifact_missing.register_shell_script(f"cat > {output_file}")

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe=None,
        missing_ok=True,
    )

    # when
    automata.materials.build(artifact, exists=_fake_exists_false, hooks=hooks)

    # then
    content = json.loads(output_file.read_text())
    assert content["path"] == "foo.pdf"
    assert content["missing_ok"] is True


def test_on_build_artifact_recipe_shell_script_receives_json(tmp_path):
    """Test that shell script on on_build_artifact_recipe receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.json"
    hooks = BuildHooks()
    hooks.on_build_artifact_recipe.register_shell_script(f"cat > {output_file}")

    artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="echo hi",
    )

    # when
    automata.materials.build(
        artifact, run=_fake_run_success, exists=_fake_exists_true, hooks=hooks
    )

    # then
    content = json.loads(output_file.read_text())
    assert content["path"] == "foo.pdf"
    assert content["recipe"] == "echo hi"


# timezones ============================================================================


def _release_at(temporary_course, release_time):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: [hw.txt]"
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        f"""
        artifacts:
            hw.txt:
                recipe: touch hw.txt
                release_time: {release_time}
        """,
    )
    return automata.materials.discover(temporary_course.path)


def _is_built(universe):
    return "hw.txt" in universe.collections["homeworks"].publications["01"].artifacts


def test_release_times_with_an_offset_are_compared_correctly(temporary_course):
    # 08:00 UTC on Jan 1 is released at 09:00 UTC, but not at 07:00 UTC
    discovered = _release_at(temporary_course, "2025-01-01 00:00:00-08:00")
    utc = datetime.timezone.utc

    before = automata.materials.build(
        discovered, current_time=datetime.datetime(2025, 1, 1, 7, tzinfo=utc)
    )
    after = automata.materials.build(
        discovered, current_time=datetime.datetime(2025, 1, 1, 9, tzinfo=utc)
    )

    assert not _is_built(before)
    assert _is_built(after)


def test_a_naive_release_time_works_with_an_aware_current_time(temporary_course):
    discovered = _release_at(temporary_course, "2025-01-01 00:00:00")
    later = datetime.datetime(2025, 1, 2).astimezone()

    built = automata.materials.build(discovered, current_time=later)

    assert _is_built(built)


def test_building_a_built_artifact_gives_it_back_unchanged():
    built = automata.materials.BuiltArtifact(
        workdir=pathlib.Path.cwd(), path="foo.pdf", returncode=0
    )

    assert automata.materials.build(built) is built


def test_build_error_shows_braces_in_the_path_once(tmp_path):
    artifact = automata.materials.UnbuiltArtifact(
        workdir=tmp_path, path="notes{v2}.pdf", recipe="exit 3"
    )
    with raises(BuildError) as error:
        automata.materials.build(artifact, jobs=1)
    assert f"Building {tmp_path / 'notes{v2}.pdf'} failed" in str(error.value)


def test_missing_file_error_shows_braces_in_the_path_once(tmp_path):
    artifact = automata.materials.UnbuiltArtifact(workdir=tmp_path, path="a{b}.pdf")
    with raises(BuildError) as error:
        automata.materials.build(artifact, jobs=1)
    assert str(error.value).startswith(f"Artifact {tmp_path / 'a{b}.pdf'} has no")


@pytest.mark.parametrize("jobs", [1, 2])
@pytest.mark.parametrize(
    "workdir, recipe, reason",
    [
        ("missing", "touch hw.pdf", "No such file or directory"),
        (".", "echo a\0b", "embedded null byte"),
    ],
    ids=["missing workdir", "NUL in recipe"],
)
def test_a_recipe_that_cant_be_started_is_a_build_error(
    tmp_path, jobs, workdir, recipe, reason
):
    # given an artifact in a publication, as the build names it
    artifact = automata.materials.UnbuiltArtifact(
        workdir=tmp_path / workdir, path="hw.pdf", recipe=recipe
    )
    publication = automata.materials.Publication(
        metadata={}, artifacts={"hw.pdf": artifact}
    )

    # when / then
    with raises(BuildError) as error:
        automata.materials.build(publication, jobs=jobs)
    message = str(error.value)
    assert message.startswith("The recipe for hw.pdf couldn't be started")
    assert reason in message


def test_release_in_the_repeated_hour_is_not_built_early(tmp_path):
    # given: DST ends in Los Angeles on 2026-11-01, 01:00-02:00 happens twice
    (tmp_path / "sol.pdf").write_text("x")
    utc = datetime.timezone.utc
    release = datetime.datetime(2026, 11, 1, 9, 15, tzinfo=utc)  # 01:15 PST
    now = datetime.datetime(2026, 11, 1, 8, 30, tzinfo=utc)  # 01:30 PDT, earlier
    artifact = automata.materials.UnbuiltArtifact(
        workdir=tmp_path, path="sol.pdf", release_time=release
    )

    # when
    with times_in(ZoneInfo("America/Los_Angeles")):
        result = automata.materials.build(artifact, current_time=now, jobs=1)

    # then the release is 45 minutes away, so the artifact is not built
    assert result is None
