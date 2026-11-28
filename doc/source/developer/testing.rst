Testing
=======

Test organization
-----------------

Tests are in the ``test/`` directory, mostly one file per module or feature:

.. code-block:: text

    test/
    ├── conftest.py                # Shared fixtures (CourseBuilder, no_real_npm, ...)
    ├── test_automata.py           # Automata class API tests
    ├── test_config.py             # Configuration loading tests
    ├── test_course.py             # The course section, and where it is used
    ├── test_cli.py                # The CLI
    ├── test_calendar.py, test_check.py, test_status.py, test_init.py, test_serve.py
    ├── test_extension.py          # Extension, apply_extension, entry points
    ├── test_local_extensions.py   # Directory extensions with extension.py
    ├── test_extension_commands.py # Commands that extensions add to the CLI
    ├── test_hooks_internals.py    # ObserverHook, PipelineHook, shell hooks
    ├── test_publish.py            # The publish strategies
    ├── test_messages.py           # Error messages, end to end, with file and line
    ├── test_examples.py           # The example projects in examples/
    ├── test_agent_cheatsheet.py   # The agent cheat sheet's example course and claims
    ├── test_integration.py        # End-to-end integration tests
    ├── test_wheel.py              # What the wheel contains (the package, its data, the docs)
    │
    ├── test_materials/            # Materials pipeline tests
    │   ├── test_build.py
    │   ├── test_parallel_build.py
    │   ├── test_discover.py
    │   ├── test_export.py
    │   └── test_deserialize.py
    │
    ├── test_website/              # Website generation tests
    │   ├── conftest.py            # tmpsite fixture (a SiteBuilder)
    │   ├── utils/sitebuilder.py   # SiteBuilder
    │   ├── test_render.py         # Core rendering tests
    │   ├── test_content.py        # Loading the content directory
    │   ├── test_frontmatter.py
    │   ├── test_theme.py          # Extension loading from directories
    │   ├── test_elements.py       # Element base class tests
    │   │
    │   ├── test_default_theme/    # Default theme tests (its templates and elements)
    │   │   ├── conftest.py
    │   │   ├── test_schedule.py
    │   │   ├── test_listing.py
    │   │   ├── test_tailwind.py
    │   │   └── ...
    │   │
    │   └── test_builtin_elements/ # Builtin element unit tests
    │
    └── test_util/                 # Utility function tests


Running tests
-------------

::

    # All unit tests (excludes integration)
    uv run pytest

    # Integration tests only
    uv run pytest -m integration

    # Both
    uv run pytest -m "" test/

    # Specific file
    uv run pytest test/test_automata.py

    # With coverage
    uv run pytest --cov=src --cov-report=term-missing

``make checks`` runs the linter, the type checker, the unit tests, the
integration tests, and the coverage report.


Key fixtures
------------

``CourseBuilder`` (``conftest.py``)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Utility for creating temporary course projects with collections and
publications:

.. code-block:: python

    def test_something(temporary_course):
        temporary_course.create_collection("homeworks", """
            publication_schema:
                required_artifacts: [homework.pdf]
        """)
        temporary_course.create_publication("homeworks", "hw01", """
            metadata:
                name: Homework 1
            artifacts:
                homework.pdf:
                    recipe: touch homework.pdf
        """)

``SiteBuilder`` (``tmpsite``, ``test/test_website/utils/sitebuilder.py``)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Utility for creating temporary website projects:

.. code-block:: python

    def test_something(tmpsite):
        tmpsite.make_page("index.md", "# Home")
        # ... call render() ...
        output = tmpsite.get_output("index.html")
        assert "Home" in output


``no_real_npm`` (``conftest.py``)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Building a site with the default theme rebuilds its Tailwind CSS, which runs
``npm install`` over the network. This autouse fixture puts a fake ``npm`` on
the ``PATH`` and fails any test, other than an integration test, that runs it.
A test that builds a site sets the theme's ``rebuild_tailwind`` to false.

``machine_in_utc`` (``conftest.py``) sets the machine's time zone to UTC, for
tests that check that times are in the course's time zone, not the machine's.


Integration tests
-----------------

Integration tests (marked with ``@pytest.mark.integration``) run real
programs or the full pipeline: the example project built end-to-end, and the
gh-pages and git publish strategies run with real ``git`` against local bare
repositories. A test that needs a tool that may not be installed (such as the
Tailwind rebuild, which needs ``npm``, and installs Tailwind from the npm
registry) is also skipped when the tool is missing.

These tests are slower and are excluded from the default test run (by
``addopts`` in ``pyproject.toml``). Run them explicitly with
``-m integration`` (``make checks`` runs both). There are no other markers.


Testing the examples
--------------------

``test_examples.py`` tests the example projects in ``examples/``, which the
documentation shows, so that the two can't disagree. It copies an example to a
temporary directory, with the theme's ``rebuild_tailwind`` set to false, and
checks that ``automata check`` finds no problems in each, and what the
quickstart says about ``simple-course`` and ``latex-course`` (their dates,
what is released, what the site shows), with a fake ``latexmk``; only the test
with the real ``latexmk`` is an integration test. It also builds
``full-course`` once, with a fake ``pdflatex``, and checks the pages the guide
takes its examples of elements and the schedule from (these are integration
tests, since the build takes a few seconds), and runs its ``objectives``
extension's commands. It also checks that every
``literalinclude`` in the documentation names a file that exists, and that its
``start-at``, ``start-after``, ``end-at`` and ``end-before`` text is in it.
``test_integration.py`` builds ``full-course`` end to end. ``test_wheel.py``
checks that the wheel has the documentation's pages and the examples, and that
every ``literalinclude`` in a page names a file in the wheel, so that an agent
reading an installed page can open what it includes.

``test_agent_cheatsheet.py`` tests ``agent_cheatsheet.rst``, which can't
``literalinclude`` its examples, since agents read it as text from the
installed package. Its examples are the files of one small course, each a
``code-block`` whose ``:caption:`` is the file's path; every YAML block must
have one. The test writes them to a temporary project, checks it, discovers it
and builds it (an integration test), runs each ``console`` block's commands and
compares their output, and checks that each mistake its "Common mistakes"
section lists is reported. When the cheat sheet's course changes, change these
tests with it.

Other code shown in the documentation that isn't included from an example is
not tested.


Fakes, not patching
-------------------

Tests do not patch code with ``mock.patch`` or ``monkeypatch.setattr``. Code
that calls an external program or service takes the dependency as a parameter
whose default is the real thing, and tests pass a fake:

.. code-block:: python

    def publish(build_directory, config, project_directory, *, run=subprocess.run):
        ...

    def test_rsync_mirrors_the_build(tmp_path):
        commands = []
        publish(..., run=lambda cmd, **kw: commands.append(cmd))
        assert commands == [["rsync", ...]]

Examples: ``materials.build(run=..., exists=...)``, the rsync strategy's
``run``, and the default theme's ``make_extension(config, *, run=...)``.

Using the real filesystem is fine (``tmp_path``), as is setting up the process
environment with ``monkeypatch.chdir`` or ``monkeypatch.setenv``. Check log
messages with pytest's ``caplog`` rather than by replacing a logger.


Writing tests for extensions
----------------------------

An extension's templates, static files, elements and pages are data, so a test
reads them, or combines them with others as rendering does:

.. code-block:: python

    from automata.extensions import website_inputs

    def test_my_extension_overrides_the_theme():
        inputs = website_inputs([theme, make_extension({})])

        assert inputs.templates["parts/head-custom.html"] == "<meta ...>"

To test a hook, register the extension's hooks on fresh hooks and fire it:

.. code-block:: python

    from automata.extensions import apply_extension
    from automata.hooks import RenderHooks, RenderPostHookArgs

    def test_my_extension_runs_after_rendering(tmp_path):
        hooks = RenderHooks()
        apply_extension(make_extension({}), hooks)

        hooks.on_render_post(RenderPostHookArgs(build_directory=tmp_path))

        assert (tmp_path / "style.min.css").exists()

To test website generation with a custom theme:

.. code-block:: python

    import automata.website
    from automata.extensions import extension_from_directory

    def test_with_custom_theme(tmpsite):
        theme = extension_from_directory("test", theme_dir)
        pages, static_content = tmpsite.load_content()

        automata.website.render(
            tmpsite.build_directory,
            tmpsite.materials_directory,
            pages=pages,
            static_content=static_content,
            theme=theme,
        )
        assert "expected content" in tmpsite.get_output("index.html")

When ``hooks`` is omitted, ``render`` creates ``RenderHooks`` and registers
the theme's and extensions' hooks on them itself.
