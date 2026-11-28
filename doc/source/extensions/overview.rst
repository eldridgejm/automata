Extension Overview
==================

What is an extension?
---------------------

An extension is an ``Extension`` object with a ``name`` and, all optional,
what it adds to automata:

- ``templates``, ``static_files``, ``elements`` and ``pages`` --- website
  inputs, by name (see `How extensions combine`_);
- ``publishers`` --- publish strategies, by name (see :doc:`../guide/deployment`);
- ``hooks`` --- callables to run at points in the pipeline (see :doc:`hooks`);
- ``config`` and its ``schema``;
- ``commands`` and their ``help`` (see :ref:`extension-commands`).

.. code-block:: python

    from automata.extensions import Extension

    my_extension = Extension(
        name="my-extension",
        templates={"parts/head-custom.html": '<meta name="robots" content="noindex">'},
        hooks={"on_render_post": lambda args: print("built", args.build_directory)},
    )

The ``hooks`` dictionary maps hook point names to callables. When the extension
is applied, each callable is registered on the corresponding hook point.


Loading extensions
------------------

A site has exactly one theme, set with ``website.theme``, and any number of
other extensions, listed under ``extensions``:

.. code-block:: yaml

    extensions:
      - my-extension              # entry point name
      - ./practice-problems       # local directory
      - use: my-package           # entry point with config
        config:
          key: value

    website:
      theme:
        use: default              # entry point name (or a path)
        config:
          short_title: "DSC 80"
          long_title: "The Practice and Application of Data Science"

The theme is applied first, then the extensions in the order they are listed.


How extensions combine
~~~~~~~~~~~~~~~~~~~~~~

An extension's website inputs:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Attribute
     - Description
   * - ``templates``
     - ``dict[str, str]`` --- template name to content.
   * - ``static_files``
     - ``dict[str, str | bytes | Traversable]`` --- static file path to content.
   * - ``elements``
     - ``dict[str, type[Element]]`` --- element name to class.
   * - ``pages``
     - ``dict[str, str]`` --- extra pages to render, keyed by
       :ref:`page path <extension-page-paths>`.

.. _extension-page-paths:

A page's key is its path in the site as if it were a file in the content
directory, and its suffix decides how it is rendered, as there:
``notes/about.md`` is rendered as Markdown to ``notes/about.html``, and
``notes/about.html`` is interpolated and wrapped in its template, but not
rendered as Markdown. Other suffixes, absolute paths, and paths outside the
site (with ``..``) are errors, as are two keys that would become the same
page. A page in the content directory overrides an extension's page that
would become the same page.

Extensions cannot add to the render context's ``vars``. Templates read an
extension's configuration through ``theme`` and ``extensions`` instead (see
:doc:`themes`).

The website is rendered with the templates, static files, elements and pages of
the theme and every extension together, combined in that order: where two
provide one with the same name, the later one's is used. So an extension
overrides the theme's templates by providing templates of the same name; for
example, a directory extension with ``templates/parts/head-custom.html``
replaces the default theme's empty ``parts/head-custom.html``. The course's own
pages override those that extensions provide.

:func:`automata.extensions.website_inputs` combines them in the same way.

Publish strategies combine likewise, after the built-in ones: an extension's
strategy of the same name as a built-in one replaces it.

**Entry point names** (no slashes) are looked up in one of two entry point
groups: ``website.theme`` names in ``automata.themes``, and names under
``extensions`` in ``automata.extensions``. Register yours in
``pyproject.toml``:

.. code-block:: toml

    [project.entry-points."automata.extensions"]
    my-extension = "my_package.extension"

    [project.entry-points."automata.themes"]
    my-theme = "my_package.theme"

Listing a theme under ``extensions`` is an error that tells you to use
``website.theme`` instead, and vice versa.

The referenced module must export one of:

1. ``make_extension(config)`` --- a factory that returns an ``Extension``. It
   is called with the extension's validated configuration (see below), and
   each call builds a fresh ``Extension``, so its hooks can safely close over
   ``config``.

   automata always calls it with the config as its only argument. It may take
   further parameters, as long as they are optional; automata never passes
   them. This is useful for testing: a parameter whose default is the real
   dependency lets a test pass a fake instead. For example, the default theme
   is ``make_extension(config, *, run=subprocess.run)``, where ``run`` runs the
   Tailwind CLI.
2. ``extension`` --- an ``Extension`` object that takes no configuration.
   Passing ``config`` to it is an error.

**Directory paths** (contain slashes) are loaded from the filesystem using the
directory layout described in :doc:`themes`. A directory extension is named
after the directory's last path component, so ``./extensions/practice-problems``
is named ``practice-problems``. See `Directory extensions with Python`_ below
for directories that include code.

Every loaded extension, including the theme, must have a unique name; loading two different extensions with the same name is an
error.


Extension with config and schema
--------------------------------

Extensions can accept configuration, validated against a schema. An entry
point module that exports ``make_extension`` may also export ``schema``; the
user's config is validated against it, and defaults are applied, before
``make_extension`` is called:

.. code-block:: python

    # my_package/extension.py
    from automata.extensions import Extension

    schema = {
        "type": "dict",
        "required_keys": {
            "title": {"type": "string"}
        },
    }

    def make_extension(config):
        return Extension(
            name="my-extension",
            pages={"about.md": f"# About {config['title']}"},
            config=config,
            schema=schema,
        )

A module that exports ``schema`` but not ``make_extension`` is an error, since
the schema would never be used. When loaded from a directory, the schema is
read from ``schema.json`` (or from ``extension.py``; see
`Directory extensions with Python`_).

If an extension has a schema, its config is always validated, even when none is
given (it is treated as empty). Defaults are applied, and missing required keys
are reported as errors.

In ``automata.yaml``, config is passed via the ``config`` key:

.. code-block:: yaml

    extensions:
      - use: my-extension
        config:
          title: "My Site"

An extension's resolved config is available in templates through
``extensions``, keyed by name (e.g., ``extensions["my-extension"].config.title``),
and the theme's as ``theme.config``. See :doc:`themes`.


Using the built-in elements
---------------------------

Extensions don't depend on other extensions. An extension (a theme, say) that
wants one of the built-in elements imports its class and lists it among its
own elements:

.. code-block:: python

    from automata.builtin.elements import Listing, Schedule

    my_theme = Extension(
        name="my-theme",
        templates=templates,
        elements={"listing": Listing, "schedule": Schedule},
    )

A directory extension can do this only from an ``extension.py`` file (see
below).


.. _extensions-with-python:

Directory extensions with Python
--------------------------------

A directory extension is just files --- ``templates/``, ``static/``,
``schema.json``, and shell commands in ``hooks/`` --- **unless** it contains an
``extension.py`` file. That one file is the marker for code: if it is absent,
nothing in the directory is imported, so you can tell at a glance what a
directory extension can do.

``extension.py`` exports ``make_extension(config)`` (or a config-less
``extension``), exactly like a package extension:

.. code-block:: text

    extensions/greeter/
        extension.py      # makes this directory extension dynamic
        elements.py       # sibling module, imported relatively
        templates/
            greeting.html

.. code-block:: python

    # extensions/greeter/extension.py
    from automata.extensions import Extension

    from .elements import Greeting   # sibling imports must be relative

    def make_extension(config):
        return Extension(name="greeter", elements={"greeting": Greeting})

How the files and the code combine:

- The files are still read automatically. The ``Extension``'s
  ``templates`` and ``static_files`` are added to those in ``templates/`` and
  ``static/``, and replace the files of the same name.
- For each hook point, the ``hooks/`` script runs first, then the Python
  hook.
- The config schema comes from a module-level ``schema`` in ``extension.py`` or
  from ``schema.json``, not both. The validated config is passed to
  ``make_extension``.
- The extension is named after its directory. Its config, elements, pages,
  publish strategies and commands are those of the ``Extension`` that
  ``extension.py`` provides.
- Each load imports ``extension.py`` into a new, uniquely named package, so
  two extensions' modules never collide and edits are picked up when the
  project is loaded again.

**When to use which.** A directory extension with Python suits course-specific
code with no third-party dependencies: it lives in the course repository and
needs no installation. Anything reusable across courses, or anything that
imports third-party libraries, should be a package extension, so that its
dependencies are declared in ``pyproject.toml``.


.. _extension-commands:

Commands
--------

An extension can add commands to the CLI. They form a group named after the
extension: the commands ``list`` and ``check`` of an extension named
``objectives`` are run as ``automata objectives list`` and ``automata
objectives check``. ``automata --help`` lists the group under "Extensions",
and ``automata objectives --help`` lists its commands. They are available when
automata is run in the project (or a directory inside it).

``commands`` maps each command's name to a function. Its parameters are the
command's options and arguments, as with `Typer <https://typer.tiangolo.com>`_,
and its docstring is the command's help. A parameter named ``project`` is not
an option: it is given the :class:`~automata.Automata` project, with its
configuration and materials. ``help`` is the group's help (by default, it
names the extension):

.. code-block:: python

    # extensions/objectives/extension.py
    from automata.extensions import Extension

    def list_objectives(project, collection: str = "homeworks"):
        """List the learning objectives of a collection's publications."""
        materials = project.discover()
        for key, publication in materials.collections[collection].publications.items():
            for objective in publication.metadata.get("objectives", []):
                print(f"{key}: {objective}")

    def check(project):
        """Check that each objective is assessed."""
        ...

    extension = Extension(
        name="objectives",
        commands={"list": list_objectives, "check": check},
        help="Manage the learning objectives in publication.yaml files.",
    )

::

    $ automata objectives list --collection homeworks
    01-hashing: Analyze the expected time of hash table operations.
    02-sorting: Prove a lower bound for comparison sorting.

A directory extension adds commands in the Extension its ``extension.py``
provides, as above.

An :class:`~automata.exceptions.Error` raised by a command is printed as one
``Error: ...`` line, and the command exits with status 1.

Command names are lowercase letters, digits, and hyphens, starting with a
letter, and so must be the name of an extension that adds commands; an
extension named like one of automata's own commands (``build``, ``serve``,
...) can't add commands. Either is an error. automata's own commands never load the project's
extensions before they run, so they work even then; running any other command
reports the error.
