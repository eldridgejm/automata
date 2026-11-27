"""The render context: what pages, templates and elements can use."""

import dataclasses
import datetime
from typing import Any, Callable

from ..extensions import Extension
from ..materials import ExportedArtifact, Universe
from ..util.resolution import now
from ._frontmatter import Frontmatter

# (in a module of its own, so that _elements, which needs it, and _render, which
# needs _elements, can both import it)


@dataclasses.dataclass
class RenderContext:
    """Context available at the time of rendering."""

    # the course materials universe
    materials: Universe[ExportedArtifact]

    # function to generate URLs for given paths
    url_for: Callable[[str], str]

    # elements avaiable during rendering. These should be already bound to the render
    # context, so that they take at most one argument: the element configuration.
    # If the configuration is omitted, the element's configured default is used.
    elements: dict[str, Callable[..., str]] = dataclasses.field(default_factory=dict)

    # the current date and time
    current_time: datetime.datetime = dataclasses.field(default_factory=now)

    # variables available for interpolation in the content
    vars: dict[str, Any] = dataclasses.field(default_factory=dict)

    # the course (name, title, term, first week), from automata.yaml
    course: dict[str, Any] = dataclasses.field(default_factory=dict)

    # base URL path for the site
    base_path: str = "/"

    # frontmatter for the current page
    frontmatter: Frontmatter = dataclasses.field(
        default_factory=lambda: Frontmatter(vars={})
    )

    # the site's theme, if known; templates read its config as theme.config
    theme: Extension | None = None

    # all loaded extensions (including the theme and dependencies), keyed by name
    extensions: dict[str, Extension] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert the context to a dictionary for use in Jinja2.

        This performs a shallow conversion of the context's fields, which is
        necessary to avoid deepcopy issues with Jinja2 objects and callables
        that occur with 'dataclasses.asdict'.
        """
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self)}
