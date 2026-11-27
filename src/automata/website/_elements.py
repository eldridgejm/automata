import dataclasses
from collections.abc import Iterable, Mapping
from typing import Any, NoReturn

import jinja2
import smartconfig

from ..util import markdown as markdown_util
from ..util.resolution import evaluate_template
from ._context import RenderContext
from .exceptions import WebsiteError

# the names a template in an element's config can use besides its own
# parameters: the render context's fields, as given by evaluate()
RENDER_CONTEXT_NAMES: tuple[str, ...] = tuple(
    f.name for f in dataclasses.fields(RenderContext)
)

# the names a template in an element's config may be given, which a value read
# with automata.yaml can't use: the builtin elements' parameters, and the render
# context's names (vars and course, also keys of automata.yaml, are available to
# both). Error messages say that such a value is read when the file is read.
TEMPLATE_ONLY_NAMES: tuple[str, ...] = ("publication", "link", *RENDER_CONTEXT_NAMES)


# A field of an element's config is either plain, read when the file is read,
# or a template field, written with !template and evaluated at render with
# evaluate(), where the render context's names are available.
def template_field(
    inner: smartconfig.types.Schema,
    parameters: Iterable[str] = (),
    **extras: Any,
) -> smartconfig.types.Schema:
    """A schema for a template field: a value that must be written with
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


def evaluate(
    template: smartconfig.types.Template, context: RenderContext, **parameters: Any
) -> Any:
    """The value of a template field.

    Parameters
    ----------
    template : smartconfig.types.Template
        The field's resolved value.
    context : RenderContext
        The render context, whose fields are given to the template.
    **parameters : Any
        The template's own parameters (e.g., ``publication=...``).

    Returns
    -------
    Any
        The template evaluated with the render context's fields and
        *parameters*.

    Raises
    ------
    automata.util.resolution.TemplateError
        If the template cannot be evaluated. Its keypath is already the
        template's full keypath.

    """
    return evaluate_template(template, {**context.to_dict(), **parameters})


class Element:
    """Base class for all elements.

    Subclasses must provide the ``schema`` attribute: the schema of the
    element's configuration (``{"type": "any"}`` if it takes any). Its
    configuration is resolved against it before the element renders: a
    configuration in ``website.elements`` when ``automata.yaml`` is read, one
    passed in a page when the page calls the element.

    An element renders the Jinja template named by ``template``, or, without
    one, overrides :meth:`render`.

    """

    # every element declares a schema, since automata.yaml's website.elements is
    # resolved against the elements' schemas (see element_schemas)
    schema: smartconfig.types.Schema

    # the name of the Jinja template the default render() renders
    template: str | None = None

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

    def template_vars(
        self,
        config: smartconfig.types.Configuration,
    ) -> dict[str, Any]:
        """Variables for the element's template, besides its configuration
        (``element_config``) and the render context's fields.

        Parameters
        ----------
        config : smartconfig.types.Configuration
            The element's resolved configuration.

        Returns
        -------
        dict[str, Any]
            The variables, by name. By default, none.

        """
        return {}

    def render(
        self,
        config: smartconfig.types.Configuration,
    ) -> str:
        """Render the element with *config*.

        By default, this renders ``template`` with ``element_config`` (the
        configuration), ``context`` (the render context), the render context's
        fields, and :meth:`template_vars`, and strips each line's leading
        whitespace. The template may use the ``md_to_html`` filter.

        Parameters
        ----------
        config : smartconfig.types.Configuration
            The element's configuration, already resolved against ``schema``.

        Returns
        -------
        str
            The rendered element.

        Raises
        ------
        WebsiteError
            If the element has no ``template``.

        """
        if self.template is None:
            raise WebsiteError(
                f"The element class {type(self).__name__} has no template. Give "
                f"it a template attribute (the name of a Jinja template), or "
                f"override its render() method."
            )
        self.jinja_env.filters["md_to_html"] = _md_to_html
        template = self.jinja_env.get_template(self.template)
        rendered = template.render(
            {
                "element_config": config,
                "context": self.context,
                # a template calling resolve() gets an error saying it was removed
                "resolve": _removed_resolve,
                **self.context.to_dict(),
                **self.template_vars(config),
            }
        )
        # strip leading whitespace from every line. We do this because, while the
        # element returns HTML, this HTML is processed by the markdown renderer. Some
        # markdown renderers get finicky with the indentation in this HTML and treat
        # it as an indented code block. This prevents that from happening.
        return "\n".join(line.lstrip() for line in rendered.splitlines())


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
        :attr:`automata.extensions.WebsiteInputs.elements`).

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
