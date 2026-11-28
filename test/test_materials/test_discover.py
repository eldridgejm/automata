import copy
import datetime
import json
import os
import pathlib
from textwrap import dedent

import pytest
from pytest import raises

from automata.hooks import DiscoverHookArgs, Hooks
from automata.materials import discover, serialize
from automata.materials.exceptions import DiscoveryError


def test_finds_collections(default_example_course):
    # when
    universe = discover(default_example_course.path)

    # then
    assert universe.collections.keys() == {"homeworks", "default"}


def test_finds_publications(default_example_course):
    # when
    universe = discover(default_example_course.path)

    # then
    assert universe.collections["homeworks"].publications.keys() == {
        "01-intro",
        "02-python",
        "03-not_ready",
        "04-normal_publication",
    }


def test_finds_singleton_publications_and_places_them_in_default_collection(
    temporary_course,
):
    # a "singleton" is a publication that does not exist in a collection
    # given
    temporary_course.create_publication(
        "",  # there's no collection
        "textbook",
        """
            metadata:
                name: Textbook

            artifacts:
                textbook.pdf:
                    recipe: touch textbook.pdf
        """,
    )

    # when
    universe = discover(temporary_course.path)

    # then
    assert universe.collections["default"].publications.keys() == {
        "textbook",
    }


def test_reads_publication_metadata(default_example_course):
    # when
    universe = discover(default_example_course.path)

    # then
    assert (
        universe.collections["homeworks"].publications["01-intro"].metadata["name"]
        == "Homework 01"
    )


def test_loads_artifacts(default_example_course):
    # when
    universe = discover(default_example_course.path)

    artifact = (
        universe.collections["homeworks"]
        .publications["01-intro"]
        .artifacts["solution.pdf"]
    )

    # then
    assert artifact.recipe == "touch solution.pdf"


def test_loads_dates_as_dates(default_example_course):
    # when
    universe = discover(default_example_course.path)

    # then
    assert isinstance(
        universe.collections["homeworks"].publications["01-intro"].metadata["due"],
        datetime.datetime,
    )

    assert isinstance(
        universe.collections["homeworks"].publications["01-intro"].metadata["released"],
        datetime.date,
    )


def test_reads_ready(default_example_course):
    # when
    universe = discover(default_example_course.path)

    artifact = (
        universe.collections["homeworks"]
        .publications["03-not_ready"]
        .artifacts["homework.pdf"]
    )

    # then
    assert not artifact.ready


def test_validates_collection_schema(temporary_course):
    # given a collection with a malformed collection.yaml
    temporary_course.create_collection(
        "homeworks",
        """
            foo: bar
            schema: 42
        """,
    )

    # when run on a malformed collection.yaml
    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_validates_publication_schema(temporary_course):
    # given a publication with a malformed publication.yaml
    temporary_course.create_publication(
        "",
        "textbook",
        # missing metadata
        """
            name: hello
            artifacts:
                homework:
                    path: ./build/nothing.pdf
                    recipe: make
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_validates_publication_metadata_schema(temporary_course):
    # given a publication with metadata that doesn't match the schema in the
    # collection.yaml
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                    - solution

                optional_artifacts:
                    - template

                metadata_schema:
                    required_keys:
                        name:
                            type: string
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
            metadata:
                what: ok

            artifacts:
                homework:
                    path: ./build/nothing.pdf
                    recipe: make
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_raises_when_nested_collections_discovered(temporary_course):
    # given a collection "bar" nested in a collection "foo"
    collection_yaml = "publication_schema:\n    required_artifacts: []"
    temporary_course.create_collection("foo", collection_yaml)
    temporary_course.create_collection("foo/bar", collection_yaml)
    outer = temporary_course.path / "foo"
    inner = outer / "bar"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{inner / 'collection.yaml'}: This collection is inside the collection "
        f"{outer}, and collections can't be nested. Move {inner} out of {outer}, "
        "or delete one of the two collection.yaml files."
    )


def test_raises_when_nested_publications_discovered(temporary_course):
    # given a publication "01/extra" nested in a publication "01"
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []"
    )
    temporary_course.create_publication(
        "homeworks", "01", "metadata: {}\nartifacts: {}"
    )
    temporary_course.create_publication(
        "homeworks", "01/extra", "metadata: {}\nartifacts: {}"
    )
    outer = temporary_course.path / "homeworks" / "01"
    inner = outer / "extra"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{inner / 'publication.yaml'}: This publication is inside the publication "
        f"{outer}, and publications can't be nested. Move {inner} out of {outer}, "
        "or delete one of the two publication.yaml files."
    )


def test_raises_when_collection_discovered_inside_publication(temporary_course):
    # given a collection "extra" inside a publication "textbook"
    temporary_course.create_publication("", "textbook", "metadata: {}\nartifacts: {}")
    temporary_course.create_collection(
        "textbook/extra", "publication_schema:\n    required_artifacts: []"
    )
    outer = temporary_course.path / "textbook"
    inner = outer / "extra"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{inner / 'collection.yaml'}: This collection is inside the publication "
        f"{outer}, and a collection can't be inside a publication. Move {inner} "
        f"out of {outer}, or delete {inner / 'collection.yaml'} or "
        f"{outer / 'publication.yaml'}."
    )


def test_raises_when_publication_nested_in_isolated_publication(temporary_course):
    # given a publication nested in a publication that isn't in a collection
    temporary_course.create_publication("", "textbook", "metadata: {}\nartifacts: {}")
    temporary_course.create_publication(
        "", "textbook/appendix", "metadata: {}\nartifacts: {}"
    )

    with raises(DiscoveryError, match="publications can't be nested"):
        discover(temporary_course.path)


def test_nesting_error_leaves_other_collections_discovered(temporary_course):
    # given a healthy collection and one with a publication inside a publication
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: [hw.pdf]"
    )
    temporary_course.create_publication(
        "homeworks", "01", "artifacts:\n    hw.pdf: {recipe: touch hw.pdf}"
    )
    temporary_course.create_collection(
        "lectures",
        "publication_schema:\n"
        "    required_artifacts: []\n"
        "    allow_unspecified_artifacts: true",
    )
    temporary_course.create_publication("lectures", "01", "artifacts: {}")
    temporary_course.create_publication("lectures", "01/extra", "artifacts: {}")

    # when
    errors: list = []
    universe = discover(temporary_course.path, errors=errors)

    # then the collection with the problem is left out, and only it
    assert len(errors) == 1
    assert "publications can't be nested" in str(errors[0])
    assert "homeworks" in universe.collections
    assert "lectures" not in universe.collections


def test_symlink_to_an_ancestor_is_not_walked_again(temporary_course):
    # given
    temporary_course.create_publication("", "notes", "artifacts: {}")
    (temporary_course.path / "data").mkdir()
    (temporary_course.path / "data" / "up").symlink_to("..")

    # when
    universe = discover(temporary_course.path)

    # then
    assert list(universe.collections["default"].publications) == ["notes"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any directory")
def test_unreadable_directory_is_a_discovery_error(temporary_course):
    # given
    temporary_course.create_publication("", "notes", "artifacts: {}")
    locked = temporary_course.path / "locked"
    locked.mkdir()
    locked.chmod(0)

    # when / then
    try:
        with raises(DiscoveryError) as excinfo:
            discover(temporary_course.path)
    finally:
        locked.chmod(0o755)
    assert str(excinfo.value).startswith(f"{locked}: This directory can't be read")


def test_unreadable_directory_is_reported_and_the_rest_discovered(temporary_course):
    # given a directory that can't be listed
    temporary_course.create_publication("", "notes", "artifacts: {}")
    locked = temporary_course.path / "locked"
    locked.mkdir()

    def list_directory(path):
        if path == locked:
            raise PermissionError(13, "Permission denied", str(path))
        return path.iterdir()

    # when
    errors: list = []
    universe = discover(
        temporary_course.path, errors=errors, list_directory=list_directory
    )

    # then
    assert [str(error) for error in errors] == [
        f"{locked}: This directory can't be read (Permission denied)."
    ]
    assert list(universe.collections["default"].publications) == ["notes"]


def test_uses_relative_paths_as_keys(temporary_course):
    # given a collection with publications/collections more than one level deep in the
    # directory hierarchy
    temporary_course.create_collection(
        "foo/bar",
        """
            publication_schema:
                required_artifacts: ["foo"]
        """,
    )

    temporary_course.create_publication(
        "foo/bar",
        "baz/bazinga",
        """
            artifacts:
                foo:
                    path: filename
                    recipe: ok
        """,
    )

    # when
    universe = discover(temporary_course.path)

    # then
    assert "foo/bar" in universe.collections
    assert "baz/bazinga" in universe.collections["foo/bar"].publications


def test_skip_directories(default_example_course):
    # when we don't skip anything
    universe = discover(default_example_course.path)

    # then
    assert "01-intro" in universe.collections["homeworks"].publications

    # when we do skip a directory
    universe = discover(
        default_example_course.path, skip=lambda p: p.name == "01-intro"
    )

    # then
    assert "01-intro" not in universe.collections["homeworks"].publications


def test_skip_with_glob_pattern(default_example_course):
    import fnmatch

    # when we skip publications matching a glob pattern
    universe = discover(
        default_example_course.path,
        skip=lambda p: fnmatch.fnmatch(p.name, "0[12]-*"),
    )

    # then
    pubs = universe.collections["homeworks"].publications
    assert "01-intro" not in pubs
    assert "02-python" not in pubs
    assert "03-not_ready" in pubs
    assert "04-normal_publication" in pubs


def test_key_used_for_path_if_path_not_provided(default_example_course):
    # when
    universe = discover(default_example_course.path)

    artifact = (
        universe.collections["homeworks"]
        .publications["01-intro"]
        .artifacts["homework.pdf"]
    )

    # then
    assert artifact.path == "homework.pdf"


def test_sorts_publications_lexicographically_if_collection_is_ordered(
    default_example_course,
):
    # given the default example, with a few more publications with a gap in their
    # numbering
    BASIC_PUBLICATION_YAML = """
        metadata:
            name: "Late Homework"
            due: 2020-09-10 23:59:00
            released: 2020-09-01
        artifacts:
            homework.pdf:
                recipe: touch homework.pdf
            solution.pdf:
                recipe: touch solution.pdf
    """
    publication_names = ["10-late_homework", "11-later_homework"]
    for publication_name in publication_names:
        default_example_course.create_publication(
            "homeworks",
            publication_name,
            BASIC_PUBLICATION_YAML,
        )

    # when
    universe = discover(default_example_course.path)

    # then
    assert list(universe.collections["homeworks"].publications) == [
        "01-intro",
        "02-python",
        "03-not_ready",
        "04-normal_publication",
        "10-late_homework",
        "11-later_homework",
    ]


def test_with_dates_relating_to_previous(temporary_course):
    # given a collection with dates that are relative to the previous publication
    temporary_course.create_collection(
        "lectures",
        """
            publication_schema:
                required_artifacts: []

                optional_artifacts:
                    - template.zip

                metadata_schema:
                    required_keys:
                      name:
                          type: string
                      date:
                          type: datetime

                is_ordered: true
        """,
    )

    temporary_course.create_publication(
        "lectures",
        "01-intro",
        """
            metadata:
                name: Lecture 01
                date: 2021-01-05 23:00:00

            artifacts:
                template.zip:
                    recipe: touch template.zip
                    release_time: ${this.metadata.date}
        """,
    )

    temporary_course.create_publication(
        "lectures",
        "02-foo",
        """
            metadata:
                name: Lecture 01
                date:
                    __datetime.parse__: >-
                        first tuesday or thursday after
                        ${previous.metadata.date}

            artifacts:
                template.zip:
                    recipe: touch template.zip
                    release_time: ${this.metadata.date}
        """,
    )

    temporary_course.create_publication(
        "lectures",
        "03-bar",
        """
            metadata:
                name: Lecture 01
                date:
                    __datetime.parse__: >-
                        first tuesday or thursday after
                        ${previous.metadata.date}

            artifacts:
                template.zip:
                    recipe: touch template.zip
                    release_time: ${this.metadata.date}
        """,
    )

    temporary_course.create_publication(
        "lectures",
        "04-baz",
        """
            metadata:
                name: Lecture 01
                date: 2021-01-19 23:00:00

            artifacts:
                template.zip:
                    recipe: touch template.zip
                    release_time: ${this.metadata.date}
        """,
    )

    temporary_course.create_publication(
        "lectures",
        "05-conclusion",
        """
            metadata:
                name: Lecture 01
                date:
                    __datetime.parse__: >-
                        first tuesday or thursday after
                        ${previous.metadata.date}

            artifacts:
                template.zip:
                    recipe: touch template.zip
                    release_time: ${this.metadata.date}
        """,
    )

    # when
    universe = discover(temporary_course.path)

    # then
    publications = universe.collections["lectures"].publications

    assert publications["01-intro"].metadata["date"] == datetime.datetime(
        2021, 1, 5, 23, 0
    )
    assert publications["02-foo"].metadata["date"] == datetime.datetime(
        2021, 1, 7, 23, 0
    )
    assert publications["03-bar"].metadata["date"] == datetime.datetime(
        2021, 1, 12, 23, 0
    )
    # suppose lecture 4 had to be moved; it is manually set in the file
    assert publications["04-baz"].metadata["date"] == datetime.datetime(
        2021, 1, 19, 23, 0
    )
    assert publications["05-conclusion"].metadata["date"] == datetime.datetime(
        2021, 1, 21, 23, 0
    )


def test_interpolates_vars_in_publication_file(temporary_course):
    # given
    vars = {
        "course": {
            "name": "my favorite homework",
            "start_date": datetime.date(2020, 1, 1),
        }
    }

    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework.pdf
                    - solution.pdf

                optional_artifacts:
                    - template.zip

                metadata_schema:
                    required_keys:
                        name:
                            type: string
                        due:
                            type: date
                        released:
                            type: date

                is_ordered: true
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
            metadata:
                name: ${ vars.course.name }
                due: ${ vars.course.start_date }
                released: 2020-09-01

            artifacts:
                homework.pdf:
                    recipe: touch homework.pdf
                solution.pdf:
                    recipe: touch solution.pdf
        """,
    )

    # when
    universe = discover(temporary_course.path, vars=vars)

    # then
    assert (
        universe.collections["homeworks"].publications["01-intro"].metadata["name"]
        == "my favorite homework"
    )
    assert universe.collections["homeworks"].publications["01-intro"].metadata[
        "due"
    ] == datetime.date(2020, 1, 1)


def test_interpolates_vars_in_collection_file(temporary_course):
    """Test that vars are interpolated in collection.yaml files during discovery."""
    # given
    vars = {
        "artifacts": {
            "primary": "homework.pdf",
            "secondary": "solution.pdf",
        }
    }

    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - ${vars.artifacts.primary}
                    - ${vars.artifacts.secondary}
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
            metadata: {}
            artifacts:
                homework.pdf:
                    recipe: touch homework.pdf
                solution.pdf:
                    recipe: touch solution.pdf
        """,
    )

    # when
    universe = discover(temporary_course.path, vars=vars)

    # then
    assert universe.collections["homeworks"].publication_schema.required_artifacts == [
        "homework.pdf",
        "solution.pdf",
    ]


def test_interpolates_vars_in_collection_metadata_schema(temporary_course):
    """Test that vars can be used in collection metadata_schema."""
    # given
    vars = {"field_type": "string"}

    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework.pdf

                metadata_schema:
                    required_keys:
                        name:
                            type: ${vars.field_type}
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01-intro",
        """
            metadata:
                name: Homework 01
            artifacts:
                homework.pdf:
                    recipe: touch homework.pdf
        """,
    )

    # when
    universe = discover(temporary_course.path, vars=vars)

    # then
    schema = universe.collections["homeworks"].publication_schema.metadata_schema
    assert schema["required_keys"]["name"]["type"] == "string"


def test_skip_directories_invokes_hook(default_example_course):
    """Test that the on_discover_skip hook is invoked when directories are skipped."""
    # given
    skipped_args = []
    hooks = Hooks()

    @hooks.on_discover_skip.register()
    def track_skipped(args: DiscoverHookArgs) -> None:
        skipped_args.append(args)

    # when
    discover(
        default_example_course.path,
        skip=lambda p: p.name == "01-intro",
        hooks=hooks,
    )

    # then
    assert len(skipped_args) == 1
    assert skipped_args[0].path.name == "01-intro"
    assert skipped_args[0].key is None


def test_discover_invokes_on_discover_collection_hook(default_example_course):
    """Test that on_discover_collection hook is invoked for each collection."""
    # given
    collection_paths = []
    hooks = Hooks()

    @hooks.on_discover_collection.register()
    def track_collections(args: DiscoverHookArgs) -> None:
        collection_paths.append(args.path)

    # when
    discover(default_example_course.path, hooks=hooks)

    # then
    assert len(collection_paths) == 1
    assert collection_paths[0].name == "collection.yaml"


def test_discover_passes_collection_key_to_on_discover_collection_hook(
    default_example_course,
):
    # given
    keys = []
    hooks = Hooks()

    @hooks.on_discover_collection.register()
    def track_collections(args: DiscoverHookArgs) -> None:
        keys.append(args.key)

    # when
    discover(default_example_course.path, hooks=hooks)

    # then
    assert keys == ["homeworks"]


def test_discover_invokes_on_discover_publication_hook(default_example_course):
    """Test that on_discover_publication hook is invoked for each publication."""
    # given
    publication_args = []
    hooks = Hooks()

    @hooks.on_discover_publication.register()
    def track_publications(args: DiscoverHookArgs) -> None:
        publication_args.append(args)

    # when
    discover(default_example_course.path, hooks=hooks)

    # then
    expected_keys = {"01-intro", "02-python", "03-not_ready", "04-normal_publication"}
    assert {a.key for a in publication_args} == expected_keys
    assert all(a.path.name == "publication.yaml" for a in publication_args)


def test_on_discover_collection_shell_script_receives_json(
    default_example_course, tmp_path
):
    """Test that shell script on on_discover_collection receives JSON payload."""
    # given
    output_file = tmp_path / "output.json"
    hooks = Hooks()
    hooks.on_discover_collection.register_shell_script(f"cat > {output_file}")

    # when
    discover(default_example_course.path, hooks=hooks)

    # then
    import json

    content = json.loads(output_file.read_text())
    assert "path" in content
    assert content["path"].endswith("collection.yaml")


def test_on_discover_publication_shell_script_receives_json(
    default_example_course, tmp_path
):
    """Test that shell script on on_discover_publication receives JSON payload."""
    # given
    output_file = tmp_path / "output.jsonl"
    hooks = Hooks()
    hooks.on_discover_publication.register_shell_script(
        f"cat >> {output_file} && echo >> {output_file}"
    )

    # when
    discover(default_example_course.path, hooks=hooks)

    # then
    import json

    expected_keys = {"01-intro", "02-python", "03-not_ready", "04-normal_publication"}
    lines = output_file.read_text().strip().split("\n")
    assert len(lines) == len(expected_keys)
    keys = set()
    for line in lines:
        content = json.loads(line)
        assert content["path"].endswith("publication.yaml")
        keys.add(content["key"])
    assert keys == expected_keys


def test_on_discover_skip_shell_script_receives_json(default_example_course, tmp_path):
    """Test that shell script on on_discover_skip receives JSON payload."""
    # given
    output_file = tmp_path / "output.json"
    hooks = Hooks()
    hooks.on_discover_skip.register_shell_script(f"cat > {output_file}")

    # when
    discover(
        default_example_course.path,
        skip=lambda p: p.name == "01-intro",
        hooks=hooks,
    )

    # then
    import json

    content = json.loads(output_file.read_text())
    assert "path" in content
    assert "01-intro" in content["path"]


# YAML errors
# --------------------------------------------------------------------------------------


def test_discover_reports_a_yaml_syntax_error_with_file_and_line(temporary_course):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []\n"
    )
    temporary_course.create_publication(
        "homeworks", "01", "metadata:\n  due: [2026-01-01\nartifacts: {}\n"
    )

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    message = str(excinfo.value)
    assert "publication.yaml" in message
    assert "line 2" in message
    assert "<unicode string>" not in message


@pytest.mark.parametrize("contents", ["", "- 1\n- 2"])
def test_discover_reports_a_collection_yaml_that_is_not_a_mapping(
    temporary_course, contents
):
    temporary_course.create_collection("homeworks", contents)

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    message = str(excinfo.value)
    assert "collection.yaml" in message
    assert "must be a mapping" in message


def test_publication_errors_name_the_file_and_the_keypath_as_written(
    temporary_course,
):
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: [homework.txt]
            metadata_schema:
                required_keys:
                    number: {type: integer}
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        """
        metadata: {number: one}
        artifacts:
            homework.txt: {missing_ok: true}
        """,
    )
    pub_file = temporary_course.path / "homeworks" / "01" / "publication.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{pub_file}:1: metadata.number: Cannot convert to integer: 'one'."
    )


def test_artifact_names_with_dots_are_quoted_in_keypaths(temporary_course):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: [homework.txt]"
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        """
        metadata: {}
        artifacts:
            homework.txt: {ready: perhaps}
        """,
    )
    pub_file = temporary_course.path / "homeworks" / "01" / "publication.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value).startswith(
        f'{pub_file}:3: artifacts."homework.txt".ready: '
    )


@pytest.mark.parametrize(
    "collection_yaml, expected",
    [
        (
            "publication_schema:\n    required_artifacts: []\n    is_orderd: true",
            ":3: publication_schema.is_orderd: Dictionary contains unexpected extra "
            'key "is_orderd".',
        ),
        (
            "publication_schema:\n    required_artifacts: []\n"
            "    metadata_schema:\n        required_keys:\n"
            "            number: {type: 5}",
            ":5: publication_schema.metadata_schema.required_keys.number.type: ",
        ),
    ],
)
def test_collection_errors_name_the_file_and_the_keypath_as_written(
    temporary_course, collection_yaml, expected
):
    temporary_course.create_collection("homeworks", collection_yaml)
    collection_file = temporary_course.path / "homeworks" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value).startswith(f"{collection_file}{expected}")


def test_publications_written_in_collection_yaml_are_an_unknown_key(
    temporary_course,
):
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: []
        publications:
            hw01:
                artifacts: {}
        """,
    )
    collection_file = temporary_course.path / "homeworks" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{collection_file}:3: publications: Dictionary contains unexpected extra "
        'key "publications".'
    )


@pytest.mark.parametrize(
    "title, expected",
    [
        (
            "${ pub.metadata.number }",
            "'pub' is undefined. Names available here: this, vars, course.",
        ),
        ("${ thsi.metadata.number }", "'thsi' is undefined. Did you mean \"this\"?"),
    ],
)
def test_undefined_names_in_publication_yaml_are_explained(
    temporary_course, title, expected
):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []"
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        f"""
        metadata:
            title: "{title}"
        artifacts: {{}}
        """,
    )
    pub_file = temporary_course.path / "homeworks" / "01" / "publication.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == f"{pub_file}:2: metadata.title: {expected}"


# date phrases
# --------------------------------------------------------------------------------------


def test_discover_reads_plain_date_phrases(temporary_course):
    """Date phrases work without __datetime.parse__ in typed date fields."""
    import datetime

    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework.pdf
                metadata_schema:
                    required_keys:
                        due:
                            type: datetime
                        released:
                            type: datetime
                is_ordered: true
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata:
                due: 2026-10-06 at 23:59:00
                released: 7 days before ${this.metadata.due} at 00:00:00
            artifacts:
                homework.pdf:
                    release_time: ${this.metadata.released}
                    missing_ok: true
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "02",
        """
            metadata:
                due: 7 days after ${previous.metadata.due}
                released: 1 day after ${previous.metadata.due} at 00:00:00
            artifacts:
                homework.pdf:
                    release_time: 1 day after ${this.metadata.released}
                    missing_ok: true
        """,
    )

    pubs = discover(temporary_course.path).collections["homeworks"].publications

    assert pubs["01"].metadata["due"] == datetime.datetime(2026, 10, 6, 23, 59)
    assert pubs["01"].metadata["released"] == datetime.datetime(2026, 9, 29, 0, 0)
    assert pubs["01"].artifacts["homework.pdf"].release_time == datetime.datetime(
        2026, 9, 29, 0, 0
    )
    assert pubs["02"].metadata["due"] == datetime.datetime(2026, 10, 13, 23, 59)
    assert pubs["02"].artifacts["homework.pdf"].release_time == datetime.datetime(
        2026, 10, 8, 0, 0
    )


# collection schema parsing
# --------------------------------------------------------------------------------------

PERMISSIVE_COLLECTION = """
    publication_schema:
        required_artifacts: []
        allow_unspecified_artifacts: true
"""


def test_collection_schema_parsed_correctly(temporary_course):
    """Test that a valid collection.yaml is parsed with all schema fields."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                    - solution

                optional_artifacts:
                    - template

                metadata_schema:
                    required_keys:
                        name:
                            type: string
                        due:
                            type: date
        """,
    )

    universe = discover(temporary_course.path)
    schema = universe.collections["homeworks"].publication_schema

    assert schema.required_artifacts == ["homework", "solution"]
    assert schema.optional_artifacts == ["template"]
    assert isinstance(schema.metadata_schema, dict)
    assert schema.metadata_schema["required_keys"]["name"]["type"] == "string"


def test_collection_requires_required_artifacts_key(temporary_course):
    """Test that omitting required_artifacts from schema raises an error."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                optional_artifacts:
                    - template
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_collection_optional_artifacts_defaults_to_empty(temporary_course):
    """Test that omitting optional_artifacts defaults to an empty list."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - foo
        """,
    )

    universe = discover(temporary_course.path)
    schema = universe.collections["homeworks"].publication_schema

    assert schema.optional_artifacts == []


def test_collection_metadata_schema_defaults_to_none(temporary_course):
    """Test that omitting metadata_schema defaults to None."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - foo
        """,
    )

    universe = discover(temporary_course.path)
    schema = universe.collections["homeworks"].publication_schema

    assert schema.metadata_schema is None


def test_collection_raises_on_invalid_metadata_schema(temporary_course):
    """Test that an invalid metadata_schema structure raises an error."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - foo

                metadata_schema:
                    foo: 1
                    bar: 2
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_collection_vars_in_multiple_fields(temporary_course):
    """Test that ${vars} can be used across multiple collection fields."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - ${vars.primary}

                optional_artifacts:
                    - ${vars.secondary}
        """,
    )

    universe = discover(
        temporary_course.path,
        vars={"primary": "homework.pdf", "secondary": "solution.pdf"},
    )
    schema = universe.collections["homeworks"].publication_schema

    assert schema.required_artifacts == ["homework.pdf"]
    assert schema.optional_artifacts == ["solution.pdf"]


def test_collection_missing_vars_raises_error(temporary_course):
    """Test that referencing missing vars in a collection raises an error."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - ${vars.nonexistent}
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path, vars={})


def test_collection_this_is_not_defined(temporary_course):
    """Test that ${this} is not available at the collection level."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - ${this.publication_schema.optional_artifacts.0}
                optional_artifacts:
                    - homework
        """,
    )

    with raises(DiscoveryError, match="this"):
        discover(temporary_course.path)


# publication schema enforcement
# --------------------------------------------------------------------------------------


def test_raises_if_required_artifact_missing(temporary_course):
    """Test that a publication missing a required artifact raises an error."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                    - solution
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata: {}
            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_raises_if_extra_artifact_without_allow_unspecified(temporary_course):
    """Test that an unspecified artifact raises when allow_unspecified is false."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata: {}
            artifacts:
                homework:
                    path: ./homework.pdf
                extra:
                    path: ./extra.pdf
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


def test_allows_extra_artifact_with_allow_unspecified(temporary_course):
    """Test that allow_unspecified_artifacts permits unlisted artifacts."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                allow_unspecified_artifacts: true
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata: {}
            artifacts:
                homework:
                    path: ./homework.pdf
                extra:
                    path: ./extra.pdf
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["homeworks"].publications["01"]

    assert "extra" in pub.artifacts


# release time handling
# --------------------------------------------------------------------------------------


def test_release_time_via_this_reference(temporary_course):
    """Test release_time: ${this.metadata.due} resolves correctly."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                due: 2020-09-04 23:59:00

            artifacts:
                homework:
                    path: ./homework.pdf
                solution:
                    path: ./solution.pdf
                    release_time: ${this.metadata.due}
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]

    assert pub.artifacts["solution"].release_time == pub.metadata["due"]


def test_release_time_relative_after(temporary_course):
    """Test __datetime.parse__ with 'N days after' for release_time."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                due: 2020-09-04 23:59:00

            artifacts:
                solution:
                    path: ./solution.pdf
                    release_time:
                        __datetime.parse__: "1 day after ${this.metadata.due}"
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]
    expected = pub.metadata["due"] + datetime.timedelta(days=1)

    assert pub.artifacts["solution"].release_time == expected


def test_release_time_relative_before(temporary_course):
    """Test __datetime.parse__ with 'N days before' for release_time."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                due: 2020-09-04 23:59:00

            artifacts:
                homework:
                    path: ./homework.pdf
                    release_time:
                        __datetime.parse__: "3 days before ${this.metadata.due}"
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]
    expected = pub.metadata["due"] - datetime.timedelta(days=3)

    assert pub.artifacts["homework"].release_time == expected


def test_release_time_absolute(temporary_course):
    """Test a literal datetime for release_time."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata: {}

            artifacts:
                solution:
                    path: ./solution.pdf
                    release_time: 2020-01-02 23:59:00
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]

    assert pub.artifacts["solution"].release_time == datetime.datetime(
        2020, 1, 2, 23, 59, 0
    )


# relative metadata dates
# --------------------------------------------------------------------------------------


def test_relative_dates_in_metadata(temporary_course):
    """Test __datetime.parse__ used in publication metadata fields."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                metadata_schema:
                    required_keys:
                        name:
                            type: string
                        due:
                            type: datetime
                        released:
                            type: datetime
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata:
                name: Homework 01
                due: 2020-09-10 23:59:00
                released:
                    __datetime.parse__: "7 days before ${this.metadata.due}"

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["homeworks"].publications["01"]

    assert pub.metadata["released"] == datetime.datetime(2020, 9, 3, 23, 59, 0)


def test_relative_dates_in_metadata_without_offset(temporary_course):
    """Test ${this.metadata.field} reference in metadata (no offset)."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                metadata_schema:
                    required_keys:
                        name:
                            type: string
                        due:
                            type: date
                        released:
                            type: date
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata:
                name: Homework 01
                due: 2020-09-10
                released: ${ this.metadata.due }

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["homeworks"].publications["01"]

    assert pub.metadata["released"] == datetime.date(2020, 9, 10)


def test_invalid_relative_date_string_raises(temporary_course):
    """Test that a bare invalid date string fails schema validation."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework
                metadata_schema:
                    required_keys:
                        name:
                            type: string
                        due:
                            type: date
                        released:
                            type: date
        """,
    )

    temporary_course.create_publication(
        "homeworks",
        "01",
        """
            metadata:
                name: Homework 01
                due: 2020-12-01
                released: 7 days before duedate

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path)


# publication vars edge cases
# --------------------------------------------------------------------------------------


def test_publication_vars_combined_with_this(temporary_course):
    """Test that ${vars} and ${this} work together in a publication."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: ${vars.prefix} Assignment
                full_name: ${this.metadata.name} - Advanced

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    universe = discover(temporary_course.path, vars={"prefix": "CS101"})
    pub = universe.collections["hw"].publications["01"]

    assert pub.metadata["name"] == "CS101 Assignment"
    assert pub.metadata["full_name"] == "CS101 Assignment - Advanced"


def test_publication_missing_vars_raises_error(temporary_course):
    """Test that referencing missing vars in a publication raises an error."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: ${vars.nonexistent}

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    with raises(DiscoveryError):
        discover(temporary_course.path, vars={})


def test_previous_publication_combined_with_vars(temporary_course):
    """Test that ${vars} and ${previous} can be used together."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true
                is_ordered: true
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: CS101 - Homework 01

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    temporary_course.create_publication(
        "hw",
        "02",
        """
            metadata:
                name: ${vars.course_code} - Homework 02
                follows: ${previous.metadata.name}

            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    universe = discover(temporary_course.path, vars={"course_code": "CS101"})
    pub = universe.collections["hw"].publications["02"]

    assert pub.metadata["name"] == "CS101 - Homework 02"
    assert pub.metadata["follows"] == "CS101 - Homework 01"


# error message quality
# --------------------------------------------------------------------------------------


def test_collection_error_includes_file_path(temporary_course):
    """Test that collection errors include the file path."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - ${vars.undefined}
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path, vars={})

    assert "collection.yaml" in str(exc_info.value)


def test_collection_error_includes_keypath(temporary_course):
    """Test that collection resolution errors indicate which key failed."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts:
                    - homework.pdf
                metadata_schema:
                    required_keys:
                        name:
                            type: ${vars.missing_type}
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path, vars={})

    error_message = str(exc_info.value)
    assert (
        "metadata_schema" in error_message
        or "required_keys" in error_message
        or "type" in error_message
    )


def test_collection_error_for_schema_violation(temporary_course):
    """Test that collection schema violations describe the problem."""
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts: "not a list"
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path)

    error_message = str(exc_info.value)
    assert "collection.yaml" in error_message
    assert "required_artifacts" in error_message or "list" in error_message


def test_publication_error_includes_file_path(temporary_course):
    """Test that publication errors include the file path."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: ${vars.undefined_variable}
            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path, vars={})

    assert "publication.yaml" in str(exc_info.value)


def test_publication_error_includes_keypath(temporary_course):
    """Test that publication resolution errors indicate which key failed."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: Test
                nested:
                    deep:
                        value: ${vars.missing}
            artifacts:
                homework:
                    path: ./homework.pdf
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path, vars={})

    error_message = str(exc_info.value)
    assert (
        "metadata" in error_message
        or "nested" in error_message
        or "deep" in error_message
    )


def test_publication_error_for_missing_artifacts_key(temporary_course):
    """Test that a missing artifacts key produces a clear error."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: Test
        """,
    )

    with raises(DiscoveryError) as exc_info:
        discover(temporary_course.path)

    error_message = str(exc_info.value)
    assert "publication.yaml" in error_message
    assert "artifacts" in error_message


def test_templates_simple_metadata_value(temporary_course):
    """Test that a publication can use !use to reference a collection template."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true

            templates:
                title: !template "Homework ${this.metadata.number}"
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                number: 1
                title: !use templates.title

            artifacts: {}
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]
    assert pub.metadata["title"] == "Homework 1"


def test_templates_with_previous_reference(temporary_course):
    """Test that collection templates can reference ${previous}."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true
                is_ordered: true
                metadata_schema:
                    required_keys:
                        number:
                            type: integer

            templates:
                number: !template ${previous.metadata.number + 1}
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                number: 1

            artifacts: {}
        """,
    )

    temporary_course.create_publication(
        "hw",
        "02",
        """
            metadata:
                number: !use templates.number

            artifacts: {}
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["02"]
    assert pub.metadata["number"] == 2


def test_templates_with_artifact_overrides(temporary_course):
    """Test that !use with overrides deep-merges onto the collection template."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true

            templates:
                artifacts: !template
                    homework.pdf:
                        recipe: make homework
                        ready: false
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata: {}

            artifacts: !use
                template: templates.artifacts
                overrides:
                    homework.pdf:
                        ready: true
        """,
    )

    universe = discover(temporary_course.path)
    artifact = universe.collections["hw"].publications["01"].artifacts["homework.pdf"]
    assert artifact.recipe == "make homework"
    assert artifact.ready is True


def test_templates_not_specified_in_collection(temporary_course):
    """Test that collections without templates work as before."""
    temporary_course.create_collection("hw", PERMISSIVE_COLLECTION)

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                name: Test

            artifacts:
                homework:
                    recipe: make homework
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]
    assert pub.metadata["name"] == "Test"


def test_templates_publication_ignores_templates(temporary_course):
    """Test that publications can ignore templates entirely."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true

            templates:
                title: !template "Default Title"
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                title: Custom Title

            artifacts: {}
        """,
    )

    universe = discover(temporary_course.path)
    pub = universe.collections["hw"].publications["01"]
    assert pub.metadata["title"] == "Custom Title"


def test_templates_combined_with_vars(temporary_course):
    """Test that collection templates can reference ${vars}."""
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []
                allow_unspecified_artifacts: true

            templates:
                title: !template "${vars.course} - Homework ${this.metadata.number}"
        """,
    )

    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                number: 1
                title: !use templates.title

            artifacts: {}
        """,
    )

    universe = discover(temporary_course.path, vars={"course": "CS101"})
    pub = universe.collections["hw"].publications["01"]
    assert pub.metadata["title"] == "CS101 - Homework 1"


def test_a_template_without_the_template_tag_is_an_error(temporary_course):
    # templates are only copied by !use, so each one must be written as a template
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                title: Homework
        """,
    )
    collection_file = temporary_course.path / "hw" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert excinfo.value.keypath == ("templates", "title")
    assert str(excinfo.value) == (
        f"{collection_file}:5: templates.title: This value is a template: it is "
        "copied wherever a publication says !use. Write it as\n"
        '    title: !template "Homework"'
    )


def test_a_template_tag_inside_a_template_is_an_error(temporary_course):
    # the enclosing template already defers everything in it
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                artifacts: !template
                    homework.pdf:
                        recipe: !template make homework
        """,
    )
    collection_file = temporary_course.path / "hw" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    message = str(excinfo.value)
    assert message.startswith(
        f'{collection_file}:7: templates.artifacts."homework.pdf".recipe: '
    )
    assert '"templates.artifacts"' in message


def test_a_template_tag_in_a_list_inside_a_template_is_an_error(temporary_course):
    # a collection's templates are copied into publication.yaml, which can't take
    # a template, so templates inside them aren't allowed, at any depth
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                steps: !template
                    - make
                    - !template make clean
        """,
    )
    collection_file = temporary_course.path / "hw" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{collection_file}:7: templates.steps.1: This !template is inside the "
        'template at "templates.steps" (line 5), which is already filled in later '
        "as a whole. Remove this !template."
    )


def test_a_template_can_be_a_mapping_with_keys_named_course_and_this(
    temporary_course,
):
    # templates have no parameters, so no key is mistaken for one
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                info: !template
                    course: "${ vars.name }"
                    this: "Homework ${ this.metadata.number }"
        """,
    )
    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                number: 1
                info: !use templates.info
            artifacts: {}
        """,
    )

    universe = discover(temporary_course.path, vars={"name": "DSC 40B"})

    assert universe.collections["hw"].publications["01"].metadata["info"] == {
        "course": "DSC 40B",
        "this": "Homework 1",
    }


def test_a_universe_with_templates_can_be_deep_copied(temporary_course):
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                title: !template "Homework ${this.metadata.number}"
        """,
    )
    temporary_course.create_publication(
        "hw",
        "01",
        """
            metadata:
                number: 1
                title: !use templates.title
            artifacts: {}
        """,
    )
    universe = discover(temporary_course.path)

    copied = copy.deepcopy(universe)

    assert copied == universe
    assert copied.collections["hw"].templates is not None


def test_templates_are_not_serialized(temporary_course):
    # they are only used while the materials are discovered
    temporary_course.create_collection(
        "hw",
        """
            publication_schema:
                required_artifacts: []

            templates:
                title: !template "Homework ${this.metadata.number}"
        """,
    )
    universe = discover(temporary_course.path)

    serialized = json.loads(serialize(universe))

    assert "templates" not in serialized["collections"]["hw"]


# the default collection ===============================================================


def test_a_collection_directory_named_default_is_an_error(temporary_course):
    # it would replace the collection of publications not in any collection
    temporary_course.create_collection(
        "default", "publication_schema:\n    required_artifacts: []"
    )
    collection_file = temporary_course.path / "default" / "collection.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f'{collection_file}: The collection name "default" is reserved for '
        "publications that aren't in a collection. Rename the directory."
    )


def test_a_collection_directory_named_default_in_another_case_is_an_error(
    temporary_course,
):
    # on a case-insensitive filesystem (macOS), it would be exported onto the
    # default collection
    temporary_course.create_collection(
        "Default", "publication_schema:\n    required_artifacts: []"
    )

    with raises(DiscoveryError, match='"default" is reserved'):
        discover(temporary_course.path)


# artifact keys ========================================================================


@pytest.mark.parametrize(
    "key", ["/tmp/victim", "../../x", "a/../../x", "./hw.pdf", "a//b", "..\\x"]
)
def test_an_artifact_key_outside_the_publication_is_an_error(temporary_course, key):
    # an artifact is exported to its key, which must stay inside the publication
    temporary_course.create_publication(
        "", "notes", f"artifacts:\n    {json.dumps(key)}: {{}}"
    )

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert f"The artifact key {key!r} isn't a relative path" in str(excinfo.value)
    assert excinfo.value.keypath == ("artifacts", key)


@pytest.mark.parametrize("key", ["hw.pdf", "data/hw.csv", "problems/", "a..b"])
def test_a_relative_artifact_key_is_accepted(temporary_course, key):
    temporary_course.create_publication(
        "", "notes", f"artifacts:\n    {json.dumps(key)}: {{}}"
    )

    universe = discover(temporary_course.path)

    assert list(universe.collections["default"].publications["notes"].artifacts) == [
        key
    ]


# previous =============================================================================


def test_raw_value_in_previous_publication_is_not_interpolated_again(
    temporary_course,
):
    # given an ordered collection whose first publication keeps ${OUT} literal
    temporary_course.create_collection(
        "labs",
        "publication_schema:\n"
        "    required_artifacts: [lab.pdf]\n"
        "    is_ordered: true\n"
        "    metadata_schema:\n"
        "        optional_keys:\n"
        "            due: {type: date}\n"
        "            recipe: {type: string}",
    )
    temporary_course.create_publication(
        "labs",
        "01",
        "metadata: {due: 2026-01-05}\n"
        'artifacts:\n    lab.pdf:\n        recipe: !raw "OUT=lab.pdf; make ${OUT}"',
    )
    temporary_course.create_publication(
        "labs",
        "02",
        "metadata:\n"
        "    due: 7 days after ${previous.metadata.due}\n"
        "    recipe: ${previous.artifacts['lab.pdf'].recipe}\n"
        "artifacts:\n    lab.pdf:\n        recipe: make lab.pdf",
    )

    # when
    universe = discover(temporary_course.path)

    # then
    publications = universe.collections["labs"].publications
    assert publications["01"].artifacts["lab.pdf"].recipe == "OUT=lab.pdf; make ${OUT}"
    assert publications["02"].artifacts["lab.pdf"].recipe == "make lab.pdf"
    # and the previous publication's values keep their types and aren't
    # interpolated when referred to
    assert publications["02"].metadata == {
        "due": datetime.date(2026, 1, 12),
        "recipe": "OUT=lab.pdf; make ${OUT}",
    }


# find_parent_collection ===============================================================


def test_find_parent_collection_with_a_relative_path(tmp_path, monkeypatch):
    from automata.materials import find_parent_collection

    # given
    (tmp_path / "collection.yaml").write_text("publication_schema: {}\n")
    (tmp_path / "hw01").mkdir()
    monkeypatch.chdir(tmp_path)

    # when / then
    assert find_parent_collection(pathlib.Path("hw01")) == tmp_path.resolve()


def test_the_documented_templates_example_works(temporary_course):
    # the example in doc/source/guide/materials.rst
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: [homework.pdf]

        templates:
            title: !template "Homework ${ this.metadata.number }"
            recipe: !template "latexmk -pdf hw${ this.metadata.number }.tex"
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "03",
        """
        metadata:
            number: 3
            title: !use templates.title
        artifacts:
            homework.pdf:
                recipe: !use templates.recipe
        """,
    )

    publication = (
        discover(temporary_course.path).collections["homeworks"].publications["03"]
    )

    assert publication.metadata["title"] == "Homework 3"
    assert publication.artifacts["homework.pdf"].recipe == "latexmk -pdf hw3.tex"


def test_interpolating_a_template_is_an_error(temporary_course):
    # a template must be used with !use; interpolated, it would insert garbage
    # into the recipe, which the shell would run
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: [homework.pdf]

        templates:
            recipe: !template "latexmk -pdf hw${ this.metadata.number }.tex"
        """,
    )
    temporary_course.create_publication(
        "homeworks",
        "03",
        """
        metadata:
            number: 3
        artifacts:
            homework.pdf:
                recipe: "${ templates.recipe }"
        """,
    )
    pub_file = temporary_course.path / "homeworks" / "03" / "publication.yaml"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f'{pub_file}:5: artifacts."homework.pdf".recipe: "templates.recipe" is a '
        "template, which can't be inserted into a string. Use it with __use__ "
        "instead."
    )


# the order of what is discovered ======================================================


def _three_collections(temporary_course):
    """Collections zeta, alpha and mid (each with publications b and a), and a
    publication outside any collection."""
    for name in ["zeta", "alpha", "mid"]:
        temporary_course.create_collection(
            name, "publication_schema:\n  required_artifacts: []\n"
        )
        for publication in ["b", "a"]:
            temporary_course.create_publication(
                name, publication, "metadata: {}\nartifacts: {}\n"
            )
    temporary_course.create_publication("", "textbook", "artifacts: {}\n")


@pytest.mark.parametrize(
    "list_directory",
    [
        lambda path: sorted(path.iterdir()),
        lambda path: sorted(path.iterdir(), reverse=True),
    ],
    ids=["in order", "reversed"],
)
def test_discovery_does_not_depend_on_the_order_directories_are_listed_in(
    temporary_course, list_directory
):
    # e.g. APFS (macOS) and ext4 (Linux) list a directory in different orders
    from automata.materials import serialize

    _three_collections(temporary_course)

    universe = discover(temporary_course.path, list_directory=list_directory)

    # the default collection, then the others by name; publications by name
    assert list(universe.collections) == ["default", "alpha", "mid", "zeta"]
    assert list(universe.collections["zeta"].publications) == ["a", "b"]
    assert serialize(universe) == serialize(discover(temporary_course.path))


def test_missing_metadata_with_schema_defaults_to_empty_dict(temporary_course):
    # given a collection whose metadata schema has only optional keys, one with
    # a default, and a publication without a metadata key
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts: []
                metadata_schema:
                    optional_keys:
                        name:
                            type: string
                            default: untitled
        """,
    )
    temporary_course.create_publication("homeworks", "01-intro", "artifacts: {}")

    universe = discover(temporary_course.path)

    publication = universe.collections["homeworks"].publications["01-intro"]
    assert publication.metadata == {"name": "untitled"}


def test_missing_metadata_with_required_schema_key_is_discovery_error(
    temporary_course,
):
    # given a collection whose metadata schema has a required key, and a
    # publication without a metadata key
    temporary_course.create_collection(
        "homeworks",
        """
            publication_schema:
                required_artifacts: []
                metadata_schema:
                    required_keys:
                        name:
                            type: string
        """,
    )
    temporary_course.create_publication("homeworks", "01-intro", "artifacts: {}")

    with raises(DiscoveryError, match="name"):
        discover(temporary_course.path)


# !include in collection.yaml and publication.yaml ====================================


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).strip() + "\n")


def test_collection_yaml_can_include_a_file(temporary_course):
    # given a collection whose schema is in a file next to collection.yaml
    _write(
        temporary_course.path / "homeworks" / "schema.yaml",
        """
        required_artifacts: []
        metadata_schema:
            required_keys:
                number: {type: integer}
        """,
    )
    temporary_course.create_collection(
        "homeworks", 'publication_schema: !include "schema.yaml"'
    )
    temporary_course.create_publication(
        "homeworks", "01", "metadata: {number: 1}\nartifacts: {}"
    )

    universe = discover(temporary_course.path)

    schema = universe.collections["homeworks"].publication_schema
    assert schema.metadata_schema == {"required_keys": {"number": {"type": "integer"}}}


def test_publication_yaml_can_include_a_file_relative_to_it(temporary_course):
    # given a publication whose metadata is in a file in its directory, which
    # includes another relative to itself
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []"
    )
    temporary_course.create_publication(
        "homeworks", "01", 'metadata: !include "meta/metadata.yaml"\nartifacts: {}'
    )
    publication = temporary_course.path / "homeworks" / "01"
    _write(publication / "meta" / "metadata.yaml", 'name: !include "name.yaml"')
    _write(publication / "meta" / "name.yaml", "Homework 1")

    universe = discover(temporary_course.path)

    metadata = universe.collections["homeworks"].publications["01"].metadata
    assert metadata == {"name": "Homework 1"}


def test_an_include_in_a_collection_template_is_relative_to_collection_yaml(
    temporary_course,
):
    # given a template, in collection.yaml, that includes a file next to it
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: []
        templates:
            metadata: !template
                name: "Homework ${ this.metadata.number }"
                policy: !include "policy.yaml"
        """,
    )
    _write(temporary_course.path / "homeworks" / "policy.yaml", "late: no late work")
    temporary_course.create_publication(
        "homeworks",
        "01",
        """
        metadata: !use
            template: templates.metadata
            overrides: {number: 1}
        artifacts: {}
        """,
    )

    universe = discover(temporary_course.path)

    metadata = universe.collections["homeworks"].publications["01"].metadata
    assert metadata == {
        "name": "Homework 1",
        "number": 1,
        "policy": {"late": "no late work"},
    }


def test_an_include_cycle_in_publication_yaml_is_an_error_naming_the_files(
    temporary_course,
):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []"
    )
    temporary_course.create_publication(
        "homeworks", "01", 'metadata: !include "a.yaml"\nartifacts: {}'
    )
    publication = temporary_course.path / "homeworks" / "01"
    _write(publication / "a.yaml", 'name: !include "publication.yaml"')

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    message = str(excinfo.value)
    assert "The includes never end" in message
    assert str(publication / "publication.yaml") in message
    assert str(publication / "a.yaml") in message


def test_an_error_in_a_file_publication_yaml_includes_names_that_file_and_line(
    temporary_course,
):
    temporary_course.create_collection(
        "homeworks",
        """
        publication_schema:
            required_artifacts: []
            metadata_schema:
                required_keys:
                    name: {type: string}
                    number: {type: integer}
        """,
    )
    temporary_course.create_publication(
        "homeworks", "01", 'metadata: !include "metadata.yaml"\nartifacts: {}'
    )
    included = temporary_course.path / "homeworks" / "01" / "metadata.yaml"
    _write(included, "name: Homework 1\nnumber: one")

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value) == (
        f"{included}:2: metadata.number: Cannot convert to integer: 'one'."
    )


def test_an_error_in_a_file_collection_yaml_includes_names_that_file_and_line(
    temporary_course,
):
    temporary_course.create_collection(
        "homeworks", 'publication_schema: !include "schema.yaml"'
    )
    included = temporary_course.path / "homeworks" / "schema.yaml"
    _write(included, "required_artifacts: []\nis_orderd: true")

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value).startswith(
        f"{included}:2: publication_schema.is_orderd: "
    )


def test_a_missing_included_file_is_an_error_at_the_include(temporary_course):
    temporary_course.create_collection(
        "homeworks", "publication_schema:\n    required_artifacts: []"
    )
    temporary_course.create_publication(
        "homeworks", "01", 'artifacts: {}\nmetadata: !include "nope.yaml"'
    )
    publication = temporary_course.path / "homeworks" / "01"

    with raises(DiscoveryError) as excinfo:
        discover(temporary_course.path)

    assert str(excinfo.value).startswith(f"{publication / 'publication.yaml'}:2: ")
    assert f'"{publication / "nope.yaml"}" not found' in str(excinfo.value)
