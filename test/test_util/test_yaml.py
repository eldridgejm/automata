import datetime
from pathlib import Path
from textwrap import dedent

from automata.util.yaml import Located, parse_yaml, parse_yaml_with_source_map, value_at


def test_parse_yaml_converts_tags_to_function_dicts() -> None:
    yaml_content = dedent(
        """
        value: !double 2
        items: !join [a, b]
        options: !wrap {x: 1}
        nested:
          - !foo bar
        """
    ).strip()

    parsed = parse_yaml(yaml_content)

    assert parsed == {
        "value": {"__double__": "2"},
        "items": {"__join__": ["a", "b"]},
        "options": {"__wrap__": {"x": 1}},
        "nested": [{"__foo__": "bar"}],
    }


# syntax errors ========================================================================


def test_syntax_error_names_the_source_file_and_position():
    from pathlib import Path

    import pytest

    from automata.exceptions import Error
    from automata.util.yaml import parse_yaml

    with pytest.raises(Error) as excinfo:
        parse_yaml("a: [1, 2\nb: 3\n", source=Path("schedule.yaml"))

    message = str(excinfo.value)
    assert message.startswith("Invalid YAML in schedule.yaml, line 2, column 2:")
    assert "expected ',' or ']'" in message
    assert "<unicode string>" not in message


def test_syntax_error_without_a_source_still_gives_the_position():
    import pytest

    from automata.exceptions import Error
    from automata.util.yaml import parse_yaml

    with pytest.raises(Error) as excinfo:
        parse_yaml("key: : value\n")

    assert str(excinfo.value).startswith("Invalid YAML, line 1, column")


# source maps ==========================================================================

_CONFIG = dedent(
    """\
    website:
      theme:
        use: default
        config:
          navigation:
            - text: Home
              url: /
            - text: Syllabus
          tags: [a, b]
    date: !template "${ vars.start }"
    """
)


def test_source_map_gives_the_line_of_each_key() -> None:
    _, source_map = parse_yaml_with_source_map(_CONFIG)

    assert source_map.line_of(("website",)) == 1
    assert source_map.line_of(("website", "theme", "use")) == 3
    assert source_map.line_of(("website", "theme", "config", "navigation")) == 5
    assert source_map.line_of(("date",)) == 10


def test_source_map_gives_the_line_of_each_list_item() -> None:
    _, source_map = parse_yaml_with_source_map(_CONFIG)
    navigation = ("website", "theme", "config", "navigation")

    assert source_map.line_of((*navigation, "0")) == 6
    assert source_map.line_of((*navigation, "0", "url")) == 7
    assert source_map.line_of((*navigation, "1", "text")) == 8
    assert source_map.line_of(("website", "theme", "config", "tags", "1")) == 9


def test_source_map_accepts_integer_list_indices() -> None:
    _, source_map = parse_yaml_with_source_map(_CONFIG)

    assert source_map.line_of(("website", "theme", "config", "navigation", 0)) == 6


def test_source_map_falls_back_to_the_closest_enclosing_key() -> None:
    # e.g. a missing required key, whose keypath ends at the key itself
    _, source_map = parse_yaml_with_source_map(_CONFIG)
    navigation = ("website", "theme", "config", "navigation")

    assert source_map.line_of((*navigation, "1", "url")) == 8
    assert source_map.line_of(("website", "theme", "nope", "deeper")) == 2


def test_source_map_has_no_line_for_a_missing_top_level_key() -> None:
    _, source_map = parse_yaml_with_source_map(_CONFIG)

    assert source_map.line_of(("nope",)) is None
    assert source_map.line_of(()) is None


def test_source_map_counts_lines_before_the_content() -> None:
    # e.g. page frontmatter, which starts on line 2
    _, source_map = parse_yaml_with_source_map("vars:\n  a: 1\n", first_line=2)

    assert source_map.line_of(("vars", "a")) == 3


def test_source_map_records_the_file() -> None:
    _, source_map = parse_yaml_with_source_map("a: 1\n", source=Path("x.yaml"))

    assert source_map.file == Path("x.yaml")


def test_parse_yaml_with_source_map_parses_like_parse_yaml() -> None:
    data, _ = parse_yaml_with_source_map(_CONFIG)

    assert data == parse_yaml(_CONFIG)


def _outer_and_included():
    _, outer = parse_yaml_with_source_map(
        "a:\n  b:\n    __include__: x.yaml\nq: 1\n", source=Path("outer.yaml")
    )
    _, included = parse_yaml_with_source_map(
        "c: 1\nd:\n  e: 2\n", source=Path("x.yaml")
    )
    outer.add_include(("a", "b"), included)
    return outer


def test_locate_finds_keys_of_included_files_in_those_files() -> None:
    outer = _outer_and_included()

    assert outer.locate(("a", "b", "d", "e")) == (Path("x.yaml"), 3)


def test_locate_falls_back_to_the_line_that_includes_the_file() -> None:
    outer = _outer_and_included()

    assert outer.locate(("a", "b", "nope")) == (Path("outer.yaml"), 2)
    assert outer.locate(("a", "b")) == (Path("outer.yaml"), 2)


def test_locate_finds_keys_outside_includes_in_the_file_itself() -> None:
    outer = _outer_and_included()

    assert outer.locate(("q",)) == (Path("outer.yaml"), 4)
    assert outer.locate(("nope",)) == (Path("outer.yaml"), None)


def test_mapping_keys_are_kept_as_written() -> None:
    # YAML would read these keys as an int, a float, a bool, and a date
    data = parse_yaml("01: a\n1.5: b\ntrue: c\n2025-01-01: d\n")

    assert data == {"01": "a", "1.5": "b", "true": "c", "2025-01-01": "d"}


def test_values_are_still_parsed() -> None:
    data = parse_yaml("a: 01\nb: true\nc: 2025-01-01\n")

    assert data == {"a": 1, "b": True, "c": datetime.date(2025, 1, 1)}


def test_source_map_keys_are_the_keys_as_written() -> None:
    _, source_map = parse_yaml_with_source_map("01:\n  a: 1\nfalse: 2\n")

    assert source_map.line_of(("01", "a")) == 2
    assert source_map.line_of(("false",)) == 3


# merge keys ===========================================================================

_MERGE = dedent(
    """\
    base: &base
      theme: default
      build_directory: _build
    website:
      <<: *base
      build_directory: _site
    """
)


def test_merge_keys_parse_with_a_source_map() -> None:
    data, _ = parse_yaml_with_source_map(_MERGE)

    assert data["website"] == {"theme": "default", "build_directory": "_site"}


def test_merged_keys_are_located_where_they_are_defined() -> None:
    _, source_map = parse_yaml_with_source_map(_MERGE)

    assert source_map.line_of(("website", "theme")) == 2


def test_keys_written_next_to_a_merge_keep_their_own_line() -> None:
    _, source_map = parse_yaml_with_source_map(_MERGE)

    assert source_map.line_of(("website", "build_directory")) == 6


def test_a_key_merged_from_a_list_of_anchors_is_located_in_the_first() -> None:
    # given a key, with a key under it, in both of two merged anchors
    _, source_map = parse_yaml_with_source_map(
        "a: &a {x: {y: 1}}\nb: &b {x: {y: 2, z: 3}}\nc:\n  <<: [*a, *b]\n"
    )

    # then it, and the key under it, are located in the first, which YAML uses
    assert source_map.line_of(("c", "x")) == 1
    assert source_map.line_of(("c", "x", "y")) == 1
    # and the key only the second has, unused, is not located there
    assert ("c", "x", "z") not in source_map.lines


def test_a_key_written_next_to_a_merge_hides_the_merged_keys_under_it() -> None:
    # given a key written explicitly, also in a merged anchor with a key under it
    _, source_map = parse_yaml_with_source_map(
        "a: &a {x: {y: 1}}\nc:\n  <<: *a\n  x: {}\n"
    )

    # then the merged key under it is not located
    assert ("c", "x", "y") not in source_map.lines


# anchors ==============================================================================


def test_an_anchor_that_contains_an_alias_of_itself_is_an_error() -> None:
    import pytest

    from automata.exceptions import Error

    # given an anchor whose value, on line 3, contains an alias of itself
    with pytest.raises(Error) as excinfo:
        parse_yaml("x: 1\nvars:\n  a: &a {b: *a}\n", source=Path("f.yaml"))

    # then it is an error, naming the file, line, and anchor
    message = str(excinfo.value)
    assert message.startswith("Invalid YAML in f.yaml, line 3: ")
    assert "&a" in message


def test_an_anchor_aliased_twice_is_not_an_error() -> None:
    assert parse_yaml("a: &x {b: 1}\nc: [*x, *x]\n") == {
        "a": {"b": 1},
        "c": [{"b": 1}, {"b": 1}],
    }


# value_at =============================================================================

_TEMPLATES = """\
meta: !template
  title: !raw "HW"
copied: !use templates.meta
"""


def test_a_keypath_inside_a_template_mapping_is_found_and_located() -> None:
    data, source_map = parse_yaml_with_source_map(_TEMPLATES)

    assert value_at(data, ("meta", "title")) == Located(
        found=True, value={"__raw__": "HW"}
    )
    assert source_map.line_of(("meta", "title")) == 2


def test_a_keypath_into_a_used_value_says_what_it_copies() -> None:
    data, _ = parse_yaml_with_source_map(_TEMPLATES)

    assert value_at(data, ("copied", "title")) == Located(
        found=False, use="templates.meta"
    )
