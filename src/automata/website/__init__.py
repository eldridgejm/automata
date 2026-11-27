"""Generate a static website from course materials."""

from . import exceptions
from ._content import Page, load_content_directory
from ._context import RenderContext
from ._elements import (
    RENDER_CONTEXT_NAMES,
    BasicElement,
    Element,
    TemplateElement,
    element_schemas,
    evaluate,
    template_field,
    value_or_template,
)
from ._frontmatter import Frontmatter
from ._render import render
from .exceptions import PageError

__all__ = [
    "RenderContext",
    "Frontmatter",
    "Page",
    "PageError",
    "Element",
    "BasicElement",
    "TemplateElement",
    "RENDER_CONTEXT_NAMES",
    "template_field",
    "value_or_template",
    "evaluate",
    "element_schemas",
    "render",
    "load_content_directory",
    "exceptions",
]
