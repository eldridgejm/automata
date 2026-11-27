"""The Extension type, how extensions' website inputs combine, and entry point
group names."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable
from importlib.resources.abc import Traversable
from typing import TYPE_CHECKING, Any

import smartconfig.types

if TYPE_CHECKING:
    from ..publish import Strategy
    from ..website import Element

# entry point groups: themes are set with website.theme, extensions are listed
# under extensions:
THEMES_GROUP = "automata.themes"
EXTENSIONS_GROUP = "automata.extensions"

# a static file is its contents, or a file to copy
StaticFile = str | bytes | Traversable


@dataclasses.dataclass
class Extension:
    """What an extension adds to automata: website inputs, publish strategies,
    CLI commands, and hooks.

    An extension is the fundamental unit of customization in automata. Its
    templates, static files, elements and pages are combined with those of
    the theme and the other extensions (see :func:`website_inputs`), and its
    hooks are registered when it is applied. A theme is an extension that
    provides ``page.html``.

    Attributes
    ----------
    name : str
        A human-readable name for the extension.
    hooks : dict[str, Callable]
        A mapping of hook point names to callables. Each key must correspond
        to a hook defined on :class:`automata.hooks.Hooks`.
    templates : dict[str, str]
        Jinja templates, by name (``page.html``, ``parts/head-custom.html``).
    static_files : dict[str, str | bytes | Traversable]
        Files written to the website as they are, by their path in it: their
        contents, or a file to copy.
    elements : dict[str, type[Element]]
        Elements, available in pages as ``elements.NAME``.
    pages : dict[str, str]
        Pages, keyed by their path as if they were files in the content
        directory: ``notes/about.md`` is rendered as Markdown to
        ``notes/about.html``, and ``notes/about.html`` isn't rendered as
        Markdown. The course's own pages override them.
    publishers : dict[str, Strategy]
        Publish strategies, by name, added to the built-in ones
        (:data:`automata.publish.BUILTIN_STRATEGIES`), which they override.
    config : dict[str, Any]
        Optional configuration for the extension.
    schema : smartconfig.types.Schema | None
        Optional schema for validating *config*.
    commands : dict[str, Callable]
        Commands the extension adds to the CLI, by name. They form a group
        named after the extension: a command ``list`` of an extension named
        ``objectives`` is run as ``automata objectives list``. Each is a
        function, whose parameters are the command's options and arguments
        (as with Typer), except that a parameter named ``project`` is given
        the :class:`~automata.Automata` project; its docstring is the
        command's help.
    help : str | None
        The help of the extension's group of commands, shown by ``automata
        --help`` (by default, it names the extension).

    """

    name: str
    hooks: dict[str, Callable] = dataclasses.field(default_factory=dict)
    templates: dict[str, str] = dataclasses.field(default_factory=dict)
    static_files: dict[str, StaticFile] = dataclasses.field(default_factory=dict)
    elements: dict[str, type[Element]] = dataclasses.field(default_factory=dict)
    pages: dict[str, str] = dataclasses.field(default_factory=dict)
    publishers: dict[str, Strategy] = dataclasses.field(default_factory=dict)
    config: dict[str, Any] = dataclasses.field(default_factory=dict)
    schema: smartconfig.types.Schema | None = None
    commands: dict[str, Callable] = dataclasses.field(default_factory=dict)
    help: str | None = None


@dataclasses.dataclass
class WebsiteInputs:
    """The templates, static files, elements and pages of a site's theme and
    extensions together, as :func:`website_inputs` combines them. Each is as
    described for :class:`Extension`."""

    templates: dict[str, str] = dataclasses.field(default_factory=dict)
    static_files: dict[str, StaticFile] = dataclasses.field(default_factory=dict)
    elements: dict[str, type[Element]] = dataclasses.field(default_factory=dict)
    pages: dict[str, str] = dataclasses.field(default_factory=dict)


def website_inputs(extensions: Iterable[Extension]) -> WebsiteInputs:
    """The website inputs of *extensions* (the theme first), combined in
    order: where two provide the same template, static file, element or page,
    the later one's is used. The extensions are not changed."""
    inputs = WebsiteInputs()
    for extension in extensions:
        inputs.templates.update(extension.templates)
        inputs.static_files.update(extension.static_files)
        inputs.elements.update(extension.elements)
        inputs.pages.update(extension.pages)
    return inputs
