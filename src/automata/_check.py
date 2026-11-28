"""Checking a project for problems, without building anything."""

from __future__ import annotations

import dataclasses
import datetime
from typing import TYPE_CHECKING, Any

import jinja2

from ._status import artifact_state
from .builtin.elements import Schedule
from .builtin.elements._schedule import config_problems
from .config import CONFIGURATION_FILENAME, course_variables
from .exceptions import Error
from .extensions import WebsiteInputs, website_inputs
from .util.resolution import ConfigError, local_time, located
from .website import Page, load_content_directory
from .website._frontmatter import FrontmatterError, read_frontmatter
from .website._render import PAGE_JINJA_OPTIONS

if TYPE_CHECKING:
    from ._automata import Automata


@dataclasses.dataclass
class Problem:
    """A problem found by :meth:`automata.Automata.check`.

    Attributes
    ----------
    area : str
        What has the problem: ``"configuration"`` (in a schedule configured
        in ``website.elements``: a ``week_order`` that isn't one of the
        choices, or an event, announcement or
        ``no_primary_activities_messages`` entry in none of its weeks),
        ``"materials"``, ``"pages"``, ``"templates"``, or
        ``"publish"``. (Other problems in ``website.elements`` are found when
        the project is read, like any in ``automata.yaml``.)
    message : str
        The problem, as the command that would fail on it reports it.

    """

    area: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        """The problem as JSON-ready data."""
        return {"area": self.area, "message": self.message}


def run_checks(project: Automata, current_time: datetime.datetime) -> list[Problem]:
    """Every problem in *project* that the checks find (see Automata.check)."""
    problems = _check_materials(project, local_time(current_time))
    inputs = website_inputs([project.theme, *project.extensions])
    problems += _check_schedules(project, inputs)
    problems += _check_pages(project)
    problems += _check_templates(inputs)
    problems += _check_publish(project)
    return problems


# materials ============================================================================


def _check_materials(
    project: Automata, current_time: datetime.datetime
) -> list[Problem]:
    """Problems in the collections and publications, and released artifacts
    without their file (which would fail the build)."""
    errors: list[Error] = []
    discovered = project._discover(hooks=None, errors=errors)
    # (sorted, so they are in the order of their files)
    problems = sorted(
        (Problem("materials", str(e)) for e in errors), key=lambda p: p.message
    )

    for collection_key, collection in discovered.collections.items():
        for publication_key, publication in collection.publications.items():
            for artifact_key, artifact in publication.artifacts.items():
                missing = artifact_state(artifact, current_time) == "missing"
                if missing and not artifact.missing_ok:
                    key = f"{collection_key}/{publication_key}/{artifact_key}"
                    path = artifact.workdir / artifact.path
                    problems.append(
                        Problem(
                            "materials",
                            f"Artifact {key} has no recipe, and its file {path} "
                            f"does not exist.",
                        )
                    )
    return problems


# schedules ============================================================================


def _check_schedules(project: Automata, inputs: WebsiteInputs) -> list[Problem]:
    """The mistakes in the schedules configured in ``website.elements`` that
    their schema doesn't catch (see ``config_problems``): building fails on
    them, or, for events in none of the weeks, doesn't show them. (A schedule
    configured in a page is checked when the page is rendered.)"""
    course = project.config.course
    problems = []
    for name, config in project.config.website.elements.items():
        element = inputs.elements.get(name)
        if not (isinstance(element, type) and issubclass(element, Schedule)):
            continue
        for keypath, message in config_problems(
            config, course.first_week_start, course.first_week_number
        ):
            try:
                with located(
                    project.path / CONFIGURATION_FILENAME,
                    ("website", "elements", name),
                    project._source_map,
                ):
                    raise ConfigError(message, keypath)
            except ConfigError as e:
                problems.append(Problem("configuration", str(e)))
    return problems


# pages ================================================================================

# the syntax of pages and templates, as rendering uses it
_ENVIRONMENT = jinja2.Environment(**PAGE_JINJA_OPTIONS)


def _check_pages(project: Automata) -> list[Problem]:
    """Problems in each page's frontmatter and template syntax."""
    website = project.config.website
    content_dir = project.path / website.content_directory
    if not content_dir.is_dir():
        return [
            Problem(
                "pages",
                f'website.content_directory "{website.content_directory}" does not '
                f"exist ({content_dir}).",
            )
        ]

    build_dir = project.path / website.build_directory
    try:
        pages, _ = load_content_directory(
            content_dir,
            build_dir / website.materials_directory_name,
            no_render_suffix=website.no_render_suffix,
            include_hidden=website.include_hidden,
        )
    except Error as e:
        return [Problem("pages", str(e))]

    problems = []
    for page in pages.values():
        problem = _check_page(
            page, project.config.vars, course_variables(project.config.course)
        )
        if problem is not None:
            problems.append(problem)
    return problems


def _check_page(
    page: Page, vars: dict[str, Any], course: dict[str, Any]
) -> Problem | None:
    """The problem in a page's frontmatter or template syntax, if any. Its
    frontmatter is read as rendering reads it, with *vars* and *course*."""
    path = page.source
    base_path = path.parent if path is not None else None
    try:
        _, content = read_frontmatter(
            page.content, base_path=base_path, vars=vars, course=course
        )
    except FrontmatterError as e:
        location = f"{path}:{e.line}" if e.line is not None else f"{path}"
        return Problem("pages", f"{location}: {e.message}")
    except Error as e:
        return Problem("pages", f"{path}: {e}")

    try:
        _ENVIRONMENT.parse(content)
    except jinja2.TemplateSyntaxError as e:
        # lines before the content (the frontmatter), so lines are the file's
        offset = page.content[: len(page.content) - len(content)].count("\n")
        return Problem("pages", f"{path}:{e.lineno + offset}: {e.message}")
    return None


# templates ============================================================================


def _check_templates(inputs: WebsiteInputs) -> list[Problem]:
    """Syntax errors in the templates the theme and extensions provide."""
    problems = []
    for name in sorted(inputs.templates):
        try:
            _ENVIRONMENT.parse(inputs.templates[name])
        except jinja2.TemplateSyntaxError as e:
            problems.append(
                Problem("templates", f"template {name}, line {e.lineno}: {e.message}")
            )
    return problems


# publishing ===========================================================================


def _check_publish(project: Automata) -> list[Problem]:
    """Problems in the publish targets: their shape, their strategy, and the
    options in their config, if the strategy can check them."""
    strategies = project.strategies
    problems = []
    for name, entry in project.config.publish.items():
        try:
            check_publish_target(name, entry)
        except Error as e:
            problems.append(Problem("publish", str(e)))
            continue
        strategy = entry["strategy"]
        if strategy not in strategies:
            available = ", ".join(sorted(strategies)) or "(none)"
            problems.append(
                Problem(
                    "publish",
                    f"publish.{name}: Unknown publish strategy: {strategy!r}. "
                    f"Available: {available}",
                )
            )
            continue
        check = strategies[strategy].check
        if check is not None:
            try:
                check(entry.get("config", {}))
            except Error as e:
                problems.append(Problem("publish", f"publish.{name}: {e}"))
    return problems


def check_publish_target(name: str, entry: Any) -> None:
    """Check the shape of one publish target, naming it in any error."""
    where = f"publish.{name}"
    if not isinstance(entry, dict):
        raise Error(
            f'{where} must be a mapping with "strategy" and "config" keys, not '
            f"{entry!r}."
        )
    for key in entry:
        if key not in ("strategy", "config"):
            raise Error(
                f'{where} has unknown key "{key}" (expected "strategy" and "config").'
            )
    if not isinstance(entry.get("strategy"), str):
        raise Error(f'{where} must have a "strategy" (e.g. gh-pages or rsync).')
    if not isinstance(entry.get("config", {}), dict):
        raise Error(f"{where}.config must be a mapping.")
