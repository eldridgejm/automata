"""Public API for working with an automata project."""

import contextlib
import datetime
import functools
import re
import shutil
import tempfile
import zipfile
import zoneinfo
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, ParamSpec, TypeVar, cast

from . import constants, materials
from ._calendar import Calendar, make_calendar
from ._check import Problem, run_checks
from ._init import create_project
from ._status import Status, make_status
from .config import (
    CONFIGURATION_FILENAME,
    Config,
    course_timezone,
    course_variables,
    is_ignored,
    load_extensions,
    read_config_with_source_map,
)
from .exceptions import Error
from .extensions import Extension, apply_extensions
from .hooks import (
    Hooks,
    PublisherRegistryArgs,
    PublishPostHookArgs,
    PublishPreHookArgs,
    RenderPreHookArgs,
    WebsiteInputs,
)
from .materials import (
    BuiltArtifact,
    ExportedArtifact,
    UnbuiltArtifact,
    Universe,
)
from .materials._filter import ArtifactType, Predicate
from .publish import PublishResult, supports_dry_run
from .publish import registry as publish_registry
from .util.resolution import local_time, now, times_in
from .util.yaml import SourceMap
from .website import element_schemas, load_content_directory
from .website import render as _website_render

_P = ParamSpec("_P")
_R = TypeVar("_R")


def _in_course_time(
    method: Callable[_P, _R],
) -> Callable[_P, _R]:
    """Run an Automata method with times read and compared in the course's time
    zone (see :func:`automata.util.resolution.times_in`)."""

    @functools.wraps(method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        self = cast("Automata", args[0])
        with times_in(self.timezone):
            return method(*args, **kwargs)

    return wrapper


class Automata:
    """A handle to an automata project.

    The constructor reads the project configuration and loads extensions.
    Individual pipeline steps are exposed as stateless methods that take
    input and return output. The :meth:`build` convenience method runs
    the full pipeline, and :meth:`publish` runs it and then deploys.

    Parameters
    ----------
    path : Path | None
        Path to the project directory (must contain ``automata.yaml``).
        If *None*, uses the current working directory.

    Examples
    --------
    Full pipeline::

        project = Automata()
        project.build()

    Step by step::

        project = Automata()
        project.clean()
        materials = project.discover()
        materials = project.build_materials(materials)
        materials = project.export_materials(materials)
        project.render_website(materials)

    """

    def __init__(self, path: Path | None = None):
        if path is None:
            path = Path.cwd()
        config_path = path / CONFIGURATION_FILENAME
        if not config_path.is_file():
            raise Error(
                f"No {CONFIGURATION_FILENAME} found in {path.absolute()}. The project "
                f"directory must contain {CONFIGURATION_FILENAME}."
            )
        self.path: Path = path
        self.config: Config
        # the line of each keypath in automata.yaml (and the files it includes),
        # for errors found after the configuration is read
        self.source_map: SourceMap
        # automata.yaml is read twice: website.elements is resolved against the
        # elements' schemas, which are known only once the theme and extensions
        # (configured by the rest of it) are loaded. The first pass leaves
        # website.elements as written
        self.config, self.source_map = read_config_with_source_map(config_path)
        # the course's time zone: times are read and compared in it
        self.timezone: zoneinfo.ZoneInfo = course_timezone(self.config.course)
        self.theme: Extension
        self.extensions: list[Extension]
        self.hooks: Hooks = Hooks()
        with times_in(self.timezone):
            self.theme, self.extensions = load_extensions(
                self.config, cwd=path, source_map=self.source_map
            )
            apply_extensions([self.theme, *self.extensions], self.hooks)
            # the second pass, in the course's time zone (like any reading of
            # times), resolves website.elements, whether or not a page uses them
            elements = self.hooks.on_render_collect(WebsiteInputs()).elements
            self.config, self.source_map = read_config_with_source_map(
                config_path, element_schemas=element_schemas(elements)
            )

    def course_time(self, when: datetime.datetime | None = None) -> datetime.datetime:
        """*when* (default: now) as a naive time in the course's time zone.

        A time without an offset is taken to be in the course's time zone
        already; one with an offset is converted to it.
        """
        with times_in(self.timezone):
            return now() if when is None else local_time(when)

    @classmethod
    def init(cls, path: Path | None = None) -> "Automata":
        """Create a new project in the directory *path* (default: the current
        directory), and return it.

        Creates an ``automata.yaml`` and a ``website`` directory with the
        website's pages and schedule. Nothing already in *path* is changed.

        Raises :class:`~automata.exceptions.Error`, writing nothing, if *path*
        already has an ``automata.yaml`` or a ``website``, or is inside another
        project.
        """
        if path is None:
            path = Path.cwd()
        create_project(path)
        return cls(path)

    # --- full pipeline ---

    @_in_course_time
    def build(
        self, current_time: datetime.datetime | None = None, verbose: bool = False
    ) -> None:
        """Run the full pipeline and produce the site in the build directory.

        Cleans the build directory (if ``website.clean_build_directory`` is
        true), then runs :meth:`discover`, :meth:`build_materials`,
        :meth:`export_materials`, and :meth:`render_website`.

        Parameters
        ----------
        current_time : datetime.datetime | None
            The current time for release-time checks and scheduling.
            If *None*, uses the system time.
        verbose : bool
            If true, recipes' output goes to the terminal as they run, rather
            than being captured (and shown only if a recipe fails).

        """
        current_time = self.course_time(current_time)
        if self.config.website.clean_build_directory:
            self.clean()
        discovered = self.discover()
        built = self.build_materials(
            discovered, current_time=current_time, verbose=verbose
        )
        exported = self.export_materials(built)
        self.render_website(exported, current_time=current_time)

    def clean(self) -> None:
        """Empty the build directory, keeping top-level dot-entries.

        Called by :meth:`build` when ``website.clean_build_directory`` is
        true (the default), so that the build directory holds only what the
        current build produces. Entries whose names start with a dot (such as
        ``.git``) are kept.

        Raises
        ------
        automata.exceptions.Error
            If the build directory is, or contains, the project root or the
            content directory; lies outside the project or inside the content
            directory; contains an ``automata.yaml`` file or course materials
            (a ``collection.yaml`` or ``publication.yaml``); or is, contains, or
            lies inside a directory extension. Materials files that export
            copied into the build directory (beside its ``materials.json``)
            don't count. Nothing is deleted in that case.

        """
        build_dir = (self.path / self.config.website.build_directory).resolve()
        project_dir = self.path.resolve()
        content_dir = (self.path / self.config.website.content_directory).resolve()

        problem = None
        if project_dir.is_relative_to(build_dir):
            problem = "is or contains the project directory"
        elif not build_dir.is_relative_to(project_dir):
            problem = "is outside the project directory"
        elif content_dir.is_relative_to(build_dir):
            problem = "is or contains the content directory"
        elif build_dir.is_relative_to(content_dir):
            problem = "is inside the content directory"
        elif (build_dir / CONFIGURATION_FILENAME).exists():
            problem = f"contains an {CONFIGURATION_FILENAME} file"
        elif any(
            build_dir.is_relative_to(extension) or extension.is_relative_to(build_dir)
            for extension in self._extension_directories()
        ):
            problem = "is, contains, or is inside an extension directory"
        elif _holds_materials(
            build_dir, exported=build_dir / self.config.website.materials_directory_name
        ):
            problem = (
                f"contains course materials (a {constants.COLLECTION_FILE} or "
                f"{constants.PUBLICATION_FILE} file)"
            )

        if problem is not None:
            raise Error(
                f'Refusing to clean build_directory "{build_dir}": it {problem}. '
                f"Change website.build_directory, or set "
                f"website.clean_build_directory to false."
            )

        if not build_dir.is_dir():
            return

        for entry in build_dir.iterdir():
            if entry.name.startswith("."):
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()

    def serve(
        self,
        port: int = 8000,
        current_time: datetime.datetime | None = None,
        verbose: bool = False,
        echo: Callable[[str], None] = print,
        open_browser: bool = True,
        jobs: int | None = None,
    ) -> None:
        """Build the site, serve it locally (opening it in a browser), and
        rebuild it when files change, until interrupted (with Ctrl-C).

        Served pages reload themselves after each rebuild, and show the error
        if one fails (the last good build is still served). A changed page only
        re-renders the website; any other change (to ``automata.yaml``, the
        materials, or a deleted page) reloads the project and builds it all.
        The site is served under ``website.base_path``, if it is absolute.

        Parameters
        ----------
        port : int
            The port to serve on, at 127.0.0.1.
        current_time : datetime.datetime | None
            The time to build for. If *None*, the time of each build.
        verbose : bool
            If true, recipes' output goes to the terminal as they run.
        echo : Callable[[str], None]
            Reports each build, and where the site is served.
        open_browser : bool
            Whether to open the site in the default browser, once it's built.
        jobs : int | None
            How many recipes to run at once, in every build (overriding
            ``build.jobs`` in ``automata.yaml``, which is read again for each
            full build). If *None*, ``build.jobs``.

        Raises
        ------
        automata.exceptions.Error
            If the port is in use.

        """
        import webbrowser

        from ._serve import serve

        serve(
            self.path,
            port,
            current_time,
            verbose,
            echo,
            open_url=webbrowser.open if open_browser else None,
            jobs=jobs,
        )

    @_in_course_time
    def publish(
        self,
        target: str | None = None,
        *,
        dry_run: bool = False,
        current_time: datetime.datetime | None = None,
        verbose: bool = False,
    ) -> dict[str, PublishResult]:
        """Run the full pipeline and deploy the built site.

        Checks the target and strategy names, calls :meth:`build`, then invokes
        the configured publish strategy (or strategies). What a strategy can do
        without the built site is started before building, and done while the
        site builds: the gh-pages and git strategies check their config and
        fetch the branch they publish to (errors in the config are raised
        before building; errors fetching, after, when the target is published
        to).

        For a dry run, nothing is published: each target's strategy does
        everything a publish does short of publishing (the gh-pages and git
        strategies prepare the commit, but don't make or push it; rsync runs
        with ``--dry-run``), and reports the files it would add, modify, or
        delete. The publish hooks aren't fired.

        Parameters
        ----------
        target : str | None
            Name of a specific publish target to run. If *None*, all
            configured targets are run in order.
        dry_run : bool
            Say what publishing would change, without publishing.
        current_time : datetime.datetime | None
            The current time for release-time checks and scheduling.
            If *None*, uses the system time.
        verbose : bool
            Show each recipe's output as the site is built.

        Returns
        -------
        dict[str, PublishResult]
            For each target published to (or, for a dry run, not), in order,
            what changed: its ``changes``, or None if its strategy doesn't
            report them (it must, for a dry run).

        Raises
        ------
        automata.exceptions.Error
            If no publish configurations are present, a target or strategy is
            unknown, or, for a dry run, a target's strategy can't do one (all
            checked before building).

        """
        targets, publishers = self._publish_targets(target, dry_run=dry_run)
        build_dir = self.path / self.config.website.build_directory

        with contextlib.ExitStack() as preparations:
            # start what each strategy can do without the built site (e.g.
            # fetching the branch published to) while the site builds
            prepared = {}
            for name, entry in targets.items():
                prepare = publish_registry.preparer(publishers[name])
                if prepare is not None:
                    prepared[name] = preparations.enter_context(
                        prepare(entry.get("config", {}), self.path, dry_run=dry_run)
                    )

            self.build(current_time=current_time, verbose=verbose)

            results = {}
            for name, entry in targets.items():
                strategy_name = entry["strategy"]
                strategy_config = entry.get("config", {})
                options: dict[str, Any] = (
                    {"prepared": prepared[name]} if name in prepared else {}
                )

                if dry_run:
                    changes = publishers[name](
                        build_dir, strategy_config, self.path, dry_run=True, **options
                    )
                else:
                    self.hooks.on_publish_pre(
                        PublishPreHookArgs(
                            build_directory=build_dir, strategy=strategy_name
                        )
                    )
                    changes = publishers[name](
                        build_dir, strategy_config, self.path, **options
                    )
                    self.hooks.on_publish_post(
                        PublishPostHookArgs(
                            build_directory=build_dir, strategy=strategy_name
                        )
                    )

                results[name] = PublishResult(
                    target=name,
                    strategy=strategy_name,
                    dry_run=dry_run,
                    changes=None if changes is None else list(changes),
                )
        return results

    def _publish_targets(
        self, target: str | None, dry_run: bool
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """The targets to publish to (*target*, or all of them), and the
        strategy of each, checked before building, so that a typo fails fast;
        for a dry run, each strategy must support one."""
        if not self.config.publish:
            raise Error("No 'publish' entries found in automata.yaml.")

        for name, entry in self.config.publish.items():
            _check_publish_target(name, entry)

        if target is not None:
            if target not in self.config.publish:
                available = ", ".join(sorted(self.config.publish))
                raise Error(
                    f"Unknown publish target: {target!r}. Available: {available}"
                )
            targets = {target: self.config.publish[target]}
        else:
            targets = self.config.publish

        # check every strategy before building, so a typo fails fast
        registry_publishers = self._publishers()
        publishers = {}
        for name, entry in targets.items():
            strategy_name = entry["strategy"]
            publisher = registry_publishers.get(strategy_name)
            if publisher is None:
                available = ", ".join(sorted(registry_publishers)) or "(none)"
                raise Error(
                    f"Unknown publish strategy: {strategy_name!r}. "
                    f"Available: {available}"
                )
            if dry_run and not supports_dry_run(publisher):
                raise Error(
                    f'Publish target "{name}" can\'t do a dry run: its strategy, '
                    f'"{strategy_name}", doesn\'t support one.'
                )
            publishers[name] = publisher
        return targets, publishers

    # --- individual steps ---

    @_in_course_time
    def discover(self) -> Universe[UnbuiltArtifact]:
        """Discover materials from the project directory.

        Discovers materials from the filesystem and merges any inline
        materials defined in ``automata.yaml``. The build directory,
        directories whose names start with a dot (``.git``, ``.venv``), and
        those listed under ``ignore`` are skipped.

        Returns
        -------
        Universe[UnbuiltArtifact]
            The discovered, unbuilt materials universe.

        """
        return self._discover(hooks=self.hooks)

    @_in_course_time
    def _discover(
        self, hooks: Hooks | None, errors: list[Error] | None = None
    ) -> Universe[UnbuiltArtifact]:
        """Discover materials (see :meth:`discover`).

        *hooks* may be None, to run no discovery hooks (as :meth:`status` and
        :meth:`check` don't). If *errors* is given, an error in a collection is
        appended to it, and the collection left out, rather than raised.
        """
        # the build directory holds copies of materials (and, without cleaning,
        # stale ones), and hidden directories (.git, .venv) hold none
        build_dir = (self.path / self.config.website.build_directory).resolve()

        def skip(directory: Path) -> bool:
            return (
                directory.name.startswith(".")
                or directory.resolve() == build_dir
                or is_ignored(directory, self.path, self.config.ignore)
            )

        universe = materials.discover(
            self.path,
            skip=skip,
            vars=self.config.vars,
            course=course_variables(self.config.course),
            hooks=hooks,
            errors=errors,
        )

        if self.config.materials:
            inline = materials.discover_inline(
                self.config.materials,
                self.path,
                vars=self.config.vars,
                course=course_variables(self.config.course),
                hooks=hooks,
                source_map=self.source_map,
                errors=errors,
            )
            for key in sorted(inline.collections.keys() & universe.collections.keys()):
                error = Error(
                    f'Collection "{key}" is defined both under materials in '
                    f"{CONFIGURATION_FILENAME} and as the directory "
                    f"{self.path / key}. Rename one of them."
                )
                if errors is None:
                    raise error
                errors.append(error)
                del inline.collections[key]
            universe = inline.merge(universe)

        return universe

    @_in_course_time
    def status(self, current_time: datetime.datetime | None = None) -> Status:
        """The status of the materials: what is released and what is scheduled.

        Reports what the materials say, as of *current_time*; it doesn't look at
        any build (the site may be built and deployed elsewhere). Builds nothing
        and runs no recipes or hooks.

        Parameters
        ----------
        current_time : datetime.datetime | None
            The time to give the status for. If *None*, uses the system time.

        Returns
        -------
        Status
            Each artifact's state, the counts of each state, and the next
            releases.

        Raises
        ------
        automata.exceptions.Error
            If the materials can't be discovered.

        """
        return make_status(self._discover(hooks=None), self.course_time(current_time))

    @_in_course_time
    def calendar(
        self,
        categories: Sequence[str] | None = None,
        keys: Sequence[str] | None = None,
        start: datetime.date | None = None,
        end: datetime.date | None = None,
        week_start: str = "sunday",
        all_weeks: bool = False,
        highlight_today: bool = True,
        current_time: datetime.datetime | None = None,
    ) -> Calendar:
        """A week-by-week calendar of the dates in the materials' metadata, and
        of events.

        The ``calendar`` section of ``automata.yaml`` says, under
        ``collections``, which metadata keys' dates to show for each collection
        (e.g. ``released`` and ``due``), and, under ``events``, groups of dates
        of their own (e.g. exams and holidays), with optional labels and colors.
        Builds nothing and runs no recipes or hooks.

        Parameters
        ----------
        categories : Sequence[str] | None
            Show only these categories: collections and event groups (from the
            configuration). If None, all are shown.
        keys : Sequence[str] | None
            Show only dates under metadata keys matching one of these glob
            patterns (e.g. ``"due"``), and no events. If None, all configured
            keys and events are shown.
        start, end : datetime.date | None
            Show only dates on or after *start* and on or before *end*. By
            default, *start* is the first day of the current week.
        week_start : str
            The day weeks start on: ``"sunday"`` (the default) or ``"monday"``.
        all_weeks : bool
            Show every week, not just the current one and later ones.
        highlight_today : bool
            Whether the renderings highlight today.
        current_time : datetime.datetime | None
            The time that decides which dates are past. If *None*, uses the
            system time.

        Returns
        -------
        Calendar
            The weeks, with each day's entries. It renders with
            ``rich_table()``, ``to_html()``, and ``write_pdf(path)``.

        Raises
        ------
        automata.exceptions.Error
            If the ``calendar`` section is missing or invalid, or the materials
            can't be discovered.

        """
        return make_calendar(
            self._discover(hooks=None),
            self.config.calendar,
            self.course_time(current_time),
            vars=self.config.vars,
            categories=categories,
            keys=keys,
            start=start,
            end=end,
            week_start=week_start,
            all_weeks=all_weeks,
            highlight_today=highlight_today,
            course=course_variables(self.config.course),
            config_path=self.path / CONFIGURATION_FILENAME,
            source_map=self.source_map,
        )

    @_in_course_time
    def check(self, current_time: datetime.datetime | None = None) -> list[Problem]:
        """Check the project for problems, without building anything.

        Each check runs on its own, so every problem is found at once:

        - the collections and publications (each collection separately), and
          released artifacts without a recipe whose file doesn't exist;
        - each page's frontmatter and template syntax;
        - the syntax of the theme's and extensions' templates;
        - the publish targets and their strategies.

        Runs no recipes or hooks, and writes nothing.

        Parameters
        ----------
        current_time : datetime.datetime | None
            The time to check releases against. If *None*, uses the system time.

        Returns
        -------
        list[Problem]
            The problems found; empty if there are none.

        """
        return run_checks(self, self.course_time(current_time))

    def _publishers(self) -> dict[str, Any]:
        """The publish strategies: the built-in ones, and those extensions add."""
        from . import publish as publish_module

        registry = self.hooks.on_register_publishers(
            PublisherRegistryArgs(publishers=publish_module.registry.all())
        )
        return registry.publishers

    @_in_course_time
    def build_materials(
        self,
        universe: Universe[UnbuiltArtifact],
        current_time: datetime.datetime | None = None,
        **kwargs,
    ) -> Universe[BuiltArtifact]:
        """Build materials by running recipes and checking release times.

        Artifacts whose release time is in the future, or that are not ready,
        are left out; the rest have their recipes run.

        Parameters
        ----------
        universe : Universe[UnbuiltArtifact]
            The discovered materials to build.
        current_time : datetime.datetime | None
            The current time for release-time checks. If *None*, uses the
            system time.
        **kwargs
            Additional keyword arguments passed to :func:`automata.materials.build`
            (e.g., ``ignore_release_time``, ``ignore_ready``). ``jobs``, how
            many recipes run at once, defaults to ``config.build.jobs``, so
            setting that changes it for every method that builds the
            materials.

        Returns
        -------
        Universe[BuiltArtifact]
            The built materials universe.

        """
        current_time = self.course_time(current_time)
        kwargs.setdefault("jobs", self.config.build.jobs)
        return materials.build(
            universe, current_time=current_time, hooks=self.hooks, **kwargs
        )

    @_in_course_time
    def filter(
        self,
        universe: Universe[ArtifactType],
        predicate: Predicate,
        remove_empty_nodes: bool = False,
    ) -> Universe[ArtifactType]:
        """Select materials according to a predicate.

        A thin wrapper around :func:`automata.materials.filter` that fires
        this project's ``on_filter_hit`` and ``on_filter_miss`` hooks. Can be
        applied at any stage (discovered, built, or exported materials).

        Parameters
        ----------
        universe : Universe
            The materials to filter.
        predicate : Callable[[str, node], bool]
            Called with each node's key and the node; returns True to keep it.
        remove_empty_nodes : bool
            Whether to remove nodes left with no children. Default: False.

        Returns
        -------
        Universe
            A new universe with the rejected nodes removed.

        """
        return materials.filter(
            universe, predicate, remove_empty_nodes=remove_empty_nodes, hooks=self.hooks
        )

    def export_materials(
        self, universe: Universe[BuiltArtifact], to: Path | None = None
    ) -> Universe[ExportedArtifact]:
        """Export built materials to the build directory, or to *to*.

        Writes the artifacts' files (as
        ``<collection>/<publication>/<artifact>``) and ``materials.json``.

        Parameters
        ----------
        universe : Universe[BuiltArtifact]
            The built materials to export.
        to : Path | None
            The directory to write them to. By default, the build directory's
            materials directory (``website.materials_directory_name``), where
            :meth:`render_website` finds them.

        Returns
        -------
        Universe[ExportedArtifact]
            The exported materials universe.

        """
        if to is None:
            # paths relative to the build directory, as the website links to
            # them
            build_dir = self.path / self.config.website.build_directory
            prefix = self.config.website.materials_directory_name
            exported = materials.export(
                universe, outdir=build_dir, prefix=prefix, hooks=self.hooks
            )
            materials_json = self._materials_json_path()
        else:
            exported = materials.export(universe, outdir=to, hooks=self.hooks)
            materials_json = to / "materials.json"
        materials_json.parent.mkdir(parents=True, exist_ok=True)
        materials_json.write_text(materials.serialize(exported))

        return exported

    @_in_course_time
    def archive(
        self,
        path: Path | None = None,
        all_artifacts: bool = False,
        current_time: datetime.datetime | None = None,
        verbose: bool = False,
    ) -> Path:
        """Build the materials, and write them (with ``materials.json``) to
        *path*: a zip, or a directory. The build directory is untouched.

        If *path* ends in ``.zip`` (in any case), it is a zip file, with the
        materials in a folder named like it (``out.zip`` holds
        ``out/materials.json``, ...). Otherwise, it is a directory holding the
        materials themselves, laid out as :meth:`export_materials` writes them
        (``<collection>/<publication>/<artifact>`` and ``materials.json``). An
        existing directory's contents are replaced, so that it holds only the
        current materials; it must be empty, or have been written by
        :meth:`archive` or :meth:`export_materials` (it has a
        ``materials.json``).

        Parameters
        ----------
        path : Path | None
            The zip file or directory to write. By default, a zip named after
            the course in the project directory (e.g.
            ``dsc-40b-fall-2026-materials.zip``).
        all_artifacts : bool
            If true, include the artifacts not released yet, or not ready.
        current_time : datetime.datetime | None
            The current time for release-time checks. If *None*, the system
            time.
        verbose : bool
            If true, recipes' output goes to the terminal as they run.

        Returns
        -------
        Path
            The zip file or directory written.

        Raises
        ------
        automata.exceptions.Error
            If *path* is a directory that isn't empty and has no
            ``materials.json``, is or contains the project directory, or is a
            file but not a ``.zip``. This is checked before anything is built,
            and nothing is changed.

        """
        if path is None:
            course = self.config.course
            name = f"{course.name} {course.term} materials".lower()
            path = self.path / (re.sub(r"[^a-z0-9]+", "-", name).strip("-") + ".zip")
        as_zip = path.suffix.lower() == ".zip"
        if not as_zip:
            _check_archive_directory(path, self.path)

        built = self.build_materials(
            self.discover(),
            current_time=current_time,
            verbose=verbose,
            ignore_release_time=all_artifacts,
            ignore_ready=all_artifacts,
        )
        if not as_zip:
            if path.is_dir():
                for entry in path.iterdir():
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry)
                    else:
                        entry.unlink()
            self.export_materials(built, to=path)
            return path

        with tempfile.TemporaryDirectory() as temporary:
            exported = Path(temporary) / path.stem
            self.export_materials(built, to=exported)
            path.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(exported.rglob("*")):
                    if file.is_file():
                        archive.write(file, file.relative_to(temporary))
        return path

    @_in_course_time
    def load_exported_materials(self) -> Universe[ExportedArtifact]:
        """Load the materials written by a previous :meth:`export_materials`.

        Reads ``materials.json`` from the build directory. Useful for calling
        :meth:`render_website` without re-running the earlier steps::

            project.render_website(project.load_exported_materials())

        Returns
        -------
        Universe[ExportedArtifact]
            The exported materials universe.

        Raises
        ------
        automata.exceptions.Error
            If ``materials.json`` does not exist (materials have not been
            exported, or the build directory was cleaned since), or does not
            contain a universe.

        """
        materials_json = self._materials_json_path()
        if not materials_json.is_file():
            raise Error(
                f'No exported materials found: "{materials_json}" does not exist. '
                f"Export the materials first (automata pipeline export-materials, or "
                f"Automata.export_materials in "
                f"Python); cleaning the build directory removes them."
            )

        loaded = materials.deserialize(materials_json.read_text())
        if not isinstance(loaded, Universe):
            raise Error(
                f'"{materials_json}" does not contain a universe of materials '
                f"(found a {type(loaded).__name__})."
            )
        return cast(Universe[ExportedArtifact], loaded)

    def _extension_directories(self) -> list[Path]:
        """The directories of the theme and extensions loaded from paths."""
        specs = [self.config.website.theme, *self.config.extensions]
        names = [spec.get("use") if isinstance(spec, dict) else spec for spec in specs]
        return [
            (self.path / name).resolve()
            for name in names
            if isinstance(name, str) and ("/" in name or "\\" in name)
        ]

    def _materials_json_path(self) -> Path:
        """Path to the materials.json written by export_materials()."""
        return (
            self.path
            / self.config.website.build_directory
            / self.config.website.materials_directory_name
            / "materials.json"
        )

    @_in_course_time
    def render_website(
        self,
        materials: Universe[ExportedArtifact],
        current_time: datetime.datetime | None = None,
    ) -> None:
        """Render the website from exported materials.

        Loads pages and static content from the content directory and passes
        them to the generation pipeline, along with *materials*. The materials'
        files must already be in the build directory (see :meth:`export_materials`).

        Parameters
        ----------
        materials : Universe[ExportedArtifact]
            The exported materials to render with, as returned by
            :meth:`export_materials` (possibly filtered with :meth:`filter`).
        current_time : datetime.datetime | None
            The current time for date-based rendering logic. If *None*,
            uses the system time.

        """
        current_time = self.course_time(current_time)
        build_dir = self.path / self.config.website.build_directory
        materials_output_dir = build_dir / self.config.website.materials_directory_name
        content_dir = self.path / self.config.website.content_directory

        self.hooks.on_render_pre(
            RenderPreHookArgs(
                content_directory=content_dir,
                build_directory=build_dir,
            )
        )

        if not content_dir.is_dir():
            raise Error(
                f'website.content_directory "{self.config.website.content_directory}" '
                f"does not exist ({content_dir})."
            )

        pages, static_content = load_content_directory(
            content_dir,
            materials_output_dir,
            no_render_suffix=self.config.website.no_render_suffix,
        )

        _website_render(
            build_dir,
            materials_output_dir,
            pages=pages,
            static_content=static_content,
            vars=self.config.vars,
            course=course_variables(self.config.course),
            current_time=current_time,
            hooks=self.hooks,
            base_path=self.config.website.base_path,
            materials_directory_name=self.config.website.materials_directory_name,
            element_configs=self.config.website.elements,
            # resolved when automata.yaml was read, so not resolved again
            element_configs_resolved=True,
            config_source_map=self.source_map,
            theme=self.theme,
            extensions=self.extensions,
            materials=materials,
        )


def _holds_materials(directory: Path, exported: Path) -> bool:
    """Whether *directory* contains a collection.yaml or publication.yaml.

    Those inside *exported* are ignored if it holds a materials.json, since
    then export wrote them there: they are copies of artifacts' files.
    """
    if not directory.is_dir():
        return False
    skipped = exported if (exported / "materials.json").is_file() else None
    return any(
        path.is_file() and not (skipped and path.is_relative_to(skipped))
        for name in (constants.COLLECTION_FILE, constants.PUBLICATION_FILE)
        for path in directory.rglob(name)
    )


def _check_archive_directory(path: Path, project_directory: Path) -> None:
    """Raise unless *path* can be archived to as a directory: it doesn't exist,
    or is a directory that is empty or was written by automata (it has a
    materials.json), and it isn't, and doesn't contain, the project."""
    problem = None
    if project_directory.resolve().is_relative_to(path.resolve()):
        problem = "it is or contains the project directory"
    elif path.exists() and not path.is_dir():
        problem = "it is a file (only a .zip can be archived to as a file)"
    elif path.is_dir() and any(path.iterdir()):
        if not (path / "materials.json").is_file():
            problem = (
                "it isn't empty, and has no materials.json, so it wasn't written "
                "by automata archive (or export-materials)"
            )
    if problem is not None:
        raise Error(
            f'Refusing to archive to "{path}": {problem}. Archive to an empty or '
            "new directory, or to a .zip."
        )


def _check_publish_target(name: str, entry: Any) -> None:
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
