import pathlib
from textwrap import dedent

import pytest
from pytest import fixture, raises

import automata.materials
from automata.hooks import ExportCopyHookArgs, ExportHooks, ExportNodeHookArgs
from automata.materials import UnbuiltArtifact, build, discover, export
from automata.materials.exceptions import ExportError


@fixture
def outdir(tmpdir):
    outdir = pathlib.Path(tmpdir) / "out"
    outdir.mkdir()
    return outdir


def test_export(default_example_course, outdir):
    # given
    discovered = automata.materials.discover(default_example_course.path)
    builts = automata.materials.build(discovered)

    # when
    exported = automata.materials.export(builts, outdir)

    # then
    assert (outdir / "homeworks" / "01-intro" / "homework.pdf").exists()
    assert not (outdir / "homeworks" / "02-python" / "solution.pdf").exists()

    assert (
        "homework.pdf"
        in exported.collections["homeworks"].publications["01-intro"].artifacts
    )


def test_artifact_not_copied_if_not_released(default_example_course, outdir):
    # given
    discovered = automata.materials.discover(default_example_course.path)
    built = automata.materials.build(discovered)
    publication = built.collections["homeworks"].publications["02-python"]

    # when
    automata.materials.export(built, outdir)

    # then
    assert (outdir / "homeworks" / "01-intro" / "homework.pdf").exists()
    assert not (outdir / "homeworks" / "02-python" / "solution.pdf").exists()

    assert "solution.pdf" not in (publication.artifacts)


def test_capable_of_exporting_entire_directories(temporary_course, outdir):
    collection_yaml = dedent(
        """
        publication_schema:
            required_artifacts:
                - problems/

            optional_artifacts:
                - template.zip

            metadata_schema:
                required_keys:
                  name:
                      type: string
                  date:
                      type: datetime

            is_ordered: true
    """
    )

    publication_yaml = dedent(
        """
        artifacts:
            problems/:
                recipe: mkdir problems && touch problems/a.pdf problems/b.pdf
        metadata:
            name: Homework
            date: 2021-10-05 23:59:00
        """
    )

    temporary_course.create_collection("homeworks", collection_yaml)
    temporary_course.create_publication("homeworks", "01-testing", publication_yaml)

    discovered = automata.materials.discover(temporary_course.path)
    built = automata.materials.build(discovered)
    _ = automata.materials.export(built, outdir)

    assert (outdir / "homeworks" / "01-testing" / "problems").is_dir()
    assert (outdir / "homeworks" / "01-testing" / "problems" / "a.pdf").is_file()
    assert (outdir / "homeworks" / "01-testing" / "problems" / "b.pdf").is_file()


def test_exporting_a_directory_again_replaces_it(temporary_course, outdir):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: [problems]"
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        """
        artifacts:
            problems:
                recipe: rm -rf problems && mkdir problems && touch problems/a.pdf
        metadata: {}
        """,
    )
    exported = outdir / "homeworks" / "01" / "problems"

    # given: an earlier export, with a file the current build no longer makes
    built = automata.materials.build(automata.materials.discover(temporary_course.path))
    automata.materials.export(built, outdir)
    (exported / "stale.pdf").write_text("stale")

    # when
    built = automata.materials.build(automata.materials.discover(temporary_course.path))
    automata.materials.export(built, outdir)

    # then
    assert sorted(p.name for p in exported.iterdir()) == ["a.pdf"]


def test_exporting_a_file_again_replaces_it(temporary_course, outdir):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: [hw.txt]"
    )
    temporary_course.create_publication(
        "homeworks", "01", "artifacts:\n    hw.txt:\n        recipe: echo new > hw.txt"
    )
    exported = outdir / "homeworks" / "01" / "hw.txt"
    exported.parent.mkdir(parents=True)
    exported.write_text("old")

    built = automata.materials.build(automata.materials.discover(temporary_course.path))
    automata.materials.export(built, outdir)

    assert exported.read_text() == "new\n"


def test_export_raises_when_artifact_not_built(outdir):
    """Test that export() raises ValueError when given an unbuilt artifact."""
    # given: a publication containing an unbuilt artifact
    unbuilt_artifact = automata.materials.UnbuiltArtifact(
        workdir=pathlib.Path.cwd(),
        path="foo.pdf",
        recipe="touch foo.pdf",
    )
    publication = automata.materials.Publication(
        metadata={},
        artifacts={"foo.pdf": unbuilt_artifact},
    )

    # when/then: exporting should raise ValueError
    with raises(ValueError) as exc_info:
        automata.materials.export(publication, outdir)

    assert "Cannot export an unbuilt artifact" in str(exc_info.value)


# export hooks tests
# --------------------------------------------------------------------------------------


def test_export_invokes_on_export_node_hook(default_example_course, outdir):
    """Test that on_export_node hook is invoked for each node."""
    # given
    nodes = []
    hooks = ExportHooks()

    @hooks.on_export_node.register()
    def track_nodes(args: ExportNodeHookArgs) -> None:
        nodes.append((args.key, args.node_type))

    discovered = automata.materials.discover(default_example_course.path)
    built = automata.materials.build(discovered)

    # when
    automata.materials.export(built, outdir, hooks=hooks)

    # then
    assert len(nodes) > 0
    node_types = {node_type for _, node_type in nodes}
    assert "collection" in node_types
    assert "publication" in node_types


def test_export_invokes_on_export_copy_hook(default_example_course, outdir):
    """Test that on_export_copy hook is invoked when copying files."""
    # given
    copies = []
    hooks = ExportHooks()

    @hooks.on_export_copy.register()
    def track_copies(args: ExportCopyHookArgs) -> None:
        copies.append((args.src, args.dst))

    discovered = automata.materials.discover(default_example_course.path)
    built = automata.materials.build(discovered)

    # when
    automata.materials.export(built, outdir, hooks=hooks)

    # then
    assert len(copies) > 0
    # Check that all destinations are under outdir
    assert all(str(dst).startswith(str(outdir)) for _, dst in copies)


def test_on_export_node_shell_script_receives_json(
    default_example_course, outdir, tmp_path
):
    """Test that shell script on on_export_node receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.jsonl"
    hooks = ExportHooks()
    hooks.on_export_node.register_shell_script(
        f"cat >> {output_file} && echo >> {output_file}"
    )

    discovered = automata.materials.discover(default_example_course.path)
    built = automata.materials.build(discovered)

    # when
    automata.materials.export(built, outdir, hooks=hooks)

    # then
    lines = output_file.read_text().strip().split("\n")
    assert len(lines) > 0
    for line in lines:
        content = json.loads(line)
        assert "key" in content
        assert "node_type" in content
        assert content["node_type"] in ("collection", "publication", "artifact")


def test_on_export_copy_shell_script_receives_json(
    default_example_course, outdir, tmp_path
):
    """Test that shell script on on_export_copy receives JSON payload."""
    # given
    import json

    output_file = tmp_path / "output.jsonl"
    hooks = ExportHooks()
    hooks.on_export_copy.register_shell_script(
        f"cat >> {output_file} && echo >> {output_file}"
    )

    discovered = automata.materials.discover(default_example_course.path)
    built = automata.materials.build(discovered)

    # when
    automata.materials.export(built, outdir, hooks=hooks)

    # then
    lines = output_file.read_text().strip().split("\n")
    assert len(lines) > 0
    for line in lines:
        content = json.loads(line)
        assert "src" in content
        assert "dst" in content


# what export won't delete or write ====================================================


def _publication(workdir: pathlib.Path, key: str, path: str = "notes.txt"):
    """A built publication in the default collection, with the artifact *key*."""
    from automata.materials import (
        BuiltArtifact,
        Collection,
        Publication,
        PublicationSchema,
        Universe,
    )

    publication = Publication(
        metadata={}, artifacts={key: BuiltArtifact(workdir=workdir, path=path)}
    )
    schema = PublicationSchema(required_artifacts=[], allow_unspecified_artifacts=True)
    return Universe({"default": Collection(schema, {"notes": publication})})


@pytest.mark.parametrize("key", ["absolute", "../../../../victim", "../../../.."])
def test_export_does_not_touch_files_outside_outdir(tmp_path, key):
    # given an artifact whose key leads outside the output directory (discovery
    # rejects such keys, but export doesn't rely on it)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "precious.txt").write_text("keep me")
    (tmp_path / "precious.txt").write_text("keep me too")
    workdir = tmp_path / "course" / "notes"
    workdir.mkdir(parents=True)
    (workdir / "notes.txt").write_text("x")
    if key == "absolute":
        key = str(victim)

    # when
    with raises(ExportError, match="not inside the output directory"):
        export(_publication(workdir, key), outdir=tmp_path / "course" / "_build")

    # then nothing outside the output directory was changed
    assert (victim / "precious.txt").read_text() == "keep me"
    assert (tmp_path / "precious.txt").read_text() == "keep me too"


def test_export_onto_source_keeps_the_source(temporary_course):
    # given a hand-made artifact, with no recipe
    temporary_course.create_collection(
        "hw", "publication_schema:\n    required_artifacts: [hw.pdf]"
    )
    temporary_course.create_publication("hw", "01", "artifacts:\n    hw.pdf: {}")
    root = pathlib.Path(temporary_course.path)
    source = root / "hw" / "01" / "hw.pdf"
    source.write_text("hand-written homework")
    built = build(discover(root), jobs=1)

    # when the output directory is the project itself
    with raises(ExportError, match="overlaps its source"):
        export(built, outdir=root)

    # then
    assert source.read_text() == "hand-written homework"


def test_export_into_a_directory_artifacts_source_keeps_the_source(tmp_path):
    # given a directory artifact, exported to a directory inside it
    workdir = tmp_path / "notes"
    (workdir / "data").mkdir(parents=True)
    (workdir / "data" / "a.csv").write_text("1,2")

    # when
    with raises(ExportError, match="overlaps its source"):
        export(_publication(workdir, "x", path="."), outdir=workdir / "data" / "_build")

    # then
    assert (workdir / "data" / "a.csv").read_text() == "1,2"


def test_export_of_an_artifact_with_default_prefix_keeps_outdir(tmp_path):
    # given
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "hw.pdf").write_text("x")
    built = build(UnbuiltArtifact(workdir=workdir, path="hw.pdf"), jobs=1)
    outdir = tmp_path / "out"
    outdir.mkdir()
    (outdir / "index.html").write_text("site")

    # when
    exported = export(built, outdir)

    # then the artifact is exported under its own file name
    assert (outdir / "index.html").read_text() == "site"
    assert (outdir / "hw.pdf").read_text() == "x"
    assert exported.path == "hw.pdf"


@pytest.mark.parametrize("link_to", ["nowhere", ".."], ids=["broken", "ancestor"])
def test_a_bad_symlink_in_a_directory_artifact_is_an_error(tmp_path, link_to):
    # given a directory artifact with a broken or looping link in it
    workdir = tmp_path / "notes"
    (workdir / "problems" / "sub").mkdir(parents=True)
    (workdir / "problems" / "a.pdf").write_text("a")
    link = workdir / "problems" / "sub" / "link"
    link.symlink_to(link_to)
    outdir = tmp_path / "out"
    (outdir / "default" / "notes" / "problems").mkdir(parents=True)
    (outdir / "default" / "notes" / "problems" / "old.pdf").write_text("old")

    # when
    with raises(ExportError) as excinfo:
        export(_publication(workdir, "problems/", path="problems"), outdir)

    # then the error names the link and the artifact, and nothing was replaced
    assert f"The symbolic link {link} in the artifact default/notes/problems" in str(
        excinfo.value
    )
    assert (outdir / "default" / "notes" / "problems" / "old.pdf").exists()


def test_a_good_symlink_in_a_directory_artifact_is_followed(tmp_path):
    workdir = tmp_path / "notes"
    (workdir / "problems").mkdir(parents=True)
    (workdir / "shared.pdf").write_text("shared")
    (workdir / "problems" / "shared.pdf").symlink_to("../shared.pdf")
    outdir = tmp_path / "out"

    export(_publication(workdir, "problems/", path="problems"), outdir)

    copied = outdir / "default" / "notes" / "problems" / "shared.pdf"
    assert copied.read_text() == "shared"
    assert not copied.is_symlink()
