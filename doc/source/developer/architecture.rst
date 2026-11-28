Architecture
============

This document describes automata's internal architecture.


Module overview
---------------

.. code-block:: text

    src/automata/
    ├── __init__.py              # Public API: Automata class
    ├── _automata.py             # Automata class implementation
    ├── config.py                # Config sections (Prototypes), read_config, load_extensions
    ├── cli.py                   # CLI entry point (typer)
    ├── constants.py             # File names (collection.yaml, publication.yaml)
    ├── exceptions.py            # Base exception classes
    │
    ├── extensions/
    │   ├── __init__.py          # Public API: Extension, loaders, apply_extension(s)
    │   ├── _types.py            # Extension, website_inputs, entry point group names
    │   ├── _apply.py            # apply_extension(s), all_extensions, check_theme
    │   ├── _directory.py        # extension_from_directory (files + extension.py)
    │   ├── _entry_point.py      # extension_from_entry_point
    │   └── _common.py           # Config resolution, make_extension/extension
    │
    ├── hooks/
    │   ├── __init__.py          # Exports all hook types
    │   ├── _definitions.py      # Hook point definitions and arg dataclasses
    │   └── _internals.py        # ObserverHook, PipelineHook, HooksBase
    │
    ├── publish/
    │   ├── __init__.py          # Strategy, BUILTIN_STRATEGIES, Change, PublishResult
    │   ├── _strategy.py         # Strategy
    │   ├── _gh_pages.py, _git.py, _rsync.py  # The built-in strategies
    │   └── _changes.py          # Change, PublishResult
    │
    ├── materials/
    │   ├── __init__.py          # Public API for materials
    │   ├── _types.py            # Artifact, Publication, Collection, Universe
    │   ├── _discover.py         # Filesystem discovery
    │   ├── _discover_collection.py  # collection.yaml parsing
    │   ├── _discover_publication.py # publication.yaml parsing
    │   ├── _build.py            # Recipe execution, release-time filtering
    │   ├── _export.py           # Copy artifacts to build directory
    │
    ├── website/
    │   ├── __init__.py          # Public API for website
    │   ├── _render.py           # Website rendering pipeline
    │   ├── _elements.py         # Element, template fields
    │   ├── _frontmatter.py      # Frontmatter parsing
    │   └── exceptions.py        # WebsiteError, PageError
    │
    ├── builtin/
    │   ├── elements/            # Listing and Schedule elements
    │   └── themes/default/      # Default theme
    │
    └── util/
        ├── markdown.py          # Markdown rendering
        ├── resolution.py        # smartconfig resolution helpers
        ├── weeks.py             # Week calculation utilities
        └── yaml.py              # YAML parsing


Key abstractions
----------------

Extension system
^^^^^^^^^^^^^^^^

An ``Extension`` is a dataclass with a ``name``, the data it contributes, and
a ``hooks`` dictionary. The data is the website inputs (``templates``,
``static_files``, ``elements``, ``pages``), publish strategies
(``publishers``), ``config`` and its ``schema``, and CLI ``commands``. Each
hook maps a hook point name to a callable; when ``apply_extension`` is called,
each callable is registered on the corresponding hook point.

``website_inputs(extensions)`` combines the website inputs of the theme and
extensions, in that order, later ones overriding earlier ones. It is the one
place they are combined: ``Automata.__init__`` uses it for the elements'
schemas, ``check`` for the templates, and ``website.render`` for everything.
``Automata.strategies`` is ``BUILTIN_STRATEGIES`` updated with each
extension's ``publishers``, in the same order.

Extensions don't depend on one another: a theme that wants the built-in
``Listing`` and ``Schedule`` elements imports the classes and lists them in
its ``elements``, as the default theme does.

The ``extension_from_directory`` and ``extension_from_entry_point`` functions
handle loading extensions from the filesystem or installed packages. Entry
points live in two groups, ``automata.themes`` (for ``website.theme``) and
``automata.extensions`` (for ``extensions``); an entry point module exports
either a ``make_extension(config)`` factory or an ``extension`` object.

``load_extensions`` in ``config.py`` returns ``(theme, extensions)``. It checks
that the theme provides ``page.html`` and that no two different extensions
share a name. ``Automata`` keeps these as ``.theme`` and ``.extensions``,
registers their hooks with ``apply_extensions``, and passes them to
``website.render``, which combines their website inputs and makes them
available to templates as ``theme`` and ``extensions``.

Hooks system
^^^^^^^^^^^^

The hooks system (``hooks/``) provides two hook types:

- ``ObserverHook[T]``: Fire-and-forget. All registered callables are invoked
  with the args. Used for logging/monitoring events.
- ``PipelineHook[T]``: Transforming. Each registered callable receives the
  output of the previous one. The final value is returned.

``HooksBase`` is a metaclass-like base that auto-creates fresh hook instances
per ``__init__`` call, preventing shared state between instances.

Hook groups inherit from ``HooksBase``: ``DiscoverHooks``, ``BuildHooks``,
``ExportHooks``, ``RenderHooks``. The ``Hooks`` class inherits from all of them.

Materials pipeline
^^^^^^^^^^^^^^^^^^

Materials flow through four phases:

1. **Discover** (``_discover.py``): Walks the filesystem for ``collection.yaml``
   / ``publication.yaml`` files. Produces ``Universe[UnbuiltArtifact]``.
2. **Build** (``_build.py``): Runs recipes, filters by release time and ready
   flag. Produces ``Universe[BuiltArtifact]``.
3. **Export** (``_export.py``): Copies artifact files to the build directory.
   Produces ``Universe[ExportedArtifact]``.
4. **Serialize** (``_types.py``): Converts to/from JSON for ``materials.json``,
   with dates and datetimes tagged (``{"__date__": ...}``) so they survive.

Each phase produces a new ``Universe`` parameterized by a different artifact
type. This enforces that you can't skip a step.

Website generation
^^^^^^^^^^^^^^^^^^

``website/_render.py`` orchestrates:

1. Combine the templates, static files, elements and pages of the theme and
   extensions (``website_inputs``).
2. Fire ``on_render_extra_pages`` for pre-processing.
3. Create a Jinja2 environment from collected templates.
4. Load materials from ``materials.json``.
5. Process the content directory (render Markdown/HTML, copy static files).
6. Process extra content from extensions and hooks.
7. Copy static files from extensions.
8. Copy materials to the build directory.
9. Fire ``on_render_post`` for post-processing.


Data flow
---------

.. code-block:: text

    automata.yaml
        │
        ├─── Config ──── load_extensions() ──── Extensions ──── Hooks
        │
        ├─── discover() ──── Universe[UnbuiltArtifact]
        │        │
        │        └── collection.yaml / publication.yaml files
        │
        ├─── build_materials() ──── Universe[BuiltArtifact]
        │        │
        │        ├── run recipes
        │        └── filter by release_time / ready
        │
        ├─── export() ──── Universe[ExportedArtifact]
        │        │
        │        ├── copy artifacts to _build/materials/
        │        └── write materials.json
        │
        └─── render_website(materials)
                 │
                 ├── website_inputs (combine templates, elements, etc.)
                 ├── render content directory
                 ├── copy static files
                 └── on_render_post (e.g., rebuild Tailwind CSS)


Configuration resolution
------------------------

automata uses `smartconfig <https://github.com/eldridgejm/smartconfig>`_ for
configuration resolution. smartconfig provides:

- Variable interpolation (``${ vars.x }``)
- Schema validation and type coercion (string to date, datetime, etc.)
- Default values
- Functions (``__include__``, ``__datetime.offset__``, ``__datetime.parse__``,
  ``__datetime.at__``, etc.)

The ``util/resolution.py`` module wraps smartconfig's ``resolve()`` with
automata-specific defaults (the ``__include__`` function for file inclusion).

Each section of ``automata.yaml`` is written once, as a smartconfig
``Prototype`` in ``config.py`` (``Config``, with ``WebsiteConfig``,
``CourseConfig`` and ``BuildConfig``): a dataclass whose schema smartconfig
infers from its fields' types and defaults. A field whose schema can't be
inferred gives it with ``Annotated[..., smartconfig.prototypes.schema(...)]``,
as ``calendar`` does. ``read_config_with_source_map`` resolves the file against
``smartconfig.prototypes.schema_of(Config)`` (changed in the second pass, below)
and builds the ``Config`` with ``smartconfig.prototypes.instantiate``.
``course_variables``, the course as templates see it, is ``CourseConfig``'s
fields in order.

``automata.yaml`` is read in two passes (``read_config_with_source_map`` in
``config.py``, called twice by ``Automata.__init__``), because
``website.elements`` is resolved against the elements' schemas, and the
elements are known only once the theme and extensions, configured by the rest
of the file, are loaded:

1. Read the file with ``website.elements`` left as written (wrapped as
   ``__raw__``). Load the theme and extensions, apply their hooks, and combine
   their elements with ``website_inputs``.
2. Read the whole file again, in the course's time zone, with
   ``website.elements`` resolved against a schema made of each element's
   ``schema`` (``element_schemas`` in ``website/_elements.py``), put into
   ``Config``'s schema by ``_config_schema``. An unknown
   element name, or a configuration that doesn't match, is an error here,
   whether or not a page uses the element. Template fields become
   ``smartconfig.types.Template`` objects, located at
   ``website.elements.<name>...``.

The whole document is resolved at once in each pass, so that references
between sections keep working. The configured
elements are then not resolved again at render: ``render_website`` passes
``element_configs_resolved=True`` to ``website.render``. A configuration passed
in a page is resolved against the element's schema when the page calls it
(``_BoundElement`` in ``website/_render.py``), so ``Element.render`` always gets
a resolved configuration. An element's
template fields are filled in with ``evaluate`` (``website/_elements.py``),
which gives a template the render context's fields and its own parameters.

The ``calendar`` section has a static schema (``CALENDAR_SCHEMA`` in
``config.py``), so its shape is checked in both passes; its collection labels
are templates, filled in by ``automata calendar``.


Locating configuration errors
-----------------------------

An error in a configured value reads ``FILE:LINE: KEYPATH: REASON``
(``describe_config_error`` in ``util/resolution.py``), with the file and line
where the value is written, following ``__include__`` (``!include``) to the
file it is in. The code that finds a value wrong usually doesn't know where it
is written: it reads part of a file (an extension's configuration, the
``calendar`` section, one element's configuration). So it raises
``ConfigError(reason, keypath)``, with the keypath relative to what it reads,
and the caller, which knows where that part is, wraps the call in
``located``::

    with located(path, ("website", "theme", "config"), source_map):
        ...  # raise ConfigError("Expected a color.", ("color",))

``located`` adds the prefix to the keypath, finds the file and line in the
source map (or uses *path*), and re-raises the same exception, so of the same
type. An error already located, by a ``located`` further in or because it was
raised with its file, is left alone. A template's error is raised with
``from_root=True``: the template knows its keypath from the top of the file,
so no prefix is added.

The places that use it:

- Discovery: ``DiscoveryError`` is a ``ConfigError``. ``parse_collection`` and
  ``parse_publication`` raise it with the keypath in the file, and
  ``materials/_discover.py`` locates it in ``collection.yaml`` or
  ``publication.yaml``.
- Extensions: ``ExtensionConfigError`` (``extensions/_common.py``) is a
  ``ConfigError`` with the keypath in the extension's configuration, located by
  ``config._load_extension_spec`` under ``website.theme.config`` or
  ``extensions.N.config``. An extension loaded on its own still names the
  extension.
- The calendar: ``make_calendar`` (``_calendar.py``) locates its checks under
  ``calendar``.
- Elements: ``_BoundElement`` (``website/_render.py``) locates under
  ``website.elements.<name>``, or within a configuration passed from a page.
  The reason there depends on where the value is (``explain`` names the line
  of an enclosing template, and quotes the value as written), so it uses the
  ``Location`` that ``located`` returns for the full keypath and its line
  before it raises. It then adds what is specific to elements: "the
  configuration passed to elements.X" and the note on ``website.elements.X``.
