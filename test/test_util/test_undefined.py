"""Unit tests for the automata.util.undefined module."""

import dataclasses

import jinja2
import pytest

from automata.util.undefined import StrictUndefined


def _render(source: str, **variables: object) -> str:
    """Render *source* in an environment whose undefined class is StrictUndefined."""
    environment = jinja2.Environment(undefined=StrictUndefined)
    return environment.from_string(source).render(**variables)


def test_mapping_key_typo_suggests_a_close_key():
    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ meta.topc }}", meta={"topic": "Sorting", "number": 3})

    assert str(excinfo.value) == 'The dict has no key "topc". Did you mean "topic"?'


def test_mapping_missing_key_lists_the_keys():
    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ meta.zzz }}", meta={"topic": "Sorting", "number": 3})

    assert (
        str(excinfo.value)
        == 'The dict has no key "zzz". Its keys are "topic", "number".'
    )


def test_mapping_missing_key_lists_at_most_ten_keys():
    meta = {f"key{i}": i for i in range(12)}

    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ meta.zzz }}", meta=meta)

    assert str(excinfo.value).endswith('"key9", and 2 more.')


def test_empty_mapping_says_it_is_empty():
    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ meta.topic }}", meta={})

    assert str(excinfo.value) == 'The dict has no key "topic". It is empty.'


def test_object_attribute_typo_suggests_a_close_attribute():
    @dataclasses.dataclass
    class Lecture:
        title: str

    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ lecture.titel }}", lecture=Lecture(title="Sorting"))

    assert (
        str(excinfo.value)
        == 'The Lecture object has no attribute "titel". Did you mean "title"?'
    )


def test_object_attribute_without_a_close_match_has_no_suggestion():
    @dataclasses.dataclass
    class Lecture:
        title: str

    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ lecture.zzz }}", lecture=Lecture(title="Sorting"))

    assert str(excinfo.value) == 'The Lecture object has no attribute "zzz".'


def test_undefined_name_uses_jinjas_message():
    with pytest.raises(jinja2.UndefinedError) as excinfo:
        _render("{{ nope }}")

    assert str(excinfo.value) == "'nope' is undefined"
