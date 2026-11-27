import dataclasses
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from typing import Any, NoReturn

import jinja2
import smartconfig

from ..util import markdown as markdown_util
from ..util.resolution import evaluate_template, is_template, resolve
from ._context import RenderContext
from .exceptions import WebsiteError

# the names a template in an element's config can use besides its own
# parameters: the render context's fields, as given by evaluate()
RENDER_CONTEXT_NAMES: tuple[str, ...] = tuple(
    f.name for f in dataclasses.fields(RenderContext)
)

# the names a template in an element's config may be given, which a plain value
# can't use: the builtin elements' parameters, and the render context's names
# (vars and course, also keys of automata.yaml, are available to both). Error
# messages suggest !template when a plain value uses one.
TEMPLATE_ONLY_NAMES: tuple[str, ...] = ("publication", "link", *RENDER_CONTEXT_NAMES)


# An element's config has two kinds of deferred field. A template-only field
# must be written with !template; a plain-or-template field is read when the
# file is read unless written with !template. Both are evaluated at render with
# evaluate(), where the render context's names are available.
def template_field(
    inner: smartconfig.types.Schema,
    parameters: Iterable[str] = (),
    **extras: Any,
) -> smartconfig.types.Schema:
    """A schema for a template-only field: a value that must be written with
    ``!template``, and is evaluated at render time.

    Its value resolves to a :class:`smartconfig.types.Template`; a value
    without ``!template`` is an error (``TemplateRequiredError``). Evaluate it
    with :func:`evaluate`.

    Parameters
    ----------
    inner : smartconfig.types.Schema
        The schema of the evaluated value (e.g., ``{"type": "string"}``).
    parameters : Iterable[str]
        The names given to the template when it is evaluated, besides the
        render context's fields (:data:`RENDER_CONTEXT_NAMES`), which are
        always given (e.g., ``("publication",)``).
    **extras : Any
        Further entries of the template schema (e.g., ``nullable``,
        ``default``).

    Returns
    -------
    smartconfig.types.Schema
        The template schema.

    """
    return {
        "type": "template",
        "schema": inner,
        "parameters": [*parameters, *RENDER_CONTEXT_NAMES],
        **extras,
    }


def value_or_template(
    inner: smartconfig.types.Schema,
    parameters: Iterable[str] = (),
    **extras: Any,
) -> smartconfig.types.DynamicSchema:
    """A schema for a plain-or-template field: a plain value, read when the
    file is read, or a value written with ``!template``, evaluated at render
    time.

    A plain value is resolved against *inner*; a template (``!template`` or
    a :class:`smartconfig.types.Template`) resolves to a ``Template``, as with
    :func:`template_field`. Use :func:`evaluate` to get the value either way.

    Parameters
    ----------
    inner : smartconfig.types.Schema
        The schema of the value, plain or evaluated (e.g., ``{"type":
        "date"}``).
    parameters : Iterable[str]
        As in :func:`template_field`: the names given to a template besides
        the render context's fields.
    **extras : Any
        Further entries of the schema, used on both branches (e.g.,
        ``nullable``, ``default``).

    Returns
    -------
    smartconfig.types.DynamicSchema
        A dynamic schema choosing between the two.

    """
    # a list, since the dynamic schema may be called many times
    parameters = list(parameters)

    def schema(
        config: smartconfig.types.Configuration, keypath: Any
    ) -> smartconfig.types.Schema:
        if is_template(config):
            return template_field(inner, parameters, **extras)
        return {**inner, **extras}

    return schema


def evaluate(value: Any, context: RenderContext, **parameters: Any) -> Any:
    """The value of a template field, or of a plain-or-template field.

    Parameters
    ----------
    value : Any
        The field's resolved value: a :class:`smartconfig.types.Template`, or
        a plain value.
    context : RenderContext
        The render context, whose fields are given to the template.
    **parameters : Any
        The template's own parameters (e.g., ``publication=...``).

    Returns
    -------
    Any
        A plain *value* unchanged, or the template evaluated with the render
        context's fields and *parameters*.

    Raises
    ------
    automata.util.resolution.TemplateError
        If the template cannot be evaluated. Its keypath is already the
        template's full keypath.

    """
    if not isinstance(value, smartconfig.types.Template):
        return value
    return evaluate_template(value, {**context.to_dict(), **parameters})


class Element(ABC):
    """Base class for all elements.

    Subclasses must provide the ``schema`` attribute: the schema of the
    element's configuration (``{"type": "any"}`` if it takes any). A
    configuration in ``website.elements`` is resolved against it when
    ``automata.yaml`` is read.

    """

    # every element declares a schema, since automata.yaml's website.elements is
    # resolved against the elements' schemas (see element_schemas)
    schema: smartconfig.types.Schema

    def __init__(self, jinja_env: jinja2.Environment, context: RenderContext):
        """Initialize the element with a Jinja environment and render context.

        Parameters
        ----------
        jinja_env : jinja2.Environment
            The Jinja2 environment to use for template rendering.
        context : RenderContext
            The rendering context.

        """
        self.jinja_env = jinja_env
        self.context = context

    @abstractmethod
    def __call__(
        self,
        config: smartconfig.types.Configuration,
    ) -> str: ...


class BasicElement(Element):
    """An Element that does basic configuration resolution and validation.

    Subclasses should provide the ``schema`` attribute and implement the ``render``
    method.

    """

    def __call__(
        self,
        config: smartconfig.types.Configuration,
        *,
        resolved: bool = False,
    ) -> str:
        """Render the element with *config*.

        Parameters
        ----------
        config : smartconfig.types.Configuration
            The element's configuration.
        resolved : bool
            Whether *config* is already resolved against the schema, as a
            configuration from ``website.elements`` is when ``automata.yaml``
            is read. If so, it is not resolved again (which would evaluate a
            ``${`` in its values a second time).

        Returns
        -------
        str
            The rendered element.

        """
        # a None schema is still accepted here, for elements given to render()
        # directly; Automata requires a schema of every element (element_schemas)
        if not resolved and self.schema is not None:
            config = resolve(config, self.schema)
        config = self.extra_resolution(config)
        return self.render(config)

    @abstractmethod
    def render(
        self,
        config: smartconfig.types.Configuration,
    ) -> str: ...

    def extra_resolution(
        self,
        config: smartconfig.types.Configuration,
    ) -> smartconfig.types.Configuration:
        """Perform any extra resolution/validation on the resolved configuration.

        Parameters
        ----------
        config : smartconfig.types.Configuration
            The resolved configuration for this element.

        Returns
        -------
        smartconfig.types.Configuration
            The further resolved/validated configuration.

        """
        return config


# website.elements is resolved, when automata.yaml is read, against a schema
# made of the elements' schemas; an element without one couldn't be configured
def element_schemas(
    elements: Mapping[str, type[Element]],
) -> dict[str, smartconfig.types.Schema]:
    """The schema of each element's configuration.

    Parameters
    ----------
    elements : Mapping[str, type[Element]]
        The element classes, keyed by name (as in
        :attr:`automata.hooks.WebsiteInputs.elements`).

    Returns
    -------
    dict[str, Schema]
        Each element's ``schema``, keyed by its name.

    Raises
    ------
    WebsiteError
        If an element class has no ``schema`` attribute, or it is None.

    """
    schemas = {}
    for name, element in elements.items():
        schema = getattr(element, "schema", None)
        if schema is None:
            raise WebsiteError(
                f'The element "{name}" ({element.__name__}) has no schema. Give '
                f"its class a schema attribute: the schema of its configuration, "
                f'or {{"type": "any"}} if it takes any configuration.'
            )
        schemas[name] = schema
    return schemas


# resolve() evaluated a "${ ... }" string in an element template a second time.
# Values are now evaluated once, by the element's schema (template fields), so
# the helper is gone. It is kept as a name that fails, since Jinja's own error
# ("'resolve' is undefined") would not say what to do instead.
def _removed_resolve(*args: Any, **kwargs: Any) -> NoReturn:
    """Raise an error saying that ``resolve()`` was removed."""
    raise WebsiteError(
        "The resolve() helper for element templates was removed. To evaluate "
        "a value at render time, declare a template field in the element's "
        "schema (see automata.website.template_field) and use the value "
        "directly in the template."
    )


def _md_to_html(md_text: str) -> str:
    """Convert markdown text to HTML."""
    md_text = md_text.strip()
    html = markdown_util.render(md_text).strip()
    if html.startswith("<p>") and html.endswith("</p>"):
        html = html[3:-4]
    return html


class TemplateElement(BasicElement):
    """An Element that renders a Jinja2 template.

    Subclasses should provide both the ``schema`` attribute and the ``template``
    attribute. They may optionally override the ``template_vars`` method to provide
    additional variables to the template context.

    This inherits from BasicElement, so configuration resolution and validation
    is handled automatically.

    """

    template: str

    def template_vars(
        self,
        config: smartconfig.types.Configuration,
    ) -> dict[str, Any]:
        return {
            # a template calling resolve() gets an error saying it was removed
            "resolve": _removed_resolve,
            **self.context.to_dict(),
        }

    def template_filters(
        self,
        config: smartconfig.types.Configuration,
    ) -> dict[str, Any]:
        return {
            "md_to_html": _md_to_html,
        }

    def render(
        self,
        config: smartconfig.types.Configuration,
    ) -> str:
        filters = self.template_filters(config)
        self.jinja_env.filters.update(**filters)

        template = self.jinja_env.get_template(self.template)
        extra_vars = self.template_vars(config)
        rendered = template.render(
            element_config=config,
            context=self.context,
            **extra_vars,
        )
        # strip leading whitespace from every line. We do this because, while the
        # element returns HTML, this HTML is processed by the markdown renderer. Some
        # markdown renderers get finicky with the indentation in this HTML and treat
        # it as an indented code block. This prevents that from happening.
        return "\n".join(line.lstrip() for line in rendered.splitlines())
