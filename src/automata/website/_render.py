"""Generates a course website."""

import copy
import dataclasses
import datetime
import pathlib
import posixpath
import re
import shutil
import urllib.parse
from importlib.resources.abc import Traversable
from typing import Any, Callable, Container, Mapping, Sequence, cast

import jinja2
import smartconfig.exceptions
import smartconfig.types

from ..extensions import Extension, apply_extensions, website_inputs
from ..extensions._apply import all_extensions
from ..hooks import (
    Hooks,
    RenderExtraPagesHookArgs,
    RenderHooks,
    RenderPostHookArgs,
)
from ..materials import ExportedArtifact, Universe, deserialize
from ..util import markdown as markdown_util
from ..util.jinja import Environment
from ..util.resolution import (
    ConfigError,
    TemplateError,
    explain,
    format_keypath,
    located,
    now,
    resolve,
)
from ..util.undefined import StrictUndefined
from ..util.yaml import SourceMap, value_at
from ._content import Page
from ._context import RenderContext
from ._elements import TEMPLATE_ONLY_NAMES, Element
from ._frontmatter import FrontmatterError, read_frontmatter
from .exceptions import PageError, WebsiteError

# the syntax of theme templates
JINJA_OPTIONS: dict[str, Any] = {
    # automata's own copy, since smartconfig 0.6.0 no longer exports one
    "undefined": StrictUndefined,
    "variable_start_string": "${",
    "variable_end_string": "}",
    "block_start_string": "{%",
    "block_end_string": "%}",
}

# the syntax of pages: that of theme templates, but without comments, which
# are turned off by giving them delimiters no page has. A page is full of {#
# (a MathJax macro's {#1}, a heading id {#intro}), and a {# ... #} comment
# would silently delete the text in between
PAGE_JINJA_OPTIONS: dict[str, Any] = {
    **JINJA_OPTIONS,
    "comment_start_string": "\x00{#",
    "comment_end_string": "#}\x00",
}

# a comment in a theme template, as the theme's syntax reads it
_THEME_COMMENT = re.compile(r"\{#(.*?)#\}", re.DOTALL)


class _PageLoader(jinja2.BaseLoader):
    """The theme's templates, written in the syntax of pages.

    Pages can include and import the theme's templates (macros, say). A
    template a page loads is read with the page's syntax, in which comments
    are off, so this rewrites the theme template's comments with the page's
    comment delimiters.

    """

    def __init__(self, loader: jinja2.BaseLoader):
        self.loader = loader

    def get_source(self, environment, template):
        source, filename, uptodate = self.loader.get_source(environment, template)
        source = _THEME_COMMENT.sub(
            lambda m: f"\x00{{#{m[1]}#}}\x00",
            source,
        )
        return source, filename, uptodate

    def list_templates(self):
        return self.loader.list_templates()


def _create_page_environment(
    jinja_environment: jinja2.Environment,
) -> jinja2.Environment:
    """The environment pages are rendered in: the page syntax, with the
    theme's templates (of *jinja_environment*) available to include and
    import."""
    assert jinja_environment.loader is not None
    return Environment(
        loader=_PageLoader(jinja_environment.loader), **PAGE_JINJA_OPTIONS
    )


def _interpolate(
    content: str,
    context: RenderContext,
    page_environment: jinja2.Environment | None = None,
) -> str:
    """Uses Jinja2 to interpolate content with the given rendering context.

    The content is a page, written in the page syntax; *page_environment*
    gives it the theme's templates to include and import.

    """
    if page_environment is None:
        page_environment = Environment(**PAGE_JINJA_OPTIONS)
    return page_environment.from_string(content).render(**context.to_dict())


class NamedDictLoader(jinja2.DictLoader):
    """A DictLoader that gives each template its name as its filename.

    Jinja reports errors in a template at its filename, so this lets error
    messages name the theme template and line.

    """

    def get_source(self, environment, template):
        source, _, uptodate = super().get_source(environment, template)
        return source, template, uptodate


def template_line(
    traceback: Any, filenames: Container[str], outermost: bool = False
) -> tuple[str, int] | None:
    """The template and line at which a Jinja rendering error occurred.

    Jinja rewrites tracebacks so that frames in template code have the
    template's filename and line. This returns the innermost (or outermost)
    such frame whose filename is in *filenames*, or None if there is none.

    """
    found = None
    while traceback is not None:
        filename = traceback.tb_frame.f_code.co_filename
        if filename in filenames:
            found = (filename, traceback.tb_lineno)
            if outermost:
                break
        traceback = traceback.tb_next
    return found


def _create_jinja_environment(templates: dict[str, str]) -> jinja2.Environment:
    """Create a Jinja2 environment from a dictionary of templates."""
    return Environment(loader=NamedDictLoader(templates), **JINJA_OPTIONS)


def _load_materials(
    materials_directory_path: pathlib.Path,
) -> Universe[ExportedArtifact]:
    """Loads the materials from the given path."""
    materials_json_path = materials_directory_path / "materials.json"

    if not materials_directory_path.exists():
        raise WebsiteError(
            f'Materials directory not found at "{materials_directory_path}".'
        )

    if not materials_json_path.exists():
        raise WebsiteError(f'materials.json not found at "{materials_json_path}".')

    return cast(
        Universe[ExportedArtifact], deserialize(materials_json_path.read_text())
    )


def _write_files(
    files: Mapping[str, str | bytes | Traversable],
    build_directory: pathlib.Path,
) -> None:
    """Write files to the build directory, keyed by their path in it.

    A str is written as text and bytes as they are; anything else (a
    Traversable, or a pathlib.Path) is a file whose bytes are copied.

    """
    for relative_path, content in files.items():
        output_path = build_directory / relative_path
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if isinstance(content, bytes):
            output_path.write_bytes(content)
        elif isinstance(content, str):
            output_path.write_text(content)
        else:
            output_path.write_bytes(content.read_bytes())


def _path_in_site(key: str, kind: str, example: str) -> str:
    """The normalized path of *key*, a path in the site that an extension or
    hook adds a *kind* ("page" or "file") at.

    Raises
    ------
    WebsiteError
        If *key* isn't a relative path inside the site.

    """
    path = posixpath.normpath(key)
    if key.startswith("/") or path == ".." or path.startswith("../"):
        raise WebsiteError(
            f'The {kind} "{key}" added by an extension or hook isn\'t a relative '
            f"path inside the site. Give a path like {example}, relative to the "
            f"site's root."
        )
    return path


def _extra_pages(pages: dict[str, str]) -> dict[str, Page]:
    """The pages added by extensions and hooks, keyed by output path.

    Each key is the page's path in the site as if it were a file in the
    content directory: ``notes/about.md`` is rendered as Markdown to
    ``notes/about.html``, and ``notes/about.html`` is not rendered as Markdown.

    Raises
    ------
    WebsiteError
        If a key isn't a relative path inside the site, or doesn't end in .md
        or .html, or two keys would become the same page.

    """
    result: dict[str, Page] = {}
    keys: dict[str, str] = {}  # the key each output path came from
    for key in sorted(pages):
        path = _path_in_site(key, "page", "notes/about.md")
        stem, suffix = posixpath.splitext(path)
        if suffix.lower() not in (".md", ".html"):
            raise WebsiteError(
                f'The page "{key}" added by an extension or hook doesn\'t end in '
                f".md or .html. Add other files as static files "
                f"(an extension's static_files, or bytes in extra_content)."
            )
        output = stem + ".html"
        if output in keys:
            raise WebsiteError(
                f'The pages "{keys[output]}" and "{key}" added by extensions or '
                f'hooks would both become "{output}". Remove or rename one of '
                f"them."
            )
        keys[output] = key
        result[output] = Page(pages[key], markdown=suffix.lower() == ".md")
    return result


def _page_base_path(base_path: str, page_path: str) -> str:
    """The base path to use in the page at *page_path* (relative to the site).

    An absolute base path (``/`` or ``/course/``) or a URL is the same on every
    page. A relative one (e.g. ``.``) is relative to the site's root, so a page
    in a subdirectory reaches it through ``..``.
    """
    if base_path.startswith("/") or "://" in base_path:
        return base_path
    depth = page_path.count("/")
    return posixpath.normpath(posixpath.join(*([".."] * depth), base_path))


# a URL that isn't a path in the site: one with a scheme (http:, mailto:, any
# case), or a protocol-relative one (//host/...)
_ABSOLUTE_URL = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|//)")


def _create_url_for(base_path: str) -> Callable[[str], str]:
    """Create a url_for function that respects the site's base path.

    A URL with a scheme (``https:``, ``mailto:``, ...) or a protocol-relative
    one (``//host/...``) is returned unchanged.

    """

    def url_for(path: str) -> str:
        if _ABSOLUTE_URL.match(path):
            return path
        return f"{base_path.rstrip('/')}/{path.lstrip('/')}"

    return url_for


class _BoundElement:
    """An element instance whose configuration defaults to its configured value.

    Calling it without a configuration uses ``website.elements.<name>``, or an
    empty configuration if none is set. Calling it with a configuration uses that
    configuration alone; the configured value is ignored.

    """

    def __init__(
        self,
        name: str,
        element: Element,
        configured: smartconfig.types.Configuration | None,
        config_source_map: SourceMap | None = None,
        configured_resolved: bool = False,
    ):
        self.name = name
        self.element = element
        self.configured = configured
        self.config_source_map = config_source_map
        # whether *configured* is already resolved against the element's schema
        # (as Automata does when it reads automata.yaml)
        self.configured_resolved = configured_resolved

    def __call__(self, *args: smartconfig.types.Configuration) -> str:
        if len(args) > 1:
            raise WebsiteError(
                f"elements.{self.name} takes at most one argument (its "
                f"configuration), but was given {len(args)}."
            )
        config = args[0] if args else None
        key = ("website", "elements", self.name)

        # where the configuration came from, as a prefix for error messages
        note = ""
        source_map = None
        resolved = False
        if config is not None:
            where = f"the configuration passed to elements.{self.name}"
            prefix: tuple = ()
            if self.configured is not None:
                note = (
                    f" ({format_keypath(key)} is ignored when a configuration is "
                    f"passed.)"
                )
        else:
            where = None
            prefix = key
            # the configuration is in automata.yaml (or a file it includes)
            source_map = self.config_source_map
            if self.configured is not None:
                config = self.configured
                resolved = self.configured_resolved
            else:
                config = {}
                note = (
                    f" ({format_keypath(key)} is not set, and the page passed no "
                    f"configuration.)"
                )

        # errors are located where the configuration is written: under
        # website.elements.<name> in automata.yaml (or a file it includes), or
        # within the configuration a page passed
        location = located(prefix=prefix, source_map=source_map)
        try:
            with location:
                try:
                    # an element renders a resolved configuration. A
                    # configuration passed in a page is resolved here; one from
                    # website.elements may already be, and isn't resolved again
                    # (which would evaluate a ${ in its values a second time).
                    # Without a schema (only for an element given to render()
                    # directly: Automata requires one, see element_schemas) the
                    # configuration is used as it is
                    schema = getattr(self.element, "schema", None)
                    if not resolved and schema is not None:
                        config = resolve(config, schema)
                    return self.element.render(config)
                except jinja2.TemplateNotFound as e:
                    raise WebsiteError(
                        f'The element "{self.name}" renders the template '
                        f'"{e.name}", but neither the theme nor an extension '
                        f"provides it."
                    ) from None
                except smartconfig.exceptions.ResolutionError as e:
                    # the templates of a resolved configuration were made when
                    # automata.yaml was read, so a TemplateError's keypath is
                    # already from its root (website.elements.<name>...)
                    from_root = resolved and isinstance(e, TemplateError)
                    keypath = location.keypath(e.keypath, from_root)
                    # explained as in automata.yaml, except that a page writes
                    # a template as {"__template__": ...}, not with !template
                    if source_map is not None:
                        written = source_map.value_at(keypath)
                    else:
                        written = value_at(config, e.keypath)
                    reason = explain(
                        e,
                        keypath,
                        written,
                        deferred_names=TEMPLATE_ONLY_NAMES,
                        line_of=location.line_of,
                        in_page=where is not None,
                    )
                    raise ConfigError(reason, e.keypath, from_root=from_root) from None
        except ConfigError as e:
            message = str(e) if where is None else f"{where}: {e}"
            raise WebsiteError(message + note) from None
        except smartconfig.exceptions.Error as e:
            raise WebsiteError(
                f'Invalid configuration for element "{self.name}": {e}{note}'
            ) from e


def _copy_materials_to_build(
    materials_directory: pathlib.Path,
    build_directory: pathlib.Path,
    materials_directory_name: str,
) -> None:
    """Copy the materials directory to the build directory."""
    materials_output_path = build_directory / materials_directory_name

    if materials_directory.resolve() != materials_output_path.resolve():
        materials_output_path.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            materials_directory,
            materials_output_path,
            dirs_exist_ok=True,
        )


def _render_page(
    page: Page,
    path: pathlib.Path,
    jinja_environment: jinja2.Environment,
    context: RenderContext,
    markdown_renderer: Callable[[str], str] | None = None,
    bind_elements: Callable[[RenderContext], dict[str, Callable[..., str]]]
    | None = None,
    page_environment: jinja2.Environment | None = None,
) -> str:
    """Renders page content to HTML.

    *context* is the page's render context without its frontmatter, which is
    read here. *bind_elements* gives the elements bound to the page's context
    once it has the frontmatter (without it, *context*'s elements are kept).
    *page_environment* is the environment the page is interpolated in (see
    :func:`_create_page_environment`).

    Errors are raised as :class:`PageError` naming *path* and, where known,
    the line of the page or of the theme template.

    """
    base_path = page.source.parent if page.source is not None else None
    try:
        frontmatter, content = read_frontmatter(
            page.content, base_path=base_path, vars=context.vars, course=context.course
        )
    except FrontmatterError as e:
        raise PageError(e.message, path, e.line) from e
    except Exception as e:
        raise PageError(str(e), path) from e

    # lines before the content (the frontmatter), so that errors give the line of
    # the file rather than of the content
    offset = page.content[: len(page.content) - len(content)].count("\n")

    # create a new context with the frontmatter, and bind the elements to it,
    # so that they (and their template fields) see the page's frontmatter
    context = dataclasses.replace(context, frontmatter=frontmatter)
    if bind_elements is not None:
        context.elements = bind_elements(context)

    # interpolate variables in the content
    try:
        rendered_content = _interpolate(content, context, page_environment)
    except jinja2.TemplateSyntaxError as e:
        raise PageError(e.message or str(e), path, e.lineno + offset) from e
    except Exception as e:
        # the page is the outermost template; elements render their own inside it
        where = template_line(e.__traceback__, {"<template>"}, outermost=True)
        line = where[1] + offset if where is not None else None
        raise PageError(str(e), path, line) from e

    # render markdown to HTML if a markdown renderer is provided
    if markdown_renderer is not None:
        rendered_content = markdown_renderer(rendered_content)

    base_url_path = context.base_path
    if not base_url_path.endswith("/"):
        base_url_path = f"{base_url_path}/"

    template_name = context.frontmatter.template
    if template_name not in jinja_environment.list_templates():
        raise WebsiteError(f'Template "{template_name}" not found.')

    try:
        return jinja_environment.get_template(template_name).render(
            **context.to_dict(),
            base_url_path=base_url_path,
            content=rendered_content,
        )
    except jinja2.TemplateSyntaxError as e:
        message = f"template {e.name}, line {e.lineno}: {e.message}"
        raise PageError(message, path) from e
    except Exception as e:
        where = template_line(e.__traceback__, jinja_environment.list_templates())
        message = str(e)
        if where is not None:
            message = f"template {where[0]}, line {where[1]}: {message}"
        raise PageError(message, path) from e


def _fix_artifact_paths(
    materials: Universe[ExportedArtifact],
    url_for: Callable[[str], str],
) -> None:
    """Fixes artifact paths so that they take into account the website's base path."""
    for collection in materials.collections.values():
        for publication in collection.publications.values():
            for artifact in publication.artifacts.values():
                # a path, so its segments are percent-encoded: a file named
                # with # or ? would otherwise end the link's path
                artifact.path = url_for(urllib.parse.quote(str(artifact.path)))


def _process_pages(
    pages: dict[str, str | Page],
    build_directory: pathlib.Path,
    jinja_environment: jinja2.Environment,
    context_for: Callable[[str], RenderContext],
    render_markdown: Callable[[str], str],
    bind_elements: Callable[[RenderContext], dict[str, Callable[..., str]]]
    | None = None,
) -> None:
    """Process page content and write rendered HTML to the build directory.

    Each page is interpolated, rendered as Markdown, and wrapped in a template,
    except that a page read from an ``.html`` file isn't rendered as Markdown
    (which would mangle it: an HTML block ends at a blank line, and an indented
    line after it would become code). Pages without a source file (such as
    extensions' pages) are rendered as Markdown. Keys are output paths (should
    end in ``.html``). *context_for* gives the render context for a page's
    output path, without its frontmatter; *bind_elements* binds the elements
    to the page's context once it has its frontmatter.

    """
    page_environment = _create_page_environment(jinja_environment)
    for relative_path, page in pages.items():
        output_path = build_directory / relative_path
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if isinstance(page, str):
            page = Page(page)
        # errors name the source file, or the output path of pages without one
        path = page.source or pathlib.Path(relative_path)

        try:
            rendered = _render_page(
                page,
                path,
                jinja_environment,
                context_for(relative_path),
                markdown_renderer=render_markdown if page.is_markdown else None,
                bind_elements=bind_elements,
                page_environment=page_environment,
            )
        except PageError:
            raise
        except Exception as e:
            raise PageError(str(e), path) from e

        output_path.write_text(rendered)


def render(
    build_directory: pathlib.Path,
    materials_directory: pathlib.Path,
    pages: Mapping[str, str | Page] | None = None,
    static_content: dict[str, str | bytes] | None = None,
    vars: dict[str, Any] | None = None,
    course: dict[str, Any] | None = None,
    current_time: datetime.datetime | None = None,
    render_markdown: Callable[[str], str] = markdown_util.render,
    hooks: RenderHooks | None = None,
    base_path: str = "/",
    materials_directory_name: str = "materials",
    element_configs: dict[str, smartconfig.types.Configuration] | None = None,
    config_source_map: SourceMap | None = None,
    theme: Extension | None = None,
    extensions: Sequence[Extension] = (),
    materials: Universe[ExportedArtifact] | None = None,
    element_configs_resolved: bool = False,
):
    """Generates a static website from course materials.

    The theme and extensions contribute website inputs (templates, static
    files, elements, pages), combined by
    :func:`automata.extensions.website_inputs`. The generation pipeline
    renders pages with these inputs and produces the final website.

    Parameters
    ----------
    build_directory : pathlib.Path
        Path to the output directory.
    materials_directory : pathlib.Path
        The path to the directory containing the exported materials. Its
        ``materials.json`` is read unless *materials* is given.
    pages : Mapping[str, str | Page], optional
        Pre-loaded page content. Keys are output paths (e.g.,
        ``"index.html"``). Values are page content (Markdown or HTML).
        All pages are rendered as Markdown, interpolated, and wrapped
        in a template.
    static_content : dict[str, str | bytes], optional
        Pre-loaded static content. Keys are output paths; values are
        string or bytes content written directly to the build directory.
    vars : dict[str, Any], optional
        A dictionary of variables to be used during rendering.
    current_time : datetime.datetime, optional
        The current date and time to be used during rendering.
    render_markdown : Callable[[str], str], optional
        A function that converts markdown content to HTML.
    hooks : RenderHooks, optional
        Hooks instance. If given, the hooks of *theme* and *extensions* should
        already be registered on it; they are not registered again. If
        omitted, a :class:`automata.hooks.Hooks` is created and their hooks
        are registered on it; their hooks for steps other than rendering are
        never called.
    base_path : str, optional
        URL base path for the site (default ``"/"``).
    materials_directory_name : str, optional
        Name of the materials subdirectory in the build directory
        (default ``"materials"``).
    element_configs : dict[str, Configuration], optional
        Configurations for elements, keyed by element name. An element called
        without a configuration uses its entry here (or an empty configuration
        if it has none).
    config_source_map : SourceMap, optional
        The source map of the file the element configurations were read from
        (``automata.yaml``, keyed from its root), used to give the file and line
        of element configuration errors.
    theme : Extension, optional
        The site's theme, available in templates as ``theme``.
    extensions : Sequence[Extension], optional
        The site's other extensions, whose website inputs override the
        theme's, and those of the extensions before them. These and the theme
        are available in templates as ``extensions``, keyed by name.
    materials : Universe[ExportedArtifact], optional
        The exported materials to render with, in place of reading
        ``materials.json`` from *materials_directory*. It is not modified.
    element_configs_resolved : bool, optional
        Whether *element_configs* are already resolved against their elements'
        schemas, as :class:`automata.Automata` resolves ``website.elements``
        when it reads ``automata.yaml``; if so, an element called without a
        configuration does not resolve its configured one again. A
        configuration passed in a page is resolved either way. Default False.

    """
    # set default values for optional parameters
    pages = pages or {}
    static_content = static_content or {}
    vars = vars or {}
    element_configs = element_configs or {}
    current_time = current_time or now()
    loaded = [ext for ext in (theme, *extensions) if ext is not None]
    if hooks is None:
        # a full Hooks, so that an extension's hooks for other steps register
        # (and are never called here)
        hooks = Hooks()
        apply_extensions(loaded, hooks)

    # gather website inputs from the theme and extensions
    inputs = website_inputs(loaded)

    if "page.html" not in inputs.templates:
        raise WebsiteError('No extension provided a "page.html" template.')

    unknown_elements = sorted(set(element_configs) - set(inputs.elements))
    if unknown_elements:
        raise WebsiteError(
            f"website.elements configures unknown element(s): "
            f"{', '.join(unknown_elements)}. "
            f"Available elements: {', '.join(sorted(inputs.elements)) or 'none'}."
        )

    # run on_render_extra_pages hooks
    pre_args = hooks.on_render_extra_pages(
        RenderExtraPagesHookArgs(build_directory=build_directory, extra_content=None)
    )

    # collect extra pages from extensions and on_render_extra_pages hooks
    extra_pages = dict(inputs.pages)
    for key, value in (pre_args.extra_content or {}).items():
        if isinstance(value, str):
            extra_pages[key] = value
        elif isinstance(value, (bytes, pathlib.Path)):
            _path_in_site(key, "file", "images/logo.png")
        else:
            raise WebsiteError(
                f'An on_render_extra_pages hook added "{key}" as a '
                f"{type(value).__name__}. Extra content must be a str (a page, "
                f"for a .md or .html path), bytes, or a pathlib.Path (a file to "
                f"copy)."
            )
    # the course's own pages override those
    all_pages = {**_extra_pages(extra_pages), **pages}

    # set up jinja environment and write extension static files
    jinja_environment = _create_jinja_environment(inputs.templates)
    _write_files(inputs.static_files, build_directory)
    # and the binary extra content (bytes, and files to copy) from
    # on_render_extra_pages hooks; the course's pages and static files are
    # written after these, and so override them, as its pages override
    # extensions' pages
    _write_files(
        {
            key: value
            for key, value in (pre_args.extra_content or {}).items()
            if not isinstance(value, str)
        },
        build_directory,
    )

    # load materials. Their artifact paths are rewritten for each page's base
    # path, so the given materials are copied rather than modified
    if materials is None:
        materials = _load_materials(materials_directory)

    # a render context for each base path (one, unless the base path is
    # relative, in which case it depends on the depth of the page). It has no
    # frontmatter or elements: each page's context adds its frontmatter, and
    # the elements are bound to that (see bind_elements)
    contexts: dict[str, RenderContext] = {}

    def bind_elements(context: RenderContext) -> dict[str, Callable[..., str]]:
        """The elements, bound to a page's *context*."""
        return {
            name: _BoundElement(
                name,
                element(jinja_environment, context),
                element_configs.get(name),
                config_source_map,
                element_configs_resolved,
            )
            for name, element in inputs.elements.items()
        }

    def context_for(page_path: str) -> RenderContext:
        page_base_path = _page_base_path(base_path, page_path)
        if page_base_path not in contexts:
            url_for = _create_url_for(page_base_path)
            page_materials = copy.deepcopy(materials)
            _fix_artifact_paths(page_materials, url_for)
            context = RenderContext(
                materials=page_materials,
                url_for=url_for,
                current_time=current_time,
                vars=vars,
                course=course if course is not None else {},
                base_path=page_base_path,
                theme=theme,
                extensions=all_extensions(loaded),
            )
            contexts[page_base_path] = context
        return contexts[page_base_path]

    # process pages and static content
    _process_pages(
        all_pages,
        build_directory,
        jinja_environment,
        context_for,
        render_markdown,
        bind_elements,
    )
    _write_files(static_content, build_directory)

    # finalize build
    _copy_materials_to_build(
        materials_directory, build_directory, materials_directory_name
    )
    hooks.on_render_post(RenderPostHookArgs(build_directory=build_directory))
