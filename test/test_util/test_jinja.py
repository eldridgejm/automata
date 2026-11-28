from collections import OrderedDict
from types import SimpleNamespace

import jinja2
from pytest import raises

from automata.util.jinja import Environment
from automata.util.undefined import StrictUndefined


def _render(source, **context):
    environment = Environment(undefined=StrictUndefined)
    return environment.from_string(source).render(**context)


def test_a_dotted_name_is_a_key_before_a_method():
    d = {"items": 1, "keys": 2, "values": 3, "get": 4, "copy": 5, "pop": 6}

    assert (
        _render(
            "{{ d.items }} {{ d.keys }} {{ d.values }} {{ d.get }} {{ d.copy }} "
            "{{ d.pop }}",
            d=d,
        )
        == "1 2 3 4 5 6"
    )


def test_any_mapping_s_key_comes_first():
    assert _render("{{ d.items }}", d=OrderedDict(items="x")) == "x"


def test_methods_work_when_no_key_has_their_name():
    d = {"a": 1, "b": 2}

    assert _render("{{ d.keys() | join(',') }}", d=d) == "a,b"
    assert _render("{% for k, v in d.items() %}{{ k }}{{ v }}{% endfor %}", d=d) == (
        "a1b2"
    )
    assert _render("{{ d.get('a') }}", d=d) == "1"


def test_a_key_shadows_only_its_own_method():
    d = {"items": "x", "a": 1}

    assert _render("{{ d.keys() | join(',') }}", d=d) == "items,a"


def test_brackets_still_find_the_key():
    assert _render('{{ d["items"] }}', d={"items": "x"}) == "x"


def test_attributes_of_other_objects_are_unchanged():
    assert _render("{{ o.items }}", o=SimpleNamespace(items="x")) == "x"


def test_a_missing_key_is_still_undefined():
    with raises(jinja2.UndefinedError, match='no key "nothing"'):
        _render("{{ d.nothing }}", d={"a": 1})
