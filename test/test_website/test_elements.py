import dataclasses
import datetime

import jinja2
import pytest
import smartconfig
import smartconfig.exceptions
from pytest import fixture, raises
from smartconfig.types import ConfigurationDict, Template

from automata.materials import ExportedArtifact, Universe
from automata.util.resolution import TemplateError, resolve
from automata.website import (
    RENDER_CONTEXT_NAMES,
    BasicElement,
    Element,
    RenderContext,
    element_schemas,
    evaluate,
    template_field,
    value_or_template,
)
from automata.website.exceptions import WebsiteError


@fixture
def render_context():
    """A minimal render context for testing."""
    materials = Universe[ExportedArtifact](collections={})

    return RenderContext(
        materials=materials,
        url_for=lambda x: x,
    )


@fixture
def jinja_env():
    """A minimal Jinja environment for testing."""
    return jinja2.Environment(
        loader=jinja2.DictLoader({}),
        undefined=jinja2.StrictUndefined,
        variable_start_string="${",
        variable_end_string="}",
        block_start_string="{%",
        block_end_string="%}",
    )


def test_basic_element_raises_if_config_does_not_fit_schema(render_context, jinja_env):
    class MyElement(BasicElement):
        schema = {"type": "dict", "required_keys": {"title": {"type": "string"}}}

        def render(self, config: ConfigurationDict) -> str:
            return f"Title: {config['title']}"

    element = MyElement(jinja_env, render_context)

    with raises(Exception):
        element({"wrong_key": "value"})


def test_basic_element_does_not_resolve_a_resolved_config(render_context, jinja_env):
    # a configured element's config was resolved when automata.yaml was read
    class MyElement(BasicElement):
        schema = {"type": "dict", "required_keys": {"title": {"type": "string"}}}

        def render(self, config: ConfigurationDict) -> str:
            return f"Title: {config['title']}"

    element = MyElement(jinja_env, render_context)

    assert element({"title": "${ nobody }"}, resolved=True) == "Title: ${ nobody }"


# element schemas ======================================================================


def test_element_schemas_are_the_schemas_of_the_element_classes():
    class Plain(Element):
        schema = {"type": "any"}

        def __call__(self, config):
            return ""

    class Basic(BasicElement):
        schema = {"type": "string"}

        def render(self, config):
            return ""

    assert element_schemas({"plain": Plain, "basic": Basic}) == {
        "plain": {"type": "any"},
        "basic": {"type": "string"},
    }


@pytest.mark.parametrize("declare_none", [False, True])
def test_an_element_without_a_schema_is_an_error(declare_none):
    class Greeting(Element):
        def __call__(self, config):
            return ""

    if declare_none:
        Greeting.schema = None

    with raises(WebsiteError) as excinfo:
        element_schemas({"greeting": Greeting})

    message = str(excinfo.value)
    assert message.startswith('The element "greeting" (Greeting) has no schema.')
    assert '{"type": "any"}' in message


# template fields ======================================================================


def test_render_context_names_are_the_render_context_fields():
    names = [f.name for f in dataclasses.fields(RenderContext)]

    assert list(RENDER_CONTEXT_NAMES) == names


def test_template_field_declares_the_parameters_and_the_render_context():
    inner = {"type": "string"}

    schema = template_field(inner, parameters=("publication",))

    assert schema == {
        "type": "template",
        "schema": inner,
        "parameters": ["publication", *RENDER_CONTEXT_NAMES],
    }


def test_template_field_puts_extras_on_the_template_schema():
    schema = template_field({"type": "string"}, nullable=True, default=None)

    assert schema["nullable"] is True
    assert schema["default"] is None
    assert schema["schema"] == {"type": "string"}


@pytest.mark.parametrize("parameters", [(), ("publication",), ("link", "publication")])
def test_template_field_is_a_valid_schema(parameters):
    smartconfig.validate_schema(template_field({"type": "string"}, parameters))


def _date_schema(**extras):
    """A dict whose optional ``due`` is a plain or template date."""
    return {
        "type": "dict",
        "optional_keys": {
            "due": value_or_template({"type": "date"}, ("publication",), **extras)
        },
    }


def test_value_or_template_reads_a_plain_value_when_resolved():
    result = resolve({"due": "2026-01-05"}, _date_schema())

    assert result["due"] == datetime.date(2026, 1, 5)


def test_value_or_template_gives_a_template_for_the_wrapper():
    config = {"due": {"__template__": "1 day before ${ publication.d }"}}

    result = resolve(config, _date_schema())

    assert isinstance(result["due"], Template)
    assert result["due"].parameters == ("publication", *RENDER_CONTEXT_NAMES)
    assert result["due"].source == "1 day before ${ publication.d }"


def test_value_or_template_accepts_a_template():
    config = {"due": Template("1 day before ${ publication.d }")}

    result = resolve(config, _date_schema())

    assert isinstance(result["due"], Template)
    assert result["due"].parameters == ("publication", *RENDER_CONTEXT_NAMES)


def test_value_or_template_fills_in_a_missing_optional_key():
    result = resolve({}, _date_schema(nullable=True, default=None))

    assert result["due"] is None


def test_value_or_template_checks_the_plain_value():
    with raises(smartconfig.exceptions.ResolutionError):
        resolve({"due": "someday"}, _date_schema())


# evaluate =============================================================================


@pytest.mark.parametrize("value", ["Lab", datetime.date(2026, 1, 5), None, {"a": 1}])
def test_evaluate_gives_a_plain_value_unchanged(render_context, value):
    assert evaluate(value, render_context, publication={"n": 3}) is value


def test_evaluate_evaluates_a_template_with_the_context_and_parameters():
    context = RenderContext(
        materials=Universe[ExportedArtifact](collections={}),
        url_for=lambda path: f"/site/{path}",
        vars={"term": "WI26"},
    )
    config = {
        "title": {
            "__template__": "${ vars.term } Lab ${ publication.n }: "
            "${ url_for('labs') }"
        }
    }
    schema = {
        "type": "dict",
        "required_keys": {
            "title": value_or_template({"type": "string"}, ("publication",))
        },
    }
    title = resolve(config, schema)["title"]

    result = evaluate(title, context, publication={"n": 3})

    assert result == "WI26 Lab 3: /site/labs"


def _title_template(source: str) -> Template:
    schema = {
        "type": "dict",
        "required_keys": {
            "title": template_field({"type": "string"}, ("publication",))
        },
    }
    return resolve({"title": {"__template__": source}}, schema)["title"]


def test_evaluate_raises_a_template_error_with_the_same_reason_and_keypath(
    render_context,
):
    title = _title_template("Lab ${ publication.n }")

    with raises(TemplateError) as excinfo:
        evaluate(title, render_context)

    error = excinfo.value
    assert isinstance(error.__cause__, smartconfig.exceptions.ResolutionError)
    assert error.reason == error.__cause__.reason
    assert "Missing parameters: publication." in error.reason
    assert tuple(error.keypath) == tuple(error.__cause__.keypath)


def test_evaluate_keeps_did_you_mean(render_context):
    title = _title_template("Lab ${ publicaton.n }")

    with raises(TemplateError) as excinfo:
        evaluate(title, render_context, publication={"n": 3})

    assert tuple(excinfo.value.keypath[:1]) == ("title",)
    assert 'Did you mean "publication"?' in excinfo.value.reason
