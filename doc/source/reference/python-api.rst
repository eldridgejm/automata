Python API Reference
====================

The primary interface is the ``Automata`` class.


``Automata``
------------

.. code-block:: python

    from automata import Automata

.. class:: Automata(path=None)

    A handle to an automata project.

    :param path: Path to the project directory (must contain ``automata.yaml``).
        If ``None``, uses the current working directory. Unlike the CLI, this
        does not search parent directories.
    :type path: Path or None
    :raises automata.exceptions.Error: If the directory does not contain
        ``automata.yaml``.

    .. attribute:: path

        The project directory, as an absolute path (a relative *path* is
        taken from the current directory).

    .. attribute:: config

        The parsed :class:`Config` object.

    .. attribute:: timezone

        The course's time zone (``course.timezone``), a
        ``zoneinfo.ZoneInfo``. The methods read and compare times in it.

    .. attribute:: theme

        The theme :class:`Extension`, loaded from ``website.theme``.

    .. attribute:: extensions

        The other extensions, loaded from ``extensions`` in the order listed.

    .. attribute:: hooks

        The :class:`Hooks` instance with the theme and all extensions
        registered.

    .. attribute:: strategies

        The publish strategies, by name: a dict of ``automata.publish.Strategy``,
        the built-in ones (``automata.publish.BUILTIN_STRATEGIES``) and those
        the extensions add in their ``publishers``, which override them (see
        :doc:`/guide/deployment`). A program or test can add to it before
        calling :meth:`publish`.

    .. method:: course_time(when=None)

        *when* (by default, now) as a naive time in the course's time zone. A
        time without an offset is taken to be in it already; one with an
        offset is converted to it.

    .. classmethod:: init(path=None)

        Create a new project in the directory *path*, and return it (an
        ``Automata`` for the new project). This is what ``automata init``
        does: it creates an ``automata.yaml`` and a ``website`` directory with
        a home page, a syllabus, and a schedule. Nothing already in *path* is
        changed.

        .. code-block:: python

            project = Automata.init(Path("my-course"))
            project.build()

        :param path: The directory to create the project in. If ``None``, uses
            the current working directory.
        :type path: Path or None
        :raises automata.exceptions.Error: If *path* already has an
            ``automata.yaml`` or a ``website``, or is inside another project
            (an ``automata.yaml`` is found in a parent directory). Nothing is
            written.

    .. method:: build(current_time=None, verbose=False)

        Run the full pipeline: clean the build directory (if
        ``website.clean_build_directory`` is true), discover, build materials,
        export, and render the website.

        :param current_time: Override the current time. If ``None``, uses
            ``datetime.now()``.
        :type current_time: datetime or None
        :param verbose: Send the recipes' output to the terminal as they run,
            rather than capturing it (and showing it only if a recipe fails).
        :type verbose: bool

    .. method:: clean()

        Empty the build directory, keeping top-level entries whose names start
        with a dot. Does nothing if the build directory does not exist.

        :raises automata.exceptions.Error: If the build directory is or
            contains the project or content directory; lies outside the
            project or inside the content directory; contains an
            ``automata.yaml`` file or course materials (a ``collection.yaml``
            or ``publication.yaml``, other than the copies that
            :meth:`export_materials` wrote); or is, contains, or lies inside a
            directory extension. Nothing is deleted.

    .. method:: serve(port=8000, current_time=None, verbose=False, echo=print, open_browser=True, jobs=None)

        Build the site, serve it at ``http://127.0.0.1:PORT`` (opening it in
        the default browser, if *open_browser*), and rebuild it
        when files change, until interrupted (with Ctrl-C). *jobs*, if
        given, overrides ``build.jobs`` in every build. See
        ``automata serve`` in :doc:`cli`.

        :raises automata.exceptions.Error: If the port is in use.

    .. method:: publish(target=None, *, dry_run=False, current_time=None, verbose=False, on_published=None)

        Check the target and strategy names, run :meth:`build`, then deploy to
        the configured targets (all of them, in order, if *target* is
        ``None``). See :doc:`/guide/deployment`. With ``dry_run=True``,
        nothing is published: it says what publishing would change (see
        ``automata publish --dry-run``), and the publish hooks aren't fired.

        *on_published*, if given, is called with each target's
        ``PublishResult`` as soon as that target is done, so that it can be
        reported before the next target, which may fail. An error from a
        target's strategy starts with the target's name
        (``Publish target "name": ...``); the targets before it were published
        to, and those after it aren't.

        :returns: For each target, in order, an
            ``automata.publish.PublishResult``, with the ``target``, its
            ``strategy``, ``dry_run``, and ``changes``: the files added,
            modified, or deleted (or, for a dry run, that would be), each an
            ``automata.publish.Change`` with a ``status`` (``"added"``,
            ``"modified"``, or ``"deleted"``) and a ``path`` relative to the
            site's root, in order of path; empty if nothing changed, or None
            if the strategy doesn't report its changes (rsync doesn't, except
            in a dry run).
        :rtype: dict[str, PublishResult]
        :raises automata.exceptions.Error: If there are no publish targets,
            the target or a strategy is unknown, or, for a dry run, a target's
            strategy can't do one (all checked before building).

    .. method:: discover()

        Discover materials: the ``collection.yaml`` and ``publication.yaml``
        files under the project directory. The build and content directories,
        directories whose names start with a dot, and those matched by
        ``ignore`` are skipped.

        :returns: The discovered materials universe.
        :rtype: Universe[UnbuiltArtifact]
        :raises automata.materials.exceptions.DiscoveryError: If the materials
            are invalid, or a ``collection.yaml`` or ``publication.yaml`` is in
            the content directory.

    .. method:: build_materials(universe, current_time=None, **kwargs)

        Build materials by running recipes and checking release times.

        :param universe: The discovered materials to build.
        :type universe: Universe[UnbuiltArtifact]
        :param current_time: Override the current time. If ``None``, uses
            ``datetime.now()``.
        :type current_time: datetime or None
        :param kwargs: Additional arguments passed to ``materials.build()``
            (e.g., ``ignore_release_time=True``, ``ignore_ready=True``,
            ``verbose=True``, or ``jobs``, how many recipes run at once, which
            defaults to
            ``config.build.jobs``: set that to change it for every method
            that builds the materials).
        :returns: The built materials universe.
        :rtype: Universe[BuiltArtifact]

    .. method:: export_materials(universe, to=None)

        Export built materials to the build directory and write
        ``materials.json``, which is published with the site. (The library
        function :func:`automata.materials.export` only copies files; it does
        not write ``materials.json``.)

        :param universe: The built materials to export.
        :type universe: Universe[BuiltArtifact]
        :param to: Export to this directory instead (the artifacts as
            ``<collection>/<publication>/<artifact>``, and
            ``materials.json``).
        :type to: Path or None
        :returns: The exported materials universe.
        :rtype: Universe[ExportedArtifact]

    .. method:: archive(path=None, all_artifacts=False, current_time=None, verbose=False)

        Build the materials, and write them (with ``materials.json``) to
        *path*: if it ends in ``.zip``, a zip, with them in a folder named like
        it; otherwise, a directory holding them, laid out as
        :meth:`export_materials` writes them, whose contents are replaced (see
        ``automata archive``). The build directory is untouched.

        :param path: The zip file or directory to write. By default, a zip
            named after the course in the project directory.
        :type path: Path or None
        :param all_artifacts: Include the artifacts not released yet, or not
            ready.
        :type all_artifacts: bool
        :param current_time: Override the current time.
        :type current_time: datetime or None
        :param verbose: Send the recipes' output to the terminal as they run.
        :type verbose: bool
        :returns: The zip file or directory written.
        :rtype: Path
        :raises automata.exceptions.Error: If *path* is a directory that isn't
            empty and wasn't written by automata (it has no
            ``materials.json``), is a file but not a ``.zip``, is a ``.zip``
            that is a directory, runs through a file, or is or contains the
            project directory. This is checked before anything is built.

    .. method:: load_exported_materials()

        Load the materials written by a previous :meth:`export_materials` from
        ``materials.json`` in the build directory. Useful for regenerating the
        website without re-running the earlier steps::

            project.render_website(project.load_exported_materials())

        :returns: The exported materials universe.
        :rtype: Universe[ExportedArtifact]
        :raises automata.exceptions.Error: If ``materials.json`` does not exist
            (for example, after :meth:`clean`) or does not
            contain a universe.

    .. method:: render_website(materials, current_time=None)

        Render the website from exported materials. The materials' files
        must already be in the build directory (see :meth:`export_materials`).

        :param materials: The exported materials to render with, as returned
            by :meth:`export_materials`.
        :type materials: Universe[ExportedArtifact]
        :param current_time: Override the current time.
        :type current_time: datetime or None

    .. method:: status(current_time=None)

        What is released and what is scheduled (see ``automata status``): what
        the materials say, without looking at any build. Builds nothing and
        runs no recipes or hooks.

        :param current_time: Override the current time.
        :type current_time: datetime or None
        :returns: Each artifact's state (``status.artifacts``), the counts of
            each state, and the next releases; ``status.to_dict()`` gives it as
            JSON-ready data. An artifact's ``state`` is, in the order they are
            reported: ``"released"``, ``"scheduled"``,
            ``"not ready"``, ``"left out"`` (``missing_ok``, with no recipe
            and no file: not an error) and ``"missing"`` (no recipe and no
            file, and not ``missing_ok``: an error).
        :rtype: Status
        :raises automata.exceptions.Error: If the materials can't be
            discovered.

    .. method:: calendar(categories=None, keys=None, start=None, end=None, all_weeks=False, highlight_today=True, current_time=None)

        A week-by-week calendar of the dates in the materials' metadata, and
        of events, as configured in the ``calendar`` section of
        ``automata.yaml`` (see ``automata calendar``). Its weeks are the
        course's: each starts on the weekday of ``course.first_week_start``.
        Builds nothing.

        :param categories: Show only these categories: collections and event
            groups.
        :param keys: Show only dates under metadata keys matching one of these
            glob patterns (e.g. ``"due"``), and no events.
        :param start: Show only dates on or after this one. By default, the
            first day of the current (course) week.
        :param end: Show only dates on or before this one.
        :param all_weeks: Show every week, not just the current one and later
            ones.
        :param highlight_today: Whether the renderings highlight today.
        :param current_time: Override the current time.
        :returns: The weeks, each day with its entries.
            ``calendar.rich_table()`` renders it for the terminal,
            ``calendar.to_html()`` as an HTML page (or, with
            ``standalone=False``, a fragment to embed),
            ``calendar.to_ics()`` as an iCalendar file, and
            ``calendar.write_pdf(path)`` as a PDF; ``calendar.to_dict()`` gives
            it as JSON-ready data.
        :rtype: Calendar
        :raises automata.exceptions.Error: If the ``calendar`` section is
            missing or invalid, or the materials can't be discovered.

    .. method:: check(current_time=None)

        Check the project for problems without building anything (see
        ``automata check``), returning every problem found.

        :param current_time: Override the current time.
        :type current_time: datetime or None
        :returns: The problems, each with an ``area`` and a ``message``; empty if
            there are none.
        :rtype: list[Problem]

    ``Status``, ``ArtifactStatus`` (an artifact's status, in
    ``status.artifacts``), ``Calendar``, ``CalendarEntry`` (an entry on a
    calendar day: a ``PublicationEntry``, for a date in a publication's
    metadata, or an ``EventEntry``, for an event) and ``Problem`` can be
    imported from ``automata``, e.g. for type annotations.


Example: step-by-step pipeline
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

    from automata import Automata

    project = Automata("path/to/course")

    # Start from an empty build directory
    project.clean()

    # Discover all materials
    materials = project.discover()

    # Build (run recipes, apply release times)
    materials = project.build_materials(materials)

    # Export to build directory
    materials = project.export_materials(materials)

    # Render the website
    project.render_website(materials)


Example: custom hooks
^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

    from automata import Automata
    from automata.hooks import RenderPostHookArgs

    project = Automata()

    @project.hooks.on_render_post.register()
    def notify(args: RenderPostHookArgs):
        print(f"Site built at {args.build_directory}")

    project.build()


``Extension``
-------------

.. code-block:: python

    from automata.extensions import (
        EXTENSIONS_GROUP,
        THEMES_GROUP,
        Extension,
        WebsiteInputs,
        apply_extension,
        apply_extensions,
        extension_from_directory,
        extension_from_entry_point,
        website_inputs,
    )

``automata.extensions`` is the public API for writing and loading extensions.

.. class:: Extension(name, hooks={}, templates={}, static_files={}, elements={}, pages={}, publishers={}, config={}, schema=None, commands={}, help=None)

    What an extension adds to automata (see :doc:`/extensions/overview`).

    :param name: A human-readable name.
    :param hooks: A mapping of hook point names to callables.
    :param templates: Jinja templates, by name.
    :param static_files: Files written to the site as they are, by path: their
        contents (``str`` or ``bytes``) or a file to copy (a ``Traversable``).
    :param elements: Element classes, by name.
    :param pages: Pages, keyed by :ref:`page path <extension-page-paths>`.
    :param publishers: Publish strategies (``automata.publish.Strategy``), by
        name.
    :param config: Optional configuration dictionary.
    :param schema: Optional smartconfig schema for validating config.
    :param commands: CLI commands, by name (see :ref:`extension-commands`).
    :param help: The help of the extension's group of commands (by default,
        it names the extension).

.. function:: website_inputs(extensions)

    The templates, static files, elements and pages of *extensions* (the theme
    first) combined in order, as a ``WebsiteInputs`` with those four
    attributes: where two extensions provide one with the same name, the later
    one's is used.

.. function:: apply_extension(extension, hooks, priority=0)

    Register an extension's hooks onto a hooks instance.

.. function:: apply_extensions(extensions, hooks, priority=0)

    Register several extensions' hooks onto a hooks instance, in order.

.. function:: extension_from_directory(name, directory, config=None, require_templates=True, project_directory=None, allow_python=False)

    Create an Extension from a directory containing ``templates/`` and,
    optionally, ``static/``, ``schema.json``, and ``hooks/``. If
    ``schema.json`` is present, *config* is validated against it. Script hooks
    in ``hooks/`` run in *project_directory* (if given).

    If *allow_python* is true and the directory contains ``extension.py``, that
    file is imported and its ``make_extension(config)`` or ``extension`` is
    combined with the directory's files (see :ref:`extensions-with-python`).
    It defaults to false, so a package calling this on its own files never
    imports itself; directory paths in ``automata.yaml`` are loaded with it set
    to true.

.. function:: extension_from_entry_point(entry_point_name, config=None, *, group=EXTENSIONS_GROUP, entry_points=None)

    Create an Extension from an installed package's entry point in *group*
    (``EXTENSIONS_GROUP``, ``"automata.extensions"``, or ``THEMES_GROUP``,
    ``"automata.themes"``). The module must export ``make_extension(config)``
    or ``extension``. Raises :class:`automata.exceptions.Error` if the entry
    point is not found or the config is invalid. *entry_points* is the set of
    entry points to search (default: those of the installed packages); each
    needs ``name``, ``group``, and ``load()``, so tests can pass fakes.

.. code-block:: python

    from automata.config import load_extensions

.. function:: load_extensions(config, cwd, source_map=None)

    Load the theme (from ``website.theme``) and the extensions (from
    ``extensions``) named in a :class:`Config`. Relative paths are resolved
    against *cwd*. *source_map*, the source map of ``automata.yaml``, gives
    the line of an error in an extension's configuration.

    :returns: ``(theme, extensions)``, where *extensions* is a list in the
        order listed.
    :raises automata.exceptions.Error: If an extension cannot be loaded, the
        theme does not provide ``page.html``, or two different extensions
        share a name.


``render``
----------

.. code-block:: python

    from automata.website import render

.. function:: render(build_directory, materials_directory, pages=None, static_content=None, vars=None, course=None, current_time=None, render_markdown=..., hooks=None, base_path="/", materials_directory_name="materials", element_configs=None, config_source_map=None, theme=None, extensions=(), materials=None, element_configs_resolved=False)

    Render a static website from exported materials. Most users should call
    :meth:`Automata.render_website` instead.

    :param theme: The theme, available in templates as ``theme``.
    :param extensions: The other extensions, whose templates, static files,
        elements and pages override the theme's (see :func:`website_inputs`).
        These and the theme are available in templates as ``extensions``,
        keyed by name.
    :param hooks: A :class:`RenderHooks` instance. If given, the hooks of
        *theme* and *extensions* are assumed to be registered on it already.
        If omitted, hooks are created and their hooks are registered on them.
    :param materials: The exported materials to render with. If omitted,
        ``materials.json`` is read from *materials_directory*. The given
        universe is not modified.
    :param element_configs: The elements' configurations, by element name
        (``website.elements``): an element called without a configuration
        uses its entry here.
    :param element_configs_resolved: Whether *element_configs* are already
        resolved against their elements' schemas, as :class:`Automata`
        resolves ``website.elements`` when it reads ``automata.yaml``. If
        false (the default), each is resolved when its element is called.


``Element``
-----------

.. code-block:: python

    from automata.website import Element

.. class:: Element(jinja_env, context)

    Base class of elements (see :doc:`../extensions/elements`). The page calls
    an element with its configuration, resolved against the class's
    ``schema``, and gets the HTML that :meth:`render` returns.

    .. attribute:: schema

        The smartconfig schema of the element's configuration
        (``{"type": "any"}`` if it takes any). Required.

    .. attribute:: template

        The name of the Jinja template that :meth:`render` renders, or
        ``None`` (the default) for an element that overrides :meth:`render`.

    .. attribute:: jinja_env

        The website's Jinja environment.

    .. attribute:: context

        The render context (``automata.website.RenderContext``) of the page
        being rendered.

    .. method:: template_vars(config)

        Variables for the template besides ``element_config`` and the render
        context's fields. By default, none.

    .. method:: render(config)

        The element's HTML, for a resolved *config*. By default, renders
        ``template`` with ``element_config`` (*config*), ``context``, the
        render context's fields and :meth:`template_vars`, with the
        ``md_to_html`` filter, and strips each line's leading whitespace
        (except inside ``<pre>``).

        :raises automata.website.exceptions.WebsiteError: If the element has
            no ``template`` and doesn't override this method.


Materials types
---------------

.. code-block:: python

    from automata.materials import (
        BuiltArtifact,
        Collection,
        ExportedArtifact,
        Publication,
        UnbuiltArtifact,
        Universe,
    )

.. class:: Universe(collections)

    The top-level container holding all collections.

    :param collections: A dictionary mapping collection names to Collection
        objects.

.. class:: Collection(publication_schema, publications, templates=None)

    A group of related publications.

.. class:: Publication(metadata, artifacts)

    A coherent grouping of artifacts with metadata.

.. class:: UnbuiltArtifact(workdir, path, recipe=None, release_time=None, ready=True, missing_ok=False)

    An artifact before building.

.. class:: BuiltArtifact(workdir, path, returncode=None, stdout=None, stderr=None)

    An artifact after building.

.. class:: ExportedArtifact(path)

    An artifact after exporting (just a path to the file).
