import dataclasses

import jinja2
import pytest
import smartconfig
import smartconfig.exceptions
from pytest import fixture, raises
from smartconfig.types import Template

from automata.materials import ExportedArtifact, Universe
from automata.util.resolution import TemplateError, resolve
from automata.website import (
    RENDER_CONTEXT_NAMES,
    Element,
    RenderContext,
    element_schemas,
    evaluate,
    template_field,
)
from automata.website._elements import _md_to_html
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


def _env(templates):
    """A Jinja environment like the website's, with *templates*."""
    return jinja2.Environment(
        loader=jinja2.DictLoader(templates),
        undefined=jinja2.StrictUndefined,
        variable_start_string="${",
        variable_end_string="}",
    )


def test_an_element_renders_its_template_with_its_config(render_context):
    class Badge(Element):
        schema = {"type": "any"}
        template = "badge.html"

    env = _env({"badge.html": "<b>${ element_config.label }</b>"})

    assert Badge(env, render_context).render({"label": "Hi"}) == "<b>Hi</b>"


def test_an_element_s_template_gets_its_template_vars_and_the_context(
    render_context,
):
    class Badge(Element):
        schema = {"type": "any"}
        template = "badge.html"

        def template_vars(self, config):
            return {"suffix": "!"}

    env = _env({"badge.html": "${ context.base_path }${ base_path }${ suffix }"})

    assert Badge(env, render_context).render({}) == "//!"


def test_an_element_strips_the_leading_whitespace_of_each_line(render_context):
    # markdown would read indented HTML as a code block
    class Badge(Element):
        schema = {"type": "any"}
        template = "badge.html"

    env = _env({"badge.html": "<div>\n    <b>hi</b>\n  </div>"})

    assert Badge(env, render_context).render({}) == "<div>\n<b>hi</b>\n</div>"


def test_an_element_keeps_the_indentation_of_a_code_block(render_context):
    # given an element whose template renders Markdown with md_to_html
    class Snippet(Element):
        schema = {"type": "dict", "required_keys": {"md": {"type": "string"}}}
        template = "snippet.html"

    env = _env({"snippet.html": "<div>\n  ${ element_config.md | md_to_html }</div>"})
    markdown = "```\ndef f():\n    return 1\n```"

    # when
    html = Snippet(env, render_context).render({"md": markdown})

    # then the code keeps its indentation, and the lines around it don't
    assert html == "<div>\n<pre><code>def f():\n    return 1\n</code></pre></div>"


def test_an_element_strips_the_lines_after_a_code_block(render_context):
    class Snippet(Element):
        schema = {"type": "any"}
        template = "snippet.html"

    env = _env({"snippet.html": "  <PRE class='x'>\n  a\n</PRE>\n    <p>b</p>"})

    html = Snippet(env, render_context).render({})

    assert html == "<PRE class='x'>\n  a\n</PRE>\n<p>b</p>"


def test_md_to_html_unwraps_a_single_paragraph():
    assert _md_to_html("*hi* there") == "<em>hi</em> there"


def test_md_to_html_keeps_the_tags_of_several_paragraphs_balanced():
    # given Markdown with two paragraphs

    # when
    html = _md_to_html("First paragraph.\n\nSecond paragraph.")

    # then
    assert html == "<p>First paragraph.</p>\n<p>Second paragraph.</p>"


def test_an_element_s_template_can_use_md_to_html(render_context):
    class Badge(Element):
        schema = {"type": "any"}
        template = "badge.html"

    env = _env({"badge.html": "${ element_config.text | md_to_html }"})

    assert Badge(env, render_context).render({"text": "*hi*"}) == "<em>hi</em>"


def test_an_element_without_a_template_overrides_render(render_context, jinja_env):
    class Greeting(Element):
        schema = {"type": "any"}

        def render(self, config):
            return f"Hello, {config['name']}!"

    assert Greeting(jinja_env, render_context).render({"name": "Ada"}) == "Hello, Ada!"


def test_an_element_with_neither_a_template_nor_render_is_an_error(
    render_context, jinja_env
):
    class Greeting(Element):
        schema = {"type": "any"}

    with raises(WebsiteError) as excinfo:
        Greeting(jinja_env, render_context).render({})

    assert str(excinfo.value) == (
        "The element class Greeting has no template. Give it a template "
        "attribute (the name of a Jinja template), or override its render() "
        "method."
    )


def test_an_element_renders_its_config_as_given(render_context, jinja_env):
    # the config was resolved before the element is called (by website.render)
    class Greeting(Element):
        schema = {"type": "dict", "required_keys": {"title": {"type": "string"}}}

        def render(self, config):
            return f"Title: {config['title']}"

    element = Greeting(jinja_env, render_context)

    assert element.render({"title": "${ nobody }"}) == "Title: ${ nobody }"


# element schemas ======================================================================


def test_element_schemas_are_the_schemas_of_the_element_classes():
    class Plain(Element):
        schema = {"type": "any"}

        def render(self, config):
            return ""

    class Basic(Element):
        schema = {"type": "string"}
        template = "basic.html"

    assert element_schemas({"plain": Plain, "basic": Basic}) == {
        "plain": {"type": "any"},
        "basic": {"type": "string"},
    }


@pytest.mark.parametrize("declare_none", [False, True])
def test_an_element_without_a_schema_is_an_error(declare_none):
    class Greeting(Element):
        def render(self, config):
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


# evaluate =============================================================================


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
            "title": template_field({"type": "string"}, ("publication",))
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
